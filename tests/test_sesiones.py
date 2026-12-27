"""v3.29: después de cada cita la dueña cuenta sesiones y cobro, el bot invita cuando toca y manda las cuentas.
Requisitos BOT-RF-107 a 109."""
import json
from datetime import timedelta

import pytest

from bot import sesiones as N
from bot.servicios import SESIONES
from bot.whatsapp import Envio
from conftest import DUENO
from test_avisos import WhatsAppAvisos
from test_encuesta_y_vistas import ANA, LUIS, a_la_duena, al_paciente, auto, bo, cita  # noqa: F401
from test_hoy_y_solicitudes import entrar

ZONA = "America/La_Paz"


@pytest.fixture
def whatsapp():
    return WhatsAppAvisos()


@pytest.fixture
def con_sesiones(almacen, auto, ahora):  # noqa: F811
    return almacen.actualizar_empresa(1, {"recordatorios": {**auto["recordatorios"], "sesiones": True}}, ahora)


def vino(almacen, cuando, nota=5, **otros):
    c = cita(almacen, cuando, **otros)
    almacen.actualizar_cita(1, c["id"], {"estado": "atendida"}, cuando + timedelta(hours=2))
    s = almacen.crear_seguimiento(1, c["paciente_id"], c["id"], "asistio", cuando + timedelta(hours=1))
    almacen.actualizar_seguimiento(1, s["id"], {"asistio": True, "nota": nota, "paso": "fin"}, cuando + timedelta(hours=2))
    return c


def dice(*pacientes, responde=True):
    return json.dumps({"responde": responde, "pacientes": list(pacientes)})


def seguimiento(almacen, c):
    return next(s for s in almacen.seguimientos(1) if s["cita_id"] == c["id"])


# ------------------------------------------------------------------ RF-107: la pregunta y la respuesta
def test_RF107_pregunta_una_vez_por_los_que_vinieron_y_anota_lo_que_contesta(almacen, servicios, whatsapp, asistente, con_sesiones, mensaje):
    a, b = vino(almacen, bo("2026-11-07 15:00")), vino(almacen, bo("2026-11-07 15:00"), nombre="Luis Rojas", telefono=LUIS, sede="Incor")
    servicios.enviar_recordatorios(con_sesiones, bo("2026-11-07 17:30"))
    servicios.enviar_recordatorios(almacen.empresa(1), bo("2026-11-07 17:45"))
    [texto] = a_la_duena(whatsapp)
    assert "Ana Paz (15:00, Top Center): puso 5 de 5" in texto and "Luis Rojas (15:00, Incor)" in texto and "cuánto cobraste" in texto
    asistente.respuestas = [dice({"n": 1, "sesiones": 5, "cada_dias": 7, "cobrado": 250, "debe": 100, "pago": "qr", "nota": None})]
    assert servicios.atender(almacen.empresa(1), mensaje("ana 5 más cada semana, 250 qr y me debe 100", numero=DUENO), bo("2026-11-07 18:00")) == SESIONES
    s, c = seguimiento(almacen, a), almacen.cita(1, a["id"])
    assert (s["faltan"], s["cada_dias"], s["saldo"], c["cobrado"], c["metodo_pago"]) == (5, 7, 100, 250, "qr")
    eco = a_la_duena(whatsapp)[-1]
    assert "Ana Paz: le faltan 5 sesiones, cada semana; cobraste Bs 250 (QR); te debe Bs 100." in eco and "¿Y Luis Rojas?" in eco
    assert almacen.cita(1, b["id"])["cobrado"] is None
    asistente.respuestas = [dice({"n": 1, "cobrado": 300}, {"n": 2, "sesiones": 0, "cobrado": 1500})]  # corrige y completa
    servicios.atender(almacen.empresa(1), mensaje("ana eran 300. luis nada más, 1500", numero=DUENO), bo("2026-11-07 18:05"))
    assert almacen.cita(1, a["id"])["cobrado"] == 300 and almacen.cita(1, a["id"])["metodo_pago"] == "qr" and seguimiento(almacen, a)["faltan"] == 5
    eco = a_la_duena(whatsapp)[-1]
    assert "Luis Rojas: ya no le faltan sesiones; cobraste Bs 1.500." in eco and "¿Y " not in eco


def test_RF107_espera_a_que_termine_la_encuesta_y_no_molesta_de_madrugada(almacen, con_sesiones):
    c = vino(almacen, bo("2026-11-07 15:00"))
    s = seguimiento(almacen, c)
    almacen.actualizar_seguimiento(1, s["id"], {"paso": "nota"}, bo("2026-11-07 17:00"))
    assert not N.por_preguntar(almacen, con_sesiones, bo("2026-11-07 17:10"), ZONA)
    assert N.por_preguntar(almacen, con_sesiones, bo("2026-11-07 17:25"), ZONA)
    assert not N.por_preguntar(almacen, con_sesiones, bo("2026-11-07 23:00"), ZONA) and N.por_preguntar(almacen, con_sesiones, bo("2026-11-08 08:05"), ZONA)
    assert not N.por_preguntar(almacen, con_sesiones, bo("2026-11-09 08:05"), ZONA)


def test_RF107_un_mensaje_de_otra_cosa_sigue_su_camino_y_apagado_no_hace_nada(almacen, servicios, whatsapp, asistente, con_sesiones, mensaje):
    c = vino(almacen, bo("2026-11-07 15:00"))
    servicios.enviar_recordatorios(con_sesiones, bo("2026-11-07 17:30"))
    asistente.respuestas = [dice(responde=False), "Hola"]
    assert servicios.atender(almacen.empresa(1), mensaje("¿a qué hora abren los 3?", numero=DUENO), bo("2026-11-07 18:00")) != SESIONES
    asistente.respuestas = ["no es un json"]
    assert servicios.atender(almacen.empresa(1), mensaje("250", numero=DUENO), bo("2026-11-07 18:01")) == SESIONES
    assert "¿Me lo escribes así?" in a_la_duena(whatsapp)[-1] and seguimiento(almacen, c)["faltan"] is None
    assert servicios.atender(almacen.empresa(1), mensaje("250", numero=ANA), bo("2026-11-07 18:02")) != SESIONES  # solo ella
    apagada = almacen.actualizar_empresa(1, {"recordatorios": {"activo": True, "automatico": True}}, bo("2026-11-07 18:03"))
    vino(almacen, bo("2026-11-07 16:00"), nombre="Luis Rojas", telefono=LUIS)
    assert not N.por_preguntar(almacen, apagada, bo("2026-11-07 19:00"), ZONA)


@pytest.mark.parametrize("respuesta, esperado", [
    (dice({"n": 1, "sesiones": 5, "cobrado": "250"}), [{"n": 1, "faltan": 5}]), (dice({"n": 3, "sesiones": 5}), []), (dice({"n": 1, "sesiones": -2}), []),
    (dice({"n": 1, "cobrado": 1e9}), []), (dice({"n": 1, "sesiones": 2.5}), []), (dice({"n": 1, "pago": "cripto", "cobrado": 80}), [{"n": 1, "cobrado": 80.0}]),
    (dice({"n": 1, "sesiones": 1}, {"n": 1, "sesiones": 9}), [{"n": 1, "faltan": 1}]), ("[]", []), (dice(responde=False), None)])
def test_RF107_solo_se_guardan_datos_validos(respuesta, esperado):
    assert N.leer(respuesta, 2) == esperado


def test_RF107_la_siguiente_cita_descuenta_una_sesion_del_plan(almacen, servicios, whatsapp, con_sesiones):
    a = vino(almacen, bo("2026-10-31 15:00"))
    almacen.actualizar_seguimiento(1, seguimiento(almacen, a)["id"], {"faltan": 5, "cada_dias": 7, "preguntado": bo("2026-10-31 18:00")}, bo("2026-10-31 18:00"))
    b = vino(almacen, bo("2026-11-07 15:00"))
    servicios.enviar_recordatorios(con_sesiones, bo("2026-11-07 17:30"))
    s = seguimiento(almacen, b)
    assert (s["faltan"], s["cada_dias"]) == (4, 7) and "Le quedan 4 sesiones." in a_la_duena(whatsapp)[0]


# ------------------------------------------------------------------ RF-108: ya le toca
def test_RF108_invita_cuando_toca_una_sola_vez_y_el_dia_que_diga_queda_anotado(almacen, servicios, whatsapp, con_sesiones, mensaje):
    c = vino(almacen, bo("2026-11-07 15:00"))
    almacen.actualizar_seguimiento(1, seguimiento(almacen, c)["id"], {"faltan": 5, "cada_dias": 7, "preguntado": bo("2026-11-07 18:00")}, bo("2026-11-07 18:00"))
    servicios.enviar_recordatorios(con_sesiones, bo("2026-11-11 11:00"))
    assert not whatsapp.plantillas_enviadas
    servicios.enviar_recordatorios(con_sesiones, bo("2026-11-12 11:00"))  # dos días antes
    servicios.enviar_recordatorios(con_sesiones, bo("2026-11-13 11:00"))
    [(numero, plantilla, _, params)] = [p for p in whatsapp.plantillas_enviadas if p[0] == ANA]
    assert plantilla == "toca_tu_sesion" and params[0] == "Ana" and "Top Center" in params[1]
    servicios.atender(almacen.empresa(1), mensaje("el viernes a las 18", numero=ANA), bo("2026-11-12 11:10"))
    assert "prefieres «el viernes a las 18»" in al_paciente(whatsapp)[-1]


@pytest.mark.parametrize("cambio", ["cita", "baja", "sin_plan", "terminado"])
def test_RF108_no_invita_a_quien_no_corresponde(almacen, servicios, whatsapp, con_sesiones, cambio):
    c = vino(almacen, bo("2026-11-07 15:00"))
    plan = {"sin_plan": {"faltan": 5}, "terminado": {"faltan": 0}}.get(cambio, {"faltan": 5, "cada_dias": 7})
    almacen.actualizar_seguimiento(1, seguimiento(almacen, c)["id"], {**plan, "preguntado": bo("2026-11-07 18:00")}, bo("2026-11-07 18:00"))
    if cambio == "cita":
        cita(almacen, bo("2026-11-20 15:00"))
    if cambio == "baja":
        almacen.actualizar_paciente(1, c["paciente_id"], {"sin_recordatorios": True})
    servicios.enviar_recordatorios(con_sesiones, bo("2026-11-13 11:00"))
    assert not [p for p in whatsapp.plantillas_enviadas if p[1] == "toca_tu_sesion"] and not al_paciente(whatsapp)


# ------------------------------------------------------------------ RF-109: las cuentas
def test_RF109_de_noche_manda_las_cuentas_por_consultorio_una_vez(almacen, servicios, whatsapp, con_sesiones):
    for hora, monto, sede, tel, nombre in (("10:30", 200, "Incor", LUIS, "Luis Rojas"), ("18:30", 1250.5, "Top Center", ANA, "Ana Paz"),
                                           ("19:00", None, "Top Center", "59170000013", "Eva Sol")):
        c = vino(almacen, bo(f"2026-11-07 {hora}"), nombre=nombre, telefono=tel, sede=sede)
        almacen.actualizar_cita(1, c["id"], {"cobrado": monto}, bo("2026-11-07 20:00"))
        almacen.actualizar_seguimiento(1, seguimiento(almacen, c)["id"], {"preguntado": bo("2026-11-07 21:00"), "saldo": 100 if tel == ANA else None}, bo("2026-11-07 21:00"))
    cita(almacen, bo("2026-11-07 20:00"), nombre="Paz Gil", telefono="59170000014", estado="no_asistio")
    servicios.enviar_recordatorios(con_sesiones, bo("2026-11-07 22:20"))
    servicios.enviar_recordatorios(almacen.empresa(1), bo("2026-11-07 22:35"))
    [texto] = [t for t in a_la_duena(whatsapp) if t.startswith("🌙")]
    assert texto.split("\n") == ["🌙 Hoy: vinieron 3 pacientes.", "No vino: Paz Gil.", "Entró Bs 1.450,50: Top Center Bs 1.250,50, Incor Bs 200.",
                                 "Falta anotar cuánto cobraste a Eva Sol.", "Te debe: Ana Paz Bs 100."]
    servicios.enviar_recordatorios(almacen.empresa(1), bo("2026-11-08 18:10"))  # domingo
    assert "📊 Esta semana: vinieron 3 pacientes." in a_la_duena(whatsapp)[-1]


def test_RF109_un_dia_sin_citas_no_manda_nada(almacen, con_sesiones):
    assert N.resumenes(almacen, almacen.empresa(1), bo("2026-11-08 22:20"), ZONA) == []


def test_RF107_la_ficha_muestra_el_plan_y_el_asistente_no_ve_la_deuda(app, almacen, con_sesiones, ahora):
    c = vino(almacen, bo("2026-11-07 15:00"))
    almacen.actualizar_seguimiento(1, seguimiento(almacen, c)["id"], {"faltan": 1, "cada_dias": 15, "saldo": 100}, ahora)
    web, _, _ = entrar(app, almacen, con_sesiones, ahora)
    html = web.get(f"/negocio/pacientes/{c['paciente_id']}").get_data(as_text=True)
    assert "Le falta 1 sesión, cada 15 días; te debe Bs 100" in html
    assert N.texto_plan(seguimiento(almacen, c), con_dinero=False) == "le falta 1 sesión, cada 15 días"


def test_RF107_el_plan_se_guarda_igual_en_memoria_y_en_postgres(almacen_contrato, ahora):
    al = almacen_contrato
    e = al.crear_empresa("Demo", "demo-sesiones", ahora, {})
    p = al.crear_paciente(e["id"], "Ana Paz", ANA, ahora)
    c = al.crear_cita(e["id"], {"paciente_id": p["id"], "inicio": ahora, "fin": ahora + timedelta(minutes=30), "estado": "atendida"}, ahora)
    s = al.crear_seguimiento(e["id"], p["id"], c["id"], "fin", ahora)
    assert (s["faltan"], s["saldo"], s["indicacion"], s["preguntado"], s["avisado"]) == (None, None, "", None, None)
    plan = {"faltan": 5, "cada_dias": 7, "saldo": 100.5, "indicacion": "sin maquillaje", "preguntado": ahora, "avisado": ahora}
    al.actualizar_seguimiento(e["id"], s["id"], plan, ahora)
    [s] = al.seguimientos(e["id"])
    assert {k: s[k] for k in plan} == plan and isinstance(s["saldo"], float)


def test_RF107_si_whatsapp_no_acepta_la_pregunta_se_prueba_de_nuevo_a_la_hora(almacen, servicios, con_sesiones, whatsapp, monkeypatch):
    vino(almacen, bo("2026-11-07 15:00"))
    preguntas = lambda: [t for n, t in whatsapp.enviados if n == DUENO and "sesiones" in t]  # noqa: E731
    with monkeypatch.context() as m:
        m.setattr(whatsapp, "enviar_texto", lambda *a: Envio(False, 131042, "pago"))
        servicios.enviar_recordatorios(con_sesiones, bo("2026-11-07 17:30"))
    assert not almacen.empresa(1).get("pregunta_sesiones")
    servicios.enviar_recordatorios(almacen.empresa(1), bo("2026-11-07 17:45"))
    assert not preguntas()
    servicios.enviar_recordatorios(almacen.empresa(1), bo("2026-11-07 18:31"))
    servicios.enviar_recordatorios(almacen.empresa(1), bo("2026-11-07 18:46"))
    assert len(preguntas()) == 1 and almacen.empresa(1)["pregunta_sesiones"]["citas"]


def test_RF107_si_borraron_al_paciente_la_respuesta_no_falla(almacen, servicios, con_sesiones, mensaje):
    c = vino(almacen, bo("2026-11-07 15:00"))
    servicios.enviar_recordatorios(con_sesiones, bo("2026-11-07 17:30"))
    almacen.borrar_paciente(1, c["paciente_id"])
    texto = mensaje("Ana 5 más, cada semana, 250", numero=DUENO)
    assert servicios.atender(almacen.empresa(1), texto, bo("2026-11-07 18:00")) != SESIONES and almacen.empresa(1)["pregunta_sesiones"] == {}


def test_RF107_con_muchos_pacientes_no_se_pierde_ninguno_de_los_que_faltan(almacen, servicios, con_sesiones):
    citas = [vino(almacen, bo("2026-11-07 15:00"), nombre=f"Paciente{i} Uno", telefono=f"5917100{i:04d}")["id"] for i in range(N.MAXIMO + 1)]
    servicios.enviar_recordatorios(con_sesiones, bo("2026-11-07 17:30"))
    servicios.enviar_recordatorios(almacen.empresa(1), bo("2026-11-07 17:45"))
    assert almacen.empresa(1)["pregunta_sesiones"]["citas"] == citas[:N.MAXIMO]
    pregunta = almacen.empresa(1)["pregunta_sesiones"]
    almacen.actualizar_empresa(1, {"pregunta_sesiones": {**pregunta, "listas": [citas[3]]}}, bo("2026-11-07 17:50"))
    servicios.enviar_recordatorios(almacen.empresa(1), bo("2026-11-07 18:00"))  # contestó por uno: entra el que esperaba
    quedan = almacen.empresa(1)["pregunta_sesiones"]["citas"]
    assert citas[-1] in quedan and {*citas} - {*quedan} == {citas[3]}


@pytest.mark.parametrize("texto", ["Ana por transferencia", "fue transf", "con tarjeta"])
def test_RF107_corregir_solo_la_forma_de_pago_tambien_es_una_respuesta(texto):
    assert N.parece_respuesta(texto)


def test_RF108_una_sesion_cada_dia_se_invita_al_dia_siguiente(almacen, con_sesiones):
    c = vino(almacen, bo("2026-11-07 15:00"))
    almacen.actualizar_seguimiento(1, seguimiento(almacen, c)["id"], {"faltan": 3, "cada_dias": 1}, bo("2026-11-07 18:00"))
    assert not N.les_toca(almacen, con_sesiones, bo("2026-11-07 18:30"), ZONA) and N.les_toca(almacen, con_sesiones, bo("2026-11-08 10:15"), ZONA)


def test_RF108_los_planes_son_la_ultima_visita_de_cada_paciente(almacen_contrato, ahora):
    a = almacen_contrato
    e = a.crear_empresa("Uno", "uno", ahora, {"verify_token": "v"})["id"]
    def visita(p, dias, **plan):
        c = a.crear_cita(e, {"paciente_id": p, "inicio": ahora - timedelta(days=dias), "fin": ahora - timedelta(days=dias), "estado": "atendida"}, ahora)
        s = a.crear_seguimiento(e, p, c["id"], "fin", ahora)
        return a.actualizar_seguimiento(e, s["id"], {"asistio": True, **plan}, ahora)["id"]
    ana, luis, eva = (a.crear_paciente(e, n, "", ahora)["id"] for n in ("Ana", "Luis", "Eva"))
    visita(ana, 40, faltan=5, cada_dias=30)
    visita(luis, 20, faltan=2, cada_dias=7)
    visita(luis, 3, faltan=0)
    visita(eva, 9, faltan=2, cada_dias=7, avisado=ahora)
    visita(ana, 50, faltan=6, cada_dias=30)
    [plan] = a.planes(e)
    assert plan["paciente_nombre"] == "Ana" and plan["faltan"] == 5


def test_RF109_si_whatsapp_no_acepta_las_cuentas_se_prueban_de_nuevo(almacen, servicios, con_sesiones, whatsapp, monkeypatch):
    c = vino(almacen, bo("2026-11-07 15:00"))
    almacen.actualizar_seguimiento(1, seguimiento(almacen, c)["id"], {"preguntado": bo("2026-11-07 17:30")}, bo("2026-11-07 17:30"))
    with monkeypatch.context() as m:
        m.setattr(whatsapp, "enviar_texto", lambda *a: Envio(False, 131042, "pago"))
        servicios.enviar_recordatorios(con_sesiones, bo("2026-11-07 22:20"))
    for hora in ("22:35", "22:50"):
        servicios.enviar_recordatorios(almacen.empresa(1), bo(f"2026-11-07 {hora}"))
    assert sum(t.startswith("🌙 Hoy") for t in a_la_duena(whatsapp)) == 1


def test_RF107_dos_visitas_juntas_descuentan_dos_sesiones(almacen, servicios, con_sesiones, whatsapp):
    primera, ayer, hoy = (vino(almacen, bo(f"2026-11-0{d} 15:00")) for d in (5, 6, 7))
    almacen.actualizar_seguimiento(1, seguimiento(almacen, primera)["id"], {"faltan": 5, "cada_dias": 1, "preguntado": bo("2026-11-05 18:00")}, bo("2026-11-05 18:00"))
    servicios.enviar_recordatorios(con_sesiones, bo("2026-11-07 17:30"))
    assert [seguimiento(almacen, c)["faltan"] for c in (ayer, hoy)] == [4, 3]
    assert "Ana Paz (06/11 15:00" in a_la_duena(whatsapp)[-1] and "Ana Paz (07/11 15:00" in a_la_duena(whatsapp)[-1]


def test_RF107_si_no_nombra_a_nadie_se_sabe_por_quien_se_pregunto(almacen, servicios, asistente, con_sesiones, mensaje):
    vino(almacen, bo("2026-11-07 13:00"))
    servicios.enviar_recordatorios(con_sesiones, bo("2026-11-07 15:30"))
    luis = vino(almacen, bo("2026-11-07 15:00"), nombre="Luis Rojas", telefono=LUIS)
    servicios.enviar_recordatorios(almacen.empresa(1), bo("2026-11-07 17:30"))
    asistente.respuestas = [dice({"n": 2, "sesiones": 5, "cada_dias": 7, "cobrado": 250})]
    servicios.atender(almacen.empresa(1), mensaje("5 más, cada semana, 250", numero=DUENO), bo("2026-11-07 18:00"))
    assert "(hoy es 07/11):\n1. Ana Paz, 07/11 13:00\n2. Luis Rojas, 07/11 15:00 (última pregunta)\n" in asistente.historiales[-1][-1]["content"] and almacen.cita(1, luis["id"])["cobrado"] == 250
