"""v3.28: lo que Hugo pidió encender al publicar (BOT-RF-106)."""
from bot import avisos, pendientes
from bot.encendido import CERRADO, CUPOS, SENTIRSE_UNICA, SUGERIR, encender
from conftest import DUENO


def test_RF106_se_enciende_una_sola_vez_y_respeta_lo_que_ya_estaba(almacen, empresa, ahora):
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA, "agenda": {"duracion": 30, "turnos": [{"dia": 0}], "cerrados": ["01-01"]},
                                   "recordatorios": {"google": "https://g.page/r/x/review"}, "avisos": {"doctora": "la Dra. Rosa"}}, ahora)
    assert encender(almacen, ahora) == [1]
    e = almacen.empresa(1)
    cfg = pendientes.config(e)
    assert cfg["automatico"] and cfg["google"].endswith("/review") and pendientes.numero_de_la_duena(e) == DUENO
    assert avisos.config(e)["activo"] and avisos.config(e)["doctora"] == "la Dra. Rosa"
    assert e["agenda"] == {"duracion": 30, "turnos": [{"dia": 0}], "cupos": CUPOS, "cerrados": ["01-01", CERRADO, "12-25"]}
    assert e["mensajes_cortos"] and e["ubicacion_boton"] and e["asistente_sin_dinero"] and e["sugerir"] == SUGERIR
    almacen.actualizar_empresa(1, {"mensajes_cortos": False}, ahora)
    assert encender(almacen, ahora) == [] and almacen.empresa(1)["mensajes_cortos"] is False


def test_RF107_a_quien_ya_tenia_lo_anterior_solo_se_le_suma_lo_nuevo(almacen, empresa, ahora):
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA, "encendidos": ["v3.28"], "mensajes_cortos": False,
                                   "recordatorios": {"activo": True, "automatico": True}}, ahora)
    assert encender(almacen, ahora) == [1]
    e = almacen.empresa(1)
    assert pendientes.config(e)["sesiones"] and e["mensajes_cortos"] is False and e["agenda"] == {"cerrados": ["01-01", "12-25"]}
    almacen.actualizar_empresa(1, {"recordatorios": {"activo": True, "automatico": True, "sesiones": False}}, ahora)
    assert encender(almacen, ahora) == [] and not pendientes.config(almacen.empresa(1))["sesiones"]


def test_RF106_los_demas_negocios_no_cambian(almacen, empresa, ahora):
    antes = almacen.empresa(1)
    assert encender(almacen, ahora) == [] and almacen.empresa(1) == antes


def test_RF106_sin_el_numero_personal_de_la_duena_no_se_enciende_lo_automatico(almacen, empresa, ahora):
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA, "dueno_numero": SENTIRSE_UNICA}, ahora)
    encender(almacen, ahora)
    e = almacen.empresa(1)
    assert not pendientes.config(e)["automatico"] and pendientes.config(e)["activo"] and e["mensajes_cortos"]
