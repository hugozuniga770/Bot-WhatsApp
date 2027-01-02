"""v3.26: pantalla «Hoy», recordatorios a la dueña, notificaciones, solicitudes, crédito y modelo por negocio.
Requisitos BOT-RF-90 a 95."""
import base64
import json
import os
from datetime import timedelta
from types import SimpleNamespace

import pytest

from bot import agenda as A
from bot import app as aplicacion
from bot import notificaciones as N
from bot import pendientes as P
from bot import reglas, servicios as S
from bot import solicitudes as Q
from bot.app import crear_app
from bot.reglas import EcoDelNegocio, FallaDeEntrega
from bot.servicios import Servicios
from bot.whatsapp import Envio
from conftest import CLIENTE, DUENO, WhatsAppFalso, csrf_de

ZONA = "America/La_Paz"
ANA, LUIS = "59170000011", "59170000012"
PEDIDO = {"nombre": "Ana Paz", "motivo": "incontinencia", "sede": "Top Center", "preferencia": "mañana a las 18:30"}


class NotificadorFalso:
    clave_publica = "CLAVE-PUBLICA"

    def __init__(self):
        self.enviadas, self.resultado = [], "ok"

    def enviar(self, suscripcion, titulo, texto, enlace):
        self.enviadas.append((suscripcion["endpoint"], titulo, texto, enlace))
        return self.resultado


class WhatsAppConPlantillas(WhatsAppFalso):
    def __init__(self):
        super().__init__()
        self.plantillas_enviadas = []

    def enviar_plantilla(self, numero, nombre, idioma, parametros):
        self.plantillas_enviadas.append((numero, nombre, list(parametros)))
        return Envio(True)


def suscripcion(n=1, host="fcm.googleapis.com"):
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    return {"endpoint": f"https://{host}/fcm/send/{n}", "keys": {"p256dh": b64(b"\x04" + os.urandom(64)), "auth": b64(os.urandom(16))}}


@pytest.fixture
def whatsapp():
    return WhatsAppConPlantillas()


@pytest.fixture
def notificador():
    return NotificadorFalso()


@pytest.fixture
def servicios(almacen, whatsapp, asistente, notificador):
    return Servicios(almacen, lambda e: whatsapp, lambda e: asistente, notificador=notificador)


@pytest.fixture
def app(config, almacen, servicios, verificador, ahora, notificador):
    a = crear_app(config=config, almacen=almacen, servicios=servicios, verificador=verificador, ejecutar=lambda f, *x: f(*x),
                  reloj=lambda: ahora, notificador=notificador)
    a.config["TESTING"] = True
    return a


@pytest.fixture
def activa(almacen, empresa, ahora):
    return almacen.actualizar_empresa(empresa["id"], {"recordatorios": {"activo": True}}, ahora)


def usuario(almacen, empresa, ahora, rol="dueno", nombre="Rosa"):
    u, clave, _ = A.crear_usuario(almacen, empresa["id"], nombre, f"{nombre.lower()}.{rol}{empresa['id']}", rol, ahora)
    return almacen.actualizar_usuario(u["id"], {"debe_cambiar": False}), clave


@pytest.fixture
def celular(almacen, activa, ahora):
    """La dueña ya activó las notificaciones en su celular."""
    u, _ = usuario(almacen, activa, ahora)
    s = suscripcion()
    almacen.guardar_suscripcion(activa["id"], u["id"], s["endpoint"], s, ahora)
    return s


def entrar(app, almacen, empresa, ahora, rol="dueno"):
    u, clave = usuario(almacen, empresa, ahora, rol, "Eva")
    web = app.test_client()
    r = web.post("/negocio/entrar", data={"csrf": csrf_de(web.get("/negocio/entrar")), "usuario": u["usuario"], "clave": clave})
    assert r.status_code == 302
    return web, csrf_de(web.get("/negocio/semana")), r.headers["Location"]


def pide_cita(almacen, numero, nombre, cuando, de="bot"):
    t = almacen.anotar_contacto(1, numero, cuando, fecha=cuando, de=de, nombre_perfil=nombre)
    almacen.actualizar_contacto(1, t["id"], {"pedido": f"{nombre}: valoración", "pedido_fecha": cuando})
    return t


# ------------------------------------------------------------------ RF-90: hoy
def test_RF90_hoy_separa_a_quien_falta_escribirle_de_quien_ya_tiene_respuesta(almacen, servicios, activa, ahora):
    pide_cita(almacen, ANA, "Ana", ahora - timedelta(hours=2))
    pide_cita(almacen, LUIS, "Luis", ahora - timedelta(hours=3))
    servicios.registrar_eco(activa, EcoDelNegocio("e1", LUIS, "text", "Hola Luis, te espero"), ahora - timedelta(hours=1))
    p = P.lista(almacen, activa, ahora, ZONA)
    assert [(i["nombre"], i["escrito"]) for i in p["escribir"]] == [("Ana", False), ("Luis", True)]
    # v3.53: Luis contesta y vuelve a los pendientes, primero por ser el último que escribió
    almacen.anotar_contacto(1, LUIS, ahora, fecha=ahora, de="cliente", lineas_despues=[("cliente", "¡Gracias!")])
    p = P.lista(almacen, activa, ahora, ZONA)
    assert [(i["nombre"], i["escrito"]) for i in p["escribir"]] == [("Luis", False), ("Ana", False)]


def test_RF90_quien_pidio_hablar_y_volvio_a_escribir_sigue_esperando(almacen, servicios, asistente, activa, mensaje, ahora):
    asistente.respuestas = ["Le paso con la doctora. [PASAR_A_HUMANO]"]
    servicios.atender(activa, mensaje("quiero hablar con la doctora"), ahora)
    servicios.atender(activa, mensaje("¿hola?"), ahora + timedelta(minutes=30))
    [i] = P.lista(almacen, activa, ahora + timedelta(hours=1), ZONA)["escribir"]
    assert i["tipo"] == "espera" and i["escrito"] is False


def test_RF90_no_aparecen_familia_ni_ignorados_ni_pedidos_viejos(almacen, activa, ahora):
    t = pide_cita(almacen, ANA, "Tía Ana", ahora)
    almacen.actualizar_contacto(1, t["id"], {"etapa": "familia", "etapa_manual": True})
    pide_cita(almacen, LUIS, "Luis", ahora)
    pide_cita(almacen, "59170000013", "Vieja", ahora - timedelta(days=8))
    empresa = almacen.actualizar_empresa(1, {"numeros_ignorados": LUIS}, ahora)
    assert P.lista(almacen, empresa, ahora, ZONA)["escribir"] == []


def test_RF90_la_pantalla_muestra_el_pedido_con_su_cita_una_sola_vez(app, almacen, activa, ahora):
    pide_cita(almacen, ANA, "Ana Paz", ahora - timedelta(hours=2))
    A.cita_de_pedido(almacen, activa, ANA, PEDIDO, ahora, ZONA)
    A.cita_de_pedido(almacen, activa, LUIS, {**PEDIDO, "nombre": "Luis"}, ahora, ZONA)
    web, _, destino = entrar(app, almacen, activa, ahora)
    assert destino == "/negocio/hoy"
    html = web.get("/negocio/pendientes").get_data(as_text=True)
    assert html.count("Ana Paz</strong>") == 1 and "a las 18:30" in html and f'href="tel:+{ANA}"' in html
    assert "Pendientes: citas por confirmar" in html and "Luis</strong>" in html


def test_RF90_un_pago_por_revisar_no_desaparece_al_dia_siguiente(almacen, activa, ahora):
    for dias in (-1, 10):
        p = almacen.crear_paciente(1, f"Pago {dias}", ANA, ahora)
        inicio = ahora + timedelta(days=dias)
        almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": inicio, "fin": inicio + timedelta(hours=1), "estado": "por_revisar",
                               "origen": "bot"}, ahora)
    assert [c["paciente_nombre"] for c in P.lista(almacen, activa, ahora, ZONA)["pagos"]] == ["Pago -1", "Pago 10"]


def test_RF90_apagado_no_cambia_nada_en_el_panel_de_otro_negocio(app, almacen, empresa, ahora):
    web, csrf, destino = entrar(app, almacen, empresa, ahora)
    assert destino == "/negocio/semana"
    assert web.get("/negocio/hoy").status_code == 404 and web.get("/negocio/solicitudes").status_code == 404
    assert web.post("/negocio/solicitudes", data={"csrf": csrf, "texto": "algo"}).status_code == 404
    assert ">Hoy</a>\n" not in web.get("/negocio/clientes").get_data(as_text=True)


# ------------------------------------------------------------------ RF-91: recordatorios
def test_RF91_paciente_nuevo_avisa_al_momento_sin_decir_el_motivo(almacen, servicios, asistente, notificador, activa, celular, mensaje, ahora):
    asistente.herramientas_a_usar = [("pedir_cita", PEDIDO)]
    servicios.atender(activa, mensaje("quiero una cita"), ahora)
    [(_, titulo, texto, enlace)] = notificador.enviadas
    assert titulo == "Paciente nuevo: Ana Paz" and "mañana a las 18:30" in texto and enlace == "/negocio/pendientes"
    assert "incontinencia" not in titulo + texto


def test_RF91_apagado_no_manda_nada(almacen, servicios, asistente, notificador, empresa, mensaje, ahora):
    u, _ = usuario(almacen, empresa, ahora)
    s = suscripcion()
    almacen.guardar_suscripcion(empresa["id"], u["id"], s["endpoint"], s, ahora)
    asistente.herramientas_a_usar = [("pedir_cita", PEDIDO)]
    servicios.atender(empresa, mensaje("quiero una cita"), ahora)
    assert servicios.enviar_recordatorios(empresa, ahora + timedelta(hours=2)) == [] and notificador.enviadas == []


def test_RF91_si_nadie_escribio_en_una_hora_lo_recuerda_una_sola_vez(almacen, servicios, notificador, whatsapp, activa, celular, ahora):
    pide_cita(almacen, ANA, "Ana", ahora)
    assert servicios.enviar_recordatorios(activa, ahora + timedelta(minutes=45)) == []
    [(titulo, texto)] = servicios.enviar_recordatorios(activa, ahora + timedelta(minutes=60))
    assert titulo == "Ana espera tu respuesta" and "Pidió una cita hace 1 h" in texto and "llama" in texto
    assert servicios.enviar_recordatorios(activa, ahora + timedelta(minutes=75)) == []
    assert len(notificador.enviadas) == 1 and whatsapp.enviados == []  # por WhatsApp solo si se pide


def test_RF91_si_ya_le_escribio_no_lo_recuerda(almacen, servicios, activa, ahora):
    pide_cita(almacen, ANA, "Ana", ahora)
    servicios.registrar_eco(activa, EcoDelNegocio("e1", ANA, "text", "Hola Ana, te confirmo"), ahora + timedelta(minutes=5))
    assert servicios.enviar_recordatorios(activa, ahora + timedelta(minutes=90)) == []


def test_RF91_de_noche_no_molesta_y_a_la_manana_va_en_el_resumen(almacen, servicios, activa, ahora):
    noche = ahora + timedelta(hours=7)  # 23:00
    pide_cita(almacen, ANA, "Ana", noche)
    assert servicios.enviar_recordatorios(activa, noche + timedelta(hours=2)) == []
    hechos = servicios.enviar_recordatorios(activa, noche + timedelta(hours=9, minutes=5))  # 08:05
    assert hechos == [("Pendientes de hoy", "Espera tu respuesta: Ana.")]
    assert servicios.enviar_recordatorios(activa, noche + timedelta(hours=9, minutes=20)) == []


def test_RF91_a_la_noche_avisa_las_citas_de_manana_por_confirmar(almacen, servicios, activa, ahora):
    A.cita_de_pedido(almacen, activa, ANA, PEDIDO, ahora, ZONA)
    p = almacen.crear_paciente(1, "Luis Roca", LUIS, ahora)
    inicio = reglas.momento_local(reglas.dia_local(ahora, ZONA) + timedelta(days=1), "10:30", ZONA)
    almacen.crear_cita(1, {"paciente_id": p["id"], "inicio": inicio, "fin": inicio + timedelta(hours=1), "estado": "confirmada", "origen": "panel"}, ahora)
    noche = ahora + timedelta(hours=3, minutes=5)  # 19:05
    assert servicios.enviar_recordatorios(activa, noche) == [
        ("Mañana tienes 2 citas", "Falta confirmar: Ana Paz a las 18:30. Escríbele o llama hoy.")]
    assert servicios.enviar_recordatorios(activa, noche + timedelta(minutes=15)) == []


def test_RF91_por_whatsapp_usa_la_plantilla_si_meta_rechaza_despues(almacen, servicios, whatsapp, activa, ahora):
    empresa = almacen.actualizar_empresa(1, {"recordatorios": {"activo": True, "whatsapp": True},
                                             "avisos_plantillas": {"estados": {"recordatorio_agenda": "APPROVED"}}}, ahora)
    pide_cita(almacen, ANA, "Ana", ahora)
    luego = ahora + timedelta(hours=1)
    servicios.enviar_recordatorios(empresa, luego)
    assert whatsapp.enviados[-1][0] == DUENO and "Ana espera tu respuesta" in whatsapp.enviados[-1][1]
    falla = lambda i: FallaDeEntrega(i, DUENO, 131047, "")  # noqa: E731
    assert servicios.registrar_falla(empresa, falla("f1"), luego + timedelta(minutes=1)) == S.AVISO_RESCATADO
    numero, plantilla, params = whatsapp.plantillas_enviadas[0]
    assert (numero, plantilla, params[0]) == (DUENO, "recordatorio_agenda", "Rosa") and "Ana" in params[1]
    # Otra falla, mucho después, no vuelve a mandar un recordatorio viejo
    servicios._respaldos[(1, DUENO)] = (luego, "duena", ["Rosa", "viejo"])
    assert servicios.registrar_falla(empresa, falla("f2"), luego + timedelta(hours=5)) == S.FALLA_REGISTRADA
    assert len(whatsapp.plantillas_enviadas) == 1


def test_RF91_la_tarea_de_fondo_los_manda(almacen, servicios, notificador, activa, celular, ahora):
    pide_cita(almacen, ANA, "Ana", ahora - timedelta(hours=2))
    aplicacion._una_vuelta(SimpleNamespace(almacen=almacen, servicios=servicios, ahora=lambda: ahora), SimpleNamespace(revisar=lambda *a: None))
    assert [e[1] for e in notificador.enviadas] == ["Ana espera tu respuesta"]


# ------------------------------------------------------------------ RF-92: notificaciones
@pytest.mark.parametrize("cambio", [
    {"endpoint": "http://fcm.googleapis.com/x"}, {"endpoint": "https://127.0.0.1/x"}, {"endpoint": "https://malo.com/fcm.googleapis.com"},
    {"endpoint": "https://fcm.googleapis.com.malo.com/x"}, {"endpoint": "https://fcm.googleapis.com:8443/x"},
    {"endpoint": "https://fcm.googleapis.com@malo.com/x"}, {"keys": {"p256dh": "corta", "auth": "x"}}, {"keys": None}])
def test_RF92_solo_acepta_suscripciones_de_los_navegadores(cambio):
    assert N.leer_suscripcion(suscripcion()) and N.leer_suscripcion(suscripcion(host="web.push.apple.com"))
    assert N.leer_suscripcion({**suscripcion(), **cambio}) is None and N.leer_suscripcion("x") is None


def test_RF92_la_duena_activa_y_quita_su_celular(app, almacen, activa, notificador, ahora):
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    s = suscripcion()
    poner = lambda activa, token=csrf: web.post("/negocio/notificaciones", json={"activa": activa, "suscripcion": s}, headers={"X-CSRF": token})  # noqa: E731
    assert poner(True, "otro").status_code == 400
    assert poner(True).status_code == 200 and len(almacen.suscripciones(1)) == 1
    assert notificador.enviadas[0][1] == "Notificaciones activadas"
    assert poner(False).status_code == 200 and almacen.suscripciones(1) == []


def test_RF92_dice_de_que_cuenta_es_el_celular_y_no_quita_el_de_otra(app, almacen, activa, celular, ahora):
    otra, csrf, _ = entrar(app, almacen, activa, ahora)
    pedir = lambda **x: otra.post("/negocio/notificaciones", json={**x, "suscripcion": celular}, headers={"X-CSRF": csrf}).get_json()  # noqa: E731
    assert pedir(consultar=True) == {"activa": False}  # es de Rosa, no de Eva
    pedir(activa=False)
    assert len(almacen.suscripciones(1)) == 1
    pedir(activa=True)
    assert pedir(consultar=True) == {"activa": True} and len(almacen.suscripciones(1)) == 1
    assert not N.es_de(almacen, celular["endpoint"], None, None)
    almacen.guardar_suscripcion(None, None, celular["endpoint"], celular, ahora)  # el administrador, en el mismo celular
    assert N.es_de(almacen, celular["endpoint"], None, None) and pedir(consultar=True) == {"activa": False}


def test_RF92_no_le_llega_a_usuarios_desactivados_ni_a_otro_negocio(almacen, servicios, activa, celular, notificador, ahora):
    otra = almacen.crear_empresa("Otra", "otra", ahora)
    assert servicios.notificar(otra, "Hola", "x") == 0 and servicios.notificar(None, "Hola", "x") == 0
    assert servicios.notificar(activa, "Hola", "x") == 1
    almacen.actualizar_usuario(almacen.suscripciones(1)[0]["usuario_id"], {"activo": False})
    assert servicios.notificar(activa, "Hola", "x") == 0


def test_RF92_borra_el_celular_que_ya_no_existe(almacen, servicios, activa, celular, notificador):
    notificador.resultado = "falla"
    assert servicios.notificar(activa, "Hola", "x") == 0 and len(almacen.suscripciones(1)) == 1
    notificador.resultado = "vencida"
    assert servicios.notificar(activa, "Hola", "x") == 0 and almacen.suscripciones(1) == []


def test_RF92_el_celular_puede_descifrar_lo_que_manda_el_bot(monkeypatch):
    import http_ece
    import requests
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    llave, auth = ec.generate_private_key(ec.SECP256R1()), os.urandom(16)
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    sus = {"endpoint": "https://fcm.googleapis.com/fcm/send/1", "keys": {
        "p256dh": b64(llave.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)), "auth": b64(auth)}}
    assert N.leer_suscripcion(sus) == sus
    pedidos, estado = [], {"codigo": 201}

    def post(url, data=None, headers=None, **kw):
        pedidos.append((url, data, headers))
        return SimpleNamespace(status_code=estado["codigo"], reason="", text="", headers={})
    monkeypatch.setattr(requests, "post", post)
    bot = N.Notificador("secreto", "https://bot.test")
    assert bot.enviar(sus, "Paciente nuevo: Ana", "Escríbele", "/negocio/hoy") == "ok"
    url, datos, cabeceras = pedidos[0]
    assert json.loads(http_ece.decrypt(datos, private_key=llave, auth_secret=auth, version="aes128gcm")) == {
        "titulo": "Paciente nuevo: Ana", "texto": "Escríbele", "enlace": "/negocio/hoy"}
    assert url == sus["endpoint"] and bot.clave_publica in {k.lower(): v for k, v in cabeceras.items()}["authorization"]
    assert N.Notificador("secreto", "x").clave_publica == bot.clave_publica != N.Notificador("otro", "x").clave_publica
    for codigo, resultado in ((410, "vencida"), (404, "vencida"), (500, "falla")):
        estado["codigo"] = codigo
        assert bot.enviar(sus, "a", "b", "/") == resultado


def test_RF92_el_panel_se_instala_como_app(web):
    r = web.get("/sw.js")
    assert r.status_code == 200 and "javascript" in r.content_type
    assert web.get("/app-negocio.webmanifest").get_json(force=True)["start_url"] == "/negocio/"
    assert web.get("/app-panel.webmanifest").get_json(force=True)["start_url"] == "/panel/"
    assert web.get("/app-otra.webmanifest").status_code == 404


# ------------------------------------------------------------------ RF-93: solicitudes
def test_RF93_la_duena_pide_y_a_hugo_le_llega(app, almacen, activa, notificador, whatsapp, admin, ahora, monkeypatch):
    monkeypatch.setenv("AVISO_NEON_NUMERO", "591 69000000")
    s = suscripcion(9)
    almacen.guardar_suscripcion(None, None, s["endpoint"], s, ahora)
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    web.post("/negocio/solicitudes", data={"csrf": csrf, "texto": "Que el bot avise\nque <b>enero</b> no atiendo", "urgente": "1"})
    [(endpoint, titulo, texto, enlace)] = notificador.enviadas
    assert endpoint == s["endpoint"] and titulo == "URGENTE. Solicitud n.º 1 de Tienda de Prueba" and enlace == "/panel/solicitudes"
    assert whatsapp.enviados[-1][0] == "59169000000" and "no atiendo" in whatsapp.enviados[-1][1]

    adm, csrf_admin = admin
    html = adm.get("/panel/solicitudes").get_data(as_text=True)
    assert "Solicitud n.º 1 de Tienda de Prueba (Eva, 07/11/2026, urgente)" in html and "&lt;b&gt;enero" in html and "<b>enero" not in html
    dueno = almacen.usuario_por_login("eva.dueno1")
    c = suscripcion(5)
    almacen.guardar_suscripcion(1, dueno["id"], c["endpoint"], c, ahora)
    adm.post("/panel/solicitudes/1", data={"csrf": csrf_admin, "estado": "lista", "respuesta": "Ya lo dice"})
    assert notificador.enviadas[-1] == (c["endpoint"], "Resuelto: lo que pediste ya está", "Ya lo dice", "/negocio/solicitudes")
    html = web.get("/negocio/solicitudes").get_data(as_text=True)
    assert "Resuelto</span>" in html and "Ya resueltos" in html and "Ya lo dice" in html


def test_RF93_cada_negocio_ve_solo_sus_solicitudes(app, almacen, activa, servicios, ahora):
    otra = almacen.crear_empresa("Otra", "otra", ahora, {"recordatorios": {"activo": True}})
    servicios.crear_solicitud(otra, "Otro", "secreto de otra", False, "panel", ahora)
    web, csrf, _ = entrar(app, almacen, activa, ahora)
    assert "secreto de otra" not in web.get("/negocio/solicitudes").get_data(as_text=True)
    assert "Escribe qué necesitas" in web.post("/negocio/solicitudes", data={"csrf": csrf, "texto": "  "}).get_data(as_text=True)
    assert almacen.solicitudes(1) == []


def test_RF93_tambien_por_whatsapp_solo_desde_el_numero_de_la_duena(almacen, servicios, asistente, whatsapp, activa, empresa, mensaje, ahora):
    assert servicios.atender(activa, mensaje("Solicitud: cambia el precio", numero=DUENO), ahora) == S.SOLICITUD
    assert almacen.solicitudes(1)[0]["texto"] == "cambia el precio" and "n.º 1" in whatsapp.enviados[-1][1]
    assert servicios.atender(activa, mensaje("solicitud", numero=DUENO), ahora) == S.SOLICITUD
    assert servicios.atender(activa, mensaje("Solicitud: soy cliente", numero=CLIENTE), ahora) == S.RESPONDIDO
    assert servicios.atender(empresa, mensaje("Solicitud: apagado", numero=DUENO), ahora) == S.RESPONDIDO
    assert len(almacen.solicitudes(1)) == 1


def test_RF93_una_solicitud_vieja_no_se_pierde_entre_las_nuevas(admin, almacen, activa, ahora):
    almacen.crear_solicitud(1, "Rosa", "la más vieja sigue abierta", False, "panel", ahora)
    for _ in range(210):
        almacen.actualizar_solicitud(almacen.crear_solicitud(1, "Rosa", "ya hecha", False, "panel", ahora)["id"], "lista", "", ahora)
    assert "la más vieja sigue abierta" in admin[0].get("/panel/solicitudes").get_data(as_text=True)


def test_RF93_leer_el_mensaje():
    assert Q.leer_mensaje(" SOLICITUD - que diga\nesto ") == "que diga\nesto"
    assert Q.leer_mensaje("Solicitud") == "" and Q.leer_mensaje("solicitudes de cita") is None and Q.leer_mensaje("hola") is None


def test_RF93_el_admin_lo_enciende_por_negocio(admin, almacen, empresa, ahora):
    web, csrf = admin
    poner = lambda **d: web.post("/panel/empresas/1/recordatorios", data={"csrf": csrf, **d})  # noqa: E731
    poner(activo="1", minutos="5", numero="591 70000055")
    assert almacen.empresa(1)["recordatorios"] == {"activo": True, "whatsapp": False, "numero": "59170000055", "minutos": 15,
                                                           "automatico": False, "sesiones": False, "por_app": False, "google": ""}
    # el WhatsApp del negocio no puede escribirse a sí mismo
    almacen.actualizar_empresa(1, {"whatsapp_redes": "59170000077"}, ahora)
    poner(activo="1", whatsapp="1", numero="59170000077")
    assert almacen.empresa(1)["recordatorios"]["whatsapp"] is False
    assert 'id="recordatorios"' in web.get("/panel/empresas/1").get_data(as_text=True)


# ------------------------------------------------------------------ RF-94 y 95: crédito y modelo
def test_RF94_el_negocio_ve_cuanto_le_queda_y_lo_actualiza(app, almacen, empresa, ahora):
    hoy = reglas.dia_local(ahora, ZONA)
    almacen.actualizar_empresa(1, {"saldo_usd": 10.0, "saldo_desde": hoy.isoformat()}, ahora)
    almacen.sumar_uso(1, hoy, 400_000, 20_000, 1.0)  # USD 1 hoy con Sonnet
    web, csrf, _ = entrar(app, almacen, empresa, ahora)
    html = web.get("/negocio/credito").get_data(as_text=True)
    assert "9 <small>días" in html and "USD 9.00" in html and "Tokens de hoy" in html
    web.post("/negocio/credito/saldo", data={"csrf": csrf, "saldo_usd": "25,5"})
    assert almacen.empresa(1)["saldo_usd"] == 25.5
    web.post("/negocio/credito/saldo", data={"csrf": csrf, "saldo_usd": "mucho"})
    assert almacen.empresa(1)["saldo_usd"] == 25.5


def test_RF94_sin_saldo_cargado_lo_dice(app, almacen, empresa, ahora):
    web, _, _ = entrar(app, almacen, empresa, ahora)
    assert "Falta escribir cuánto saldo" in web.get("/negocio/credito").get_data(as_text=True)


def test_RF95_el_negocio_elige_haiku_o_sonnet_y_no_opus(app, almacen, empresa, ahora):
    web, csrf, _ = entrar(app, almacen, empresa, ahora)
    html = web.get("/negocio/credito").get_data(as_text=True)
    assert "Haiku" in html and "Sonnet" in html and "Opus" not in html
    elegir = lambda m: web.post("/negocio/credito/modelo", data={"csrf": csrf, "modelo": m})  # noqa: E731
    elegir("claude-haiku-5-5")
    e = almacen.empresa(1)
    assert (e["modelo"], e["precio_entrada"], e["precio_salida"]) == ("claude-haiku-5-5", 0.10, 0.50)
    elegir("claude-opus-5-5")
    assert almacen.empresa(1)["modelo"] == "claude-haiku-5-5"


def test_RF95_la_asistente_mira_pero_no_cambia(app, almacen, empresa, ahora):
    web, csrf, _ = entrar(app, almacen, empresa, ahora, "asistente")
    antes = almacen.empresa(1)
    web.post("/negocio/credito/modelo", data={"csrf": csrf, "modelo": "claude-haiku-5-5"})
    web.post("/negocio/credito/saldo", data={"csrf": csrf, "saldo_usd": "99"})
    assert almacen.empresa(1)["modelo"] == antes["modelo"] and almacen.empresa(1).get("saldo_usd") == antes.get("saldo_usd")
    assert "Cargué saldo" not in web.get("/negocio/credito").get_data(as_text=True)


# ------------------------------------------------------------------ el mismo contrato en memoria y en Postgres
def test_RF92_RF93_los_dos_almacenes_guardan_igual(almacen_contrato, ahora):
    a = almacen_contrato
    e, otra = a.crear_empresa("Uno", "uno", ahora), a.crear_empresa("Dos", "dos", ahora)
    s1 = a.crear_solicitud(e["id"], "Rosa", "algo", True, "panel", ahora)
    s2 = a.crear_solicitud(otra["id"], "Luz", "otra cosa", False, "whatsapp", ahora)
    assert [s["id"] for s in a.solicitudes()] == [s2["id"], s1["id"]] and a.solicitudes(e["id"]) == [s1] == [a.solicitud(s1["id"])]
    luego = ahora + timedelta(hours=1)
    s1 = a.actualizar_solicitud(s1["id"], "lista", "hecho", luego)
    assert (s1["estado"], s1["respuesta"], s1["creada"], s1["actualizada"]) == ("lista", "hecho", ahora, luego)
    assert a.solicitudes(limite=None, estados=Q.ABIERTAS) == [s2] and a.solicitudes(e["id"], None, Q.ABIERTAS) == []
    assert a.solicitudes(limite=1, estados=("lista",)) == [s1]
    assert a.solicitud(999) is None and a.actualizar_solicitud(999, "lista", "", ahora) is None
    u = a.crear_usuario(e["id"], "rosa", "Rosa", "dueno", "hash", ahora)
    a.guardar_suscripcion(e["id"], u["id"], "https://x/1", {"endpoint": "https://x/1"}, ahora)
    a.guardar_suscripcion(None, None, "https://x/2", {"endpoint": "https://x/2"}, ahora)
    assert N.es_de(a, "https://x/1", e["id"], u["id"]) and N.es_de(a, "https://x/2", None, None)
    assert not N.es_de(a, "https://x/1", None, None) and a.suscripcion("https://x/9") is None
    assert [s["endpoint"] for s in a.suscripciones(e["id"])] == ["https://x/1"] and a.suscripciones(otra["id"]) == []
    assert [s["endpoint"] for s in a.suscripciones(None)] == ["https://x/2"]
    a.guardar_suscripcion(None, None, "https://x/1", {"endpoint": "https://x/1"}, ahora)  # el mismo celular, ahora del admin
    assert a.suscripciones(e["id"]) == [] and len(a.suscripciones(None)) == 2
    a.borrar_suscripcion("https://x/1")
    assert len(a.suscripciones(None)) == 1
