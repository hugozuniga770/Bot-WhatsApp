"""v3.46: «Mi bot» hace lo que la dueña le cuenta. Requisitos BOT-RF-132 (lo que hace) y 133 (hablarle por el micrófono)."""
import io
from datetime import timedelta

import pytest

from bot import audios, ordenes, preguntas, reglas

from bot import pendientes as P
from bot.encendido import SENTIRSE_UNICA, encender
from bot.servicios import Servicios
from test_encuesta_y_vistas import bo
from test_hoy_y_solicitudes import ANA, LUIS, ZONA, entrar, notificador, pide_cita  # noqa: F401
from test_hoy_y_solicitudes import app, servicios  # noqa: F401
from test_resolver_hoy import citas_de, whatsapp  # noqa: F401

# Hoy es sábado 7/11/2026, 16:00. Lunes a viernes Top Center por la tarde; martes también INCOR de mañana.
TURNOS = [{"dia": d, "sede": "Top Center", "desde": "15:00", "hasta": "19:00"} for d in range(5)] + [{"dia": 1, "sede": "INCOR", "desde": "10:30", "hasta": "12:00"}]
SEDES = [{"nombre": "Top Center", "direccion": "x", "mapa": "", "indicaciones": ""}, {"nombre": "INCOR", "direccion": "y", "mapa": "", "indicaciones": ""}]


@pytest.fixture
def activa(almacen, empresa, ahora):
    return almacen.actualizar_empresa(1, {
        "preguntas_duena": True, "ordenes_duena": True, "avisos": {"activo": True, "sedes": SEDES}, "agenda": {"duracion": 30, "cupos": 6, "turnos": TURNOS},
        "recordatorios": {"activo": True, "automatico": True, "sesiones": True, "por_app": True}}, ahora)


@pytest.fixture
def gente(almacen, activa, ahora):
    """Ana tiene cita el lunes 9 a las 16:00; Luis tuvo hoy a las 10:00; Ilma solo escribió y pidió que la llamen."""
    ana = almacen.crear_paciente(1, "Ana Paz", ANA, ahora)
    luis = almacen.crear_paciente(1, "Luis Gómez", LUIS, ahora)
    cita = lambda p, cuando, estado: almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": cuando, "fin": cuando + timedelta(minutes=30), "sede": "Top Center",  # noqa: E731
                                                            "servicio": "piso pélvico", "estado": estado}, ahora)
    ilma = almacen.anotar_contacto(1, "59170000031", ahora, fecha=ahora - timedelta(hours=2), de="cliente", nombre_perfil="Ilma Rojas")
    almacen.actualizar_contacto(1, ilma["id"], {"llamar": ahora - timedelta(hours=2), "llamar_por": "Pidió que le llames."})
    return {"ana": cita(ana, bo("2026-11-09 16:00"), "confirmada"), "luis": cita(luis, bo("2026-11-07 10:00"), "confirmada"), "ilma": ilma}


@pytest.fixture
def ordena(almacen, gente, ahora):
    return lambda duena=True, pedir=None: ordenes.Ordenes(almacen, almacen.empresa(1), ahora, ZONA, "Rosa", duena, pedir)


def busca(o, nombre):
    return o.ejecutar("buscar_paciente", {"texto": nombre})["pacientes"]


# ------------------------------------------------------------------ RF-132: a quién
@pytest.mark.parametrize("dicho, es", [("Hilma", "Ilma Rojas"), ("ana", "Ana Paz"), ("Luis Gomes", "Luis Gómez"), ("70000031", "Ilma Rojas")])
def test_RF132_encuentra_a_la_persona_aunque_el_dictado_la_escriba_distinto(ordena, dicho, es):
    assert [p["paciente"] for p in busca(ordena(), dicho)] == [es]


def test_RF132_no_confunde_nombres_que_no_se_parecen(ordena):
    assert busca(ordena(), "Marcela") == [] and ordenes.parecido("Monika", "Mónica Soto") > ordenes.PARECIDO > ordenes.parecido("María", "Mario Cruz") - .2


def test_RF132_solo_toca_a_quien_busco_en_ese_mensaje(ordena, almacen, gente):
    o = ordena()
    for entrada in ({"cita": gente["ana"]["id"]}, {"persona": "p1"}, {"nombre": ""}):
        r = o.ejecutar("agendar", {**entrada, "fecha": "2026-11-10", "hora": "17:00"})
        assert r["ok"] is False and "Busca primero" in r["motivo"]
    assert o.hechos == [] and almacen.cita(1, gente["ana"]["id"])["inicio"] == bo("2026-11-09 16:00")


# ------------------------------------------------------------------ RF-132: agendar
def test_RF132_reagenda_la_cita_que_ya_tenia_en_vez_de_crear_otra(ordena, almacen, gente):
    o = ordena()
    [ana] = busca(o, "Ana")
    r = o.ejecutar("agendar", {"persona": ana["persona"], "fecha": "2026-11-10", "hora": "17:30"})
    assert r["ok"] and "martes 10 de noviembre" in r["hecho"] and "antes: lunes 9" in r["hecho"]
    [c] = citas_de(almacen, ANA)
    assert (c["id"], c["inicio"], c["sede"], c["servicio"]) == (gente["ana"]["id"], bo("2026-11-10 17:30"), "Top Center", "piso pélvico")
    assert o.hechos == [{"texto": r["hecho"], "cita": c["id"]}]
    assert "Rosa lo pidió en «Mi bot»" in almacen.eventos(1, 1)[0]["detalle"]


def test_RF132_agenda_a_quien_solo_habia_escrito_y_sale_de_pendientes(ordena, almacen, activa, gente, ahora):
    o = ordena()
    [i] = [i for i in o.ejecutar("quien_espera", {})["esperan"] if i["paciente"] == "Ilma Rojas"]
    r = o.ejecutar("agendar", {"persona": i["persona"], "fecha": "2026-11-09", "hora": "18:30", "motivo": "valoración"})
    [c] = citas_de(almacen, "59170000031")
    assert r["ok"] and (c["estado"], c["sede"], c["servicio"]) == ("confirmada", "Top Center", "valoración") and "confirmación" in r["aviso_al_paciente"]
    assert almacen.contacto(1, gente["ilma"]["id"])["llamar"] is None


@pytest.mark.parametrize("fecha, hora, dice", [("2026-11-09", "06:30", "15:00 a 19:00"), ("2026-11-08", "16:00", "no hay horario"), ("2026-11-10", "13:00", "no atiende"),
                                               ("2026-11-02", "16:00", "ya pasaron"), ("el lunes", "16:00", "AAAA-MM-DD"), ("2026-11-09", "", "pregúntasela")])
def test_RF132_no_agenda_en_un_dia_u_hora_que_no_va_y_dice_por_que(ordena, almacen, gente, fecha, hora, dice):
    o = ordena()
    [ana] = busca(o, "Ana")
    r = o.ejecutar("agendar", {"persona": ana["persona"], "fecha": fecha, "hora": hora})
    assert r["ok"] is False and dice in r["motivo"] and o.hechos == []
    assert almacen.cita(1, gente["ana"]["id"])["inicio"] == bo("2026-11-09 16:00")


def test_RF132_fuera_de_horario_solo_si_ella_insiste(ordena, gente):
    o = ordena()
    [ana] = busca(o, "Ana")
    pedido = {"persona": ana["persona"], "fecha": "2026-11-08", "hora": "10:00", "consultorio": "top"}
    assert not o.ejecutar("agendar", pedido)["ok"] and o.ejecutar("agendar", {**pedido, "fuera_de_horario": True})["ok"]


def test_RF132_el_consultorio_sale_del_horario_o_se_pregunta(ordena, almacen, gente):
    o = ordena()
    [ilma] = busca(o, "Ilma")
    assert "No hay un consultorio «Prosalud»" in o.ejecutar("agendar", {"persona": ilma["persona"], "fecha": "2026-11-10", "hora": "11:00", "consultorio": "Prosalud"})["motivo"]
    assert o.ejecutar("agendar", {"persona": ilma["persona"], "fecha": "2026-11-10", "hora": "11:00"})["ok"]
    assert citas_de(almacen, "59170000031")[0]["sede"] == "INCOR"


def test_RF132_alguien_nuevo_pide_el_telefono_una_vez(ordena, almacen, gente, ahora):
    almacen.actualizar_empresa(1, {"whatsapp_redes": "59175000000"}, ahora)
    o = ordena()
    nueva = {"nombre": "Marta Ruiz", "fecha": "2026-11-09", "hora": "17:00"}
    assert "Falta su teléfono" in o.ejecutar("agendar", nueva)["motivo"]
    assert o.ejecutar("agendar", {**nueva, "telefono": "7100 0099"})["ok"] and citas_de(almacen, "59171000099")[0]["paciente_nombre"] == "Marta Ruiz"
    assert "no tiene teléfono" in o.ejecutar("agendar", {**nueva, "nombre": "Sol Vera", "hora": "17:30", "sin_telefono": True})["aviso_al_paciente"]


# ------------------------------------------------------------------ RF-132: lo demás
def test_RF132_vino_no_vino_y_cancelo(ordena, almacen, gente):
    o = ordena()
    [luis], [ana] = busca(o, "Luis"), busca(o, "Ana")
    assert "todavía no llegó" in o.ejecutar("marcar", {"cita": ana["proximas"][0]["cita"], "que": "no_vino"})["motivo"]
    r = o.ejecutar("marcar", {"persona": luis["persona"], "que": "no_vino"})
    assert "no vino a su cita" in r["hecho"] and "le ofrece otro día" in r["aviso_al_paciente"] and almacen.cita(1, gente["luis"]["id"])["estado"] == "no_asistio"
    assert o.ejecutar("marcar", {"cita": gente["luis"]["id"], "que": "vino"})["ok"]  # se corrige
    assert almacen.cita(1, gente["luis"]["id"])["estado"] == "atendida" and len(citas_de(almacen, LUIS)) == 1
    assert "cancelada su cita" in o.ejecutar("marcar", {"persona": ana["persona"], "que": "cancelo"})["hecho"] and almacen.cita(1, gente["ana"]["id"])["estado"] == "cancelada"


def test_RF132_el_comentario_se_suma_y_no_borra_el_anterior(ordena, almacen, gente):
    almacen.actualizar_contacto(1, gente["ilma"]["id"], {"notas": "Viaja en enero"})
    o = ordena()
    [ilma] = busca(o, "Ilma")
    o.ejecutar("comentar", {"persona": ilma["persona"], "texto": "Quedó en avisar"})
    o.ejecutar("quitar_de_pendientes", {"persona": ilma["persona"]})
    t = almacen.contacto(1, gente["ilma"]["id"])
    assert t["notas"] == "Viaja en enero\n07/11: Quedó en avisar" and t["llamar"] is None and len(o.hechos) == 2


def test_RF132_cierra_dias_y_dice_a_quien_ya_tenia_cita(ordena, almacen, gente):
    o = ordena()
    r = o.ejecutar("cerrar_dias", {"desde": "2026-11-09", "motivo": "Congreso"})
    assert [c["paciente"] for c in r["citas_que_ya_habia"]] == ["Ana Paz"] and len(almacen.bloqueos(1, bo("2026-11-09 12:00").date(), bo("2026-11-09 12:00").date())) == 1
    assert o.ejecutar("cerrar_dias", {"desde": "2026-11-09", "abrir": True})["ok"] and not o.ejecutar("cerrar_dias", {"desde": "2026-11-01"})["ok"]


def test_RF132_sesiones_y_cobro_solo_la_duena(ordena, almacen, gente):
    assert "anotar_sesion" not in [h["name"] for h in ordenes.herramientas(almacen.empresa(1), False)]
    assert "no existe" in str(ordena(duena=False).ejecutar("anotar_sesion", {})) or ordena(duena=False).ejecutar("anotar_sesion", {}).get("ok") is not True
    o = ordena()
    [luis] = busca(o, "Luis")
    datos = {"persona": luis["persona"], "faltan": 5, "cada_dias": 7, "cobrado": 250, "metodo_pago": "qr"}
    assert "Primero marca" in o.ejecutar("anotar_sesion", datos)["motivo"] and o.privado  # v3.48.1: no se guardó, pero lo que contó tiene el monto
    o.ejecutar("marcar", {"persona": luis["persona"], "que": "vino"})
    assert "le faltan 5 sesiones" in o.ejecutar("anotar_sesion", datos)["hecho"] and o.privado
    assert almacen.cita(1, gente["luis"]["id"])["cobrado"] == 250 and "250" not in almacen.eventos(1, 1)[0]["detalle"]


def test_RF132_lo_que_la_duena_cuenta_con_montos_no_lo_ve_la_asistente(app, almacen, asistente, activa, gente, ahora):  # noqa: F811
    """v3.48.1: aunque el bot conteste con una pregunta, no guarde nada o se caiga."""
    almacen.actualizar_empresa(1, {"asistente_sin_dinero": True}, ahora)
    web, csrf, _ = entrar(app, almacen, almacen.empresa(1), ahora)
    dile = lambda texto: web.post("/negocio/preguntar", data={"csrf": csrf, "texto": texto})  # noqa: E731
    asistente.respuestas = ["¿De qué Ana me hablas?"]
    dile("A Ana le cobré 737 y quedó contenta con la sesión")
    asistente.respuestas = ["Mañana viene Ana Paz."]
    dile("¿Quién viene el lunes?")
    assert [m["privado"] for m in almacen.empresa(1)["chat_app"]] == [True, True, False, False]
    asistente.error = RuntimeError("se cayó")
    dile("Luis me debe 737 de la sesión pasada, ¿quién viene hoy?")
    assert [m["privado"] for m in almacen.empresa(1)["chat_app"]][-2:] == [True, True]
    otra, _, _ = entrar(app, almacen, almacen.empresa(1), ahora, rol="asistente")
    pagina = otra.get("/negocio/preguntar").text
    assert "le cobré 737" not in pagina and "me debe 737" not in pagina and "¿De qué Ana" not in pagina and "Mañana viene Ana Paz" in pagina


@pytest.mark.parametrize("texto,si", [("Le cobré 300 a Ana", True), ("ya me pagó por QR", True), ("me debe dos sesiones", True), ("quedó debiendo Bs. 50", True),
                                      ("Luis debe venir el lunes", False), ("Agenda a Ana el 9 a las 16:00", False), ("¿Quién viene hoy?", False)])
def test_RF132_reconoce_cuando_se_habla_de_dinero(texto, si):
    assert ordenes.habla_de_dinero(texto) is si


def test_RF132_confirma_a_quien_habia_cancelado_si_su_hora_sigue_libre(ordena, almacen, gente, ahora):
    almacen.actualizar_cita(1, gente["ana"]["id"], {"estado": "cancelada"}, ahora)
    o = ordena()
    o.enfocar(None, almacen.cita(1, gente["ana"]["id"]))
    assert o.ejecutar("marcar", {"cita": gente["ana"]["id"], "que": "confirmo"})["ok"] and almacen.cita(1, gente["ana"]["id"])["estado"] == "confirmada"
    almacen.actualizar_cita(1, gente["ana"]["id"], {"estado": "cancelada"}, ahora)
    almacen.actualizar_empresa(1, {"agenda": {"duracion": 30, "cupos": 1, "turnos": TURNOS}}, ahora)
    beto = almacen.crear_paciente(1, "Beto Ruiz", "59170000077", ahora)
    almacen.crear_cita(1, {**{k: gente["ana"][k] for k in ("inicio", "fin", "sede", "servicio")}, "paciente_id": beto["id"], "estado": "confirmada"}, ahora)
    o = ordena()
    o.enfocar(None, almacen.cita(1, gente["ana"]["id"]))
    r = o.ejecutar("marcar", {"cita": gente["ana"]["id"], "que": "confirmo"})
    assert not r["ok"] and "Beto Ruiz" in r["motivo"] and almacen.cita(1, gente["ana"]["id"])["estado"] == "cancelada"


def test_RF132_encuentra_a_la_ultima_de_una_lista_larga(ordena, almacen, activa, ahora):
    for i in range(205):
        almacen.crear_paciente(1, f"Beatriz {i:03}", "", ahora)
    almacen.crear_paciente(1, "Zoé Ávila", "", ahora)
    assert [p["paciente"] for p in busca(ordena(), "Zoe Avila")] == ["Zoé Ávila"]
    assert preguntas.Consulta(almacen, activa, ahora, ZONA).ejecutar("buscar_paciente", {"texto": "zoe avila"})["cuantos"] == 1


def test_RF132_despues_de_corregir_un_dato_usa_el_nuevo(ordena, almacen, gente, ahora):
    sola = almacen.crear_paciente(1, "Marta Dias", "59170000055", ahora)
    o = ordena()
    [marta] = busca(o, "Marta Dias")
    assert o.ejecutar("corregir_paciente", {"persona": marta["persona"], "nombre": "Marta Díaz", "telefono": "+591 70000056"})["ok"]
    r = o.ejecutar("agendar", {"persona": marta["persona"], "fecha": "2026-11-10", "hora": "17:00", "consultorio": "Top Center"})
    assert r["ok"] and "Marta Díaz" in r["hecho"]
    p = almacen.paciente(1, sola["id"])
    assert (p["nombre"], p["telefono"]) == ("Marta Díaz", "59170000056") and len(almacen.citas_de_paciente(1, sola["id"])) == 1


def test_RF132_tiene_un_tope_de_cambios_por_mensaje(ordena):
    o = ordena()
    [ilma] = busca(o, "Ilma")
    r = [o.ejecutar("comentar", {"persona": ilma["persona"], "texto": f"n{i}"})["ok"] for i in range(ordenes.CAMBIOS + 1)]
    assert r == [True] * ordenes.CAMBIOS + [False]


# ------------------------------------------------------------------ RF-132: en el chat
def test_RF132_en_el_chat_muestra_lo_que_quedo_hecho(app, almacen, asistente, activa, gente, ahora):  # noqa: F811
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    asistente.herramientas_a_usar = [("buscar_paciente", {"texto": "Ana"}),
                                     ("agendar", lambda antes: {"persona": antes[0]["pacientes"][0]["persona"], "fecha": "2026-11-10", "hora": "17:30"})]
    asistente.respuestas = ["Listo, Ana quedó el martes a las 17:30 en Top Center."]
    web.post("/negocio/preguntar", data={"csrf": csrf, "texto": "Reagenda a Ana para el martes a las cinco y media"})
    html = web.get("/negocio/preguntar").text
    assert "Lo que quedó guardado" in html and f"/negocio/citas/{gente['ana']['id']}" in html and "Ojo:" not in html
    assert "Horario de atención" in asistente.extra_sistema and "15:00" in asistente.extra_sistema


def test_RF132_si_dice_que_lo_hizo_y_no_lo_hizo_se_aclara(servicios, almacen, asistente, activa, ahora):  # noqa: F811
    asistente.respuestas = ["Listo, agendé a Ana para el martes."]
    servicios.conversar(activa, "Agenda a Ana el martes", ahora)
    assert ordenes.NO_HIZO in almacen.empresa(1)["chat_app"][-1]["texto"]


def test_RF132_si_claude_se_corta_despues_de_hacer_algo_lo_dice(servicios, almacen, asistente, activa, gente, ahora, monkeypatch):  # noqa: F811
    def corta(historial, extra_sistema="", herramientas=None, ejecutar=None, imagenes=None):
        p = ejecutar("buscar_paciente", {"texto": "Luis"})["pacientes"][0]
        ejecutar("marcar", {"persona": p["persona"], "que": "vino"})
        raise RuntimeError("sin conexión")
    monkeypatch.setattr(asistente, "responder", corta)
    servicios.conversar(activa, "Luis vino", ahora)
    ultimo = almacen.empresa(1)["chat_app"][-1]
    assert "Se cortó" in ultimo["texto"] and "vino el sábado 7" in ultimo["hechos"][0]["texto"]


def test_RF132_un_pedido_no_se_confunde_con_la_respuesta_a_lo_que_pregunto_el_bot(servicios, almacen, asistente, activa, gente, ahora):  # noqa: F811
    e = almacen.actualizar_empresa(1, {"pregunta_duena": {"citas": [gente["luis"]["id"]], "fecha": (ahora - timedelta(hours=1)).isoformat()}}, ahora)
    asistente.respuestas = ["¿Para qué día?"]
    servicios.conversar(e, "Reagenda a Luis, no vino", ahora)
    assert almacen.empresa(1)["chat_app"][-1]["texto"] == "¿Para qué día?" and almacen.cita(1, gente["luis"]["id"])["estado"] == "confirmada"
    servicios.conversar(almacen.empresa(1), "No vino", ahora + timedelta(hours=3))  # corta: contesta lo que preguntó el bot
    assert almacen.cita(1, gente["luis"]["id"])["estado"] == "no_asistio"


def test_RF148_desde_su_propio_chat_de_whatsapp_tambien_hace(servicios, almacen, asistente, activa, gente, ahora):  # noqa: F811
    asistente.herramientas_a_usar = [("buscar_paciente", {"texto": "Luis"}), ("marcar", lambda antes: {"persona": antes[0]["pacientes"][0]["persona"], "que": "no_vino"})]
    asistente.respuestas = ["Anotado: Luis no vino."]
    turno = servicios.preguntar(activa, "Luis no vino", ahora)
    assert "no vino a su cita" in turno["hechos"][0]["texto"] and almacen.cita(1, gente["luis"]["id"])["estado"] == "no_asistio"
    assert "chat consigo misma" in asistente.extra_sistema and preguntas.NO_ES_PREGUNTA in asistente.extra_sistema
    asistente.herramientas_a_usar, asistente.respuestas = [], [preguntas.NO_ES_PREGUNTA]
    assert servicios.preguntar(almacen.empresa(1), "comprar guantes", ahora) is None  # una nota suya


def test_RF132_apagado_sigue_como_antes_y_se_enciende_solo_en_sentirse_unica(almacen, empresa, ahora):
    assert not ordenes.activas(empresa)
    almacen.actualizar_empresa(1, {"preguntas_duena": True}, ahora)
    encender(almacen, ahora)
    assert not almacen.empresa(1).get("ordenes_duena")
    almacen.actualizar_empresa(1, {"whatsapp_redes": SENTIRSE_UNICA}, ahora)
    encender(almacen, ahora)
    assert ordenes.activas(almacen.empresa(1))
    almacen.actualizar_empresa(1, {"ordenes_duena": False}, ahora)
    encender(almacen, ahora)
    assert not ordenes.activas(almacen.empresa(1))


def test_RF132_solo_ese_chat_usa_sonnet(config, almacen, empresa, ahora, monkeypatch):
    from bot.app import crear_app
    usados = []
    monkeypatch.setattr("bot.asistente.Asistente", lambda llave, modelo, instrucciones, **k: usados.append((modelo, "Haz solo lo que ella dice" in instrucciones)))
    monkeypatch.setattr("bot.app.secretos_de", lambda e, c: {"anthropic_key": "x"}, raising=False)
    s = crear_app(config=config, almacen=almacen, reloj=lambda: ahora).extensions["bot"].servicios
    s._ordena(empresa), s._agenda(empresa)
    assert usados == [("claude-sonnet-5-5", True), (reglas.MODELO_ECONOMICO, False)]


# ------------------------------------------------------------------ RF-133: el micrófono
class Oido:
    def __init__(self, dicho):
        self.dicho, self.pedidos = dicho, []

    def texto(self, contenido, mime, modelo="", pista=""):
        self.pedidos.append((contenido, mime, modelo, pista))
        return pista[:40] if self.dicho == "PISTA" else self.dicho


@pytest.fixture
def dicta(config, almacen, asistente, verificador, whatsapp, notificador, activa, gente, ahora):  # noqa: F811
    from bot.app import crear_app
    oido = Oido("¿Quién viene mañana?")
    s = Servicios(almacen, lambda e: whatsapp, lambda e: asistente, notificador=notificador, fabrica_transcriptor=lambda e: oido)
    a = crear_app(config=config, almacen=almacen, servicios=s, verificador=verificador, reloj=lambda: ahora, notificador=notificador)
    web, csrf, _ = entrar(a, almacen, activa, ahora)

    def _dicta(audio=b"voz", mime="audio/webm;codecs=opus", **extra):
        return web.post("/negocio/preguntar/voz", data={"csrf": csrf, "audio": (io.BytesIO(audio), "dictado", mime), **extra}, content_type="multipart/form-data")
    _dicta.oido, _dicta.web = oido, web
    return _dicta


def test_RF133_lo_que_dice_vuelve_escrito_y_no_se_guarda(dicta, almacen):
    r = dicta()
    assert r.json == {"texto": "¿Quién viene mañana?"} and not almacen.empresa(1).get("chat_app")
    contenido, mime, modelo, pista = dicta.oido.pedidos[0]
    assert (contenido, mime, modelo) == (b"voz", "audio/webm", audios.MODELO_FINO)
    assert "Ana Paz" in pista and "Ilma Rojas" in pista and "Top Center" in pista and "¿" in pista and len(pista) <= audios.PISTA


def test_RF133_en_silencio_no_inventa_y_explica(dicta):
    for dicho in ("", "PISTA"):
        dicta.oido.dicho = dicho
        r = dicta()
        assert r.status_code == 422 and "No te escuché bien" in r.json["error"]
    assert dicta(mime="image/png").status_code == 400


@pytest.mark.parametrize("dicho", ["¿Quién viene hoy?", "Luis no vino.", "Ana Paz.", "Top Center."])
def test_RF133_no_borra_lo_que_si_dijo_aunque_se_parezca_a_la_pista(dicta, dicho):
    dicta.oido.dicho = dicho
    assert dicta().json == {"texto": dicho}


def test_RF133_borra_el_eco_de_la_pista(dicta):
    dicta()
    pista = dicta.oido.pedidos[0][3]
    assert all(ordenes.es_eco(x, pista) for x in (pista, "¿Fulana viene hoy?", "Fulano no vino", "Pacientes: Luis Gómez")) and not ordenes.es_eco("", pista)


def test_RF133_acepta_un_dictado_largo_de_iphone_y_corta_el_abuso(dicta, monkeypatch):
    assert dicta(audio=b"0" * 3 * 1024 * 1024, mime="audio/mp4").status_code == 200
    assert dicta(audio=b"0" * 6 * 1024 * 1024).status_code == 413
    monkeypatch.setattr(preguntas, "POR_HORA_VOZ", 1)
    assert dicta().status_code == 429


def test_RF133_el_boton_sale_solo_con_la_clave(dicta, app, almacen, activa, ahora):  # noqa: F811
    assert "data-hablar" in dicta.web.get("/negocio/preguntar").text
    from bot.app import ctx  # noqa: F401
    sin = Servicios(almacen, None, None)
    assert not sin.puede_oir(activa)


# ------------------------------------------------------------------ RF-136: «Mi bot» en cada persona
def mini(web, csrf, **datos):
    return web.post("/negocio/preguntar", data={"csrf": csrf, **datos}, headers={"X-Mini": "1"}).json


def test_RF136_se_le_cuenta_en_que_quedaron_y_sale_de_la_lista(app, almacen, asistente, activa, gente, ahora):  # noqa: F811
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    assert "data-mini" in web.get("/negocio/avisos").text
    asistente.herramientas_a_usar = [("agendar", {"persona": f"c{gente['ilma']['id']}", "fecha": "2026-11-09", "hora": "18:30"})]  # sin buscarla: ya se sabe quién es
    asistente.respuestas = ["Listo, quedó el lunes a las 18:30."]
    r = mini(web, csrf, contacto=gente["ilma"]["id"], texto="ya la agendé para el lunes a las seis y media")
    assert r["pendiente"] is False and "Lo que quedó guardado" in r["hechos"] and r["respuesta"].startswith("Listo")
    assert "Ilma Rojas" in asistente.extra_sistema and asistente.historiales[-1][-1]["content"].startswith("Sobre Ilma Rojas: ya la agendé")
    assert "Ilma Rojas</strong>" not in web.get("/negocio/avisos").text.split("t-leer")[0]


def test_RF136_si_falta_algo_pregunta_y_sigue_en_la_lista(app, almacen, asistente, activa, gente, ahora):  # noqa: F811
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    asistente.respuestas = ["¿A qué hora quedaron?"]
    r = mini(web, csrf, contacto=gente["ilma"]["id"], texto="quedamos el lunes")
    assert r == {"respuesta": "¿A qué hora quedaron?", "hechos": "", "pendiente": True}


def test_RF136_ya_le_llame(app, almacen, activa, gente, ahora):  # noqa: F811
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    r = web.post("/negocio/hoy/llamada", data={"csrf": csrf, "contacto": gente["ilma"]["id"], "volver": "/negocio/avisos"})
    assert r.headers["Location"] == "/negocio/avisos" and almacen.contacto(1, gente["ilma"]["id"])["notas"] == "07/11: le llamé"
    [i] = P.lista(almacen, activa, ahora, ZONA)["escribir"]  # no quedaron en un día: baja de «Urgente» a «Pendientes»
    assert i["tipo"] == "llamada" and i["motivo"] == "Ya le llamaste el 07/11 a las 16:00. Pidió que le llames."
    html = web.get("/negocio/avisos").text
    assert "Urgente: llámales" not in html and "Falta acordar el día." in html and "Le volví a llamar" in html
    # y si después la agenda, sale de la lista
    web.post("/negocio/hoy/quitar", data={"csrf": csrf, "contacto": gente["ilma"]["id"], "volver": "/negocio/avisos"})
    assert P.lista(almacen, activa, ahora, ZONA)["escribir"] == []


def test_RF136_a_quien_ya_llamo_no_se_lo_recuerda_y_si_pide_otra_vez_es_urgente(app, almacen, servicios, ordena, activa, gente, ahora):  # noqa: F811
    o = ordena()
    [ilma] = busca(o, "Ilma")
    r = o.ejecutar("comentar", {"persona": ilma["persona"], "texto": "Lo va a pensar", "ya_le_llamo": True})
    espera = o.ejecutar("quien_espera", {})
    assert "Queda en comunicación" in r["hecho"] and espera["cuantos"] == 0 and espera["en_comunicacion_falta_que_contesten"] == ["Ilma Rojas"]
    almacen.anotar_contacto(1, gente["ilma"]["numero"], ahora, fecha=ahora + timedelta(minutes=5), de="cliente")
    servicios._marcar_llamada(activa, gente["ilma"]["numero"], "Pidió que le llames", ahora + timedelta(minutes=5))
    [i] = P.lista(almacen, activa, ahora + timedelta(minutes=5), ZONA)["escribir"]
    assert i["tipo"] == "espera" and i["motivo"] == "Pidió que le llames." and not i["escrito"]


def test_RF136_si_ya_tiene_cita_la_llamada_la_resuelve(almacen, gente, activa, ahora):
    ana = almacen.contacto_por_numero(1, "59170000011") or almacen.anotar_contacto(1, "59170000011", ahora)
    almacen.actualizar_contacto(1, ana["id"], {"llamar": ahora, "llamar_por": "Pidió que le llames."})
    from bot import agenda
    assert not agenda.anotar_llamada(almacen, 1, almacen.contacto(1, ana["id"]), gente["ana"], ahora, ZONA)
    assert ana["numero"] not in [i["numero"] for i in P.lista(almacen, activa, ahora, ZONA)["escribir"]]


def test_RF136_nadie_toca_a_personas_de_otro_negocio(app, almacen, asistente, activa, ahora):  # noqa: F811
    from bot.empresas import crear_empresa
    otra = crear_empresa(almacen, "Otra", ahora)
    t = almacen.anotar_contacto(otra["id"], "59170000077", ahora)
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    assert web.post("/negocio/preguntar", data={"csrf": csrf, "contacto": t["id"], "texto": "vino"}, headers={"X-Mini": "1"}).status_code == 404
