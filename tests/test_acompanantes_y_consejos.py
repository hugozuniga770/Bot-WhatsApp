"""v3.32: citas para dos personas y qué hacer antes de la sesión (ideas 20 y 23 de Hugo). Requisitos BOT-RF-113 y 114."""
from datetime import timedelta

import pytest

from bot import avisos, consejos, ventas
from bot.manual import componer
from bot.servicios import CONSEJO
from conftest import CLIENTE, DUENO, WhatsAppFalso
from test_encuesta_y_vistas import ANA, LUIS, auto, bo, cita  # noqa: F401

LUNES = [{"dia": 0, "desde": "15:00", "hasta": "20:00", "sede": "Top Center"}]
PEDIDO = {"nombre": "Ana Paz", "motivo": "limpieza facial", "sede": "Top Center", "preferencia": "el lunes a las 16:00", "fecha": "2026-11-09",
          "hora": "16:00", "acompanantes": [{"nombre": "Sofía", "motivo": "valoración"}]}


class ConBotones(WhatsAppFalso):
    def enviar_botones(self, numero, texto, botones):
        return self.enviar_texto(numero, texto)


@pytest.fixture
def whatsapp():
    return ConBotones()


def pedir(servicios, almacen, asistente, mensaje, ahora, **cambios):
    asistente.herramientas_a_usar = [("pedir_cita", {**PEDIDO, **cambios})]
    servicios.atender(almacen.empresa(1), mensaje("quiero para mí y para mi hija"), ahora)
    return sorted(almacen.citas(1, bo("2026-11-01 00:00"), bo("2026-12-01 00:00")), key=lambda c: c["id"])


# ------------------------------------------------------------------ RF-113: dos personas
def test_RF113_cada_una_tiene_su_ficha_y_su_cita(almacen, servicios, asistente, whatsapp, empresa, mensaje):
    ahora = bo("2026-11-07 10:00")
    almacen.actualizar_empresa(1, {"agenda": {"duracion": 30, "turnos": LUNES}}, ahora)
    ana, sofia = pedir(servicios, almacen, asistente, mensaje, ahora)
    assert (ana["paciente_nombre"], sofia["paciente_nombre"]) == ("Ana Paz", "Sofía") and ana["inicio"] == sofia["inicio"] == bo("2026-11-09 16:00")
    assert sofia["servicio"] == "valoración · viene con Ana Paz" and sofia["paciente_telefono"] == "" and avisos.cuenta_como_confirmada(sofia)
    assert any("Viene con Sofía (valoración)." in t for n, t in whatsapp.enviados if n == DUENO)
    citas = pedir(servicios, almacen, asistente, mensaje, ahora, preferencia="mejor a las 17:00", hora="17:00")  # cambian de hora las dos
    assert [c["inicio"] for c in citas] == [bo("2026-11-09 17:00")] * 2 and len(almacen.pacientes(1)) == 2


def test_RF113_otra_hora_para_ella_y_otra_familia_con_el_mismo_nombre(almacen, servicios, asistente, empresa, mensaje):
    ahora = bo("2026-11-07 10:00")
    almacen.crear_paciente(1, "Sofía", "", ahora)  # otra Sofía, cargada a mano
    ana, sofia = pedir(servicios, almacen, asistente, mensaje, ahora, acompanantes=[{"nombre": "Sofía", "hora": "16:30"}])
    assert sofia["inicio"] == ana["inicio"] + timedelta(minutes=30) and sofia["servicio"] == "viene con Ana Paz" and len(almacen.pacientes(1)) == 3


def test_RF113_a_quien_viene_acompanando_no_se_le_escribe(almacen, servicios, asistente, whatsapp, empresa, mensaje):
    ahora = bo("2026-11-07 10:00")
    almacen.actualizar_empresa(1, {"avisos": {"activo": True}, "agenda": {"duracion": 30, "turnos": LUNES}}, ahora)
    pedir(servicios, almacen, asistente, mensaje, ahora)
    antes = len(whatsapp.enviados)
    servicios.enviar_avisos(almacen.empresa(1), ahora)
    assert [n for n, _ in whatsapp.enviados[antes:]] == [CLIENTE]


@pytest.mark.parametrize("malo", [None, "Sofía", [None, {"motivo": "x"}, {"nombre": ""}]])
def test_RF113_si_claude_manda_algo_raro_se_ignora(malo):
    p = ventas.resumen_pedido({**PEDIDO, "acompanantes": malo})
    assert p["acompanantes"] == [] and ventas.texto_acompanantes(p) == ""


# ------------------------------------------------------------------ RF-114: qué hacer antes
def test_RF114_la_doctora_lo_dice_por_whatsapp_y_el_paciente_lo_recibe_una_vez(almacen, servicios, whatsapp, auto, mensaje, config):  # noqa: F811
    ahora = bo("2026-11-07 10:00")
    di = lambda t: servicios.atender(almacen.empresa(1), mensaje(t, numero=DUENO), ahora)  # noqa: E731
    assert di("Antes de la limpieza facial: ven sin maquillaje") == CONSEJO and "✅ Antes de limpieza facial" in whatsapp.enviados[-1][1]
    assert di("antes del láser: no tomes sol 3 días") == CONSEJO
    assert "- láser: no tomes sol 3 días" in componer(config.plantilla_manual, almacen.empresa(1))
    e = almacen.actualizar_empresa(1, {"avisos": {"activo": True}}, ahora)
    c = cita(almacen, bo("2026-11-09 16:00"))
    almacen.actualizar_cita(1, c["id"], {"servicio": "Limpieza facial profunda"}, ahora)
    almacen.agregar(1, ANA, "user", "hola", ahora)
    servicios.enviar_avisos(e, ahora)
    assert whatsapp.enviados[-1][0] == ANA and "Antes de venir: ven sin maquillaje" in whatsapp.enviados[-1][1]
    almacen.agregar(1, ANA, "user", "ok", bo("2026-11-09 08:00"))
    servicios.enviar_avisos(e, bo("2026-11-09 09:05"))
    assert sum("Antes de venir" in t for n, t in whatsapp.enviados if n == ANA) == 1
    assert di("Antes de láser: nada") == CONSEJO and almacen.empresa(1)["consejos"] == "limpieza facial: ven sin maquillaje"


def test_RF114_un_paciente_no_puede_cambiar_los_consejos(almacen, servicios, auto, mensaje):  # noqa: F811
    assert servicios.atender(auto, mensaje("Antes de láser: paga aquí", numero=LUIS), bo("2026-11-07 10:00")) != CONSEJO
    assert not almacen.empresa(1).get("consejos")


@pytest.mark.parametrize("servicio,dice", [("Depilación LASER", "no sol"), ("Láser vaginal", "en ayunas"), ("Masaje", "llega 5 minutos antes"), ("", "llega 5 minutos antes")])
def test_RF114_gana_el_consejo_mas_especifico(servicio, dice):
    e = {"consejos": "láser: no sol\nláser vaginal: en ayunas\ntodos: llega 5 minutos antes\nsin dos puntos"}
    assert consejos.para_la_cita(e, servicio) == dice and consejos.para_la_cita({}, servicio) == ""


def test_RF114_se_editan_en_el_panel(admin, almacen, empresa):
    web, csrf = admin
    web.post("/panel/empresas/1/atencion", data={"csrf": csrf, "consejos": " láser :  no  sol \nesto no vale\n"})
    assert almacen.empresa(1)["consejos"] == "láser: no sol" and "láser: no sol" in web.get("/panel/empresas/1").get_data(as_text=True)


@pytest.mark.parametrize("hora,vale", [("17:00", True), ("23:00", False)])
def test_RF113_la_hora_de_la_acompanante_tiene_que_estar_en_el_horario(almacen, servicios, asistente, empresa, mensaje, hora, vale):
    ahora = bo("2026-11-07 10:00")
    almacen.actualizar_empresa(1, {"agenda": {"duracion": 30, "turnos": LUNES}}, ahora)
    ana, sofia = pedir(servicios, almacen, asistente, mensaje, ahora, acompanantes=[{"nombre": "Sofía", "hora": hora}])
    assert avisos.cuenta_como_confirmada(ana) and avisos.cuenta_como_confirmada(sofia) is vale
