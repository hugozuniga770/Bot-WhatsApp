"""v3.52: «contacta a todos los pendientes». Requisitos BOT-RF-149 (prepararlos) y 150 (mandarlos con un sí)."""
from datetime import timedelta

import pytest

from bot import encargos, ordenes, tandas
from bot.reglas import EcoDelNegocio, FallaDeEntrega
from bot.whatsapp import Envio
from test_encargos import ILMA, llega, nuevo, quien
from test_encargos import chat  # noqa: F401
from test_hoy_y_solicitudes import ANA, LUIS, ZONA, entrar, notificador  # noqa: F401
from test_hoy_y_solicitudes import app, servicios as _servicios  # noqa: F401
from test_ordenes import activa, gente  # noqa: F401
from test_resolver_hoy import whatsapp  # noqa: F401

TODOS = "contacta a todos los pendientes"
A_ILMA = "Buenas tardes, Ilma. Nos pidió hablar con la doctora. ¿En qué le podemos ayudar?"


@pytest.fixture
def servicios(_servicios, monkeypatch):  # noqa: F811
    """Sin hilos ni esperas: la tanda sale en el momento."""
    monkeypatch.setattr(_servicios, "_en_fondo", lambda f, *a: f(*a))
    monkeypatch.setattr(_servicios, "_dormir", lambda s: None)
    return _servicios


@pytest.fixture
def o(almacen, servicios, chat, ahora):  # noqa: F811
    return nuevo(almacen, servicios, ahora, TODOS)


def prepara(o, **textos):
    return o.ejecutar("preparar_mensajes", {"mensajes": [{"persona": quien(o, n), "texto": t} for n, t in textos.items()]})


def la_tanda(almacen):
    return almacen.empresa(1)["tanda"]


def estados(almacen):
    return {m["nombre"]: m["estado"] for m in la_tanda(almacen)["mensajes"]}


# ------------------------------------------------------------------ RF-149: preparar
def test_RF149_lee_la_charla_de_cada_pendiente(o, almacen, ahora):
    almacen.anotar_contacto(1, ILMA, ahora - timedelta(hours=2), lineas_despues=[("cliente", "¿Ese es el remedio?")])
    r = o.ejecutar("leer_pendientes", {})
    assert r["cuantos"] == 1 and r["pacientes"][0]["paciente"] == "Ilma Rojas" and "¿Ese es el remedio?" in str(r["pacientes"][0]["conversacion"])


def test_RF149_deja_afuera_a_quien_no_corresponde(o, servicios, almacen, whatsapp, ahora):  # noqa: F811
    p = almacen.crear_paciente(1, "Ilma Rojas", ILMA, ahora)
    almacen.actualizar_paciente(1, p["id"], {"sin_recordatorios": True})
    r = o.ejecutar("leer_pendientes", {})
    assert r["cuantos"] == 0 and "no recibir recordatorios" in r["no_se_les_escribe"][0]
    assert not prepara(o, Ilma=A_ILMA)["ok"] and not almacen.empresa(1).get("tanda")


def test_RF149_preparar_no_manda_nada_y_no_se_manda_en_el_mismo_mensaje(o, almacen, whatsapp):  # noqa: F811
    r = prepara(o, Ilma=A_ILMA, Ana="Hola, Ana. ¿Te ayudo?")
    assert r["ok"] and r["preparados"] == 2 and r["de_mas_de_24_horas"] == 1 and o.hechos == []
    assert "todavía no vio" in o.ejecutar("mandar_preparados", {})["motivo"]
    assert whatsapp.enviados == [] and [m["como"] for m in la_tanda(almacen)["mensajes"]] == ["libre", "a_mano"]


def test_RF149_de_a_varios_se_suman_y_uno_se_puede_cambiar(o, almacen, servicios, ahora):
    prepara(o, Ilma=A_ILMA)
    prepara(o, Ana="Hola, Ana. ¿Te ayudo?")
    otro = nuevo(almacen, servicios, ahora, "el de Ilma que diga otra cosa")
    assert A_ILMA in otro.tanda()
    persona = f"c{almacen.contacto_por_numero(1, ILMA)['id']}"  # no hace falta que la busque otra vez
    assert otro.ejecutar("preparar_mensajes", {"mensajes": [{"persona": persona, "texto": "Hola, Ilma."}]})["preparados"] == 2
    assert [m["texto"] for m in la_tanda(almacen)["mensajes"]] == ["Hola, Ilma.", "Hola, Ana. ¿Te ayudo?"]


def test_RF149_un_precio_inventado_no_entra(o, almacen, ahora):
    almacen.actualizar_empresa(1, {"cuidar_precios": True}, ahora)
    assert "precio" in prepara(o, Ilma="Hola, Ilma. La sesión está a 77 Bs.")["motivo"]


# ------------------------------------------------------------------ RF-150: mandar
def test_RF150_con_su_si_salen_y_cuando_contestan_sigue_el_bot(o, almacen, servicios, whatsapp, asistente, ahora):  # noqa: F811
    prepara(o, Ilma=A_ILMA)
    despues = ahora + timedelta(minutes=3)
    si = nuevo(almacen, servicios, despues, "sí, mándalos")
    assert si.tanda() and si.ejecutar("mandar_preparados", {})["ok"]
    assert [n for n, _ in whatsapp.enviados] == [ILMA] and "¿En qué le podemos ayudar?" in whatsapp.enviados[0][1]
    assert estados(almacen) == {"Ilma Rojas": "mandado"} and la_tanda(almacen)["estado"] == "hecha"
    assert "Ya le escribí a 1 persona" in almacen.empresa(1)["chat_app"][-1]["texto"]
    asistente.respuestas = ["Claro, le ayudo."]
    assert llega(servicios, almacen, "Sí, quiero una cita", despues + timedelta(minutes=5)) == "respondido"
    assert not nuevo(almacen, servicios, despues, "mándalos").ejecutar("mandar_preparados", {})["ok"]  # no salen dos veces
    assert len([1 for n, t in whatsapp.enviados if "¿En qué le podemos" in t]) == 1


def test_RF150_por_voz_puede_dejar_a_alguien_afuera(o, almacen, servicios, whatsapp, ahora):  # noqa: F811
    almacen.agregar(1, ANA, "user", "hola", ahora - timedelta(hours=1))
    prepara(o, Ilma=A_ILMA, Ana="Hola, Ana. ¿Te ayudo?")
    si = nuevo(almacen, servicios, ahora, "mándalos menos a Ilma")
    si.tanda()
    assert si.ejecutar("mandar_preparados", {"sin": ["c999"]})["ok"] is False and whatsapp.enviados == []
    si.ejecutar("mandar_preparados", {"sin": [f"c{almacen.contacto_por_numero(1, ILMA)['id']}"]})
    assert [n for n, _ in whatsapp.enviados] == [ANA] and estados(almacen) == {"Ilma Rojas": "quitado", "Ana Paz": "mandado"}


def test_RF150_a_quien_escribio_mientras_tanto_no_se_le_manda(o, almacen, servicios, whatsapp, ahora):  # noqa: F811
    prepara(o, Ilma=A_ILMA)
    almacen.anotar_contacto(1, ILMA, ahora, fecha=ahora + timedelta(minutes=1), de="cliente")
    servicios.mandar_tanda(almacen.empresa(1), la_tanda(almacen)["id"], None, set(), ahora + timedelta(minutes=2))
    assert whatsapp.enviados == [] and "Ilma Rojas (ya escribió)" in almacen.empresa(1)["chat_app"][-1]["texto"]


def test_RF150_de_noche_no_salen(o, almacen, servicios, whatsapp, ahora):  # noqa: F811
    prepara(o, Ilma=A_ILMA)
    noche = ahora.replace(hour=3)  # 23:00 en Bolivia
    r = servicios.mandar_tanda(almacen.empresa(1), la_tanda(almacen)["id"], None, set(), noche)
    assert "De noche" in r["motivo"] and la_tanda(almacen)["estado"] == "lista" and whatsapp.enviados == []


def test_RF150_si_el_servidor_se_reinicia_sigue_sin_repetir(o, almacen, servicios, whatsapp, monkeypatch, ahora):  # noqa: F811
    almacen.agregar(1, ANA, "user", "hola", ahora - timedelta(hours=1))
    prepara(o, Ilma=A_ILMA, Ana="Hola, Ana. ¿Te ayudo?")
    monkeypatch.setattr(servicios, "_en_fondo", lambda f, *a: None)  # se apagó antes de empezar
    servicios.mandar_tanda(almacen.empresa(1), la_tanda(almacen)["id"], None, set(), ahora)
    t = la_tanda(almacen)
    t["mensajes"][0]["estado"] = "saliendo"  # y este quedó a medias: no se sabe si salió
    almacen.actualizar_empresa(1, {"tanda": t}, ahora)
    servicios.seguir_tanda(almacen.empresa(1), ahora + timedelta(minutes=5))
    assert whatsapp.enviados == []
    servicios.seguir_tanda(almacen.empresa(1), ahora + timedelta(minutes=15))
    assert [n for n, _ in whatsapp.enviados] == [ANA]
    assert "No pude confirmar que saliera el de Ilma Rojas" in almacen.empresa(1)["chat_app"][-1]["texto"]


def test_RF150_pasadas_24_horas_y_si_elige_pagar_va_la_plantilla_sin_saludar_dos_veces(almacen, servicios, chat, whatsapp, ahora):  # noqa: F811
    almacen.actualizar_empresa(1, {"avisos": {"activo": True, "plantillas": True}, "avisos_plantillas": {"estados": {"mensaje_del_consultorio": "APPROVED"}}}, ahora)
    o = nuevo(almacen, servicios, ahora, TODOS)
    assert prepara(o, Ana="Buenas tardes, señora Ana. ¿Todavía quiere agendar su consulta?")["de_mas_de_24_horas"] == 1
    assert not servicios.mandar_tanda(almacen.empresa(1), la_tanda(almacen)["id"], None, set(), ahora)["ok"]  # sin elegir pagar, lo manda ella
    servicios.mandar_tanda(almacen.empresa(1), la_tanda(almacen)["id"], None, set(), ahora, pagar=True)
    dicho = almacen.historial(1, ANA)[-1]["content"]
    assert estados(almacen) == {"Ana Paz": "mandado"} and dicho.startswith("Hola, Ana. Te escribimos de parte de") and "¿Todavía quiere agendar" in dicho
    assert "Buenas tardes" not in dicho


def test_RF150_si_meta_rechaza_varios_hay_un_solo_aviso(o, almacen, servicios, ahora):
    almacen.agregar(1, ANA, "user", "hola", ahora - timedelta(hours=1))
    prepara(o, Ilma=A_ILMA, Ana="Hola, Ana. ¿Te ayudo?")
    servicios.mandar_tanda(almacen.empresa(1), la_tanda(almacen)["id"], None, set(), ahora)
    for numero in (ILMA, ANA):
        servicios._seguir_encargo(almacen.empresa(1), numero, ahora, id=f"wamid.{numero}")
        e = almacen.empresa(1)
        servicios._no_llego_el_encargo(e, FallaDeEntrega(id=f"wamid.{numero}", numero=numero, codigo=131049), ahora)
    assert la_tanda(almacen)["fallas"] == [ILMA, ANA]
    assert sum("no entregó" in a["titulo"] for a in almacen.empresa(1)["bandeja"]) == 1


def test_RF150_la_pantalla_los_muestra_y_salen_solo_los_marcados(app, almacen, activa, gente, chat, whatsapp, monkeypatch, ahora):  # noqa: F811
    s = app.extensions["bot"].servicios
    monkeypatch.setattr(s, "_en_fondo", lambda f, *a: f(*a))
    monkeypatch.setattr(s, "_dormir", lambda x: None)
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    prepara(nuevo(almacen, s, ahora, TODOS), Ilma=A_ILMA, Ana="Hola, Ana. <b>¿Te ayudo?</b>")
    html = web.get("/negocio/preguntar").text
    assert "Todavía no salió ninguno" in html and A_ILMA in html and "&lt;b&gt;" in html and f"wa.me/{ANA}" in html
    tid = la_tanda(almacen)["id"]
    assert "no dejaste a nadie marcado" in web.post("/negocio/preguntar/tanda", data={"csrf": csrf, "tanda": tid}, follow_redirects=True).text
    web.post("/negocio/preguntar/tanda", data={"csrf": csrf, "tanda": tid, "a": [ILMA]})
    assert [n for n, _ in whatsapp.enviados] == [ILMA]
    web.post("/negocio/preguntar/tanda", data={"csrf": csrf, "tanda": tid, "accion": "descartar"})
    assert 'id="tanda"' not in web.get("/negocio/preguntar").text


@pytest.mark.parametrize("dicho", ["necesito pacientes", "contáctame a todos", "sí, mándalos", "escríbeles a los que no respondieron"])
def test_RF149_se_entiende_que_es_un_pedido(activa, ahora, dicho):  # noqa: F811
    assert ordenes.es_para_hacer(activa, dicho, ahora)


@pytest.mark.parametrize("hora, saludo", [(9, "Buenos días"), (15, "Buenas tardes"), (20, "Buenas noches")])
def test_RF150_el_saludo_es_el_de_la_hora_en_que_sale(ahora, hora, saludo):
    assert tandas.al_momento("Buenas tardes, Ana.", ahora.replace(hour=(hora + 4) % 24), ZONA) == f"{saludo}, Ana."


def test_RF149_sin_saludo_no_se_come_el_mensaje():
    assert tandas.sin_saludo("Hola Ana, ¿cómo estás? Queríamos saber si vienes.") == "¿cómo estás? Queríamos saber si vienes."
    larga = "queríamos saber si todavía necesitas ayuda para agendar una cita con la doctora esta semana."
    assert tandas.sin_saludo(f"Hola Ana, {larga}") == tandas.sin_saludo(f"Hola, {larga}") == tandas.sin_saludo(f"¡Hola, buenas tardes, señora Ana Paz! {larga}") == larga
    assert tandas.sin_saludo(f"Hola {larga}") == f"Hola {larga}"
    assert tandas.sin_saludo("Hola.") == "Hola." and tandas.sin_saludo("Tu cita sigue en pie, ¿verdad?") == "Tu cita sigue en pie, ¿verdad?"
    assert encargos.LARGO >= 300


def test_RF150_lo_que_whatsapp_rechaza_queda_listo_para_ella(o, almacen, servicios, whatsapp, monkeypatch, ahora):  # noqa: F811
    prepara(o, Ilma=A_ILMA)
    monkeypatch.setattr(whatsapp, "enviar_texto", lambda *a, **k: Envio(False, 131047))
    servicios.mandar_tanda(almacen.empresa(1), la_tanda(almacen)["id"], None, set(), ahora)
    assert tandas.a_mano(la_tanda(almacen)) and "listo para mandarlo tú" in almacen.empresa(1)["chat_app"][-1]["texto"]


def test_RF150_los_que_manda_ella_salen_de_la_lista_al_mandarlos(o, almacen, servicios, ahora):
    prepara(o, Ana="Hola, Ana. ¿Te ayudo con tu cita?")
    servicios.registrar_eco(almacen.empresa(1), EcoDelNegocio("e1", ANA, "text", "Hola, Ana. ¿Te ayudo con tu cita?"), ahora + timedelta(minutes=1))
    assert estados(almacen) == {"Ana Paz": "mandado"} and encargos.atiende(almacen.empresa(1), ANA, ahora + timedelta(minutes=2))


def test_RF150_en_la_pantalla_elige_mandarlo_ella_o_que_lo_mande_el_bot(app, almacen, activa, gente, chat, whatsapp, ahora):  # noqa: F811
    s = app.extensions["bot"].servicios
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    prepara(nuevo(almacen, s, ahora, TODOS), Ana="Hola, Ana. ¿Te ayudo con tu cita?")
    html = web.get("/negocio/preguntar").text
    assert "Mandarlo yo, gratis" in html and "Que lo mande el bot" not in html  # Meta todavía no aprobó la plantilla
    almacen.actualizar_empresa(1, {"avisos": {"activo": True, "plantillas": True}, "avisos_plantillas": {"estados": {"mensaje_del_consultorio": "APPROVED"}}}, ahora)
    html = web.get("/negocio/preguntar").text
    assert "Que lo mande el bot" in html and "Meta cobra de 1 a 7 centavos" in html
    web.post("/negocio/preguntar/pagar", data={"csrf": csrf, "numero": ANA})
    assert [n for n, *_ in whatsapp.plantillas_enviadas] == [ANA] and estados(almacen) == {"Ana Paz": "mandado"}
    web.post("/negocio/preguntar/pagar", data={"csrf": csrf, "numero": ANA})  # dos toques: sale uno
    assert len(whatsapp.plantillas_enviadas) == 1


# ------------------------------------------------------------------ lo que encontró la revisión automática del PR 37
def test_RF150_si_se_hace_de_noche_los_que_faltan_salen_a_la_manana(o, almacen, servicios, whatsapp, ahora):  # noqa: F811
    noche = (ahora + timedelta(days=1)).replace(hour=1, minute=0)  # 21:00 en Bolivia
    almacen.agregar(1, ILMA, "user", "hola", noche - timedelta(hours=1))
    prepara(nuevo(almacen, servicios, noche - timedelta(minutes=2), TODOS), Ilma=A_ILMA)
    tid = la_tanda(almacen)["id"]
    servicios._en_fondo = lambda f, *a: None
    assert servicios.mandar_tanda(almacen.empresa(1), tid, None, set(), noche - timedelta(minutes=1))["ok"]
    servicios._correr_tanda(1, tid, noche + timedelta(seconds=5))
    assert whatsapp.enviados == [] and la_tanda(almacen)["estado"] == "mandando"
    servicios.seguir_tanda(almacen.empresa(1), noche + timedelta(hours=11, minutes=10))
    assert whatsapp.enviados[0][1].startswith("Buenos días") and la_tanda(almacen)["estado"] == "hecha"


def test_RF150_la_tarea_de_fondo_sigue_la_tanda_cortada(app, almacen, activa, gente, chat, whatsapp, monkeypatch, ahora):  # noqa: F811
    from bot import app as modulo
    contexto = app.extensions["bot"]
    vistas = []
    monkeypatch.setattr(contexto.servicios, "seguir_tanda", lambda e, cuando: vistas.append(e["id"]))
    almacen.actualizar_empresa(1, {"tanda": {"estado": "mandando"}}, ahora)
    modulo._una_vuelta(contexto, None)
    assert vistas == [1]


def test_RF150_sumar_a_otro_no_borra_lo_que_paso_con_el_primero(o, almacen, servicios, whatsapp, ahora):  # noqa: F811
    prepara(o, Ilma=A_ILMA)
    almacen.anotar_contacto(1, ILMA, ahora, fecha=ahora + timedelta(minutes=1), de="cliente")
    despues = ahora + timedelta(minutes=2)
    prepara(nuevo(almacen, servicios, despues, "y a Ana también"), Ana="Hola, Ana. ¿Te ayudo?")
    servicios.mandar_tanda(almacen.empresa(1), la_tanda(almacen)["id"], None, set(), despues)
    assert estados(almacen)["Ilma Rojas"] == "salto:escribio" and whatsapp.enviados == []


def test_RF150_la_que_habla_de_dinero_es_solo_de_la_duena(o, almacen, servicios, chat, whatsapp, ahora):  # noqa: F811
    prepara(o, Ilma="Hola, Ilma. Nos debe 200 Bs.")
    assert la_tanda(almacen)["privado"]
    asistente = ordenes.Ordenes(almacen, almacen.empresa(1), ahora, ZONA, "Eva", False, None, servicios, "mándalos")
    assert asistente.tanda() == "" and not asistente.ejecutar("mandar_preparados", {})["ok"]
    assert not prepara(asistente, Ana="Hola, Ana.")["ok"] and whatsapp.enviados == [] and "Ilma Rojas" in estados(almacen)
