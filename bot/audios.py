"""v3.30: pasa a texto los audios de WhatsApp (pedido de Hugo del 27/12/2026: «si me mandan un audio, que lo entienda»).

Claude no recibe audio, así que lo escribe Whisper en Groq (console.groq.com/docs/speech-to-text, consultada el 27/12/2026).
Cada negocio usa su propia clave: sin clave, el bot sigue como antes («no puedes escucharlo»).
El audio no se guarda: queda solo el texto, igual que un mensaje escrito.
"""
from __future__ import annotations

import logging

import requests

from . import reglas

log = logging.getLogger("bot.audios")

URL = "https://api.groq.com/openai/v1"
MODELO = "whisper-large-v3-turbo"
MODELO_FINO = "whisper-large-v3"  # v3.46: se equivoca menos con nombres; para lo que dicta la dueña, que son pocos audios
SEGUNDOS = 180                    # lo que dura como mucho un dictado
PISTA = 600                       # Whisper lee hasta 224 tokens de pista
MAXIMO = 5 * 1024 * 1024   # un audio de voz de WhatsApp de media hora pesa menos que esto
LARGO = 3000
_VACIOS = {"", "gracias por ver el video", "subtitulos realizados por la comunidad de amara org"}  # lo que Whisper inventa con un audio en silencio
_EXTENSION = {"audio/ogg": "ogg", "audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/aac": "m4a", "audio/wav": "wav", "audio/webm": "webm"}


class Transcriptor:
    def __init__(self, clave: str, sesion=None, timeout: int = 30):
        self._sesion, self._timeout = sesion or requests.Session(), timeout
        self._headers = {"Authorization": f"Bearer {clave}"}

    def texto(self, contenido: bytes, mime: str, modelo: str = MODELO, pista: str = "") -> str:
        """Lo que dice el audio, o «» si no se pudo (sin clave válida, sin cupo gratis, sin voz).
        `pista`: nombres que pueden salir, escritos como van; Whisper los copia así, y también sus signos."""
        tipo = (mime or "").split(";")[0].strip().lower()
        try:
            r = self._sesion.post(f"{URL}/audio/transcriptions", headers=self._headers, timeout=self._timeout,
                                  files={"file": (f"audio.{_EXTENSION.get(tipo, 'ogg')}", contenido, tipo or "audio/ogg")},
                                  data={"model": modelo, "language": "es", "response_format": "json", "temperature": "0", **({"prompt": pista[:PISTA]} if pista else {})})
            if not r.ok:
                log.warning("Groq no pasó el audio a texto: HTTP %s", r.status_code)
                return ""
            dicho = " ".join(str(r.json().get("text") or "").split())
        except (requests.RequestException, ValueError) as e:
            log.warning("Groq no respondió: %s", e.__class__.__name__)
            return ""
        return "" if reglas._plano(dicho) in _VACIOS else dicho[:LARGO]

    def clave_sirve(self) -> bool | None:
        """True, False (Groq la rechaza) o None si no se pudo saber."""
        try:
            r = self._sesion.get(f"{URL}/models", headers=self._headers, timeout=self._timeout)
        except requests.RequestException:
            return None
        return True if r.ok else False if r.status_code in (401, 403) else None
