"""v3.47: el bot agenda por el chat y la página solo muestra tratamientos. Requisito BOT-RF-140."""
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from bot import pagina, reserva_chat, reservas
from bot.encendido import PAGINA, PARTES, SENTIRSE_UNICA, encender
from bot.servicios import Servicios
from bot.web_publica import horas_libres
from conftest import CLIENTE
from test_atencion import WhatsAppConEnlace
from test_avisos import SEDES

LA_PAZ = "America/La_Paz"
TODOS = [{"dia": d, "desde": "08:00", "hasta": "21:00", "sede": s} for d in range(7) for s in ("TOP CENTER", "INCOR")]


@pytest.fixture
def whatsapp():
    return WhatsAppConEnlace()


@pytest.fixture
def lista(almacen, empresa, ahora):
    almacen.anotar_contacto(1, CLIENTE, ahora, fecha=ahora, de="cliente")
    return almacen.actualizar_empresa(1, {
        "whatsapp_redes": "+591 75013150", "web_url": PAGINA, "web_sugerir": True, "web_reservar": True, "web_confirma": "Top Center", "web_partes": PARTES,
        "agendar_chat": True, "sedes_info": SEDES, "mapa_siempre": True, "ubicacion_boton": True,
        "agenda": {"duracion": 30, "turnos": TODOS, "cupos": 2}, "cobro": {"qr_id": 7, "porcentaje": 50, "valoracion": {"TOP CENTER": 250}}}, ahora)


@pytest.fixture
def bot(almacen, whatsapp, asistente):
    return Servicios(almacen, lambda e: whatsapp, lambda e: asistente, url_base="https://bot.test", firmar=lambda t: "firma")


def pedido(almacen, lista, ahora, sede="TOP CENTER", dia=3, **mas):
    d = [x for x in horas_libres(almacen, lista, ahora, LA_PAZ) if x["sede"] == sede][dia]
    return {"nombre": "Ana", "apellido": "Pérez", "motivo": "Facial", "sede": sede, "fecha": d["fecha"], "hora": d["horas"][2], "dijo_que_si": True, **mas}


def citas(almacen):
    p = almacen.paciente_por_telefono(1, CLIENTE)
    return almacen.citas_de_paciente(1, p["id"]) if p else []


def test_RF140_agenda_en_el_chat_y_manda_un_solo_resumen(bot, almacen, lista, whatsapp, asistente, mensaje, ahora):
    asistente.herramientas_a_usar = [("ver_horas_libres", {"sede": "Top Center"}), ("agendar_cita", pedido(almacen, lista, ahora, sede="TOP CENTER"))]
    asistente.respuestas = [""]
    assert bot.atender(lista, mensaje("sí, está bien"), ahora) == "respondido"
    [c] = citas(almacen)
    assert c["estado"] == "confirmada" and c["servicio"] == "Facial" and c["paciente_nombre"] == "Ana Pérez" and reservas.espera_comprobante(c)
    assert {d["sede"] for d in asistente.resultados[0]["dias"]} == {"TOP CENTER"} and len(asistente.resultados[0]["dias"]) <= reserva_chat.MAX_DIAS
    [(_, texto, boton, enlace)] = [e for e in whatsapp.enlaces if e[0] == CLIENTE]  # un solo mensaje, con el mapa: ni otro mapa ni la página
    assert "quedó agendada" in texto and boton == "Abrir en Maps" and enlace.startswith("https://maps") and len(whatsapp.imagenes) == 1
    assert reserva_chat.NOTA in almacen.historial(1, CLIENTE)[-1]["content"]


@pytest.mark.parametrize("sede", ["INCOR", "Clínica INCOR", "incor"])
def test_RF140_en_los_demas_queda_por_confirmar_aunque_lo_nombren_distinto(bot, almacen, lista, asistente, mensaje, ahora, sede):
    asistente.herramientas_a_usar = [("agendar_cita", {**pedido(almacen, lista, ahora, "INCOR"), "sede": sede})]
    bot.atender(lista, mensaje("sí"), ahora)
    assert [(c["sede"], c["estado"]) for c in citas(almacen)] == [("INCOR", "por_confirmar")]


@pytest.mark.parametrize("cambio, motivo", [({"dijo_que_si": False}, "falta_el_si"), ({"nombre": ""}, "falta_nombre"), ({"hora": "03:00"}, "turno_invalido"),
                                            ({"sede": "Otra"}, "turno_invalido"), ({"fecha": "mañana"}, "turno_invalido"), ({"fecha": "2020-01-01"}, "muy_pronto")])
def test_RF140_no_anota_sin_el_si_ni_una_hora_que_no_existe(bot, almacen, lista, asistente, mensaje, ahora, cambio, motivo):
    asistente.herramientas_a_usar = [("agendar_cita", {**pedido(almacen, lista, ahora), **cambio})]
    bot.atender(lista, mensaje("sí"), ahora)
    assert asistente.resultados[0]["motivo"] == motivo and asistente.resultados[0]["que_hacer"] and citas(almacen) == []


def test_RF140_el_apellido_y_el_correo_no_se_exigen(bot, almacen, lista, asistente, mensaje, ahora):
    asistente.herramientas_a_usar = [("agendar_cita", pedido(almacen, lista, ahora, apellido="", correo="no tengo"))]
    bot.atender(lista, mensaje("sí"), ahora)
    assert citas(almacen)[0]["paciente_nombre"] == "Ana" and "no tengo" not in (almacen.contacto_por_numero(1, CLIENTE)["notas"] or "")


def test_RF140_si_ya_tiene_cita_la_cambia_y_no_la_duplica(bot, almacen, lista, asistente, mensaje, ahora):
    asistente.herramientas_a_usar = [("agendar_cita", pedido(almacen, lista, ahora))]
    bot.atender(lista, mensaje("sí"), ahora)
    otra = pedido(almacen, lista, ahora, dia=5)
    asistente.herramientas_a_usar = [("agendar_cita", otra), ("agendar_cita", {**otra, "cambiar": True})]
    bot.atender(lista, mensaje("mejor otro día"), ahora + timedelta(minutes=5))
    assert "Ya tiene una cita" in asistente.extra_sistema and [r["ok"] for r in asistente.resultados] == [False, True]
    [c] = citas(almacen)
    assert c["inicio"].astimezone(ZoneInfo(LA_PAZ)).date().isoformat() == otra["fecha"]


def _hola(bot, lista, asistente, mensaje, ahora, respuesta="Claro, con gusto."):
    asistente.respuestas = [respuesta]
    bot.atender(lista, mensaje("quiero agendar una cita"), ahora)


def test_RF140_ofrece_la_pagina_una_sola_vez(bot, almacen, lista, whatsapp, asistente, mensaje, ahora):
    _hola(bot, lista, asistente, mensaje, ahora)
    [(_, texto, boton, enlace)] = whatsapp.enlaces
    assert "/reservar?r=" in enlace and boton == pagina.BOTON_RESERVA and "por este chat" in texto
    asistente.respuestas = ["Dale.", "Perfecto."]
    bot.atender(lista, mensaje("quiero mi cita para limpieza facial"), ahora + timedelta(minutes=1))
    assert len(whatsapp.enlaces) == 1  # ni otra vez la página ni la de tratamientos en medio de la reserva


def test_RF140_a_los_5_minutos_pregunta_una_vez(bot, almacen, lista, whatsapp, asistente, mensaje, ahora):
    avisos = []
    bot._programar = lambda *a: avisos.append(a)
    _hola(bot, lista, asistente, mensaje, ahora)
    assert avisos == [(reserva_chat.ESPERA, 1, CLIENTE, "preguntar_por_la_reserva")]
    assert not bot.preguntar_por_la_reserva(1, CLIENTE, ahora + timedelta(minutes=4))
    assert bot.preguntar_por_la_reserva(1, CLIENTE, ahora + timedelta(minutes=5, seconds=1))
    assert "no quedó anotada" in whatsapp.enviados[-1][1] and almacen.historial(1, CLIENTE)[-1]["content"] == whatsapp.enviados[-1][1]
    assert not bot.preguntar_por_la_reserva(1, CLIENTE, ahora + timedelta(minutes=20))


def test_RF140_no_pregunta_si_ya_reservo_o_lo_atiende_ella(bot, almacen, lista, whatsapp, asistente, mensaje, ahora):
    _hola(bot, lista, asistente, mensaje, ahora)
    datos = pedido(almacen, lista, ahora)
    bot.reservar_en_la_web(lista, CLIENTE, {**datos, "turno": f"{datos['fecha']}T{datos['hora']}|TOP CENTER", "acepta": True}, ahora + timedelta(minutes=2))
    antes = len(whatsapp.enviados)
    assert citas(almacen) and not bot.preguntar_por_la_reserva(1, CLIENTE, ahora + timedelta(minutes=6)) and len(whatsapp.enviados) == antes


def test_RF140_no_pregunta_si_el_chat_esta_callado(bot, almacen, lista, whatsapp, asistente, mensaje, ahora):
    _hola(bot, lista, asistente, mensaje, ahora)
    almacen.pausar(1, CLIENTE, ahora + timedelta(hours=12))
    assert not bot.preguntar_por_la_reserva(1, CLIENTE, ahora + timedelta(minutes=6))


@pytest.mark.parametrize("respuesta, pregunta", [("¿Qué día te queda mejor?", False), ("¡Perfecto! Cualquier cosa me escribes.", True)])
def test_RF140_si_sigue_la_charla_no_pregunta_dos_veces(bot, lista, asistente, mensaje, ahora, respuesta, pregunta):
    _hola(bot, lista, asistente, mensaje, ahora)
    asistente.respuestas = [respuesta]
    bot.atender(lista, mensaje("ya, gracias"), ahora + timedelta(minutes=3))
    assert not bot.preguntar_por_la_reserva(1, CLIENTE, ahora + timedelta(minutes=6))  # cuenta desde lo último que se habló
    assert bot.preguntar_por_la_reserva(1, CLIENTE, ahora + timedelta(minutes=9)) is pregunta


def test_RF140_la_tarea_de_fondo_pregunta_si_hubo_un_reinicio(bot, almacen, lista, whatsapp, asistente, mensaje, ahora):
    from types import SimpleNamespace
    from bot.app import _preguntar_reservas
    _hola(bot, lista, asistente, mensaje, ahora)
    _preguntar_reservas(SimpleNamespace(servicios=bot, ahora=lambda: ahora + timedelta(minutes=30)), almacen.empresa(1))
    assert "no quedó anotada" in whatsapp.enviados[-1][1]


def test_RF140_a_quien_pregunta_tratamientos_le_va_la_pagina_sin_reservar(bot, lista, whatsapp, asistente, mensaje, ahora):
    asistente.respuestas = ["La limpieza cuesta lo que dice la lista."]
    bot.atender(lista, mensaje("¿qué precio tiene la limpieza facial?"), ahora)
    [(_, texto, boton, enlace)] = whatsapp.enlaces
    assert enlace == f"{PAGINA}/faciales" and boton == pagina.BOTON and "reservar" not in texto and pagina.INVITA_VER in texto


def test_RF140_apagado_sigue_como_antes(bot, almacen, lista, whatsapp, asistente, mensaje, ahora):
    e = almacen.actualizar_empresa(1, {"agendar_chat": False}, ahora)
    bot.atender(e, mensaje("quiero una cita"), ahora)
    assert "/reservar?r=" in whatsapp.enlaces[0][3] and "Agendar por este chat" not in asistente.extra_sistema


def test_RF140_se_enciende_en_sentirse_unica(almacen, empresa, ahora):
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA, "agenda": {"turnos": TODOS}}, ahora)
    encender(almacen, ahora)
    assert reserva_chat.activa(almacen.empresa(1))
    almacen.actualizar_empresa(1, {"agendar_chat": False}, ahora)
    encender(almacen, ahora)
    assert not reserva_chat.activa(almacen.empresa(1))
