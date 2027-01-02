"""v3.50: sábado y domingo solo a pedido y pagados, y cada consultorio solo en sus días. Requisito BOT-RF-144."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from bot import agenda as A
from bot import reglas, reservas
from bot.encendido import DOMINGOS, FINES_DE_SEMANA, SENTIRSE_UNICA, encender
from bot.servicios import Servicios
from bot.web_publica import horas_libres
from conftest import CLIENTE
from test_atencion import WhatsAppConEnlace
from test_negocio import _sesion

LA_PAZ = "America/La_Paz"
ANTES = [*({"dia": d, "desde": "18:30", "hasta": "22:00", "sede": "TOP CENTER"} for d in range(6)),
         *({"dia": d, "desde": "10:30", "hasta": "12:00", "sede": "INCOR"} for d in (0, 2, 4)),
         *({"dia": d, "desde": "08:00", "hasta": "10:00", "sede": "CIES"} for d in (0, 2, 4))]
# «ahora» es el sábado 07/11/2026 a las 16:00 en Bolivia
LUNES, MARTES, SABADO, DOMINGO = "2026-11-09", "2026-11-10", "2026-11-14", "2026-11-15"


@pytest.fixture
def lista(almacen, empresa, ahora):
    almacen.anotar_contacto(1, CLIENTE, ahora, fecha=ahora, de="cliente")
    almacen.actualizar_empresa(1, {
        "whatsapp_redes": SENTIRSE_UNICA, "agenda": {"duracion": 60, "turnos": ANTES, "cupos": 6}, "cobro": {"qr_id": 7},
        "instrucciones_extra": "Sé amable. Recuerda que el sábado también atiende en Top Center de 18:30 a 22:00.",
        "info": {"ubicacion": "- Top Center (lunes, miércoles, viernes y sábado de 18:30 a 22:00): Av. Beni"},
        "aprendido": {"datos": [{"texto": "Propón el sábado en Top Center."}, {"texto": "Saluda con cariño."}]}}, ahora)
    encender(almacen, ahora)
    return almacen.empresa(1)


@pytest.fixture
def bot(almacen, asistente):
    return Servicios(almacen, lambda e: WhatsAppConEnlace(), lambda e: asistente, url_base="https://bot.test", firmar=lambda t: "firma")


def local(cita):
    return cita["inicio"].astimezone(ZoneInfo(LA_PAZ))


def citas(almacen):
    p = almacen.paciente_por_telefono(1, CLIENTE)
    return almacen.citas_de_paciente(1, p["id"]) if p else []


def pedir(bot, lista, ahora, **p):
    return bot._herramienta_de_venta(lista, CLIENTE, "pedir_cita", {"nombre": "Ana", "motivo": "Facial", "preferencia": "ese día", **p}, WhatsAppConEnlace(), ahora, [])


def test_RF144_al_publicar_el_sabado_deja_de_ser_fijo_y_los_textos_dicen_lo_mismo(almacen, lista, ahora):
    assert {t["dia"] for t in lista["agenda"]["turnos"] if t["sede"] == "TOP CENTER"} == set(range(5))
    assert lista["instrucciones_extra"].startswith("Sé amable.") and lista["instrucciones_extra"].count(FINES_DE_SEMANA) == 1
    assert DOMINGOS not in lista["instrucciones_extra"] and "sábado también" not in lista["instrucciones_extra"]
    assert "lunes a viernes de 18:30 a 22:00; sábado y domingo solo a pedido" in lista["info"]["ubicacion"]
    assert [d["texto"] for d in lista["aprendido"]["datos"]] == ["Saluda con cariño."]
    encender(almacen, ahora)
    assert almacen.empresa(1)["instrucciones_extra"] == lista["instrucciones_extra"]


def test_RF144_ni_el_bot_ni_la_pagina_ofrecen_el_fin_de_semana(almacen, lista, ahora):
    libres = horas_libres(almacen, lista, ahora, LA_PAZ)
    dias = {(datetime.fromisoformat(d["fecha"]).weekday(), d["sede"]) for d in libres}
    assert not {d for d, _ in dias} & {5, 6} and {d for d, s in dias if s != "TOP CENTER"} == {0, 2, 4}
    texto = reglas.texto_horario(lista["agenda"])
    assert "Sábado y domingo: no hay horario fijo. Solo a pedido, en TOP CENTER" in texto and "No atiende: sábado" not in texto


def test_RF144_un_sabado_pedido_queda_por_confirmar_y_esperando_el_pago(bot, almacen, lista, ahora):
    assert pedir(bot, lista, ahora, fecha=SABADO, hora="17:00")["ok"]  # no dijo dónde: ese día solo puede ser Top Center
    [c] = citas(almacen)
    assert c["estado"] == A.POR_CONFIRMAR and c["sede"] == "TOP CENTER" and f"{local(c):%F %H:%M}" == f"{SABADO} 17:00"
    assert reservas.espera_comprobante(c) and not c["avisos"]["hora_del_paciente"]  # no se trata como confirmada


@pytest.mark.parametrize("sede", ["INCOR", "Clínica INCOR", "CIES"])
@pytest.mark.parametrize("dia", [MARTES, SABADO, DOMINGO])
def test_RF144_el_bot_no_anota_incor_ni_cies_fuera_de_sus_dias(bot, almacen, lista, ahora, sede, dia):
    r = pedir(bot, lista, ahora, fecha=dia, hora="10:30", sede=sede)
    assert r["motivo"] == "ese_consultorio_no_atiende_ese_dia" and "lunes, miércoles y viernes" in r["que_decir"]
    assert not citas(almacen)
    assert pedir(bot, lista, ahora, fecha=LUNES, hora="10:30", sede=sede)["ok"] and local(citas(almacen)[0]).weekday() == 0


def test_RF144_si_no_dijo_el_dia_el_bot_pone_uno_de_ese_consultorio(almacen, lista, ahora):
    c = A.cita_de_pedido(almacen, lista, CLIENTE, {"nombre": "Ana", "motivo": "Láser", "sede": "CIES"}, ahora, LA_PAZ)  # hoy es sábado
    assert f"{local(c):%F %H:%M}" == f"{LUNES} 08:00" and A.sin_dia(c)


def test_RF144_desde_el_panel_tampoco_se_puede(almacen, lista, ahora):
    form = {"nombre": "Ana Pérez", "telefono": CLIENTE, "fecha": MARTES, "hora": "10:30", "sede": "INCOR"}
    cita, errores = A.guardar_cita(almacen, lista, form, ahora, LA_PAZ)
    assert cita is None and "INCOR atiende solo lunes, miércoles y viernes" in errores["fecha"] and not almacen.paciente_por_telefono(1, CLIENTE)
    assert A.guardar_cita(almacen, lista, {**form, "fecha": SABADO, "sede": "Top Center"}, ahora, LA_PAZ)[0]  # a pedido: lo decide la doctora


def test_RF144_una_cita_mal_puesta_se_puede_corregir(almacen, lista, ahora):
    p = almacen.crear_paciente(1, "Ana", CLIENTE, ahora)
    inicio = reglas.momento_local(datetime.fromisoformat(DOMINGO).date(), "20:00", LA_PAZ)
    c = almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": inicio, "fin": inicio, "sede": "CIES", "servicio": "", "estado": "confirmada", "origen": "panel"}, ahora)
    form = {"fecha": DOMINGO, "hora": "20:00", "sede": "CIES", "servicio": "Láser"}
    assert A.guardar_cita(almacen, lista, form, ahora, LA_PAZ, cita=c)[0]["servicio"] == "Láser"
    assert A.guardar_cita(almacen, lista, {**form, "fecha": SABADO}, ahora, LA_PAZ, cita=c)[1]["fecha"]
    assert A.guardar_cita(almacen, lista, {**form, "fecha": LUNES, "hora": "08:00"}, ahora, LA_PAZ, cita=c)[0]


def test_RF144_los_demas_negocios_no_cambian(almacen, empresa, ahora):
    e = almacen.actualizar_empresa(1, {"agenda": {"duracion": 60, "turnos": ANTES}}, ahora)
    encender(almacen, ahora)
    assert "a_pedido" not in almacen.empresa(1)["agenda"] and not A.fuera_de_sus_dias(e, datetime.fromisoformat(MARTES).date(), "INCOR")
    assert A.sede_del_dia(e, datetime.fromisoformat(MARTES).date()) == ""


def test_RF144_guardar_el_horario_en_el_panel_no_borra_los_dias_a_pedido(app, almacen, lista, ahora):
    web = app.test_client()
    csrf = _sesion(web, almacen, lista, ahora)
    assert "Sábado y domingo en TOP CENTER: solo a pedido" in web.get("/negocio/horario").get_data(as_text=True)
    web.post("/negocio/horario", data={"csrf": csrf, "duracion": "60", "dia_0": "0", "sede_0": "TOP CENTER", "desde_0": "18:30", "hasta_0": "22:00"})
    a = almacen.empresa(1)["agenda"]
    assert len(a["turnos"]) == 1 and a["a_pedido"] == {"TOP CENTER": [5, 6]}
