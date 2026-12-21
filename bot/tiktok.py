"""TikTok (v3.22): mensajes directos y respuestas a comentarios, por la API oficial de TikTok for Business.

- La app de desarrollador es de Hugo (una sola para todas las empresas): sus datos van en variables de
  entorno (TIKTOK_APP_ID, TIKTOK_SECRET y TIKTOK_URL_AUTORIZACION, el enlace que da TikTok en My Apps).
- Cada empresa conecta su cuenta de TikTok desde Canales: la dueña autoriza la app y TikTok vuelve a
  /tiktok/vuelta con un código, que se cambia por los tokens (se guardan cifrados).
- Un solo webhook para todas las empresas (/webhook/tiktok): el aviso trae el open_id de la cuenta, y
  con eso se sabe de qué empresa es. La firma se revisa con el secreto de la app.
- Mensajes directos (im_receive_msg): se atienden como los de Messenger. El chat es "tt:<conversation_id>"
  porque TikTok responde por conversación.
- Comentarios (comment.update): solo se responden los que piden información, con un texto corto y fijo
  (sin Claude, sin datos de salud), una vez por persona y por video. El detalle va por WhatsApp.

Documentación de TikTok (21/12/2026): business-messaging-api-authentication, send-a-message-to-a-conversation,
subscribe-to-business-messaging-webhook-events-via-webhooks-api, comment-update-event, webhook-verification,
manage-comments-on-owned-tiktok-videos (business-api.tiktok.com/portal/docs/…/v1.3).
"""
import hashlib
import hmac
import json
import logging
import os
import re
import threading
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import requests

from . import reglas
from .whatsapp import Envio

log = logging.getLogger(__name__)

API = "https://business-api.tiktok.com/open_api/v1.3"
PREFIJO = "tt:"
# Cuánto puede tardar en llegar un aviso firmado (la documentación sugiere rechazar los viejos)
TOLERANCIA_FIRMA = timedelta(minutes=10)
RESPUESTA_COMENTARIO = ("¡Hola! 😊 Gracias por escribirnos. Te pasamos toda la info por mensaje directo o por "
                        "WhatsApp (el enlace está en nuestro perfil) 💬")
LIMITE_COMENTARIO = 150  # TikTok acepta más, pero en público se responde corto

# Palabras que muestran que la persona pide información (se comparan sin tildes y en minúsculas)
PIDE_INFO = re.compile(
    r"\b(info|informacion|informes|precio|precios|costo|costos|cuanto|cuesta|vale|valor|tarifa|donde|ubicacion|"
    r"direccion|queda|horario|horarios|atienden|agendar|agenda|cita|turno|reservar|reserva|whatsapp|wsp|numero|"
    r"contacto|interesa|interesada|interesado|quiero|quisiera|me gustaria|como hago|sirve para|duele|sesiones|"
    r"promo|promocion|descuento)\b")


@dataclass(frozen=True)
class AppTikTok:
    """Los datos de la app de desarrollador (de Hugo) que dio TikTok en My Apps > App Detail."""
    app_id: str = ""
    secreto: str = ""
    url_autorizacion: str = ""

    @property
    def lista(self) -> bool:
        return bool(self.app_id and self.secreto)


def app_del_entorno(entorno=None) -> AppTikTok:
    entorno = os.environ if entorno is None else entorno
    return AppTikTok(entorno.get("TIKTOK_APP_ID", "").strip(), entorno.get("TIKTOK_SECRET", "").strip(),
                     entorno.get("TIKTOK_URL_AUTORIZACION", "").strip())


@dataclass(frozen=True)
class ComentarioTikTok:
    """Un comentario nuevo en un video de la cuenta (evento comment.update, acción insert)."""
    id: str
    video_id: str
    persona: str  # unique_identifier de quien comenta
    texto: str


# ------------------------------------------------------------------ configuración de la empresa
def config_de(empresa: dict) -> dict:
    c = dict(empresa.get("tiktok") or {})
    c.setdefault("open_id", "")
    c.setdefault("conectado", "")
    c.setdefault("permisos", "")
    c.setdefault("mensajes", False)
    c.setdefault("comentarios", False)
    c.setdefault("respuesta_comentario", "")
    return c


def conectada(empresa: dict) -> bool:
    return bool(config_de(empresa)["open_id"] and empresa.get("tiktok_token_cif"))


def texto_para_comentario(empresa: dict) -> str:
    texto = (config_de(empresa)["respuesta_comentario"] or RESPUESTA_COMENTARIO).strip()
    return texto[:LIMITE_COMENTARIO]


def empresa_de_cuenta(empresas: list[dict], open_id: str) -> dict | None:
    """La empresa que conectó esa cuenta de TikTok (el aviso trae el open_id de la cuenta)."""
    for e in empresas:
        if open_id and config_de(e)["open_id"] == open_id:
            return e
    return None


# ------------------------------------------------------------------ firma y avisos
def firma_valida(cuerpo: bytes, cabecera: str | None, secreto: str, ahora: datetime) -> bool:
    """Cabecera "Tiktok-Signature: t=<segundos>,s=<hex>" con HMAC-SHA256(secreto, "<t>.<cuerpo>")."""
    if not cabecera or not secreto:
        return False
    partes = dict(p.split("=", 1) for p in cabecera.split(",") if "=" in p)
    t, s = partes.get("t", "").strip(), partes.get("s", "").strip()
    if not t.isdigit() or not s:
        return False
    esperada = hmac.new(secreto.encode(), t.encode() + b"." + cuerpo, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(esperada, s):
        return False
    return abs(ahora.timestamp() - int(t)) <= TOLERANCIA_FIRMA.total_seconds()


def _contenido(aviso: dict) -> dict:
    contenido = aviso.get("content")
    if isinstance(contenido, str):
        try:
            contenido = json.loads(contenido)
        except ValueError:
            return {}
    return contenido if isinstance(contenido, dict) else {}


def extraer(aviso) -> tuple[str, list[reglas.MensajeEntrante], list[ComentarioTikTok]]:
    """(open_id de la cuenta, mensajes directos, comentarios nuevos) de un aviso del webhook."""
    if not isinstance(aviso, dict):
        return "", [], []
    cuenta = str(aviso.get("user_openid") or "")
    evento = aviso.get("event")
    c = _contenido(aviso)
    if evento == "im_receive_msg":
        quien = c.get("from_user") or {}
        conversacion, mid = str(c.get("conversation_id") or ""), str(c.get("message_id") or "")
        if quien.get("role") == "business_account" or not conversacion or not mid:
            return cuenta, [], []
        tipo = str(c.get("type") or "")
        if tipo == "text":
            texto = str((c.get("text") or {}).get("body") or "").strip()
            msg = reglas.MensajeEntrante(mid, PREFIJO + conversacion, "text", texto, nombre=str(c.get("from") or "")[:80])
        else:
            # Fotos, stickers, videos compartidos: se anotan pero no se bajan (el bot no las lee por TikTok)
            tipo = {"image": "image", "sticker": "sticker", "video": "video", "share_post": "video"}.get(tipo, tipo or "desconocido")
            msg = reglas.MensajeEntrante(mid, PREFIJO + conversacion, tipo, "", nombre=str(c.get("from") or "")[:80])
        return cuenta, [msg], []
    if evento == "comment.update":
        if c.get("comment_type") != "comment" or c.get("comment_action") != "insert":
            return cuenta, [], []
        cid, video = str(c.get("comment_id") or ""), str(c.get("video_id") or "")
        if not cid or not video:
            return cuenta, [], []
        return cuenta, [], [ComentarioTikTok(cid, video, str(c.get("unique_identifier") or ""), str(c.get("text") or "").strip())]
    return cuenta, [], []


def _sin_tildes(texto: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(ch) != "Mn")


def pide_informacion(texto: str) -> bool:
    """True si el comentario pide información (precio, dónde, cita…). Emojis, saludos o elogios no."""
    limpio = _sin_tildes(texto or "")
    if len(limpio) > 400:
        return False
    return bool(PIDE_INFO.search(limpio)) or ("?" in limpio and len(re.findall(r"[a-z]", limpio)) >= 4)


# ------------------------------------------------------------------ API
class ApiTikTok:
    """Llamadas a la API de TikTok for Business. Cada método devuelve (ok, datos o texto del error)."""

    def __init__(self, app: AppTikTok, sesion=None, timeout: int = 20):
        self._app = app
        self._sesion = sesion or requests.Session()
        self._timeout = timeout

    def _post(self, ruta: str, cuerpo: dict, token: str = "") -> tuple[bool, dict | str]:
        cabeceras = {"Content-Type": "application/json"}
        if token:
            cabeceras["Access-Token"] = token
        try:
            r = self._sesion.post(f"{API}{ruta}", json=cuerpo, headers=cabeceras, timeout=self._timeout)
            datos = r.json()
        except (requests.RequestException, ValueError) as e:
            return False, f"No se pudo hablar con TikTok ({e.__class__.__name__})."
        if not isinstance(datos, dict):
            return False, "TikTok respondió algo que no se entiende."
        if datos.get("code") != 0:
            return False, f"TikTok respondió: {datos.get('message') or datos.get('code')}"
        return True, datos.get("data") or {}

    def canjear_codigo(self, codigo: str, redirect_uri: str) -> tuple[bool, dict | str]:
        return self._post("/tt_user/oauth2/token/", {
            "client_id": self._app.app_id, "client_secret": self._app.secreto, "grant_type": "authorization_code",
            "auth_code": codigo, "redirect_uri": redirect_uri})

    def renovar(self, refresh_token: str) -> tuple[bool, dict | str]:
        return self._post("/tt_user/oauth2/refresh_token/", {
            "client_id": self._app.app_id, "client_secret": self._app.secreto, "grant_type": "refresh_token",
            "refresh_token": refresh_token})

    def registrar_webhook(self, tipo: str, callback: str) -> tuple[bool, dict | str]:
        """tipo: DIRECT_MESSAGE (mensajes) o COMMENT (comentarios). Es de la app: sirve para todas las empresas."""
        return self._post("/business/webhook/update/", {
            "app_id": self._app.app_id, "secret": self._app.secreto, "event_type": tipo, "callback_url": callback})

    def enviar_texto(self, token: str, cuenta: str, conversacion: str, texto: str) -> tuple[bool, dict | str]:
        return self._post("/business/message/send/", {
            "business_id": cuenta, "recipient_type": "CONVERSATION", "recipient": conversacion,
            "message_type": "TEXT", "text": {"body": texto}}, token)

    def responder_comentario(self, token: str, cuenta: str, video_id: str, comentario_id: str, texto: str) -> tuple[bool, dict | str]:
        return self._post("/business/comment/reply/create/", {
            "business_id": cuenta, "video_id": video_id, "comment_id": comentario_id, "text": texto}, token)


def tokens_de_respuesta(datos: dict, ahora: datetime) -> dict:
    """Lo que se guarda (cifrado) de la respuesta de /tt_user/oauth2/token/ o /refresh_token/."""
    return {"access": str(datos.get("access_token") or ""), "refresh": str(datos.get("refresh_token") or ""),
            "vence": (ahora + timedelta(seconds=int(datos.get("expires_in") or 86400))).timestamp()}


class CuentaTikTok:
    """La cuenta de TikTok de una empresa: renueva el token cuando vence y lo guarda cifrado.

    Tiene la forma de un canal de `Mensajeria` (enviar_texto, enviar_imagen).
    """
    _candados: dict[int, threading.Lock] = {}
    _candado_general = threading.Lock()

    def __init__(self, empresa: dict, almacen, cifrador, api: ApiTikTok, reloj=None):
        self._eid = empresa["id"]
        self._open_id = config_de(empresa)["open_id"]
        self._almacen = almacen
        self._cifrador = cifrador
        self._api = api
        self._reloj = reloj or (lambda: datetime.now(timezone.utc))

    def _candado(self) -> threading.Lock:
        with self._candado_general:
            return self._candados.setdefault(self._eid, threading.Lock())

    def token(self) -> str:
        """El access token vigente; si vence en menos de 10 minutos, se renueva antes."""
        with self._candado():
            empresa = self._almacen.empresa(self._eid) or {}
            try:
                guardado = json.loads(self._cifrador.descifrar(empresa.get("tiktok_token_cif", "")) or "{}")
            except ValueError:
                guardado = {}
            ahora = self._reloj()
            if guardado.get("access") and float(guardado.get("vence") or 0) - ahora.timestamp() > 600:
                return guardado["access"]
            if not guardado.get("refresh"):
                return ""
            ok, datos = self._api.renovar(guardado["refresh"])
            if not ok:
                log.error("[empresa %s] no se pudo renovar el token de TikTok: %s", self._eid, datos)
                self._almacen.registrar_evento(self._eid, "canales", f"TikTok: no se pudo renovar la conexión ({datos}). "
                                               "Vuelve a conectar TikTok en Canales.", ahora)
                return ""
            nuevos = tokens_de_respuesta(datos, ahora)
            nuevos["refresh"] = nuevos["refresh"] or guardado["refresh"]
            self._almacen.actualizar_empresa(self._eid, {"tiktok_token_cif": self._cifrador.cifrar(json.dumps(nuevos))}, ahora)
            return nuevos["access"]

    def enviar_texto(self, destino: str, texto: str) -> Envio:
        token = self.token()
        if not token:
            return Envio(False, None, "TikTok no está conectado o venció la conexión: vuelve a conectarlo en Canales.")
        from .canales import partir_texto
        envio = Envio(False, None, "Mensaje vacío")
        for parte in partir_texto(texto, reglas.LIMITE_TEXTO["tiktok"]):
            ok, datos = self._api.enviar_texto(token, self._open_id, reglas.id_social(destino), parte)
            envio = Envio(True) if ok else Envio(False, None, str(datos))
            if not ok:
                log.error("TikTok rechazó el envío a %s: %s", reglas.ocultar_numero(destino), datos)
                break
        return envio

    def enviar_imagen(self, destino: str, enlace: str, texto: str = "") -> Envio:
        # Las imágenes en TikTok hay que subirlas antes y no se ven en todos los países: va el texto con el enlace
        return self.enviar_texto(destino, (texto + "\n" if texto else "") + enlace)

    def responder_comentario(self, comentario: ComentarioTikTok, texto: str) -> Envio:
        token = self.token()
        if not token:
            return Envio(False, None, "TikTok no está conectado.")
        ok, datos = self._api.responder_comentario(token, self._open_id, comentario.video_id, comentario.id, texto)
        return Envio(True) if ok else Envio(False, None, str(datos))


def atender_comentario(empresa: dict, comentario: ComentarioTikTok, cuenta: CuentaTikTok, almacen, ahora: datetime) -> str:
    """Responde un comentario si pide información. Una vez por persona y por video. Devuelve qué pasó."""
    eid = empresa["id"]
    if empresa.get("estado") != "activa" or not config_de(empresa)["comentarios"]:
        return "apagado"
    if not almacen.es_nuevo(eid, f"tt-comentario:{comentario.id}", ahora):
        return "repetido"
    if not pide_informacion(comentario.texto):
        return "no pide info"
    if not almacen.es_nuevo(eid, f"tt-respondido:{comentario.video_id}:{comentario.persona or comentario.id}", ahora):
        return "ya respondido"
    envio = cuenta.responder_comentario(comentario, texto_para_comentario(empresa))
    corto = comentario.texto[:60]
    if envio:
        almacen.registrar_evento(eid, "tiktok", f"TikTok: respondí un comentario («{corto}»).", ahora)
        return "respondido"
    almacen.registrar_evento(eid, "tiktok", f"TikTok: no pude responder el comentario «{corto}»: {envio.detalle}", ahora)
    return "falló"


# ------------------------------------------------------------------ conexión (OAuth)
def estado_firmado(eid: int, secreto: str, ahora: datetime, minutos: int = 60) -> str:
    """El `state` del enlace de autorización: empresa, vencimiento y firma (no se puede inventar)."""
    vence = int((ahora + timedelta(minutes=minutos)).timestamp())
    firma = hmac.new(secreto.encode(), f"tiktok:{eid}:{vence}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"{eid}.{vence}.{firma}"


def empresa_del_estado(estado: str, secreto: str, ahora: datetime) -> int | None:
    try:
        eid, vence, firma = (estado or "").split(".")
        eid_n, vence_n = int(eid), int(vence)
    except ValueError:
        return None
    esperada = hmac.new(secreto.encode(), f"tiktok:{eid_n}:{vence_n}".encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(esperada, firma) or ahora.timestamp() > vence_n:
        return None
    return eid_n


def enlace_de_autorizacion(app: AppTikTok, estado: str) -> str:
    """El enlace que da TikTok en My Apps, con el `state` de la empresa agregado."""
    if not app.url_autorizacion:
        return ""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
    partes = urlsplit(app.url_autorizacion)
    consulta = [(k, v) for k, v in parse_qsl(partes.query, keep_blank_values=True) if k != "state"] + [("state", estado)]
    return urlunsplit((partes.scheme, partes.netloc, partes.path, urlencode(consulta), partes.fragment))
