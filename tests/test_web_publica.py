"""v3.31: la página web del negocio muestra las horas libres y reconoce al paciente por su enlace. Requisitos BOT-RF-111 y 112."""
import json
from datetime import timedelta

import pytest

from bot.app import firma_de
from bot.encendido import PAGINA, SENTIRSE_UNICA, encender
from bot.servicios import Servicios
from bot.web_publica import enlace_personal, leer_web
from conftest import CLIENTE
from test_encuesta_y_vistas import bo

TODOS = [{"dia": d, "desde": "10:30", "hasta": "11:30", "sede": "Top Center"} for d in range(7)]


@pytest.fixture
def con_web(almacen, empresa, ahora):
    return almacen.actualizar_empresa(1, {"whatsapp_redes": "+591 75013150", "web_url": PAGINA,
                                          "agenda": {"duracion": 30, "turnos": TODOS, "cupos": 2}}, ahora)


def cita(almacen, inicio, ahora, nombre="ana pérez rojas", telefono=CLIENTE, **otros):
    p = almacen.paciente_por_telefono(1, telefono) or almacen.crear_paciente(1, nombre, telefono, ahora)
    return almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": inicio, "fin": inicio + timedelta(minutes=30), "sede": "Top Center",
                                  "servicio": "Piso pélvico", "estado": "confirmada", "origen": "panel", **otros}, ahora)


# ------------------------------------------------------------------ las horas
def test_RF111_la_web_ve_las_horas_libres_y_nada_de_los_pacientes(web, almacen, con_web, ahora):
    primero = web.get("/web/59175013150/horas").get_json()["dias"][0]
    assert primero["sede"] == "Top Center" and primero["horas"] == ["10:30", "11:00"] and set(primero) == {"fecha", "dia", "sede", "horas"}


def test_RF111_una_hora_llena_no_se_ofrece_y_con_lugar_si(app, almacen, con_web, ahora):
    from datetime import date

    from bot import reglas
    dia = date.fromisoformat(app.test_client().get("/web/59175013150/horas").get_json()["dias"][1]["fecha"])
    inicio = reglas.momento_local(dia, "10:30", "America/La_Paz")
    cita(almacen, inicio, ahora)
    horas = lambda: next(d["horas"] for d in app.test_client().get("/web/59175013150/horas").get_json()["dias"] if d["fecha"] == dia.isoformat())  # noqa: E731
    app.extensions["web_horas"].clear()
    assert horas() == ["10:30", "11:00"]  # entran 2 a la vez
    cita(almacen, inicio, ahora, "Bea", "59170000077")
    assert horas() == ["10:30", "11:00"]  # se recuerda un rato, para no despertar la base en cada visita
    app.extensions["web_horas"].clear()
    assert horas() == ["11:00"]


def test_RF111_solo_la_pagina_del_negocio_puede_leerlo_y_solo_si_esta_puesta(web, almacen, con_web, ahora):
    r = web.get("/web/59175013150/horas")
    assert r.headers["Access-Control-Allow-Origin"] == PAGINA
    assert web.get("/web/59170000000/horas").status_code == 404
    almacen.actualizar_empresa(1, {"web_url": ""}, ahora)
    web.application.extensions["web_horas"].clear()
    assert web.get("/web/59175013150/horas").status_code == 404


# ------------------------------------------------------------------ el enlace personal
def test_RF112_el_enlace_reconoce_al_paciente_sin_contrasena_y_sin_datos_de_salud(web, config, almacen, con_web, ahora):
    c = cita(almacen, ahora + timedelta(days=3), ahora)
    enlace = enlace_personal(lambda t: firma_de(config.secret_key, t), con_web, c["paciente_id"])
    codigo = enlace.removeprefix(f"{PAGINA}/?yo=")
    r = web.get(f"/web/59175013150/paciente/{codigo}")
    datos = r.get_json()
    assert datos["nombre"] == "Ana" and datos["cita"]["sede"] == "Top Center" and r.headers["Cache-Control"] == "no-store"
    assert not any(x in json.dumps(datos, ensure_ascii=False) for x in ("Rojas", "rojas", CLIENTE, "pélvico"))
    for malo in (f"{c['paciente_id'] + 1}-{codigo.split('-')[1]}", f"{c['paciente_id']}-", "x", f"{c['paciente_id']}-ñ"):
        assert web.get(f"/web/59175013150/paciente/{malo}").status_code == 404


def test_RF112_el_enlace_va_al_confirmar_la_cita_solo_si_hay_web(almacen, whatsapp, asistente, con_web, config):
    ahora = bo("2026-11-07 10:00")
    s = Servicios(almacen, lambda e: whatsapp, lambda e: asistente, firmar=lambda t: firma_de(config.secret_key, t))
    e = almacen.actualizar_empresa(1, {"avisos": {"activo": True}}, ahora)
    almacen.agregar(1, CLIENTE, "user", "hola", ahora)
    c = cita(almacen, ahora + timedelta(days=3), ahora)
    s.enviar_avisos(e, ahora)
    assert f"{PAGINA}/?yo={c['paciente_id']}-" in whatsapp.enviados[-1][1]
    e = almacen.actualizar_empresa(1, {"web_url": ""}, ahora)
    cita(almacen, ahora + timedelta(days=4), ahora)
    s.enviar_avisos(e, ahora)
    assert "?yo=" not in whatsapp.enviados[-1][1]


# ------------------------------------------------------------------ panel y encendido
@pytest.mark.parametrize("texto,queda", [("", ""), ("Sentirse-Unica.com/", PAGINA), (PAGINA + "/consultorios", PAGINA), ("http://x.com", None),
                                         ("https://a.com:80", None), ("https://u@a.com", None), ("hola", None)])
def test_RF111_la_direccion_de_la_web(texto, queda):
    assert leer_web(texto) == queda


def test_RF111_se_pone_en_el_panel(admin, almacen, empresa, ahora):
    web, csrf = admin
    poner = lambda u: web.post("/panel/empresas/1/atencion", data={"csrf": csrf, "web_url": u}, follow_redirects=True).get_data(as_text=True)  # noqa: E731
    assert "falta el WhatsApp del negocio" in poner(PAGINA) and not almacen.empresa(1).get("web_url")
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA}, ahora)
    assert "tiene que ser una dirección" in poner("hola")
    poner(PAGINA)
    assert almacen.empresa(1)["web_url"] == PAGINA


def test_RF111_se_enciende_una_vez_solo_en_sentirse_unica(almacen, empresa, ahora):
    assert encender(almacen, ahora) == []
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA, "encendidos": ["v3.28", "v3.29"]}, ahora)
    assert encender(almacen, ahora) == [1] and almacen.empresa(1)["web_url"] == PAGINA
    assert almacen.empresa(1)["agenda"]["cerrados"] == ["01-01", "12-25"]
    almacen.actualizar_empresa(1, {"web_url": ""}, ahora)
    assert encender(almacen, ahora) == [] and almacen.empresa(1)["web_url"] == ""
