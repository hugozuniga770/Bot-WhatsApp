"""Herramientas de venta por WhatsApp (v3.6). Requisitos BOT-RF-44 a 47."""
from datetime import timedelta

from bot import reglas, ventas
from bot.asistente import Asistente
from bot.reglas import MensajeEntrante
from bot.servicios import RESPONDIDO, Servicios
from conftest import CLIENTE, DUENO, AsistenteFalso, WhatsAppFalso, csrf_de
from test_negocio import _sesion

FIRMA = "firma-de-prueba"


class WhatsAppConBotones(WhatsAppFalso):
    def __init__(self):
        super().__init__()
        self.botones, self.escribiendo = [], []

    def enviar_botones(self, numero, texto, opciones):
        self.botones.append((numero, texto, list(opciones)))
        return _ok()

    def marcar_escribiendo(self, numero, mensaje_id):
        self.escribiendo.append((numero, mensaje_id))
        return True


def _ok():
    from bot.whatsapp import Envio
    return Envio(True)


def _servicios(almacen, whatsapp, asistente):
    return Servicios(almacen, lambda e: whatsapp, lambda e: asistente, url_base="https://bot.test",
                     firmar=lambda texto: f"{FIRMA}-{texto}")


# ------------------------------------------------------------------ BOT-RF-44: pedir cita sin callar al bot
def test_RF44_el_bot_anota_el_pedido_de_cita_avisa_al_dueno_y_sigue_atendiendo(almacen, empresa, ahora):
    whatsapp, asistente = WhatsAppConBotones(), AsistenteFalso()
    asistente.herramientas_a_usar = [("pedir_cita", {"nombre": "Ana Pérez", "motivo": "Depilación láser",
                                                     "sede": "Top Center", "preferencia": "martes en la tarde"})]
    asistente.respuestas = ["Listo, Ana: anoté tu pedido para el martes en la tarde. Giovanna te confirma por aquí 😊"]
    servicios = _servicios(almacen, whatsapp, asistente)
    msg = MensajeEntrante("wamid.1", CLIENTE, "text", "Quiero agendar el martes en la tarde, soy Ana")
    assert servicios.atender(empresa, msg, ahora) == RESPONDIDO
    assert asistente.resultados[0]["ok"] and asistente.resultados[0]["registrado"]
    t = almacen.contacto_por_numero(empresa["id"], CLIENTE)
    assert t["pedido"] == "Ana Pérez: Depilación láser · Top Center · martes en la tarde" and t["pedido_fecha"] == ahora
    assert (t["nombre"], t["interes"]) == ("Ana Pérez", "Depilación láser")
    assert any(e["tipo"] == "pedido" for e in almacen.eventos(empresa["id"]))
    aviso = [texto for numero, texto in whatsapp.enviados if numero == DUENO]
    assert aviso and "Ana Pérez" in aviso[0] and "martes en la tarde" in aviso[0]
    # No se pausa: el siguiente mensaje también lo responde el bot
    assert almacen.pausado_hasta(empresa["id"], CLIENTE) is None
    assert whatsapp.escribiendo == [(CLIENTE, "wamid.1")]  # «escribiendo…» antes de responder
    # El historial dice lo que anotó (para que Claude no lo vuelva a pedir)
    assert "Anotaste el pedido de cita" in almacen.historial(empresa["id"], CLIENTE)[-1]["content"]


def test_RF44_sin_nombre_o_sin_horario_no_se_anota(almacen, empresa, ahora):
    whatsapp, asistente = WhatsAppConBotones(), AsistenteFalso()
    asistente.herramientas_a_usar = [("pedir_cita", {"nombre": "", "motivo": "Botox", "preferencia": ""})]
    _servicios(almacen, whatsapp, asistente).atender(empresa, MensajeEntrante("w2", CLIENTE, "text", "Botox"), ahora)
    assert asistente.resultados[0] == {"ok": False, "motivo": "faltan_datos", "faltan": ["nombre", "preferencia"]}
    assert not (almacen.contacto_por_numero(empresa["id"], CLIENTE) or {}).get("pedido")


def test_RF44_el_manual_ya_no_manda_a_pasar_la_conversacion_para_agendar(config, empresa):
    from bot.manual import componer
    manual = componer(config.plantilla_manual, empresa)
    assert "Para agendar NO pases la conversación" in manual and "Cómo ayudas a que agende" in manual
    assert "quiera confirmar una compra, un pedido o una reserva" not in manual
    # En WhatsApp las herramientas de venta van siempre; con la agenda activa, sin pedir_cita
    assert [h["name"] for h in ventas.herramientas()] == ["pedir_cita", "enviar_botones", "enviar_imagen_servicios"]
    assert "pedir_cita" not in [h["name"] for h in ventas.herramientas(con_pedido=False)]
    assert "pedir_cita" not in ventas.instrucciones("Rosa", con_pedido=False)


# ------------------------------------------------------------------ BOT-RF-45: botones
def test_RF45_botones_y_lo_que_toca_el_cliente_vuelve_como_texto(almacen, empresa, ahora, payload):
    whatsapp, asistente = WhatsAppConBotones(), AsistenteFalso()
    asistente.herramientas_a_usar = [("enviar_botones", {"texto": "¿Qué sede te queda mejor?",
                                                         "opciones": ["CIES", "INCOR", "Top Center", "Otra más larga de veinte letras"]})]
    asistente.respuestas = [""]
    assert _servicios(almacen, whatsapp, asistente).atender(empresa, MensajeEntrante("w3", CLIENTE, "text", "Quiero agendar"), ahora) == RESPONDIDO
    assert whatsapp.botones == [(CLIENTE, "¿Qué sede te queda mejor?", ["CIES", "INCOR", "Top Center"])]
    assert "[Botones: CIES / INCOR / Top Center]" in almacen.historial(empresa["id"], CLIENTE)[-1]["content"]
    # La respuesta del botón llega como "interactive" y se atiende como texto
    datos = payload({"from": CLIENTE, "id": "w4", "type": "interactive",
                     "interactive": {"type": "button_reply", "button_reply": {"id": "op3", "title": "Top Center"}}})
    m = reglas.extraer_mensajes(datos)[0]
    assert (m.tipo, m.texto) == ("text", "Top Center")


# ------------------------------------------------------------------ BOT-RF-46: imagen de servicios
def test_RF46_arma_la_imagen_de_precios_la_guarda_y_la_manda_firmada(almacen, empresa, ahora):
    whatsapp, asistente = WhatsAppConBotones(), AsistenteFalso()
    items = [{"nombre": "Ozonoterapia", "precio": "Bs 500"}, {"nombre": "Bótox", "precio": "Bs 2.100", "detalle": "Frente y entrecejo"}]
    asistente.herramientas_a_usar = [("enviar_imagen_servicios", {"titulo": "Medicina estética", "items": items, "pie": "Sujeto a valoración ✨"})]
    asistente.respuestas = ["¿Te gustaría agendar tu valoración?"]
    servicios = _servicios(almacen, whatsapp, asistente)
    servicios.atender(empresa, MensajeEntrante("w5", CLIENTE, "text", "¿Precios?"), ahora)
    numero, enlace, _ = whatsapp.imagenes[0]
    assert numero == CLIENTE and enlace.startswith(f"https://bot.test/img/{empresa['slug']}/")
    aid = int(enlace.split("/")[-1].split("?")[0])
    assert enlace.endswith(f"?f={FIRMA}-{empresa['id']}:{aid}")
    archivo = almacen.archivo(empresa["id"], aid)
    assert archivo["tipo"] == "imagen_bot" and archivo["datos"][:8] == b"\x89PNG\r\n\x1a\n"
    assert "Ozonoterapia Bs 500" in almacen.historial(empresa["id"], CLIENTE)[-1]["content"]
    # La misma imagen el mismo día no se vuelve a armar
    servicios.atender(empresa, MensajeEntrante("w6", CLIENTE, "text", "¿Precios otra vez?"), ahora + timedelta(minutes=1))
    assert whatsapp.imagenes[1][1] == enlace


def test_RF46_la_imagen_se_ve_solo_con_la_firma_correcta(app, web, almacen, empresa, config, ahora):
    from bot.app import firma_de
    aid = almacen.guardar_archivo(empresa["id"], "imagen_bot", "image/png", ventas.imagen_servicios("Tienda", "Precios", [{"nombre": "Algo", "precio": "Bs 1"}]), ahora)
    buena = firma_de(config.secret_key, f"{empresa['id']}:{aid}")
    r = web.get(f"/img/{empresa['slug']}/{aid}?f={buena}")
    assert r.status_code == 200 and r.mimetype == "image/png"
    assert web.get(f"/img/{empresa['slug']}/{aid}?f=mala").status_code == 404
    # Un comprobante de pago no sale por aquí aunque la firma sea buena
    otro = almacen.guardar_archivo(empresa["id"], "comprobante", "image/png", b"\x89PNG\r\n\x1a\nxx", ahora)
    assert web.get(f"/img/{empresa['slug']}/{otro}?f={firma_de(config.secret_key, f'{empresa['id']}:{otro}')}").status_code == 404


def test_RF46_la_imagen_no_lleva_emojis_ni_textos_largos():
    png = ventas.imagen_servicios("Sentirse Única 💛", "Precios ✨", [{"nombre": "x" * 200, "precio": "Bs 9"}] * 30, "pie")
    assert png[:4] == b"\x89PNG"
    limpio = ventas._sin_emojis("Hola 💛 ✨ ñandú")
    assert "💛" not in limpio and "✨" not in limpio and limpio.startswith("Hola") and limpio.endswith("ñandú")


# ------------------------------------------------------------------ BOT-RF-47: el manual va a la caché y el panel
def test_RF47_el_manual_se_marca_para_la_cache_de_anthropic():
    from types import SimpleNamespace as N

    class Cliente:
        def __init__(self):
            self.messages, self.pedidos = self, []

        def create(self, **kw):
            self.pedidos.append(kw)
            return N(content=[N(type="text", text="Hola")], usage=N(input_tokens=10, output_tokens=2))

    cliente = Cliente()
    Asistente("k", "claude-haiku-5-5", "manual largo", cliente=cliente).responder([{"role": "user", "content": "hola"}])
    assert cliente.pedidos[0]["system"] == [{"type": "text", "text": "manual largo", "cache_control": {"type": "ephemeral", "ttl": "1h"}}]


def test_RF47_la_duena_reactiva_el_bot_y_marca_el_pedido_como_atendido(web, almacen, empresa, ahora):
    csrf = _sesion(web, almacen, empresa, ahora)
    eid = empresa["id"]
    t = almacen.anotar_contacto(eid, CLIENTE, ahora, fecha=ahora, nombre_perfil="Ana")
    almacen.actualizar_contacto(eid, t["id"], {"pedido": "Ana: Botox · martes", "pedido_fecha": ahora})
    almacen.pausar(eid, CLIENTE, ahora + timedelta(hours=12))
    html = web.get("/negocio/clientes?etapa=pedidos").get_data(as_text=True)
    assert "Pidió cita" in html and "Ana: Botox · martes" in html and "El bot no le responde" in html
    web.post(f"/negocio/clientes/{t['id']}/reactivar", data={"csrf": csrf})
    assert not reglas.esta_pausado(almacen.pausado_hasta(eid, CLIENTE), ahora + timedelta(seconds=1))
    web.post(f"/negocio/clientes/{t['id']}/pedido-listo", data={"csrf": csrf})
    assert almacen.contacto(eid, t["id"])["pedido"] == ""


# ------------------------------------------------------------------ v3.6.1: números de prueba de WhatsApp
def test_RF33_en_prueba_responde_tambien_a_los_numeros_de_prueba_de_whatsapp(app, admin, servicios, almacen, empresa, mensaje, whatsapp, ahora):
    from bot.servicios import EN_REVISION
    almacen.actualizar_empresa(empresa["id"], {"estado": "revision"}, ahora)
    hermano = "59170008024"
    # Escribe alguien que no es el dueño: no se le responde, queda como candidato y sin aviso en la Actividad
    assert servicios.atender(almacen.empresa(empresa["id"]), mensaje("Hola", numero=hermano), ahora) == EN_REVISION
    e = almacen.empresa(empresa["id"])
    assert e["canales"]["candidatos"][0]["id"] == hermano
    assert not any("sin respuesta" in ev["detalle"] for ev in almacen.eventos(empresa["id"]))
    # El admin lo marca para probar (también se puede escribir el número a mano)
    web, csrf = admin
    r = web.post(f"/panel/empresas/{empresa['id']}/canales/probador", data={"csrf": csrf, "id": "+591 7000-8024"})
    assert r.status_code == 302 and hermano in almacen.empresa(empresa["id"])["canales"]["probadores"]
    assert "WhatsApp · …8024" in web.get(f"/panel/empresas/{empresa['id']}/canales").get_data(as_text=True)
    assert servicios.atender(almacen.empresa(empresa["id"]), mensaje("Hola otra vez", numero=hermano), ahora) == RESPONDIDO


def test_RF44_el_manual_deriva_solo_reclamos_insistencia_salud_o_borrado(config, empresa):
    from bot.manual import componer
    manual = componer(config.plantilla_manual, empresa)
    assert "pregunte algo importante que no está arriba" not in manual
    assert "no pases la conversación por eso" in manual and "insista en hablar con una persona" in manual
