"""WhatsApp Cloud API de Meta: enviar mensajes y consultar el estado del numero."""
import logging
from dataclasses import dataclass

import requests

from .reglas import ocultar_numero

log = logging.getLogger(__name__)

GRAPH = "https://graph.facebook.com"


@dataclass(frozen=True)
class Envio:
    ok: bool
    codigo: int | None = None
    detalle: str = ""
    id: str = ""  # el del mensaje en Meta: con él avisa después si lo entregó o no (v3.34)

    def __bool__(self):
        return self.ok


def _id_de(r) -> str:
    try:
        return str(r.json()["messages"][0]["id"])
    except (ValueError, KeyError, IndexError, TypeError):
        return ""


def _error_json(r) -> dict | None:
    """El objeto "error" del JSON de Meta, o None si la respuesta no trae uno."""
    try:
        datos = r.json()
    except ValueError:
        return None
    error = datos.get("error") if isinstance(datos, dict) else None
    return error if isinstance(error, dict) else None


def error_de_meta(r) -> tuple[int | None, str]:
    """Saca el codigo y el mensaje del JSON de error de Meta.

    Si Meta (o un proxy en el medio) responde algo que no es el JSON de siempre, no se cae:
    devuelve el comienzo del texto.
    """
    error = _error_json(r)
    if error is None:
        return None, (getattr(r, "text", "") or "")[:300]
    return error.get("code"), str(error.get("message", ""))


def subcodigo_de_meta(r) -> int | None:
    """El `error_subcode` de Meta (por ejemplo 2018278: fuera de la ventana de 24 horas)."""
    sub = (_error_json(r) or {}).get("error_subcode")
    return sub if isinstance(sub, int) else None


class WhatsApp:
    def __init__(self, token: str, phone_number_id: str, version: str = "v23.0", sesion=None, timeout: int = 20):
        self._token = token
        self._phone_id = phone_number_id
        self._version = version
        self._headers = {"Authorization": f"Bearer {token}"}
        self._sesion = sesion or requests.Session()
        self._timeout = timeout

    def _url(self, ruta: str) -> str:
        return f"{GRAPH}/{self._version}/{ruta}"

    def enviar_texto(self, numero: str, texto: str) -> Envio:
        cuerpo = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": numero,
            "type": "text",
            "text": {"preview_url": False, "body": texto[:4096]},
        }
        try:
            r = self._sesion.post(self._url(f"{self._phone_id}/messages"), json=cuerpo,
                                  headers=self._headers, timeout=self._timeout)
        except requests.RequestException as e:
            log.exception("No se pudo conectar con Meta para enviar a %s", ocultar_numero(numero))
            return Envio(False, None, f"Sin conexión con Meta: {e.__class__.__name__}")
        if r.ok:
            log.info("Enviado a %s", ocultar_numero(numero))
            return Envio(True, id=_id_de(r))
        codigo, mensaje = error_de_meta(r)
        log.error("Meta rechazo el envio a %s: %s %s", ocultar_numero(numero), codigo, mensaje)
        return Envio(False, codigo, mensaje)

    def descargar_media(self, media_id: str, maximo: int = 5 * 1024 * 1024):
        """(ok, (bytes, mime)) o (False, (codigo, mensaje)). Meta da primero la URL y luego el archivo."""
        try:
            r = self._sesion.get(self._url(media_id), headers=self._headers, timeout=self._timeout)
            if not r.ok:
                return False, error_de_meta(r)
            info = r.json()
            if int(info.get("file_size") or 0) > maximo:
                return False, (None, f"El archivo pesa más de {maximo // 1048576} MB.")
            archivo = self._sesion.get(info["url"], headers=self._headers, timeout=self._timeout)
            if not archivo.ok:
                return False, (archivo.status_code, "No se pudo bajar el archivo.")
            if len(archivo.content) > maximo:
                return False, (None, f"El archivo pesa más de {maximo // 1048576} MB.")
            return True, (archivo.content, info.get("mime_type") or archivo.headers.get("Content-Type", "application/octet-stream"))
        except (requests.RequestException, KeyError, ValueError) as e:
            log.exception("No se pudo bajar el archivo %s de Meta", media_id)
            return False, (None, e.__class__.__name__)

    def enviar_imagen(self, numero: str, enlace: str, texto: str = "") -> Envio:
        """Manda una imagen por su dirección pública (por ejemplo, el QR de cobro)."""
        cuerpo = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": numero,
                  "type": "image", "image": {"link": enlace, **({"caption": texto[:1024]} if texto else {})}}
        try:
            r = self._sesion.post(self._url(f"{self._phone_id}/messages"), json=cuerpo, headers=self._headers, timeout=self._timeout)
        except requests.RequestException as e:
            return Envio(False, None, f"Sin conexión con Meta: {e.__class__.__name__}")
        if r.ok:
            return Envio(True, id=_id_de(r))
        codigo, mensaje = error_de_meta(r)
        return Envio(False, codigo, mensaje)

    def enviar_botones(self, numero: str, texto: str, opciones: list[str]) -> Envio:
        """Un mensaje con hasta 3 botones de respuesta (v3.6). Lo que toca el cliente vuelve como texto."""
        cuerpo = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": numero, "type": "interactive",
                  "interactive": {"type": "button", "body": {"text": texto[:1024]}, "action": {"buttons": [
                      {"type": "reply", "reply": {"id": f"op{i}", "title": o[:20]}} for i, o in enumerate(opciones[:3], 1)]}}}
        try:
            r = self._sesion.post(self._url(f"{self._phone_id}/messages"), json=cuerpo, headers=self._headers, timeout=self._timeout)
        except requests.RequestException as e:
            return Envio(False, None, f"Sin conexión con Meta: {e.__class__.__name__}")
        if r.ok:
            return Envio(True, id=_id_de(r))
        codigo, mensaje = error_de_meta(r)
        return Envio(False, codigo, mensaje)

    def enviar_enlace(self, numero: str, texto: str, boton: str, enlace: str) -> Envio:
        """v3.28: un mensaje con un botón que abre una dirección (por ejemplo, el mapa del consultorio)."""
        cuerpo = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": numero, "type": "interactive",
                  "interactive": {"type": "cta_url", "body": {"text": texto[:1024]},
                                  "action": {"name": "cta_url", "parameters": {"display_text": boton[:20], "url": enlace}}}}
        try:
            r = self._sesion.post(self._url(f"{self._phone_id}/messages"), json=cuerpo, headers=self._headers, timeout=self._timeout)
        except requests.RequestException as e:
            return Envio(False, None, f"Sin conexión con Meta: {e.__class__.__name__}")
        return Envio(True, id=_id_de(r)) if r.ok else Envio(False, *error_de_meta(r))

    def enviar_plantilla(self, numero: str, nombre: str, idioma: str, parametros: list[str]) -> Envio:
        """v3.16: un mensaje de plantilla aprobada (lo único que Meta deja mandar fuera de las 24 horas)."""
        cuerpo = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": numero, "type": "template",
                  "template": {"name": nombre, "language": {"code": idioma},
                               "components": [{"type": "body", "parameters": [{"type": "text", "text": p} for p in parametros]}]}}
        try:
            r = self._sesion.post(self._url(f"{self._phone_id}/messages"), json=cuerpo, headers=self._headers, timeout=self._timeout)
        except requests.RequestException as e:
            return Envio(False, None, f"Sin conexión con Meta: {e.__class__.__name__}")
        if r.ok:
            log.info("Plantilla %s enviada a %s", nombre, ocultar_numero(numero))
            return Envio(True, id=_id_de(r))
        codigo, mensaje = error_de_meta(r)
        log.error("Meta rechazo la plantilla %s para %s: %s %s", nombre, ocultar_numero(numero), codigo, mensaje)
        return Envio(False, codigo, mensaje)

    def crear_plantilla(self, waba_id: str, definicion: dict) -> Envio:
        """v3.16: manda una plantilla a revisión de Meta (queda en WhatsApp Manager de la cuenta)."""
        try:
            r = self._sesion.post(self._url(f"{waba_id}/message_templates"), json=definicion, headers=self._headers,
                                  timeout=self._timeout)
        except requests.RequestException as e:
            return Envio(False, None, f"Sin conexión con Meta: {e.__class__.__name__}")
        if r.ok:
            return Envio(True)
        codigo, mensaje = error_de_meta(r)
        return Envio(False, codigo, mensaje)

    def plantillas(self, waba_id: str) -> dict | None:
        """v3.16: nombre -> estado (APPROVED, PENDING, REJECTED…) de las plantillas de la cuenta."""
        try:
            r = self._sesion.get(self._url(f"{waba_id}/message_templates"), params={"fields": "name,status,language", "limit": 200},
                                 headers=self._headers, timeout=self._timeout)
        except requests.RequestException:
            return None
        if not r.ok:
            return None
        return {p.get("name"): p.get("status") for p in (r.json().get("data") or []) if p.get("language", "es").startswith("es")}

    def marcar_escribiendo(self, mensaje_id: str) -> bool:
        """Marca el mensaje como leído y muestra «escribiendo…» al cliente (hasta 25 s o hasta la respuesta)."""
        cuerpo = {"messaging_product": "whatsapp", "status": "read", "message_id": mensaje_id, "typing_indicator": {"type": "text"}}
        try:
            r = self._sesion.post(self._url(f"{self._phone_id}/messages"), json=cuerpo, headers=self._headers, timeout=8)
            return bool(r.ok)
        except requests.RequestException:
            return False

    def info_numero(self):
        """(ok, datos o (codigo, mensaje)). Sirve para validar el token y el Phone number ID."""
        r = self._sesion.get(self._url(self._phone_id), headers=self._headers, timeout=self._timeout,
                             params={"fields": "display_phone_number,verified_name,quality_rating"})
        return (True, r.json()) if r.ok else (False, error_de_meta(r))

    def depurar_token(self, app_id: str, app_secret: str):
        """(ok, datos o (codigo, mensaje)). Valida el App ID + App Secret y dice si el token vence."""
        r = self._sesion.get(self._url("debug_token"), timeout=self._timeout,
                             params={"input_token": self._token, "access_token": f"{app_id}|{app_secret}"})
        return (True, r.json().get("data", {})) if r.ok else (False, error_de_meta(r))
