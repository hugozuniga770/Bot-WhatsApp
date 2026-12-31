"""v3.46: los avisos dentro de la app. Requisitos BOT-RF-134 (guardados y leídos), 135 (una sola pantalla), 137 («Resuelto») y 138 (la agenda del celular)."""
from datetime import timedelta

import pytest

from bot import bandeja, vistas
from bot.descanso import SIN_PAGO  # noqa: F401
from test_app import CAFE, con_marca, por_app  # noqa: F401
from test_encuesta_y_vistas import auto, bo  # noqa: F401
from test_hoy_y_solicitudes import ANA, LUIS, activa, app, entrar, notificador, pide_cita, servicios, suscripcion, whatsapp  # noqa: F401


@pytest.fixture
def web(app, almacen, por_app, ahora):  # noqa: F811
    cliente, csrf, _ = entrar(app, almacen, por_app, ahora)
    cliente.csrf = csrf
    return cliente


def escribe(almacen, numero, nombre, texto, ahora):
    t = almacen.anotar_contacto(1, numero, ahora, fecha=ahora, de="cliente", nombre_perfil=nombre)
    almacen.agregar(1, numero, "user", texto, ahora)
    return almacen.actualizar_contacto(1, t["id"], {"interes": "Piso pélvico"}) or t


# ------------------------------------------------------------------ RF-134
def test_RF134_la_notificacion_abre_a_la_persona_con_lo_que_quiere(web, almacen, servicios, notificador, por_app, ahora):  # noqa: F811
    escribe(almacen, ANA, "Ana Paz", "¿Atiende el <b>sábado</b>?", ahora)
    servicios._notificar_paciente(por_app, almacen.contacto_por_numero(1, ANA), ANA, "quiere hablar contigo")
    titulo, _, enlace = notificador.enviadas[-1][1:]
    assert titulo == "Ana Paz quiere hablar contigo" and enlace == "/negocio/avisos/1"
    html = web.get(enlace).text
    assert "Piso pélvico" in html and "¿Atiende el &lt;b&gt;sábado&lt;/b&gt;?" in html and f"https://wa.me/{ANA}" in html and f"tel:+{ANA}" in html


def test_RF134_al_abrirlo_queda_leido_y_los_demas_siguen_por_leer(web, almacen, servicios, por_app, ahora):  # noqa: F811
    for n in (ANA, LUIS):
        escribe(almacen, n, n, "hola", ahora)
        servicios.notificar(por_app, f"Aviso de {n}", "x", numeros=[n])
    assert "Avisos: 2 por leer" in web.get("/negocio/hoy").text
    web.get("/negocio/avisos/1")
    html = web.get("/negocio/avisos").text
    assert "Avisos: 1 por leer" in html and html.index(f"Aviso de {LUIS}") < html.index("Leídos <span") < html.index(f"Aviso de {ANA}")
    web.post("/negocio/avisos/1", data={"csrf": web.csrf})
    assert "Avisos: 2 por leer" in web.get("/negocio/avisos").text
    web.post("/negocio/avisos/leidos", data={"csrf": web.csrf})
    assert "por leer\"" not in web.get("/negocio/avisos").text


def test_RF134_el_que_no_es_de_nadie_queda_leido_y_sigue_a_su_pantalla(web, servicios, almacen, por_app):  # noqa: F811
    servicios._notificar_a_la_duena(por_app, "Tus cuentas están listas", "Ábrelas")
    assert web.get("/negocio/avisos/1").headers["Location"] == "/negocio/preguntar"
    assert almacen.empresa(1)["bandeja"][0]["vistos"] and web.get("/negocio/avisos/99").headers["Location"] == "/negocio/avisos"


def test_RF134_la_asistente_no_ve_los_de_la_duena_ni_los_da_por_leidos(app, almacen, servicios, por_app, ahora):  # noqa: F811
    servicios._notificar_a_la_duena(por_app, "Tus cuentas están listas", "Bs 900")
    servicios.notificar(por_app, "Hoy tienes 3 citas", "x")
    web, csrf, _ = entrar(app, almacen, por_app, ahora, "asistente")
    html = web.get("/negocio/avisos").text
    assert "Hoy tienes 3 citas" in html and "cuentas" not in html
    assert web.get("/negocio/avisos/1").headers["Location"] == "/negocio/avisos"
    web.post("/negocio/avisos/leidos", data={"csrf": csrf})
    assert [len(a["vistos"]) for a in almacen.empresa(1)["bandeja"]] == [0, 1]


def test_RF134_los_leidos_se_van_al_mes_y_los_no_leidos_se_quedan(ahora):
    viejos = [{"id": i, "titulo": "x", "texto": "", "enlace": "/", "numeros": [], "citas": [], "privado": False, "vistos": v, "fecha": (ahora - timedelta(days=40)).isoformat()}
              for i, v in ((1, [7]), (2, []))]
    assert [a["id"] for a in bandeja.con_uno_mas(viejos, "nuevo", "", "/", ahora)] == [2, 3]


def test_RF134_sin_la_app_todo_sigue_igual(app, almacen, servicios, notificador, activa, ahora):  # noqa: F811
    web, _, _ = entrar(app, almacen, activa, ahora)
    s = suscripcion()
    almacen.guardar_suscripcion(1, almacen.usuario_por_login("eva.dueno1")["id"], s["endpoint"], s, ahora)
    servicios.notificar(activa, "Hola", "x", "/negocio/pendientes", numeros=[ANA])
    assert notificador.enviadas[-1][3] == "/negocio/pendientes" and not almacen.empresa(1).get("bandeja")
    assert web.get("/negocio/avisos").status_code == 404 and "data-campana" not in web.get("/negocio/hoy").text and web.get("/negocio/pendientes").status_code == 200


def test_RF134_la_lista_de_la_manana_y_vinieron_llevan_a_cada_paciente(web, almacen, servicios, por_app, ahora):  # noqa: F811
    p = almacen.crear_paciente(1, "Ana Paz", ANA, ahora)
    c = almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": bo("2026-11-08 16:00"), "fin": bo("2026-11-08 16:30"), "estado": "confirmada"}, ahora)
    servicios.enviar_recordatorios(por_app, bo("2026-11-08 08:00"))
    a = almacen.empresa(1)["bandeja"][-1]
    assert a["titulo"].startswith("Hoy tienes 1 cita") and a["citas"] == [c["id"]] and "Ana Paz</strong>" in web.get(f"/negocio/avisos/{a['id']}").text


# ------------------------------------------------------------------ RF-135
def test_RF135_una_sola_pantalla_con_lo_urgente_arriba(web, almacen, ahora):
    pide_cita(almacen, ANA, "Ana Paz", ahora - timedelta(hours=2))
    t = pide_cita(almacen, LUIS, "Luis Gómez", ahora - timedelta(hours=1))
    almacen.actualizar_contacto(1, t["id"], {"pedido": "", "pedido_fecha": None, "llamar": ahora, "llamar_por": "Pidió que le llames."})
    assert web.get("/negocio/pendientes").headers["Location"] == "/negocio/avisos"
    html = web.get("/negocio/avisos").text
    assert html.index("Urgente: llámales") < html.index("Luis Gómez</strong>") < html.index("Pendientes: falta acordar el día") < html.index("Ana Paz</strong>")
    hoy = web.get("/negocio/hoy").text
    assert "Urgente y pendientes" in hoy and '"2 por resolver"' in hoy and 'href="/negocio/pendientes' not in hoy


def test_RF135_quien_ya_sale_arriba_no_se_repite_en_por_leer(web, almacen, servicios, por_app, ahora):  # noqa: F811
    pide_cita(almacen, ANA, "Ana Paz", ahora)
    servicios.notificar(por_app, "Ana Paz pidió una cita", "x", numeros=[ANA])
    servicios.notificar(por_app, "Ana y Luis", "x", numeros=[ANA, LUIS])  # Luis no está arriba: este sí se queda
    html = web.get("/negocio/avisos").text
    assert "Avisos: 1 por leer" in html and html.index("Ana y Luis") < html.index("Leídos <span") < html.index("Ana Paz pidió una cita")


# ------------------------------------------------------------------ RF-137
def test_RF137_lo_resuelto_queda_aparte_y_lo_puede_marcar_ella(web, almacen, ahora):
    s = almacen.crear_solicitud(1, "Eva", "Que cierre el lunes", False, "panel", ahora)
    otra = almacen.crear_solicitud(1, "Eva", "Otra cosa", False, "panel", ahora)
    web.post(f"/negocio/solicitudes/{s['id']}/resuelta", data={"csrf": web.csrf})
    html = web.get("/negocio/solicitudes").text
    assert html.index("Otra cosa") < html.index("Ya resueltos <span") < html.index("Que cierre el lunes") and "Resuelto</span>" in html
    assert [almacen.solicitud(x["id"])["estado"] for x in (s, otra)] == ["lista", "nueva"]


def test_RF137_no_marca_pedidos_de_otro_negocio(web, almacen, ahora):
    from bot.empresas import crear_empresa
    s = almacen.crear_solicitud(crear_empresa(almacen, "Otra", ahora)["id"], "Eva", "x", False, "panel", ahora)
    assert web.post(f"/negocio/solicitudes/{s['id']}/resuelta", data={"csrf": web.csrf}).status_code == 404 and almacen.solicitud(s["id"])["estado"] == "nueva"


@pytest.mark.parametrize("cuando, suena", [("2026-11-07 03:00", False), ("2026-11-07 10:00", True)])
def test_RF137_de_noche_no_suena_y_queda_en_los_avisos(almacen, servicios, notificador, por_app, cuando, suena):  # noqa: F811
    s = {**almacen.crear_solicitud(1, "Eva", "Que cierre el lunes", False, "panel", bo(cuando)), "estado": "lista", "respuesta": "Ya está"}
    servicios.avisar_de_la_solicitud(por_app, s, bo(cuando))
    assert bool(notificador.enviadas) is suena and almacen.empresa(1)["bandeja"][-1]["titulo"] == "Resuelto: lo que pediste ya está"


# ------------------------------------------------------------------ RF-138
def test_RF138_dia_semana_y_mes_juntos_con_cuantas_citas_hay(app, almacen, con_marca, ahora):  # noqa: F811
    p = almacen.crear_paciente(1, "Ana Paz", ANA, ahora)
    for h in (15, 16):
        almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": bo(f"2026-11-05 {h}:00"), "fin": bo(f"2026-11-05 {h}:30"), "estado": "confirmada"}, ahora)
    web, _, _ = entrar(app, almacen, con_marca, ahora)
    semana, dia, mes = (web.get(f"/negocio/{x}").text for x in ("semana", "dia?d=2026-11-05", "mes"))
    assert 'aria-label="2 citas"' in semana and "2 citas" in dia and all("elegir-vista" in x for x in (semana, dia, mes))
    m = vistas.menu(con_marca, "mes")
    assert [x[0] for x in m["otras"]].count("mes") == 0 and [x[3] for x in m["principales"] if x[0] == "semana"] == [True]


def test_RF138_sin_marca_el_menu_sigue_igual(app, almacen, activa, ahora):  # noqa: F811
    web, _, _ = entrar(app, almacen, activa, ahora)
    assert "elegir-vista" not in web.get("/negocio/semana").text and "mes" in [p[0] for p in vistas.pestanas(activa, "semana")]
