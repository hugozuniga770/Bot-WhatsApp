"""v3.41: comentario, «Ya la agendé» y «Ya vino» desde «Hoy». Requisito BOT-RF-124."""
from datetime import timedelta

import pytest

from bot import agenda as A
from bot import pendientes as P
from bot import reglas
from bot.reglas import EcoDelNegocio
from test_hoy_y_solicitudes import (ANA, LUIS, PEDIDO, ZONA, app, entrar, notificador, pide_cita, servicios,  # noqa: F401
                                    WhatsAppConPlantillas)

HOY = "2026-11-07"


@pytest.fixture
def whatsapp():
    w = WhatsAppConPlantillas()
    w.enviar_botones = lambda numero, texto, botones: w.enviar_texto(numero, texto)
    return w


@pytest.fixture
def activa(almacen, empresa, ahora):
    return almacen.actualizar_empresa(empresa["id"], {"recordatorios": {"activo": True, "automatico": True}, "avisos": {"activo": True},
                                                      "agenda": {"duracion": 60, "cupos": 6, "turnos": []}}, ahora)


@pytest.fixture
def hacer(app, almacen, activa, ahora):  # noqa: F811
    web, csrf, _ = entrar(app, almacen, activa, ahora)

    def _hacer(accion, **datos):
        r = web.post(f"/negocio/hoy/{accion}", data={"csrf": csrf, **datos}, follow_redirects=True)
        return r.get_data(as_text=True) if r.status_code == 200 else r.status_code
    _hacer.web = web
    return _hacer


def citas_de(almacen, telefono):
    p = almacen.paciente_por_telefono(1, telefono)
    return almacen.citas_de_paciente(1, p["id"]) if p else []


def test_RF124_el_comentario_queda_en_la_tarjeta_y_no_cierra_el_pendiente(hacer, almacen, activa, ahora):
    t = pide_cita(almacen, ANA, "Ana", ahora)
    html = hacer("comentario", contacto=t["id"], comentario="Viaja, <b>vuelve</b> en enero", volver="/negocio/pendientes")
    assert "Viaja, &lt;b&gt;vuelve&lt;/b&gt; en enero</p>" in html
    assert almacen.contacto(1, t["id"])["notas"].startswith("Viaja") and len(P.lista(almacen, activa, ahora, ZONA)["escribir"]) == 1
    hacer("comentario", contacto=t["id"], comentario="")
    assert almacen.contacto(1, t["id"])["notas"] == ""


def test_RF124_comentar_una_cita_de_quien_nunca_escribio(hacer, almacen, ahora):
    p = almacen.crear_paciente(1, "Luis Roca", LUIS, ahora)
    c = almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": ahora, "fin": ahora + timedelta(hours=1), "estado": "confirmada"}, ahora)
    assert "Llega tarde</p>" in hacer("comentario", cita=c["id"], comentario="Llega tarde")
    assert almacen.contacto_por_numero(1, LUIS)["notas"] == "Llega tarde"


def test_RF124_ya_la_agende_deja_la_cita_confirmada_y_le_avisa(hacer, almacen, servicios, whatsapp, activa, ahora):  # noqa: F811
    t = pide_cita(almacen, ANA, "Ana Paz", ahora)
    almacen.agregar(1, ANA, "user", "quiero cita", ahora)
    assert "quedó para el" in hacer("agendar", contacto=t["id"], fecha="2026-11-10", hora="10:30", sede="Top Center")
    [c] = citas_de(almacen, ANA)
    assert (c["estado"], c["sede"], c["servicio"], c["inicio"]) == \
        ("confirmada", "Top Center", "valoración", reglas.momento_local(reglas.dia_local(ahora, ZONA) + timedelta(days=3), "10:30", ZONA))
    assert P.lista(almacen, activa, ahora, ZONA)["escribir"] == [] and P.sin_cerrar(almacen, activa, ahora) == []
    assert [x[1] for x in servicios.enviar_avisos(activa, ahora)] == ["confirmacion"] and whatsapp.enviados[-1][0] == ANA


def test_RF124_agendar_mueve_la_que_ya_tenia_y_no_la_duplica(hacer, almacen, activa, ahora):
    t = pide_cita(almacen, ANA, "Ana Paz", ahora)
    A.cita_de_pedido(almacen, activa, ANA, PEDIDO, ahora, ZONA)
    hacer("agendar", contacto=t["id"], fecha="2026-11-10", hora="10:30")
    hacer("agendar", contacto=t["id"], fecha="2026-11-12", hora="11:00")
    [c] = citas_de(almacen, ANA)
    assert c["estado"] == "confirmada" and c["inicio"].isoformat().startswith("2026-11-12T") and c["servicio"] == "incontinencia"


def test_RF124_agendar_no_acepta_una_fecha_pasada_ni_vacia(hacer, almacen, ahora):
    t = pide_cita(almacen, ANA, "Ana", ahora)
    assert "ya pasaron" in hacer("agendar", contacto=t["id"], fecha="2026-11-01", hora="10:30")
    assert "Elige el día" in hacer("agendar", contacto=t["id"], fecha="", hora="")
    assert citas_de(almacen, ANA) == [] and almacen.contacto(1, t["id"])["pedido"]


def test_RF124_ya_vino_manda_la_encuesta_una_sola_vez(hacer, almacen, servicios, whatsapp, activa, mensaje, ahora):  # noqa: F811
    t = pide_cita(almacen, ANA, "Ana Paz", ahora)
    almacen.agregar(1, ANA, "user", "quiero cita", ahora)
    assert "cómo le fue" in hacer("vino", contacto=t["id"], fecha=HOY)
    hacer("vino", contacto=t["id"], fecha=HOY)  # tocó dos veces
    [c] = citas_de(almacen, ANA)
    assert c["estado"] == "atendida" and servicios.enviar_avisos(activa, ahora) == []
    luego = ahora + timedelta(hours=1, minutes=1)
    assert [x[1] for x in servicios.enviar_avisos(activa, luego)] == ["despues"]
    assert servicios.enviar_avisos(activa, luego + timedelta(minutes=15)) == []
    servicios.atender(activa, mensaje("Sí asistí", numero=ANA), luego + timedelta(minutes=20))
    servicios.atender(activa, mensaje("5", numero=ANA), luego + timedelta(minutes=21))
    [s] = almacen.seguimientos(1)
    assert (s["asistio"], s["nota"]) == (True, 5) and almacen.cita(1, c["id"])["estado"] == "atendida"


def test_RF124_ya_vino_hace_unos_dias_tambien_y_hace_mucho_no(hacer, almacen, servicios, activa, ahora):  # noqa: F811
    a, b = pide_cita(almacen, ANA, "Ana", ahora - timedelta(days=6)), pide_cita(almacen, LUIS, "Luis", ahora - timedelta(days=13))
    for n in (ANA, LUIS):
        almacen.agregar(1, n, "user", "hola", ahora)
    assert "cómo le fue" in hacer("vino", contacto=a["id"], fecha="2026-11-02")
    hacer("vino", contacto=b["id"], fecha="2026-10-27")
    assert [(x[0], x[1]) for x in servicios.enviar_avisos(activa, ahora)] == [(citas_de(almacen, ANA)[0]["id"], "despues")]


def test_RF124_ya_vino_no_toca_la_proxima_cita(hacer, almacen, ahora):
    t = pide_cita(almacen, ANA, "Ana", ahora)
    p = almacen.crear_paciente(1, "Ana", ANA, ahora)
    prox = almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": ahora + timedelta(days=5), "fin": ahora + timedelta(days=5, hours=1),
                                  "estado": "confirmada"}, ahora)
    hacer("vino", contacto=t["id"], fecha=HOY)
    assert almacen.cita(1, prox["id"])["estado"] == "confirmada" and sorted(c["estado"] for c in citas_de(almacen, ANA)) == ["atendida", "confirmada"]


def test_RF124_marcar_atendida_en_la_ficha_no_manda_encuesta_sola(almacen, servicios, activa, ahora):  # noqa: F811
    p = almacen.crear_paciente(1, "Ana", ANA, ahora)
    antes = ahora - timedelta(hours=5)
    almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": antes, "fin": antes + timedelta(hours=1), "estado": "atendida"}, ahora)
    assert servicios.enviar_avisos(activa, ahora) == []


def test_RF124_los_que_quedaron_como_ya_le_confirme_se_pueden_resolver(hacer, almacen, activa, ahora):
    t = pide_cita(almacen, ANA, "Ana", ahora - timedelta(days=3))
    almacen.actualizar_contacto(1, t["id"], {"pedido": ""})  # como lo dejaba el botón de antes
    pide_cita(almacen, LUIS, "Luis", ahora)
    assert [i["nombre"] for i in P.sin_cerrar(almacen, activa, ahora)] == ["Ana"]
    assert "¿qué pasó?" in hacer.web.get("/negocio/pendientes").get_data(as_text=True)
    hacer("quitar", contacto=t["id"])
    assert P.sin_cerrar(almacen, activa, ahora) == []


def test_RF124_quien_espera_sale_al_resolverlo_y_vuelve_si_escribe(hacer, almacen, servicios, activa, ahora):  # noqa: F811
    servicios.registrar_eco(activa, EcoDelNegocio("e1", ANA, "text", "Hola Ana"), ahora - timedelta(minutes=30))
    t = almacen.anotar_contacto(1, ANA, ahora, fecha=ahora - timedelta(minutes=5), de="cliente")
    ver = lambda: len(P.lista(almacen, activa, ahora, ZONA)["escribir"])  # noqa: E731
    assert ver() == 1
    hacer("quitar", contacto=t["id"])
    assert ver() == 0
    almacen.anotar_contacto(1, ANA, ahora, fecha=ahora + timedelta(minutes=1), de="cliente")
    assert ver() == 1


def test_RF124_no_se_toca_lo_de_otro_negocio(hacer, almacen, ahora):
    otra = almacen.crear_empresa("Otra", "otra", ahora)
    t = almacen.anotar_contacto(otra["id"], ANA, ahora, fecha=ahora, de="cliente")
    p = almacen.crear_paciente(otra["id"], "Ana", ANA, ahora)
    c = almacen.crear_cita(otra["id"], {"paciente_id": p["id"], "inicio": ahora, "fin": ahora, "estado": "confirmada"}, ahora)
    for accion in ("comentario", "agendar", "vino", "quitar"):
        assert hacer(accion, contacto=t["id"]) == 404 and hacer(accion, cita=c["id"]) == 404 and hacer(accion) == 404


def test_RF124_cerrado_se_guarda_igual_en_los_dos_almacenes(almacen_contrato, ahora):
    a = almacen_contrato
    e = a.crear_empresa("Uno", "uno", ahora)
    t = a.anotar_contacto(e["id"], ANA, ahora, fecha=ahora, de="cliente")
    assert t["cerrado"] is None
    assert a.actualizar_contacto(e["id"], t["id"], {"cerrado": ahora})["cerrado"] == ahora


@pytest.mark.parametrize("accion, datos", [("vino", {"fecha": HOY}), ("agendar", {"fecha": "2026-11-10", "hora": "10:30"})])
def test_RF124_sin_consultorios_en_el_horario_no_se_borra_el_de_la_cita(hacer, almacen, ahora, accion, datos):
    p = almacen.crear_paciente(1, "Ana", ANA, ahora)
    c = almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": ahora - timedelta(hours=2), "fin": ahora - timedelta(hours=1), "sede": "INCOR",
                               "estado": "confirmada"}, ahora)
    hacer(accion, cita=c["id"], **datos)
    assert almacen.cita(1, c["id"])["sede"] == "INCOR"


def test_RF124_la_encuesta_no_sale_pasados_los_siete_dias_justos(almacen, servicios, activa, ahora):  # noqa: F811
    p = almacen.crear_paciente(1, "Ana", ANA, ahora)
    almacen.agregar(1, ANA, "user", "hola", ahora)
    antes = ahora - timedelta(days=7, hours=3)
    almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": antes, "fin": antes + timedelta(hours=1), "estado": "atendida",
                           "avisos": {"encuesta": True}}, ahora)
    assert servicios.enviar_avisos(activa, ahora) == []


def test_RF124_dos_citas_el_mismo_dia_se_marcan_por_separado(hacer, almacen, ahora):
    p = almacen.crear_paciente(1, "Ana", ANA, ahora)
    a, b = (almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": ahora - timedelta(hours=h), "fin": ahora - timedelta(hours=h - 1),
                                   "estado": "confirmada"}, ahora) for h in (5, 2))
    hacer("vino", cita=a["id"], fecha=HOY)
    hacer("vino", cita=b["id"], fecha=HOY)
    hacer("vino", cita=b["id"], fecha=HOY)
    assert [c["estado"] for c in citas_de(almacen, ANA)] == ["atendida", "atendida"]


def test_RF124_al_quitarlo_su_cita_por_confirmar_tampoco_sale(hacer, almacen, activa, ahora):
    t = pide_cita(almacen, ANA, "Ana Paz", ahora)
    A.cita_de_pedido(almacen, activa, ANA, PEDIDO, ahora, ZONA)
    hacer("quitar", contacto=t["id"])
    p = P.lista(almacen, activa, ahora, ZONA)
    assert p["escribir"] == [] and p["confirmar"] == []


# ------------------------------------------------------------------ v3.42: «Hoy» solo con quienes vienen, «Canceló» y «No vino» (BOT-RF-125)
def cita_en(almacen, ahora, telefono, nombre, horas, estado="confirmada"):
    p = almacen.paciente_por_telefono(1, telefono) or almacen.crear_paciente(1, nombre, telefono, ahora)
    inicio = ahora + timedelta(hours=horas)
    return almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": inicio, "fin": inicio + timedelta(hours=1), "estado": estado}, ahora)


def test_RF125_hoy_muestra_solo_a_quienes_vienen_ese_dia(hacer, almacen, ahora):
    cita_en(almacen, ahora, ANA, "Ana Hoy", 1)
    cita_en(almacen, ahora, LUIS, "Luis Luego", 48)
    pide_cita(almacen, "59170000013", "Eva Espera", ahora)
    ver = lambda ruta: hacer.web.get(ruta).get_data(as_text=True)  # noqa: E731
    html = ver("/negocio/hoy")
    assert "Ana Hoy" in html and "Luis Luego" not in html and "Eva Espera" not in html and 'aria-label="1 por resolver"' in html
    html = ver("/negocio/hoy?d=2026-11-09")
    assert "Luis Luego" in html and "Ana Hoy" not in html and "Ya vino" not in html and "Canceló" in html
    html = ver("/negocio/pendientes")
    assert "Eva Espera" in html and "Ana Hoy" not in html


def test_RF125_cancelo_libera_el_horario_y_le_avisa(hacer, almacen, servicios, activa, ahora):  # noqa: F811
    c = cita_en(almacen, ahora, ANA, "Ana", 48)
    almacen.agregar(1, ANA, "user", "hola", ahora)
    html = hacer("cancelo", cita=c["id"], volver="/negocio/hoy?d=2026-11-09")
    assert "canceló su cita" in html and "Cancelada</span>" in html and "Cambiar su cita" not in html
    assert almacen.cita(1, c["id"])["estado"] == "cancelada"
    assert [x[1] for x in servicios.enviar_avisos(activa, ahora)] == ["cancelada"]
    assert "ya estaba como" in hacer("falto", cita=c["id"])


def test_RF125_no_vino_solo_si_la_hora_ya_paso(hacer, almacen, ahora):
    luego, antes = cita_en(almacen, ahora, ANA, "Ana", 2), cita_en(almacen, ahora, LUIS, "Luis", -2)
    assert "todavía no llegó" in hacer("falto", cita=luego["id"]) and almacen.cita(1, luego["id"])["estado"] == "confirmada"
    assert "no vino a su cita" in hacer("falto", cita=antes["id"]) and almacen.cita(1, antes["id"])["estado"] == "no_asistio"


def test_RF125_cancelar_desde_pendientes_cierra_el_pedido(hacer, almacen, activa, ahora):
    t = pide_cita(almacen, ANA, "Ana Paz", ahora)
    A.cita_de_pedido(almacen, activa, ANA, PEDIDO, ahora, ZONA)
    [c] = citas_de(almacen, ANA)
    cita_en(almacen, ahora, ANA, "Ana Paz", 200)  # tiene otra más adelante: tocar dos veces no la cancela
    for _ in range(2):
        assert "<h1>Pendientes</h1>" in hacer("cancelo", contacto=t["id"], cita=c["id"], volver="/negocio/pendientes")
    assert sorted(x["estado"] for x in citas_de(almacen, ANA)) == ["cancelada", "confirmada"]
    p = P.lista(almacen, activa, ahora, ZONA)
    assert p["escribir"] == p["confirmar"] == []
    assert hacer("cancelo", contacto=t["id"]) == 404  # sin decir qué cita, no se cancela nada


def test_RF125_no_vuelve_a_una_direccion_ajena(hacer, almacen, ahora):
    t = pide_cita(almacen, ANA, "Ana", ahora)
    assert "Ana ya no sale" in hacer("quitar", contacto=t["id"], volver="https://malo.com/negocio/hoy")


# ------------------------------------------------------------------ RF-126: «Pendientes» para llamar
@pytest.mark.parametrize("texto, pide", [
    ("¿Me puede llamar la doctora?", True), ("Llámeme por favor", True), ("Que me llame cuando pueda", True), ("Quisiera hablar con la doctora", True),
    ("Prefiero una llamada", True), ("Me llamo Ana", False), ("Me llama la atención el láser", False), ("No me llamen, escríbanme", False),
    ("¿Cuánto cuesta?", False), ("", False)])
def test_RF126_reconoce_a_quien_pide_que_le_llamen(texto, pide):
    assert P.pide_llamada(texto) is pide


@pytest.mark.parametrize("texto, quiere", [("Quiero una cita", True), ("Me gustaría ir", True), ("¿Puedo ir?", True), ("quiero agendar", True),
                                           ("No puedo ir", False), ("Quiero cancelar mi cita", False), ("¿Dónde queda?", False)])
def test_RF126_reconoce_a_quien_quiere_venir(texto, quiere):
    assert P.quiere_venir(texto) is quiere


def ver(hacer, ruta="/negocio/pendientes"):
    return hacer.web.get(ruta).get_data(as_text=True)


def test_RF126_quien_pide_que_le_llamen_sigue_ahi_aunque_el_bot_le_conteste(hacer, almacen, servicios, activa, mensaje, ahora):  # noqa: F811
    m = mensaje("¿Me puede llamar la doctora?")
    servicios.atender(activa, m, ahora)
    [i] = P.lista(almacen, activa, ahora + timedelta(days=2), ZONA)["escribir"]
    assert (i["numero"], i["escrito"], i["desde"]) == (m.numero, False, ahora) and m.numero not in almacen.pausas_activas(1, ahora)
    html = ver(hacer)
    assert "Urgente: llámales" in html and "Pidió que le llames. Dijo: «¿Me puede llamar la doctora?»" in html
    assert html.index(f'"boton principal" href="tel:+{m.numero}"') < html.index(f"https://wa.me/{m.numero}")
    hacer("agendar", contacto=i["id"], fecha="2026-11-10", hora="10:30", volver="/negocio/pendientes")
    t = almacen.contacto(1, i["id"])
    assert (t["llamar"], t["llamar_por"]) == (None, "") and P.lista(almacen, activa, ahora, ZONA)["escribir"] == []
    assert citas_de(almacen, m.numero)[0]["estado"] == "confirmada"


def test_RF126_quien_quiere_venir_y_no_dijo_dia(hacer, almacen, activa, ahora):
    def escribe(numero, texto, hace=3, de="bot"):
        almacen.anotar_contacto(1, numero, ahora, fecha=ahora - timedelta(hours=hace), de=de, lineas_despues=[("cliente", texto), (de, "Claro")])
    escribe(ANA, "Hola, quiero una cita")
    escribe(LUIS, "Quiero una cita", hace=0)                    # todavía conversa con el bot
    escribe("59170000021", "¿Cuánto cuesta?")
    escribe("59170000022", "Quiero una cita", de="negocio")     # ya le contestó ella
    escribe("59170000023", "Quiero una cita")
    cita_en(almacen, ahora, "59170000023", "Con Cita", 48)
    [i] = P.sin_dia(almacen, activa, ahora, set())
    assert i["numero"] == ANA and "quiero una cita" in i["motivo"]
    html = ver(hacer)
    assert "Pendientes: falta acordar el día" in html and "no quedó en ningún día" in html
    hacer("quitar", contacto=i["id"])
    assert P.sin_dia(almacen, activa, ahora, set()) == []
    almacen.anotar_contacto(1, ANA, ahora, fecha=ahora + timedelta(minutes=5), de="cliente", lineas_despues=[("cliente", "Gracias")])
    assert P.sin_dia(almacen, activa, ahora + timedelta(hours=3), {LUIS}) == []


def test_RF126_un_dia_puesto_por_el_bot_no_sale_en_hoy(hacer, almacen, activa, ahora):
    t = pide_cita(almacen, ANA, "Ana Paz", ahora)
    cita = A.cita_de_pedido(almacen, activa, ANA, {**PEDIDO, "preferencia": "cuando se pueda", "fecha": "", "hora": ""}, ahora, ZONA)
    assert A.sin_dia(cita) and P.lista(almacen, activa, ahora, ZONA)["citas"] == []
    assert "Ana Paz" not in ver(hacer, "/negocio/hoy") and "no dijo qué día" in ver(hacer)
    hacer("agendar", contacto=t["id"], fecha=HOY, hora="23:00")
    assert not A.sin_dia(almacen.cita(1, cita["id"])) and almacen.cita(1, cita["id"])["paciente_nombre"] in ver(hacer, "/negocio/hoy")


def test_RF126_un_dia_dicho_sin_hora_si_sale_ese_dia(almacen, activa, ahora):
    cita = A.cita_de_pedido(almacen, activa, ANA, {**PEDIDO, "preferencia": "el martes", "fecha": "2026-11-10", "hora": ""}, ahora, ZONA)
    assert cita["avisos"]["hora_del_paciente"] is False and not A.sin_dia(cita)


def test_RF126_la_marca_se_guarda_en_los_dos_almacenes(almacen_contrato, ahora):
    al = almacen_contrato
    eid = al.crear_empresa("Prueba", "prueba-llamar", ahora)["id"]
    t = al.anotar_contacto(eid, ANA, ahora, fecha=ahora, de="cliente")
    assert (t["llamar"], t["llamar_por"]) == (None, "")
    al.actualizar_contacto(eid, t["id"], {"llamar": ahora, "llamar_por": "Pidió que le llames."})
    t = al.contacto(eid, t["id"])
    assert (t["llamar"], t["llamar_por"]) == (ahora, "Pidió que le llames.")


def test_RF125_cada_recordatorio_abre_la_pantalla_que_corresponde(ahora):
    hoy = reglas.dia_local(ahora, ZONA)
    assert P.enlace_de("Mañana tienes 2 citas", hoy) == "/negocio/hoy?d=2026-11-08"
    assert P.enlace_de("Ana espera tu respuesta", hoy) == P.ENLACE_PENDIENTES and P.enlace_de("Hoy tienes 1 cita", hoy) == P.ENLACE


def test_RF125_no_mezcla_la_cita_de_una_persona_con_otra(hacer, almacen, ahora):
    t, c = pide_cita(almacen, ANA, "Ana", ahora), cita_en(almacen, ahora, LUIS, "Luis", 48)
    assert hacer("cancelo", contacto=t["id"], cita=c["id"]) == 404 and almacen.cita(1, c["id"])["estado"] == "confirmada"


def test_RF125_el_contador_no_incluye_a_quien_ya_le_escribio(hacer, almacen, ahora):
    """v3.53: está «En comunicación», ya no pendiente."""
    pide_cita(almacen, ANA, "Ana", ahora, de="negocio")
    assert "por resolver" not in ver(hacer, "/negocio/hoy") and "En comunicación" in ver(hacer)
    almacen.anotar_contacto(1, ANA, ahora, fecha=ahora, de="cliente")
    assert 'aria-label="1 por resolver"' in ver(hacer, "/negocio/hoy") and "En comunicación" not in ver(hacer)
