"""v3.10: contactos guardados en el celular y pacientes antiguos: la dueña los atiende y el bot se calla."""
from datetime import timedelta

import pytest

from bot import reglas
from bot import servicios as s
from bot.reglas import EcoDelNegocio
from conftest import CLIENTE, DUENO


@pytest.mark.parametrize("texto", [
    "Hola doctora, soy su paciente", "ya soy paciente", "Hablé con usted ayer y quedé en ir el viernes",
    "como quedamos doctora", "Buenas, ayer le escribí por lo del láser", "ya me atendí con usted el mes pasado",
    "La doctora me atendió en marzo", "soy paciente antigua", "quedamos en algo para el sábado",
])
def test_RF61_reconoce_frases_de_paciente_antiguo(texto):
    assert reglas.dice_paciente_antiguo(texto)


@pytest.mark.parametrize("texto", [
    "hola doctora", "info", "quiero ser paciente", "cuanto cuesta la tirse", "ya me atendí con otro doctor y no funcionó",
    "hola doc, quiero info del piso pelvico", "Hola, vi su anuncio", "quiero agendar mi cita",
    "la doctora me puede atender el sábado?",
])
def test_RF61_un_cliente_nuevo_no_se_toma_por_paciente(texto):
    assert not reglas.dice_paciente_antiguo(texto)


def test_RF61_paciente_antiguo_recibe_aviso_y_el_bot_ya_no_le_responde(servicios, almacen, empresa, whatsapp, asistente, mensaje, ahora):
    # Cuando dice que ya es paciente
    assert servicios.atender(empresa, mensaje("Hola doctora, soy su paciente, hablé con usted ayer"), ahora) == s.PACIENTE
    # Entonces recibe el aviso fijo, sin gastar en Claude, y la dueña recibe un aviso
    assert asistente.historiales == []
    assert whatsapp.enviados[0] == (CLIENTE, s.AVISO_PACIENTE["usted"].format(dueno="Rosa"))
    assert whatsapp.enviados[1][0] == DUENO
    # Y el bot ya no le responde, ni días después
    assert servicios.atender(empresa, mensaje("¿a qué hora era?"), ahora + timedelta(days=60)) == s.PAUSADO
    assert len(whatsapp.enviados) == 2
    # Y su tarjeta queda como cliente (marcada a mano)
    tarjeta = almacen.contacto_por_numero(empresa["id"], CLIENTE)
    assert tarjeta["etapa"] == "cliente" and tarjeta["etapa_manual"]


def test_RF61_si_claude_marca_paciente_se_manda_el_aviso_fijo(servicios, empresa, whatsapp, asistente, mensaje, ahora):
    asistente.respuestas = ["[PACIENTE_ANTIGUO]"]
    assert servicios.atender(empresa, mensaje("doc, sobre mi sesión del jueves"), ahora) == s.PACIENTE
    assert whatsapp.enviados[0] == (CLIENTE, s.AVISO_PACIENTE["usted"].format(dueno="Rosa"))
    assert servicios.atender(empresa, mensaje("hola?"), ahora + timedelta(days=3)) == s.PAUSADO


def test_RF61_la_respuesta_a_mano_de_la_duena_no_acorta_la_pausa_del_paciente(servicios, empresa, whatsapp, mensaje, ahora):
    servicios.atender(empresa, mensaje("ya soy paciente"), ahora)
    servicios.registrar_eco(empresa, EcoDelNegocio("eco.p1", CLIENTE, "text", "Hola linda, te llamo en un rato"), ahora + timedelta(minutes=5))
    assert servicios.atender(empresa, mensaje("gracias doctora, espero"), ahora + timedelta(days=2)) == s.PAUSADO


def test_RF61_borrar_el_chat_en_el_panel_reactiva_el_bot(servicios, almacen, empresa, whatsapp, mensaje, ahora):
    servicios.atender(empresa, mensaje("soy su paciente"), ahora)
    almacen.borrar_cliente(empresa["id"], CLIENTE)
    assert servicios.atender(empresa, mensaje("cuánto cuesta la tirse?"), ahora + timedelta(days=1)) == s.RESPONDIDO


def test_RF62_contacto_guardado_en_el_celular_no_recibe_respuesta(servicios, almacen, empresa, whatsapp, asistente, mensaje, ahora):
    # Dado un número guardado en los contactos del celular del negocio
    servicios.registrar_agenda(empresa, [{"numero": CLIENTE, "nombre": "Hugo"}], ahora)
    # Cuando escribe, el bot no responde ni gasta en Claude
    assert servicios.atender(empresa, mensaje("Hola mami"), ahora) == s.EN_AGENDA
    assert whatsapp.enviados == [] and asistente.historiales == []
    # Si lo borran de los contactos, el bot vuelve a responderle
    servicios.registrar_agenda(empresa, [{"numero": CLIENTE, "nombre": "Hugo", "accion": "remove"}], ahora)
    assert servicios.atender(empresa, mensaje("hola de nuevo"), ahora) == s.RESPONDIDO


def test_RF62_en_modo_prueba_el_contacto_guardado_que_prueba_si_recibe_respuesta(servicios, almacen, empresa, whatsapp, mensaje, ahora):
    e = almacen.actualizar_empresa(empresa["id"], {"estado": "revision", "dueno_numero": CLIENTE}, ahora)
    servicios.registrar_agenda(e, [{"numero": CLIENTE, "nombre": "Dueño"}], ahora)
    assert servicios.atender(e, mensaje("probando"), ahora) == s.RESPONDIDO


# ------------------------------------------------------------------ v3.11: QR de pago sin agenda
def _con_qr(almacen, empresa, ahora, instrucciones=""):
    qr = almacen.guardar_archivo(empresa["id"], "qr", "image/png", b"\x89PNGQR", ahora)
    return almacen.actualizar_empresa(empresa["id"], {"cobro": {"qr_id": qr, "instrucciones": instrucciones}}, ahora), qr


def test_RF63_con_qr_subido_el_bot_lo_manda_a_quien_quiere_pagar(almacen, empresa, whatsapp, asistente, mensaje, ahora):
    from bot.servicios import Servicios
    e, qr = _con_qr(almacen, empresa, ahora, "BNB, cuenta 123, a nombre de Rosa")
    servicio = Servicios(almacen, lambda x: whatsapp, lambda x: asistente, url_base="https://bot.test")
    asistente.herramientas_a_usar = [("enviar_qr_pago", {})]
    asistente.respuestas = ["Cuando pague, mándeme la foto del comprobante por aquí 💜"]
    assert servicio.atender(e, mensaje("pásame el qr para pagar"), ahora) == s.RESPONDIDO
    assert whatsapp.imagenes == [(CLIENTE, f"https://bot.test/pago/{e['slug']}/qr?v={qr}", "QR para pagar")]
    assert asistente.resultados[0]["ok"]
    assert "enviar_qr_pago" in asistente.extra_sistema and "BNB, cuenta 123" in asistente.extra_sistema


def test_RF63_sin_qr_el_bot_no_tiene_la_herramienta(empresa, servicios, asistente, mensaje, ahora):
    servicios.atender(empresa, mensaje("cómo pago?"), ahora)
    assert "enviar_qr_pago" not in asistente.extra_sistema


def test_RF64_sin_agenda_el_bot_sabe_el_dia_y_la_hora(empresa, servicios, asistente, mensaje, ahora):
    servicios.atender(empresa, mensaje("puedo ir hoy?"), ahora)
    assert "# Hoy" in asistente.extra_sistema and "hora de Bolivia" in asistente.extra_sistema


def test_RF64_el_manual_no_se_presenta_como_bot_pero_no_miente():
    from pathlib import Path
    manual = Path(__file__).parent.parent.joinpath("instrucciones.md").read_text(encoding="utf-8")
    assert "eres su asistente virtual" not in manual and "nunca mientas" in manual
    assert "Nunca recomiendes medicamentos" in manual


def test_RF65_el_manual_entiende_los_mensajes_de_la_pagina_web():
    from pathlib import Path
    manual = Path(__file__).parent.parent.joinpath("instrucciones.md").read_text(encoding="utf-8")
    assert "# Si escriben desde la página web" in manual and "Quiero reservar" in manual


def test_RF65_un_pedido_de_la_web_no_es_respuesta_rapida_ni_paciente():
    texto = "Hola, soy Carla. Vi la página web y quiero reservar:\n• Bótox (Bs 2.100)\nSede: Top Center."
    assert reglas.respuesta_rapida(texto, [(("info",), "x")]) is None
    assert not reglas.dice_paciente_antiguo(texto)
