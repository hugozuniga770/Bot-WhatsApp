"""v3.33: saca de un video de WhatsApp unas imágenes y su sonido (pedido de Hugo del 27/12/2026: «que pueda oír y ver videos o audios»).

Claude no recibe videos, pero sí imágenes; el sonido lo pasa a texto Groq, igual que un audio (`audios.py`).
El video se abre con ffmpeg (lo trae el paquete imageio-ffmpeg) en una carpeta temporal que se borra al terminar: no se guarda nada.
"""
from __future__ import annotations

import logging
import re
import subprocess
import tempfile
import threading
from pathlib import Path

log = logging.getLogger("bot.videos")

MAXIMO = 16 * 1024 * 1024   # lo más que deja mandar WhatsApp en un video
IMAGENES = 3                # repartidas por todo el video
LADO = 768
SEGUNDOS_DE_SONIDO = 300    # el plan gratis de Groq se cuenta por segundo de audio
ESPERA = 20                 # por cada paso de ffmpeg
_uno_a_la_vez = threading.Lock()  # abrir un video gasta memoria, y el servidor es chico


def _ffmpeg(*pedido: str) -> str:
    """Corre ffmpeg y devuelve lo que contó. Un video viene de cualquiera: solo puede leer ese archivo."""
    from imageio_ffmpeg import get_ffmpeg_exe
    r = subprocess.run([get_ffmpeg_exe(), "-nostdin", "-hide_banner", "-y", "-threads", "1", *pedido],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=ESPERA)
    return r.stderr.decode("utf-8", "replace")


def _entrada(archivo: Path) -> tuple[str, ...]:
    return ("-protocol_whitelist", "file", "-f", "mov", "-i", str(archivo))  # «mov» lee los mp4 y 3gp de WhatsApp


def _duracion(contado: str) -> float:
    m = re.search(r"Duration: (\d+):(\d\d):(\d\d(?:\.\d+)?)", contado)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0


def abrir(contenido: bytes) -> tuple[list[tuple[bytes, str]], tuple[bytes, str] | None]:
    """([(jpg, mime)] de principio a fin, (sonido, mime) o None). ([], None) si no es un video que se pueda abrir."""
    with _uno_a_la_vez, tempfile.TemporaryDirectory() as carpeta:
        video, sonido = Path(carpeta, "video"), Path(carpeta, "sonido.ogg")
        video.write_bytes(contenido)
        imagenes = []
        try:
            dura = _duracion(_ffmpeg(*_entrada(video)))
            for i in range(IMAGENES if dura >= 1 else 1):
                salida = Path(carpeta, f"{i}.jpg")
                _ffmpeg("-ss", f"{dura * (2 * i + 1) / (2 * IMAGENES) if dura >= 1 else 0:.2f}", *_entrada(video), "-map", "0:v:0", "-frames:v", "1",
                        "-vf", f"scale={LADO}:{LADO}:force_original_aspect_ratio=decrease", "-pix_fmt", "yuvj420p", str(salida))
                if salida.exists() and salida.stat().st_size:
                    imagenes.append((salida.read_bytes(), "image/jpeg"))
            _ffmpeg(*_entrada(video), "-map", "0:a:0", "-t", str(SEGUNDOS_DE_SONIDO), "-ac", "1", "-ar", "16000", "-c:a", "libopus", "-b:a", "24k", str(sonido))
        except (subprocess.TimeoutExpired, OSError) as e:
            log.warning("No se pudo abrir todo el video: %s", e.__class__.__name__)
        return imagenes, (sonido.read_bytes(), "audio/ogg") if sonido.exists() and sonido.stat().st_size else None
