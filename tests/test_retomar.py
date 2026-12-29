"""v3.36: el bot no se calla por una respuesta automática, sigue si nadie contesta y nunca da un consultorio sin su mapa.
Requisitos BOT-RF-118 y 119."""
from dataclasses import replace
from datetime import timedelta

import pytest

from bot import reglas, retomar
from bot.encendido import RETOMAR_MIN, SENTIRSE_UNICA, encender
from bot.reglas import EcoDelNegocio, MensajeEntrante
from bot.servicios import AUTOMATICA, DERIVADO, DESCANSO, ECO, PACIENTE, PAUSADO, PENDIENTE, RESPONDIDO, SIN_CREDITO, VACIO, VIEJO, Servicios
from conftest import CLIENTE, WhatsAppFalso
from test_atencion import WhatsAppConEnlace
from test_avisos import SEDES
from test_hoy_y_solicitudes import entrar

MIN = timedelta(minutes=1)
SEG = timedelta(seconds=1)
AUTO = "Puede visitarnos en Clínica INCOR o en el consultorio particular."


class Oido:
    def texto(self, *_):
        return "¿Atienden mañana?"


@pytest.fixture
def wa():
    return WhatsAppConEnlace()


@pytest.fixture
def bot(almacen, empresa, wa, asistente, ahora):
    almacen.actualizar_empresa(1, {"automaticas": True, "retomar_min": 10, "sedes_info": SEDES, "ubicacion_boton": True, "mapa_siempre": True}, ahora)
    alarmas, sueno = [], []
    s = Servicios(almacen, lambda e: wa, lambda e: asistente, dormir=lambda seg: [f() for f in sueno] or None,
                  fabrica_transcriptor=lambda e: Oido(), programar=lambda *a: alarmas.append(a))
    s.alarmas, s.sueno, s.n = alarmas, sueno, 0

    def escribe(texto="Hola", cuando=ahora, **mas):
        s.n += 1
        m = MensajeEntrante(f"m{s.n}", CLIENTE, "text", texto, enviado=int(cuando.timestamp()))
        return s.atender(almacen.empresa(1), replace(m, **mas), cuando)

    def responden(texto="Santa Cruz", cuando=ahora):
        s.n += 1
        return s.registrar_eco(almacen.empresa(1), EcoDelNegocio(f"e{s.n}", CLIENTE, "text", texto, enviado=int(cuando.timestamp())), cuando)
    s.escribe, s.responden = escribe, responden
    return s


@pytest.fixture
def a_mano(bot, ahora):
    """Le contestaron a mano hace un minuto."""
    assert bot.escribe("Hola") == RESPONDIDO
    assert bot.responden(cuando=ahora + MIN) == ECO
    return bot


# ------------------------------------------------------------------ respuestas automáticas
def test_RF118_una_respuesta_automatica_no_calla_al_bot(bot, almacen, asistente, ahora):
    bot._espera_texto = 3
    bot.sueno.append(lambda: bot.sueno.clear() or bot.responden(AUTO, ahora + 2 * SEG))
    assert bot.escribe("¿Dónde están?") == RESPONDIDO  # la automática sale mientras el bot espera
    assert not almacen.pausado_hasta(1, CLIENTE)
    assert asistente.historiales[-1][-1] == {"role": "user", "content": "¿Dónde están?"}
    assert AUTO in asistente.extra_sistema and "Google Maps" in asistente.extra_sistema
    assert not (almacen.empresa(1).get("aprendido") or {}).get("pendientes")


def test_RF118_la_automatica_puede_llegar_antes_que_el_mensaje(bot, almacen, ahora):
    bot.sueno.append(lambda: bot.sueno.clear() or bot.escribe("¿Dónde están?", ahora))
    assert bot.responden(AUTO, ahora + SEG) == AUTOMATICA and not almacen.pausado_hasta(1, CLIENTE)


def test_RF118_lo_escrito_a_mano_si_lo_calla(bot, almacen, ahora):
    bot.escribe("Soy de La Paz")
    assert bot.responden(cuando=ahora + 5 * SEG) == ECO
    assert bot.escribe("¿Y mañana?", ahora + MIN) == PENDIENTE


def test_RF118_apagado_todo_sigue_como_antes(bot, almacen, ahora):
    almacen.actualizar_empresa(1, {"automaticas": False, "retomar_min": 0}, ahora)
    bot.escribe("Hola")
    assert bot.responden(AUTO, ahora + SEG) == ECO and bot.escribe("¿Sí?", ahora + MIN) == PAUSADO
    assert not bot.alarmas and not almacen.empresa(1).get("retomar")


# ------------------------------------------------------------------ nadie siguió la charla
def test_RF118_si_nadie_sigue_contesta_el_bot(a_mano, almacen, wa, asistente, ahora):
    antes = len(wa.enviados)
    assert a_mano.escribe("Soy de La Paz", ahora + 2 * MIN) == PENDIENTE
    assert a_mano.escribe("¿Atienden allá?", ahora + 5 * MIN) == PENDIENTE
    assert a_mano.alarmas == [(10, 1, CLIENTE)]  # cuenta desde lo primero que quedó sin contestar
    assert a_mano.retomar_chat(1, CLIENTE, ahora + 11 * MIN) is None and len(wa.enviados) == antes
    asistente.respuestas = ["Solo en Santa Cruz 😊"]
    assert a_mano.retomar_chat(1, CLIENTE, ahora + 12 * MIN) == RESPONDIDO
    assert wa.enviados[antes:] == [(CLIENTE, "Solo en Santa Cruz 😊")]
    assert [m["content"] for m in asistente.historiales[-1]][-3:] == ["Santa Cruz", "Soy de La Paz", "¿Atienden allá?"]
    assert "contestó a mano" in asistente.extra_sistema
    assert a_mano.retomar_chat(1, CLIENTE, ahora + 13 * MIN) is None  # una sola vez
    asistente.respuestas = ["Claro"]
    assert a_mano.escribe("Gracias, ¿y el precio?", ahora + 14 * MIN) == RESPONDIDO  # ya no está callado


def test_RF118_si_contestan_a_mano_el_bot_no_se_mete(a_mano, almacen, ahora):
    a_mano.escribe("Soy de La Paz", ahora + 2 * MIN)
    assert a_mano.responden("Atendemos en Santa Cruz", ahora + 6 * MIN) == ECO
    assert a_mano.retomar_chat(1, CLIENTE, ahora + 20 * MIN) is None
    assert [m["content"] for m in almacen.historial(1, CLIENTE)][-2:] == ["Soy de La Paz", "Atendemos en Santa Cruz"]


def test_RF118_si_la_pausa_termina_contesta_todo_junto(a_mano, almacen, asistente, wa, ahora):
    a_mano.escribe("¿Dónde están?", ahora + timedelta(hours=11, minutes=55))
    antes = len(asistente.historiales)
    assert a_mano.escribe("¿Hola?", ahora + timedelta(hours=12, minutes=2)) == RESPONDIDO
    assert [m["content"] for m in asistente.historiales[-1]][-2:] == ["¿Dónde están?", "¿Hola?"] and len(wa.enlaces) == 3
    assert a_mano.retomar_chat(1, CLIENTE, ahora + timedelta(hours=12, minutes=6)) is None and len(asistente.historiales) == antes + 1


def test_RF118_un_gracias_no_necesita_respuesta(a_mano, almacen, asistente, wa, ahora):
    a_mano.escribe("Gracias", ahora + 2 * MIN)
    antes, asistente.respuestas = len(wa.enviados), [retomar.NADA]
    assert a_mano.retomar_chat(1, CLIENTE, ahora + 20 * MIN) == VACIO
    assert len(wa.enviados) == antes and a_mano.escribe("¿Atienden hoy?", ahora + 21 * MIN) == PENDIENTE


def test_RF118_si_el_bot_paso_el_chat_a_una_persona_no_vuelve_solo(bot, almacen, asistente, ahora):
    asistente.respuestas = [f"Te paso con la doctora {reglas.MARCA_HUMANO}"]
    bot.escribe("Quiero hablar con la doctora")
    assert bot.escribe("¿Hola?", ahora + MIN) == PAUSADO and not bot.alarmas


def test_RF118_oye_el_audio_solo_cuando_le_toca_contestar(a_mano, almacen, asistente, wa, ahora):
    assert a_mano.escribe("", ahora + 2 * MIN, tipo="audio", media_id="a1") == PENDIENTE
    assert not getattr(wa, "descargados", [])
    a_mano.retomar_chat(1, CLIENTE, ahora + 13 * MIN)
    assert asistente.historiales[-1][-1]["content"] == "[Audio, pasado a texto] ¿Atienden mañana?"


@pytest.mark.parametrize("cambio", [{"numeros_ignorados": CLIENTE}, {"estado": "pausada"}, {"estado": "revision"}])
def test_RF118_no_sigue_si_ya_no_le_toca(a_mano, almacen, wa, ahora, cambio):
    a_mano.escribe("¿Hola?", ahora + 2 * MIN)
    antes = len(wa.enviados)
    almacen.actualizar_empresa(1, cambio, ahora)
    a_mano.retomar_chat(1, CLIENTE, ahora + 20 * MIN)
    assert len(wa.enviados) == antes


def test_RF118_despues_de_24_horas_avisa_en_la_actividad(a_mano, almacen, ahora):
    a_mano.escribe("¿Hola?", ahora + 2 * MIN)
    assert a_mano.retomar_chat(1, CLIENTE, ahora + timedelta(hours=25)) == VIEJO
    assert any("quedó sin respuesta" in e["detalle"] for e in almacen.eventos(1, 5))


def test_RF118_si_whatsapp_no_entrega_queda_para_cuando_vuelva(a_mano, almacen, asistente, ahora):
    a_mano.escribe("¿Hola?", ahora + 2 * MIN)
    almacen.actualizar_empresa(1, {"descansar": True, "descanso": {"activo": True, "rechazados": [CLIENTE]}}, ahora)
    llamadas = len(asistente.historiales)
    assert a_mano.retomar_chat(1, CLIENTE, ahora + 13 * MIN) == DESCANSO and len(asistente.historiales) == llamadas
    assert CLIENTE in almacen.empresa(1)["descanso"]["esperando"] and not almacen.empresa(1)["retomar"]["esperando"]
    almacen.actualizar_empresa(1, {"descanso": {**almacen.empresa(1)["descanso"], "activo": False}}, ahora)
    a_mano.revisar_descanso(almacen.empresa(1), ahora + 30 * MIN)
    assert len(asistente.historiales) == llamadas + 1 and "contestó a mano" in asistente.extra_sistema


def test_RF118_sin_saldo_o_si_se_corta_lo_intenta_de_nuevo(a_mano, almacen, asistente, ahora):
    a_mano.escribe("¿Hola?", ahora + 2 * MIN)
    asistente.error = RuntimeError("credit balance is too low")
    assert a_mano.retomar_chat(1, CLIENTE, ahora + 13 * MIN) == SIN_CREDITO
    asistente.error = None
    assert a_mano.retomar_chat(1, CLIENTE, ahora + 28 * MIN) == RESPONDIDO
    assert [m["content"] for m in almacen.historial(1, CLIENTE)].count("¿Hola?") == 1 and not almacen.empresa(1)["retomar"]["esperando"]


def test_RF118_si_se_reinicia_lo_hace_la_tarea_de_fondo(a_mano, almacen, wa, ahora):
    a_mano.escribe("¿Hola?", ahora + 2 * MIN)
    antes = len(wa.enviados)
    a_mano.revisar_pendientes(almacen.empresa(1), ahora + 5 * MIN)
    assert len(wa.enviados) == antes
    a_mano.revisar_pendientes(almacen.empresa(1), ahora + 15 * MIN)
    assert len(wa.enviados) == antes + 1


# ------------------------------------------------------------------ los que ya estaban callados al publicar
def callado(almacen, numero, ahora, lineas, primero, eco, ultimo=None):
    """Una tarjeta como las que dejaba la v3.35: `eco` es cuándo salió lo último del negocio."""
    almacen.anotar_contacto(1, numero, ahora, fecha=primero, de="cliente", lineas_despues=lineas)
    almacen.anotar_contacto(1, numero, ahora, fecha=ultimo or eco, de="cliente" if ultimo else "negocio")
    almacen.pausar(1, numero, eco + timedelta(hours=12))


def test_RF118_al_publicar_vuelve_a_hablar_y_contesta_a_quien_espera(bot, almacen, wa, asistente, ahora):
    hora = timedelta(hours=1)
    callado(almacen, "59170000021", ahora, [("cliente", "Hola"), ("negocio", AUTO)], ahora - hora, ahora - hora + 2 * SEG)
    callado(almacen, "59170000022", ahora, [("cliente", "¿Dónde están?"), ("negocio", AUTO), ("negocio", "Santa Cruz"), ("cliente", "¿Y por Maps?")],
            ahora - 3 * hora, ahora - hora, ahora - 30 * MIN)
    callado(almacen, "59170000023", ahora, [("cliente", "Quiero una persona"), ("bot", "Te paso"), ("cliente", "¿Hola?")], ahora - hora, ahora - hora, ahora - MIN)
    almacen.actualizar_empresa(1, {"rescatar": True}, ahora)
    bot.revisar_pendientes(almacen.empresa(1), ahora)
    assert not reglas.esta_pausado(almacen.pausado_hasta(1, "59170000021"), ahora)  # lo calló una automática
    assert {n for n, *_ in wa.enviados} == {"59170000022"} and {e[3] for e in wa.enlaces} == {f"https://maps.app.goo.gl/{s}" for s in ("top", "incor", "cies")}
    assert AUTO in asistente.extra_sistema and "¿Dónde están?" in asistente.extra_sistema
    assert reglas.esta_pausado(almacen.pausado_hasta(1, "59170000023"), ahora)  # pidió una persona
    assert almacen.empresa(1)["rescatar"] is False
    antes = len(wa.enviados)
    bot.revisar_pendientes(almacen.empresa(1), ahora + 20 * MIN)
    assert len(wa.enviados) == antes


def test_RF118_en_el_panel_se_le_pide_que_conteste_ya(a_mano, app, almacen, ahora):
    web, csrf, _ = entrar(app, almacen, almacen.empresa(1), ahora)
    a_mano.escribe("¿Hola?", ahora + 2 * MIN)
    pedidos = []
    app.extensions["bot"].servicios.retomar_chat = lambda *a: pedidos.append(a)
    cid = almacen.contacto_por_numero(1, CLIENTE)["id"]
    r = web.post(f"/negocio/clientes/{cid}/reactivar", data={"csrf": csrf}, follow_redirects=True)
    assert "contesta ahora" in r.text and pedidos[0][:2] == (1, CLIENTE) and pedidos[0][3] is True


def test_RF118_borrar_los_datos_borra_lo_pendiente(a_mano, almacen, ahora):
    a_mano.escribe("¿Hola?", ahora + 2 * MIN)
    almacen.borrar_cliente(1, CLIENTE)
    a_mano.olvidar_pendiente(1, CLIENTE, ahora, guardar=False)
    assert not almacen.empresa(1)["retomar"]["esperando"] and not almacen.historial(1, CLIENTE)


def test_RF118_lee_cuando_salio_cada_respuesta():
    def aviso(**mas):
        return {"entry": [{"changes": [{"field": "smb_message_echoes", "value": {"message_echoes": [
            {"id": "x", "to": CLIENTE, "type": "text", "text": {"body": "Hola"}, **mas}]}}]}]}
    assert [reglas.extraer_ecos(aviso(**m))[0].enviado for m in ({"timestamp": "1700000000"}, {}, {"timestamp": "ayer"})] == [1700000000, 0, 0]


def test_RF118_se_enciende_una_vez_y_solo_para_ella(almacen, empresa, ahora):
    encender(almacen, ahora)
    assert not almacen.empresa(1).get("automaticas") and not almacen.empresa(1).get("retomar_min")
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA}, ahora)
    encender(almacen, ahora)
    e = almacen.empresa(1)
    assert e["automaticas"] and e["mapa_siempre"] and e["rescatar"] and e["retomar_min"] == RETOMAR_MIN
    almacen.actualizar_empresa(1, {"retomar_min": 0, "rescatar": False}, ahora)
    encender(almacen, ahora)
    assert almacen.empresa(1)["retomar_min"] == 0 and not almacen.empresa(1)["rescatar"]


# ------------------------------------------------------------------ RF-119: nunca un consultorio sin su mapa
def test_RF119_cada_consultorio_va_con_su_boton_y_sin_el_enlace_a_la_vista(bot, wa, asistente, almacen):
    asistente.herramientas_a_usar = [("enviar_ubicacion", {})]
    bot.escribe("¿Dónde están?")
    assert len(wa.enlaces) == 3 and all(boton == "Abrir en Maps" and "https://" not in texto for _, texto, boton, _ in wa.enlaces)
    assert almacen.historial(1, CLIENTE)[-1]["content"].count("https://maps.app.goo.gl/") == 3


def test_RF119_si_nombra_un_consultorio_manda_su_mapa_una_vez(bot, wa, asistente, ahora):
    asistente.respuestas = ["Atiende en Top Center los lunes", "Sí, en Top Center", "En INCOR también"]
    bot.escribe("¿Qué días atiende?")
    assert [e[3] for e in wa.enlaces] == ["https://maps.app.goo.gl/top"]
    bot.escribe("¿Lunes?", ahora + MIN)
    assert len(wa.enlaces) == 1
    bot.escribe("¿Y por la mañana?", ahora + 2 * MIN)
    assert [e[3] for e in wa.enlaces][1:] == ["https://maps.app.goo.gl/incor"]


def test_RF119_si_el_boton_falla_va_el_enlace_en_el_texto(almacen, empresa, asistente, mensaje, ahora):
    almacen.actualizar_empresa(1, {"sedes_info": SEDES, "ubicacion_boton": True, "mapa_siempre": True}, ahora)
    wa = WhatsAppFalso()  # sin botones
    asistente.respuestas = ["Atiende en Top Center"]
    Servicios(almacen, lambda e: wa, lambda e: asistente).atender(almacen.empresa(1), mensaje("¿Qué días?"), ahora)
    assert "https://maps.app.goo.gl/top" in wa.enviados[-1][1]


def test_RF119_una_respuesta_rapida_sin_mapa_no_sirve(bot, almacen, wa, asistente, ahora):
    almacen.actualizar_empresa(1, {"respuestas_rapidas": "ubicación => Estamos en Top Center. Más en https://ejemplo.com\nhorario => De lunes a viernes"}, ahora)
    bot.escribe("Horario")
    assert not asistente.historiales and wa.enviados[-1][1] == "De lunes a viernes"
    bot.escribe("Ubicación", ahora + MIN)
    assert asistente.historiales and len(wa.enlaces) == 3


def test_RF119_tambien_si_lo_nombra_en_unos_botones(bot, wa, asistente):
    asistente.herramientas_a_usar = [("enviar_botones", {"texto": "¿Dónde prefiere?", "opciones": ["Top Center", "INCOR"]})]
    asistente.respuestas = [""]
    wa.enviar_botones = lambda *a, **k: wa.enviar_texto(CLIENTE, "botones")
    bot.escribe("Quiero una cita")
    assert {e[3] for e in wa.enlaces} == {"https://maps.app.goo.gl/top", "https://maps.app.goo.gl/incor"}


# ------------------------------------------------------------------ v3.36.1: retomar mientras el bot descansa
def test_RF118_descansando_prueba_una_vez_con_quien_retoma(a_mano, almacen, asistente, wa, ahora):
    a_mano.escribe("¿Hola?", ahora + 2 * MIN)
    almacen.actualizar_empresa(1, {"descansar": True, "descanso": {"activo": True}}, ahora)
    antes = len(wa.enviados)
    assert a_mano.retomar_chat(1, CLIENTE, ahora + 13 * MIN) == RESPONDIDO and len(wa.enviados) == antes + 1


def test_RF118_los_que_ya_estaban_en_la_fila_tambien(a_mano, almacen, asistente, wa, ahora):
    a_mano.escribe("¿Hola?", ahora + 2 * MIN)
    almacen.actualizar_empresa(1, {"descansar": True, "descanso": {"activo": True, "rechazados": [CLIENTE]}}, ahora)
    a_mano.retomar_chat(1, CLIENTE, ahora + 13 * MIN)
    d = almacen.empresa(1)["descanso"]
    otro = {**d["esperando"][CLIENTE], "retomado": False}
    almacen.actualizar_empresa(1, {"descanso": {**d, "rechazados": [], "esperando": {CLIENTE: d["esperando"][CLIENTE], "59170000031": otro},
                                                "prueba": {"numero": "x", "id": "y", "fecha": (ahora + 13 * MIN).isoformat(), "rechazada": True}}}, ahora)
    llamadas = len(asistente.historiales)
    a_mano.revisar_descanso(almacen.empresa(1), ahora + 15 * MIN)
    assert len(asistente.historiales) == llamadas + 1 and list(almacen.empresa(1)["descanso"]["esperando"]) == ["59170000031"]


def test_RF118_recuerda_que_llego_por_un_anuncio(a_mano, almacen, asistente, ahora):
    a_mano.escribe("Info", ahora + 2 * MIN, anuncio="Piso pélvico")
    a_mano.retomar_chat(1, CLIENTE, ahora + 13 * MIN)
    assert asistente.historiales[-1][-1]["content"] == "[Llegó desde un anuncio de Meta. Piso pélvico]\nInfo"


# ------------------------------------------------------------------ v3.36.2: a quien solo le contestó una respuesta automática
@pytest.fixture
def viejos(bot, almacen, ahora):
    """Como quedaban los chats antes de la v3.36, hace 5 horas y con la pausa ya terminada: {quién: número}."""
    almacen.actualizar_empresa(1, {"automaticas": False, "retomar_min": 0, "pausa_horas": 2}, ahora)
    hora, quienes = ahora - timedelta(hours=5), {}

    def chat(quien, *pasos):
        numero = quienes[quien] = f"591700001{len(quienes):02}"
        for i, (de, texto, seg) in enumerate(pasos):
            cuando, id_ = hora + seg * SEG, f"{quien}{i}"
            if de == "ella" and pasos[i - 1][0] == "callado":
                continue  # ya salió mientras el bot esperaba
            if de == "ella":
                bot.registrar_eco(almacen.empresa(1), EcoDelNegocio(id_, numero, "text" if texto else "interactive", texto), cuando)
            else:
                bot._espera_texto = 3 if de == "callado" else 0
                bot.sueno[:] = [lambda s=pasos[i + 1]: bot.sueno.clear() or bot.registrar_eco(
                    almacen.empresa(1), EcoDelNegocio(f"{id_}a", numero, "text" if s[1] else "interactive", s[1]), hora + s[2] * SEG)] if de == "callado" else []
                bot.atender(almacen.empresa(1), MensajeEntrante(id_, numero, "text", texto), cuando)
    chat("sola", ("callado", "¿Dónde están?", 0), ("ella", AUTO, 2))
    chat("siguio", ("callado", "Info", 0), ("ella", AUTO, 1), ("cliente", "¿Cuánto cuesta?", 50))
    chat("sin_texto", ("callado", "Hola", 0), ("ella", "", 2))
    chat("dos", ("callado", "¿Dónde queda?", 0), ("ella", AUTO, 1), ("ella", "¡Gracias por escribir!", 3))
    chat("eco_antes", ("ella", AUTO, 0), ("cliente", "¿Dónde es?", 1))
    chat("a_mano", ("callado", "Hola", 0), ("ella", AUTO, 2), ("ella", "Le cuento que…", 600))
    chat("del_bot", ("cliente", "Hola", 0))
    almacen.actualizar_empresa(1, {"automaticas": True, "retomar_min": 10, "rescatar_automaticas": True}, ahora)
    return quienes


def test_RF118_les_escribe_una_vez_a_quienes_solo_recibieron_la_automatica(bot, viejos, almacen, wa, asistente, ahora):
    wa.enviados.clear()
    asistente.historiales.clear()
    bot.revisar_pendientes(almacen.empresa(1), ahora)
    assert {n for n, _ in wa.enviados} == {viejos[q] for q in ("sola", "siguio", "sin_texto", "dos", "eco_antes")}
    assert {e[0] for e in wa.enlaces} == {viejos["sola"], viejos["dos"], viejos["eco_antes"]} and len(wa.enlaces) == 9  # preguntaron dónde es
    assert "Info\n¿Cuánto cuesta?" in [h[-1]["content"] for h in asistente.historiales]
    assert "Discúlpate" in asistente.extra_sistema and "contestó a mano" not in asistente.extra_sistema
    antes = len(wa.enviados)
    bot.revisar_pendientes(almacen.empresa(1), ahora + 20 * MIN)
    assert len(wa.enviados) == antes and not almacen.empresa(1)["rescatar_automaticas"]


def test_RF118_no_les_escribe_si_ya_paso_un_dia_o_estan_en_los_contactos(bot, viejos, almacen, wa, ahora):
    wa.enviados.clear()
    almacen.agenda_contacto(1, viejos["sola"], "Ana", True, ahora)
    bot._rescatar_automaticas(1, ahora)
    assert set(almacen.empresa(1)["retomar"]["esperando"]) == {viejos[q] for q in ("siguio", "sin_texto", "dos", "eco_antes")}
    almacen.actualizar_empresa(1, {"retomar": {}}, ahora)
    bot._rescatar_automaticas(1, ahora + timedelta(hours=20))
    assert not almacen.empresa(1)["retomar"]["esperando"]


def test_RF118_ese_rescate_se_pide_una_vez_y_solo_para_ella(almacen, empresa, ahora):
    encender(almacen, ahora)
    assert not almacen.empresa(1).get("rescatar_automaticas")
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA}, ahora)
    encender(almacen, ahora)
    assert almacen.empresa(1)["rescatar_automaticas"]
    almacen.actualizar_empresa(1, {"rescatar_automaticas": False}, ahora)
    encender(almacen, ahora)
    assert not almacen.empresa(1)["rescatar_automaticas"]


# ------------------------------------------------------------------ v3.40: también si es paciente o el bot pasó el chat a la dueña
@pytest.fixture
def siempre(bot, almacen, ahora):
    almacen.actualizar_empresa(1, {"retomar_siempre": True, "pausa_horas": 12}, ahora)
    return bot


def test_RF118_a_una_paciente_que_nadie_le_escribe_le_contesta_el_bot(siempre, almacen, wa, asistente, ahora):
    assert siempre.escribe("Hola, ya soy paciente de la doctora. ¿Tienen turno mañana?") == PACIENTE
    assert siempre.alarmas == [(10, 1, CLIENTE)]
    assert siempre.retomar_chat(1, CLIENTE, ahora + 9 * MIN) is None
    antes = len(wa.enviados)
    asistente.respuestas = ["Disculpe la espera. ¿A qué hora le queda bien? [PACIENTE_ANTIGUO]"]
    assert siempre.retomar_chat(1, CLIENTE, ahora + 11 * MIN) == RESPONDIDO
    assert wa.enviados[antes:] == [(CLIENTE, "Disculpe la espera. ¿A qué hora le queda bien?")]
    assert asistente.historiales[-1][-1] == {"role": "user", "content": retomar.NADIE_SIGUIO}
    assert retomar.NOTA_PASADO in asistente.extra_sistema
    assert retomar.NADIE_SIGUIO not in str(almacen.historial(1, CLIENTE))
    asistente.respuestas = ["Listo, a las 10"]
    assert siempre.escribe("Como quedamos, a las 10", ahora + 12 * MIN) == RESPONDIDO  # ya no está callado ni se le repite el aviso
    assert retomar.NOTA_PACIENTE in asistente.extra_sistema
    assert siempre.retomar_chat(1, CLIENTE, ahora + 40 * MIN) is None


def test_RF118_si_ella_le_contesta_a_su_paciente_y_no_sigue_sigue_el_bot(siempre, almacen, asistente, ahora):
    siempre.escribe("Ya soy paciente")
    assert siempre.responden("¡Hola! ¿Cómo sigues?", ahora + 3 * MIN) == ECO
    assert siempre.retomar_chat(1, CLIENTE, ahora + 11 * MIN) is None  # ella ya le contestó
    assert siempre.escribe("Bien, ¿cuándo voy?", ahora + 20 * MIN) == PENDIENTE
    assert siempre.retomar_chat(1, CLIENTE, ahora + 30 * MIN) == RESPONDIDO
    assert retomar.NOTA in asistente.extra_sistema


def test_RF118_si_lo_paso_a_la_duena_y_nadie_contesta_sigue_una_vez(siempre, almacen, wa, asistente, ahora):
    asistente.respuestas = ["Le paso con la doctora. [PASAR_A_HUMANO]"]
    assert siempre.escribe("Quiero hablar con una persona") == DERIVADO
    assert any("Si nadie le contesta en 10 minutos, sigue el bot" in t for _, t in wa.enviados)
    asistente.respuestas = ["La doctora lo verá en cuanto pueda. [PASAR_A_HUMANO]"]
    assert siempre.retomar_chat(1, CLIENTE, ahora + 11 * MIN) == DERIVADO
    assert not almacen.empresa(1)["retomar"]["esperando"]  # no insiste solo
    assert siempre.escribe("¿Hola?", ahora + 15 * MIN) == PENDIENTE


def test_RF118_al_equipo_no_le_contesta(siempre, almacen, ahora):
    dueno = almacen.empresa(1)["dueno_numero"]
    almacen.pausar(1, dueno, ahora + timedelta(days=3650))
    assert siempre.escribe("Hola", numero=dueno) == PAUSADO


def test_RF118_al_publicar_contesta_a_las_pacientes_que_esperan(siempre, almacen, wa, asistente, ahora):
    antes, lejos = ahora - timedelta(hours=2), ahora + timedelta(days=3650)
    casos = {"59170000201": [("cliente", "Ya soy paciente"), ("bot", "Ella le escribe"), ("cliente", "¿Hay turno?")],
             "59170000202": [("cliente", "Ya soy paciente, ¿atienden hoy?"), ("bot", "Ella le escribe")],
             "59170000203": [("cliente", "Ya soy paciente"), ("negocio", "La espero a las 4")],
             "59170000204": [("cliente", "Ya soy paciente, ¿atienden hoy?"), ("bot", "Ella le escribe")]}
    for numero, lineas in casos.items():
        callado(almacen, numero, ahora, lineas, antes, antes, antes)
        almacen.pausar(1, numero, lejos)
    almacen.agenda_contacto(1, "59170000204", "Ana", True, ahora)
    almacen.actualizar_empresa(1, {"rescatar": True}, ahora)
    wa.enviados.clear()
    siempre.revisar_pendientes(almacen.empresa(1), ahora)
    assert {n for n, _ in wa.enviados} == {"59170000201", "59170000202"}


def test_RF118_seguir_siempre_se_enciende_una_vez_y_solo_para_ella(almacen, empresa, ahora):
    encender(almacen, ahora)
    assert not almacen.empresa(1).get("retomar_siempre")
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA}, ahora)
    encender(almacen, ahora)
    e = almacen.empresa(1)
    assert e["retomar_siempre"] and e["rescatar"] and e["retomar_min"] == RETOMAR_MIN
    almacen.actualizar_empresa(1, {"retomar_siempre": False}, ahora)
    encender(almacen, ahora)
    assert not almacen.empresa(1)["retomar_siempre"]
