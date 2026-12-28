"""v3.26: notificaciones del panel en el celular (Web Push), sin pasar por Meta (BOT-RF-92).

El navegador del celular da una dirección propia de Google, Apple, Mozilla o Microsoft; el bot manda ahí
el aviso, cifrado para ese celular. No cuesta nada y no depende de las 24 horas ni del pago a Meta.

Las llaves que identifican al bot (VAPID) salen de la clave de sesiones: no hay nada nuevo que cargar en
Render. Si esa clave cambia, cada persona tiene que volver a tocar «Activar».
"""
import base64
import hashlib
import hmac
import json
import logging
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

# Solo se manda a los servicios de los navegadores: la dirección la escribe el navegador de quien se suscribe,
# y sin esta lista el bot podría terminar llamando a cualquier dirección.
SERVICIOS = ("fcm.googleapis.com", ".push.apple.com", ".push.services.mozilla.com", ".notify.windows.com")
_ORDEN_P256 = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
HORAS_DE_VIDA = 12  # si el celular está apagado más tiempo, el aviso ya no sirve
LARGO_TEXTO = 600


def _b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


def _es_b64(texto, bytes_esperados: int) -> bool:
    try:
        texto = str(texto)
        return len(base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))) == bytes_esperados
    except ValueError:
        return False


def leer_suscripcion(datos) -> dict | None:
    """Lo que manda el navegador, solo si es una suscripción de verdad de un servicio conocido."""
    if not isinstance(datos, dict) or not isinstance(datos.get("keys"), dict):
        return None
    endpoint, claves = str(datos.get("endpoint") or ""), datos["keys"]
    try:
        partes = urlsplit(endpoint)
        puerto = partes.port
    except ValueError:
        return None
    host = partes.hostname or ""
    if partes.scheme != "https" or partes.username or puerto not in (None, 443) or len(endpoint) > 1000 \
            or not any(host == s or (s.startswith(".") and host.endswith(s)) for s in SERVICIOS):
        return None
    if not _es_b64(claves.get("p256dh"), 65) or not _es_b64(claves.get("auth"), 16):
        return None
    return {"endpoint": endpoint, "keys": {"p256dh": str(claves["p256dh"]), "auth": str(claves["auth"])}}


def es_de(almacen, endpoint: str, empresa_id: int | None, usuario_id: int | None) -> bool:
    """Si ese celular recibe los avisos de esta cuenta. El navegador tiene una sola suscripción para todo el sitio:
    con el panel del negocio y el del administrador en el mismo celular, es de la última que tocó «Activar»."""
    s = almacen.suscripcion(endpoint)
    return bool(s) and (s["empresa_id"], s["usuario_id"]) == (empresa_id, usuario_id)


class Notificador:
    """Manda un aviso a un celular. `enviar` devuelve «ok», «vencida» (hay que borrarla) o «falla»."""

    def __init__(self, secreto: str, contacto: str):
        from cryptography.hazmat.primitives.asymmetric import ec

        semilla = hmac.new(secreto.encode(), b"notificaciones-vapid", hashlib.sha512).digest()
        self._privada = ec.derive_private_key(int.from_bytes(semilla, "big") % (_ORDEN_P256 - 1) + 1, ec.SECP256R1())
        self._contacto = contacto

    @property
    def clave_publica(self) -> str:
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

        return _b64(self._privada.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint))

    def enviar(self, suscripcion: dict, titulo: str, texto: str, enlace: str) -> str:
        from py_vapid import Vapid02
        from pywebpush import WebPushException, webpush

        cuerpo = json.dumps({"titulo": titulo[:120], "texto": texto[:LARGO_TEXTO], "enlace": enlace}, ensure_ascii=False)
        try:
            webpush(suscripcion, cuerpo, vapid_private_key=Vapid02(self._privada), vapid_claims={"sub": self._contacto},
                    ttl=HORAS_DE_VIDA * 3600, timeout=5, headers={"Urgency": "high"})
            return "ok"
        except WebPushException as e:
            codigo = getattr(e.response, "status_code", None)
            if codigo in (404, 410):
                return "vencida"
            log.warning("El servicio de notificaciones respondió %s", codigo)
        except Exception as e:
            log.warning("No se pudo mandar una notificación: %s", e.__class__.__name__)
        return "falla"


def avisar(almacen, notificador, empresa_id: int | None, titulo: str, texto: str, enlace: str, rol: str = "") -> int:
    """A todos los celulares de un negocio (o a los del administrador, con `None`), o solo a los de un rol. Devuelve a cuántos llegó.

    Nunca frena lo que se estaba haciendo: si algo falla, queda en el registro.
    """
    if notificador is None:
        return 0
    enviados = 0
    try:
        for s in almacen.suscripciones(empresa_id):
            if rol and (almacen.usuario(s["usuario_id"]) or {}).get("rol") != rol:
                continue
            resultado = notificador.enviar(s["datos"], titulo, texto, enlace)
            if resultado == "vencida":
                almacen.borrar_suscripcion(s["endpoint"])
            enviados += resultado == "ok"
    except Exception:
        log.exception("No se pudieron mandar las notificaciones")
    return enviados
