"""v3.27: encuesta después de la cita, historial y notas, todo por WhatsApp a la dueña, mensajes cortos y pestañas por negocio.
Requisitos BOT-RF-96 a 100."""
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from bot import avisos as V
from bot import encuesta as Q
from bot import pendientes as P
from bot import vistas as W
from bot.manual import ESTILO_CORTO, componer
from bot.reglas import EcoDelNegocio
from bot.servicios import ASISTENCIA, ENCUESTA, RESPONDIDO
from conftest import DUENO
from test_avisos import WhatsAppAvisos
from test_hoy_y_solicitudes import entrar

ZONA = "America/La_Paz"
BO = ZoneInfo(ZONA)
ANA, LUIS = "59170000011", "59170000012"
GOOGLE = "https://g.page/r/abc/review"


def bo(texto):
    return datetime.fromisoformat(texto).replace(tzinfo=BO)


@pytest.fixture
def whatsapp():
    return WhatsAppAvisos()


@pytest.fixture
def auto(almacen, empresa, ahora):
    aprobadas = {p["nombre"]: "APPROVED" for p in V.PLANTILLAS.values()} | {"recordatorio_agenda": "APPROVED"}
    return almacen.actualizar_empresa(empresa["id"], {
        "recordatorios": {"activo": True, "automatico": True}, "dueno_nombre": "Rosa Vaca",
        "avisos": {"activo": True, "plantillas": True, "doctora": "la Dra. Rosa"},
        "avisos_plantillas": {"estados": aprobadas, "revisado": ahora.isoformat()}}, ahora)


def cita(almacen, cuando, nombre="Ana Paz", telefono=ANA, estado="confirmada", avisos=None, sede="Top Center"):
    p = almacen.paciente_por_telefono(1, telefono) or almacen.crear_paciente(1, nombre, telefono, cuando - timedelta(days=9))
    c = almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": cuando, "fin": cuando + timedelta(minutes=30), "sede": sede,
                               "servicio": "Sesión", "estado": estado}, cuando - timedelta(days=9))
    return almacen.actualizar_cita(1, c["id"], {"avisos": avisos}, cuando - timedelta(days=9)) if avisos else c


def con_encuesta(almacen, cuando=None, **otros):
    """Una cita que ya pasó y a la que el bot ya le preguntó si fue."""
    c = cita(almacen, cuando or bo("2026-11-07 15:00"), **otros)
    s = almacen.crear_seguimiento(1, c["paciente_id"], c["id"], "asistio", bo("2026-11-07 16:30"))
    return c, s


def a_la_duena(whatsapp):
    return [t for n, t in whatsapp.enviados if n == DUENO] + [p[3][1] for p in whatsapp.plantillas_enviadas if p[0] == DUENO]


def al_paciente(whatsapp, numero=ANA):
    return [t for n, t in whatsapp.enviados if n == numero]


# ------------------------------------------------------------------ RF-96: la encuesta (reglas)
@pytest.mark.parametrize("texto, fue", [
    ("Sí, asistí", True), ("si", True), ("Siiii", True), ("claro que si", True), ("sí fui, gracias", True),
    ("No pude", False), ("no", False), ("No fui doctora", False), ("lastimosamente no pude ir", False),
    ("¿A qué hora atienden?", None), ("gracias", None), ("nose", None), ("perdón, no pude responder antes, sí fui", True)])
def test_RF96_lee_si_asistio(texto, fue):
    assert Q.leer_asistio(texto) is fue


@pytest.mark.parametrize("texto, nota", [
    ("5", 5), ("un 4", 4), ("le doy cinco", 5), ("5!!", 5), ("4 porque llegué tarde", 4), ("3/5", 3), ("10", None), ("muy bien", None),
    ("regular", None), ("2 días después me dolió", None), ("0", None)])
def test_RF96_la_nota_solo_sale_de_un_numero_nunca_se_inventa(texto, nota):
    assert Q.leer_nota(texto) == nota


@pytest.mark.parametrize("texto, molestia", [
    ("me duele un poco la espalda", True), ("tengo sangrado", True), ("no me siento bien", True), ("me fue mal", True), ("empeoré", True),
    ("ya no me duele nada", False), ("sin dolor, mucho mejor", False), ("se me fue el dolor", False), ("me siento mejor", False),
    ("el dolor disminuyó", False), ("ya no me duele la pierna pero tengo fiebre", True)])
def test_RF96_distingue_una_molestia_de_una_mejoria(texto, molestia):
    assert Q.hay_molestia(texto) is molestia


@pytest.mark.parametrize("texto, esperado", [
    ("el viernes a las 5", True), ("puedo el martes por la tarde", True), ("el lunes tuve una reunión", False), ("me enfermé", False),
    ("hoy me siento mucho mejor", False)])
def test_RF96_sabe_si_esta_pidiendo_un_dia(texto, esperado):
    assert Q.pide_un_dia(texto, bo("2026-11-07 12:00").date()) is esperado


# ------------------------------------------------------------------ RF-96: la encuesta (de punta a punta)
def test_RF96_una_hora_despues_pregunta_y_abre_el_seguimiento(almacen, servicios, whatsapp, auto):
    c = cita(almacen, bo("2026-11-07 15:00"), avisos=None)
    assert "despues" not in [t for _, t, _ in servicios.enviar_avisos(auto, bo("2026-11-07 16:20"))]
    hechos = servicios.enviar_avisos(auto, bo("2026-11-07 16:35"))
    assert [t for _, t, _ in hechos] == ["despues"]
    [s] = almacen.seguimientos(1)
    assert s["cita_id"] == c["id"] and s["paso"] == "asistio" and s["asistio"] is None


def test_RF96_encuesta_completa_marca_atendida_sola_y_guarda_todo(almacen, servicios, whatsapp, asistente, auto, mensaje):
    almacen.actualizar_empresa(1, {"recordatorios": {"activo": True, "automatico": True, "google": GOOGLE}}, bo("2026-11-07 15:00"))
    auto = almacen.empresa(1)
    c, _ = con_encuesta(almacen)
    t = bo("2026-11-07 17:00")
    for texto in ("Sí, asistí", "5", "Me siento mejor, ya no me duele"):
        assert servicios.atender(auto, mensaje(texto, numero=ANA), t) == ENCUESTA
        t += timedelta(minutes=1)
    [s] = almacen.seguimientos(1)
    assert (s["asistio"], s["nota"], s["comentario"], s["paso"], s["alerta"]) == (True, 5, "Me siento mejor, ya no me duele", "proxima", False)
    final = almacen.cita(1, c["id"])
    assert final["estado"] == "atendida" and not final.get("cobrado")  # nadie inventa el cobro
    dichos = al_paciente(whatsapp)
    assert "Del 1 al 5" in dichos[0] and "¿Y cómo te sientes" in dichos[1] and GOOGLE in dichos[2]
    assert asistente.historiales == [] and a_la_duena(whatsapp) == []  # todo bien: a ella no se la molesta


def test_RF96_nota_baja_avisa_a_la_duena_que_llame_y_el_enlace_de_google_va_igual(almacen, servicios, whatsapp, auto, mensaje):
    almacen.actualizar_empresa(1, {"recordatorios": {"activo": True, "automatico": True, "google": GOOGLE}}, bo("2026-11-07 15:00"))
    auto = almacen.empresa(1)
    con_encuesta(almacen)
    for i, texto in enumerate(("si", "2", "Esperé mucho")):
        servicios.atender(auto, mensaje(texto, numero=ANA), bo("2026-11-07 17:00") + timedelta(minutes=i))
    avisos = a_la_duena(whatsapp)
    assert "Llama hoy a Ana Paz" in avisos[0] and ANA[-8:] in avisos[0].replace(" ", "") and "puso 2 de 5" in avisos[0]
    assert "Esperé mucho" in avisos[1]
    ultimo = al_paciente(whatsapp)[-1]
    assert GOOGLE in ultimo and "te llame" in ultimo and "empeora" not in ultimo  # no fue una molestia
    assert almacen.seguimientos(1)[0]["alerta"] is True


def test_RF96_molestia_avisa_aunque_la_nota_sea_buena(almacen, servicios, whatsapp, auto, mensaje):
    con_encuesta(almacen)
    for i, texto in enumerate(("si", "5", "bien pero tengo un sangrado")):
        servicios.atender(auto, mensaje(texto, numero=ANA), bo("2026-11-07 17:00") + timedelta(minutes=i))
    assert "sangrado" in a_la_duena(whatsapp)[0] and "empeora" in al_paciente(whatsapp)[-1]


def test_RF96_si_no_fue_pregunta_que_paso_y_ofrece_otro_dia(almacen, servicios, whatsapp, asistente, auto, mensaje):
    c, _ = con_encuesta(almacen)
    servicios.atender(auto, mensaje("No pude", numero=ANA), bo("2026-11-07 17:00"))
    assert almacen.cita(1, c["id"])["estado"] == "no_asistio" and "¿Qué pasó?" in al_paciente(whatsapp)[0]
    assert servicios.atender(auto, mensaje("Tuve que quedarme en el trabajo", numero=ANA), bo("2026-11-07 17:02")) == ENCUESTA
    assert "Tuve que quedarme en el trabajo" in a_la_duena(whatsapp)[0] and "¿Qué día te queda bien" in al_paciente(whatsapp)[1]
    [s] = almacen.seguimientos(1)
    assert s["asistio"] is False and s["motivo"] == "Tuve que quedarme en el trabajo" and s["paso"] == "fin"


def test_RF96_quien_termina_y_dice_un_dia_queda_anotado_y_le_llega_a_la_duena(almacen, servicios, whatsapp, auto, mensaje):
    con_encuesta(almacen)
    for i, texto in enumerate(("si", "5", "mucho mejor", "el viernes a las 5")):
        servicios.atender(auto, mensaje(texto, numero=ANA), bo("2026-11-07 17:00") + timedelta(minutes=i))
    assert "el viernes a las 5" in al_paciente(whatsapp)[-1]
    [aviso] = a_la_duena(whatsapp)
    assert "Ana Paz" in aviso and "La última vez" in aviso and "puso 5 de 5" in aviso
    nuevas = [c for c in almacen.citas(1, bo("2026-11-08 00:00"), bo("2026-11-20 00:00"))]
    assert len(nuevas) == 1 and nuevas[0]["estado"] == "por_confirmar"


def test_RF96_funciona_con_quien_esta_en_los_contactos_de_la_duena_y_no_lo_deja_hablando_solo(almacen, servicios, whatsapp, asistente, auto, mensaje):
    con_encuesta(almacen)
    almacen.agenda_contacto(1, ANA, "Ana paciente", True, bo("2026-11-07 12:00"))
    assert servicios.atender(auto, mensaje("No", numero=ANA), bo("2026-11-07 17:00")) == ENCUESTA
    assert servicios.atender(auto, mensaje("Me enfermé", numero=ANA), bo("2026-11-07 17:01")) == ENCUESTA
    assert "Le paso tu mensaje" in al_paciente(whatsapp)[-1] and asistente.historiales == []


def test_RF96_una_pregunta_en_medio_la_responde_claude(almacen, servicios, whatsapp, asistente, auto, mensaje):
    con_encuesta(almacen)
    assert servicios.atender(auto, mensaje("¿Atienden los sábados?", numero=ANA), bo("2026-11-07 17:00")) == RESPONDIDO
    assert almacen.seguimientos(1)[0]["paso"] == "asistio"  # sigue abierta


def test_RF96_vence_a_los_tres_dias_y_se_cierra_si_la_duena_le_escribe(almacen, servicios, whatsapp, asistente, auto, mensaje):
    con_encuesta(almacen)
    assert servicios.atender(auto, mensaje("si", numero=ANA), bo("2026-11-11 17:00")) != ENCUESTA
    c2 = cita(almacen, bo("2026-11-12 15:00"), nombre="Luis", telefono=LUIS)
    almacen.crear_seguimiento(1, c2["paciente_id"], c2["id"], "asistio", bo("2026-11-12 16:30"))
    servicios.registrar_eco(auto, EcoDelNegocio("e1", LUIS, "text", "Hola Luis, ¿cómo sigues?"), bo("2026-11-12 16:40"))
    assert servicios.atender(auto, mensaje("si", numero=LUIS), bo("2026-11-12 16:45")) != ENCUESTA


def test_RF96_apagado_todo_sigue_como_antes(almacen, servicios, whatsapp, empresa, mensaje, ahora):
    e = almacen.actualizar_empresa(1, {"avisos": {"activo": True}, "recordatorios": {"activo": True}}, ahora)
    con_encuesta(almacen)
    assert servicios.atender(e, mensaje("si", numero=ANA), bo("2026-11-07 17:00")) != ENCUESTA
    assert V.config(e)["horas_despues"] != 1 and P.config(e)["whatsapp"] is False


@pytest.mark.parametrize("texto", ["5 tengo fiebre", "5, me duele"])
def test_RF96_una_molestia_corta_junto_a_la_nota_tambien_avisa(almacen, servicios, whatsapp, auto, mensaje, texto):
    con_encuesta(almacen)
    servicios.atender(auto, mensaje("si", numero=ANA), bo("2026-11-07 17:00"))
    servicios.atender(auto, mensaje(texto, numero=ANA), bo("2026-11-07 17:01"))
    [s] = almacen.seguimientos(1)
    assert s["nota"] == 5 and s["comentario"] == texto and s["alerta"] is True and texto in a_la_duena(whatsapp)[0]


@pytest.mark.parametrize("antes", [(), ("si",), ("si", "5"), ("si", "5", "mucho mejor")])
def test_RF96_una_molestia_en_forma_de_pregunta_siempre_le_llega_a_la_duena(almacen, servicios, whatsapp, auto, mensaje, antes):
    c, _ = con_encuesta(almacen)
    almacen.agenda_contacto(1, ANA, "Ana paciente", True, bo("2026-11-07 12:00"))  # con ella el bot no conversa
    for i, texto in enumerate((*antes, "Tengo fiebre, ¿es normal?")):
        servicios.atender(auto, mensaje(texto, numero=ANA), bo("2026-11-07 17:00") + timedelta(minutes=i))
    [aviso] = a_la_duena(whatsapp)
    assert "Llama hoy a Ana Paz" in aviso and "Tengo fiebre" in aviso
    assert almacen.cita(1, c["id"])["estado"] == ("atendida" if antes else "confirmada")  # si no dijo que fue, no se inventa


def test_RF96_una_encuesta_nueva_retira_la_anterior(almacen, servicios, whatsapp, auto, mensaje):
    c1, _ = con_encuesta(almacen)
    cita(almacen, bo("2026-11-08 15:00"))
    servicios.enviar_avisos(auto, bo("2026-11-08 16:35"))
    for i, texto in enumerate(("si", "5", "mejor", "gracias", "si")):
        servicios.atender(auto, mensaje(texto, numero=ANA), bo("2026-11-08 17:00") + timedelta(minutes=i))
    assert almacen.cita(1, c1["id"])["estado"] == "confirmada"  # ese último «si» no era para la cita del día anterior


@pytest.mark.parametrize("texto, esperado", [
    ("Ana no", {}), ("solo vino Ana", {}), ("Pedro no", {}), ("Ana Paz no", {1: False, 2: True, 3: True}), ("Luis no", {1: True, 2: True, 3: False}),
    ("no, el bot no funciona hoy", None), ("si todos", {1: True, 2: True, 3: True})])
def test_RF98_un_nombre_repetido_o_desconocido_no_marca_a_nadie(texto, esperado):
    citas = [{"id": i, "paciente_nombre": n} for i, n in enumerate(("Ana Paz", "Ana Rojas", "Luis Sol"), 1)]
    assert Q.leer_vinieron(texto, citas) == esperado


def test_RF100_esconder_pacientes_tambien_cierra_su_ficha(app, almacen, auto, ahora):
    p = almacen.crear_paciente(1, "Ana Paz", ANA, ahora)
    web, csrf, _ = entrar(app, almacen, auto, ahora)
    assert web.get(f"/negocio/pacientes/{p['id']}").status_code == 200
    almacen.actualizar_empresa(1, {"vistas_ocultas": ["pacientes", "clientes"]}, ahora)
    assert web.get(f"/negocio/pacientes/{p['id']}").status_code == 302
    web.post(f"/negocio/pacientes/{p['id']}/borrar", data={"csrf": csrf})
    assert almacen.paciente(1, p["id"])


def test_RF98_no_se_no_es_un_no(almacen, servicios, whatsapp, auto, mensaje):
    c = cita(almacen, bo("2026-11-07 15:00"))
    servicios.enviar_recordatorios(auto, bo("2026-11-07 21:00"))
    assert servicios.atender(almacen.empresa(1), mensaje("no sé", numero=DUENO), bo("2026-11-07 21:05")) == ASISTENCIA
    assert almacen.cita(1, c["id"])["estado"] == "confirmada" and "sin marcar" in a_la_duena(whatsapp)[-1]
    servicios.atender(almacen.empresa(1), mensaje("sí", numero=DUENO), bo("2026-11-07 21:10"))
    assert almacen.cita(1, c["id"])["estado"] == "atendida"


def test_RF98_lo_automatico_tampoco_acepta_el_numero_del_propio_negocio(admin, almacen, empresa, ahora):
    almacen.actualizar_empresa(1, {"whatsapp_redes": "59170000077"}, ahora)
    admin, csrf = admin
    admin.post("/panel/empresas/1/recordatorios", data={"csrf": csrf, "activo": "1", "automatico": "1", "numero": "59170000077"})
    assert not almacen.empresa(1).get("recordatorios")


def test_RF96_si_la_cita_se_mueve_la_encuesta_vieja_no_vale_y_despues_se_pregunta_de_nuevo(almacen, servicios, whatsapp, auto, mensaje):
    c, _ = con_encuesta(almacen)
    nuevo = bo("2026-11-08 15:00")
    almacen.actualizar_cita(1, c["id"], {"inicio": nuevo, "fin": nuevo + timedelta(minutes=30)}, bo("2026-11-07 17:00"))
    assert servicios.atender(auto, mensaje("si", numero=ANA), bo("2026-11-07 17:05")) != ENCUESTA
    assert almacen.cita(1, c["id"])["estado"] == "confirmada"
    assert "despues" in [t for _, t, _ in servicios.enviar_avisos(auto, bo("2026-11-08 16:35"))]
    assert servicios.atender(auto, mensaje("si", numero=ANA), bo("2026-11-08 17:00")) == ENCUESTA
    assert almacen.cita(1, c["id"])["estado"] == "atendida"


def test_RF96_con_los_recordatorios_apagados_lo_automatico_no_cambia_los_avisos(almacen, auto, ahora):
    e = almacen.actualizar_empresa(1, {"recordatorios": {"activo": False, "automatico": True}}, ahora)
    assert V.config(e)["horas_despues"] != 1 and V.config(e)["temprano_hasta"] != "23:59"


def test_RF96_el_cobro_se_puede_anotar_aunque_ya_este_atendida(app, almacen, servicios, auto, mensaje, ahora):
    c, _ = con_encuesta(almacen)
    servicios.atender(auto, mensaje("si", numero=ANA), bo("2026-11-07 17:00"))
    web, csrf, _ = entrar(app, almacen, auto, ahora)
    assert "Anotar cuánto se cobró" in web.get(f"/negocio/citas/{c['id']}").get_data(as_text=True)
    web.post(f"/negocio/citas/{c['id']}/estado", data={"csrf": csrf, "estado": "atendida", "cobrado": "200", "metodo_pago": "qr"})
    assert almacen.cita(1, c["id"])["cobrado"] == 200
    assert "Anotar cuánto se cobró" not in web.get(f"/negocio/citas/{c['id']}").get_data(as_text=True)


# ------------------------------------------------------------------ RF-97: historial y notas
def test_RF97_seguimientos_en_memoria_y_en_postgres(almacen_contrato, ahora):
    a = almacen_contrato
    from bot.empresas import crear_empresa
    uno, dos = crear_empresa(a, "Uno", ahora)["id"], crear_empresa(a, "Dos", ahora)["id"]
    p = a.crear_paciente(uno, "Ana Paz", ANA, ahora)
    citas = [a.crear_cita(uno, {"paciente_id": p["id"], "inicio": ahora - timedelta(days=d), "fin": ahora - timedelta(days=d, minutes=-30),
                                "sede": "Top Center", "servicio": "Sesión", "estado": "confirmada"}, ahora) for d in (9, 2)]
    s1, s2 = (a.crear_seguimiento(uno, p["id"], c["id"], "asistio", ahora) for c in citas)
    assert a.crear_seguimiento(uno, p["id"], citas[1]["id"], "nota", ahora)["id"] == s2["id"]  # uno por cita
    assert a.actualizar_seguimiento(dos, s1["id"], {"nota": 1}, ahora) is None  # otro negocio no lo toca
    assert a.actualizar_seguimiento(uno, s1["id"], {"asistio": True, "nota": 4, "comentario": "bien", "paso": "fin", "id": 99}, ahora)["nota"] == 4
    lista = a.seguimientos(uno)
    assert [(s["id"], s["paciente_nombre"], s["nota"]) for s in lista] == [(s2["id"], "Ana Paz", None), (s1["id"], "Ana Paz", 4)]
    assert a.seguimientos(dos) == [] and a.seguimientos(uno, limite=1) == lista[:1] and len(a.seguimientos(uno, p["id"])) == 2
    desde = ahora - timedelta(days=3)
    assert a.seguimiento_abierto(uno, ANA, Q.ABIERTOS, desde)["id"] == s2["id"]
    assert a.seguimiento_abierto(dos, ANA, Q.ABIERTOS, desde) is None and a.seguimiento_abierto(uno, "", Q.ABIERTOS, desde) is None
    assert a.seguimiento_abierto(uno, ANA, Q.ABIERTOS, ahora + timedelta(minutes=1)) is None
    a.borrar_paciente(uno, p["id"])  # si pide borrar sus datos, esto también se borra
    assert a.seguimientos(uno) == []


def test_RF97_el_panel_muestra_la_nota_en_el_paciente_y_en_opiniones(app, admin, almacen, auto, ahora):
    c, s = con_encuesta(almacen)
    almacen.actualizar_seguimiento(1, s["id"], {"asistio": True, "nota": 4, "comentario": "<b>Me siento mejor</b>", "paso": "fin"}, ahora)
    web, _, _ = entrar(app, almacen, auto, ahora)
    ficha = web.get(f"/negocio/pacientes/{c['paciente_id']}").get_data(as_text=True)
    assert "Nota: 4 de 5" in ficha and "&lt;b&gt;Me siento mejor" in ficha
    opiniones = web.get("/negocio/opiniones").get_data(as_text=True)
    assert "<strong>4,0</strong>" in opiniones and "Ana Paz" in opiniones and "1 paciente puso" in opiniones
    assert "4,0 de 5" in admin[0].get("/panel/empresas/1").get_data(as_text=True)


# ------------------------------------------------------------------ RF-98: todo le llega por WhatsApp
def test_RF98_la_lista_de_la_manana_trae_a_quien_llamar_con_su_numero(almacen, servicios, whatsapp, auto):
    dia = bo("2026-11-09 00:00")
    cita(almacen, dia.replace(hour=11), avisos={"para": dia.replace(hour=11).isoformat(), "enviados": {}, "respuesta": "asistira"})
    cita(almacen, dia.replace(hour=16), nombre="Luis Rojas", telefono=LUIS, sede="Incor")
    almacen.agregar(1, DUENO, "user", "hola", bo("2026-11-09 07:00"))
    almacen.anotar_contacto(1, DUENO, bo("2026-11-09 07:00"), fecha=bo("2026-11-09 07:00"), de="cliente")
    servicios.enviar_recordatorios(auto, bo("2026-11-09 08:05"))
    [texto] = a_la_duena(whatsapp)
    assert "Hoy tienes 2 citas" in texto and "11:00 Ana Paz, Top Center: ✅ viene" in texto
    assert "16:00 Luis Rojas, Incor: falta confirmar 👉 +591" in texto
    antes = len(a_la_duena(whatsapp))
    servicios.enviar_recordatorios(auto, bo("2026-11-09 08:20"))
    assert len(a_la_duena(whatsapp)) == antes  # una sola vez


def test_RF98_a_todos_se_les_pregunta_la_vispera_para_que_ella_ya_lo_sepa(almacen, servicios, auto):
    c = cita(almacen, bo("2026-11-09 16:00"))
    cfg = V.config(auto)
    assert V.momento_dia(c, cfg, ZONA)[0] == bo("2026-11-08 19:00")
    assert V.parametros("dia", c, auto, ZONA, bo("2026-11-08 19:05"))[1] == "de mañana"
    assert V.parametros("dia", c, auto, ZONA, bo("2026-11-09 08:05"))[1] == "de hoy"  # se anotó tarde


def test_RF98_de_noche_pregunta_una_vez_por_los_que_no_contestaron(almacen, servicios, whatsapp, auto, mensaje):
    a, _ = con_encuesta(almacen)
    b = cita(almacen, bo("2026-11-07 16:00"), nombre="Luis Rojas", telefono=LUIS)
    ya = cita(almacen, bo("2026-11-07 10:00"), nombre="Eva", telefono="59170000013", estado="atendida")
    assert servicios.enviar_recordatorios(auto, bo("2026-11-07 20:30")) == []
    servicios.enviar_recordatorios(auto, bo("2026-11-07 21:00"))
    servicios.enviar_recordatorios(auto, bo("2026-11-07 21:10"))
    [texto] = a_la_duena(whatsapp)
    assert "Ana Paz" in texto and "Luis Rojas" in texto and "Eva" not in texto
    assert servicios.atender(almacen.empresa(1), mensaje("Luis no", numero=DUENO), bo("2026-11-07 21:12")) == ASISTENCIA
    assert [almacen.cita(1, c["id"])["estado"] for c in (a, b, ya)] == ["atendida", "no_asistio", "atendida"]
    assert whatsapp.enviados[-1] == (DUENO, "Anotado: vino Ana Paz y no vino Luis Rojas.")
    assert servicios.atender(almacen.empresa(1), mensaje("si", numero=DUENO), bo("2026-11-07 21:15")) != ASISTENCIA


def test_RF98_una_sola_pregunta_por_noche_y_la_que_termino_tarde_va_al_dia_siguiente(almacen, servicios, whatsapp, auto, mensaje):
    a = cita(almacen, bo("2026-11-07 18:00"))
    b = cita(almacen, bo("2026-11-07 19:10"), nombre="Luis Rojas", telefono=LUIS)
    servicios.enviar_recordatorios(almacen.empresa(1), bo("2026-11-07 21:05"))
    servicios.enviar_recordatorios(almacen.empresa(1), bo("2026-11-07 21:20"))
    assert len(a_la_duena(whatsapp)) == 1
    servicios.atender(almacen.empresa(1), mensaje("no todos", numero=DUENO), bo("2026-11-07 21:22"))  # con una sola es «no»
    assert [almacen.cita(1, c["id"])["estado"] for c in (a, b)] == ["no_asistio", "confirmada"]
    servicios.enviar_recordatorios(almacen.empresa(1), bo("2026-11-08 21:05"))
    assert "Luis Rojas a su cita (ayer 19:10)" in a_la_duena(whatsapp)[-1]


def test_RF98_si_dice_que_no_todos_vinieron_pregunta_quien(almacen, servicios, whatsapp, auto, mensaje):
    c = [cita(almacen, bo("2026-11-07 15:00")), cita(almacen, bo("2026-11-07 16:00"), nombre="Luis Rojas", telefono=LUIS)]
    servicios.enviar_recordatorios(auto, bo("2026-11-07 21:00"))
    assert servicios.atender(almacen.empresa(1), mensaje("no todos", numero=DUENO), bo("2026-11-07 21:05")) == ASISTENCIA
    assert "¿Quién no vino?" in a_la_duena(whatsapp)[-1] and {almacen.cita(1, x["id"])["estado"] for x in c} == {"confirmada"}


@pytest.mark.parametrize("texto, esperado", [
    ("sí", {1: True, 2: True}), ("si los dos", {1: True, 2: True}), ("ninguno", {1: False, 2: False}), ("Luis no", {1: True, 2: False}),
    ("todos menos Luis", {1: True, 2: False}), ("Ana sí, Luis no", {1: True, 2: False}), ("Ana y Luis no", {1: False, 2: False}),
    ("solo vino Ana", {1: True, 2: False}), ("solo Ana", {1: True, 2: False}), ("Ana sí", {1: True}), ("no todos", {}),
    ("no vinieron los dos", {}), ("no todos, Luis no", {1: True, 2: False}), ("no sé", None), ("no estoy segura", None),
    ("Ana sí, Luis no sé", {1: True}), ("Luis no, Ana no recuerdo", {2: False}), ("vinieron todos, Ana sí", {1: True, 2: True}), ("¿Qué citas tengo mañana?", None), ("ok", None)])
def test_RF98_entiende_como_responde_la_duena(texto, esperado):
    assert Q.leer_vinieron(texto, [{"id": 1, "paciente_nombre": "Ana Paz"}, {"id": 2, "paciente_nombre": "Luis Rojas"}]) == esperado


# ------------------------------------------------------------------ RF-99: mensajes cortos
def test_RF99_los_mensajes_cortos_son_por_negocio(empresa, config):
    assert ESTILO_CORTO.split("\n")[1] not in componer(config.plantilla_manual, empresa)
    con = componer(config.plantilla_manual, {**empresa, "mensajes_cortos": True, "dueno_nombre": "Rosa"})
    assert con.rstrip().endswith("como está indicado arriba.") and "Escribe como escribe" in con


# ------------------------------------------------------------------ RF-100: qué ve cada negocio
def test_RF100_el_admin_esconde_pestanas_y_tampoco_se_abren_con_la_direccion(app, admin, almacen, auto, ahora):
    web, _, _ = entrar(app, almacen, auto, ahora)
    assert 'href="/negocio/credito"' in web.get("/negocio/semana").get_data(as_text=True)
    admin, csrf = admin
    quedan = [v for v in W.existentes(auto) if v not in ("credito", "hoy")]
    r = admin.post("/panel/empresas/1/vistas", data={"csrf": csrf, "vistas": quedan})
    assert r.status_code == 302 and almacen.empresa(1)["vistas_ocultas"] == ["hoy", "credito"]
    html = web.get("/negocio/semana").get_data(as_text=True)
    assert "/negocio/credito" not in html and "/negocio/solicitudes" in html  # sin «Hoy», «Pedir un cambio» pasa al menú
    for ruta in ("/negocio/credito", "/negocio/hoy"):
        assert web.get(ruta).headers["Location"] == "/negocio/semana"
    admin.post("/panel/empresas/1/vistas", data={"csrf": csrf})
    assert almacen.empresa(1)["vistas_ocultas"] == ["hoy", "credito"]  # no se puede esconder todo


def test_RF100_el_admin_guarda_lo_automatico_y_valida_el_enlace_de_google(admin, almacen, empresa):
    admin, csrf = admin
    datos = {"csrf": csrf, "activo": "1", "automatico": "1", "minutos": "60", "google": "https://malo.example/x"}
    admin.post("/panel/empresas/1/recordatorios", data=datos)
    assert not almacen.empresa(1).get("recordatorios")
    admin.post("/panel/empresas/1/recordatorios", data={**datos, "google": GOOGLE})
    e = almacen.empresa(1)
    assert e["recordatorios"]["automatico"] and e["recordatorios"]["google"] == GOOGLE
    assert "Falta encender «Avisos de cita»" in admin.get("/panel/empresas/1").get_data(as_text=True)


@pytest.mark.parametrize("texto, fue, alerta", [
    ("No me duele nada, estoy mucho mejor", None, False), ("No me siento bien", None, True), ("no tuve dolor", None, False),
    ("no pude dormir del dolor", None, True), ("sí fui, pero no pude dormir", True, False), ("no me fue posible", False, False),
    ("no tuve tiempo", False, False), ("No, me enfermé", False, False), ("no pude ir", False, False)])
def test_RF96_decir_como_esta_no_es_decir_que_falto(texto, fue, alerta):
    assert Q.leer_asistio(texto) is fue and Q.hay_molestia(texto) is alerta


def test_RF96_quien_solo_cuenta_una_molestia_no_queda_como_ausente(almacen, servicios, whatsapp, auto, mensaje):
    c, _ = con_encuesta(almacen)
    servicios.atender(auto, mensaje("No me siento bien", numero=ANA), bo("2026-11-07 17:00"))
    [s] = almacen.seguimientos(1)
    assert almacen.cita(1, c["id"])["estado"] == "confirmada" and s["asistio"] is None and s["alerta"] is True
    assert "Llama hoy a Ana Paz" in a_la_duena(whatsapp)[0]


def test_RF98_un_si_que_llega_tarde_no_contesta_la_pregunta_de_hoy(almacen, servicios, auto, mensaje):
    c = cita(almacen, bo("2026-11-07 15:00"))
    servicios.enviar_recordatorios(auto, bo("2026-11-07 21:00"))
    for escrito, estado in ((bo("2026-11-06 21:00"), "confirmada"), (bo("2026-11-07 20:50"), "confirmada"), (bo("2026-11-07 21:03"), "atendida")):
        msg = replace(mensaje("sí", numero=DUENO), enviado=int(escrito.timestamp()))
        servicios.atender(almacen.empresa(1), msg, bo("2026-11-07 21:05"))
        assert almacen.cita(1, c["id"])["estado"] == estado


def test_RF98_la_lista_larga_llega_completa_aunque_vaya_con_plantilla(almacen, servicios, whatsapp, auto):
    whatsapp.ok = False  # la dueña no escribió en 24 horas
    for i in range(18):
        cita(almacen, bo("2026-11-09 09:00") + timedelta(minutes=30 * i), nombre=f"Paciente Apellido{i:02d}", telefono=f"591700001{i:02d}")
    servicios.enviar_recordatorios(auto, bo("2026-11-09 08:05"))
    partes = [p[3][1] for p in whatsapp.plantillas_enviadas if p[0] == DUENO]
    assert len(partes) > 1 and max(map(len, partes)) <= 900
    for i in range(18):
        assert sum(f"Apellido{i:02d}" in p for p in partes) == 1


def test_RF96_un_si_escrito_antes_de_la_encuesta_no_la_contesta(almacen, servicios, auto, mensaje):
    c, s = con_encuesta(almacen)
    for escrito, estado in ((s["creada"] - timedelta(hours=3), "confirmada"), (s["creada"] + timedelta(minutes=1), "atendida")):
        servicios.atender(auto, replace(mensaje("sí", numero=ANA), enviado=int(escrito.timestamp())), bo("2026-11-07 17:00"))
        assert almacen.cita(1, c["id"])["estado"] == estado


def test_RF100_sin_agenda_el_mes_sigue_abriendo_cada_dia(app, almacen, auto, ahora):
    web, _, _ = entrar(app, almacen, auto, ahora)
    almacen.actualizar_empresa(1, {"vistas_ocultas": ["semana"]}, ahora)
    assert web.get("/negocio/dia").status_code == 200 and web.get("/negocio/semana").status_code == 302
    almacen.actualizar_empresa(1, {"vistas_ocultas": ["semana", "mes"]}, ahora)
    assert web.get("/negocio/dia").status_code == 302
