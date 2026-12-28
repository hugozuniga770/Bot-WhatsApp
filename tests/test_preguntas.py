"""v3.35: la dueña le pregunta al bot por su agenda y la respuesta le llega al celular. Requisito BOT-RF-117."""
from datetime import timedelta
from urllib.parse import unquote

import pytest

from bot import preguntas, reglas
from bot.encendido import SENTIRSE_UNICA, encender
from bot.reglas import EcoDelNegocio
from bot.servicios import ECO, NOTA, PREGUNTA, PREGUNTA_SIN_CELULAR
from conftest import CLIENTE
from test_hoy_y_solicitudes import (ANA, LUIS, ZONA, activa, app, celular, entrar, notificador, pide_cita, servicios, suscripcion,  # noqa: F401
                                    usuario, whatsapp)

NEGOCIO = "59175000000"
RESPUESTA = "Tienes 2 pacientes:\n• 15:00 Ana Paz, Top Center, +59170000011\n• 18:30 Luis Gómez, INCOR, +59170000012"


@pytest.fixture
def duena(almacen, activa, ahora):  # noqa: F811
    return almacen.actualizar_empresa(1, {"preguntas_duena": True, "whatsapp_redes": "+591 75000000"}, ahora)


@pytest.fixture
def hoy(ahora):
    return reglas.dia_local(ahora, ZONA)


@pytest.fixture
def citas(almacen, duena, ahora, hoy):
    """Hoy: Ana a las 15:00, Luis a las 18:30 y Eva cancelada. Mañana: Ana a las 9:00."""
    inicio, _ = reglas.rango_del_dia(hoy, ZONA)
    ana = almacen.crear_paciente(1, "Ana Paz", ANA, ahora)
    luis = almacen.crear_paciente(1, "Luis Gómez", LUIS, ahora)
    eva = almacen.crear_paciente(1, "Eva Sol", "59170000013", ahora)

    def cita(p, horas, sede, estado="confirmada"):
        desde = inicio + timedelta(hours=horas)
        return almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": desde, "fin": desde + timedelta(minutes=30), "sede": sede,
                                      "servicio": "valoración", "estado": estado, "adelanto": 250}, ahora)
    return [cita(ana, 15, "Top Center"), cita(luis, 18.5, "INCOR", "por_confirmar"), cita(eva, 16, "INCOR", "cancelada"), cita(ana, 33, "Top Center")]


@pytest.fixture
def consulta(almacen, citas, ahora):
    return preguntas.Consulta(almacen, almacen.empresa(1), ahora, ZONA)


def escribe(servicios, almacen, texto, ahora, id_="e1", numero=NEGOCIO, tipo="text", media=""):  # noqa: F811
    return servicios.registrar_eco(almacen.empresa(1), EcoDelNegocio(id_, numero, tipo, texto, media), ahora)


def ver_hoy(hoy):
    return ("ver_agenda", {"desde": str(hoy), "hasta": str(hoy)})


# ------------------------------------------------------------------ lo que mira
def test_RF117_ve_las_citas_del_dia_sin_canceladas_ni_dinero(consulta, hoy):
    r = consulta.ejecutar(*ver_hoy(hoy))
    assert r["cuantas"] == 2 and [(c["hora"], c["paciente"], c["consultorio"], c["telefono"]) for c in r["citas"]] == [
        ("15:00", "Ana Paz", "Top Center", f"+{ANA}"), ("18:30", "Luis Gómez", "INCOR", f"+{LUIS}")]
    assert "250" not in str(r) and "adelanto" not in str(r) and r["citas"][1]["estado"] == "Por confirmar"


def test_RF117_filtra_por_hora_y_consultorio(consulta, hoy):
    dia = {"desde": str(hoy), "hasta": str(hoy)}
    assert consulta.ejecutar("ver_agenda", {**dia, "hora_desde": "18:00"})["cuantas"] == 1
    assert consulta.ejecutar("ver_agenda", {**dia, "hora_hasta": "18:30"})["cuantas"] == 1  # antes de las 18:30
    assert consulta.ejecutar("ver_agenda", {**dia, "consultorio": "íncor"})["citas"][0]["paciente"] == "Luis Gómez"
    assert consulta.ejecutar("ver_agenda", {"desde": str(hoy), "hasta": str(hoy + timedelta(days=1))})["cuantas"] == 3


@pytest.mark.parametrize("entrada", [{}, {"desde": "mañana"}, {"desde": "2026-12-28", "hasta": "2026-12-01"}, {"desde": "2026-01-01", "hasta": "2026-12-31"},
                                     {"desde": "2026-12-28", "hora_desde": "tarde"}])
def test_RF117_fechas_que_no_sirven_no_rompen_nada(consulta, entrada):
    assert consulta.ejecutar("ver_agenda", entrada)["ok"] is False


def test_RF117_busca_a_un_paciente_sin_tildes(consulta):
    r = consulta.ejecutar("buscar_paciente", {"texto": "gomez luis"})
    assert r["cuantos"] == 1 and r["pacientes"][0]["paciente"] == "Luis Gómez" and r["pacientes"][0]["proximas"][0]["hora"] == "18:30"
    assert consulta.ejecutar("buscar_paciente", {"texto": "Zoe"}) == {"cuantos": 0, "pacientes": []}
    assert consulta.ejecutar("buscar_paciente", {})["ok"] is False and consulta.ejecutar("borrar", {})["ok"] is False


def test_RF117_dice_quien_espera(consulta, almacen, ahora):
    pide_cita(almacen, CLIENTE, "Sol Vera", ahora - timedelta(hours=2))
    r = consulta.ejecutar("quien_espera", {})
    assert r["cuantos"] == 1 and r["esperan"][0]["paciente"] == "Sol Vera" and r["esperan"][0]["telefono"] == f"+{CLIENTE}"


# ------------------------------------------------------------------ desde el chat consigo misma
def test_RF117_pregunta_en_su_propio_chat_y_le_llega_al_celular(servicios, almacen, asistente, notificador, whatsapp, celular, citas, ahora, hoy):  # noqa: F811
    asistente.herramientas_a_usar, asistente.respuestas = [ver_hoy(hoy)], [RESPUESTA]
    assert escribe(servicios, almacen, "Que pacientes tengo hoy", ahora) == PREGUNTA
    assert notificador.enviadas == [(celular["endpoint"], "Que pacientes tengo hoy", RESPUESTA, preguntas.ENLACE)]
    assert str(hoy) in asistente.extra_sistema and whatsapp.enviados == []  # Meta no deja contestarse a sí mismo
    # no es una respuesta a un paciente: ni pausa, ni tarjeta, ni aprendizaje
    assert almacen.pausado_hasta(1, NEGOCIO) is None and almacen.historial(1, NEGOCIO) == [] and almacen.contactos(1) == []
    assert escribe(servicios, almacen, "Que pacientes tengo hoy", ahora) == "duplicado"


def test_RF117_se_acuerda_de_la_pregunta_de_antes(servicios, almacen, asistente, celular, citas, ahora):  # noqa: F811
    asistente.respuestas = ["Hoy tienes 2."]
    escribe(servicios, almacen, "¿Qué tengo hoy?", ahora)
    escribe(servicios, almacen, "¿Y mañana?", ahora + timedelta(minutes=2), "e2")
    assert [m["content"] for m in asistente.historiales[-1]] == ["¿Qué tengo hoy?", "Hoy tienes 2.", "¿Y mañana?"]
    escribe(servicios, almacen, "¿Y el lunes?", ahora + timedelta(hours=3), "e3")
    assert len(asistente.historiales[-1]) == 1


def test_RF117_una_nota_para_ella_no_se_contesta(servicios, almacen, asistente, notificador, celular, duena, ahora):  # noqa: F811
    asistente.respuestas = ["NADA."]
    assert escribe(servicios, almacen, "comprar guantes talla S", ahora) == NOTA
    assert escribe(servicios, almacen, "", ahora, "e2", tipo="image") == NOTA
    assert notificador.enviadas == [] and not almacen.empresa(1).get("preguntas") and len(asistente.historiales) == 1


def test_RF117_apagado_o_a_otro_numero_sigue_como_antes(servicios, almacen, asistente, duena, ahora):  # noqa: F811
    assert escribe(servicios, almacen, "Hola, te espero", ahora, numero=CLIENTE) == ECO
    almacen.actualizar_empresa(1, {"preguntas_duena": False}, ahora)
    assert escribe(servicios, almacen, "Que pacientes tengo hoy", ahora, "e2") == ECO and asistente.historiales == []


def test_RF117_no_le_suena_a_la_asistente(servicios, almacen, asistente, notificador, citas, ahora):  # noqa: F811
    u, _ = usuario(almacen, almacen.empresa(1), ahora, "asistente", "Jorge")
    s = suscripcion(9)
    almacen.guardar_suscripcion(1, u["id"], s["endpoint"], s, ahora)
    assert escribe(servicios, almacen, "¿Qué tengo hoy?", ahora) == PREGUNTA_SIN_CELULAR
    assert notificador.enviadas == [] and almacen.empresa(1)["preguntas"][0]["pregunta"] == "¿Qué tengo hoy?"


def test_RF117_si_claude_falla_se_lo_dice(servicios, almacen, asistente, notificador, celular, duena, ahora):  # noqa: F811
    asistente.error = RuntimeError("sin red")
    assert escribe(servicios, almacen, "¿Qué tengo hoy?", ahora) == PREGUNTA
    assert notificador.enviadas[0][2] == preguntas.FALLO and not almacen.empresa(1).get("preguntas")


def test_RF117_hay_un_tope_por_hora(servicios, almacen, asistente, celular, duena, ahora):  # noqa: F811
    for i in range(preguntas.POR_HORA + 5):
        escribe(servicios, almacen, "¿Qué tengo hoy?", ahora, f"t{i}")
    assert len(asistente.historiales) == preguntas.POR_HORA
    assert escribe(servicios, almacen, "¿Qué tengo hoy?", ahora + timedelta(hours=2), "otra") == PREGUNTA


def test_RF117_tambien_por_audio(servicios, almacen, asistente, notificador, whatsapp, celular, duena, ahora):  # noqa: F811
    class Oye:
        dicho = "¿Qué pacientes tengo para la tarde?"

        def texto(self, datos, mime):
            return self.dicho
    servicios._transcriptor = lambda e: Oye()
    assert escribe(servicios, almacen, "", ahora, tipo="audio", media="m1") == PREGUNTA
    assert whatsapp.descargados == ["m1"] and asistente.historiales[0][-1]["content"] == Oye.dicho
    Oye.dicho = ""
    assert escribe(servicios, almacen, "", ahora, "e2", tipo="audio", media="m2") == PREGUNTA
    assert notificador.enviadas[-1][2] == preguntas.SIN_AUDIO and len(asistente.historiales) == 1
    servicios._transcriptor = None
    assert escribe(servicios, almacen, "", ahora, "e3", tipo="audio", media="m3") == NOTA


def test_RF117_el_eco_de_un_audio_trae_su_archivo():
    aviso = {"entry": [{"changes": [{"field": "smb_message_echoes", "value": {"message_echoes": [
        {"to": NEGOCIO, "id": "a1", "type": "audio", "audio": {"id": "m1"}}, {"to": CLIENTE, "id": "a2", "type": "image", "image": {"id": "m2"}}]}}]}]}
    assert [(e.tipo, e.media_id) for e in reglas.extraer_ecos(aviso)] == [("audio", "m1"), ("image", "")]


# ------------------------------------------------------------------ en el panel
def test_RF117_en_el_panel_pregunta_y_escribe_a_cada_paciente(app, almacen, asistente, citas, ahora, hoy):  # noqa: F811
    web, csrf, _ = entrar(app, almacen, almacen.empresa(1), ahora)
    assert 'action="/negocio/preguntar"' in web.get("/negocio/hoy").text
    asistente.herramientas_a_usar, asistente.respuestas = [ver_hoy(hoy)], [RESPUESTA]
    assert web.post("/negocio/preguntar", data={"csrf": csrf, "texto": "¿Qué pacientes tengo hoy?"}).status_code == 302
    pagina = unquote(web.get("/negocio/preguntar").text)
    assert "18:30 Luis Gómez" in pagina and f'href="https://wa.me/{ANA}?text=Hola, Ana.' in pagina and f'href="https://wa.me/{LUIS}?text=Hola, Luis.' in pagina


def test_RF117_solo_salen_botones_de_quien_nombra(servicios, almacen, asistente, citas, ahora, hoy):  # noqa: F811
    asistente.herramientas_a_usar, asistente.respuestas = [ver_hoy(hoy)], ["A las 18:30 tienes a Luis Gomez."]
    assert [p["numero"] for p in servicios.preguntar(almacen.empresa(1), "¿Quién es la última?", ahora)["personas"]] == [LUIS]


def test_RF117_si_se_borra_la_cita_la_pantalla_sigue(app, almacen, duena, ahora):  # noqa: F811
    almacen.actualizar_empresa(1, {"preguntas": [{"pregunta": "¿Hoy?", "respuesta": "Ana Paz", "fecha": ahora.isoformat(),
                                                  "personas": [{"numero": ANA, "nombre": "Ana Paz", "cita": 999}]}]}, ahora)
    web, csrf, _ = entrar(app, almacen, almacen.empresa(1), ahora)
    assert f'href="https://wa.me/{ANA}"' in web.get("/negocio/preguntar").text
    assert web.post("/negocio/preguntar", data={"csrf": csrf, "texto": " "}).status_code == 302


def test_RF117_apagado_no_existe_en_el_panel(app, almacen, activa, ahora):  # noqa: F811
    web, _, _ = entrar(app, almacen, activa, ahora)
    assert web.get("/negocio/preguntar").status_code == 404 and "/negocio/preguntar" not in web.get("/negocio/hoy").text


def test_RF117_se_enciende_una_vez_y_solo_para_ella(almacen, empresa, ahora):
    encender(almacen, ahora)
    assert not almacen.empresa(1).get("preguntas_duena")
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA}, ahora)
    encender(almacen, ahora)
    assert almacen.empresa(1)["preguntas_duena"] is True
    almacen.actualizar_empresa(1, {"preguntas_duena": False}, ahora)
    encender(almacen, ahora)
    assert almacen.empresa(1)["preguntas_duena"] is False
