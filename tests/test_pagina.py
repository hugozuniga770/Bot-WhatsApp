"""v3.37: el bot manda a la página web del negocio. Requisito BOT-RF-120."""
import pytest

from bot import pagina
from bot.encendido import PAGINA, PARTES, SENTIRSE_UNICA, encender
from bot.whatsapp import Envio
from conftest import CLIENTE
from test_atencion import WhatsAppConEnlace


@pytest.fixture
def whatsapp():
    return WhatsAppConEnlace()


@pytest.fixture
def con_web(almacen, empresa, ahora):
    return almacen.actualizar_empresa(1, {"web_url": PAGINA, "web_sugerir": True, "web_partes": PARTES}, ahora)


def test_RF120_el_boton_va_pegado_a_la_respuesta_y_una_vez_por_charla(servicios, whatsapp, asistente, con_web, mensaje, ahora, almacen):
    asistente.respuestas = ["El bótox está a Bs 2.100.", "Dura unos meses."]
    servicios.atender(con_web, mensaje("¿Cuánto cuesta el bótox?", id="a"), ahora)
    [(_, texto, boton, enlace)] = whatsapp.enlaces
    assert texto.startswith("El bótox está a Bs 2.100.") and boton == pagina.BOTON and enlace == f"{PAGINA}/faciales"
    assert whatsapp.enviados == []  # un solo mensaje: no gasta de más
    servicios.atender(con_web, mensaje("¿Y el precio de las manchas?", id="b"), ahora)
    assert len(whatsapp.enlaces) == 1 and whatsapp.enviados[-1][1] == "Dura unos meses."
    assert pagina.NOTA in almacen.historial(1, CLIENTE)[1]["content"]


def test_RF120_claude_elige_la_parte(servicios, whatsapp, asistente, con_web, mensaje, ahora):
    asistente.herramientas_a_usar = [(pagina.NOMBRE, {"parte": "Corporales y peso"})]
    asistente.respuestas = ["Ahí ves todo."]
    servicios.atender(con_web, mensaje("mándame tu página"), ahora)
    assert whatsapp.enlaces == [(CLIENTE, "Ahí ves todo.", pagina.BOTON, f"{PAGINA}/corporales")]
    assert "enviar_pagina" in asistente.extra_sistema


@pytest.mark.parametrize("texto, ruta", [
    ("Hola, quiero más información", "/tratamientos"), ("precio de botox y tirse", "/tratamientos"), ("me duele el piso pélvico", "/fisioterapia"),
    ("gracias", None), ("Me hice bótox y tengo fiebre, es urgente", None), ("Tengo un reclamo por el precio", None),
    ("Hola, vi en la página web y quiero: Bótox (Bs 2.100)", None)])
def test_RF120_solo_si_viene_al_caso(con_web, texto, ruta):
    parte = pagina.que_mandar(con_web, texto, "Claro", [{"role": "user", "content": texto}])
    assert (parte and parte["ruta"]) == ruta


def test_RF120_quien_vino_de_la_pagina_no_la_recibe_despues(con_web):
    historial = [{"role": "user", "content": "Hola, soy Ana. Vi la página web y quiero reservar: • Peeling"}, {"role": "assistant", "content": "Claro"}]
    assert pagina.que_mandar(con_web, "¿Qué precio tiene?", "Bs 300", historial) is None


def test_RF120_no_va_cuando_pasa_a_la_duena(servicios, whatsapp, asistente, con_web, mensaje, ahora):
    asistente.respuestas = ["Le responde la doctora. [PASAR_A_HUMANO]"]
    servicios.atender(con_web, mensaje("el precio que me dieron está mal"), ahora)
    assert whatsapp.enlaces == [] and whatsapp.enviados


def test_RF120_si_el_boton_falla_va_la_direccion(servicios, whatsapp, asistente, con_web, mensaje, ahora):
    whatsapp.enviar_enlace = lambda *a: Envio(False, 131009)
    servicios.atender(con_web, mensaje("precios"), ahora)
    assert f"{PAGINA}/tratamientos" in whatsapp.enviados[0][1]


def test_RF120_tambien_con_las_respuestas_rapidas(servicios, whatsapp, con_web, mensaje, ahora, almacen):
    e = almacen.actualizar_empresa(1, {"respuestas_rapidas": "precio => ¿Qué tratamiento le interesa?"}, ahora)
    servicios.atender(e, mensaje("precio"), ahora)
    assert whatsapp.enlaces[0][1].startswith("¿Qué tratamiento le interesa?")


def test_RF120_no_repite_la_misma_respuesta(servicios, whatsapp, asistente, con_web, mensaje, ahora):
    asistente.respuestas = ["Bs 250 la sesión."]
    servicios.atender(con_web, mensaje("precio", id="a"), ahora)
    servicios.atender(con_web, mensaje("precio?", id="b"), ahora)
    assert len(whatsapp.enlaces) == 1 and whatsapp.enviados == []


def test_RF120_apagado_no_cambia_nada(servicios, whatsapp, asistente, empresa, mensaje, ahora):
    servicios.atender(empresa, mensaje("precios de bótox"), ahora)
    assert whatsapp.enlaces == [] and "enviar_pagina" not in asistente.extra_sistema


def test_RF120_se_enciende_una_vez_solo_en_sentirse_unica(almacen, empresa, ahora):
    assert encender(almacen, ahora) == []
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA}, ahora)
    encender(almacen, ahora)
    e = almacen.empresa(1)
    assert pagina.activa(e) and [p["ruta"] for p in pagina.partes(e)] == ["/tratamientos", "/fisioterapia", "/faciales", "/corporales", "/consultorios"]
    almacen.actualizar_empresa(1, {"web_sugerir": False}, ahora)
    assert encender(almacen, ahora) == [] and not pagina.activa(almacen.empresa(1))


def test_RF120_partes_mal_escritas_se_ignoran():
    assert [p["ruta"] for p in pagina.leer_partes("a: //otro.com\nb: https://otro.com\nsin ruta\nc: /c")] == ["/c"]
