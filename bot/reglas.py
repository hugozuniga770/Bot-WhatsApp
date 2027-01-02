"""Reglas del bot y del panel.

Todas son funciones puras: no usan la red, ni la base de datos, ni el reloj.
La hora (`ahora`, `hoy`) siempre llega como parametro, asi los tests deciden la hora.
"""
import hashlib
import hmac
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

# El asistente escribe esta marca cuando hay que pasarle el chat a la duena.
MARCA_HUMANO = "[PASAR_A_HUMANO]"
MARCA_PACIENTE = "[PACIENTE_ANTIGUO]"  # v3.10: ya es paciente: la dueña le escribe y el bot no le vuelve a responder
DIAS_PACIENTE = 3650                   # «para siempre»: se reactiva borrando el chat en el panel

# Precios por millon de tokens (USD), de platform.claude.com/docs/en/about-claude/pricing
# consultados el 07/11/2026. Se pueden cambiar por empresa desde el panel.
PRECIOS = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}
# v3.8: los modelos que cada empresa puede elegir en su formulario (precios por millón de tokens,
# platform.claude.com/docs/en/about-claude/models/overview, consultada el 28/11/2026). El costo por
# 100 respuestas es una estimación con un manual de unos 8.000 tokens sin caché y 150 de respuesta.
MODELOS = (
    ("claude-sonnet-5-5", "Claude Sonnet 5.5", "Recomendado: entiende bien el contexto y responde rápido."),
    ("claude-haiku-5-5", "Claude Haiku 5.5", "El más económico (unas 20 veces menos que Sonnet); piensa antes de responder en los mensajes difíciles."),
)  # v3.26: Opus ya no se ofrece (Hugo, 27/12/2026: «jamás va a ser necesario»); quien ya lo tenga lo sigue usando


def costo_cada_100(modelo: str, entrada: int = 8000, salida: int = 150) -> float | None:
    """USD aproximados por cada 100 respuestas (sin contar la caché, que lo baja)."""
    if modelo not in PRECIOS:
        return None
    pe, ps = PRECIOS[modelo]
    return round(100 * (entrada * pe + salida * ps) / 1_000_000, 2)
# v3.8: Sonnet por defecto (entiende mejor el contexto que Haiku: pacientes, anuncios, fotos).
MODELO_POR_DEFECTO = "claude-sonnet-5-5"
MODELO_ECONOMICO = "claude-haiku-5-5"  # para ordenar tarjetas y aprender (tareas cortas de fondo)

# Haiku 5.5 trae el razonamiento (thinking) encendido por defecto. Para responder
# WhatsApp no hace falta: apagarlo da respuestas mas rapidas y mas baratas, y evita
# que el pensamiento se coma el limite de tokens. Fuente: platform.claude.com/docs/en/
# build-with-claude/thinking (consultada el 08/11/2026). En Sonnet 5.5 "disabled" da
# error 400, por eso solo se aplica a los modelos de esta lista.
MODELOS_SIN_RAZONAMIENTO = ("claude-haiku-5-5",)
# Sonnet 5.5 no deja apagar el razonamiento, pero con "between_tools" no piensa antes de
# responder (solo entre herramientas) y con esfuerzo "low" responde rápido, como pide un chat.
# Fuente: platform.claude.com/docs/en/build-with-claude/effort (consultada el 28/11/2026).
MODELOS_RAZONAMIENTO_ENTRE_HERRAMIENTAS = ("claude-sonnet-5-5",)
# Opus 5.5 razona siempre (no acepta apagarlo); con esfuerzo bajo responde más rápido.
MODELOS_SOLO_ESFUERZO = ("claude-opus-5-5",)
TOKENS_MINIMOS_CON_RAZONAMIENTO = 2000  # el razonamiento cuenta dentro de max_tokens


def opciones_de_modelo(modelo: str, razonar: bool = True) -> dict:
    """Parametros extra para la API segun el modelo.

    v3.8.4: Haiku 5.5 piensa en modo adaptativo con esfuerzo bajo: en los mensajes fáciles responde
    directo y en los difíciles piensa un poco antes (cuesta casi nada: la salida de Haiku es barata).
    Las tareas de fondo (ordenar tarjetas) van sin pensar (`razonar=False`).
    Fuente: platform.claude.com/docs/en/build-with-claude/extended-thinking (consultada el 03/12/2026)."""
    if modelo in MODELOS_SIN_RAZONAMIENTO:
        if not razonar:
            return {"thinking": {"type": "disabled"}}
        return {"thinking": {"type": "adaptive"}, "output_config": {"effort": "low"}}
    if modelo in MODELOS_RAZONAMIENTO_ENTRE_HERRAMIENTAS:
        return {"thinking": {"type": "between_tools"}, "output_config": {"effort": "low"}}
    if modelo in MODELOS_SOLO_ESFUERZO:
        return {"output_config": {"effort": "low"}}
    return {}


def tokens_maximos(modelo: str, pedidos: int, razonar: bool = True) -> int:
    """max_tokens para la API: con razonamiento hace falta más margen, aunque la respuesta sea corta."""
    if modelo in MODELOS_SIN_RAZONAMIENTO and not razonar:
        return pedidos
    return max(pedidos, TOKENS_MINIMOS_CON_RAZONAMIENTO)


# v3.8: lo que queda en el historial cuando el cliente manda algo que no es texto. Claude lo lee
# y responde UNA sola vez a toda la ráfaga (antes salía «solo puedo leer texto» por cada foto).
ENTRADAS_NO_TEXTO = {
    "image": "[Mandó una foto]",
    "video": "[Mandó un video; no puedes verlo]",
    "audio": "[Mandó un audio de voz; no puedes escucharlo]",
    "document": "[Mandó un archivo]",
    "sticker": "[Mandó un sticker]",
    "location": "[Mandó una ubicación]",
    "contacts": "[Mandó un contacto]",
}
TIPOS_SIN_RESPUESTA = ("reaction",)  # una reacción a un mensaje no se responde ni se guarda


def recortar(texto: str, largo: int) -> str:
    """En una sola línea y con puntos suspensivos si no entra."""
    t = re.sub(r"\s+", " ", str(texto or "")).strip()
    return t if len(t) <= largo else t[:largo - 1].rstrip() + "…"


def normalizar_texto(texto: str) -> str:
    """Para comparar dos mensajes: sin mayúsculas, espacios de más ni signos al final."""
    return re.sub(r"\s+", " ", str(texto or "")).strip().strip(".!¡?¿ ").casefold()


def entrada_de(tipo: str, texto: str, ve_videos: bool = False) -> str | None:
    """Lo que se guarda en el historial por este mensaje, o None si no se responde (una reacción)."""
    if tipo in TIPOS_SIN_RESPUESTA:
        return None
    texto = (texto or "").strip()
    if tipo == "text":
        return texto or None
    base = "[Mandó un video]" if tipo == "video" and ve_videos else ENTRADAS_NO_TEXTO.get(tipo, "[Mandó un mensaje que no se puede mostrar]")
    return f"{base[:-1]}, con este texto: «{texto}»]" if texto else base


def nota_de_video(imagenes: int, dicho: str) -> str:
    """v3.33: lo que queda en la conversación de un video ya abierto; las imágenes las ve Claude una sola vez."""
    if not imagenes and not dicho:
        return "[El video no se pudo abrir; no puedes verlo]"
    ve = "no se pudo ver la imagen"
    if imagenes:
        ve = (f"van {imagenes} imágenes suyas, de principio a fin" if imagenes > 1 else "va una imagen suya") + ", antes de las fotos"
    return f"[Del video: {ve}. " + (f"En el video se oye: «{dicho}»]" if dicho else "No se entiende que alguien hable]")


# ---------------------------------------------------------------- mensajes de Meta

@dataclass(frozen=True)
class MensajeEntrante:
    id: str
    numero: str
    tipo: str
    texto: str = ""
    media_id: str = ""  # foto o documento (por ejemplo, un comprobante de pago)
    nombre: str = ""    # nombre de perfil de WhatsApp de quien escribe (para su tarjeta, v3.5)
    anuncio: str = ""   # si llegó desde un anuncio de Meta (clic a WhatsApp): título y texto del anuncio (v3.7)
    enviado: int = 0    # v3.25: cuándo lo mandó la persona (segundos Unix, del aviso de Meta); 0 si no vino
    voz: bool = False   # v3.30: era un audio y `texto` es lo que dice


def _es_ajena(cuentas: dict | None, canal: str, recibida) -> bool:
    """True si el aviso es de otra cuenta de Meta (otro número, otra página, otro Instagram).

    Solo se compara cuando la empresa tiene esa cuenta configurada y el aviso dice a cuál va.
    """
    esperada = str((cuentas or {}).get(canal) or "")
    recibida = str(recibida or "")
    return bool(esperada and recibida and esperada != recibida)


def _numero_del_aviso(valor: dict) -> str:
    return str(((valor.get("metadata") or {}) if isinstance(valor, dict) else {}).get("phone_number_id") or "")


def texto_de_anuncio(referido) -> str:
    """'Título: … · Texto: … · Enlace: …' del anuncio de clic a WhatsApp (campo `referral`), o ''."""
    if not isinstance(referido, dict):
        return ""
    partes = []
    for clave, nombre in (("headline", "Título"), ("body", "Texto"), ("source_url", "Enlace")):
        valor = re.sub(r"\s+", " ", str(referido.get(clave) or "")).strip()
        if valor:
            partes.append(f"{nombre}: {valor[:200]}")
    return " · ".join(partes)[:500] or ("Anuncio de Meta" if referido.get("source_type") else "")


def extraer_mensajes(payload, cuentas: dict | None = None) -> list[MensajeEntrante]:
    """Saca los mensajes de clientes del JSON que manda Meta.

    Ignora los avisos de estado (enviado, entregado, leido), que llegan
    al mismo webhook pero no son mensajes.

    `cuentas` ({"whatsapp": phone_number_id, "messenger": página, "instagram": id de Instagram})
    deja afuera los avisos de otras cuentas que comparten la misma app de Meta (BOT-RF-12, C-20).
    """
    mensajes = []
    if not isinstance(payload, dict):
        return mensajes
    if payload.get("object") in OBJETOS_SOCIALES:
        return _extraer_sociales(payload, cuentas)
    for entrada in payload.get("entry") or []:
        for cambio in entrada.get("changes") or []:
            if cambio.get("field", "messages") != "messages":
                continue
            valor = cambio.get("value") or {}
            if _es_ajena(cuentas, "whatsapp", _numero_del_aviso(valor)):
                continue
            perfiles = {str(c.get("wa_id") or ""): str(((c.get("profile") or {}).get("name")) or "").strip()
                        for c in valor.get("contacts") or [] if isinstance(c, dict)}
            for m in valor.get("messages") or []:
                if not m.get("id") or not m.get("from"):
                    continue
                tipo = m.get("type", "")
                texto, media_id = "", ""
                if tipo == "text":
                    texto = ((m.get("text") or {}).get("body") or "").strip()
                elif tipo in ("interactive", "button"):
                    # v3.6: tocó un botón o una opción de lista: se atiende como si lo hubiera escrito
                    inter = m.get("interactive") or {}
                    respuesta = inter.get("button_reply") or inter.get("list_reply") or {}
                    texto = str(respuesta.get("title") or (m.get("button") or {}).get("text") or "").strip()
                    tipo = "text" if texto else tipo
                elif tipo in ("image", "document", "video", "audio", "sticker"):
                    media = m.get(tipo) or {}
                    media_id, texto = str(media.get("id") or ""), (media.get("caption") or "").strip()
                elif tipo == "reaction":
                    # v3.8: una reacción (👍 a un mensaje) no se responde
                    texto = str((m.get("reaction") or {}).get("emoji") or "")
                try:
                    enviado = int(m.get("timestamp") or 0)
                except (TypeError, ValueError):
                    enviado = 0
                mensajes.append(MensajeEntrante(m["id"], m["from"], tipo, texto, media_id, perfiles.get(str(m["from"]), "")[:80],
                                                texto_de_anuncio(m.get("referral")), enviado))
    return mensajes


# ---------------------------------------------------------------- Messenger e Instagram (v3.3)
# Un chat de Messenger o Instagram se guarda igual que uno de WhatsApp, pero en vez del
# número lleva un prefijo y el id que Meta le da a esa persona en esa página: "fb:<PSID>"
# o "ig:<IGSID>". Así las tablas no cambian y no se mezcla con un número de teléfono.
OBJETOS_SOCIALES = {"page": "messenger", "instagram": "instagram"}
PREFIJOS = {"messenger": "fb:", "instagram": "ig:"}
NOMBRES_CANAL = {"whatsapp": "WhatsApp", "messenger": "Messenger", "instagram": "Instagram"}
# Lo más largo que acepta cada canal en un mensaje de texto (documentación de Meta, 09/11/2026)
LIMITE_TEXTO = {"whatsapp": 4096, "messenger": 2000, "instagram": 1000}


def canal_de(destino: str) -> str:
    """'fb:123' -> 'messenger', 'ig:123' -> 'instagram', '59170000001' -> 'whatsapp'."""
    for canal, prefijo in PREFIJOS.items():
        if (destino or "").startswith(prefijo):
            return canal
    return "whatsapp"


def id_social(destino: str) -> str:
    """El id que entiende Meta, sin el prefijo del canal."""
    canal = canal_de(destino)
    return destino[len(PREFIJOS[canal]):] if canal in PREFIJOS else destino


def etiqueta_contacto(destino: str) -> str:
    """Cómo se nombra a un cliente en los avisos al dueño y en el panel."""
    canal = canal_de(destino)
    if canal == "whatsapp":
        return f"+{destino}"
    return f"de {NOMBRES_CANAL[canal]} (...{destino[-4:]})"


def _extraer_sociales(payload: dict, cuentas: dict | None = None) -> list[MensajeEntrante]:
    """Mensajes de Messenger (object "page") o Instagram (object "instagram").

    Se ignoran los ecos (lo que manda la propia página, también desde Business Suite),
    las lecturas y las entregas. Un botón tocado (postback) se trata como texto.
    El id de cada entrada es la página (Messenger) o la cuenta de Instagram que recibió el mensaje.
    """
    canal = OBJETOS_SOCIALES[payload["object"]]
    prefijo = PREFIJOS[canal]
    mensajes = []
    for entrada in payload.get("entry") or []:
        propio = str(entrada.get("id") or "")
        if _es_ajena(cuentas, canal, propio):
            continue
        for evento in entrada.get("messaging") or []:
            remitente = str((evento.get("sender") or {}).get("id") or "")
            if not remitente or remitente == propio:
                continue
            m = evento.get("message")
            if isinstance(m, dict):
                if m.get("is_echo") or not m.get("mid"):
                    continue
                texto = (m.get("text") or "").strip()
                if texto:
                    mensajes.append(MensajeEntrante(m["mid"], prefijo + remitente, "text", texto))
                    continue
                adjuntos = m.get("attachments") or []
                tipo_meta = (adjuntos[0].get("type") if adjuntos and isinstance(adjuntos[0], dict) else "") or ""
                url = str(((adjuntos[0].get("payload") or {}) if adjuntos else {}).get("url") or "")
                tipo = {"image": "image", "file": "document", "video": "video", "audio": "audio"}.get(tipo_meta, tipo_meta or "desconocido")
                if (m.get("sticker_id") or (adjuntos and (adjuntos[0].get("payload") or {}).get("sticker_id"))):
                    tipo, url = "sticker", ""
                mensajes.append(MensajeEntrante(m["mid"], prefijo + remitente, tipo, "", url if tipo in ("image", "document") else ""))
            elif isinstance(evento.get("postback"), dict):
                p = evento["postback"]
                texto = (p.get("title") or p.get("payload") or "").strip()
                ident = p.get("mid") or f"postback:{remitente}:{evento.get('timestamp', '')}"
                if texto:
                    mensajes.append(MensajeEntrante(str(ident), prefijo + remitente, "text", texto))
    return mensajes


# ---------------------------------------------------------------- coexistencia (v3.4)
@dataclass(frozen=True)
class EcoDelNegocio:
    """Un mensaje que el negocio mandó a mano desde la app WhatsApp Business del celular
    (campo `smb_message_echoes`). El bot lo guarda y se calla en ese chat (D-41)."""
    id: str
    cliente: str
    tipo: str
    texto: str = ""
    media_id: str = ""  # v3.35: solo de los audios, para oír lo que la dueña se pregunta a sí misma
    enviado: int = field(default=0, compare=False)  # v3.36: cuándo salió (segundos Unix, del aviso de Meta); 0 si no vino


def extraer_ecos(payload, cuentas: dict | None = None) -> list[EcoDelNegocio]:
    ecos = []
    if not isinstance(payload, dict):
        return ecos
    for entrada in payload.get("entry") or []:
        for cambio in entrada.get("changes") or []:
            if cambio.get("field") != "smb_message_echoes":
                continue
            valor = cambio.get("value") or {}
            if _es_ajena(cuentas, "whatsapp", _numero_del_aviso(valor)):
                continue
            for m in valor.get("message_echoes") or []:
                cliente = normalizar_numero(str(m.get("to") or ""))
                if not m.get("id") or not cliente:
                    continue
                tipo = m.get("type", "")
                texto = ((m.get("text") or {}).get("body") or "").strip() if tipo == "text" else ""
                audio = str((m.get("audio") or {}).get("id") or "") if tipo == "audio" else ""
                try:
                    enviado = int(m.get("timestamp") or 0)
                except (TypeError, ValueError):
                    enviado = 0
                ecos.append(EcoDelNegocio(str(m["id"]), cliente, tipo, texto, audio, enviado))
    return ecos


def _codigo_de_error(*fuentes) -> int | None:
    for fuente in fuentes:
        for error in (fuente or {}).get("errors") or []:
            if isinstance(error, dict) and isinstance(error.get("code"), int):
                return error["code"]
    return None


def extraer_avisos_coexistencia(payload, cuentas: dict | None = None) -> list[dict]:
    """Historial, contactos y avisos de la cuenta que manda Meta con la coexistencia.

    Aquí solo el avance, para la Actividad del panel (las tarjetas de clientes leen el resto,
    D-47). `cuentas["waba"]` deja afuera los avisos de otras cuentas de WhatsApp.
    """
    avisos = []
    if not isinstance(payload, dict):
        return avisos
    for entrada in payload.get("entry") or []:
        for cambio in entrada.get("changes") or []:
            campo, valor = cambio.get("field"), cambio.get("value") or {}
            if campo in ("history", "smb_app_state_sync") and _es_ajena(cuentas, "whatsapp", _numero_del_aviso(valor)):
                continue
            if campo == "history":
                partes = valor.get("history") or []
                if not partes and _codigo_de_error(valor):
                    avisos.append({"campo": "history", "fase": None, "progreso": None, "error": _codigo_de_error(valor)})
                for parte in partes:
                    meta = parte.get("metadata") or {}
                    avisos.append({"campo": "history", "fase": meta.get("phase"), "progreso": meta.get("progress"),
                                   "error": _codigo_de_error(parte, valor)})
            elif campo == "smb_app_state_sync":
                avisos.append({"campo": "smb_app_state_sync", "contactos": len(valor.get("state_sync") or [])})
            elif campo == "account_update":
                if _es_ajena(cuentas, "waba", entrada.get("id")):
                    continue
                info = valor.get("disconnection_info") or {}
                avisos.append({"campo": "account_update", "evento": str(valor.get("event") or ""),
                               "motivo": str(info.get("reason") or ""), "quien": str(info.get("initiated_by") or "")})
    return avisos


# ---------------------------------------------------------------- tarjetas de clientes (v3.5)
ETAPAS = {
    "potencial": "Cliente potencial",
    "cliente": "Cliente",
    "frecuente": "Cliente frecuente",
    "no_interesado": "No interesado",
    "familia": "Familia y amigos",
    "otro": "Proveedor u otro",
}
ETAPAS_SIN_BOT = ("familia", "otro")  # el bot no les responde (D-47)
LINEAS_EXTRACTO = 12                   # últimos mensajes de texto que se guardan por persona
LARGO_LINEA = 300


def _fecha_unix(valor) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(str(valor)), tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def extraer_agenda(payload, cuentas: dict | None = None) -> list[dict]:
    """Contactos guardados en el celular del negocio (campo `smb_app_state_sync`).

    [{"numero", "nombre", "accion": "add"|"remove"}]. Sin número (Meta lo omite a veces) no sirve.
    """
    contactos = []
    if not isinstance(payload, dict):
        return contactos
    for entrada in payload.get("entry") or []:
        for cambio in entrada.get("changes") or []:
            if cambio.get("field") != "smb_app_state_sync":
                continue
            valor = cambio.get("value") or {}
            if _es_ajena(cuentas, "whatsapp", _numero_del_aviso(valor)):
                continue
            for item in valor.get("state_sync") or []:
                if not isinstance(item, dict) or item.get("type") != "contact":
                    continue
                c = item.get("contact") or {}
                numero = normalizar_numero(str(c.get("phone_number") or ""))
                if not numero:
                    continue
                nombre = str(c.get("full_name") or c.get("first_name") or "").strip()[:80]
                contactos.append({"numero": numero, "nombre": nombre, "accion": str(item.get("action") or "add")})
    return contactos


def extraer_historial(payload, cuentas: dict | None = None, numero_negocio: str = "") -> list[dict]:
    """Resumen por chat del historial de 6 meses (campo `history`): fechas, quién escribió último,
    cuántos mensajes y los últimos textos. No incluye fotos ni audios.

    [{"numero", "primero", "ultimo", "ultimo_de": "cliente"|"negocio", "mensajes", "lineas": [(de, texto)]}]
    """
    chats = []
    if not isinstance(payload, dict):
        return chats
    for entrada in payload.get("entry") or []:
        for cambio in entrada.get("changes") or []:
            if cambio.get("field") != "history":
                continue
            valor = cambio.get("value") or {}
            if _es_ajena(cuentas, "whatsapp", _numero_del_aviso(valor)):
                continue
            propio = normalizar_numero(numero_negocio or (valor.get("metadata") or {}).get("display_phone_number") or "")
            for parte in valor.get("history") or []:
                for hilo in parte.get("threads") or []:
                    numero = normalizar_numero(str(hilo.get("id") or (hilo.get("context") or {}).get("wa_id") or ""))
                    if not numero or numero == propio:
                        continue
                    filas = []
                    for m in hilo.get("messages") or []:
                        fecha = _fecha_unix(m.get("timestamp"))
                        if not fecha:
                            continue
                        de = "negocio" if (propio and normalizar_numero(str(m.get("from") or "")) == propio) or m.get("to") else "cliente"
                        texto = ((m.get("text") or {}).get("body") or "").strip() if m.get("type") == "text" else ""
                        filas.append((fecha, de, texto[:LARGO_LINEA]))
                    if not filas:
                        continue
                    filas.sort(key=lambda f: f[0])
                    lineas = [(de, texto) for _, de, texto in filas if texto][-LINEAS_EXTRACTO:]
                    chats.append({"numero": numero, "primero": filas[0][0], "ultimo": filas[-1][0], "ultimo_de": filas[-1][1],
                                  "mensajes": len(filas), "lineas": lineas})
    return chats


# v3.25: WhatsApp solo deja contestar con texto libre dentro de las 24 horas del último mensaje de la persona.
# Si Meta entrega tarde un mensaje (por ejemplo, reintentos después de que el bot estuvo caído), ya no se responde.
VENTANA_WHATSAPP = 24 * 3600


def es_mensaje_viejo(msg, ahora) -> bool:
    """True si el mensaje de WhatsApp se mandó hace más de 24 horas (la respuesta no llegaría)."""
    enviado = getattr(msg, "enviado", 0) or 0
    return bool(enviado) and ahora.timestamp() - enviado > VENTANA_WHATSAPP


@dataclass(frozen=True)
class FallaDeEntrega:
    """Meta avisa que no pudo entregar un mensaje que mandó el bot (status "failed")."""
    id: str
    numero: str
    codigo: int | None = None
    detalle: str = ""


# Códigos de error de la WhatsApp Cloud API, explicados para el panel.
# Fuente: developers.facebook.com/docs/whatsapp/cloud-api/support/error-codes (08/11/2026).
MOTIVOS_DE_FALLA = {
    131047: "pasaron más de 24 horas desde el último mensaje de esa persona, y WhatsApp no deja escribirle primero",
    131026: "ese número no puede recibirlo (puede que no use WhatsApp o tenga una versión vieja)",
    131030: "ese número no está en la lista de destinatarios de prueba de Meta",
    131049: "Meta decidió no entregarlo para cuidar la experiencia de los usuarios",
    131050: "esa persona pidió no recibir mensajes de marketing",
    131056: "se mandaron demasiados mensajes seguidos a ese número; hay que esperar un rato",
    130429: "se superó el límite de envíos de la cuenta",
    131031: "la cuenta de WhatsApp Business está bloqueada",
    131042: "hay un problema con el método de pago de la cuenta de Meta",
    368: "la cuenta está bloqueada por un tiempo por no cumplir las políticas de WhatsApp",
}


def extraer_fallas(payload, cuentas: dict | None = None) -> list[FallaDeEntrega]:
    """Saca del JSON de Meta los avisos de mensajes que no se pudieron entregar.

    Los avisos de enviado, entregado y leído se ignoran (BOT-RF-09). Los de otro número
    de la misma app, también (`cuentas`, como en extraer_mensajes).
    """
    fallas = []
    if not isinstance(payload, dict):
        return fallas
    for entrada in payload.get("entry") or []:
        for cambio in entrada.get("changes") or []:
            if cambio.get("field", "messages") != "messages":
                continue
            if _es_ajena(cuentas, "whatsapp", _numero_del_aviso(cambio.get("value") or {})):
                continue
            for estado in (cambio.get("value") or {}).get("statuses") or []:
                if estado.get("status") != "failed" or not estado.get("id"):
                    continue
                error = (estado.get("errors") or [{}])[0] or {}
                codigo = error.get("code")
                detalle = ((error.get("error_data") or {}).get("details") or error.get("message")
                           or error.get("title") or "")
                fallas.append(FallaDeEntrega(estado["id"], str(estado.get("recipient_id") or ""),
                                             codigo if isinstance(codigo, int) else None, str(detalle)[:200]))
    return fallas


def extraer_entregas(payload, cuentas: dict | None = None) -> set[str]:
    """Los ids de los mensajes que Meta avisa que llegaron (v3.34). «sent» no alcanza: solo entregado o leído."""
    if not isinstance(payload, dict):
        return set()
    return {str(estado["id"]) for entrada in payload.get("entry") or [] for cambio in entrada.get("changes") or []
            if cambio.get("field", "messages") == "messages"
            and not _es_ajena(cuentas, "whatsapp", _numero_del_aviso(cambio.get("value") or {}))
            for estado in (cambio.get("value") or {}).get("statuses") or []
            if estado.get("status") in ("delivered", "read") and estado.get("id")}


def texto_de_falla(falla: FallaDeEntrega) -> str:
    """El texto que queda en la Actividad del panel."""
    motivo = MOTIVOS_DE_FALLA.get(falla.codigo) or falla.detalle or "Meta no dio el motivo"
    codigo = f" (código {falla.codigo})" if falla.codigo else ""
    return f"Meta no pudo entregar un mensaje a {ocultar_numero(falla.numero)}: {motivo}{codigo}."


def firma_valida(cuerpo: bytes, cabecera: str | None, secreto: str) -> bool:
    """Comprueba que la peticion viene de Meta (cabecera X-Hub-Signature-256)."""
    if not secreto or not cabecera or not cabecera.startswith("sha256="):
        return False
    esperada = hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperada, cabecera[len("sha256="):])


# ---------------------------------------------------------------- conversacion

def recortar_historial(historial: list[dict], limite: int) -> list[dict]:
    """Deja los ultimos `limite` mensajes y hace que empiece por el cliente."""
    recorte = [dict(m) for m in historial[-limite:]] if limite > 0 else []
    while recorte and recorte[0]["role"] != "user":
        recorte.pop(0)
    return recorte


def separar_marca(respuesta: str) -> tuple[str, bool]:
    """Quita la marca de derivacion del texto y dice si estaba."""
    pide_humano = MARCA_HUMANO in respuesta
    return respuesta.replace(MARCA_HUMANO, "").strip(), pide_humano


def separar_paciente(respuesta: str) -> tuple[str, bool]:
    """v3.10: quita la marca de paciente antiguo y dice si estaba."""
    return respuesta.replace(MARCA_PACIENTE, "").strip(), MARCA_PACIENTE in respuesta


# v3.10: frases con las que alguien dice que ya es paciente o que ya habló con la dueña. Se miran sin
# acentos ni signos (ver _plano). Son estrictas a propósito: un cliente nuevo nunca debe quedar sin respuesta.
_A_ELLA = r"(?:usted|ud|uste|vos|ti|la doctora|la dra|la doc|la licenciada|la lic|ella|ustedes)"
FRASES_PACIENTE = (
    r"\b(?:soy|era|fui|ya soy) (?:su |tu |una |un )?paciente\b",
    r"\bpaciente (?:antigu[oa]|suy[oa]|tuy[oa]|de la (?:doctora|dra|doc))\b",
    r"\bya (?:me )?(?:atendi|atendio|atendiste|atendieron|vine|fui|estuve|me hice)\b.{0,25}\b(?:con|donde) " + _A_ELLA + r"\b",
    r"\b(?:me|nos) (?:atendio|atendiste|atendieron|trato|trataste) " + _A_ELLA + r"\b",
    r"\b(?:la doctora|la dra|la doc|usted|ustedes) (?:ya )?(?:me|nos) (?:atendio|atendieron|trato|hizo|hicieron|aplico)\b",
    r"\b(?:hable|habl[eé]|converse|quede|quedamos) (?:ayer |antes |hace poco )?(?:con " + _A_ELLA + r"|en algo)\b",
    r"\b(?:como|lo que|segun lo que) (?:quedamos|hablamos|me dijo|me dijiste)\b",
    r"\b(?:ayer|antes|la otra vez|la semana pasada|el otro dia|esta manana) (?:le |te |les )?(?:escribi|hable|llame|consulte)\b",
)


def dice_paciente_antiguo(texto: str) -> bool:
    """v3.10: True si el mensaje dice que ya es paciente o que ya habló/quedó en algo con la dueña."""
    t = _plano(texto)
    return bool(t) and any(re.search(f, t) for f in FRASES_PACIENTE)


def esta_pausado(pausado_hasta: datetime | None, ahora: datetime) -> bool:
    return pausado_hasta is not None and ahora < pausado_hasta


def fin_de_pausa(ahora: datetime, horas: float) -> datetime:
    return ahora + timedelta(hours=horas)


def ocultar_numero(numero: str) -> str:
    """Para los registros (logs): solo los ultimos 4 digitos del cliente."""
    return "..." + numero[-4:] if len(numero) > 4 else "..."


def lista_de_numeros(texto: str) -> set[str]:
    """'+591 7000 0001, 59170000002' -> {'59170000001', '59170000002'}"""
    return {n for n in (normalizar_numero(p) for p in re.split(r"[,;\n]+", texto or "")) if n}


# ---------------------------------------------------------------- empresas y formularios

def normalizar_numero(numero: str) -> str:
    """'+591 700-00001' -> '59170000001' (formato que usa Meta)."""
    return re.sub(r"\D", "", numero or "")


def crear_slug(nombre: str) -> str:
    """'Sentirse Única SRL' -> 'sentirse-unica-srl'"""
    sin_tildes = unicodedata.normalize("NFKD", nombre or "").encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", sin_tildes.lower()).strip("-")
    return slug[:40].strip("-") or "empresa"


def enmascarar(secreto: str) -> str:
    """Para mostrar una llave guardada sin revelarla: 'sk-ant-…a1b2'."""
    if not secreto:
        return ""
    if len(secreto) <= 10:
        return "…" + secreto[-2:]
    return secreto[:7] + "…" + secreto[-4:]


def errores_de_formato(campos: dict) -> dict[str, str]:
    """Revisa que cada dato tenga la forma correcta antes de probarlo de verdad.

    Solo revisa los campos que vienen con valor: los vacios se tratan aparte
    (en el alta, un secreto vacio significa 'dejar el que ya estaba').
    """
    errores = {}
    clave = campos.get("anthropic_key", "")
    if clave and not clave.startswith("sk-ant-"):
        errores["anthropic_key"] = "La llave de Claude empieza con sk-ant-. Revisa que la copiaste completa."
    for campo, nombre in (("meta_app_id", "El App ID"), ("phone_number_id", "El Phone number ID")):
        valor = campos.get(campo, "")
        if valor and not re.fullmatch(r"\d{6,25}", valor):
            errores[campo] = f"{nombre} son solo números (entre 6 y 25)."
    secreto = campos.get("meta_app_secret", "")
    if secreto and not re.fullmatch(r"[0-9a-fA-F]{32}", secreto):
        errores["meta_app_secret"] = "El App Secret tiene 32 letras y números (0-9, a-f). Usa el botón Mostrar en Meta y cópialo entero."
    token = campos.get("whatsapp_token", "")
    if token and (len(token) < 50 or " " in token):
        errores["whatsapp_token"] = "El token es un texto largo, sin espacios (suele empezar con EAA). Revisa que lo copiaste completo."
    modelo = campos.get("modelo", "")
    if modelo and not re.fullmatch(r"claude-[a-z0-9.-]{3,60}", modelo):
        errores["modelo"] = "Elige un modelo de la lista (por ejemplo, claude-sonnet-5-5)."
    numero = campos.get("dueno_numero", "")
    if numero and not re.fullmatch(r"\d{8,15}", numero):
        errores["dueno_numero"] = "Escribe el número con código de país, por ejemplo 591 70000000."
    saldo = campos.get("saldo_usd", "")
    if saldo:
        try:
            if float(saldo) < 0:
                raise ValueError
        except ValueError:
            errores["saldo_usd"] = "Escribe solo el monto en dólares, por ejemplo 5 o 5.50."
    return errores


# ---------------------------------------------------------------- creditos y uso

def dia_local(ahora: datetime, zona: str) -> date:
    """El dia del calendario en la zona del negocio (Bolivia por defecto)."""
    return ahora.astimezone(ZoneInfo(zona)).date()


def costo_usd(entrada: int, salida: int, precio_entrada: float, precio_salida: float) -> float:
    return entrada * precio_entrada / 1_000_000 + salida * precio_salida / 1_000_000


def costo_del_dia(u: dict, precio_entrada: float, precio_salida: float) -> float:
    """v3.8.5: lo que costó un día. Si el bot guardó el costo real (con el precio del modelo de cada
    llamada, caché incluida), vale ese; si no (días viejos), se estima con los precios de la empresa."""
    if float(u.get("costo") or 0) > 0:
        return float(u["costo"])
    return costo_usd(int(u.get("entrada") or 0), int(u.get("salida") or 0), precio_entrada, precio_salida)


def costo_llamada(modelo: str, entrada: int, salida: int, cache_escrita: int = 0, cache_leida: int = 0,
                  cache_1h: bool = True) -> float | None:
    """USD de una llamada a Claude según la tabla de precios (None si el modelo no está en la tabla).
    Escribir la caché vale 2 veces la entrada (1 h) o 1,25 (5 min); leerla, 0,1."""
    if modelo not in PRECIOS:
        return None
    pe, ps = PRECIOS[modelo]
    return (entrada * pe + cache_escrita * pe * (2 if cache_1h else 1.25) + cache_leida * pe * 0.1 + salida * ps) / 1_000_000


def dias_con_modelo(restante: float, uso: list[dict], hoy: date, modelo: str, ventana: int = 7) -> int | None:
    """v3.26: para cuántos días alcanzaría el saldo con otro modelo y el mismo movimiento (aproximado).
    None si no hay uso en la ventana o el modelo no está en la tabla de precios."""
    recientes = [u for u in uso if hoy - timedelta(days=ventana) < u["dia"] <= hoy and (u["entrada"] or u["salida"])]
    if not recientes or modelo not in PRECIOS:
        return None
    dias = (hoy - min(u["dia"] for u in recientes)).days + 1
    diario = sum(costo_usd(int(u["entrada"]), int(u["salida"]), *PRECIOS[modelo]) for u in recientes) / dias
    return int(restante / diario) if diario > 0 else None


def serie_diaria(uso: list[dict], hoy: date, dias: int, precio_entrada: float, precio_salida: float) -> list[dict]:
    """Una fila por dia (los ultimos `dias`, incluido hoy), con ceros donde no hubo uso."""
    por_dia = {u["dia"]: u for u in uso}
    serie = []
    for i in range(dias - 1, -1, -1):
        d = hoy - timedelta(days=i)
        u = por_dia.get(d, {})
        entrada, salida = int(u.get("entrada", 0)), int(u.get("salida", 0))
        serie.append({
            "dia": d,
            "llamadas": int(u.get("llamadas", 0)),
            "tokens": entrada + salida,
            "costo": costo_del_dia(u, precio_entrada, precio_salida),
        })
    mayor = max((s["tokens"] for s in serie), default=0)
    for s in serie:
        s["altura"] = round(100 * s["tokens"] / mayor) if mayor else 0
    return serie


def resumen_credito(saldo_usd, desde: date | None, uso: list[dict], hoy: date,
                    precio_entrada: float, precio_salida: float, ventana: int = 7) -> dict:
    """Estima cuanto saldo queda y para cuantos dias alcanza.

    - `saldo_usd` es lo que habia en platform.claude.com el dia `desde`.
    - Se resta lo gastado desde ese dia segun los tokens contados por el bot.
    - El gasto diario es el promedio de los ultimos `ventana` dias (o de los
      dias que lleva funcionando, si son menos).
    """
    if saldo_usd in (None, "") or desde is None:
        return {"estado": "sin_saldo"}
    saldo = float(saldo_usd)
    gastado = sum(costo_del_dia(u, precio_entrada, precio_salida) for u in uso if u["dia"] >= desde)
    restante = max(0.0, saldo - gastado)

    inicio = hoy - timedelta(days=ventana - 1)
    con_uso = [u for u in uso if inicio <= u["dia"] <= hoy and (u["entrada"] or u["salida"])]
    if con_uso:
        primer_dia = min(u["dia"] for u in con_uso)
        dias_observados = (hoy - max(inicio, primer_dia)).days + 1
        gasto_ventana = sum(costo_del_dia(u, precio_entrada, precio_salida) for u in con_uso)
        gasto_diario = gasto_ventana / dias_observados
    else:
        gasto_diario = 0.0

    resumen = {
        "estado": "ok",
        "saldo": saldo,
        "gastado": gastado,
        "restante": restante,
        "porcentaje": round(100 * restante / saldo) if saldo > 0 else 0,
        "gasto_diario": gasto_diario,
        "gasto_mensual": gasto_diario * 30,  # v3.8.5: lo que sale el mes al ritmo de los últimos 7 días
        "dias": None,
        "hasta": None,
    }
    if restante <= 0:
        resumen["estado"] = "agotado"
    elif gasto_diario > 0:
        dias = int(restante / gasto_diario + 1e-9)  # 4.7 / 0.1 = 46.999... en punto flotante
        resumen["dias"] = dias
        resumen["hasta"] = hoy + timedelta(days=dias)
        if dias < 7:
            resumen["estado"] = "poco"
    else:
        resumen["estado"] = "sin_uso"
    return resumen


# ---------------------------------------------------------------- presentacion

def hace(momento: datetime | None, ahora: datetime) -> str:
    """'hace 5 min', 'hace 3 h', 'hace 2 días'."""
    if momento is None:
        return "nunca"
    segundos = int((ahora - momento).total_seconds())
    if segundos < 60:
        return "hace un momento"
    if segundos < 3600:
        return f"hace {segundos // 60} min"
    if segundos < 86400:
        return f"hace {segundos // 3600} h"
    dias = segundos // 86400
    return "hace 1 día" if dias == 1 else f"hace {dias} días"


# ---------------------------------------------------------------- agenda del negocio (v3.0)

ESTADOS_CITA = {
    "por_confirmar": "Por confirmar",
    "pendiente_pago": "Pendiente de pago",
    "por_revisar": "Pago por revisar",
    "confirmada": "Confirmada",
    "atendida": "Atendida",
    "no_asistio": "No asistió",
    "cancelada": "Cancelada",
}
# Las canceladas liberan el horario; todas las demás lo ocupan, salvo «Por confirmar» (v3.15): es el pedido
# de cita que anotó el bot, con el día y la hora que pidió el paciente, hasta que la dueña lo confirme.
ESTADOS_QUE_OCUPAN = ("pendiente_pago", "por_revisar", "confirmada", "atendida", "no_asistio")
METODOS_PAGO = ("efectivo", "qr", "transferencia", "otro")
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


_NOMBRE_MES = ("", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre")


def en_palabras(dias) -> str:
    """{0, 2, 4}: «lunes, miércoles y viernes»."""
    nombres = [DIAS[d] for d in sorted(dias)]
    return " y ".join(x for x in (", ".join(nombres[:-1]), nombres[-1]) if x) if nombres else ""


def a_pedido(agenda: dict) -> dict[str, list[int]]:
    """v3.50: {consultorio: días} en que se atiende solo si la persona lo pide y paga antes (agenda["a_pedido"]).
    Un negocio que lo tiene cargado además no deja anotar a nadie en un consultorio fuera de sus días."""
    return {s: sorted(d for d in dias if d in range(7)) for s, dias in ((agenda or {}).get("a_pedido") or {}).items()}


def texto_horario(agenda: dict) -> str:
    """v3.8.2: el horario semanal de la agenda (pestaña Horario del panel del negocio), en palabras.

    Una línea por día, con los tramos y la sede: «- lunes: 18:30 a 22:00 (Top Center)»."""
    por_dia: dict[int, list[str]] = {}
    for t in sorted((agenda or {}).get("turnos") or [], key=lambda x: (x.get("dia", 9), x.get("desde", ""))):
        if t.get("dia") not in range(7) or not t.get("desde") or not t.get("hasta"):
            continue
        sede = f" ({t['sede']})" if t.get("sede") else ""
        por_dia.setdefault(t["dia"], []).append(f"{t['desde']} a {t['hasta']}{sede}")
    lineas = [f"- {DIAS[d]}: {', '.join(tramos)}" for d, tramos in sorted(por_dia.items())]
    pedidos = a_pedido(agenda)
    especiales = {d for dias in pedidos.values() for d in dias} - set(por_dia)
    sin = [DIAS[d] for d in range(7) if d not in por_dia and d not in especiales]
    if lineas and sin:
        lineas.append(f"- No atiende: {', '.join(sin)}.")
    for sede, dias in pedidos.items():
        if suyos := [d for d in dias if d in especiales]:
            lineas.append(f"- {en_palabras(suyos).capitalize()}: no hay horario fijo. Solo a pedido, en {sede}, y con la reserva pagada antes. No lo ofrezcas tú.")
    if lineas and pedidos:
        lineas.append("- Cada consultorio atiende solo los días que dice aquí. Nunca anotes ni ofrezcas uno en un día que no es suyo.")
    if cerrados := (agenda or {}).get("cerrados"):
        lineas.append(f"- Ningún año atiende: {', '.join(f'{int(d[3:])} de {_NOMBRE_MES[int(d[:2])]}' for d in cerrados)}. No anotes citas esos días.")
    if cupos(agenda) > 1:
        lineas.append(f"- Pueden venir hasta {cupos(agenda)} pacientes a la misma hora y esperan su turno: no digas que una hora está ocupada "
                      "ni propongas otro consultorio por falta de lugar.")
    return "\n".join(lineas)
ROLES = {"dueno": "Dueña o dueño", "asistente": "Asistente"}
DURACION_POR_DEFECTO = 30

# ---------------------------------------------------------------- v3.15: día y hora de un pedido en palabras
_DIAS_PLANO = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6}
_MESES_PLANO = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
                "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}


def fecha_de_preferencia(texto: str, desde: date) -> tuple[date | None, str | None]:
    """«el miércoles a las 18:30», «mañana a las 7 pm», «hoy lunes 7 de diciembre» -> (fecha, «HH:MM»).

    `desde` es el día en que lo dijo (para «hoy», «mañana» y los días de la semana). Lo que no se
    entiende queda en None: la cita se anota igual y la dueña la corrige.
    """
    t = _plano(texto).replace("ñ", "n")
    dia = None
    m = re.search(r"\b(\d{1,2}) de (" + "|".join(_MESES_PLANO) + r")\b", t)
    if m:
        try:
            dia = date(desde.year, _MESES_PLANO[m.group(2)], int(m.group(1)))
            if dia < desde - timedelta(days=60):
                dia = date(desde.year + 1, dia.month, dia.day)
        except ValueError:
            dia = None
    if dia is None:
        if re.search(r"\bpasado manana\b", t):
            dia = desde + timedelta(days=2)
        elif re.search(r"\bmanana\b", t) and not re.search(r"\b(en|de|por|a) la manana\b", t):
            dia = desde + timedelta(days=1)
        elif re.search(r"\bhoy\b", t):
            dia = desde
        else:
            m = re.search(r"\b(" + "|".join(_DIAS_PLANO) + r")\b", t)
            if m:
                dia = desde + timedelta(days=(_DIAS_PLANO[m.group(1)] - desde.weekday()) % 7)
    hora = None
    # Sobre el texto en minúsculas (con los «:»): «18:30», «7 pm», «a las 8». No confunde «1.59 m» ni «8 de diciembre».
    tl = str(texto or "").lower()
    pm_am = r"(a\.?\s?m\.?|p\.?\s?m\.?)"
    m = (re.search(r"\b(\d{1,2}):(\d{2})\s*" + pm_am + "?", tl)
         or re.search(r"\b(\d{1,2})()\s*" + pm_am + r"(?![a-z])", tl)
         or re.search(r"\blas\s+(\d{1,2})()\b()", tl))
    if m:
        h, mi, sufijo = int(m.group(1)), int(m.group(2) or 0), re.sub(r"[^ap]", "", m.group(3) or "")
        if sufijo == "p" and h < 12:
            h += 12
        elif not sufijo and h < 12 and re.search(r"\b(tarde|noche)\b", t):
            h += 12
        if 0 <= h < 24 and 0 <= mi < 60:
            hora = f"{h:02d}:{mi:02d}"
    elif re.search(r"\bmediodia\b", t):
        hora = "12:00"
    return dia, hora


def leer_hora(texto: str):
    """'10:30' -> (10, 30); None si no es una hora válida."""
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", texto or "")
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    return (h, mi) if 0 <= h < 24 and 0 <= mi < 60 else None


def momento_local(dia: date, hora: str, zona: str) -> datetime | None:
    """Fecha del calendario + '10:30' en la zona del negocio -> datetime con zona."""
    hm = leer_hora(hora)
    return datetime(dia.year, dia.month, dia.day, hm[0], hm[1], tzinfo=ZoneInfo(zona)) if hm else None


def rango_del_dia(dia: date, zona: str) -> tuple[datetime, datetime]:
    inicio = datetime(dia.year, dia.month, dia.day, tzinfo=ZoneInfo(zona))
    return inicio, inicio + timedelta(days=1)


def se_superponen(inicio_a, fin_a, inicio_b, fin_b) -> bool:
    return inicio_a < fin_b and inicio_b < fin_a


def choques(inicio: datetime, fin: datetime, citas: list[dict], salvo_id=None) -> list[dict]:
    """Las citas que ya ocupan algo de ese horario (sin contar la que se está editando)."""
    return [c for c in citas if c["estado"] in ESTADOS_QUE_OCUPAN and c["id"] != salvo_id
            and se_superponen(inicio, fin, c["inicio"], c["fin"])]


def sin_lugar(inicio: datetime, fin: datetime, citas: list[dict], agenda: dict, salvo_id=None) -> list[dict]:
    """v3.28: las citas que llenan ese horario, o [] si todavía entra una más.

    `agenda["cupos"]` dice cuántos pacientes pueden venir a la vez (1 si no se dijo): esperan su turno en la sala."""
    ocupan = choques(inicio, fin, citas, salvo_id)
    a_la_vez = max((sum(o["inicio"] <= m < o["fin"] for o in ocupan) for m in [inicio] + [c["inicio"] for c in ocupan if c["inicio"] > inicio]), default=0)
    return ocupan if ocupan and a_la_vez >= cupos(agenda) else []


def cupos(agenda: dict) -> int:
    return max(1, int((agenda or {}).get("cupos") or 1))


def cerrado_siempre(dia: date, agenda: dict) -> dict | None:
    """v3.28: los días que no se trabaja ningún año (agenda["cerrados"] = ["06-25"])."""
    return {"desde": dia, "hasta": dia, "motivo": "todos los años"} if f"{dia:%m-%d}" in ((agenda or {}).get("cerrados") or []) else None


def leer_dias_del_anio(texto: str) -> list[str] | None:
    """«25/06, 1/1» -> ["01-01", "06-25"]; None si algo no es un día del año."""
    dias = set()
    for parte in re.split(r"[,;\n]", texto or ""):
        if not parte.strip():
            continue
        m = re.fullmatch(r"\s*(\d{1,2})\s*[/-]\s*(\d{1,2})\s*", parte)
        try:
            dias.add(f"{date(2024, int(m.group(2)), int(m.group(1))):%m-%d}")  # 2024 es bisiesto: acepta el 29/02
        except (AttributeError, ValueError):
            return None
    return sorted(dias)


def errores_de_horario(turnos: list[dict]) -> dict[int, str]:
    """Revisa cada fila del horario semanal: {indice: error}."""
    errores = {}
    for i, t in enumerate(turnos):
        desde, hasta = leer_hora(t.get("desde", "")), leer_hora(t.get("hasta", ""))
        if not isinstance(t.get("dia"), int) or not 0 <= t["dia"] <= 6:
            errores[i] = "Elige el día."
        elif not desde or not hasta:
            errores[i] = "Escribe las horas así: 10:30."
        elif hasta <= desde:
            errores[i] = "La hora de salida tiene que ser después de la de entrada."
    return errores


def esta_bloqueado(dia: date, bloqueos: list[dict]) -> dict | None:
    return next((b for b in bloqueos if b["desde"] <= dia <= b["hasta"]), None)


def turnos_del_horario(dia: date, agenda: dict, zona: str) -> list[dict]:
    """Los turnos que salen del horario semanal para ese día (sin mirar las citas)."""
    duracion = timedelta(minutes=int((agenda or {}).get("duracion") or DURACION_POR_DEFECTO))
    turnos = []
    for t in (agenda or {}).get("turnos", []):
        if t.get("dia") != dia.weekday():
            continue
        inicio, tope = momento_local(dia, t.get("desde", ""), zona), momento_local(dia, t.get("hasta", ""), zona)
        if not inicio or not tope:
            continue
        while inicio + duracion <= tope:
            turnos.append({"inicio": inicio, "fin": inicio + duracion, "sede": t.get("sede", "")})
            inicio += duracion
    return sorted(turnos, key=lambda x: x["inicio"])


def agenda_del_dia(dia: date, agenda: dict, citas: list[dict], bloqueos: list[dict], zona: str) -> dict:
    """Todo lo de un día, en orden: las citas y los turnos libres que quedan.

    Un turno del horario está libre si ninguna cita que ocupa se le superpone.
    Un día bloqueado (feriado, vacaciones) no tiene turnos libres, pero sí muestra
    las citas que ya hubiera.
    """
    del_dia = [c for c in citas if c["inicio"].astimezone(ZoneInfo(zona)).date() == dia and c["estado"] != "cancelada"]
    bloqueo = esta_bloqueado(dia, bloqueos) or cerrado_siempre(dia, agenda)
    libres = [] if bloqueo else [t for t in turnos_del_horario(dia, agenda, zona) if not sin_lugar(t["inicio"], t["fin"], del_dia, agenda)]
    items = [{"tipo": "cita", "inicio": c["inicio"], "cita": c} for c in del_dia]
    items += [{"tipo": "libre", "inicio": t["inicio"], "turno": t} for t in libres]
    items.sort(key=lambda x: (x["inicio"], x["tipo"]))
    return {"dia": dia, "items": items, "citas": len(del_dia), "libres": len(libres), "bloqueo": bloqueo}


def semana_de(dia: date) -> list[date]:
    lunes = dia - timedelta(days=dia.weekday())
    return [lunes + timedelta(days=i) for i in range(7)]


def cuadricula_mes(anio: int, mes: int) -> list[list[date]]:
    """Semanas (de lunes a domingo) que cubren el mes, con los días vecinos para completar."""
    primero = date(anio, mes, 1)
    siguiente = date(anio + (mes == 12), mes % 12 + 1, 1)
    dia, semanas = primero - timedelta(days=primero.weekday()), []
    while dia < siguiente:
        semanas.append([dia + timedelta(days=i) for i in range(7)])
        dia += timedelta(days=7)
    return semanas


def normalizar_usuario(texto: str) -> str:
    """'Giovanna.Daza ' -> 'giovanna.daza'. Solo letras sin tilde, números, punto, guion y guion bajo."""
    sin_tildes = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9._-]", "", sin_tildes.strip().lower().replace(" ", "."))


def errores_de_usuario(usuario: str, nombre: str) -> dict[str, str]:
    errores = {}
    if not 3 <= len(usuario) <= 30:
        errores["usuario"] = "El usuario tiene que tener entre 3 y 30 letras o números."
    if not (nombre or "").strip():
        errores["nombre"] = "Escribe el nombre de la persona."
    return errores


def errores_de_clave(nueva: str, repetida: str) -> dict[str, str]:
    if len(nueva or "") < 8:
        return {"nueva": "La contraseña tiene que tener al menos 8 caracteres."}
    if nueva != repetida:
        return {"repetida": "Las dos contraseñas no son iguales."}
    return {}


def bolivianos(valor) -> str:
    """2100 -> 'Bs 2.100'; 62.5 -> 'Bs 62,50'."""
    if valor is None:
        return "—"
    valor = float(valor)
    entero = f"{int(round(valor)):,}".replace(",", ".")
    return f"Bs {entero}" if abs(valor - round(valor)) < 0.005 else f"Bs {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ---------------------------------------------------------------- archivos y trato (v3.1.1)
EXTENSIONES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "application/pdf": "pdf"}


def tipo_de_archivo(datos: bytes) -> str | None:
    """El tipo REAL de un archivo, mirando sus primeros bytes (no lo que dice quien lo manda).

    Solo se aceptan fotos (PNG, JPG, WEBP) y PDF. Cualquier otra cosa (HTML, SVG, scripts)
    devuelve None: así un "comprobante" falso no puede ejecutar código en el panel.
    """
    cabeza = bytes(datos[:16]) if datos else b""
    if cabeza.startswith(b"\x89PNG"):
        return "image/png"
    if cabeza.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if cabeza[:4] == b"RIFF" and cabeza[8:12] == b"WEBP":
        return "image/webp"
    if cabeza.startswith(b"%PDF-"):
        return "application/pdf"
    return None


# v3.23: regla de Hugo: en las redes, cada respuesta lleva a la gente al WhatsApp del negocio.
CIERRE_REDES = "Escríbenos aquí y seguimos tu conversación 👉 wa.me/{numero}"


def cierre_redes(texto: str, empresa: dict, canal: str) -> str:
    """Agrega al final la invitación al WhatsApp del negocio en Messenger, Instagram y TikTok.
    No la repite si el texto ya trae el enlace, y respeta el largo máximo del canal."""
    numero = normalizar_numero((empresa or {}).get("whatsapp_redes", ""))
    if canal == "whatsapp" or not numero or not (texto or "").strip():
        return texto
    if f"wa.me/{numero}" in texto.replace("https://", ""):
        return texto
    cierre = CIERRE_REDES.format(numero=numero)
    limite = LIMITE_TEXTO.get(canal, 1000)
    cuerpo = texto.rstrip()
    sobra = len(cuerpo) + 2 + len(cierre) - limite
    if sobra > 0:
        cuerpo = cuerpo[: max(0, len(cuerpo) - sobra - 1)].rstrip() + "…"
    return f"{cuerpo}\n\n{cierre}"


def trato(empresa: dict) -> str:
    """'usted' o 'tu', según lo que eligió el negocio (por defecto, usted)."""
    return "tu" if (empresa or {}).get("trato") == "tu" else "usted"




# ---------------------------------------------------------------- respuestas rápidas (v3.9)
SALUDOS = ("hola", "holaa", "buenas", "buenos dias", "buen dia", "buenas tardes", "buenas noches", "que tal", "doctora", "doc")


def _plano(texto: str) -> str:
    """Minúsculas, sin acentos, sin signos ni emojis, espacios simples."""
    import unicodedata
    t = unicodedata.normalize("NFD", str(texto or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"[^a-z0-9ñ ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def leer_respuestas_rapidas(texto: str) -> list[tuple[tuple[str, ...], str]]:
    """«palabra, otra palabra => respuesta», una por línea (la respuesta puede usar \\n para saltos de línea)."""
    salida = []
    for linea in str(texto or "").splitlines():
        if "=>" not in linea:
            continue
        claves, respuesta = linea.split("=>", 1)
        claves = tuple(c for c in (_plano(x) for x in claves.split(",")) if c)
        respuesta = respuesta.strip().replace("\\n", "\n")
        if claves and respuesta:
            salida.append((claves, respuesta))
    return salida


def respuesta_rapida(texto: str, reglas_rapidas: list[tuple[tuple[str, ...], str]]) -> str | None:
    """La respuesta fija si el mensaje es SOLO una palabra clave (con o sin saludo). Si dice algo más, None:
    eso lo responde Claude."""
    t = _plano(texto)
    if not t or len(t.split()) > 6:
        return None
    for saludo in sorted(SALUDOS, key=len, reverse=True):
        t = re.sub(rf"^(?:{saludo})\b\s*", "", t).strip()
        t = re.sub(rf"\s*\b(?:{saludo})$", "", t).strip()
    for claves, respuesta in reglas_rapidas:
        if t in claves:
            return respuesta
    return None
