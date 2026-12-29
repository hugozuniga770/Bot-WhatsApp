"""v3.31: lo que la página web del negocio le puede preguntar al bot (pedido de Hugo, 27/12/2026).

- `/web/<número>/horas`: las horas libres de cada consultorio, según la agenda del negocio, para el calendario de reservas.
- `/web/<número>/paciente/<código>`: el nombre de pila y la próxima cita de quien entra con su enlace personal, que el
  bot le manda al confirmar. Sin contraseña, y sin teléfono, apellido ni motivo de la consulta.

- `/web/<número>/reserva/<código>` (v3.39): el cuestionario de reserva de quien entra con el enlace que le mandó el bot.

Sin ese enlace la web solo lee y la reserva se termina por WhatsApp: así el número queda comprobado y nadie reserva por otro.
Un negocio sin su página puesta en el panel (`web_url`) no contesta nada.
"""
from __future__ import annotations

import hmac
import json
import re
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from flask import Blueprint, abort, current_app, jsonify, request
from zoneinfo import ZoneInfo

from . import avisos, reglas, reserva_web, reservas

web_publica = Blueprint("web_publica", __name__, url_prefix="/web")

GUARDAR = timedelta(minutes=5)  # las horas se recuerdan un rato: una visita a la web no despierta la base cada vez


def leer_web(texto: str) -> str | None:
    """'https://sentirse-unica.com/' -> 'https://sentirse-unica.com'; '' si está vacía; None si no es una página https."""
    texto = (texto or "").strip()
    if not texto:
        return ""
    partes = urlsplit(texto if "://" in texto else f"https://{texto}")
    if partes.scheme != "https" or not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", partes.netloc.lower()):
        return None
    return f"https://{partes.netloc.lower()}"


def enlace_personal(firmar, empresa: dict, paciente_id: int) -> str:
    """El enlace de un paciente a la web del negocio, o «» si el negocio no tiene web."""
    if not empresa.get("web_url") or not firmar:
        return ""
    return f"{empresa['web_url']}/?yo={paciente_id}-{firmar(_sello(empresa['id'], paciente_id))}"


def _sello(empresa_id: int, paciente_id: int) -> str:
    return f"web:{empresa_id}:{paciente_id}"


def horas_libres(almacen, empresa: dict, ahora: datetime, zona: str) -> list[dict]:
    """[{fecha, dia, sede, horas: ["10:30", …]}] de los próximos días, en orden."""
    grupos: dict = {}
    for t in reservas.turnos_libres(almacen, empresa, ahora, zona, maximo=2000, anticipacion=timedelta(0)):
        inicio, sede = reservas.leer_turno_id(t["turno"], zona)
        fecha = inicio.astimezone(ZoneInfo(zona)).date().isoformat()
        grupos.setdefault((fecha, sede), {"fecha": fecha, "dia": t["dia"], "sede": sede, "horas": []})["horas"].append(t["hora"])
    return list(grupos.values())


def _empresa(numero: str) -> dict:
    numero = reglas.normalizar_numero(numero)
    for e in current_app.extensions["bot"].almacen.empresas():
        if e.get("web_url") and e.get("estado") == "activa" and reglas.normalizar_numero(str(e.get("whatsapp_redes") or "")) == numero:
            return e
    abort(404)


def _para_la_web(empresa: dict, datos: dict, segundos: int):
    respuesta = jsonify(datos)
    respuesta.headers["Access-Control-Allow-Origin"] = empresa["web_url"]
    respuesta.headers["Vary"] = "Origin"
    respuesta.headers["Cache-Control"] = f"public, max-age={segundos}" if segundos else "no-store"
    return respuesta


@web_publica.get("/<numero>/horas")
def horas(numero):
    c = current_app.extensions["bot"]
    memoria, ahora = current_app.extensions.setdefault("web_horas", {}), c.ahora()
    if numero not in memoria or not timedelta(0) <= ahora - memoria[numero][0] < GUARDAR:
        empresa = _empresa(numero)
        memoria[numero] = (ahora, empresa, horas_libres(c.almacen, empresa, ahora, c.config.zona_horaria))
    _, empresa, libres = memoria[numero]
    return _para_la_web(empresa, {"dias": _sin_pasadas(libres, ahora, c.config.zona_horaria)}, 60)


def _sin_pasadas(libres: list[dict], ahora: datetime, zona: str) -> list[dict]:
    """Lo recordado puede tener hasta 5 minutos: una hora que acaba de empezar ya no se ofrece."""
    local = ahora.astimezone(ZoneInfo(zona))
    hoy, hora = local.date().isoformat(), f"{local:%H:%M}"
    quedan = [{**d, "horas": [h for h in d["horas"] if d["fecha"] > hoy or h > hora]} for d in libres]
    return [d for d in quedan if d["horas"]]


@web_publica.route("/<numero>/reserva/<codigo>", methods=["GET", "POST"])
def reserva(numero, codigo):
    c, empresa = current_app.extensions["bot"], _empresa(numero)
    from .app import firma_de
    contacto = reserva_web.contacto_de(c.almacen, lambda t: firma_de(c.config.secret_key, t), empresa, codigo) or abort(404)
    ahora, zona = c.ahora(), c.config.zona_horaria
    if request.method == "GET":
        cita = reserva_web.cita_en_curso(c.almacen, empresa["id"], contacto["numero"], ahora)
        return _para_la_web(empresa, {"nombre": reserva_web.nombre_conocido(contacto), "telefono": contacto["numero"][-4:],
                                      "cita": reserva_web.para_mostrar(cita, zona) if cita else None,
                                      "dias": horas_libres(c.almacen, empresa, ahora, zona)}, 0)
    if request.headers.get("Origin", empresa["web_url"]) != empresa["web_url"]:
        abort(403)
    try:
        datos = json.loads(request.get_data(cache=False)[:5000])
    except ValueError:
        datos = None
    if not isinstance(datos, dict):
        abort(400)
    if not reserva_web.con_permiso(current_app.extensions.setdefault("web_intentos", {}), (empresa["id"], contacto["id"]), ahora):
        r, estado = {"ok": False, "motivo": "muchos_intentos"}, 429
    else:
        r = c.servicios.reservar_en_la_web(empresa, contacto["numero"], datos, ahora)
        estado = 200 if r["ok"] else 409
    return _para_la_web(empresa, r, 0), estado


@web_publica.get("/<numero>/paciente/<codigo>")
def paciente(numero, codigo):
    c, empresa = current_app.extensions["bot"], _empresa(numero)
    from .app import firma_de
    pid, _, firma = codigo.partition("-")
    if not re.fullmatch(r"[0-9]{1,12}", pid) or not firma.isascii() \
            or not hmac.compare_digest(firma, firma_de(c.config.secret_key, _sello(empresa["id"], int(pid)))):
        abort(404)
    p = c.almacen.paciente(empresa["id"], int(pid)) or abort(404)
    ahora, zona = c.ahora(), c.config.zona_horaria
    futuras = sorted((x for x in c.almacen.citas_de_paciente(empresa["id"], p["id"]) if x["inicio"] > ahora and avisos.cuenta_como_confirmada(x)),
                     key=lambda x: x["inicio"])
    nombre = avisos.primer_nombre(p["nombre"])
    proxima = {"dia": reservas.texto_dia(futuras[0]["inicio"], zona), "hora": f"{futuras[0]['inicio'].astimezone(ZoneInfo(zona)):%H:%M}",
               "sede": futuras[0]["sede"]} if futuras else None
    return _para_la_web(empresa, {"nombre": "" if nombre == "qué tal" else nombre, "cita": proxima}, 0)
