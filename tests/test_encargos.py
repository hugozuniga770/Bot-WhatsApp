"""v3.51: el bot le escribe a un paciente cuando la dueña lo pide. Requisitos BOT-RF-146 (escribirle), 147 (recordarle si no responde) y 148 (desde donde sea)."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from bot import avisos, encargos, ordenes, preguntas
from bot import pendientes as P
from bot.reglas import EcoDelNegocio, FallaDeEntrega, MensajeEntrante
from bot.whatsapp import Envio, WhatsApp
from test_encuesta_y_vistas import bo
from test_hoy_y_solicitudes import ANA, LUIS, ZONA, entrar, notificador  # noqa: F401
from test_hoy_y_solicitudes import app, servicios  # noqa: F401
from test_ordenes import activa, gente, mini  # noqa: F401
from test_resolver_hoy import whatsapp  # noqa: F401

ILMA = "59170000031"
HOLA = "Buenas tardes, Ilma. ¿Qué se le ofrece?"


@pytest.fixture
def chat(almacen, gente, ahora):  # noqa: F811
    """Ilma escribió hace dos horas; Ana, hace tres días."""
    almacen.agregar(1, ILMA, "user", "Quiero hablar con la doctora", ahora - timedelta(hours=2))
    almacen.agregar(1, ANA, "user", "gracias", ahora - timedelta(days=3))
    almacen.pausar(1, ILMA, ahora + timedelta(hours=10))


@pytest.fixture
def o(almacen, servicios, chat, ahora):  # noqa: F811
    return nuevo(almacen, servicios, ahora)


def nuevo(almacen, servicios, ahora, dicho="pregúntale qué se le ofrece"):  # noqa: F811
    return ordenes.Ordenes(almacen, almacen.empresa(1), ahora, ZONA, "Rosa", True, None, servicios, dicho)


def quien(o, nombre):
    return o.ejecutar("buscar_paciente", {"texto": nombre})["pacientes"][0]["persona"]


def escribe(o, nombre="Ilma", texto=HOLA, **mas):
    return o.ejecutar("escribirle", {"persona": quien(o, nombre), "texto": texto, **mas})


def llega(servicios, almacen, texto, cuando, numero=ILMA, tipo="text", id_=None):  # noqa: F811
    return servicios.atender(almacen.empresa(1), MensajeEntrante(id_ or f"w{cuando.timestamp()}", numero, tipo, texto), cuando)


# ------------------------------------------------------------------ RF-146
def test_RF146_le_escribe_y_cuando_contesta_sigue_el_bot_y_ella_se_entera(o, servicios, almacen, whatsapp, asistente, ahora):  # noqa: F811
    r = escribe(o)
    assert r["ok"] and whatsapp.enviados == [(ILMA, HOLA)] and o.hechos[0]["texto"] == f"Ilma Rojas: el bot le escribió «{HOLA}»"
    assert almacen.historial(1, ILMA)[-1] == {"role": "assistant", "content": HOLA}
    asistente.respuestas = ["Claro, ¿qué día le queda bien?"]
    despues = ahora + timedelta(minutes=5)
    assert llega(servicios, almacen, "Ya soy paciente, quiero cambiar mi cita", despues) == "respondido"  # estaba en pausa y dice que es paciente
    assert whatsapp.enviados[-1] == (ILMA, "Claro, ¿qué día le queda bien?")
    assert "Por qué le escribiste" in asistente.extra_sistema and HOLA in asistente.extra_sistema
    e = almacen.empresa(1)
    assert e["bandeja"][-1]["titulo"] == "Ilma Rojas contestó" and "cambiar mi cita" not in e["bandeja"][-1]["texto"]  # se lee con el celular bloqueado
    assert "«Ya soy paciente, quiero cambiar mi cita»" in e["chat_app"][-1]["texto"]
    llega(servicios, almacen, "El martes", despues + timedelta(minutes=1))
    assert sum("contestó" in a["titulo"] for a in almacen.empresa(1)["bandeja"]) == 1


def test_RF146_solo_a_quien_busco_y_una_vez_por_pedido(o, whatsapp):  # noqa: F811
    assert "Busca primero" in o.ejecutar("escribirle", {"persona": "c99", "texto": "Hola"})["motivo"]
    assert escribe(o)["ok"] and "ya le escribiste" in escribe(o)["motivo"] and len(whatsapp.enviados) == 1


def test_RF146_pasadas_24_horas_se_lo_deja_listo_para_mandarlo_ella(o, almacen, whatsapp, ahora):  # noqa: F811
    r = escribe(o, "Ana", "¿Qué se te ofrece?")
    assert not r["ok"] and "24 horas" in r["motivo"] and whatsapp.enviados == [] and o.hechos == []
    assert o.a_mano == [{"numero": ANA, "nombre": "Ana Paz", "texto": "¿Qué se te ofrece?"}]


def test_RF146_con_la_plantilla_aprobada_ella_elige_si_se_paga(almacen, servicios, chat, whatsapp, ahora):  # noqa: F811
    e = almacen.empresa(1)
    almacen.actualizar_empresa(1, {"avisos": {**e["avisos"], "plantillas": True}, "avisos_plantillas": {"estados": {"mensaje_del_consultorio": "APPROVED"}}}, ahora)
    o = nuevo(almacen, servicios, ahora)
    r = escribe(o, "Ana", "¿Qué se te ofrece?", pagando=True)
    assert not r["ok"] and "Dile las dos opciones" in r["motivo"] and whatsapp.plantillas_enviadas == []  # nunca se paga sin preguntarle antes
    o = nuevo(almacen, servicios, ahora, "mándalo tú")
    assert escribe(o, "Ana", "¿Qué se te ofrece?", pagando=True)["ok"] and not almacen.empresa(1)["listos"]
    assert whatsapp.plantillas_enviadas == [(ANA, "mensaje_del_consultorio", ["Ana", "¿Qué se te ofrece?"])]


def test_RF146_no_le_escribe_a_la_familia_ni_inventa_precios(almacen, servicios, chat, whatsapp, gente, ahora):  # noqa: F811
    almacen.actualizar_empresa(1, {"cuidar_precios": True}, ahora)
    o = nuevo(almacen, servicios, ahora)
    assert "precio" in escribe(o, texto="La sesión está Bs 777")["motivo"]
    o = nuevo(almacen, servicios, ahora, "dile que la sesión está a 777 bs")
    assert escribe(o, texto="La sesión está Bs 777")["ok"]
    almacen.actualizar_contacto(1, gente["ilma"]["id"], {"etapa": "familia", "etapa_manual": True})
    assert "familia" in escribe(nuevo(almacen, servicios, ahora))["motivo"] and len(whatsapp.enviados) == 1


def test_RF146_a_un_contacto_guardado_en_el_celular_tambien_lo_atiende(o, servicios, almacen, whatsapp, asistente, ahora):  # noqa: F811
    almacen.agenda_contacto(1, ILMA, "Ilma Rojas", True, ahora)
    assert llega(servicios, almacen, "Hola", ahora) == "en_agenda"
    assert escribe(o)["ok"]
    assert llega(servicios, almacen, "Quiero una cita", ahora + timedelta(minutes=1)) == "respondido"
    servicios.registrar_eco(almacen.empresa(1), EcoDelNegocio("e1", ILMA, "text", "Hola, soy la doctora"), ahora + timedelta(minutes=2))  # sigue ella
    assert llega(servicios, almacen, "Gracias", ahora + timedelta(minutes=3)) == "en_agenda"


def test_RF146_si_whatsapp_no_lo_entrega_se_le_dice(o, servicios, almacen, whatsapp, monkeypatch, ahora):  # noqa: F811
    monkeypatch.setattr(whatsapp, "enviar_texto", lambda n, t: Envio(True, id="wamid.X"))
    assert escribe(o, recordar_en_horas=3)["ok"]
    servicios.registrar_falla(almacen.empresa(1), FallaDeEntrega("wamid.X", ILMA, 131026), ahora)
    e = almacen.empresa(1)
    assert e["bandeja"][-1]["titulo"] == "No le llegó tu mensaje a Ilma Rojas" and e["encargos"][ILMA]["fallo"] and not e["encargos"][ILMA]["recordar"]


def test_RF146_ver_conversacion_y_callar_de_verdad(o, servicios, almacen, whatsapp, ahora):  # noqa: F811
    almacen.actualizar_empresa(1, {"retomar_min": 10, "retomar_siempre": True}, ahora)
    almacen.anotar_contacto(1, ILMA, ahora, lineas_despues=[("cliente", "Me duele la rodilla")])
    r = o.ejecutar("ver_conversacion", {"persona": quien(o, "Ilma")})
    assert "paciente: Me duele la rodilla" in r["mensajes"] and r["el_bot_le_puede_escribir"] is True and r["el_bot_le_contesta"] is False and o.hechos == []
    assert o.ejecutar("bot_en_el_chat", {"persona": quien(o, "Ilma"), "que": "callar"})["ok"]
    assert llega(servicios, almacen, "¿Hola?", ahora + timedelta(minutes=1)) == "pausado" and not (almacen.empresa(1).get("retomar") or {}).get("esperando")
    assert o.ejecutar("bot_en_el_chat", {"persona": quien(o, "Ilma"), "que": "seguir"})["ok"]
    assert llega(servicios, almacen, "¿Hola?", ahora + timedelta(minutes=2)) == "respondido"


# ------------------------------------------------------------------ RF-147
def test_RF147_si_no_responde_le_recuerda_una_sola_vez(o, servicios, almacen, whatsapp, ahora):  # noqa: F811
    assert "a las 19:00" in escribe(o, recordar_en_horas=3)["hecho"]
    assert servicios.recordar_encargos(almacen.empresa(1), ahora + timedelta(hours=2)) == 0
    assert servicios.recordar_encargos(almacen.empresa(1), ahora + timedelta(hours=3)) == 1
    assert whatsapp.enviados[-1][0] == ILMA and "¿pudo ver mi mensaje?" in whatsapp.enviados[-1][1]
    assert servicios.recordar_encargos(almacen.empresa(1), ahora + timedelta(hours=4)) == 0 and len(whatsapp.enviados) == 2


@pytest.mark.parametrize("que", ["contesta", "reacciona", "la_agendo", "cancela"])
def test_RF147_no_le_recuerda_si_ya_no_hace_falta(o, servicios, almacen, whatsapp, gente, ahora, que):  # noqa: F811
    escribe(o, recordar_en_horas=3)
    luego = ahora + timedelta(hours=1)
    if que in ("contesta", "reacciona"):
        llega(servicios, almacen, "Sí" if que == "contesta" else "", luego, tipo="text" if que == "contesta" else "reaction")
    elif que == "la_agendo":
        from bot import agenda
        agenda.cerrar_pendiente(almacen, 1, gente["ilma"], luego)
    else:
        assert o.ejecutar("recordar_si_no_responde", {"persona": quien(o, "Ilma"), "cancelar": True})["ok"]
    antes = len(whatsapp.enviados)
    assert servicios.recordar_encargos(almacen.empresa(1), ahora + timedelta(hours=3)) == 0 and len(whatsapp.enviados) == antes


def test_RF147_tambien_si_le_escribio_ella_a_mano(o, servicios, almacen, whatsapp, asistente, ahora):  # noqa: F811
    pide = {"persona": quien(o, "Ilma"), "horas": 3, "texto": "¿Le agendo su cita?"}
    assert "nadie le contestó" in o.ejecutar("recordar_si_no_responde", pide)["motivo"]
    servicios.registrar_eco(almacen.empresa(1), EcoDelNegocio("e1", ILMA, "text", "¿Qué día puede venir?"), ahora)
    assert o.ejecutar("recordar_si_no_responde", pide)["ok"]
    assert servicios.recordar_encargos(almacen.empresa(1), ahora + timedelta(hours=3)) == 1 and whatsapp.enviados[-1] == (ILMA, "¿Le agendo su cita?")
    assert llega(servicios, almacen, "El lunes", ahora + timedelta(hours=4)) == "respondido"  # al recordatorio le contesta el bot


@pytest.mark.parametrize("ahora_es, horas, cierra, toca", [
    ("2026-11-07 16:00", 3, None, "2026-11-07 19:00"), ("2026-11-07 19:30", 3, None, "2026-11-08 08:30"), ("2026-11-07 23:30", 3, None, "2026-11-08 08:30"),
    ("2026-11-07 16:00", 20, "2026-11-08 10:00", "2026-11-08 09:30"), ("2026-11-07 16:00", 20, "2026-11-08 03:00", "2026-11-07 20:30"),
    ("2026-11-07 16:00", 3, "2026-11-07 16:40", None), ("2026-11-07 21:30", 3, "2026-11-08 02:00", None)])
def test_RF147_de_dia_y_antes_de_que_whatsapp_cierre(ahora_es, horas, cierra, toca):
    r = encargos.cuando_recordar(bo(ahora_es), horas, bo(cierra) if cierra else None, ZONA)
    assert r == (bo(toca) if toca else None)


# ------------------------------------------------------------------ RF-148: desde cada pantalla
def test_RF148_desde_la_persona_en_avisos_sigue_en_la_lista_y_se_ve_que_va(app, almacen, asistente, whatsapp, activa, gente, chat, ahora):  # noqa: F811
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    almacen.anotar_contacto(1, ILMA, ahora - timedelta(hours=2), lineas_despues=[("cliente", "¿Ese es el remedio?")])
    asistente.herramientas_a_usar = [("escribirle", {"persona": f"c{gente['ilma']['id']}", "texto": HOLA})]
    asistente.respuestas = ["Ya le escribí a Ilma."]
    r = mini(web, csrf, contacto=gente["ilma"]["id"], texto="pregúntale qué se le ofrece")
    assert r["pendiente"] is True and "el bot le escribió" in r["hechos"] and whatsapp.enviados == [(ILMA, HOLA)]
    assert "¿Ese es el remedio?" in asistente.extra_sistema  # sabe de qué hablaban
    html = web.get("/negocio/avisos").text
    assert "Tu bot le escribió" in html and "Todavía no responde." in html and "Recordarle si no responde" in html
    datos = {"csrf": csrf, "contacto": gente["ilma"]["id"], "volver": "/negocio/avisos"}
    web.post("/negocio/hoy/recordar", data={**datos, "horas": "3"})
    html = web.get("/negocio/avisos").text
    assert "le recuerda el sábado 7 de nov a las 19:00" in html and "Ya no recordarle" in html
    web.post("/negocio/hoy/recordar", data={**datos, "cancelar": "1"})
    assert not almacen.empresa(1)["encargos"][ILMA]["recordar"]
    assert web.post("/negocio/hoy/recordar", data={**datos, "horas": "99"}).status_code == 404


def test_RF148_el_cuadro_esta_en_todas_las_pantallas_de_la_persona(app, almacen, activa, gente, ahora):  # noqa: F811
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    luis = almacen.paciente_por_telefono(1, LUIS)
    rutas = ["/negocio/hoy", f"/negocio/citas/{gente['luis']['id']}", f"/negocio/pacientes/{luis['id']}", f"/negocio/clientes/{gente['ilma']['id']}"]
    for ruta in rutas:
        html = web.get(ruta).text
        assert "data-mini" in html and "data-fija" in html and "mini.js" in html, ruta
    almacen.actualizar_empresa(1, {"ordenes_duena": False}, ahora)
    assert all("data-mini" not in web.get(ruta).text for ruta in rutas)


def test_RF148_pasadas_24_horas_sale_el_boton_con_el_mensaje(app, almacen, asistente, activa, gente, chat, ahora):  # noqa: F811
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    asistente.herramientas_a_usar = [("escribirle", {"cita": gente["ana"]["id"], "texto": "¿Viene el lunes?"})]
    asistente.respuestas = ["Te dejo el mensaje listo para que se lo mandes."]
    r = mini(web, csrf, cita=gente["ana"]["id"], texto="pregúntale si viene")
    assert f"https://wa.me/{ANA}?text=%C2%BFViene%20el%20lunes%3F" in r["hechos"] and "Mandarlo yo, gratis" in r["hechos"]
    assert "Mandarlo yo, gratis" in web.get("/negocio/preguntar").text


@pytest.mark.parametrize("dicho", ["Pregúntale qué necesita", "dile que sí", "Escríbele a Ana", "háblale a Luis", "recuérdale mañana", "contéstale que mañana", "mándale la ubicación"])
def test_RF148_un_pedido_corto_no_se_confunde_con_una_respuesta(activa, ahora, dicho):  # noqa: F811
    assert ordenes.es_para_hacer(activa, dicho, ahora)


def test_RF148_dos_sesiones_y_cobre_200_sigue_siendo_una_respuesta(activa, ahora):  # noqa: F811
    assert not ordenes.es_para_hacer(activa, "Le faltan dos y cobré 200", ahora)


# ------------------------------------------------------------------ v3.52: lo que encontró la revisión automática del PR 36
def test_RF146_una_plantilla_sin_pago_no_se_promete(almacen, servicios, chat, whatsapp, monkeypatch, ahora):  # noqa: F811
    almacen.actualizar_empresa(1, {"descansar": True, "avisos": {"activo": True, "plantillas": True}, "avisos_plantillas": {"estados": {"mensaje_del_consultorio": "APPROVED"}}}, ahora)
    monkeypatch.setattr(whatsapp, "enviar_plantilla", lambda *a: Envio(False, 131042))
    o = nuevo(almacen, servicios, ahora)
    assert not escribe(o, "Ana", "¿Qué se le ofrece?")["ok"] and o.a_mano and o.hechos == []


def test_RF147_un_recordatorio_a_tres_dias_sale_y_se_le_sigue_contestando(ahora):
    e = {"fecha": ahora.isoformat(), "recordar": (ahora + timedelta(hours=72)).isoformat(), "recordado": "", "atiende": True}
    assert encargos.de({"encargos": {ILMA: e}}, ILMA, ahora + timedelta(hours=73))
    e.update(recordar="", recordado=(ahora + timedelta(hours=73)).isoformat())
    assert encargos.atiende({"encargos": {ILMA: e}}, ILMA, ahora + timedelta(hours=100))
    assert not encargos.atiende({"encargos": {ILMA: e}}, ILMA, ahora + timedelta(hours=200))


def test_RF146_seguir_tambien_vale_para_quien_dice_que_ya_es_paciente(o, servicios, almacen, whatsapp, asistente, ahora):  # noqa: F811
    o.ejecutar("bot_en_el_chat", {"persona": quien(o, "Ilma"), "que": "seguir"})
    asistente.respuestas = ["Claro, ¿para qué día?"]
    assert llega(servicios, almacen, "Ya soy paciente, quiero cambiar mi cita", ahora + timedelta(minutes=5)) == "respondido"
    assert whatsapp.enviados[-1] == (ILMA, "Claro, ¿para qué día?")


def test_RF146_varios_mensajes_seguidos_avisan_una_vez(o, servicios, almacen, ahora):  # noqa: F811
    escribe(o)
    vieja = almacen.empresa(1)  # los dos mensajes llegaron a la vez y leyeron lo mismo
    for n in range(2):
        servicios._contesto_el_encargo(vieja, MensajeEntrante(f"m{n}", ILMA, "text", "Hola"), None, ahora)
    assert sum("contestó" in a["titulo"] for a in almacen.empresa(1)["bandeja"]) == 1


def test_RF146_la_plantilla_guarda_el_id_para_saber_si_llego():
    class Sesion:
        def post(self, *a, **k):
            return SimpleNamespace(ok=True, json=lambda: {"messages": [{"id": "wamid.9"}]})
    assert WhatsApp("t", "1", sesion=Sesion()).enviar_plantilla(ILMA, "x", "es", ["Ilma"]).id == "wamid.9"


def test_RF146_si_ella_manda_el_mensaje_listo_desde_su_celular_sigue_el_bot(o, servicios, almacen, whatsapp, asistente, ahora):  # noqa: F811
    escribe(o, "Ana", "Hola, Ana. ¿Todavía quieres agendar tu consulta?")
    assert o.a_mano and whatsapp.enviados == []
    servicios.registrar_eco(almacen.empresa(1), EcoDelNegocio("e9", ANA, "text", "Hola, Ana. ¿Todavía quieres agendar tu consulta? 😊"), ahora + timedelta(minutes=1))
    assert encargos.espera_respuesta(almacen.empresa(1), ANA, ahora + timedelta(minutes=2)) and not almacen.empresa(1)["listos"]
    asistente.respuestas = ["¡Claro! ¿Qué día te queda bien?"]
    assert llega(servicios, almacen, "Sí", ahora + timedelta(minutes=5), ANA) == "respondido"
    assert almacen.empresa(1)["bandeja"][-1]["titulo"] == "Ana Paz contestó"


def test_RF146_si_le_escribe_otra_cosa_la_atiende_ella(o, servicios, almacen, ahora):  # noqa: F811
    escribe(o, "Ana", "Hola, Ana. ¿Todavía quieres agendar tu consulta?")
    servicios.registrar_eco(almacen.empresa(1), EcoDelNegocio("e9", ANA, "text", "Anita, te llamo en un rato"), ahora + timedelta(minutes=1))
    assert not encargos.atiende(almacen.empresa(1), ANA, ahora + timedelta(minutes=2))
    assert almacen.pausado_hasta(1, ANA) > ahora + timedelta(hours=1)


def test_RF146_sin_elegir_no_se_paga(almacen, servicios, chat, whatsapp, ahora):  # noqa: F811
    almacen.actualizar_empresa(1, {"avisos": {"activo": True, "plantillas": True}, "avisos_plantillas": {"estados": {"mensaje_del_consultorio": "APPROVED"}}}, ahora)
    o = nuevo(almacen, servicios, ahora)
    assert not escribe(o, "Ana", "¿Qué se le ofrece?")["ok"] and o.a_mano and not getattr(whatsapp, "plantillas_enviadas", [])
