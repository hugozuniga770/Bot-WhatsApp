"""Arma la aplicacion: webhook de cada empresa, panel y enlaces de alta.

Las dependencias externas (almacen, Meta, Claude, verificaciones, reloj) se
pueden reemplazar al crear la app: asi los tests no tocan la red.
"""
import hmac
import json
import logging
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from flask import Blueprint, Flask, abort, current_app, redirect, render_template, request, send_from_directory, url_for
from werkzeug.middleware.proxy_fix import ProxyFix

from . import app_android, marca, reglas
from .almacen import BaseDeDatosNoDisponible
from .cifrado import Cifrador, ClaveIncorrecta
from .config import cargar

log = logging.getLogger("bot")


def _en_hilo(funcion, *args):
    threading.Thread(target=funcion, args=args, daemon=True).start()


@dataclass
class Contexto:
    config: object
    almacen: object
    cifrador: Cifrador
    servicios: object
    verificador: object
    ejecutar: object
    reloj: object
    conector: object = None  # v3.3: conexión guiada de Messenger e Instagram
    registro: object = None  # v3.4: coexistencia del número del WhatsApp Business
    notificador: object = None  # v3.26: notificaciones del panel en el celular

    def ahora(self) -> datetime:
        return self.reloj()


def ctx() -> Contexto:
    return current_app.extensions["bot"]


# ------------------------------------------------------------------ webhook por empresa
webhook = Blueprint("webhook", __name__)


def _atender_seguro(contexto: Contexto, empresa_id: int, msg):
    try:
        empresa = contexto.almacen.empresa(empresa_id)  # siempre la version mas nueva
        resultado = contexto.servicios.atender(empresa, msg, contexto.ahora())
        log.info("[%s] mensaje %s de %s: %s", empresa["slug"], msg.tipo, reglas.ocultar_numero(msg.numero), resultado)
    except Exception:
        log.exception("Error inesperado atendiendo un mensaje de la empresa %s", empresa_id)


def _registrar_falla_segura(contexto: Contexto, empresa_id: int, falla):
    try:
        empresa = contexto.almacen.empresa(empresa_id)
        resultado = contexto.servicios.registrar_falla(empresa, falla, contexto.ahora())
        log.warning("[%s] Meta no pudo entregar un mensaje a %s (código %s): %s",
                    empresa["slug"], reglas.ocultar_numero(falla.numero), falla.codigo, resultado)
    except Exception:
        log.exception("Error inesperado registrando un mensaje no entregado de la empresa %s", empresa_id)


def _registrar_entrega_segura(contexto: Contexto, empresa_id: int, mensaje_id: str):
    try:
        contexto.servicios.registrar_entrega(contexto.almacen.empresa(empresa_id), mensaje_id, contexto.ahora())
    except Exception:
        log.exception("Error inesperado al salir del descanso de la empresa %s", empresa_id)


def _token_correcto(recibido: str | None, esperado: str | None) -> bool:
    """Compara sin filtrar por el tiempo de respuesta cuántas letras coinciden."""
    return bool(recibido and esperado) and hmac.compare_digest(recibido.encode(), esperado.encode())


@webhook.get("/webhook/<slug>")
def verificar(slug):
    # Meta manda el token en la dirección (?hub.verify_token=...), y Render anota las
    # direcciones en sus registros. Por eso el panel deja cambiarlo (D-24).
    c = ctx()
    empresa = c.almacen.empresa_por_slug(slug) or abort(404)
    if request.args.get("hub.mode") == "subscribe" and _token_correcto(request.args.get("hub.verify_token"),
                                                                      empresa.get("verify_token")):
        c.almacen.marcar_actividad(empresa["id"], "webhook", c.ahora())
        c.almacen.registrar_evento(empresa["id"], "webhook", "Meta verificó el webhook.", c.ahora())
        return request.args.get("hub.challenge", ""), 200
    log.warning("[%s] verificacion del webhook con token incorrecto", slug)
    return "Token incorrecto", 403


@webhook.post("/webhook/<slug>")
def recibir(slug):
    c = ctx()
    empresa = c.almacen.empresa_por_slug(slug) or abort(404)
    try:
        secreto = c.cifrador.descifrar(empresa.get("meta_app_secret_cif", ""))
    except ClaveIncorrecta:
        log.error("[%s] no se puede leer el App Secret (CLAVE_MAESTRA distinta)", slug)
        abort(403)
    if not reglas.firma_valida(request.get_data(), request.headers.get("X-Hub-Signature-256"), secreto):
        log.warning("[%s] peticion con firma invalida; se ignora", slug)
        abort(403)
    c.almacen.marcar_actividad(empresa["id"], "webhook", c.ahora())
    datos = request.get_json(silent=True)
    if isinstance(datos, dict) and datos.get("object") in reglas.OBJETOS_SOCIALES:
        # Para que la pantalla Canales muestre si llegan avisos de Messenger o Instagram
        c.almacen.marcar_actividad(empresa["id"], f"webhook_{reglas.OBJETOS_SOCIALES[datos['object']]}", c.ahora())
    # Solo los avisos de las cuentas de esta empresa: si la app de Meta tiene otro número,
    # otra página u otro Instagram, sus mensajes también llegan aquí (BOT-RF-12, C-20).
    from .canales import cuentas_de
    cuentas = cuentas_de(empresa)
    mensajes, fallas = reglas.extraer_mensajes(datos, cuentas), reglas.extraer_fallas(datos, cuentas)
    ajenos = len(reglas.extraer_mensajes(datos)) - len(mensajes) + len(reglas.extraer_fallas(datos)) - len(fallas)
    if ajenos:
        log.warning("[%s] %s aviso(s) de otra cuenta de Meta ignorado(s)", slug, ajenos)
    for msg in mensajes:
        c.ejecutar(_atender_seguro, c, empresa["id"], msg)
    for falla in fallas:
        c.ejecutar(_registrar_falla_segura, c, empresa["id"], falla)
    # v3.34: si el bot descansa porque Meta no entregaba, que llegue su saludo de prueba lo despierta
    prueba = ((empresa.get("descanso") or {}).get("prueba") or {}).get("id")
    if prueba and prueba in reglas.extraer_entregas(datos, cuentas):
        c.ejecutar(_registrar_entrega_segura, c, empresa["id"], prueba)
    # v3.4, coexistencia: lo que la dueña escribe desde el celular, el historial, los contactos y los avisos
    for eco in reglas.extraer_ecos(datos, cuentas):
        c.ejecutar(_registrar_eco_seguro, c, empresa["id"], eco)
    for aviso in reglas.extraer_avisos_coexistencia(datos, cuentas):
        c.ejecutar(_registrar_aviso_seguro, c, empresa["id"], aviso)
    # v3.5: tarjetas de clientes con los contactos del celular y el historial de 6 meses
    agenda, historial = reglas.extraer_agenda(datos, cuentas), reglas.extraer_historial(datos, cuentas)
    if agenda or historial:
        c.ejecutar(_registrar_tarjetas_seguro, c, empresa["id"], agenda, historial)
    return "ok", 200


def _registrar_tarjetas_seguro(contexto: Contexto, empresa_id: int, agenda: list, historial: list):
    try:
        empresa = contexto.almacen.empresa(empresa_id)
        if agenda:
            contexto.servicios.registrar_agenda(empresa, agenda, contexto.ahora())
        if historial:
            n = contexto.servicios.registrar_historial(empresa, historial, contexto.ahora())
            log.info("[%s] historial: %s chat(s) pasaron a tarjetas de clientes", empresa["slug"], n)
    except Exception:
        log.exception("Error inesperado guardando tarjetas de clientes de la empresa %s", empresa_id)


def _registrar_eco_seguro(contexto: Contexto, empresa_id: int, eco):
    try:
        empresa = contexto.almacen.empresa(empresa_id)
        resultado = contexto.servicios.registrar_eco(empresa, eco, contexto.ahora())
        log.info("[%s] respuesta a mano desde el celular a %s: %s", empresa["slug"], reglas.ocultar_numero(eco.cliente), resultado)
    except Exception:
        log.exception("Error inesperado registrando una respuesta a mano de la empresa %s", empresa_id)


def _registrar_aviso_seguro(contexto: Contexto, empresa_id: int, aviso: dict):
    try:
        empresa = contexto.almacen.empresa(empresa_id)
        contexto.servicios.registrar_aviso_coexistencia(empresa, aviso, contexto.ahora())
    except Exception:
        log.exception("Error inesperado registrando un aviso de coexistencia de la empresa %s", empresa_id)


@webhook.get("/salud")
def salud():
    return "ok", 200


def firma_de(secreto: str, texto: str) -> str:
    """Firma corta de las direcciones de imágenes del bot (no se pueden adivinar ni recorrer)."""
    import hashlib
    import hmac
    return hmac.new(secreto.encode(), texto.encode(), hashlib.sha256).hexdigest()[:24]


@webhook.get("/img/<slug>/<int:aid>")
def imagen_del_bot(slug, aid):
    """Las imágenes que arma el bot (carta de precios, v3.6). Públicas con firma: Meta las baja para mandarlas."""
    import hmac
    c = ctx()
    empresa = c.almacen.empresa_por_slug(slug) or abort(404)
    if not hmac.compare_digest(request.args.get("f", ""), firma_de(c.config.secret_key, f"{empresa['id']}:{aid}")):
        abort(404)
    archivo = c.almacen.archivo(empresa["id"], aid)
    if not archivo or archivo["tipo"] != "imagen_bot":
        abort(404)
    respuesta = respuesta_de_archivo(archivo["datos"], f"servicios-{slug}")
    respuesta.headers["Cache-Control"] = "public, max-age=86400"
    return respuesta


@webhook.get("/pago/<slug>/qr")
def qr_de_pago(slug):
    """El QR de cobro del negocio. Es público a propósito: WhatsApp lo baja para mandárselo al paciente."""
    from flask import Response

    from . import reservas
    c = ctx()
    empresa = c.almacen.empresa_por_slug(slug) or abort(404)
    qr_id = reservas.cobro(empresa)["qr_id"]
    archivo = c.almacen.archivo(empresa["id"], int(qr_id)) if qr_id else None
    if not archivo or archivo["tipo"] != "qr":
        abort(404)
    respuesta = respuesta_de_archivo(archivo["datos"], f"qr-{slug}")
    respuesta.headers["Cache-Control"] = "public, max-age=300"
    return respuesta


def respuesta_de_archivo(datos: bytes, nombre: str):
    """Devuelve un archivo guardado (QR o comprobante) sin dejar que ejecute nada.

    El tipo sale de los bytes (reglas.tipo_de_archivo), nunca del dato guardado: si no es
    una foto o un PDF, 404. Las fotos se muestran con una política que prohíbe scripts
    (sandbox); los PDF se descargan.
    """
    from flask import Response
    tipo = reglas.tipo_de_archivo(datos)
    if not tipo:
        abort(404)
    respuesta = Response(datos, mimetype=tipo)
    forma = "attachment" if tipo == "application/pdf" else "inline"
    respuesta.headers["Content-Disposition"] = f'{forma}; filename="{nombre}.{reglas.EXTENSIONES[tipo]}"'
    respuesta.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
    return respuesta


def _canales_en_texto(empresa: dict) -> dict:
    """Para las páginas legales: 'WhatsApp', 'WhatsApp y Messenger', 'WhatsApp, Messenger e Instagram'."""
    from .canales import canales_conectados
    nombres = [reglas.NOMBRES_CANAL[c] for c in canales_conectados(empresa)]
    if len(nombres) == 1:
        texto = nombres[0]
    else:
        union = "e" if nombres[-1].lower().startswith(("i", "hi")) else "y"  # "e Instagram", no "y Instagram"
        texto = f"{', '.join(nombres[:-1])} {union} {nombres[-1]}"
    return {"canales": nombres, "canales_texto": texto, "con_redes": len(nombres) > 1}


@webhook.get("/privacidad/<slug>")
def privacidad(slug):
    """Política de privacidad de una empresa (Meta la pide para publicar la app y para la revisión
    de los permisos de Messenger e Instagram)."""
    from flask import render_template
    empresa = ctx().almacen.empresa_por_slug(slug) or abort(404)
    return render_template("privacidad.html", empresa=empresa, **_canales_en_texto(empresa))


@webhook.get("/eliminar-datos/<slug>")
def eliminar_datos(slug):
    """Instrucciones para borrar los datos (Meta las pide para publicar la app)."""
    from flask import render_template
    empresa = ctx().almacen.empresa_por_slug(slug) or abort(404)
    return render_template("eliminar_datos.html", empresa=empresa, **_canales_en_texto(empresa))


@webhook.get("/salud/base")
def salud_base():
    """Comprueba (y despierta) la base. El formulario la llama antes de guardar."""
    ctx().almacen.ping()
    return {"ok": True}, 200


@webhook.get("/sw.js")
def trabajador():
    """Lo que recibe las notificaciones en el celular. Va en la raíz para que sirva en /negocio y en /panel."""
    respuesta = current_app.send_static_file("sw.js")
    respuesta.headers["Cache-Control"] = "no-cache"
    return respuesta


@webhook.get("/.well-known/assetlinks.json")
def enlaces_de_las_apps():
    """v3.45: le dice a Android qué apps son dueñas de esta dirección (BOT-RF-128)."""
    return app_android.permisos()


@webhook.get("/marca/<slug>/<int:aid>.png")
def imagen_de_marca(slug, aid):
    """v3.45: el logo o el ícono en uso de ese negocio. Se ve sin entrar, así que no sirve ningún otro archivo guardado."""
    e = ctx().almacen.empresa_por_slug(slug) or abort(404)
    m = e.get("marca") or {}
    if aid not in (m.get("logo_id"), m.get("icono_id")):
        abort(404)
    a = ctx().almacen.archivo(e["id"], aid) or abort(404)
    r = current_app.response_class(a["datos"], mimetype="image/png")
    r.cache_control.public, r.cache_control.max_age, r.cache_control.immutable = True, 31536000, True  # otro logo es otro número
    return r


@webhook.get("/app/<slug>")
def instalar(slug):
    """v3.45: cómo instalar la app del negocio, en Android y en iPhone. v3.48: y la del administrador, en /app/panel."""
    m = marca.PANEL if slug == "panel" else marca.de(ctx().almacen.empresa_por_slug(slug)) or abort(404)
    agente = request.headers.get("User-Agent", "")
    return render_template("instalar.html", marca=m, tonos=marca.tonos(m), fuentes_de=marca.FUENTES, apk=app_android.de(slug),
                           celular="iphone" if "iPhone" in agente or "iPad" in agente else "android" if "Android" in agente else "")


@webhook.get("/app/<slug>.apk")
def bajar_app(slug):
    a = app_android.de(slug) or abort(404)
    return send_from_directory(app_android.CARPETA, a["archivo"], mimetype="application/vnd.android.package-archive", as_attachment=True)


@webhook.get("/app-<cual>.webmanifest")
def manifiesto(cual):
    """Para agregar el panel a la pantalla de inicio como una app (en iPhone hace falta para las notificaciones)."""
    inicios = {"negocio": ("Mi agenda", "/negocio/"), "panel": (marca.PANEL["nombre"], "/panel/")}
    if cual not in inicios:
        abort(404)
    nombre, inicio = inicios[cual]
    slug = request.args.get("negocio")
    m = marca.PANEL if cual == "panel" else marca.de(ctx().almacen.empresa_por_slug(slug)) if slug else None
    if m:  # v3.45: con el nombre, los colores y el ícono del negocio
        fondo, icono = marca.tonos(m)["fondo"], m["icono"] or url_for("static", filename="icono-512.png")
        return current_app.response_class(json.dumps({
            "name": m["nombre"], "short_name": m["nombre"], "id": inicio, "start_url": inicio if cual == "panel" else f"{inicio}?negocio={slug}", "scope": "/", "lang": "es",
            "display": "standalone", "background_color": fondo, "theme_color": fondo,
            "icons": [{"src": icono, "sizes": "512x512", "type": "image/png", "purpose": p} for p in ("any", "maskable")],
        }, ensure_ascii=False), mimetype="application/manifest+json")
    return current_app.response_class(json.dumps({
        "name": nombre, "short_name": nombre, "id": inicio, "start_url": inicio, "scope": "/", "lang": "es", "display": "standalone",
        "background_color": "#EEF1EC", "theme_color": "#17302B",
        "icons": [{"src": url_for("static", filename=f"icono-{lado}.png"), "sizes": f"{lado}x{lado}", "type": "image/png",
                   "purpose": "any maskable"} for lado in (192, 512)],
    }, ensure_ascii=False), mimetype="application/manifest+json")


CONTACTO_PROVEEDOR = "59169246105"


@webhook.get("/automatizaciones")
def proveedor_inicio():
    """Página pública del negocio de Hugo (Hugo Zuniga Automatizaciones), para la verificación del
    negocio y la revisión de la app de Meta como Tech Provider (BOT-RF-88)."""
    return render_template("proveedor/inicio.html", contacto=CONTACTO_PROVEEDOR)


@webhook.get("/automatizaciones/privacidad")
def proveedor_privacidad():
    """Política de privacidad del proveedor (la de cada empresa sigue en /privacidad/<slug>)."""
    return render_template("proveedor/privacidad.html", contacto=CONTACTO_PROVEEDOR)


@webhook.get("/")
def raiz():
    return redirect(url_for("panel.inicio"))


# ------------------------------------------------------------------ armado
def _mantener_despierto(url_publica: str, cada_segundos: int = 600):
    """En el plan gratis, Render duerme el bot a los 15 min sin visitas y el primer mensaje tarda
    ~50 s. Cada 10 min el bot se visita a sí mismo por la dirección pública (v3.6). Se apaga con
    MANTENER_DESPIERTO=0 (por ejemplo, en un plan pago, donde no hace falta)."""
    import time

    import requests
    while True:
        time.sleep(cada_segundos)
        try:
            requests.get(f"{url_publica}/salud", timeout=20)
        except requests.RequestException as e:
            log.warning("No se pudo visitar /salud para mantener despierto el bot: %s", e.__class__.__name__)


AL_ARRANCAR = 120  # segundos: cuando Render ya apagó la versión anterior


def _tareas_de_fondo(contexto, cada_minutos: int | None = None, vigilante=None):
    """Todas las tareas que tocan la base, juntas y cada 15 minutos (v3.21, C-47), para que Neon pueda dormir:
    liberar reservas vencidas (v3.1), ordenar tarjetas y aprender de la dueña (v3.5, v3.7), mandar los avisos
    de cita (v3.16) y, cada 6 horas, revisar cuántas horas gratis de Neon van.

    Antes los avisos corrían cada minuto y las reservas cada 5: la base nunca dormía y se agotaron las 100
    horas del mes. El aviso de 1 hora antes tiene una ventana de 40 minutos, así que no se pierde. Además
    cada mensaje que llega revisa las reservas de su empresa.
    """
    import time

    from . import vigilancia

    cada = (cada_minutos or vigilancia.minutos_tareas()) * 60
    vigilante = vigilante or vigilancia.VigilanteNeon()
    time.sleep(AL_ARRANCAR)
    _retomar_chats(contexto)
    while True:
        time.sleep(cada)
        _una_vuelta(contexto, vigilante)


def _retomar_chats(contexto) -> None:
    """v3.40: al reiniciar se pierden los avisos de «nadie contestó»: se revisa enseguida, sin esperar los 15 minutos."""
    try:
        empresas = [e for e in contexto.almacen.empresas() if e.get("estado") in ("activa", "revision") and (e.get("retomar_min") or e.get("sin_reservar"))]
    except Exception:
        log.exception("No se pudieron leer las empresas al arrancar")
        return
    for empresa in empresas:
        try:
            if empresa.get("retomar_min"):
                contexto.servicios.revisar_pendientes(empresa, contexto.ahora())
        except Exception:
            log.exception("Error al revisar los chats que nadie siguió")
        _preguntar_reservas(contexto, empresa)


def _preguntar_reservas(contexto, empresa: dict) -> None:
    """v3.47: por si un reinicio se comió los 5 minutos de quien recibió la página y no reservó."""
    for numero in list(empresa.get("sin_reservar") or {}):
        try:
            contexto.servicios.preguntar_por_la_reserva(empresa["id"], numero, contexto.ahora())
        except Exception:
            log.exception("No se pudo preguntar por la reserva a %s", reglas.ocultar_numero(numero))


def _una_vuelta(contexto, vigilante) -> None:
    from . import reservas

    try:
        empresas = [e for e in contexto.almacen.empresas() if e.get("estado") in ("activa", "revision")]
    except Exception:
        log.exception("No se pudieron leer las empresas para las tareas de fondo")
        return
    ahora = contexto.ahora()
    for empresa in empresas:
        try:
            if reservas.activo(empresa):
                contexto.servicios.vencer_reservas(empresa, ahora)
        except Exception:
            log.exception("Error al liberar reservas vencidas")
        try:
            if (empresa.get("avisos") or {}).get("activo"):
                contexto.servicios.enviar_avisos(empresa, ahora)
        except Exception:
            log.exception("Error al mandar avisos de cita")
        try:
            if (empresa.get("recordatorios") or {}).get("activo"):
                contexto.servicios.enviar_recordatorios(empresa, ahora)
        except Exception:
            log.exception("Error al mandar los recordatorios a la dueña")
        descansa = False
        try:
            if empresa.get("descansar"):
                descansa = contexto.servicios.revisar_descanso(empresa, ahora)
        except Exception:
            log.exception("Error al revisar si Meta ya entrega")
        try:
            if empresa.get("retomar_min"):
                contexto.servicios.revisar_pendientes(empresa, ahora)
        except Exception:
            log.exception("Error al revisar los chats que nadie siguió")
        try:
            if empresa.get("encargos"):
                contexto.servicios.recordar_encargos(contexto.almacen.empresa(empresa["id"]), ahora)
        except Exception:
            log.exception("Error al recordarle a quien no respondió")
        try:
            if empresa.get("tanda"):  # v3.52
                contexto.servicios.seguir_tanda(contexto.almacen.empresa(empresa["id"]), ahora)
        except Exception:
            log.exception("Error al seguir con los mensajes a varios pacientes")
        _preguntar_reservas(contexto, empresa)
        try:
            if empresa.get("anthropic_key_cif") and not descansa:  # v3.34: descansando no se gasta en Claude
                contexto.servicios.clasificar_pendientes(empresa, ahora)
                contexto.servicios.aprender(empresa, ahora)  # v3.7
        except Exception:
            log.exception("Error al ordenar tarjetas de clientes o al aprender de la dueña")
    try:
        vigilante.revisar(contexto, ahora)
    except Exception:
        log.exception("Error al revisar el uso de Neon")


def crear_app(config=None, almacen=None, servicios=None, verificador=None, ejecutar=None, reloj=None, tareas=None,
              conector=None, registro=None, notificador=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config_venia_del_entorno = config is None
    if config is None:
        load_dotenv()
        config = cargar()

    from .almacen import crear_almacen
    from .asistente import Asistente
    from .canales import Conector, Mensajeria, Messenger, config_de
    from .coexistencia import Registro
    from .manual import componer
    from .notificaciones import Notificador
    from .servicios import ESPERA_RAFAGA, Servicios
    from .verificaciones import Verificador
    from .whatsapp import WhatsApp
    from .empresas import secretos_de

    cifrador = Cifrador(config.clave_maestra)
    almacen = almacen or crear_almacen(config)
    notificador = notificador or Notificador(config.secret_key, config.url_publica or "https://bots-whatsapp.invalid")
    if servicios is None:
        def fabrica_whatsapp(empresa):
            # v3.3: devuelve una Mensajeria que manda cada mensaje por su canal (WhatsApp,
            # Messenger o Instagram). Tiene los mismos métodos que WhatsApp.
            s = secretos_de(empresa, cifrador)
            whatsapp = WhatsApp(s["whatsapp_token"], empresa.get("phone_number_id", ""), config.graph_version)
            messenger = None
            pagina = config_de(empresa)["pagina_id"]
            if pagina and empresa.get("pagina_token_cif"):
                messenger = Messenger(pagina, cifrador.descifrar(empresa["pagina_token_cif"]), config.graph_version)
            return Mensajeria(whatsapp, messenger)

        def fabrica_asistente(empresa):
            s = secretos_de(empresa, cifrador)
            return Asistente(s["anthropic_key"], empresa.get("modelo") or reglas.MODELO_POR_DEFECTO,
                             componer(config.plantilla_manual, empresa))

        def fabrica_clasificador(empresa):
            from .clientes import CLASIFICADOR_SISTEMA
            s = secretos_de(empresa, cifrador)
            # v3.8: ordenar tarjetas y aprender son tareas cortas de fondo: van con el modelo económico
            return Asistente(s["anthropic_key"], reglas.MODELO_ECONOMICO,
                             CLASIFICADOR_SISTEMA.format(negocio=empresa.get("nombre", "")), max_tokens=300, razonar=False)

        def fabrica_economica(empresa):
            # v3.8.3: aprender de las respuestas de la dueña: con el manual (para no repetir) y modelo económico
            s = secretos_de(empresa, cifrador)
            return Asistente(s["anthropic_key"], reglas.MODELO_ECONOMICO, componer(config.plantilla_manual, empresa))

        def fabrica_agenda(empresa):
            # v3.35: contesta a la dueña sobre su agenda, sin el manual con el que atiende a los pacientes
            from .preguntas import sistema
            s = secretos_de(empresa, cifrador)
            return Asistente(s["anthropic_key"], reglas.MODELO_ECONOMICO, sistema(empresa), max_tokens=1500, razonar=False)

        def fabrica_ordenes(empresa):
            # v3.46: «Mi bot» hace lo que la dueña le cuenta. Solo este chat va con Sonnet (pedido de Hugo)
            from .ordenes import MODELO, VUELTAS, sistema
            s = secretos_de(empresa, cifrador)
            return Asistente(s["anthropic_key"], MODELO, sistema(empresa), max_tokens=3000, vueltas=VUELTAS)

        def fabrica_transcriptor(empresa):
            from .audios import Transcriptor
            clave = cifrador.descifrar(empresa.get("groq_key_cif", ""))
            return Transcriptor(clave) if clave else None

        def programar(minutos, empresa_id, numero, que="retomar_chat"):
            # v3.36: si en este rato nadie siguió la charla, contesta el bot. Si se reinicia antes, lo hace la tarea de fondo
            def seguir():
                try:
                    getattr(servicios, que)(empresa_id, numero, app.extensions["bot"].ahora())
                except Exception:
                    log.exception("No se pudo seguir la charla con %s", reglas.ocultar_numero(numero))
            hilo = threading.Timer(minutos * 60 + 1, seguir)
            hilo.daemon = True
            hilo.start()

        servicios = Servicios(almacen, fabrica_whatsapp, fabrica_asistente, config.zona_horaria, config.url_publica,
                              fabrica_clasificador=fabrica_clasificador, fabrica_economica=fabrica_economica,
                              firmar=lambda texto: firma_de(config.secret_key, texto),
                              espera_rafaga=ESPERA_RAFAGA, notificador=notificador, fabrica_transcriptor=fabrica_transcriptor,
                              fabrica_agenda=fabrica_agenda, programar=programar, fabrica_ordenes=fabrica_ordenes, reloj=reloj)

    app = Flask(__name__)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.config.update(
        SECRET_KEY=config.secret_key,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=config.cookie_segura,
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
    )
    app.extensions["bot"] = Contexto(
        config=config, almacen=almacen, cifrador=cifrador, servicios=servicios,
        verificador=verificador or Verificador(config.graph_version),
        ejecutar=ejecutar or _en_hilo,
        reloj=reloj or (lambda: datetime.now(timezone.utc)),
        conector=conector or Conector(config.graph_version),
        registro=registro or Registro(config.graph_version),
        notificador=notificador,
    )

    from .panel import panel
    from .alta import alta
    from .negocio import negocio
    from .web_publica import web_publica
    from .formato import registrar_filtros

    app.register_blueprint(webhook)
    app.register_blueprint(panel)
    app.register_blueprint(alta)
    app.register_blueprint(negocio)
    app.register_blueprint(web_publica)
    registrar_filtros(app)

    @app.errorhandler(BaseDeDatosNoDisponible)
    def base_no_disponible(error):
        # 503 (y no 500): Meta reintenta los avisos más tarde, y en el panel se explica qué pasó.
        log.error("Base de datos no disponible en %s %s", request.method, request.path)
        if request.path.startswith(("/webhook", "/salud")) or request.is_json or "/probar/" in request.path or request.path.endswith("/webhook"):
            return {"error": "La base de datos no respondió. Vuelve a intentar en un minuto."}, 503
        from flask import render_template
        return render_template("aviso.html", titulo="La base de datos no respondió",
                               texto="Puede pasar si estuvo un rato sin uso y está despertando. Espera un minuto y vuelve a cargar la página. Lo que escribiste en el formulario se guarda en este navegador (sin las llaves)."), 503

    @app.after_request
    def cabeceras(respuesta):
        respuesta.headers["X-Content-Type-Options"] = "nosniff"
        respuesta.headers["X-Frame-Options"] = "DENY"
        respuesta.headers["Referrer-Policy"] = "no-referrer"
        if "Content-Security-Policy" not in respuesta.headers:  # los archivos traen una más estricta
            respuesta.headers["Content-Security-Policy"] = (
                "default-src 'self'; style-src 'self' https://fonts.googleapis.com; "
                "font-src https://fonts.gstatic.com; img-src 'self' data:; script-src 'self'; "
                "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
            )
        if request.path.startswith(("/panel", "/alta", "/negocio")):
            respuesta.headers["Cache-Control"] = "no-store"
        return respuesta

    if tareas if tareas is not None else (config_venia_del_entorno):
        from .encendido import encender
        try:
            encender(almacen, app.extensions["bot"].ahora())
        except Exception:
            log.exception("No se pudo encender lo pedido al publicar")
        threading.Thread(target=_tareas_de_fondo, args=(app.extensions["bot"],), daemon=True).start()
        if config.url_publica and os.environ.get("MANTENER_DESPIERTO", "1") != "0":
            threading.Thread(target=_mantener_despierto, args=(config.url_publica,), daemon=True).start()

    return app
