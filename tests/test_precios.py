"""v3.38: contestar «está caro» y no mandar un precio que no esté en la lista. BOT-RF-121 y 122."""
import pytest

from bot import precios
from bot.encendido import INCLUYE, SENTIRSE_UNICA, SUGERIR, SUGERIR_ANTES, encender
from bot.manual import componer
from bot.servicios import DERIVADO, RESPONDIDO, Servicios
from conftest import CLIENTE
from test_ventas import WhatsAppConBotones, _servicios

LISTA = "Bótox: Bs 2.100\nPiso pélvico: Bs 250 por sesión\nLabios: 3.500 bolivianos\nTirse: Bs 350, con 10% de descuento en la segunda"


@pytest.fixture
def negocio(almacen, empresa, ahora):
    return almacen.actualizar_empresa(1, {"info": {"productos": LISTA, "horario": "De 9:00 a 19:00, tel. 777"}, "cuidar_precios": True, "vender_mejor": True}, ahora)


# ------------------------------------------------------------------ RF-121: «está caro»
def test_RF121_el_manual_ensena_a_contestar_solo_en_el_negocio_que_lo_activa(config, empresa, negocio):
    assert "Si le parece caro" not in componer(config.plantilla_manual, empresa)
    manual = componer(config.plantilla_manual, {**negocio, "incluye": "Bótox: {evaluación} previa"})
    assert "Si le parece caro" in manual and "Bótox: {evaluación} previa" in manual and "{dueno}" not in manual
    assert "Qué incluye cada tratamiento" not in componer(config.plantilla_manual, negocio)


def test_RF121_se_elige_en_el_panel(admin, almacen, empresa):
    web, csrf = admin
    web.post("/panel/empresas/1/atencion", data={"csrf": csrf, "vender_mejor": "1", "cuidar_precios": "1", "incluye": "Bótox: evaluación"})
    e = almacen.empresa(1)
    assert e["vender_mejor"] and e["cuidar_precios"] and e["incluye"] == "Bótox: evaluación"
    assert "Bótox: evaluación" in web.get("/panel/empresas/1").get_data(as_text=True)
    web.post("/panel/empresas/1/atencion", data={"csrf": csrf})
    assert not almacen.empresa(1)["vender_mejor"] and not almacen.empresa(1)["cuidar_precios"]


def test_RF121_se_enciende_una_vez_sin_pisar_lo_escrito_a_mano(almacen, empresa, ahora):
    encender(almacen, ahora)
    assert not almacen.empresa(1).get("vender_mejor")  # los demás negocios no cambian
    ya = ["v3.28", "v3.29", "v3.31", "v3.34", "v3.35", "v3.36", "v3.36.2"]
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA, "encendidos": ya, "sugerir": SUGERIR_ANTES}, ahora)
    assert encender(almacen, ahora) == [1]
    e = almacen.empresa(1)
    assert e["vender_mejor"] and e["cuidar_precios"] and e["incluye"] == INCLUYE and e["sugerir"] == SUGERIR
    assert not precios.montos(INCLUYE) and not precios.montos(SUGERIR)  # los precios salen solo de la lista
    almacen.actualizar_empresa(1, {"vender_mejor": False}, ahora)
    assert encender(almacen, ahora) == [] and not almacen.empresa(1)["vender_mejor"]
    almacen.actualizar_empresa(1, {"encendidos": ya, "sugerir": "Lo que ella dijo", "incluye": "Lo suyo"}, ahora)
    encender(almacen, ahora)
    assert (almacen.empresa(1)["sugerir"], almacen.empresa(1)["incluye"]) == ("Lo que ella dijo", "Lo suyo")


# ------------------------------------------------------------------ RF-122: qué es un monto
@pytest.mark.parametrize("texto, valores", [
    ("Cuesta Bs 2.100", {2100}), ("son 2,100 bs.", {2100}), ("Bs2100", {2100}), ("Bs. 250,50", {250.5}), ("2 mil bolivianos", {2000}),
    ("entre 200 y 300 bolivianos", {200, 300}), ("$us 50", {50}), ("50 dólares", {50}), ("El bótox cuesta 1800", {1800}), ("sale a solo 90.", {90}),
    ("Sesiones de 15 a 20 minutos", set()), ("Atiende de 10:30 a 12:00", set()), ("sale 14:30", set()), ("Llame al 75013150", set()),
    ("dura de 4 a 6 meses", set()), ("Son 3 sesiones", set()), ("queda a 2 cuadras", set()), ("Bs 7.000 el plan", {7000}), ("Bs 250.", {250}), ("Bs 250 a 999", {250, 999}), ("Bs 250 y 30 minutos", {250}), ("Bs 250 a 3 cuadras", {250}), ("", set()),
])
def test_RF122_reconoce_los_montos_y_no_los_confunde(texto, valores):
    assert set(precios.montos(texto)) == valores


@pytest.mark.parametrize("texto, malos", [
    ("El bótox está en Bs 2100", 0), ("Labios Bs 3.500", 0), ("Son Bs 1.000 por 4 sesiones", 1), ("Se lo dejo en 200 bs", 1),
    ("Le hago 20% de descuento", 1), ("Tiene 10 % de descuento", 0), ("El 90% nota el cambio", 0), ("Cuesta Bs 777", 1),
])
def test_RF122_solo_vale_lo_que_esta_en_la_lista(negocio, texto, malos):
    assert len(precios.fuera_de_lista(texto, precios.de_la_empresa(negocio))) == malos


@pytest.mark.parametrize("texto, malos", [("Son Bs 20", 1), ("Le hago 20% de descuento", 1), ("Le hago 6 % de descuento", 1), ("Bs 2.100", 0), ("10% de descuento", 0)])
def test_RF122_los_minutos_y_las_sesiones_no_dan_permiso_para_un_precio(negocio, texto, malos):
    e = {**negocio, "incluye": INCLUYE, "sugerir": SUGERIR}
    assert len(precios.fuera_de_lista(texto, precios.de_la_empresa(e))) == malos


@pytest.mark.parametrize("precio, malos", [("250 mil bolivianos", 1), ("2,1 mil", 0), ("Bs 250", 0), ("250", 0), ("999", 1), ("", 0), ("Según valoración", 0), ("desde 3.500", 0), ("desde 999", 1), ("2 mil", 1), ("Bs 250 - 999", 1), ("Bs 250 / 3 sesiones", 0), ("Bs 250, 15% de descuento", 1)])
def test_RF122_la_columna_de_precios_de_la_imagen_se_lee_entera(negocio, precio, malos):
    entrada = {"titulo": "Precios", "items": [{"nombre": "Bótox", "precio": precio}]}
    assert len(Servicios._precios_inventados("enviar_imagen_servicios", entrada, precios.de_la_empresa(negocio))) == malos


def test_RF122_un_precio_sin_moneda_vale_aunque_la_linea_siguiente_hable_de_sesiones(negocio):
    e = {**negocio, "info": {"productos": "Bótox: 2100\nSesiones: 1", "pagos": "Seña 80", "preguntas": "Horas: consultar"}}
    assert precios.fuera_de_lista("Bs 2100 y seña de Bs 80", precios.de_la_empresa(e)) == []


# ------------------------------------------------------------------ RF-122: antes de mandar
def test_RF122_un_precio_inventado_se_corrige_y_no_sale(servicios, asistente, whatsapp, almacen, negocio, mensaje, ahora):
    asistente.respuestas = ["Se lo dejo en Bs 1.800", "El bótox está en Bs 2.100 e incluye la evaluación."]
    assert servicios.atender(negocio, mensaje("está caro"), ahora) == RESPONDIDO
    assert [t for _, t in whatsapp.enviados] == ["El bótox está en Bs 2.100 e incluye la evaluación."]
    assert "«1.800»" in asistente.extra_sistema and "Se lo dejo en Bs 1.800" in asistente.extra_sistema
    assert "1.800" not in str(almacen.historial(1, CLIENTE))
    assert any("no está en la lista" in str(e) for e in almacen.eventos(1))


def test_RF122_si_insiste_o_falla_va_el_aviso_fijo(servicios, asistente, whatsapp, almacen, negocio, mensaje, ahora):
    asistente.respuestas = ["Se lo dejo en Bs 1.800"]
    servicios.atender(negocio, mensaje("está caro"), ahora)
    assert whatsapp.enviados[-1][1] == "Para no darle un precio equivocado, se lo confirma Rosa. ¿Le dejo anotado para que le escriba?"


def test_RF122_al_corregir_no_se_pierde_el_pase_a_la_duena(servicios, asistente, whatsapp, negocio, mensaje, ahora):
    asistente.respuestas = ["Le devuelven Bs 999. Ya le escribe Rosa. [PASAR_A_HUMANO]", "Ya le escribe Rosa."]
    assert servicios.atender(negocio, mensaje("quiero reclamar"), ahora) == DERIVADO
    assert (CLIENTE, "Ya le escribe Rosa.") in whatsapp.enviados


def test_RF122_un_precio_de_la_lista_no_gasta_otra_llamada_y_apagado_no_revisa(servicios, asistente, whatsapp, almacen, negocio, mensaje, ahora):
    asistente.respuestas = ["Cuesta Bs 2.100"]
    servicios.atender(negocio, mensaje("¿precio?"), ahora)
    assert len(asistente.historiales) == 1
    e = almacen.actualizar_empresa(1, {"cuidar_precios": False}, ahora)
    asistente.respuestas = ["Cuesta Bs 5"]
    servicios.atender(e, mensaje("¿y el otro?"), ahora)
    assert whatsapp.enviados[-1][1] == "Cuesta Bs 5" and len(asistente.historiales) == 2


def test_RF122_el_precio_que_dio_ella_a_mano_se_puede_repetir(servicios, asistente, whatsapp, almacen, negocio, mensaje, ahora):
    almacen.anotar_contacto(1, CLIENTE, ahora, lineas_despues=[("negocio", "Para usted Bs 1.900"), ("cliente", "¿y en Bs 100?")])
    asistente.respuestas = ["Sí, Bs 1.900 como le dijo Rosa"]
    servicios.atender(negocio, mensaje("¿sigue el precio?"), ahora)
    assert whatsapp.enviados[-1][1] == "Sí, Bs 1.900 como le dijo Rosa"
    asistente.respuestas = ["Claro, Bs 100", "No tengo rebajas."]
    servicios.atender(negocio, mensaje("¿me lo deja en 100?"), ahora)
    assert whatsapp.enviados[-1][1] == "No tengo rebajas."


def test_RF122_los_botones_y_la_imagen_tampoco_salen_con_un_precio_inventado(almacen, negocio, asistente, mensaje, ahora):
    wa = WhatsAppConBotones()
    bien = [{"nombre": "Bótox", "precio": "2.100 Bs"}, {"nombre": "Manchas", "precio": ""}]
    asistente.herramientas_a_usar = [("enviar_botones", {"texto": "¿Bs 99?", "opciones": ["Sí"]}),
                                     ("enviar_imagen_servicios", {"titulo": "Precios", "items": [{"nombre": "Bótox", "precio": "1500"}]}),
                                     ("enviar_imagen_servicios", {"titulo": "Precios", "items": bien})]
    asistente.respuestas = ["¿Cuál le interesa?"]
    _servicios(almacen, wa, asistente).atender(negocio, mensaje("precios"), ahora)
    assert [r["ok"] for r in asistente.resultados] == [False, False, True]
    assert not wa.botones and len(wa.imagenes) == 1
