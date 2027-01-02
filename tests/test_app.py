"""v3.45: la app del negocio. Requisitos BOT-RF-128 (app y colores al abrir), 129 (hablarle por la app), 130 (huella) y 131 (colores)."""
import base64
import hashlib
import io
import json
import struct
from datetime import timedelta

import cbor2
import pytest
from PIL import Image, ImageDraw
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from bot import agenda as A
from bot import app_android, encendido, huella, logos, marca, vistas
from conftest import DUENO, csrf_de
from test_encuesta_y_vistas import a_la_duena, auto, bo  # noqa: F401
from test_hoy_y_solicitudes import (activa, app, celular, entrar, notificador, pide_cita, servicios, suscripcion, usuario,  # noqa: F401
                                    whatsapp)
from test_sesiones import dice, seguimiento, vino

SITIO, ORIGEN = "bot.test", "https://bot.test"  # url_publica de conftest.config
CAFE = {"activa": True, "fondo": "#3a2a22", "acento": "#e9822a", "letras": "elegante", "logo": "sentirse-unica"}


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class Celular:
    """Un celular con lector de huella: guarda la llave privada y firma como lo hace Android."""

    def __init__(self):
        self.llave, self.id, self.origen, self.verificado = ec.generate_private_key(ec.SECP256R1()), b"celular-1" * 3, ORIGEN, True

    def _datos(self, extra=b"", marcas=0):
        return hashlib.sha256(SITIO.encode()).digest() + bytes([1 | (4 if self.verificado else 0) | marcas]) + struct.pack(">I", 0) + extra

    def _cliente(self, tipo, reto):
        return json.dumps({"type": tipo, "challenge": reto, "origin": self.origen, "crossOrigin": False}).encode()

    def activar(self, opciones):
        n = self.llave.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")})
        datos = self._datos(bytes(16) + struct.pack(">H", len(self.id)) + self.id + cose, 0x40)
        return {"id": _b64(self.id), "rawId": _b64(self.id), "type": "public-key", "response": {
            "clientDataJSON": _b64(self._cliente("webauthn.create", opciones["challenge"])),
            "attestationObject": _b64(cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": datos}))}}

    def entrar(self, opciones):
        cliente, datos = self._cliente("webauthn.get", opciones["challenge"]), self._datos()
        firma = self.llave.sign(datos + hashlib.sha256(cliente).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": _b64(self.id), "rawId": _b64(self.id), "type": "public-key", "response": {
            "clientDataJSON": _b64(cliente), "authenticatorData": _b64(datos), "signature": _b64(firma), "userHandle": None}}


@pytest.fixture
def con_marca(almacen, activa, ahora):  # noqa: F811
    return almacen.actualizar_empresa(1, {"marca": CAFE, "preguntas_duena": True}, ahora)


@pytest.fixture
def por_app(almacen, auto, ahora):  # noqa: F811
    """Todo automático, sesiones y la app, con las notificaciones ya activadas en el celular de la dueña."""
    e = almacen.actualizar_empresa(1, {"preguntas_duena": True, "recordatorios": {**auto["recordatorios"], "sesiones": True, "por_app": True}}, ahora)
    u, _ = usuario(almacen, e, ahora)
    s = suscripcion()
    almacen.guardar_suscripcion(1, u["id"], s["endpoint"], s, ahora)
    return e


# ------------------------------------------------------------------ RF-128: la app
def test_RF128_android_reconoce_la_app_y_se_baja(app, almacen, con_marca):  # noqa: F811
    web = app.test_client()
    permisos = web.get("/.well-known/assetlinks.json").json
    assert "com.sentirseunica.agenda" in [p["target"]["package_name"] for p in permisos]
    assert all(len(f.split(":")) == 32 for p in permisos for f in p["target"]["sha256_cert_fingerprints"])
    slug = con_marca["slug"]
    assert web.get(f"/app/{slug}.apk").status_code == 404 and web.get("/app/no-existe").status_code == 404
    pagina = web.get(f"/app/{slug}", headers={"User-Agent": "iPhone"}).text
    assert "Agregar a inicio" in pagina and "En Android" not in pagina


def test_RF128_el_apk_publicado_esta_completo(app, almacen, con_marca, monkeypatch):  # noqa: F811
    monkeypatch.setitem(app_android.APPS, con_marca["slug"], app_android.APPS["sentirse-unica"])
    monkeypatch.setattr(app_android, "de", lambda slug: {"archivo": "sentirse-unica.apk", "version": "1.0"})
    r = app.test_client().get(f"/app/{con_marca['slug']}.apk")
    assert r.mimetype == "application/vnd.android.package-archive" and r.data[:2] == b"PK" and "attachment" in r.headers["Content-Disposition"]


def test_RF128_al_abrir_ya_sale_con_los_colores_del_negocio(app, almacen, con_marca):  # noqa: F811
    web, slug = app.test_client(), con_marca["slug"]
    assert "negocio.css" not in web.get("/negocio/entrar").text
    assert web.get(f"/negocio/?negocio={slug}").status_code == 302
    pagina = web.get("/negocio/entrar").text
    assert f"/negocio/marca/{slug}.css" in pagina and "marcas/sentirse-unica.png" in pagina
    m = web.get(f"/app-negocio.webmanifest?negocio={slug}").json
    assert m["name"] == con_marca["nombre"] and slug in m["start_url"] and m["display"] == "standalone"
    assert web.get("/app-negocio.webmanifest").json["name"] == "Mi agenda"


# ------------------------------------------------------------------ RF-129: hablarle por la app
def test_RF129_le_habla_por_la_app_y_ella_contesta_ahi(app, almacen, servicios, whatsapp, asistente, notificador, por_app):  # noqa: F811
    a = vino(almacen, bo("2026-11-07 15:00"))
    servicios.enviar_recordatorios(por_app, bo("2026-11-07 17:30"))
    assert not a_la_duena(whatsapp)
    titulo, texto, enlace = notificador.enviadas[-1][1:]
    assert titulo == "¿Cómo quedó Ana Paz?" and enlace == "/negocio/avisos/1" and "5 de 5" not in texto  # con el celular bloqueado no se ve el detalle
    asistente.respuestas = [dice({"n": 1, "sesiones": 5, "cada_dias": 7, "cobrado": 250, "pago": "qr"})]
    servicios.conversar(almacen.empresa(1), "5 más, cada semana, 250 por QR", bo("2026-11-07 18:00"))
    assert seguimiento(almacen, a)["faltan"] == 5 and almacen.cita(1, a["id"])["cobrado"] == 250 and not whatsapp.enviados
    chat = almacen.empresa(1)["chat_app"]
    assert [m["de"] for m in chat[-3:]] == ["bot", "yo", "bot"] and "le faltan 5 sesiones" in chat[-1]["texto"] and all(m["privado"] for m in chat[-3:])


def test_RF129_sin_notificaciones_sigue_por_whatsapp(almacen, servicios, whatsapp, notificador, por_app):  # noqa: F811
    vino(almacen, bo("2026-11-07 15:00"))
    notificador.resultado = "vencida"  # borró la app
    servicios.enviar_recordatorios(por_app, bo("2026-11-07 17:30"))
    assert len(a_la_duena(whatsapp)) == 1 and not almacen.empresa(1).get("chat_app")


def test_RF129_solo_la_asistente_con_notificaciones_no_cuenta(almacen, servicios, auto, ahora):  # noqa: F811
    e = almacen.actualizar_empresa(1, {"recordatorios": {**auto["recordatorios"], "por_app": True}}, ahora)
    u, _ = usuario(almacen, e, ahora, "asistente", "Jorge")
    s = suscripcion(2)
    almacen.guardar_suscripcion(1, u["id"], s["endpoint"], s, ahora)
    assert not servicios._por_la_app(e, "hola", ahora, None)


def test_RF129_la_asistente_no_ve_lo_que_es_de_la_duena(app, almacen, servicios, por_app, ahora):  # noqa: F811
    servicios._anotar_en_la_app(1, ahora, {"de": "bot", "texto": "Hoy cobraste Bs 900", "privado": True}, {"de": "yo", "texto": "¿y mañana?"})
    web, _, _ = entrar(app, almacen, por_app, ahora, "asistente")
    pagina = web.get("/negocio/preguntar").text
    assert "Bs 900" not in pagina and "¿y mañana?" in pagina
    web, _, _ = entrar(app, almacen, por_app, ahora)
    assert "Bs 900" in web.get("/negocio/preguntar").text


def test_RF129_en_el_chat_tambien_pide_cambios_y_pregunta(almacen, servicios, asistente, por_app, ahora):  # noqa: F811
    servicios.conversar(almacen.empresa(1), "Solicitud: quiero otro color", ahora)
    assert almacen.solicitudes(1)[0]["texto"] == "quiero otro color" and "solicitud n.º" in almacen.empresa(1)["chat_app"][-1]["texto"]
    asistente.respuestas = ["Hoy no tienes citas."]
    servicios.conversar(almacen.empresa(1), "¿Qué tengo hoy?", ahora)
    assert almacen.empresa(1)["chat_app"][-1]["texto"] == "Hoy no tienes citas."
    asistente.respuestas = ["NADA"]
    servicios.conversar(almacen.empresa(1), "comprar algodón", ahora)
    assert "Pregúntame" in almacen.empresa(1)["chat_app"][-1]["texto"]


def test_RF129_los_avisos_de_pacientes_van_a_la_app_y_a_las_copias(almacen, servicios, whatsapp, notificador, por_app, ahora):  # noqa: F811
    e = almacen.actualizar_empresa(1, {"avisos": {**(por_app.get("avisos") or {}), "copias": f"Hugo {DUENO}"}}, ahora)
    servicios._avisar_del_paciente(e, whatsapp, "📅 Ana quiere cambiar su cita", "59170000011", ahora, ("Ana pidió cambiar su cita", "Era el lunes."))
    assert notificador.enviadas[-1][1] == "Ana pidió cambiar su cita" and "Ana quiere cambiar" in almacen.empresa(1)["chat_app"][-1]["texto"]


# ------------------------------------------------------------------ RF-130: huella
def _activar(web, csrf, celu):
    opciones = web.post("/negocio/huella/opciones", headers={"X-CSRF": csrf}).json
    assert opciones["authenticatorSelection"]["userVerification"] == "required"
    return web.post("/negocio/huella", json=celu.activar(opciones), headers={"X-CSRF": csrf})


def _con_el_dedo(web, celu, cambiar=None):
    csrf = csrf_de(web.get("/negocio/entrar"))
    opciones = web.post("/negocio/huella/entrar/opciones", headers={"X-CSRF": csrf}).json
    if cambiar:
        cambiar(opciones)
    return web.post("/negocio/huella/entrar", json=celu.entrar(opciones), headers={"X-CSRF": csrf})


def test_RF130_activa_la_huella_y_entra_sin_contrasena(app, almacen, activa, ahora):  # noqa: F811
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    celu = Celular()
    assert _activar(web, csrf, celu).status_code == 200
    web.post("/negocio/salir", data={"csrf": csrf})
    r = _con_el_dedo(web, celu)
    assert r.status_code == 200 and r.json["ir"] == "/negocio/hoy" and web.get("/negocio/hoy").status_code == 200


def test_RF130_no_entra_con_otra_llave_otro_sitio_un_reto_viejo_ni_sin_dedo(app, almacen, activa, ahora):  # noqa: F811
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    celu = Celular()
    assert _activar(web, csrf, celu).status_code == 200
    otra = Celular()  # misma credencial, otra llave
    fuera = app.test_client()
    assert _con_el_dedo(fuera, otra).status_code == 401
    assert _con_el_dedo(fuera, celu, lambda o: o.update(challenge=_b64(b"x" * 32))).status_code == 401
    celu.origen = "https://parecido.com"
    assert _con_el_dedo(fuera, celu).status_code == 401
    celu.origen, celu.verificado = ORIGEN, False
    assert _con_el_dedo(fuera, celu).status_code == 401
    celu.verificado = True
    csrf = csrf_de(fuera.get("/negocio/entrar"))
    respuesta = celu.entrar(fuera.post("/negocio/huella/entrar/opciones", headers={"X-CSRF": csrf}).json)
    assert fuera.post("/negocio/huella/entrar", json=respuesta).status_code == 400  # sin CSRF
    assert fuera.get("/negocio/hoy").status_code == 302
    assert _con_el_dedo(fuera, celu).status_code == 200  # la misma huella, bien usada, sí entra


def test_RF130_una_clave_nueva_del_administrador_borra_las_huellas(app, almacen, activa, ahora):  # noqa: F811
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    celu = Celular()
    assert _activar(web, csrf, celu).status_code == 200
    [u] = almacen.usuarios_de(1)
    A.restablecer_clave(almacen, u["id"])
    assert not almacen.huellas_de(u["id"]) and _con_el_dedo(app.test_client(), celu).status_code == 401


def test_RF130_con_huella_se_vuelve_a_pedir_tras_12_horas(app, almacen, activa, ahora):  # noqa: F811
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    assert _activar(web, csrf, Celular()).status_code == 200
    reloj = app.extensions["bot"].reloj
    app.extensions["bot"].reloj = lambda: ahora + timedelta(hours=11)
    assert web.get("/negocio/hoy").status_code == 200
    app.extensions["bot"].reloj = lambda: ahora + timedelta(hours=24)
    assert "/negocio/entrar" in web.get("/negocio/hoy").headers["Location"]
    app.extensions["bot"].reloj = reloj


def test_RF130_los_dos_almacenes_guardan_igual(almacen_contrato, ahora):
    a = almacen_contrato
    e = a.crear_empresa("Uno", "uno", ahora, {})
    u = a.crear_usuario(e["id"], "eva", "Eva", "dueno", "x", ahora)
    a.guardar_huella(u["id"], "c1", "k1", 0, ahora)
    a.guardar_huella(u["id"], "c2", "k2", 0, ahora + timedelta(minutes=1))
    a.anotar_uso_de_huella("c1", 7)
    assert [h["credencial"] for h in a.huellas_de(u["id"])] == ["c2", "c1"] and a.huella("c1")["usos"] == 7
    a.borrar_huella("c1")
    assert a.huella("c1") is None and a.huella("c2")["clave_publica"] == "k2"


# ------------------------------------------------------------------ RF-131: colores
@pytest.mark.parametrize("fondo, acento", [("#3a2a22", "#e9822a"), ("#ffffff", "#ffff00"), ("#0b3d91", "#0b3d91"), ("#000000", "#000000"), ("#7a1fa2", "#d81b60")])
def test_RF131_con_cualquier_color_queda_oscuro_y_se_lee(fondo, acento):
    t = marca.tonos({"fondo": fondo, "acento": acento})
    assert marca._luz(t["fondo"]) <= 0.012
    for texto, encima, minimo in (("tinta", "superficie", 7), ("tinta-suave", "superficie", 4.5), ("tajibo", "superficie", 4.5), ("boton", "superficie", 3), ("sobre-acento", "boton", 4.5)):
        assert marca.contraste(t[texto], t[encima]) >= minimo, (texto, t)


def test_RF131_el_boton_conserva_el_color_de_la_empresa():
    for acento in ("#d62839", "#e9822a", "#13a89e"):
        boton = marca.tonos({"fondo": "#1b1b1d", "acento": acento})["boton"]
        assert max(abs(a - b) for a, b in zip(logos._hexa(boton), logos._hexa(acento))) < 14  # a simple vista, el mismo


def test_RF131_se_elige_por_negocio_y_los_demas_no_cambian(app, almacen, activa, ahora):  # noqa: F811
    web, _, _ = entrar(app, almacen, activa, ahora)
    assert "negocio.css" not in web.get("/negocio/hoy").text and web.get(f"/negocio/marca/{activa['slug']}.css").status_code == 404
    almacen.actualizar_empresa(1, {"marca": CAFE, "preguntas_duena": True}, ahora)
    pagina = web.get("/negocio/hoy").text
    assert 'class="menu"' in pagina and "Mi bot" in pagina and "Contraseña y huella" in pagina
    assert "--tajibo: #e9822a" in web.get(f"/negocio/marca/{activa['slug']}.css").text


def test_RF131_un_color_o_un_logo_raro_no_entra_al_css():
    m = marca.de({"slug": "x", "marca": {"activa": True, "fondo": "red;}body{", "acento": None, "letras": "otra", "logo": "../../secreto"}})
    assert m["fondo"] == marca.POR_DEFECTO["fondo"] and m["logo"] == "" and m["letras"] == "moderna"


def _logo(color, fondo=(0, 0, 0, 0), tamano=(600, 300), formato="PNG"):
    """Una barra de ese color, con aire alrededor."""
    img = Image.new("RGBA", tamano, fondo)
    ImageDraw.Draw(img).rectangle((tamano[0] * .2, tamano[1] * .3, tamano[0] * .8, tamano[1] * .7), fill=color)
    salida = io.BytesIO()
    (img.convert("RGB") if formato == "JPEG" else img).save(salida, format=formato)
    return salida.getvalue()


@pytest.mark.parametrize("color, fondo, formato, placa", [
    ("#ffffff", (0, 0, 0, 0), "PNG", None), ("#e9822a", (0, 0, 0, 0), "WEBP", None),  # claros: se ven solos
    ("#000000", (0, 0, 0, 0), "PNG", logos.PLACA), ("#0b1f4d", (0, 0, 0, 0), "PNG", logos.PLACA),  # oscuros: se perderían
    ("#0b3d91", (255, 255, 255, 255), "JPEG", "#ffffff"), ("#c9a227", (10, 20, 40, 255), "PNG", None)])  # con su propio fondo: el oscuro se le quita
def test_RF131_el_logo_siempre_se_ve_entero(color, fondo, formato, placa):
    listo = logos.preparar(_logo(color, fondo, formato=formato))
    assert (listo["placa"] is None) == (placa is None)
    img = Image.open(io.BytesIO(listo["logo"])).convert("RGBA")
    borde, centro = img.getpixel((img.width // 2, 6)), img.getpixel((img.width // 2, img.height // 2))
    debajo = logos._hex(borde) if placa else logos.OSCURO
    assert marca.contraste(logos._hex(centro), debajo) > 2.2 and max(abs(a - b) for a, b in zip(centro, logos._hexa(color))) < 8
    if placa:
        assert max(abs(a - b) for a, b in zip(borde, logos._hexa(placa))) < 8 and img.getpixel((0, 0))[3] < 40  # puntas redondeadas
        aire = round(img.height * .16 / 1.32)
        assert abs((img.width - 2 * aire) / (img.height - 2 * aire) - 3) < .1  # 360 x 120: sin deformar
    else:
        assert abs(img.width / img.height - 3) < .05


@pytest.mark.parametrize("tamano", [(900, 150), (150, 900), (500, 500)])
def test_RF131_el_icono_lleva_el_logo_completo(tamano):
    img = Image.open(io.BytesIO(logos.icono(logos.preparar(_logo("#ffffff", tamano=tamano))["logo"], "#101418")))
    caja = img.convert("L").point(lambda v: 255 if v > 128 else 0).getbbox()
    assert img.size == (512, 512) and caja[0] >= 70 and caja[1] >= 70 and caja[2] <= 442 and caja[3] <= 442
    ancho, alto = tamano[0] * .6, tamano[1] * .4
    assert abs((caja[2] - caja[0]) / (caja[3] - caja[1]) / (ancho / alto) - 1) < .08


def test_RF131_los_colores_salen_del_logo():
    c = logos.preparar(_logo("#1f9d8a", (255, 255, 255, 255)))
    assert c["acento"] == "#1f9d8a" and marca._luz(c["fondo"]) < .05
    assert logos.preparar(_logo("#000000"))["fondo"] == "#1b1b1d"  # sin colores: neutro


def test_RF131_el_logo_se_sube_en_el_panel_y_no_se_pierde(app, admin, almacen, activa, ahora):  # noqa: F811
    (web, csrf), slug = admin, activa["slug"]
    r = web.post("/panel/empresas/1/marca", data={"csrf": csrf, "activa": "1", "letras": "elegante", "colores_del_logo": "1", "logo": (io.BytesIO(_logo("#1f9d8a")), "l.png")})
    m = almacen.empresa(1)["marca"]
    assert r.status_code == 302 and m["acento"] == "#1f9d8a" and m["letras"] == "elegante" and m["logo_id"] and m["icono_id"]
    vista = marca.de(almacen.empresa(1))
    fuera = app.test_client()
    pagina = fuera.get(f"/negocio/entrar?negocio={slug}").text
    assert vista["logo"] in pagina and vista["icono"] in pagina
    for url in (vista["logo"], vista["icono"]):
        r = fuera.get(url)
        assert r.status_code == 200 and r.mimetype == "image/png" and "immutable" in r.headers["Cache-Control"]
    assert fuera.get(f"/app-negocio.webmanifest?negocio={slug}").json["icons"][0]["src"] == vista["icono"]
    # guardar otra vez sin elegir archivo no lo borra; cambiar el fondo solo rehace el ícono
    web.post("/panel/empresas/1/marca", data={"csrf": csrf, "activa": "1", "letras": "elegante", "fondo": "#301020", "acento": "#1f9d8a"})
    despues = almacen.empresa(1)["marca"]
    assert despues["logo_id"] == m["logo_id"] and despues["icono_id"] != m["icono_id"] and despues["fondo"] == "#301020"
    # uno roto no cambia nada, y el logo anterior sigue guardado aunque se cambie
    web.post("/panel/empresas/1/marca", data={"csrf": csrf, "activa": "1", "logo": (io.BytesIO(b"\x89PNG roto"), "l.png")})
    web.post("/panel/empresas/1/marca", data={"csrf": csrf, "activa": "1", "logo": (io.BytesIO(b"<svg onload=alert(1)>"), "l.svg")})
    assert almacen.empresa(1)["marca"] == despues
    web.post("/panel/empresas/1/marca", data={"csrf": csrf, "activa": "1", "logo": (io.BytesIO(_logo("#ffffff")), "l.png")})
    assert almacen.empresa(1)["marca"]["logo_id"] != m["logo_id"] and almacen.archivo(1, m["logo_id"])


def test_RF131_por_la_direccion_del_logo_no_sale_otro_archivo(app, almacen, con_marca, ahora):  # noqa: F811
    aid = almacen.guardar_archivo(1, "comprobante", "image/png", _logo("#ffffff"), ahora)
    web = app.test_client()
    assert web.get(f"/marca/{con_marca['slug']}/{aid}.png").status_code == 404 and web.get(f"/marca/no-existe/{aid}.png").status_code == 404


def test_RF131_el_menu_respeta_las_pestanas_escondidas():
    e = {"recordatorios": {"activo": True}, "vistas_ocultas": ["pacientes", "pagos"], "preguntas_duena": True}
    m = vistas.menu(e, "preguntar")
    assert [(c, actual) for c, _, _, actual in m["principales"]] == [("hoy", False), ("semana", False), ("preguntar", True)]
    assert "pagos" not in [x[0] for x in m["otras"]]


def test_RF128_se_enciende_una_vez_y_solo_para_ella(almacen, empresa, ahora):
    encendido.encender(almacen, ahora)
    assert not almacen.empresa(1).get("marca")
    almacen.actualizar_empresa(1, {"whatsapp_redes": encendido.SENTIRSE_UNICA}, ahora)
    encendido.encender(almacen, ahora)
    e = almacen.empresa(1)
    assert e["marca"]["acento"] == "#e9822a" and e["recordatorios"]["por_app"] is True
    almacen.actualizar_empresa(1, {"marca": {**e["marca"], "activa": False}}, ahora)
    encendido.encender(almacen, ahora)
    assert almacen.empresa(1)["marca"]["activa"] is False and huella.SIN_USAR == timedelta(hours=12)
