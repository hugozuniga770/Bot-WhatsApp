"""v3.34: si WhatsApp no entrega por falta de pago, el bot descansa sin gastar en Claude. Requisito BOT-RF-116."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from bot import app as aplicacion
from bot import descanso, reglas, retomar
from bot.encendido import SENTIRSE_UNICA, encender
from bot.reglas import EcoDelNegocio, FallaDeEntrega
from bot.servicios import DESCANSO, FALLA_REGISTRADA, RESPONDIDO, Servicios
from bot.whatsapp import Envio, WhatsApp
from conftest import CLIENTE, WhatsAppFalso
from test_reservas import COBRO, HORARIO, LUNES_1030

OTRO = "59170000002"
MIN = timedelta(minutes=1)


class WhatsAppConId(WhatsAppFalso):
    def enviar_texto(self, numero, texto):
        self.enviados.append((numero, texto))
        return Envio(True, id=f"out.{len(self.enviados)}")

    @property
    def ultimo_id(self):
        return f"out.{len(self.enviados)}"


@pytest.fixture
def wa():
    return WhatsAppConId()


@pytest.fixture
def bot(almacen, empresa, wa, asistente, ahora):
    almacen.actualizar_empresa(1, {"descansar": True}, ahora)
    s = Servicios(almacen, lambda e: wa, lambda e: asistente)
    s.escribe = lambda msg, cuando=ahora: s.atender(almacen.empresa(1), msg, cuando)
    s.falla = lambda cuando=ahora, codigo=131042, numero=CLIENTE: s.registrar_falla(almacen.empresa(1), FallaDeEntrega(wa.ultimo_id, numero, codigo), cuando)
    s.estado = lambda: descanso.estado(almacen.empresa(1))
    return s


@pytest.fixture
def dormido(bot, mensaje):
    assert bot.escribe(mensaje("¿Cuánto cuesta?")) == RESPONDIDO
    assert bot.falla() == DESCANSO and bot.estado()["activo"]
    return bot


def test_RF116_descansando_no_llama_a_claude_y_avisa_una_vez(dormido, asistente, almacen, mensaje, ahora):
    assert dormido.escribe(mensaje("Hola", numero=OTRO)) == DESCANSO
    assert dormido.escribe(mensaje("¿Hay turno?", numero=OTRO)) == DESCANSO
    assert len(asistente.historiales) == 1 and list(dormido.estado()["esperando"]) == [CLIENTE, OTRO]
    textos = [e["detalle"] for e in almacen.eventos(1, 20)]
    assert sum("espera respuesta" in t for t in textos) == 2 and sum("El bot descansa" in t for t in textos) == 1


def test_RF116_prueba_con_un_saludo_fijo_sin_repetirlo_a_cada_mensaje(dormido, wa, mensaje, ahora):
    dormido.escribe(mensaje("Hola", numero=OTRO))
    assert wa.enviados[-1] == (CLIENTE, descanso.SALUDO["usted"])
    dormido.falla()
    dormido.escribe(mensaje("¿Hola?", numero=OTRO), ahora + MIN)
    assert len(wa.enviados) == 2
    dormido.escribe(mensaje("¿Hola?", numero=OTRO), ahora + 11 * MIN)
    assert wa.enviados[-1][0] == OTRO and len(wa.enviados) == 3 and dormido.estado()["activo"]


def test_RF116_al_volver_manda_lo_que_no_llego_y_contesta_a_los_demas(dormido, wa, asistente, almacen, mensaje, ahora):
    primera = wa.enviados[0]
    asistente.respuestas = ["Sí, hay turno mañana."]
    dormido.escribe(mensaje("Hola", numero=OTRO))
    dormido.escribe(mensaje("¿Hay turno?", numero=OTRO))
    dormido.registrar_entrega(almacen.empresa(1), wa.ultimo_id, ahora + MIN)
    assert wa.enviados[2:] == [primera, (OTRO, "Sí, hay turno mañana.")]
    assert len(asistente.historiales) == 2 and [m["content"] for m in asistente.historiales[-1]] == ["Hola", "¿Hay turno?"]
    assert not dormido.estado()["activo"] and not dormido.estado()["esperando"]


def test_RF116_al_volver_contesta_aunque_despues_de_su_mensaje_haya_salido_un_aviso(dormido, asistente, almacen, mensaje, ahora):
    """v3.49.2: Claude no acepta una charla que termina en el bot, y la persona recibía solo la disculpa."""
    dormido.escribe(mensaje("¿Hay turno?", numero=OTRO))
    almacen.agregar(1, OTRO, "assistant", "Le recordamos su cita.", ahora + MIN)
    dormido.registrar_entrega(almacen.empresa(1), dormido.estado()["prueba"]["id"], ahora + 2 * MIN)
    assert len(asistente.historiales) == 2 and not dormido.estado()["esperando"]
    assert asistente.historiales[-1][-1] == {"role": "user", "content": retomar.NADIE_SIGUIO}
    assert retomar.NADIE_SIGUIO not in str(almacen.historial(1, OTRO))


def test_RF116_si_meta_no_rechazo_el_saludo_la_tarea_de_fondo_lo_despierta(dormido, almacen, asistente, mensaje, ahora):
    dormido.escribe(mensaje("Hola", numero=OTRO))
    assert dormido.revisar_descanso(almacen.empresa(1), ahora + MIN) is True
    assert dormido.revisar_descanso(almacen.empresa(1), ahora + 15 * MIN) is False and len(asistente.historiales) == 2


def test_RF116_si_vuelve_a_rechazar_los_demas_siguen_en_la_fila(dormido, wa, almacen, mensaje, ahora):
    dormido.escribe(mensaje("Hola", numero=OTRO))
    dormido.registrar_entrega(almacen.empresa(1), wa.ultimo_id, ahora)
    assert dormido.falla(numero=OTRO) == DESCANSO
    d = dormido.estado()
    assert d["activo"] and d["esperando"][OTRO]["envios"] and d["esperando"][OTRO]["msg"] is None


def test_RF116_una_plantilla_rechazada_no_lo_hace_descansar(bot, almacen, ahora):
    falla = FallaDeEntrega("plantilla.1", CLIENTE, 131042)
    assert bot.registrar_falla(almacen.empresa(1), falla, ahora) == FALLA_REGISTRADA and not bot.estado()["activo"]


def test_RF116_otra_falla_no_lo_hace_descansar(bot, mensaje):
    bot.escribe(mensaje("Hola"))
    assert bot.falla(codigo=131026) == FALLA_REGISTRADA and not bot.estado()["activo"]


def test_RF116_a_quien_llega_por_un_anuncio_le_contesta_salvo_que_meta_lo_rechace(dormido, mensaje, asistente):
    assert dormido.escribe(replace(mensaje("Hola", numero=OTRO), anuncio="Título: Tirse")) == RESPONDIDO
    assert dormido.falla(numero=OTRO) == DESCANSO
    assert dormido.escribe(mensaje("¿Hola?", numero=OTRO)) == DESCANSO and len(asistente.historiales) == 2


def test_RF116_si_la_duena_le_escribe_a_mano_sale_de_la_fila(dormido, almacen, ahora):
    dormido.registrar_eco(almacen.empresa(1), EcoDelNegocio("eco.1", CLIENTE, "text", "Hola, soy Rosa. Cuesta Bs 100."), ahora)
    assert not dormido.estado()["esperando"]


def test_RF116_despues_de_24_horas_no_escribe_y_lo_deja_anotado(dormido, wa, almacen, mensaje, ahora):
    dormido.escribe(mensaje("Hola", numero=OTRO), ahora + timedelta(hours=23))
    antes = len(wa.enviados)
    dormido.registrar_entrega(almacen.empresa(1), dormido.estado()["prueba"]["id"], ahora + timedelta(hours=25))
    assert [n for n, _ in wa.enviados[antes:]] == [OTRO]
    assert any("ya pasaron 24 horas" in e["detalle"] for e in almacen.eventos(1, 20))


def test_RF116_apagado_todo_sigue_como_antes(bot, almacen, mensaje, ahora):
    almacen.actualizar_empresa(1, {"descansar": False}, ahora)
    bot.escribe(mensaje("Hola"))
    assert bot.falla() == FALLA_REGISTRADA and bot.escribe(mensaje("¿Hola?")) != DESCANSO


def test_RF116_el_simulador_del_panel_no_descansa(dormido, almacen, mensaje, ahora):
    assert dormido.simulador(WhatsAppConId()).atender(almacen.empresa(1), mensaje("Hola", numero=OTRO), ahora) == RESPONDIDO


def test_RF116_descansando_la_tarea_de_fondo_no_ordena_tarjetas_ni_aprende(dormido, almacen, ahora):
    almacen.actualizar_empresa(1, {"anthropic_key_cif": "x"}, ahora)
    hechas = []
    dormido.clasificar_pendientes = dormido.aprender = lambda *a: hechas.append(1)
    c = SimpleNamespace(almacen=almacen, servicios=dormido, ahora=lambda: ahora)
    aplicacion._una_vuelta(c, SimpleNamespace(revisar=lambda *a: None))
    assert not hechas


def test_RF116_el_aviso_de_entregado_y_el_id_salen_del_json_de_meta(payload):
    estados = [{"id": "a", "status": "delivered"}, {"id": "b", "status": "sent"}, {"id": "c", "status": "read"}, {"id": "d", "status": "failed"}]
    assert reglas.extraer_entregas(payload(estados=estados)) == {"a", "c"} and reglas.extraer_entregas(None) == set()
    r = SimpleNamespace(ok=True, json=lambda: {"messages": [{"id": "wamid.9"}]})
    cliente = WhatsApp.__new__(WhatsApp)
    cliente._sesion, cliente._phone_id, cliente._headers, cliente._timeout, cliente._version = SimpleNamespace(post=lambda *a, **k: r), "1", {}, 5, "v23.0"
    assert cliente.enviar_texto(CLIENTE, "x").id == cliente.enviar_botones(CLIENTE, "x", ["a"]).id == "wamid.9"


def test_RF116_borrar_el_chat_lo_saca_de_la_fila_y_apagarlo_la_vacia(almacen, empresa, admin, ahora):
    web, csrf = admin
    espera = {"activo": True, "esperando": {CLIENTE: descanso.nueva(), OTRO: descanso.nueva()}}
    almacen.actualizar_empresa(1, {"descansar": True, "descanso": espera}, ahora)
    assert "Esperan respuesta: 2" in web.get("/panel/empresas/1").get_data(as_text=True)
    web.post("/panel/empresas/1/borrar-cliente", data={"csrf": csrf, "numero": CLIENTE})
    assert list(descanso.estado(almacen.empresa(1))["esperando"]) == [OTRO]
    web.post("/panel/empresas/1/atencion", data={"csrf": csrf})
    assert not almacen.empresa(1)["descansar"] and not almacen.empresa(1)["descanso"]


def test_RF116_se_enciende_solo_para_sentirse_unica(almacen, empresa, ahora):
    encender(almacen, ahora)
    assert not almacen.empresa(1).get("descansar")
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA}, ahora)
    encender(almacen, ahora)
    assert almacen.empresa(1)["descansar"] is True


def _falla_al_repetir(wa, codigo):
    """Desde ahora solo sale el saludo de prueba; lo demás falla en el momento con ese código."""
    def enviar(numero, texto):
        wa.enviados.append((numero, texto))
        return Envio(True, id=wa.ultimo_id) if texto in descanso.SALUDO.values() else Envio(False, codigo, "falló")
    wa.enviar_texto = enviar


def test_RF116_si_al_repetir_no_hay_conexion_queda_en_la_fila_hasta_tres_veces(dormido, wa, almacen, mensaje, ahora):
    primera = wa.enviados[0]
    dormido.escribe(mensaje("Hola", numero=OTRO))
    prueba, normal = wa.ultimo_id, wa.enviar_texto
    _falla_al_repetir(wa, None)
    dormido.registrar_entrega(almacen.empresa(1), prueba, ahora)
    d = dormido.estado()
    assert not d["activo"] and d["esperando"][CLIENTE]["envios"] and d["esperando"][CLIENTE]["intentos"] == 1
    wa.enviar_texto = normal
    dormido.revisar_descanso(almacen.empresa(1), ahora + 15 * MIN)
    assert wa.enviados[-1] == primera and not dormido.estado()["esperando"]


def test_RF116_si_sigue_fallando_se_rinde_y_avisa(dormido, wa, almacen, mensaje, ahora):
    dormido.escribe(mensaje("Hola", numero=OTRO))
    prueba = wa.ultimo_id
    _falla_al_repetir(wa, None)
    dormido.registrar_entrega(almacen.empresa(1), prueba, ahora)
    for vuelta in (1, 2):
        dormido.revisar_descanso(almacen.empresa(1), ahora + vuelta * 15 * MIN)
    assert not dormido.estado()["esperando"] and any("No se pudo mandar" in e["detalle"] for e in almacen.eventos(1, 20))


def test_RF116_si_al_repetir_vuelve_el_rechazo_no_gasta_en_claude(dormido, wa, asistente, almacen, mensaje, ahora):
    dormido.escribe(mensaje("¿Y dónde es?"))
    prueba = wa.ultimo_id
    _falla_al_repetir(wa, 131042)
    dormido.registrar_entrega(almacen.empresa(1), prueba, ahora)
    d = dormido.estado()
    assert d["activo"] and len(d["esperando"][CLIENTE]["envios"]) == 1 and d["esperando"][CLIENTE]["msg"]["texto"] == "¿Y dónde es?"
    assert len(asistente.historiales) == 1


def test_RF116_a_quien_la_duena_marco_como_familia_mientras_esperaba_no_le_escribe(dormido, wa, almacen, mensaje, ahora):
    dormido.escribe(mensaje("Hola", numero=OTRO))
    prueba, antes = wa.ultimo_id, len(wa.enviados)
    for numero in (CLIENTE, OTRO):
        almacen.actualizar_contacto(1, almacen.contacto_por_numero(1, numero)["id"], {"etapa": "familia", "etapa_manual": True})
    dormido.falla()
    dormido.revisar_descanso(almacen.empresa(1), ahora + 15 * MIN)
    assert len(wa.enviados) == antes  # ni el saludo de prueba
    dormido.registrar_entrega(almacen.empresa(1), prueba, ahora)
    assert len(wa.enviados) == antes and not dormido.estado()["esperando"]


def test_RF116_el_rechazo_que_llega_despues_de_la_duena_no_revive_la_respuesta_vieja(bot, wa, almacen, mensaje, ahora):
    bot.escribe(mensaje("¿Cuánto cuesta?"))
    bot.registrar_eco(almacen.empresa(1), EcoDelNegocio("eco.1", CLIENTE, "text", "Hola, soy Rosa. Cuesta Bs 100."), ahora)
    assert bot.falla() == FALLA_REGISTRADA and not bot.estado()["esperando"]


def test_RF116_lo_rechazado_en_el_momento_queda_en_el_historial_antes_de_lo_que_sigue(bot, wa, asistente, almacen, mensaje, ahora):
    _falla_al_repetir(wa, 131042)
    assert bot.escribe(mensaje("¿Cuánto cuesta?")) == RESPONDIDO and bot.estado()["activo"]
    bot.escribe(mensaje("¿Y dónde es?"))
    assert [m["role"] for m in almacen.historial(1, CLIENTE)] == ["user", "assistant", "user"] and len(asistente.historiales) == 1


@pytest.fixture
def con_reserva(bot, almacen, asistente, wa, ahora):
    """Claude apartó un horario, explicó el pago y Meta no lo entregó."""
    almacen.actualizar_empresa(1, {"agenda": HORARIO, "cobro": dict(COBRO)}, ahora)
    asistente.herramientas_a_usar = (("reservar_turno", {"turno": LUNES_1030, "nombre": "Ana Pérez"}),)
    asistente.respuestas = ["Aparté tu horario. Paga el adelanto."]
    return bot


def _volver(bot, wa, almacen, mensaje, cuando):
    bot.escribe(mensaje("Hola", numero=OTRO), cuando)
    antes = len(wa.enviados)
    bot.registrar_entrega(almacen.empresa(1), bot.estado()["prueba"]["id"], cuando)
    return [t for n, t in wa.enviados[antes:] if n == CLIENTE]


def test_RF116_una_reserva_en_pie_se_manda_tal_cual(con_reserva, wa, almacen, mensaje, ahora):
    con_reserva.escribe(mensaje("El lunes 10:30"))
    con_reserva.falla()
    assert _volver(con_reserva, wa, almacen, mensaje, ahora + 30 * MIN) == ["Aparté tu horario. Paga el adelanto."]


def test_RF116_si_la_reserva_vencio_no_le_pide_el_pago_y_se_lo_dice(con_reserva, wa, almacen, mensaje, ahora):
    con_reserva.escribe(mensaje("El lunes 10:30"))
    con_reserva.falla()
    con_reserva.vencer_reservas(almacen.empresa(1), ahora + timedelta(hours=3))
    dicho = _volver(con_reserva, wa, almacen, mensaje, ahora + timedelta(hours=3))
    assert len(dicho) == 1 and "Se liberó su horario" in dicho[0]


def test_RF116_si_ademas_pregunto_algo_claude_sabe_que_la_reserva_ya_no_vale(con_reserva, wa, asistente, almacen, mensaje, ahora):
    con_reserva.escribe(mensaje("El lunes 10:30"))
    con_reserva.falla()
    asistente.herramientas_a_usar, asistente.respuestas = (), ["Ese horario se liberó. ¿Te busco otro?"]
    con_reserva.escribe(mensaje("¿A qué cuenta pago?"), ahora + MIN)
    con_reserva.falla(ahora + MIN)
    con_reserva.vencer_reservas(almacen.empresa(1), ahora + timedelta(hours=3))
    prueba = con_reserva.estado()["prueba"]
    almacen.actualizar_empresa(1, {"descanso": {**con_reserva.estado(), "prueba": {**prueba, "rechazada": False}}}, ahora)
    antes = len(wa.enviados)
    con_reserva.registrar_entrega(almacen.empresa(1), prueba["id"], ahora + timedelta(hours=3))
    assert wa.enviados[antes:] == [(CLIENTE, "Ese horario se liberó. ¿Te busco otro?")] and descanso.YA_NO_VALE in asistente.extra_sistema
