"""v3.15: los pedidos de cita del bot quedan en la agenda como «Por confirmar». Requisitos BOT-RF-67 a 71."""
from datetime import date, timedelta
from zoneinfo import ZoneInfo

import pytest

from bot import agenda as A
from bot import reglas
from bot.reglas import MensajeEntrante
from bot.servicios import RESPONDIDO
from conftest import CLIENTE, AsistenteFalso, WhatsAppFalso
from test_ventas import _servicios

ZONA = "America/La_Paz"
SABADO = date(2026, 11, 7)  # el `ahora` de las pruebas: sábado 7 de noviembre, 16:00 en Bolivia


def _local(c):
    return c["inicio"].astimezone(ZoneInfo(ZONA))


# ------------------------------------------------------------------ BOT-RF-67: leer el día y la hora en palabras
@pytest.mark.parametrize("texto, esperado", [
    ("Miércoles a las 18:30", (date(2026, 11, 11), "18:30")),
    ("mañana a las 7 pm", (date(2026, 11, 8), "19:00")),
    ("Hoy sábado 7 de noviembre a las 19:00", (date(2026, 11, 7), "19:00")),
    ("pasado mañana en la tarde a las 5", (date(2026, 11, 9), "17:00")),
    ("el viernes a las 8 de la noche", (date(2026, 11, 13), "20:00")),
    ("que me llamen al mediodía", (None, "12:00")),
    ("por la mañana, cuando pueda", (None, None)),
    ("peso 100 kg, talla 1.59 m", (None, None)),
    ("Que la doctora la llame", (None, None)),
])
def test_RF67_lee_el_dia_y_la_hora_del_pedido(texto, esperado):
    assert reglas.fecha_de_preferencia(texto, SABADO) == esperado


# ------------------------------------------------------------------ BOT-RF-68: el pedido entra solo a la agenda
def test_RF68_el_pedido_queda_en_la_agenda_por_confirmar_sin_ocupar_el_horario(almacen, empresa, ahora):
    whatsapp, asistente = WhatsAppFalso(), AsistenteFalso()
    asistente.herramientas_a_usar = [("pedir_cita", {"nombre": "Ana Pérez", "motivo": "Tirse", "sede": "Top Center",
                                                     "preferencia": "el martes a las 7 de la noche",
                                                     "fecha": "2026-11-10", "hora": "19:00"})]
    asistente.respuestas = ["Listo, Ana: anoté tu pedido."]
    msg = MensajeEntrante("w.68", CLIENTE, "text", "Soy Ana, quiero el martes a las 7 pm")
    assert _servicios(almacen, whatsapp, asistente).atender(empresa, msg, ahora) == RESPONDIDO

    paciente = almacen.paciente_por_telefono(empresa["id"], CLIENTE)
    [cita] = almacen.citas_de_paciente(empresa["id"], paciente["id"])
    assert (cita["estado"], cita["origen"], cita["sede"], cita["servicio"]) == ("por_confirmar", "bot", "Top Center", "Tirse")
    assert _local(cita).strftime("%Y-%m-%d %H:%M") == "2026-11-10 19:00"
    assert paciente["nombre"] == "Ana Pérez"
    # No ocupa: otra cita puede ir en ese mismo horario
    assert reglas.choques(cita["inicio"], cita["fin"], [cita]) == []
    assert reglas.ESTADOS_CITA["por_confirmar"] == "Por confirmar"


def test_RF68_sin_fecha_de_claude_se_lee_de_la_preferencia_y_no_se_duplica(almacen, empresa, ahora):
    p = {"nombre": "Ana", "motivo": "Piso pélvico", "sede": "", "preferencia": "el miércoles a las 18:30", "notas": "",
         "fecha": "", "hora": ""}
    primera = A.cita_de_pedido(almacen, empresa, CLIENTE, p, ahora, ZONA)
    assert _local(primera).strftime("%Y-%m-%d %H:%M") == "2026-11-11 18:30"
    # Si vuelve a pedir, se mueve la misma cita (no aparece dos veces)
    segunda = A.cita_de_pedido(almacen, empresa, CLIENTE, {**p, "preferencia": "mejor el jueves a las 19:00"}, ahora, ZONA)
    assert segunda["id"] == primera["id"] and _local(segunda).strftime("%Y-%m-%d %H:%M") == "2026-11-12 19:00"
    assert len(almacen.citas_de_paciente(empresa["id"], primera["paciente_id"])) == 1


def test_RF68_sin_dia_ni_hora_queda_hoy_en_la_proxima_media_hora(almacen, empresa, ahora):
    p = {"nombre": "Luis", "motivo": "Consulta", "sede": "", "preferencia": "que me llamen", "notas": "", "fecha": "", "hora": ""}
    cita = A.cita_de_pedido(almacen, empresa, CLIENTE, p, ahora + timedelta(minutes=10), ZONA)
    assert _local(cita).strftime("%Y-%m-%d %H:%M") == "2026-11-07 16:30"


def test_RF68_un_dia_que_ya_paso_se_anota_hoy(almacen, empresa, ahora):
    p = {"nombre": "Luis", "motivo": "Consulta", "sede": "", "preferencia": "", "notas": "", "fecha": "2026-11-01", "hora": "18:00"}
    cita = A.cita_de_pedido(almacen, empresa, CLIENTE, p, ahora, ZONA)
    assert _local(cita).strftime("%Y-%m-%d %H:%M") == "2026-11-07 18:00"


def test_RF68_no_toca_a_quien_ya_tiene_una_cita_confirmada_ni_los_numeros_de_prueba(almacen, empresa, ahora):
    paciente = almacen.crear_paciente(empresa["id"], "Rosa", CLIENTE, ahora)
    inicio = ahora + timedelta(days=2)
    almacen.crear_cita(empresa["id"], {"paciente_id": paciente["id"], "inicio": inicio, "fin": inicio + timedelta(minutes=30),
                                       "estado": "confirmada"}, ahora)
    p = {"nombre": "Rosa", "motivo": "Sesión", "sede": "", "preferencia": "mañana", "notas": "", "fecha": "", "hora": ""}
    assert A.cita_de_pedido(almacen, empresa, CLIENTE, p, ahora, ZONA) is None
    assert A.cita_de_pedido(almacen, empresa, "59100000000", p, ahora, ZONA) is None


# ------------------------------------------------------------------ BOT-RF-69: confirmar limpia el pedido
def test_RF69_confirmar_la_cita_por_confirmar_saca_el_pedido_de_la_lista(almacen, empresa, ahora):
    tarjeta = almacen.anotar_contacto(empresa["id"], CLIENTE, ahora)
    almacen.actualizar_contacto(empresa["id"], tarjeta["id"], {"pedido": "Ana: Tirse · el lunes", "pedido_fecha": ahora})
    p = {"nombre": "Ana", "motivo": "Tirse", "sede": "", "preferencia": "el lunes a las 19:00", "notas": "", "fecha": "", "hora": ""}
    cita = A.cita_de_pedido(almacen, empresa, CLIENTE, p, ahora, ZONA)
    cambiada, errores = A.cambiar_estado(almacen, empresa["id"], cita, "confirmada", {}, ahora)
    assert not errores and cambiada["estado"] == "confirmada"
    assert almacen.contacto_por_numero(empresa["id"], CLIENTE)["pedido"] == ""


# ------------------------------------------------------------------ BOT-RF-70: pasar los pedidos guardados
def test_RF70_pasa_a_la_agenda_los_pedidos_recientes_una_sola_vez(almacen, empresa, ahora):
    def pedido(numero, texto, hace):
        t = almacen.anotar_contacto(empresa["id"], numero, ahora)
        almacen.actualizar_contacto(empresa["id"], t["id"], {"pedido": texto, "pedido_fecha": ahora - hace})

    pedido("59171111111", "Shirley: Tirse · Top Center · Miércoles a las 18:30 · Llegó por anuncio", timedelta(days=1))
    pedido("59172222222", "Lidia: Dolor de hombros · mañana alrededor de las 10:30", timedelta(days=1))  # dicho el viernes
    pedido("59173333333", "Nelsy: Piso pélvico · que la doctora la llame", timedelta(hours=3))
    pedido("59174444444", "Vieja: Consulta · el lunes", timedelta(days=9))     # demasiado viejo
    pedido("59100000000", "Prueba: Bótox · sábado", timedelta(hours=1))       # número de prueba

    r = A.pedidos_a_agenda(almacen, empresa, ahora, ZONA, dias=4)
    por_nombre = {x["nombre"]: x["cita"] for x in r["creadas"]}
    assert set(por_nombre) == {"Shirley", "Lidia", "Nelsy"} and [x["nombre"] for x in r["saltadas"]] == ["Prueba"]
    assert _local(por_nombre["Shirley"]).strftime("%Y-%m-%d %H:%M") == "2026-11-11 18:30"
    assert por_nombre["Shirley"]["sede"] == "Top Center" and por_nombre["Shirley"]["servicio"] == "Tirse"
    # «mañana» se lee desde el día del pedido (viernes 6 → sábado 7), que es hoy
    assert _local(por_nombre["Lidia"]).strftime("%Y-%m-%d %H:%M") == "2026-11-07 16:30"  # 10:30 ya pasó → próxima media hora
    # Una segunda vez no duplica
    A.pedidos_a_agenda(almacen, empresa, ahora, ZONA, dias=4)
    assert len(almacen.citas(empresa["id"], ahora - timedelta(days=1), ahora + timedelta(days=30))) == 3


def test_RF70_el_admin_lo_hace_desde_el_panel(admin, almacen, empresa, ahora):
    web, csrf = admin
    t = almacen.anotar_contacto(empresa["id"], "59175555555", ahora)
    almacen.actualizar_contacto(empresa["id"], t["id"], {"pedido": "Carla: Faciales · viernes a las 19:15", "pedido_fecha": ahora})
    r = web.post(f"/panel/empresas/{empresa['id']}/pedidos-a-agenda", data={"csrf": csrf, "dias": "4", "formato": "json"})
    assert r.status_code == 200
    datos = r.get_json()
    assert [x["nombre"] for x in datos["creadas"]] == ["Carla"] and datos["creadas"][0]["servicio"] == "Faciales"


# ------------------------------------------------------------------ BOT-RF-71: se ve en la agenda del negocio
def test_RF71_la_agenda_muestra_la_cita_por_confirmar(almacen, empresa, ahora):
    p = {"nombre": "Ana", "motivo": "Tirse", "sede": "Top Center", "preferencia": "hoy a las 19:00", "notas": "", "fecha": "", "hora": ""}
    A.cita_de_pedido(almacen, empresa, CLIENTE, p, ahora, ZONA)
    [dia] = A.dias_con_agenda(almacen, empresa, [SABADO], ZONA)
    [item] = [i for i in dia["items"] if i["tipo"] == "cita"]
    assert item["cita"]["estado"] == "por_confirmar" and item["cita"]["paciente_nombre"] == "Ana"
