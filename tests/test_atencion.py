"""v3.28: ubicación con botón, varios pacientes por horario, días cerrados cada año, qué sugerir y asistente sin dinero.
Requisitos BOT-RF-101 a 105."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from bot import agenda as A
from bot import avisos as V
from bot import reglas
from bot.manual import componer
from bot.whatsapp import Envio
from conftest import WhatsAppFalso, csrf_de
from test_avisos import SEDES
from test_hoy_y_solicitudes import entrar

ZONA = "America/La_Paz"
BO = ZoneInfo(ZONA)
ANA, LUIS = "59170000011", "59170000012"
TARDE = {"duracion": 30, "turnos": [{"dia": 0, "sede": "Top Center", "desde": "18:00", "hasta": "19:00"}]}
LUNES = date(2026, 11, 9)


class WhatsAppConEnlace(WhatsAppFalso):
    def __init__(self):
        super().__init__()
        self.enlaces = []

    def enviar_enlace(self, numero, texto, boton, enlace):
        self.enlaces.append((numero, texto, boton, enlace))
        return Envio(self.ok)


@pytest.fixture
def whatsapp():
    return WhatsAppConEnlace()


@pytest.fixture
def con_sedes(almacen, empresa, ahora):
    return almacen.actualizar_empresa(1, {"sedes_info": SEDES, "ubicacion_boton": True}, ahora)


# ------------------------------------------------------------------ RF-101: la ubicación
def test_RF101_manda_el_consultorio_con_su_boton_de_maps(servicios, whatsapp, asistente, con_sedes, mensaje, ahora, almacen):
    asistente.herramientas_a_usar = [("enviar_ubicacion", {"sede": "top center"})]
    asistente.respuestas = ["Te espero 😊"]
    servicios.atender(con_sedes, mensaje("¿dónde queda top center?"), ahora)
    [(_, texto, boton, enlace)] = whatsapp.enlaces
    assert boton == "Abrir en Maps" and enlace == "https://maps.app.goo.gl/top" and "Av. Beni #142" in texto and enlace in texto
    assert "maps.app.goo.gl/top" in almacen.historial(1, mensaje().numero)[-1]["content"]


def test_RF101_sin_decir_cual_manda_todos_con_su_enlace(servicios, whatsapp, asistente, con_sedes, mensaje, ahora):
    asistente.herramientas_a_usar = [("enviar_ubicacion", {})]
    servicios.atender(con_sedes, mensaje("¿dónde atienden?"), ahora)
    texto = whatsapp.enviados[0][1]
    assert whatsapp.enlaces == [] and all(f"https://maps.app.goo.gl/{s}" in texto for s in ("top", "incor", "cies"))


@pytest.mark.parametrize("pregunta, respuesta, esperado", [
    ("¿cuál es la dirección?", "Estamos en Top Center, piso 13.", "top"), ("¿dónde están ubicados en incor?", "En la clínica.", "incor")])
def test_RF101_si_claude_contesta_sin_el_enlace_igual_se_manda(servicios, whatsapp, asistente, con_sedes, mensaje, ahora, pregunta, respuesta, esperado):
    asistente.respuestas = [respuesta]
    servicios.atender(con_sedes, mensaje(pregunta), ahora)
    assert [e[3] for e in whatsapp.enlaces] == [f"https://maps.app.goo.gl/{esperado}"]


def test_RF101_no_se_repite_si_la_respuesta_ya_traia_el_enlace_ni_si_no_lo_pidio(servicios, whatsapp, asistente, con_sedes, mensaje, ahora):
    asistente.respuestas = ["Aquí: https://maps.app.goo.gl/top", "Cuesta Bs 100."]
    servicios.atender(con_sedes, mensaje("¿dónde queda?"), ahora)
    servicios.atender(con_sedes, mensaje("¿cuánto cuesta?"), ahora + timedelta(minutes=2))
    assert whatsapp.enlaces == [] and len(whatsapp.enviados) == 2


def test_RF101_apagado_no_cambia_nada(servicios, whatsapp, asistente, almacen, empresa, mensaje, ahora):
    e = almacen.actualizar_empresa(1, {"sedes_info": SEDES}, ahora)
    asistente.respuestas = ["Estamos en Top Center."]
    servicios.atender(e, mensaje("¿dónde queda?"), ahora)
    assert whatsapp.enlaces == [] and len(whatsapp.enviados) == 1 and "enviar_ubicacion" not in asistente.extra_sistema


@pytest.mark.parametrize("texto, pide", [("¿Dónde están?", True), ("me pasas la ubicación", True), ("cómo llego", True), ("¿en qué zona es?", True),
                                         ("me duele donde tuve la cirugía", False), ("quiero una cita", False)])
def test_RF101_reconoce_cuando_piden_la_ubicacion(texto, pide):
    assert V.pide_ubicacion(texto) is pide


# ------------------------------------------------------------------ RF-102: varios pacientes a la misma hora
def _cita(n, hora, minutos=30, estado="confirmada"):
    inicio = reglas.momento_local(LUNES, hora, ZONA)
    return {"id": n, "inicio": inicio, "fin": inicio + timedelta(minutes=minutos), "estado": estado}


@pytest.mark.parametrize("cupos, lleno", [(1, True), (2, True), (3, False), (None, True)])
def test_RF102_el_horario_se_llena_al_llegar_al_cupo(cupos, lleno):
    citas = [_cita(1, "18:00"), _cita(2, "18:00")]
    inicio = reglas.momento_local(LUNES, "18:00", ZONA)
    assert bool(reglas.sin_lugar(inicio, inicio + timedelta(minutes=30), citas, {"cupos": cupos})) is lleno


def test_RF102_cuenta_los_que_estan_a_la_vez_no_los_que_pasan_uno_tras_otro():
    inicio = reglas.momento_local(LUNES, "18:00", ZONA)
    citas = [_cita(1, "18:00"), _cita(2, "18:30")]
    assert reglas.sin_lugar(inicio, inicio + timedelta(minutes=60), citas, {"cupos": 2}) == []
    assert reglas.sin_lugar(inicio, inicio + timedelta(minutes=60), [*citas, _cita(3, "18:30")], {"cupos": 2})


def test_RF102_la_agenda_sigue_ofreciendo_el_turno_y_deja_anotar(almacen, empresa, ahora):
    e = almacen.actualizar_empresa(1, {"agenda": {**TARDE, "cupos": 2}}, ahora)
    datos = {"nombre": "Ana", "telefono": ANA, "fecha": "2026-11-09", "hora": "18:00", "sede": "Top Center"}
    assert A.guardar_cita(almacen, e, datos, ahora, ZONA)[1] == {}
    [dia] = A.dias_con_agenda(almacen, e, [LUNES], ZONA)
    assert dia["libres"] == 2
    assert A.guardar_cita(almacen, e, {**datos, "nombre": "Luis", "telefono": LUIS}, ahora, ZONA)[1] == {}
    assert "ocupado" in A.guardar_cita(almacen, e, {**datos, "nombre": "Eva", "telefono": "59170000013"}, ahora, ZONA)[1]["hora"]


# ------------------------------------------------------------------ RF-103: días que no se trabaja nunca
def test_RF103_el_25_de_junio_no_hay_turnos_ningun_anio_y_el_bot_lo_sabe(config, empresa):
    agenda = {"duracion": 30, "turnos": [{"dia": d, "sede": "Top Center", "desde": "18:00", "hasta": "19:00"} for d in range(7)], "cerrados": ["06-25"], "cupos": 6}
    for anio in (2027, 2028, 2035):
        d = reglas.agenda_del_dia(date(anio, 6, 25), agenda, [], [], ZONA)
        assert d["libres"] == 0 and d["bloqueo"]
        assert reglas.agenda_del_dia(date(anio, 6, 26), agenda, [], [], ZONA)["libres"] == 2
    manual = componer(config.plantilla_manual, {**empresa, "agenda": agenda})
    assert "Ningún año atiende: 25 de junio" in manual and "hasta 6 pacientes" in manual


def test_RF103_el_bot_no_anota_pedidos_para_ese_dia(servicios, asistente, almacen, empresa, mensaje):
    e = almacen.actualizar_empresa(1, {"agenda": {**TARDE, "cerrados": ["06-25"]}}, datetime(2027, 6, 20, 15, tzinfo=BO))
    asistente.herramientas_a_usar = [("pedir_cita", {"nombre": "Ana", "motivo": "valoración", "preferencia": "el 25 de junio a las 18:00", "fecha": "2027-06-25", "hora": "18:00"})]
    servicios.atender(e, mensaje("para el 25 de junio"), datetime(2027, 6, 20, 15, tzinfo=BO))
    assert asistente.resultados[0]["motivo"] == "ese_dia_no_se_atiende"
    assert almacen.citas(1, datetime(2027, 6, 1, tzinfo=BO), datetime(2027, 7, 1, tzinfo=BO)) == []


@pytest.mark.parametrize("texto, dias", [("25/06, 1/1", ["01-01", "06-25"]), ("", []), ("29-02", ["02-29"]), ("31/02", None), ("junio", None)])
def test_RF103_lee_los_dias_del_anio(texto, dias):
    assert reglas.leer_dias_del_anio(texto) == dias


# ------------------------------------------------------------------ RF-104: qué sugerir
def test_RF104_el_admin_elige_como_atiende_cada_negocio(admin, almacen, empresa, config):
    web, csrf = admin
    assert "Qué conviene sugerir" not in componer(config.plantilla_manual, empresa)
    r = web.post("/panel/empresas/1/atencion", data={"csrf": csrf, "mensajes_cortos": "1", "ubicacion_boton": "1", "sugerir": "Los faciales {promo}"})
    assert r.status_code == 302
    e = almacen.empresa(1)
    assert e["mensajes_cortos"] and e["ubicacion_boton"]
    assert "Los faciales {promo}" in componer(config.plantilla_manual, e)
    assert "Falta el enlace de Maps" in web.get("/panel/empresas/1").get_data(as_text=True)


# ------------------------------------------------------------------ RF-105: la asistente no ve dinero
def test_RF105_la_asistente_no_ve_ni_cambia_dinero_y_la_duena_si(app, almacen, empresa, ahora):
    e = almacen.actualizar_empresa(1, {"asistente_sin_dinero": True}, ahora)
    c, _ = A.guardar_cita(almacen, e, {"nombre": "Ana", "telefono": ANA, "fecha": "2026-11-09", "hora": "18:00", "adelanto": "175"}, ahora, ZONA)
    web, csrf, _ = entrar(app, almacen, e, ahora, "asistente")
    menu = web.get("/negocio/semana").get_data(as_text=True)
    assert "/negocio/pagos" not in menu and "/negocio/credito" not in menu
    ficha = web.get(f"/negocio/citas/{c['id']}").get_data(as_text=True)
    assert "175" not in ficha and "Cuánto se cobró" not in ficha and "Bs" not in ficha
    assert "Pagado" not in web.get(f"/negocio/pacientes/{c['paciente_id']}").get_data(as_text=True)
    for ruta in ("pagos", "credito"):
        assert web.get(f"/negocio/{ruta}").status_code == 302
    assert web.post(f"/negocio/citas/{c['id']}/aprobar", data={"csrf": csrf, "monto": "1"}).status_code == 403
    web.post(f"/negocio/citas/{c['id']}", data={"csrf": csrf, "paciente_id": c["paciente_id"], "nombre": "Ana", "telefono": ANA, "fecha": "2026-11-09", "hora": "18:30", "adelanto": "0"})
    movida = almacen.cita(1, c["id"])
    assert movida["adelanto"] == 175 and movida["inicio"].astimezone(BO).hour == 18 and movida["inicio"].minute == 30
    web.post(f"/negocio/citas/{c['id']}/estado", data={"csrf": csrf, "estado": "atendida", "cobrado": "5"})
    cerrada = almacen.cita(1, c["id"])
    assert cerrada["estado"] == "atendida" and cerrada["cobrado"] is None


def test_RF105_sin_la_casilla_la_asistente_sigue_como_antes(app, almacen, empresa, ahora):
    web, _, _ = entrar(app, almacen, empresa, ahora, "asistente")
    assert "/negocio/pagos" in web.get("/negocio/semana").get_data(as_text=True)


@pytest.mark.parametrize("herramienta", [True, False])
def test_RF101_si_el_consultorio_elegido_no_tiene_mapa_va_su_direccion_y_nunca_la_de_otro(servicios, whatsapp, asistente, con_sedes, mensaje, ahora, almacen, herramienta):
    e = almacen.actualizar_empresa(1, {"sedes_info": SEDES + "\nClínica Sur | sur | Calle 9 #10 | Piso 1 | "}, ahora)
    asistente.herramientas_a_usar = [("enviar_ubicacion", {"sede": "Clínica Sur"})] if herramienta else []
    asistente.respuestas = ["Te espero"]
    servicios.atender(e, mensaje("¿dónde queda la clínica sur?"), ahora)
    todo = " ".join(t for _, t in whatsapp.enviados)
    assert whatsapp.enlaces == [] and todo.count("Calle 9 #10") == 1 and "Top Center" not in todo


def test_RF103_un_pedido_en_la_encuesta_para_un_dia_cerrado_no_se_pierde(almacen, servicios, whatsapp, empresa, mensaje, ahora):
    from test_encuesta_y_vistas import ANA, al_paciente, bo, con_encuesta
    almacen.actualizar_empresa(1, {"agenda": {"cerrados": ["11-08"]}, "recordatorios": {"activo": True, "automatico": True},
                                   "avisos": {"activo": True, "doctora": "la Dra. Rosa"}, "dueno_nombre": "Rosa"}, ahora)
    con_encuesta(almacen)
    for i, texto in enumerate(("si", "5", "mejor", "mañana a las 18")):
        servicios.atender(almacen.empresa(1), mensaje(texto, numero=ANA), bo("2026-11-07 17:00") + timedelta(minutes=i))
    assert "no se atiende" in al_paciente(whatsapp)[-1] and not almacen.contacto_por_numero(1, ANA).get("pedido")
    servicios.atender(almacen.empresa(1), mensaje("el lunes a las 18", numero=ANA), bo("2026-11-07 17:10"))
    assert "Le paso a la Dra. Rosa" in al_paciente(whatsapp)[-1] and "lunes" in almacen.contacto_por_numero(1, ANA)["pedido"]


def test_RF101_el_cliente_de_verdad_sabe_mandar_todo_lo_que_usa_el_bot():
    """Los dobles de los tests tenían «enviar_enlace» y el cliente real no: el mapa salía sin botón."""
    import inspect
    import re

    from bot import servicios
    from bot.canales import Mensajeria
    usados = set(re.findall(r'\bwhatsapp\.([a-z_]+)\(', inspect.getsource(servicios))) | set(re.findall(r'hasattr\(whatsapp, "([a-z_]+)"\)', inspect.getsource(servicios)))
    assert "enviar_enlace" in usados and not [m for m in usados if not hasattr(Mensajeria, m)]


def test_RF101_el_boton_del_mapa_va_en_whatsapp_y_el_enlace_en_messenger():
    from bot.canales import Mensajeria
    wa, fb = WhatsAppConEnlace(), WhatsAppFalso()
    m = Mensajeria(wa, fb)
    m.enviar_enlace(ANA, "📍 Top Center", "Abrir en Maps", "https://maps.app.goo.gl/x")
    m.enviar_enlace("fb:123", "📍 Top Center", "Abrir en Maps", "https://maps.app.goo.gl/x")
    assert wa.enlaces == [(ANA, "📍 Top Center", "Abrir en Maps", "https://maps.app.goo.gl/x")] and not wa.enviados
    assert fb.enviados == [("fb:123", "📍 Top Center\nhttps://maps.app.goo.gl/x")]
