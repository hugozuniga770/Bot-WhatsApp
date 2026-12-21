"""TikTok (v3.22): mensajes directos y respuestas a comentarios. Requisitos BOT-RF-84 a BOT-RF-86."""
import hashlib
import hmac
import json
from datetime import timedelta

import pytest

from bot import reglas
from bot import tiktok as T
from bot.app import crear_app
from bot.canales import Mensajeria, canal_encendido, canales_conectados
from bot.cifrado import Cifrador
from bot.servicios import CANAL_APAGADO
from conftest import WhatsAppFalso, csrf_de, PASSWORD

APP = T.AppTikTok("7000000000000000001", "secreto-de-la-app-tiktok", "https://www.tiktok.com/v2/auth/authorize?client_key=abc&scope=x&state=viejo")
CUENTA = "_000cuenta-open-id"
CONVERSACION = "0:1:ABCdef123:456"


class ApiFalsa:
    def __init__(self):
        self.llamadas = []
        self.ok = True

    def _r(self, nombre, *args, datos=None):
        self.llamadas.append((nombre, *args))
        return (True, datos or {}) if self.ok else (False, "TikTok respondió: error de prueba")

    def canjear_codigo(self, codigo, redirect_uri):
        return self._r("canjear", codigo, redirect_uri, datos={
            "access_token": "act.nuevo", "refresh_token": "rft.nuevo", "expires_in": 86400, "open_id": CUENTA,
            "scope": "comment.list,comment.list.manage,message.list.send"})

    def renovar(self, refresh):
        return self._r("renovar", refresh, datos={"access_token": "act.renovado", "refresh_token": "rft.renovado", "expires_in": 86400})

    def registrar_webhook(self, tipo, callback):
        return self._r("webhook", tipo, callback)

    def enviar_texto(self, token, cuenta, conversacion, texto):
        return self._r("enviar", token, cuenta, conversacion, texto)

    def responder_comentario(self, token, cuenta, video, comentario, texto):
        return self._r("comentario", token, cuenta, video, comentario, texto)


@pytest.fixture
def api():
    return ApiFalsa()


@pytest.fixture
def app(config, almacen, servicios, verificador, ahora, api):
    aplicacion = crear_app(config=config, almacen=almacen, servicios=servicios, verificador=verificador,
                           ejecutar=lambda f, *a: f(*a), reloj=lambda: ahora, tiktok_app=APP, tiktok_api=api)
    aplicacion.config["TESTING"] = True
    return aplicacion


def _conectar(almacen, empresa, ahora, config, vence_en=timedelta(hours=20), **cambios):
    tokens = {"access": "act.guardado", "refresh": "rft.guardado", "vence": (ahora + vence_en).timestamp()}
    return almacen.actualizar_empresa(empresa["id"], {
        "tiktok": {"open_id": CUENTA, "mensajes": True, "comentarios": True, **cambios},
        "tiktok_token_cif": Cifrador(config.clave_maestra).cifrar(json.dumps(tokens))}, ahora)


def _firmar(datos, ahora, secreto=APP.secreto):
    cuerpo = json.dumps(datos).encode()
    t = str(int(ahora.timestamp()))
    return cuerpo, f"t={t},s=" + hmac.new(secreto.encode(), t.encode() + b"." + cuerpo, hashlib.sha256).hexdigest()


def _dm(texto="Hola, ¿cuánto cuesta?", mid="msg-1", rol="personal_account"):
    contenido = {"from": "clienta123", "to": "sentirseunica", "conversation_id": CONVERSACION, "message_id": mid,
                 "from_user": {"id": "persona", "role": rol}, "to_user": {"id": CUENTA, "role": "business_account"},
                 "timestamp": 1701090879815, "type": "text", "text": {"body": texto}}
    return {"client_key": APP.app_id, "event": "im_receive_msg", "create_time": 1701090882, "user_openid": CUENTA,
            "content": json.dumps(contenido)}


def _comentario(texto="¿Precio por favor?", cid=7247303576418566913, tipo="comment", accion="insert", persona="+ABc1D2"):
    contenido = {"comment_id": cid, "video_id": 7203946942097902849, "comment_type": tipo, "comment_action": accion,
                 "unique_identifier": persona, "timestamp": 1687394416109, "text": texto}
    return {"client_key": APP.app_id, "event": "comment.update", "create_time": 1615338610, "user_openid": CUENTA,
            "content": json.dumps(contenido)}


# ------------------------------------------------------------------ reglas
def test_RF84_firma_de_tiktok(ahora):
    cuerpo, firma = _firmar({"a": 1}, ahora)
    assert T.firma_valida(cuerpo, firma, APP.secreto, ahora)
    assert not T.firma_valida(cuerpo + b" ", firma, APP.secreto, ahora)
    assert not T.firma_valida(cuerpo, firma, "otro-secreto", ahora)
    assert not T.firma_valida(cuerpo, firma, APP.secreto, ahora + timedelta(hours=1))  # aviso viejo: se rechaza
    assert not T.firma_valida(cuerpo, None, APP.secreto, ahora) and not T.firma_valida(cuerpo, "basura", APP.secreto, ahora)


def test_RF84_extrae_mensajes_y_comentarios():
    cuenta, mensajes, comentarios = T.extraer(_dm())
    assert cuenta == CUENTA and comentarios == []
    assert [(m.id, m.numero, m.tipo, m.texto, m.nombre) for m in mensajes] == [
        ("msg-1", "tt:" + CONVERSACION, "text", "Hola, ¿cuánto cuesta?", "clienta123")]
    assert T.extraer(_dm(rol="business_account"))[1] == []  # lo que manda la propia cuenta
    _, _, comentarios = T.extraer(_comentario())
    assert comentarios == [T.ComentarioTikTok("7247303576418566913", "7203946942097902849", "+ABc1D2", "¿Precio por favor?")]
    assert T.extraer(_comentario(tipo="reply"))[2] == [] and T.extraer(_comentario(accion="delete"))[2] == []
    assert T.extraer("basura") == ("", [], [])


def test_RF84_el_chat_de_tiktok_es_un_canal_mas():
    destino = "tt:" + CONVERSACION
    assert reglas.canal_de(destino) == "tiktok" and reglas.id_social(destino) == CONVERSACION
    assert reglas.etiqueta_contacto(destino) == "de TikTok (...:456)"


@pytest.mark.parametrize("texto,pide", [
    ("¿Precio?", True), ("info porfa", True), ("Dónde queda?", True), ("quiero una cita", True),
    ("Cuánto cuesta el tratamiento de ojeras", True), ("😍😍😍", False), ("Hermosa!!", False), ("jajaja", False),
    ("Me encantó el video", False)])
def test_RF85_solo_se_responden_los_comentarios_que_piden_informacion(texto, pide):
    assert T.pide_informacion(texto) is pide


def test_RF86_estado_firmado_del_enlace(ahora):
    estado = T.estado_firmado(5, "secreto", ahora)
    assert T.empresa_del_estado(estado, "secreto", ahora) == 5
    assert T.empresa_del_estado(estado, "otro", ahora) is None
    assert T.empresa_del_estado(estado, "secreto", ahora + timedelta(hours=2)) is None
    assert T.empresa_del_estado(estado.replace("5.", "6.", 1), "secreto", ahora) is None
    enlace = T.enlace_de_autorizacion(APP, estado)
    assert enlace.startswith("https://www.tiktok.com/v2/auth/authorize?") and "state=viejo" not in enlace and "client_key=abc" in enlace


# ------------------------------------------------------------------ canal en la empresa
def test_RF84_tiktok_encendido_solo_si_esta_conectado_y_con_mensajes(almacen, empresa, ahora, config):
    assert not canal_encendido(empresa, "tiktok") and "tiktok" not in canales_conectados(empresa)
    e = _conectar(almacen, empresa, ahora, config, mensajes=False)
    assert not canal_encendido(e, "tiktok") and "tiktok" in canales_conectados(e)
    e = _conectar(almacen, empresa, ahora, config)
    assert canal_encendido(e, "tiktok")


def test_RF84_la_cuenta_renueva_el_token_vencido_y_lo_guarda(almacen, empresa, ahora, config, api):
    e = _conectar(almacen, empresa, ahora, config, vence_en=timedelta(minutes=5))
    cifrador = Cifrador(config.clave_maestra)
    cuenta = T.CuentaTikTok(e, almacen, cifrador, api, reloj=lambda: ahora)
    assert cuenta.enviar_texto("tt:" + CONVERSACION, "Hola")
    assert api.llamadas[0] == ("renovar", "rft.guardado")
    assert api.llamadas[1] == ("enviar", "act.renovado", CUENTA, CONVERSACION, "Hola")
    guardado = json.loads(cifrador.descifrar(almacen.empresa(e["id"])["tiktok_token_cif"]))
    assert guardado["access"] == "act.renovado" and guardado["refresh"] == "rft.renovado"
    cuenta.enviar_texto("tt:" + CONVERSACION, "Otra vez")
    assert [x[0] for x in api.llamadas] == ["renovar", "enviar", "enviar"]  # ya no renueva


def test_RF84_mensajeria_manda_por_tiktok(almacen, empresa, ahora, config, api):
    e = _conectar(almacen, empresa, ahora, config)
    w = WhatsAppFalso()
    m = Mensajeria(w, None, T.CuentaTikTok(e, almacen, Cifrador(config.clave_maestra), api, reloj=lambda: ahora))
    assert m.enviar_botones("tt:" + CONVERSACION, "¿Qué prefieres?", ["Precios", "Ubicación"])
    assert api.llamadas[-1][-1] == "¿Qué prefieres?\n• Precios\n• Ubicación" and w.enviados == []
    assert not Mensajeria(w).enviar_texto("tt:x12345", "hola").ok


# ------------------------------------------------------------------ webhook
def test_RF84_webhook_firmado_atiende_el_mensaje_directo(web, almacen, empresa, ahora, config, whatsapp):
    e = _conectar(almacen, empresa, ahora, config)
    cuerpo, firma = _firmar(_dm(), ahora)
    r = web.post("/webhook/tiktok", data=cuerpo, headers={"Tiktok-Signature": firma, "Content-Type": "application/json"})
    assert r.status_code == 200
    assert whatsapp.enviados and whatsapp.enviados[0][0] == "tt:" + CONVERSACION  # el doble recibe todos los canales
    assert "webhook_tiktok" in almacen.actividad(e["id"])


def test_RF84_webhook_sin_firma_o_de_cuenta_ajena(web, almacen, empresa, ahora, config, whatsapp):
    _conectar(almacen, empresa, ahora, config)
    cuerpo, firma = _firmar(_dm(), ahora, secreto="otro")
    assert web.post("/webhook/tiktok", data=cuerpo, headers={"Tiktok-Signature": firma}).status_code == 403
    ajeno = _dm()
    ajeno["user_openid"] = "otra-cuenta"
    cuerpo, firma = _firmar(ajeno, ahora)
    assert web.post("/webhook/tiktok", data=cuerpo, headers={"Tiktok-Signature": firma}).status_code == 200
    assert whatsapp.enviados == []


def test_RF84_con_mensajes_apagados_no_responde(almacen, empresa, ahora, config, servicios):
    e = _conectar(almacen, empresa, ahora, config, mensajes=False)
    _, mensajes, _ = T.extraer(_dm())
    assert servicios.atender(e, mensajes[0], ahora) == CANAL_APAGADO


def test_RF85_comentario_que_pide_info_se_responde_una_vez(web, almacen, empresa, ahora, config, api):
    e = _conectar(almacen, empresa, ahora, config, respuesta_comentario="¡Hola! Te escribimos al WhatsApp 💬")
    for datos in (_comentario(), _comentario(), _comentario("¿Y dónde queda?", cid=2), _comentario("😍", cid=3, persona="otra"),
                  _comentario("info", cid=4, persona="otra")):
        cuerpo, firma = _firmar(datos, ahora)
        assert web.post("/webhook/tiktok", data=cuerpo, headers={"Tiktok-Signature": firma}).status_code == 200
    respondidos = [x for x in api.llamadas if x[0] == "comentario"]
    # el repetido no; el segundo de la misma persona en el mismo video no; el emoji no
    assert [x[4] for x in respondidos] == ["7247303576418566913", "4"]
    assert respondidos[0][5] == "¡Hola! Te escribimos al WhatsApp 💬"
    assert any("respondí un comentario" in ev["detalle"] for ev in almacen.eventos(e["id"]))


def test_RF85_comentarios_apagados_o_empresa_en_prueba_no_responde(almacen, empresa, ahora, config, api):
    e = _conectar(almacen, empresa, ahora, config, comentarios=False)
    cuenta = T.CuentaTikTok(e, almacen, Cifrador(config.clave_maestra), api, reloj=lambda: ahora)
    c = T.extraer(_comentario())[2][0]
    assert T.atender_comentario(e, c, cuenta, almacen, ahora) == "apagado"
    e = _conectar(almacen, empresa, ahora, config)
    e = almacen.actualizar_empresa(e["id"], {"estado": "revision"}, ahora)
    assert T.atender_comentario(e, c, cuenta, almacen, ahora) == "apagado" and api.llamadas == []


# ------------------------------------------------------------------ conexión desde el panel
def test_RF86_conectar_tiktok_con_el_enlace_firmado(admin, almacen, empresa, ahora, config, api):
    web, _ = admin
    pagina = web.get(f"/panel/empresas/{empresa['id']}/canales").get_data(as_text=True)
    assert "Conectar TikTok" in pagina
    estado = T.estado_firmado(empresa["id"], config.secret_key, ahora)
    r = web.get(f"/tiktok/vuelta?code=codigo-123&state={estado}")
    assert r.status_code == 200 and "TikTok conectado" in r.get_data(as_text=True)
    assert api.llamadas[0] == ("canjear", "codigo-123", "https://bot.test/tiktok/vuelta")
    e = almacen.empresa(empresa["id"])
    assert T.config_de(e)["open_id"] == CUENTA and T.conectada(e)
    assert "act.nuevo" not in json.dumps(e.get("tiktok")) and "act.nuevo" not in e["tiktok_token_cif"]  # cifrado
    assert web.get("/tiktok/vuelta?code=x&state=1.2.falso").status_code == 400


def test_RF86_interruptores_texto_webhook_y_desconectar(admin, almacen, empresa, ahora, config, api):
    web, csrf = admin
    _conectar(almacen, empresa, ahora, config, mensajes=False)
    url = f"/panel/empresas/{empresa['id']}/tiktok"
    web.post(url, data={"csrf": csrf, "accion": "mensajes", "activo": "1"})
    assert T.config_de(almacen.empresa(empresa["id"]))["mensajes"] is True
    web.post(url, data={"csrf": csrf, "accion": "texto", "respuesta": "  Escríbenos   al WhatsApp " + "x" * 300})
    assert len(T.texto_para_comentario(almacen.empresa(empresa["id"]))) == T.LIMITE_COMENTARIO
    web.post(url, data={"csrf": csrf, "accion": "webhook"})
    assert [x[1] for x in api.llamadas if x[0] == "webhook"] == ["DIRECT_MESSAGE", "COMMENT"]
    web.post(url, data={"csrf": csrf, "accion": "desconectar"})
    e = almacen.empresa(empresa["id"])
    assert not T.conectada(e) and not canal_encendido(e, "tiktok")
