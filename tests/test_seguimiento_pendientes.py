"""v3.53: mandar los mensajes preparados de a uno (BOT-RF-151), dar por vencido (BOT-RF-152), y «En comunicación» con orden del último que escribió
al primero (BOT-RF-153)."""
from datetime import timedelta

import pytest

from bot import agenda as A
from bot import encargos, ordenes, tandas
from bot import pendientes as P
from bot.reglas import EcoDelNegocio
from test_encargos import ILMA, chat, llega, nuevo, quien  # noqa: F401
from test_hoy_y_solicitudes import ANA, LUIS, ZONA, entrar, notificador, pide_cita  # noqa: F401
from test_hoy_y_solicitudes import app, servicios as _servicios  # noqa: F401
from test_ordenes import activa, gente  # noqa: F401
from test_resolver_hoy import cita_en, hacer, ver, whatsapp  # noqa: F401
from test_tandas import A_ILMA, TODOS, estados, la_tanda, prepara, servicios  # noqa: F401


@pytest.fixture
def o(almacen, servicios, chat, ahora):  # noqa: F811
    return nuevo(almacen, servicios, ahora, TODOS)


def espera(almacen, cuando):
    """{número: si ya está en comunicación}"""
    return {i["numero"]: i["escrito"] for i in P.lista(almacen, almacen.empresa(1), cuando, ZONA)["escribir"]}


# ------------------------------------------------------------------ RF-151: mandar de a uno
def test_RF151_el_que_manda_ella_queda_enviado_y_sigue_el_bot(o, almacen, servicios, whatsapp, asistente, ahora):  # noqa: F811
    almacen.agregar(1, ANA, "user", "hola", ahora - timedelta(hours=1))
    prepara(o, Ilma=A_ILMA, Ana="Hola, Ana. ¿Te ayudo?")  # a las dos les podía escribir el bot gratis
    luego = ahora + timedelta(minutes=1)
    servicios.registrar_eco(almacen.empresa(1), EcoDelNegocio("e1", ILMA, "text", A_ILMA), luego)
    assert estados(almacen) == {"Ilma Rojas": "mandado", "Ana Paz": ""} and encargos.atiende(almacen.empresa(1), ILMA, luego)
    asistente.respuestas = ["Claro, ¿qué día le queda bien?"]
    assert llega(servicios, almacen, "Quiero una cita", luego + timedelta(minutes=5)) == "respondido"
    servicios.mandar_tanda(almacen.empresa(1), la_tanda(almacen)["id"], None, set(), luego + timedelta(minutes=6))  # los demás, el bot
    assert [n for n, t in whatsapp.enviados if "¿Te ayudo?" in t] == [ANA] and not [1 for _, t in whatsapp.enviados if t == A_ILMA]
    assert "Ya le escribí a 1 persona" in almacen.empresa(1)["chat_app"][-1]["texto"]


def test_RF151_si_le_escribe_otra_cosa_ese_mensaje_ya_no_hace_falta(o, almacen, servicios, ahora):
    prepara(o, Ilma=A_ILMA)
    servicios.registrar_eco(almacen.empresa(1), EcoDelNegocio("e1", ILMA, "text", "Señora, le llamo en la tarde"), ahora + timedelta(minutes=1))
    assert estados(almacen) == {"Ilma Rojas": "salto:escrito"} and not encargos.atiende(almacen.empresa(1), ILMA, ahora + timedelta(minutes=2))


def test_RF151_lo_ya_enviado_no_se_ofrece_de_nuevo(o, almacen, servicios, ahora):
    prepara(o, Ilma=A_ILMA, Ana="Hola, Ana. ¿Te ayudo?")
    luego = ahora + timedelta(minutes=1)
    servicios.registrar_eco(almacen.empresa(1), EcoDelNegocio("e1", ILMA, "text", A_ILMA), luego)
    otro = nuevo(almacen, servicios, luego, "el de Ana que diga otra cosa")
    assert A_ILMA not in otro.tanda() and prepara(otro, Ana="Hola, Ana. ¿Qué tal?")["preparados"] == 1
    assert ILMA not in almacen.empresa(1)["listos"] and estados(almacen)["Ilma Rojas"] == "mandado"
    servicios.registrar_eco(almacen.empresa(1), EcoDelNegocio("e2", ANA, "text", "Hola, Ana. ¿Qué tal?"), luego)
    assert not tandas.lista(almacen.empresa(1), luego) and nuevo(almacen, servicios, luego, "sí").tanda() == ""


def test_RF151_nunca_paga_por_uno_que_se_ofrecio_gratis(o, almacen, servicios, whatsapp, ahora):  # noqa: F811
    almacen.actualizar_empresa(1, {"avisos": {"activo": True, "plantillas": True}, "avisos_plantillas": {"estados": {"mensaje_del_consultorio": "APPROVED"}}}, ahora)
    prepara(o, Ilma=A_ILMA)
    manana = ahora + timedelta(hours=23, minutes=30)  # ya pasaron 24 horas desde que escribió
    assert not servicios.pagar_el_listo(almacen.empresa(1), ILMA, manana)["ok"] and whatsapp.plantillas_enviadas == []


def test_RF151_la_pantalla_tiene_mandar_y_enviado(app, almacen, activa, gente, chat, ahora):  # noqa: F811
    s = app.extensions["bot"].servicios
    web, _, _ = entrar(app, almacen, activa, ahora)
    prepara(nuevo(almacen, s, ahora, TODOS), Ilma=A_ILMA, Ana="Hola, Ana. ¿Te ayudo?")
    html = web.get("/negocio/preguntar").text
    assert html.count(">Mandar</a>") == 2 and f"https://wa.me/{ILMA}?text=Buenas%20tardes" in html and "</svg>Enviado" not in html
    s.registrar_eco(almacen.empresa(1), EcoDelNegocio("e1", ILMA, "text", A_ILMA), ahora)
    html = web.get("/negocio/preguntar").text
    assert html.count(">Mandar</a>") == 1 and "</svg>Enviado" in html and "Enviado 1, falta 1" in html


def test_RF151_el_mensaje_va_a_nombre_de_ella_y_busca_la_reserva():
    assert "en primera persona y con su nombre" in ordenes.QUE_HACE and "Busca que reserve" in ordenes.QUE_HACE
    assert "dile la verdad" in encargos.nota({"bot": True, "texto": "Hola"}, "Rosa")


# ------------------------------------------------------------------ RF-152: dar por vencido
def test_RF152_sale_de_pendientes_y_si_vuelve_a_escribir_el_bot_contesta(o, almacen, servicios, whatsapp, asistente, ahora):  # noqa: F811
    prepara(o, Ilma=A_ILMA)
    assert o.ejecutar("dar_por_vencido", {"persona": quien(o, "Ilma")})["ok"]
    assert ILMA not in espera(almacen, ahora) and estados(almacen) == {"Ilma Rojas": "quitado"} and ILMA not in almacen.empresa(1)["listos"]
    assert not servicios.mandar_tanda(almacen.empresa(1), la_tanda(almacen)["id"], None, set(), ahora)["ok"] and whatsapp.enviados == []
    asistente.respuestas = ["Con gusto.", "Le paso con la doctora. [PASAR_A_HUMANO]"]
    luego = ahora + timedelta(hours=1)
    assert llega(servicios, almacen, "Gracias", luego) == "respondido" and ILMA not in espera(almacen, luego)  # no pidió nada
    llega(servicios, almacen, "¿Me puede llamar la doctora?", luego + timedelta(minutes=5))
    assert espera(almacen, luego + timedelta(minutes=5))[ILMA] is False


def test_RF152_se_cancela_el_recordatorio_y_lo_que_el_bot_iba_a_contestar(o, almacen, servicios, whatsapp, ahora):  # noqa: F811
    o.ejecutar("escribirle", {"persona": quien(o, "Ilma"), "texto": "Hola, Ilma.", "recordar_en_horas": 1})
    servicios.dar_por_vencido(almacen.empresa(1), ILMA, "Ilma", "Rosa", ahora + timedelta(minutes=5))
    assert servicios.recordar_encargos(almacen.empresa(1), ahora + timedelta(hours=2)) == 0 and len(whatsapp.enviados) == 1


def test_RF152_libera_la_cita_sin_confirmar_sin_escribirle(almacen, servicios, whatsapp, activa, ahora):  # noqa: F811
    from bot import avisos
    c = cita_en(almacen, ahora, ANA, "Ana", 48, "por_confirmar")
    assert servicios.dar_por_vencido(activa, ANA, "Ana", "Rosa", ahora)["ok"]
    c = almacen.cita(1, c["id"])
    assert c["estado"] == "cancelada" and "cancelada" not in avisos.que_toca(c, avisos.config(activa), ahora, ZONA)


def test_RF152_con_una_cita_confirmada_no_se_puede(almacen, servicios, activa, ahora):
    c = cita_en(almacen, ahora, ANA, "Ana", 48)
    r = servicios.dar_por_vencido(activa, ANA, "Ana", "Rosa", ahora)
    assert not r["ok"] and "Canceló" in r["motivo"] and almacen.cita(1, c["id"])["estado"] == "confirmada"


def test_RF152_el_boton_esta_en_pendientes_y_en_los_mensajes(app, almacen, activa, gente, chat, ahora):  # noqa: F811
    s = app.extensions["bot"].servicios
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    assert "Sí, dar por vencido" in web.get("/negocio/avisos").text
    prepara(nuevo(almacen, s, ahora, TODOS), Ilma=A_ILMA)
    assert web.post("/negocio/preguntar/vencido", data={"csrf": csrf, "numero": LUIS}).status_code == 404  # solo a quien está en la lista
    web.post("/negocio/preguntar/vencido", data={"csrf": csrf, "numero": ILMA})
    assert ILMA not in espera(almacen, ahora) and "Sí, dar por vencido" not in web.get("/negocio/avisos").text
    almacen.anotar_contacto(1, ILMA, ahora, fecha=ahora + timedelta(minutes=1), de="cliente")
    A.anotar_llamada(almacen, 1, almacen.contacto_por_numero(1, ILMA), None, ahora, ZONA)
    html = web.post("/negocio/hoy/vencido", data={"csrf": csrf, "contacto": gente["ilma"]["id"], "volver": "/negocio/avisos"}, follow_redirects=True).text
    assert "ya no se le escribe" in html and ILMA not in espera(almacen, ahora)


# ------------------------------------------------------------------ RF-153: en comunicación, y el orden
def test_RF153_un_comentario_lo_pasa_a_en_comunicacion_y_si_contesta_vuelve(hacer, almacen, ahora):  # noqa: F811
    t = pide_cita(almacen, ANA, "Ana", ahora - timedelta(hours=1))
    assert espera(almacen, ahora) == {ANA: False}
    html = hacer("comentario", contacto=t["id"], comentario="Le escribí, me confirma", volver="/negocio/pendientes")
    assert espera(almacen, ahora) == {ANA: True} and "En comunicación" in html and "falta acordar el día" not in html
    almacen.anotar_contacto(1, ANA, ahora, fecha=ahora + timedelta(minutes=10), de="cliente")
    almacen.anotar_contacto(1, ANA, ahora, fecha=ahora + timedelta(minutes=10), de="bot")  # le contestó el bot: igual sigue pendiente de ella
    assert espera(almacen, ahora + timedelta(minutes=11)) == {ANA: False} and "En comunicación" not in ver(hacer, "/negocio/avisos")


def test_RF153_guardar_el_mismo_comentario_o_borrarlo_no_cuenta(hacer, almacen, ahora):  # noqa: F811
    t = pide_cita(almacen, ANA, "Ana", ahora - timedelta(hours=1))
    almacen.actualizar_contacto(1, t["id"], {"notas": "Viaja"})
    hacer("comentario", contacto=t["id"], comentario="Viaja")
    hacer("comentario", contacto=t["id"], comentario="")
    assert espera(almacen, ahora) == {ANA: False}


def test_RF153_una_cita_por_confirmar_con_comentario_tambien_pasa(hacer, almacen, ahora):  # noqa: F811
    c = cita_en(almacen, ahora, ANA, "Ana", 48, "por_confirmar")
    assert "Pendientes: citas por confirmar" in ver(hacer, "/negocio/avisos")
    html = hacer("comentario", cita=c["id"], comentario="Le escribí", volver="/negocio/pendientes")
    assert "Pendientes: citas por confirmar" not in html and "En comunicación" in html and "Ana</strong>" in html


def test_RF153_lo_que_manda_el_bot_por_ella_tambien_y_si_no_llega_vuelve(o, almacen, servicios, ahora):
    from bot.reglas import FallaDeEntrega
    o.ejecutar("escribirle", {"persona": quien(o, "Ilma"), "texto": "Hola, Ilma."})
    assert espera(almacen, ahora)[ILMA] is True
    servicios._seguir_encargo(almacen.empresa(1), ILMA, ahora, id="w1")
    servicios._no_llego_el_encargo(almacen.empresa(1), FallaDeEntrega(id="w1", numero=ILMA, codigo=131049), ahora)
    assert espera(almacen, ahora)[ILMA] is False


def test_RF153_primero_el_ultimo_que_escribio(o, almacen, ahora):
    pide_cita(almacen, LUIS, "Luis", ahora - timedelta(hours=5))
    pide_cita(almacen, ANA, "Ana", ahora - timedelta(minutes=30))
    assert [p["paciente"] for p in o.ejecutar("leer_pendientes", {})["pacientes"]] == ["Ana", "Ilma Rojas", "Luis"]
    almacen.anotar_contacto(1, LUIS, ahora, fecha=ahora - timedelta(minutes=1), de="cliente")
    assert list(espera(almacen, ahora)) == [LUIS, ANA, ILMA]


def test_RF153_contactar_a_todos_no_toca_a_quien_ya_esta_en_comunicacion(o, almacen, ahora):
    t = almacen.contacto_por_numero(1, ILMA)
    A.anotar_comentario(almacen, 1, t, "ya hablamos", ahora, ZONA)
    r = o.ejecutar("leer_pendientes", {})
    assert r["cuantos"] == 0 and "en comunicación" in r["no_se_les_escribe"][0]


def test_RF153_se_guarda_cuando_escribio_la_persona(almacen_contrato, ahora):
    from bot.empresas import crear_empresa
    e = crear_empresa(almacen_contrato, "Uno", ahora)["id"]
    almacen_contrato.anotar_contacto(e, ANA, ahora, fecha=ahora, de="cliente")
    almacen_contrato.anotar_contacto(e, ANA, ahora, fecha=ahora + timedelta(minutes=1), de="bot")
    t = almacen_contrato.anotar_contacto(e, ANA, ahora, fecha=ahora - timedelta(days=1), de="cliente")
    assert t["escribio"] == ahora and t["hablado"] is None
    assert almacen_contrato.actualizar_contacto(e, t["id"], {"hablado": ahora})["hablado"] == ahora
    assert almacen_contrato.anotar_contacto(e, LUIS, ahora, fecha=ahora, de="negocio")["escribio"] is None
