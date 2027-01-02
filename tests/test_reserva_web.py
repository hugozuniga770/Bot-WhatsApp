"""v3.39: reservar en la página web, directo a la agenda. Requisito BOT-RF-123."""
import json
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from bot import pagina, reserva_web
from bot.app import firma_de
from bot.encendido import PAGINA, SENTIRSE_UNICA, encender
from conftest import CLIENTE
from test_atencion import WhatsAppConEnlace
from test_avisos import SEDES

TODOS = [{"dia": d, "desde": "00:00", "hasta": "23:30", "sede": s} for d in range(7) for s in ("TOP CENTER", "INCOR")]
DATOS = {"nombre": "Ana", "apellido": "Pérez", "motivo": "Facial", "acepta": True}


@pytest.fixture
def whatsapp():
    return WhatsAppConEnlace()


@pytest.fixture
def lista(almacen, empresa, ahora):
    """El negocio con todo puesto y Ana, que ya escribió por WhatsApp."""
    almacen.anotar_contacto(1, CLIENTE, ahora, fecha=ahora, de="cliente")
    return almacen.actualizar_empresa(1, {
        "whatsapp_redes": "+591 75013150", "web_url": PAGINA, "web_sugerir": True, "web_reservar": True, "web_confirma": "Top Center", "sedes_info": SEDES,
        "agenda": {"duracion": 30, "turnos": TODOS, "cupos": 2}, "cobro": {"qr_id": 7, "porcentaje": 50, "valoracion": {"TOP CENTER": 250}}}, ahora)


@pytest.fixture
def api(app, config, almacen, lista):
    tarjeta = almacen.contacto_por_numero(1, CLIENTE)
    codigo = reserva_web.ruta(lambda t: firma_de(config.secret_key, t), lista, tarjeta).removeprefix("/reservar?r=")
    app.extensions["bot"].servicios._url_base = "https://bot.test"
    web = app.test_client()

    def pedir(datos=None, codigo=codigo, origen=PAGINA):
        url = f"/web/59175013150/reserva/{codigo}"
        r = web.get(url) if datos is None else web.post(url, data=json.dumps(datos), headers={"Origin": origen}, content_type="text/plain")
        return r.status_code, r.get_json(silent=True)
    pedir.codigo = codigo
    return pedir


def turno(api, sede="TOP CENTER", dia=3):
    d = [x for x in api()[1]["dias"] if x["sede"] == sede][dia]
    return f"{d['fecha']}T{d['horas'][-1]}|{sede}"


def test_RF123_solo_horas_que_no_empezaron_y_sin_datos_de_mas(api, ahora):
    estado, d = api()
    assert estado == 200 and d["telefono"] == CLIENTE[-4:] and CLIENTE not in json.dumps(d) and d["cita"] is None
    local = ahora.astimezone(ZoneInfo("America/La_Paz"))
    hoy = [x for x in d["dias"] if x["fecha"] == local.date().isoformat()]
    assert hoy and all(h >= f"{local:%H:%M}" for x in hoy for h in x["horas"]) and min(x["fecha"] for x in d["dias"]) == local.date().isoformat()


def test_RF123_un_enlace_ajeno_o_cambiado_no_abre(api, almacen, ahora):
    otro = almacen.anotar_contacto(1, "59170000055", ahora)
    for malo in (f"{otro['id']}-{api.codigo.split('-')[1]}", "1-", "x", "1-ñ"):
        assert api(codigo=malo)[0] == 404
    assert api({**DATOS, "turno": turno(api)}, origen="https://otro.com")[0] == 403


def test_RF123_en_top_center_queda_agendada_con_mapa_y_qr(api, almacen, whatsapp, ahora):
    estado, r = api({**DATOS, "turno": turno(api), "correo": "ana@correo.com"})
    assert estado == 200 and r["ok"] and r["confirmada"] and r["whatsapp"]
    p = almacen.paciente_por_telefono(1, CLIENTE)
    [c] = almacen.citas_de_paciente(1, p["id"])
    assert p["nombre"] == "Ana Pérez" and c["estado"] == "confirmada" and c["servicio"] == "Facial" and c["adelanto_pedido"] == 125 and not c["reserva_vence"]
    a_ana = [e for e in whatsapp.enlaces if e[0] == CLIENTE]
    assert len(a_ana) == 1 and "quedó agendada" in a_ana[0][1] and "Bs 125" in a_ana[0][1] and "hasta el" in a_ana[0][1] and a_ana[0][3].startswith("https://maps")
    assert len(whatsapp.imagenes) == 1 and "/qr" in whatsapp.imagenes[0][1]
    assert "confirmacion" in c["avisos"]["enviados"]  # no le llega otra confirmación
    assert "ana@correo.com" in almacen.contacto_por_numero(1, CLIENTE)["notas"]
    assert pagina.YA_RESERVO in almacen.historial(1, CLIENTE)[-1]["content"]


def test_RF123_en_los_demas_queda_por_confirmar_y_tambien_va_el_qr(api, almacen, whatsapp):
    _, r = api({**DATOS, "turno": turno(api, "INCOR")})
    c = almacen.citas_de_paciente(1, almacen.paciente_por_telefono(1, CLIENTE)["id"])[0]
    assert not r["confirmada"] and c["estado"] == "por_confirmar" and len(whatsapp.imagenes) == 1
    assert "confirma por aquí" in whatsapp.enlaces[0][1]


def test_RF123_quien_ya_se_atendio_no_paga_por_adelantado(api, almacen, whatsapp, ahora):
    p = almacen.crear_paciente(1, "Ana Pérez", CLIENTE, ahora)
    almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": ahora - timedelta(days=9), "fin": ahora - timedelta(days=9), "estado": "atendida"}, ahora)
    assert api({**DATOS, "turno": turno(api)})[1]["ok"]
    assert not getattr(whatsapp, "imagenes", []) and "QR" not in whatsapp.enlaces[0][1]


@pytest.mark.parametrize("cambio, motivo", [({"nombre": ""}, "falta_nombre"), ({"apellido": " "}, "falta_nombre"), ({"acepta": False}, "falta_aceptar"),
                                            ({"correo": "ana"}, "correo"), ({"turno": "2020-01-01T10:00|TOP CENTER"}, "muy_pronto"), ({"turno": "x"}, "turno_invalido")])
def test_RF123_lo_que_falta_no_reserva(api, almacen, whatsapp, cambio, motivo):
    estado, r = api({**DATOS, "turno": turno(api), **cambio})
    assert estado == 409 and r["motivo"] == motivo and whatsapp.enlaces == [] and not almacen.paciente_por_telefono(1, CLIENTE)


def test_RF123_una_sola_cita_y_se_puede_cambiar(api, almacen):
    api({**DATOS, "turno": turno(api)})
    otro = turno(api, "INCOR", 5)
    assert api({**DATOS, "turno": otro})[1]["motivo"] == "ya_tiene"
    assert api()[1]["cita"]["sede"] == "TOP CENTER"
    assert api({**DATOS, "turno": otro, "cambiar": True})[1]["ok"]
    [c] = almacen.citas_de_paciente(1, almacen.paciente_por_telefono(1, CLIENTE)["id"])
    assert c["sede"] == "INCOR" and c["estado"] == "por_confirmar"


def test_RF123_una_hora_llena_no_entra(api, almacen, ahora):
    t = turno(api)
    from bot import reservas
    inicio, _ = reservas.leer_turno_id(t, "America/La_Paz")
    for n in range(2):
        p = almacen.crear_paciente(1, f"P{n}", f"5917000006{n}", ahora)
        almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": inicio, "fin": inicio + timedelta(minutes=30), "sede": "TOP CENTER", "estado": "confirmada"}, ahora)
    assert api({**DATOS, "turno": t})[1]["motivo"] == "ocupado"


def test_RF123_no_se_puede_abusar_del_enlace(api):
    assert [api({**DATOS, "turno": "x"})[0] for _ in range(7)] == [409] * 6 + [429]


def test_RF123_si_whatsapp_falla_la_cita_igual_queda(api, almacen, whatsapp):
    from bot.whatsapp import Envio
    whatsapp.enviar_enlace = lambda *a: Envio(False, 131047)
    whatsapp.ok = False
    _, r = api({**DATOS, "turno": turno(api)})
    assert r["ok"] and not r["whatsapp"]
    assert "confirmacion" not in almacen.citas_de_paciente(1, almacen.paciente_por_telefono(1, CLIENTE)["id"])[0]["avisos"]["enviados"]


# ------------------------------------------------------------------ por WhatsApp
def mensaje_de_la_web(t):
    fecha, resto = t.split("T", 1)
    hora, sede = resto.split("|")
    return (f"Hola, soy Ana Pérez. Vi la página web y quiero reservar:\n• Bótox (Bs 2.100)\nSede: {sede.title()}.\n"
            f"Día y hora: martes ({'/'.join(reversed(fecha.split('-')))}) a las {hora}.")


def test_RF123_quien_llega_sin_enlace_reserva_con_el_mensaje_de_la_pagina(api, almacen, servicios, asistente, whatsapp, mensaje, ahora):
    servicios._url_base = "https://bot.test"
    servicios.atender(almacen.empresa(1), mensaje(mensaje_de_la_web(turno(api))), ahora)
    [c] = almacen.citas_de_paciente(1, almacen.paciente_por_telefono(1, CLIENTE)["id"])
    assert c["estado"] == "confirmada" and "Bótox" in c["servicio"] and asistente.historiales == []  # sin gastar en Claude


def test_RF123_si_la_hora_ya_no_esta_lo_resuelve_claude(lista, servicios, asistente, mensaje, ahora):
    servicios.atender(lista, mensaje(mensaje_de_la_web("2020-01-01T10:00|TOP CENTER")), ahora)
    assert len(asistente.historiales) == 1


def test_RF123_el_bot_manda_el_enlace_de_esa_persona(lista, almacen, whatsapp, asistente, mensaje, ahora, config):
    from bot.servicios import Servicios
    s = Servicios(almacen, lambda e: whatsapp, lambda e: asistente, firmar=lambda t: firma_de(config.secret_key, t))
    asistente.respuestas = ["Claro.", "Dale.", "Perfecto."]
    s.atender(lista, mensaje("quiero una cita"), ahora)
    [(numero, texto, boton, enlace)] = whatsapp.enlaces
    assert numero == CLIENTE and boton == pagina.BOTON_RESERVA and len(boton) <= 20 and enlace.startswith(f"{PAGINA}/reservar?r=")
    assert "firma" not in almacen.historial(1, CLIENTE)[-1]["content"] and enlace.split("=")[1] not in almacen.historial(1, CLIENTE)[-1]["content"]


def test_RF123_se_enciende_en_sentirse_unica(almacen, empresa, ahora):
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA, "agenda": {"turnos": TODOS}}, ahora)
    encender(almacen, ahora)
    e = almacen.empresa(1)
    assert reserva_web.activa(e) and reserva_web.confirma_sola(e, "TOP CENTER") and not reserva_web.confirma_sola(e, "INCOR")


def test_RF123_los_dias_que_dijo_hugo_se_agregan_una_sola_vez(almacen, empresa, ahora):
    turnos = [{"dia": d, "desde": "18:30", "hasta": "22:00", "sede": "TOP CENTER"} for d in (0, 2, 4, 5)] + \
             [{"dia": d, "desde": "10:30", "hasta": "12:00", "sede": "INCOR"} for d in (0, 2, 4)]
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA, "sedes_info": SEDES, "agenda": {"turnos": turnos, "cupos": 5, "cerrados": ["06-25"]}}, ahora)
    encender(almacen, ahora)
    a = almacen.empresa(1)["agenda"]
    dias = lambda sede: [(t["dia"], t["desde"], t["hasta"]) for t in a["turnos"] if t["sede"] == sede]  # noqa: E731
    assert dias("TOP CENTER") == [(d, "18:30", "22:00") for d in range(5)] and dias("INCOR") == [(d, "10:30", "12:00") for d in (0, 2, 4)]
    assert dias("CIES") == [(d, "08:00", "10:00") for d in (0, 2, 4)] and a["cupos"] and "06-25" in a["cerrados"]
    # Si después los cambian en el panel, manda el panel
    almacen.actualizar_empresa(1, {"agenda": {**a, "turnos": turnos}}, ahora)
    encender(almacen, ahora)
    assert almacen.empresa(1)["agenda"]["turnos"] == turnos


def test_RF123_los_domingos_solo_a_pedido_y_sin_borrar_lo_que_ya_decia(almacen, empresa, ahora):
    from bot.encendido import FINES_DE_SEMANA, INSTRUCCION_13C  # v3.50: el texto de los domingos pasó a ser el del fin de semana
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA, "instrucciones_extra": "Sé amable."}, ahora)
    encender(almacen, ahora)
    encender(almacen, ahora)
    assert almacen.empresa(1)["instrucciones_extra"] == f"Sé amable.\n\n{INSTRUCCION_13C}\n\n{FINES_DE_SEMANA}"


# ------------------------------------------------------------------ el pago de quien reservó en la página
def _foto(mensaje, texto=""):
    m = mensaje(tipo="image")
    return m.__class__(m.id, m.numero, "image", texto, "M1")


def _cita(almacen):
    return almacen.citas_de_paciente(1, almacen.paciente_por_telefono(1, CLIENTE)["id"])[0]


@pytest.mark.parametrize("sede, estado, dice", [("TOP CENTER", "confirmada", "sigue agendada"), ("INCOR", "por_confirmar", "te confirmamos la cita")])
def test_RF123_el_comprobante_queda_por_revisar_y_la_cita_no_cambia(api, app, almacen, whatsapp, mensaje, ahora, sede, estado, dice):
    from bot import reservas
    from test_reservas import _sesion
    servicios, web = app.extensions["bot"].servicios, app.test_client()
    api({**DATOS, "turno": turno(api, sede)})
    servicios.atender(almacen.empresa(1), _foto(mensaje), ahora)
    c = _cita(almacen)
    assert c["estado"] == estado and c["comprobante_id"] and reservas.pago_por_revisar(c)
    assert any(dice.casefold() in t.casefold().replace("su cita", "tu cita").replace("le confirmamos", "te confirmamos") for n, t in whatsapp.enviados if n == CLIENTE)
    csrf = _sesion(web, almacen, almacen.empresa(1), ahora)
    assert "Ana Pérez" in web.get("/negocio/pagos").get_data(as_text=True) and "Aprobar pago" in web.get(f"/negocio/citas/{c['id']}").get_data(as_text=True)
    # Rechazado: se pide otra foto y la cita no se cancela sola
    web.post(f"/negocio/citas/{c['id']}/rechazar", data={"csrf": csrf})
    c = _cita(almacen)
    assert c["estado"] == estado and not c["reserva_vence"] and not c["comprobante_id"] and reservas.espera_comprobante(c)
    servicios.atender(almacen.empresa(1), _foto(mensaje, "ya pagué"), ahora)
    web.post(f"/negocio/citas/{c['id']}/aprobar", data={"csrf": csrf, "monto": "125"})
    c = _cita(almacen)
    assert (c["estado"], c["adelanto"]) == (estado, 125.0) and not reservas.pago_por_revisar(c) and not reservas.espera_comprobante(c)


def test_RF123_una_foto_con_una_pregunta_no_es_el_comprobante(api, app, almacen, mensaje, ahora):
    api({**DATOS, "turno": turno(api)})
    app.extensions["bot"].servicios.atender(almacen.empresa(1), _foto(mensaje, "¿Qué me recomiendas para esta mancha?"), ahora)
    assert not _cita(almacen)["comprobante_id"]


def test_RF123_el_pedido_del_chat_se_cierra_solo_si_queda_confirmada(api, almacen):
    tarjeta = almacen.contacto_por_numero(1, CLIENTE)
    almacen.actualizar_contacto(1, tarjeta["id"], {"pedido": "Ana: facial"})
    api({**DATOS, "turno": turno(api, "INCOR")})
    assert almacen.contacto(1, tarjeta["id"])["pedido"]
    api({**DATOS, "turno": turno(api), "cambiar": True})
    assert not almacen.contacto(1, tarjeta["id"])["pedido"]


def test_RF123_si_su_cita_se_cancelo_puede_reservar_otra(api, app, almacen, whatsapp, asistente, mensaje, ahora, config):
    servicios = app.extensions["bot"].servicios
    servicios._firmar = lambda t: firma_de(config.secret_key, t)
    asistente.respuestas = ["Ya tienes tu cita.", "Claro, elige tu hora."]
    almacen.agregar(1, CLIENTE, "user", "Hola", ahora)
    api({**DATOS, "turno": turno(api)})
    antes = len(whatsapp.enlaces)
    servicios.atender(almacen.empresa(1), mensaje("quiero agendar una cita"), ahora)
    assert len(whatsapp.enlaces) == antes  # ya tiene una
    almacen.actualizar_cita(1, _cita(almacen)["id"], {"estado": "cancelada"}, ahora)
    servicios.atender(almacen.empresa(1), mensaje("quiero agendar otra cita"), ahora + timedelta(minutes=5))
    assert whatsapp.enlaces[antes:] and "/reservar?r=" in whatsapp.enlaces[-1][3]
