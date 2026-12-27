"""v3.33: el bot ve y oye los videos de WhatsApp, con la misma clave de los audios. Requisito BOT-RF-115."""
import io
import subprocess
from dataclasses import replace
from datetime import timedelta

import pytest
from PIL import Image

from bot import reglas, videos
from bot.servicios import MAX_VIDEOS, Servicios
from conftest import CLIENTE
from test_audios import TranscriptorFalso, whatsapp  # noqa: F401


@pytest.fixture(scope="session")
def hacer_video(tmp_path_factory):
    """Un mp4 de verdad: rojo, verde y azul, un segundo cada uno, con o sin sonido."""
    from imageio_ffmpeg import get_ffmpeg_exe

    def hacer(con_sonido=True):
        salida = tmp_path_factory.mktemp("v") / "v.mp4"
        colores = [x for c in ("red", "lime", "blue") for x in ("-f", "lavfi", "-i", f"color={c}:s=1080x1920:d=1:r=10")]
        sonido = ["-f", "lavfi", "-i", "sine=duration=3"] if con_sonido else []
        subprocess.run([get_ffmpeg_exe(), "-v", "error", *colores, *sonido, "-filter_complex", "[0][1][2]concat=n=3[v]", "-map", "[v]",
                        *(["-map", "3:a"] if con_sonido else []), "-pix_fmt", "yuv420p", str(salida)], check=True)
        return salida.read_bytes()
    return hacer


def _color(jpg):
    with Image.open(io.BytesIO(jpg)) as img:
        return max(img.size), "RGB"[max(range(3), key=lambda i: img.convert("RGB").getpixel((50, 50))[i])]


@pytest.fixture
def ve(almacen, whatsapp, asistente):  # noqa: F811
    def armar(dicho, archivo):
        whatsapp.archivo, t = (archivo, "video/mp4"), TranscriptorFalso(dicho)
        return Servicios(almacen, lambda e: whatsapp, lambda e: asistente, fabrica_transcriptor=lambda e: t), t
    return armar


@pytest.fixture
def video(mensaje):
    return lambda numero=CLIENTE, texto="": replace(mensaje("", tipo="video", numero=numero), media_id="media-1", texto=texto)


# ------------------------------------------------------------------ abrir el video
def test_RF115_saca_imagenes_de_principio_a_fin_y_el_sonido(hacer_video):
    imagenes, sonido = videos.abrir(hacer_video())
    assert [_color(jpg) for jpg, _ in imagenes] == [(videos.LADO, c) for c in "RGB"]
    assert sonido[0].startswith(b"OggS") and sonido[1] == "audio/ogg"


def test_RF115_un_video_sin_sonido_da_solo_imagenes(hacer_video):
    imagenes, sonido = videos.abrir(hacer_video(con_sonido=False))
    assert len(imagenes) == videos.IMAGENES and sonido is None


@pytest.mark.parametrize("basura", [b"", b"no soy un video", b"#EXTM3U\n#EXTINF:1,\nfile:///etc/passwd\n"])
def test_RF115_lo_que_no_es_un_video_no_se_abre(basura):
    assert videos.abrir(basura) == ([], None)


# ------------------------------------------------------------------ en la conversación
def test_RF115_claude_ve_las_imagenes_y_lee_lo_que_se_oye(ve, almacen, empresa, asistente, video, ahora, hacer_video):
    servicios, t = ve("Me salieron estas manchas, ¿tienen algo?", hacer_video())
    servicios.atender(empresa, video(texto="mira"), ahora)
    contenido = " ".join(m["content"] for m in asistente.historiales[0])
    assert "[Mandó un video, con este texto: «mira»]" in contenido and "no puedes" not in contenido
    assert "van 3 imágenes" in contenido and "se oye: «Me salieron estas manchas, ¿tienen algo?»" in contenido
    assert len(asistente.imagenes) == 3 and t.oidos[0][1] == "audio/ogg"
    [c] = almacen.contactos_por_clasificar(1, 10)
    assert ["cliente", "Me salieron estas manchas, ¿tienen algo?"] in c["extracto"] and c["mensajes"] == 1


def test_RF115_sin_clave_queda_como_antes(almacen, whatsapp, asistente, empresa, video, ahora):  # noqa: F811
    Servicios(almacen, lambda e: whatsapp, lambda e: asistente, fabrica_transcriptor=lambda e: None).atender(empresa, video(), ahora)
    assert asistente.historiales[0][-1]["content"] == "[Mandó un video; no puedes verlo]" and not getattr(whatsapp, "descargados", [])


def test_RF115_si_no_se_puede_abrir_claude_lo_sabe(ve, empresa, asistente, video, ahora, whatsapp):  # noqa: F811
    servicios, _ = ve("", b"roto")
    servicios.atender(empresa, video(), ahora)
    assert "no se pudo abrir; no puedes verlo" in asistente.historiales[0][-1]["content"]


def test_RF115_los_videos_que_no_contesta_el_bot_no_salen_de_whatsapp(ve, almacen, empresa, video, ahora, whatsapp):  # noqa: F811
    servicios, t = ve("hola hijo", b"x")
    almacen.agenda_contacto(1, "59170000021", "Tía", True, ahora)
    servicios.atender(empresa, video("59170000021"), ahora)
    almacen.pausar(1, "59170000022", ahora + timedelta(hours=3))
    servicios.atender(empresa, video("59170000022"), ahora)
    assert t.oidos == [] and not getattr(whatsapp, "descargados", [])


def test_RF115_de_muchos_videos_se_abren_los_ultimos(ve, almacen, empresa, whatsapp, ahora):  # noqa: F811
    servicios, _ = ve("", b"roto")
    servicios._ver_videos(empresa, whatsapp, CLIENTE, ["a", "b", "c"], ahora)
    assert whatsapp.descargados == ["b", "c"] and len(whatsapp.descargados) == MAX_VIDEOS
    assert "[Mandó 1 video más; no puedes verlo]" in str(almacen.historial(1, CLIENTE))


def test_RF115_la_nota_dice_lo_que_hay():
    assert reglas.nota_de_video(1, "") == "[Del video: va una imagen suya, antes de las fotos. No se entiende que alguien hable]"
    assert reglas.nota_de_video(0, "Hola") == "[Del video: no se pudo ver la imagen. En el video se oye: «Hola»]"
