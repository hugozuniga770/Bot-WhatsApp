"""v3.48: el panel del administrador como app. Requisitos BOT-RF-141 (diseño, ícono e instalación) y 142 (Face ID o huella)."""
from datetime import timedelta

import pytest

from bot import app_android, empresas, marca
from bot.almacen import BaseDeDatosNoDisponible
from conftest import PASSWORD, csrf_de
from test_app import Celular, _activar, _con_el_dedo
from test_hoy_y_solicitudes import (activa, app, entrar, notificador, servicios, whatsapp)  # noqa: F401


# ------------------------------------------------------------------ RF-141: negro y grises, con su ícono
def test_RF141_el_panel_es_negro_y_gris_y_se_lee():
    t = marca.tonos(marca.PANEL)
    for tono in ("fondo", "superficie", "hundido", "linea", "tinta", "tinta-suave", "tajibo", "boton"):
        canales = [int(t[tono][i:i + 2], 16) for i in (1, 3, 5)]
        assert max(canales) - min(canales) <= 10, tono  # sin el color de ninguna empresa
    assert marca._luz(t["fondo"]) < .01
    assert marca.contraste(t["tinta"], t["superficie"]) > 10 and marca.contraste(t["tinta-suave"], t["superficie"]) > 4.5
    assert marca.contraste(t["sobre-acento"], t["boton"]) > 10


def test_RF141_todo_el_panel_lleva_el_menu_y_el_estilo(admin, almacen, empresa, ahora):
    web, csrf = admin
    e = almacen.actualizar_empresa(1, {"marca": {"activa": True, "logo": "sentirse-unica"}}, ahora)
    almacen.crear_solicitud(1, "Rosa", "Que mande el QR", False, "panel", ahora)
    for ruta in ("/panel/", "/panel/solicitudes", "/panel/empresas", "/panel/acceso", "/panel/empresas/1", "/panel/empresas/1/editar", "/panel/empresas/1/canales"):
        html = web.get(ruta).text
        assert "con-marca del-panel" in html and "/panel/estilo.css" in html and "app-panel.webmanifest" in html, ruta
        assert html.count('class="menu"') == 1 and "1 por resolver" in html and html.count('aria-current="page"') == 1, ruta
    inicio = web.get("/panel/").text
    assert "/static/marcas/sentirse-unica-icono.png" in inicio and e["nombre"] in inicio  # cada empresa con su ícono
    assert "--fondo: #0a0b0d" in web.get("/panel/estilo.css").text


def test_RF141_los_negocios_y_lo_publico_no_cambian(app, web, almacen, activa, ahora):  # noqa: F811
    suyo, _, _ = entrar(app, almacen, activa, ahora)
    for html in (suyo.get("/negocio/hoy").text, web.get("/negocio/entrar").text, web.get("/automatizaciones").text):
        assert "del-panel" not in html and "panel.css" not in html


def test_RF141_agregar_una_empresa_desde_el_menu(admin, empresa):
    web, csrf = admin
    assert 'name="nombre"' in web.get("/panel/empresas").text
    assert web.post("/panel/empresas", data={"csrf": csrf, "nombre": " "}).headers["Location"].endswith("/panel/empresas")
    assert "/panel/empresas/2" in web.post("/panel/empresas", data={"csrf": csrf, "nombre": "Óptica"}).headers["Location"]


def test_RF141_se_instala_con_su_nombre_y_su_icono(web):
    m = web.get("/app-panel.webmanifest").get_json(force=True)
    assert (m["name"], m["start_url"], m["display"], m["background_color"]) == ("Empresas", "/panel/", "standalone", "#0a0b0d")
    assert web.get(m["icons"][0]["src"]).status_code == 200 and web.get("/static/panel-192.png").status_code == 200
    iphone = web.get("/app/panel", headers={"User-Agent": "iPhone"}).text
    assert "Agregar a inicio" in iphone and "entra con tu contraseña" in iphone and "usuario" not in iphone
    assert "/static/panel-192.png" in web.get("/static/sw.js").text


def test_RF141_el_apk_del_panel(web, monkeypatch):
    android = web.get("/app/panel", headers={"User-Agent": "Android"}).text
    assert "/app/panel.apk" in android and web.get("/app/panel.apk").data[:2] == b"PK"
    permisos = {p["target"]["package_name"]: p["target"]["sha256_cert_fingerprints"] for p in web.get("/.well-known/assetlinks.json").json}
    assert permisos["com.hugozuniga.empresas"] != permisos["com.sentirseunica.agenda"]  # cada app con su llave
    monkeypatch.delitem(app_android.APPS, "panel")
    sin = web.get("/app/panel", headers={"User-Agent": "Android"}).text
    assert "Agregar a la pantalla principal" in sin and 'href="/panel/"' in sin


def test_RF141_ninguna_empresa_se_queda_con_la_direccion_de_la_app(almacen, ahora):
    assert empresas.crear_empresa(almacen, "Panel", ahora)["slug"] == "panel-2"


def test_RF141_si_la_base_no_responde_la_pantalla_igual_sale(admin, almacen, monkeypatch):
    web, _ = admin

    def caida(*a, **k):
        raise BaseDeDatosNoDisponible("x")
    monkeypatch.setattr(almacen, "solicitudes", caida)
    monkeypatch.setattr(almacen, "empresas", caida)
    r = web.get("/panel/")
    assert r.status_code == 503 and "La base de datos no respondió" in r.text


# ------------------------------------------------------------------ RF-142: Face ID o huella
def _activar_admin(web, csrf, celu):
    opciones = web.post("/panel/huella/opciones", headers={"X-CSRF": csrf}).json
    assert opciones["authenticatorSelection"]["userVerification"] == "required"
    return web.post("/panel/huella", json=celu.activar(opciones), headers={"X-CSRF": csrf})


def _entrar_admin(web, celu, ruta="/panel/huella/entrar"):
    csrf = csrf_de(web.get("/panel/entrar"))
    opciones = web.post("/panel/huella/entrar/opciones", headers={"X-CSRF": csrf}).json
    return web.post(ruta, json=celu.entrar(opciones), headers={"X-CSRF": csrf})


@pytest.fixture
def con_huella(app, almacen):  # noqa: F811
    web = app.test_client()
    web.post("/panel/entrar", data={"csrf": csrf_de(web.get("/panel/entrar")), "password": PASSWORD})
    celu, csrf = Celular(), csrf_de(web.get("/panel/"))
    assert _activar_admin(web, csrf, celu).status_code == 200 and len(almacen.huellas_de(None)) == 1
    return web, csrf, celu


def test_RF142_entra_sin_contrasena(app, con_huella):  # noqa: F811
    web, csrf, celu = con_huella
    web.post("/panel/salir", data={"csrf": csrf})
    assert "/panel/entrar" in web.get("/panel/").headers["Location"] and "data-sola" in web.get("/panel/entrar").text
    r = _entrar_admin(web, celu, "/panel/huella/entrar?siguiente=/panel/solicitudes")
    assert r.status_code == 200 and r.json["ir"] == "/panel/solicitudes" and web.get("/panel/").status_code == 200
    r = _entrar_admin(app.test_client(), celu, "/panel/huella/entrar?siguiente=https://otro.com")
    assert r.json["ir"] == "/panel/"


def test_RF142_la_huella_de_un_negocio_no_abre_el_panel_ni_al_reves(app, almacen, activa, ahora, con_huella):  # noqa: F811
    _, _, celu_admin = con_huella
    suyo, csrf, _ = entrar(app, almacen, activa, ahora)
    celu = Celular()
    celu.id = b"celular-2" * 3
    assert _activar(suyo, csrf, celu).status_code == 200
    fuera = app.test_client()
    assert _entrar_admin(fuera, celu).status_code == 401 and fuera.get("/panel/").status_code == 302
    assert _con_el_dedo(fuera, celu_admin).status_code == 401 and fuera.get("/negocio/hoy").status_code == 302
    assert _entrar_admin(suyo, celu).status_code == 401 and suyo.get("/panel/").status_code == 302  # ni con su sesión abierta


def test_RF142_sin_sesion_de_administrador_no_se_activa_nada(app, almacen, activa, ahora):  # noqa: F811
    suyo, csrf, _ = entrar(app, almacen, activa, ahora)
    for web in (suyo, app.test_client()):
        for ruta in ("/panel/huella/opciones", "/panel/huella", "/panel/huella/quitar"):
            assert "/panel/entrar" in web.post(ruta, headers={"X-CSRF": csrf}).headers["Location"]
    assert not almacen.huellas_de(None)


def test_RF142_otra_llave_no_entra_y_a_los_cinco_intentos_se_bloquea(app, con_huella):  # noqa: F811
    fuera, falsa = app.test_client(), Celular()  # misma credencial, otra llave
    assert [_entrar_admin(fuera, falsa).status_code for _ in range(6)] == [401] * 5 + [429]


def test_RF142_se_vuelve_a_pedir_tras_12_horas_sin_uso(app, con_huella, ahora):  # noqa: F811
    web, _, _ = con_huella
    bot = app.extensions["bot"]
    for horas, sigue in ((11, True), (22, True), (35, False)):  # cada uso corre el plazo
        bot.reloj = lambda h=horas: ahora + timedelta(hours=h)
        assert (web.get("/panel/").status_code == 200) is sigue


def test_RF142_quitarla_cierra_la_sesion_de_los_otros_aparatos(app, almacen, con_huella):  # noqa: F811
    perdido, _, _ = con_huella
    otro = app.test_client()
    otro.post("/panel/entrar", data={"csrf": csrf_de(otro.get("/panel/entrar")), "password": PASSWORD})
    assert "Está activada en 1 aparato" in otro.get("/panel/acceso").text
    otro.post("/panel/huella/quitar", data={"csrf": csrf_de(otro.get("/panel/acceso"))})
    assert not almacen.huellas_de(None)
    assert perdido.get("/panel/").status_code == 302 and otro.get("/panel/").status_code == 200


def test_RF142_quitarla_tambien_cierra_al_que_despues_entro_con_la_contrasena(app, almacen, con_huella):  # noqa: F811
    """v3.48.1: el celular perdido tenía la huella activada, pero la última vez entró escribiendo la contraseña."""
    perdido, csrf, _ = con_huella
    perdido.post("/panel/salir", data={"csrf": csrf_de(perdido.get("/panel/acceso"))})
    assert perdido.post("/panel/entrar", data={"csrf": csrf_de(perdido.get("/panel/entrar")), "password": PASSWORD}).status_code == 302
    assert perdido.get("/panel/").status_code == 200
    otro = app.test_client()
    otro.post("/panel/entrar", data={"csrf": csrf_de(otro.get("/panel/entrar")), "password": PASSWORD})
    otro.post("/panel/huella/quitar", data={"csrf": csrf_de(otro.get("/panel/acceso"))})
    assert perdido.get("/panel/").status_code == 302 and otro.get("/panel/").status_code == 200


def test_RF142_entrar_a_un_panel_no_cierra_el_otro(app, almacen, activa, ahora, con_huella):  # noqa: F811
    web, _, celu = con_huella
    from test_hoy_y_solicitudes import usuario
    _, clave = usuario(almacen, activa, ahora)
    u = almacen.usuarios_de(1)[0]
    web.post("/negocio/entrar", data={"csrf": csrf_de(web.get("/negocio/entrar")), "usuario": u["usuario"], "clave": clave})
    assert web.get("/negocio/hoy").status_code == 200 and web.get("/panel/").status_code == 200
    assert _entrar_admin(web, celu).status_code == 200 and web.get("/negocio/hoy").status_code == 200


def test_RF142_los_dos_almacenes_guardan_la_del_administrador(almacen_contrato, ahora):
    a = almacen_contrato
    e = a.crear_empresa("Uno", "uno", ahora, {})
    u = a.crear_usuario(e["id"], "eva", "Eva", "dueno", "x", ahora)
    a.guardar_huella(None, "admin-1", "k1", 0, ahora)
    a.guardar_huella(u["id"], "eva-1", "k2", 0, ahora)
    assert [h["credencial"] for h in a.huellas_de(None)] == ["admin-1"] and a.huella("admin-1")["usuario_id"] is None
    assert [h["credencial"] for h in a.huellas_de(u["id"])] == ["eva-1"]
