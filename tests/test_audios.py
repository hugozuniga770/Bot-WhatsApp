"""v3.30: el bot entiende audios con la clave de Groq de cada negocio. Requisito BOT-RF-110."""
from dataclasses import replace

import pytest

from bot.audios import Transcriptor
from bot.manual import AUDIOS, componer
from bot.servicios import ENCUESTA, SESIONES, Servicios
from conftest import CLIENTE, DUENO, WhatsAppFalso
from test_encuesta_y_vistas import ANA, auto, bo, con_encuesta  # noqa: F401
from test_sesiones import con_sesiones, dice, vino  # noqa: F401

AUDIO = (b"OggS-audio", "audio/ogg; codecs=opus")


class WhatsAppConAudio(WhatsAppFalso):
    archivo = AUDIO

    def enviar_botones(self, numero, texto, botones):
        return self.enviar_texto(numero, texto)


class TranscriptorFalso:
    def __init__(self, dicho):
        self.dicho, self.oidos = dicho, []

    def texto(self, contenido, mime):
        self.oidos.append((contenido, mime))
        return self.dicho


class Respuesta:
    def __init__(self, codigo=200, datos=None):
        self.status_code, self.ok, self._datos = codigo, codigo < 400, datos

    def json(self):
        return self._datos


@pytest.fixture
def whatsapp():
    return WhatsAppConAudio()


@pytest.fixture
def oye(almacen, whatsapp, asistente):
    """(servicios, transcriptor) de un negocio con clave; el audio dice lo que se le pase."""
    def armar(dicho):
        t = TranscriptorFalso(dicho)
        return Servicios(almacen, lambda e: whatsapp, lambda e: asistente, fabrica_transcriptor=lambda e: t), t
    return armar


@pytest.fixture
def audio(mensaje):
    return lambda numero=CLIENTE: replace(mensaje("", tipo="audio", numero=numero), media_id="media-1")


# ------------------------------------------------------------------ Groq
def test_RF110_manda_el_audio_a_groq_en_espanol_y_devuelve_el_texto():
    pedidos = []

    class Sesion:
        def post(self, url, **k):
            pedidos.append((url, k))
            return Respuesta(datos={"text": " Quiero una  cita\n mañana. "})

    assert Transcriptor("gsk_x", Sesion()).texto(*AUDIO) == "Quiero una cita mañana."
    [(url, k)] = pedidos
    assert url == "https://api.groq.com/openai/v1/audio/transcriptions" and k["headers"]["Authorization"] == "Bearer gsk_x"
    assert k["data"]["language"] == "es" and k["files"]["file"] == ("audio.ogg", AUDIO[0], "audio/ogg")


@pytest.mark.parametrize("respuesta", [Respuesta(429), Respuesta(401), Respuesta(datos={"text": "¡Gracias por ver el video!"}), Respuesta(datos={})])
def test_RF110_sin_cupo_sin_voz_o_con_error_no_inventa_nada(respuesta):
    class Sesion:
        def post(self, url, **k):
            return respuesta
    assert Transcriptor("gsk_x", Sesion()).texto(*AUDIO) == ""


# ------------------------------------------------------------------ en la conversación
def test_RF110_claude_recibe_lo_que_dijo_el_paciente(oye, almacen, empresa, asistente, audio, ahora):
    servicios, t = oye("¿Cuánto cuesta la limpieza facial?")
    servicios.atender(empresa, audio(), ahora)
    assert t.oidos == [AUDIO] and asistente.historiales[0][-1]["content"] == "[Audio, pasado a texto] ¿Cuánto cuesta la limpieza facial?"


@pytest.mark.parametrize("caso", ["sin_clave", "no_se_oyo"])
def test_RF110_si_no_se_puede_queda_como_antes(oye, almacen, empresa, asistente, whatsapp, audio, ahora, caso):
    servicios = oye("")[0] if caso == "no_se_oyo" else Servicios(almacen, lambda e: whatsapp, lambda e: asistente, fabrica_transcriptor=lambda e: None)
    servicios.atender(empresa, audio(), ahora)
    assert "no puedes escucharlo" in asistente.historiales[0][-1]["content"]


def test_RF110_los_audios_que_no_contesta_el_bot_no_salen_de_whatsapp(oye, almacen, empresa, audio, ahora):
    from datetime import timedelta
    servicios, t = oye("hola hijo")
    almacen.agenda_contacto(1, "59170000021", "Tía", True, ahora)
    servicios.atender(empresa, audio("59170000021"), ahora)
    almacen.pausar(1, "59170000022", ahora + timedelta(hours=3))
    servicios.atender(empresa, audio("59170000022"), ahora)
    servicios.atender(almacen.actualizar_empresa(1, {"numeros_ignorados": "59170000023"}, ahora), audio("59170000023"), ahora)
    assert t.oidos == []


def test_RF110_el_paciente_contesta_la_encuesta_con_un_audio(oye, almacen, auto, audio):  # noqa: F811
    c, _ = con_encuesta(almacen)
    servicios, _ = oye("Sí, sí fui, doctora.")
    assert servicios.atender(auto, audio(ANA), bo("2026-11-07 17:00")) == ENCUESTA and almacen.cita(1, c["id"])["estado"] == "atendida"


def test_RF110_con_la_encuesta_apagada_el_audio_de_un_contacto_no_sale(oye, almacen, auto, audio):  # noqa: F811
    con_encuesta(almacen)
    almacen.agenda_contacto(1, ANA, "Ana", True, bo("2026-11-07 16:00"))
    e = almacen.actualizar_empresa(1, {"recordatorios": {**auto["recordatorios"], "automatico": False}}, bo("2026-11-07 16:00"))
    servicios, t = oye("Sí fui")
    servicios.atender(e, audio(ANA), bo("2026-11-07 17:00"))
    assert t.oidos == []


def test_RF110_la_duena_cuenta_sesiones_y_cobro_con_un_audio(oye, almacen, asistente, whatsapp, con_sesiones, audio):  # noqa: F811
    c = vino(almacen, bo("2026-11-07 15:00"))
    servicios, t = oye("A Ana le faltan cinco, cada semana, y le cobré doscientos cincuenta")
    servicios.enviar_recordatorios(con_sesiones, bo("2026-11-07 17:30"))
    asistente.respuestas = [dice({"n": 1, "sesiones": 5, "cada_dias": 7, "cobrado": 250})]
    assert servicios.atender(almacen.empresa(1), audio(DUENO), bo("2026-11-07 18:00")) == SESIONES
    assert almacen.cita(1, c["id"])["cobrado"] == 250
    t.dicho = ""
    assert servicios.atender(almacen.empresa(1), audio(DUENO), bo("2026-11-07 18:05")) == SESIONES
    assert whatsapp.enviados[-1] == (DUENO, "No pude escuchar el audio. ¿Me lo escribes?")


@pytest.mark.parametrize("como", ["ignorada", "en_pausa"])
def test_RF110_sin_una_pregunta_abierta_el_audio_de_la_duena_sigue_las_reglas_de_todos(oye, almacen, con_sesiones, audio, como):  # noqa: F811
    from datetime import timedelta
    ahora, (servicios, t) = bo("2026-11-07 18:00"), oye("nota personal")
    if como == "ignorada":
        almacen.actualizar_empresa(1, {"numeros_ignorados": DUENO}, ahora)
    else:
        almacen.pausar(1, DUENO, ahora + timedelta(hours=2))
    servicios.atender(almacen.empresa(1), audio(DUENO), ahora)
    assert t.oidos == []


def test_RF110_lo_que_dijo_queda_en_la_tarjeta_del_cliente(oye, almacen, empresa, audio, ahora):
    servicios, _ = oye("Quiero el láser para mi mamá")
    servicios.atender(empresa, audio(), ahora)
    [c] = almacen.contactos_por_clasificar(1, 10)
    assert ["cliente", "Quiero el láser para mi mamá"] in c["extracto"] and c["mensajes"] == 1


# ------------------------------------------------------------------ panel, manual y privacidad
def test_RF110_la_clave_se_prueba_se_guarda_cifrada_y_se_puede_quitar(admin, almacen, empresa, verificador, config, app):
    web, csrf = admin
    poner = lambda **d: web.post("/panel/empresas/1/atencion", data={"csrf": csrf, **d}, follow_redirects=True).get_data(as_text=True)  # noqa: E731
    assert "Groq no acepta esa clave" in poner(groq_key="otra-cosa") and not almacen.empresa(1).get("groq_key_cif")
    html = poner(groq_key=" gsk_clave_de_prueba_1234 ")
    cifrada = almacen.empresa(1)["groq_key_cif"]
    assert ("groq", "gsk_clave_de_prueba_1234") in verificador.llamadas and "gsk_clave" not in cifrada and "gsk_clave_de_prueba_1234" not in html
    assert AUDIOS in componer(config.plantilla_manual, almacen.empresa(1)) and AUDIOS not in componer(config.plantilla_manual, empresa)
    assert "Groq pasa los audios a texto" in web.get(f"/privacidad/{empresa['slug']}").get_data(as_text=True)
    poner()
    assert almacen.empresa(1)["groq_key_cif"] == cifrada  # vacío: se mantiene
    poner(quitar_groq="1")
    assert not almacen.empresa(1)["groq_key_cif"]
