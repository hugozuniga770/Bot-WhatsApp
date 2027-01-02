"""v3.49: el aviso de una sede, por ejemplo que el local de al lado no es del negocio. Requisito BOT-RF-143."""
from datetime import timedelta

import pytest

from bot import avisos as V
from bot import reserva_web
from bot.encendido import AVISO_13C, INSTRUCCION_13C, MAPA_TOP_CENTER, SENTIRSE_UNICA, encender
from bot.manual import componer
from test_atencion import WhatsAppConEnlace
from test_avisos import SEDES


@pytest.fixture
def whatsapp():
    return WhatsAppConEnlace()


@pytest.fixture
def avisada(almacen, empresa, ahora):
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA, "sedes_info": SEDES}, ahora)
    encender(almacen, ahora)
    return almacen.empresa(1)


def _cita(ahora, sede):
    return {"paciente_nombre": "Ana Paz", "inicio": ahora + timedelta(hours=3), "sede": sede, "estado": "confirmada", "adelanto_pedido": 0}


def test_RF143_se_pone_una_vez_solo_en_top_center_y_sin_tocar_lo_demas(almacen, avisada, ahora, config):
    antes, despues = V.leer_sedes(SEDES), V.leer_sedes(avisada["sedes_info"])
    assert [s["aviso"] for s in despues] == [AVISO_13C if s["nombre"] == "Top Center" else "" for s in antes]
    assert [{**s, "aviso": "", "mapa": a["mapa"]} for s, a in zip(despues, antes)] == antes and INSTRUCCION_13C in componer(config.plantilla_manual, avisada)
    almacen.actualizar_empresa(1, {"sedes_info": SEDES}, ahora)  # si lo quitan en el panel, no vuelve
    assert encender(almacen, ahora) == [] and almacen.empresa(1)["sedes_info"] == SEDES


def test_RF143_los_demas_negocios_no_cambian(almacen, empresa, ahora):
    almacen.actualizar_empresa(1, {"sedes_info": SEDES}, ahora)
    assert encender(almacen, ahora) == [] and almacen.empresa(1)["sedes_info"] == SEDES


def test_RF143_va_con_la_ubicacion_de_top_center_y_no_con_la_de_otra(servicios, whatsapp, asistente, avisada, mensaje, ahora):
    asistente.herramientas_a_usar = [("enviar_ubicacion", {"sede": "top center"})]
    servicios.atender(avisada, mensaje("¿dónde queda top center?"), ahora)
    asistente.herramientas_a_usar = [("enviar_ubicacion", {"sede": "incor"})]
    servicios.atender(avisada, mensaje("¿y dónde queda incor?"), ahora + timedelta(minutes=2))
    textos = {enlace: texto for _, texto, _, enlace in whatsapp.enlaces}
    assert AVISO_13C in textos[MAPA_TOP_CENTER] and "13 C" not in textos["https://maps.app.goo.gl/incor"]


@pytest.mark.parametrize("tipo", ["confirmacion", "dia", "hora"])
def test_RF143_va_en_la_confirmacion_y_los_recordatorios(avisada, ahora, tipo):
    def texto(sede):
        params = [V.limpiar_parametro(p) for p in V.parametros(tipo, _cita(ahora, sede), avisada, "America/La_Paz", ahora)]
        return V.texto(tipo, params, V.config(avisada))
    assert AVISO_13C in texto("Top Center") and len(texto("Top Center")) <= 1024 and "13 C" not in texto("INCOR")


def test_RF143_va_en_el_resumen_de_la_reserva(servicios, whatsapp, almacen, avisada, ahora):
    p = almacen.crear_paciente(1, "Ana Paz", "59170000011", ahora)
    c = almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": ahora + timedelta(days=1), "fin": ahora + timedelta(days=1, minutes=30),
                               "sede": "Top Center", "servicio": "Tirse", "estado": "confirmada"}, ahora)
    c = next(x for x in almacen.citas_de_paciente(1, p["id"]) if x["id"] == c["id"])
    assert servicios._escribir_la_reserva(avisada, "59170000011", {"cita": c, "paga": False, "nueva": True}, ahora, whatsapp, reserva_web.NOTA)
    assert AVISO_13C in whatsapp.enlaces[-1][1]


def test_RF143_no_opina_del_otro_consultorio():
    for palabra in ("avalad", "ilegal", "roba", "estafa", "peligro"):
        assert palabra not in AVISO_13C.casefold()


def test_RF119_la_ficha_nueva_de_top_center_y_las_otras_igual(almacen, empresa, ahora):
    viejo = "https://maps.app.goo.gl/top"
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA, "sedes_info": SEDES, "respuestas_rapidas": f"ubicación = {viejo}",
                                   "info": {"ubicacion": f"Top Center: {viejo} INCOR: https://maps.app.goo.gl/incor"}}, ahora)
    encender(almacen, ahora)
    e = almacen.empresa(1)
    antes, despues = V.leer_sedes(SEDES), V.leer_sedes(e["sedes_info"])
    assert [s["mapa"] for s in despues] == [MAPA_TOP_CENTER if s["nombre"] == "Top Center" else s["mapa"] for s in antes]
    assert e["info"]["ubicacion"] == f"Top Center: {MAPA_TOP_CENTER} INCOR: https://maps.app.goo.gl/incor" and viejo not in e["respuestas_rapidas"]
    almacen.actualizar_empresa(1, {"sedes_info": SEDES}, ahora)  # si lo cambian en el panel, se respeta
    assert encender(almacen, ahora) == [] and almacen.empresa(1)["sedes_info"] == SEDES
