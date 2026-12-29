"""v3.39: reservar en la página web, directo a la agenda (BOT-RF-123, pedido de Hugo, 28/12/2026).

El bot le manda a cada persona su propio enlace (`/reservar?r=<tarjeta>-<firma>`): la página ya sabe su WhatsApp, así
que nadie reserva por otro. Elige día, hora y pone su nombre; la cita entra a la agenda y el bot le escribe con el
resumen, el mapa y el QR. En los consultorios de `web_confirma` queda confirmada; en los demás, «Por confirmar».

Quien llegó a la página por su cuenta termina mandando un WhatsApp ya escrito: `leer_mensaje` lo entiende y se anota igual.
"""
from __future__ import annotations

import hmac
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import agenda, avisos, reglas, reservas

SIN_ESPERA = timedelta(0)  # la web ofrece cualquier hora que todavía no empezó
INTENTOS, CADA = 6, timedelta(hours=1)
NOTA = "[Reservó en la página web]"

_PAGO = re.compile(r"\b(?:pag\w*|comprobante|transfer\w*|deposit\w*|qr|adelanto|listo)\b")
_MENSAJE = re.compile(r"soy (?P<nombre>[^\n]{2,80}?)\. Vi la p[áa]gina web y quiero reservar:(?P<lista>.*?)\n\s*Sede: (?P<sede>[^\n]+?)\.\s*\n"
                      r"\s*D[íi]a y hora: [^\n(]*\((?P<fecha>\d{2}/\d{2}/\d{4})\) a las (?P<hora>\d{2}:\d{2})", re.S | re.I)


def activa(empresa: dict) -> bool:
    return bool(empresa.get("web_reservar") and empresa.get("web_url") and (empresa.get("agenda") or {}).get("turnos"))


# ------------------------------------------------------------------ el enlace de cada persona
def _sello(empresa_id: int, contacto_id: int) -> str:
    return f"reserva:{empresa_id}:{contacto_id}"


def ruta(firmar, empresa: dict, tarjeta: dict | None) -> str:
    """«/reservar?r=…» de esa persona, o «» si el negocio no reserva en su página."""
    if not (activa(empresa) and firmar and tarjeta and tarjeta.get("id")):
        return ""
    return f"/reservar?r={tarjeta['id']}-{firmar(_sello(empresa['id'], tarjeta['id']))}"


def contacto_de(almacen, firmar, empresa: dict, codigo: str) -> dict | None:
    cid, _, firma = codigo.partition("-")
    if not activa(empresa) or not re.fullmatch(r"[0-9]{1,9}", cid) or not firma.isascii() \
            or not hmac.compare_digest(firma, firmar(_sello(empresa["id"], int(cid)))):
        return None
    c = almacen.contacto(empresa["id"], int(cid))
    return c if c and reglas.canal_de(c["numero"]) == "whatsapp" else None


def con_permiso(intentos: dict, quien, ahora: datetime) -> bool:
    """Como mucho 6 envíos por hora y por persona: cada uno manda mensajes de WhatsApp."""
    recientes = [t for t in intentos.get(quien, []) if ahora - t < CADA]
    if len(recientes) < INTENTOS:
        recientes.append(ahora)
        intentos[quien] = recientes
        return True
    return False


# ------------------------------------------------------------------ lo que ve la página
def nombre_conocido(tarjeta: dict) -> str:
    """Solo el nombre de pila que la persona ya dio: el enlace se puede reenviar."""
    n = (tarjeta.get("nombre") or "").split()
    return n[0][:1].upper() + n[0][1:30] if n else ""


def cita_en_curso(almacen, empresa_id: int, numero: str, ahora: datetime) -> dict | None:
    p = almacen.paciente_por_telefono(empresa_id, numero)
    futuras = [c for c in almacen.citas_de_paciente(empresa_id, p["id"]) if c["estado"] in agenda.ACTIVAS and c["inicio"] > ahora] if p else []
    return min(futuras, key=lambda c: c["inicio"], default=None)


def por_pagar(almacen, empresa_id: int, numero: str, ahora: datetime) -> dict | None:
    """La reserva de la página a la que se le mandó el QR y todavía no mandó el comprobante."""
    cita = cita_en_curso(almacen, empresa_id, numero, ahora)
    return cita if cita and reservas.espera_comprobante(cita) else None


def parece_comprobante(tipo: str, texto: str) -> bool:
    """Una foto con un mensaje que no habla del pago («¿qué me recomiendas para esto?») no es el comprobante."""
    return tipo in ("image", "document") and (not texto.strip() or bool(_PAGO.search(reglas._plano(texto))))


def para_mostrar(cita: dict, zona: str) -> dict:
    return {"dia": reservas.texto_dia(cita["inicio"], zona), "hora": f"{cita['inicio'].astimezone(ZoneInfo(zona)):%H:%M}", "sede": cita["sede"]}


# ------------------------------------------------------------------ guardar
def leer(datos: dict) -> tuple[dict, str]:
    """(lo que llenó, qué falta)."""
    limpio = lambda k, largo: " ".join("".join(c if c.isprintable() else " " for c in str(datos.get(k) or "")).split())[:largo]  # noqa: E731
    p = {"turno": limpio("turno", 100), "nombre": limpio("nombre", 40), "apellido": limpio("apellido", 40), "correo": limpio("correo", 120),
         "motivo": limpio("motivo", 90), "cambiar": datos.get("cambiar") is True}
    if len(p["nombre"]) < 2 or len(p["apellido"]) < 2:
        return p, "falta_nombre"
    if p["correo"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", p["correo"]):
        return p, "correo"
    return p, "" if datos.get("acepta") is True else "falta_aceptar"


def leer_mensaje(texto: str, empresa: dict, zona: str) -> dict | None:
    """El WhatsApp que arma la página para quien llegó sin su enlace."""
    m = _MENSAJE.search(texto or "")
    if not m:
        return None
    try:
        dia = datetime.strptime(m["fecha"], "%d/%m/%Y").date()
    except ValueError:
        return None
    inicio = reglas.momento_local(dia, m["hora"], zona)
    lista = [x.strip(" •\t") for x in m["lista"].splitlines() if x.strip(" •\t")]
    return {"turno": reservas.turno_id(inicio, m["sede"].strip(), zona), "nombre": m["nombre"].strip(), "apellido": "", "correo": "",
            "motivo": ", ".join(lista)[:90], "cambiar": "es para cambiar mi cita" in texto.casefold()} if inicio else None


def confirma_sola(empresa: dict, sede: str) -> bool:
    return any(x.strip() and x.strip().casefold() in sede.casefold() for x in str(empresa.get("web_confirma") or "").split(","))


def guardar(almacen, empresa: dict, numero: str, p: dict, ahora: datetime, zona: str) -> dict:
    """La cita en la agenda. {"ok", "cita", "nueva", "paga"} o el motivo por el que no se pudo."""
    with agenda.candado(empresa["id"]):
        eid = empresa["id"]
        actual = cita_en_curso(almacen, eid, numero, ahora)
        if actual and not p["cambiar"]:
            return {"ok": False, "motivo": "ya_tiene", "cita": para_mostrar(actual, zona)}
        if actual and (actual["adelanto"] or actual["comprobante_id"]) and actual["inicio"] - ahora < timedelta(hours=reservas.HORAS_PARA_REPROGRAMAR):
            return {"ok": False, "motivo": "menos_de_24_horas", "cita": para_mostrar(actual, zona)}
        inicio, sede = reservas.leer_turno_id(p["turno"], zona)
        sede = next((s for s in agenda.sedes(empresa) if s.casefold() == (sede or "").casefold()), sede)
        if problema := reservas._turno_valido(almacen, empresa, inicio, sede, ahora, zona, salvo_id=actual["id"] if actual else None, anticipacion=SIN_ESPERA):
            return {"ok": False, "motivo": problema}
        completo = f"{p['nombre']} {p['apellido']}".strip()
        paciente = almacen.paciente_por_telefono(eid, numero)
        nuevo = reservas.es_paciente_nuevo(almacen, eid, paciente)
        servicio = p["motivo"] or (actual["servicio"] if actual else "") or "Valoración"
        if not paciente:
            paciente = almacen.crear_paciente(eid, completo, numero, ahora)
        elif reglas._plano(paciente["nombre"]).split()[:1] == reglas._plano(completo).split()[:1] or reglas._plano(paciente["nombre"]).startswith("paciente"):
            if len(completo) > len(paciente["nombre"]):
                paciente = almacen.actualizar_paciente(eid, paciente["id"], {"nombre": completo})
        else:
            servicio = f"{servicio} · para {completo}"  # el mismo teléfono, otra persona: la ficha no cambia de nombre
        minutos = int((empresa.get("agenda") or {}).get("duracion") or reglas.DURACION_POR_DEFECTO)
        pagado = bool(actual and (actual["adelanto"] or actual["comprobante_id"]))
        pago = (actual or {}).get("avisos", {}).get("pago", "")
        precio = reservas.precio_valoracion(empresa, sede)
        datos = {"inicio": inicio, "fin": inicio + timedelta(minutes=minutos), "sede": sede, "servicio": servicio[:120],
                 "avisos": {"para": inicio.isoformat(), "enviados": {}, "respuesta": "", "hora_del_paciente": True, **({"pago": pago} if pago else {})}}
        if not pagado:
            datos["estado"] = "confirmada" if confirma_sola(empresa, sede) else agenda.POR_CONFIRMAR
            datos["adelanto_pedido"] = reservas.adelanto_de(empresa, precio) if nuevo and precio else 0
            datos["reserva_vence"] = None  # no se cancela sola si no paga
        cita = almacen.actualizar_cita(eid, actual["id"], datos, ahora) if actual else \
            almacen.crear_cita(eid, {**datos, "paciente_id": paciente["id"], "origen": "bot"}, ahora)
        return {"ok": True, "cita": cita, "nueva": not actual, "paga": nuevo and not pagado}


def anotar_correo(almacen, empresa_id: int, numero: str, correo: str) -> None:
    tarjeta = almacen.contacto_por_numero(empresa_id, numero)
    if correo and tarjeta and correo not in (tarjeta.get("notas") or ""):
        almacen.actualizar_contacto(empresa_id, tarjeta["id"], {"notas": "\n".join(x for x in (tarjeta.get("notas"), f"Correo: {correo}") if x)})


# ------------------------------------------------------------------ lo que se le escribe por WhatsApp
def _hasta(cita: dict, ahora: datetime, zona: str) -> str:
    """Un día antes de la cita; si ya no hay un día antes, lo más pronto."""
    faltan = (reglas.dia_local(cita["inicio"], zona) - reglas.dia_local(ahora, zona)).days
    if faltan <= 0:
        return "antes de venir"
    return "hoy mismo" if faltan == 1 else f"hasta el {reservas.texto_dia(cita['inicio'] - timedelta(days=1), zona)}"


def texto(empresa: dict, r: dict, ahora: datetime, zona: str, con_qr: bool) -> str:
    c = para_mostrar(r["cita"], zona)
    usted, dueno = reglas.trato(empresa) == "usted", empresa.get("dueno_nombre") or "la doctora"
    su = "su" if usted else "tu"
    sede = (avisos.sede_de(empresa, c["sede"]) or {}).get("nombre") or c["sede"]  # «Top Center», aunque la agenda diga «TOP CENTER»
    cuando = f"{c['dia']} a las {c['hora']}" + (f" en {sede}" if sede else "")
    de_quien = (r["cita"]["paciente_nombre"].split() or [""])[0]
    hola = f"¡Listo, {de_quien[:1].upper()}{de_quien[1:]}!" if de_quien else "¡Listo!"
    if r["cita"]["estado"] == agenda.POR_CONFIRMAR:
        partes = [f"{hola} Anoté {su} reserva: {cuando}. {dueno[:1].upper()}{dueno[1:]} la confirma por aquí."]
    else:
        partes = [f"{hola} {su.capitalize()} cita quedó agendada: {cuando}."]
    if r["paga"] and con_qr:
        monto = r["cita"]["adelanto_pedido"]
        partes.append(f"Para asegurarla, {'pague' if usted else 'paga'} {f'Bs {monto:g}' if monto else 'la consulta'} con el QR que {'le' if usted else 'te'} mando, "
                      f"{_hasta(r['cita'], ahora, zona)}, y {'mande' if usted else 'manda'} la foto del comprobante por este chat.")
    return "\n\n".join(partes)
