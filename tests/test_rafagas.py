"""v3.8: ráfagas de mensajes, fotos para Claude, pacientes y nada de mensajes repetidos."""
import io
from types import SimpleNamespace as N

import httpx2 as httpx
import anthropic
import pytest

from bot import reglas
from bot import servicios as s
from bot.asistente import Asistente
from bot.reglas import MensajeEntrante
from bot.servicios import Servicios
from conftest import CLIENTE


def _png(ancho=2000, alto=1500) -> bytes:
    from PIL import Image
    salida = io.BytesIO()
    Image.new("RGB", (ancho, alto), (200, 120, 90)).save(salida, format="PNG")
    return salida.getvalue()


@pytest.fixture
def servicio_con_rafagas(almacen, whatsapp, asistente):
    """Un servicio que espera ráfagas; mientras «duerme» llegan los mensajes de la cola."""
    cola = []
    estado = {}

    def dormir(segundos):
        estado.setdefault("esperas", []).append(segundos)
        if cola:
            msg = cola.pop(0)
            estado.setdefault("resultados", []).append(servicio.atender(estado["empresa"], msg, estado["ahora"]))

    servicio = Servicios(almacen, lambda e: whatsapp, lambda e: asistente, espera_rafaga=(3.0, 9.0), dormir=dormir)
    return servicio, cola, estado


def test_RF51_once_fotos_seguidas_reciben_una_sola_respuesta_y_claude_ve_las_ultimas(servicio_con_rafagas, empresa, whatsapp, asistente, ahora):
    # Dado un cliente que manda 11 fotos seguidas
    servicio, cola, estado = servicio_con_rafagas
    estado.update(empresa=empresa, ahora=ahora)
    whatsapp.archivo = (_png(), "image/png")
    fotos = [MensajeEntrante(f"wamid.f{i}", CLIENTE, "image", "", f"MEDIA-{i}") for i in range(11)]
    cola.extend(fotos[1:])
    # Cuando el bot las atiende (cada una llega mientras espera la anterior)
    primero = servicio.atender(empresa, fotos[0], ahora)
    # Entonces responde una sola vez, Claude se llama una vez y ve las 3 últimas fotos, achicadas
    assert primero == s.AGRUPADO and estado["resultados"].count(s.RESPONDIDO) == 1
    assert len(whatsapp.enviados) == 1 and len(asistente.historiales) == 1
    assert not any("solo puedo leer" in t for _, t in whatsapp.enviados)
    assert len(asistente.imagenes) == 3 and all(tipo == "image/jpeg" for _, tipo in asistente.imagenes)
    from PIL import Image
    assert max(Image.open(io.BytesIO(asistente.imagenes[0][0])).size) <= s.LADO_FOTO
    assert whatsapp.descargados == ["MEDIA-8", "MEDIA-9", "MEDIA-10"]
    # Y con fotos espera más que con texto
    assert estado["esperas"][0] == 9.0


def test_RF51_varios_textos_seguidos_se_responden_juntos(servicio_con_rafagas, empresa, whatsapp, asistente, mensaje, ahora):
    servicio, cola, estado = servicio_con_rafagas
    estado.update(empresa=empresa, ahora=ahora)
    cola.extend([mensaje("buenas"), mensaje("quería info del botox")])
    servicio.atender(empresa, mensaje("Hola"), ahora)
    assert len(whatsapp.enviados) == 1
    assert [m["content"] for m in asistente.historiales[0]] == ["Hola", "buenas", "quería info del botox"]
    assert estado["esperas"][0] == 3.0


def test_RF51_si_la_duena_responde_mientras_espera_el_bot_no_contesta(servicio_con_rafagas, almacen, empresa, whatsapp, mensaje, ahora):
    servicio, cola, estado = servicio_con_rafagas
    from datetime import timedelta

    def dormir(segundos):
        almacen.pausar(empresa["id"], CLIENTE, ahora + timedelta(hours=12))  # respondió a mano

    servicio._dormir = dormir
    assert servicio.atender(empresa, mensaje("Hola"), ahora) == s.PAUSADO
    assert whatsapp.enviados == []


def test_RF51_una_reaccion_no_se_responde_ni_se_guarda(servicios, almacen, empresa, whatsapp, asistente, ahora):
    reaccion = MensajeEntrante("wamid.r1", CLIENTE, "reaction", "👍")
    assert servicios.atender(empresa, reaccion, ahora) == s.SIN_RESPUESTA
    assert whatsapp.enviados == [] and asistente.historiales == []
    assert almacen.historial(empresa["id"], CLIENTE) == []


def test_RF51_un_sticker_solo_no_se_responde(servicios, almacen, empresa, whatsapp, asistente, ahora):
    sticker = MensajeEntrante("wamid.s1", CLIENTE, "sticker", "", "MEDIA-S")
    assert servicios.atender(empresa, sticker, ahora) == s.SIN_RESPUESTA
    assert whatsapp.enviados == [] and asistente.historiales == []
    assert almacen.historial(empresa["id"], CLIENTE) == [{"role": "user", "content": "[Mandó un sticker]"}]


def test_RF51_nunca_manda_dos_veces_seguidas_el_mismo_mensaje(servicios, empresa, whatsapp, asistente, mensaje, ahora):
    asistente.respuestas = ["¿Me cuenta qué servicio le interesa?"]
    assert servicios.atender(empresa, mensaje("Hola"), ahora) == s.RESPONDIDO
    assert servicios.atender(empresa, mensaje(tipo="audio"), ahora) == s.REPETIDO
    assert whatsapp.enviados == [(CLIENTE, "¿Me cuenta qué servicio le interesa?")]


def test_RF51_si_claude_falla_dos_veces_la_disculpa_sale_una_sola_vez(servicios, empresa, whatsapp, asistente, mensaje, ahora):
    asistente.error = RuntimeError("caido")
    assert servicios.atender(empresa, mensaje("Hola"), ahora) == s.ERROR
    assert servicios.atender(empresa, mensaje("¿Hola?"), ahora) == s.ERROR
    assert whatsapp.enviados == [(CLIENTE, s.RESPUESTA_ERROR)]


def test_RF52_si_la_tarjeta_dice_que_ya_es_paciente_claude_lo_sabe(servicios, almacen, empresa, asistente, mensaje, ahora):
    tarjeta = almacen.anotar_contacto(empresa["id"], CLIENTE, ahora)
    almacen.actualizar_contacto(empresa["id"], tarjeta["id"], {"etapa": "cliente", "etapa_manual": True, "nombre": "Carla"})
    servicios.atender(empresa, mensaje("Hola doc"), ahora)
    assert "# Quién te escribe" in asistente.extra_sistema
    assert "Se llama Carla" in asistente.extra_sistema and "ya es paciente" in asistente.extra_sistema


def test_RF52_quien_escribe_no_dice_nada_de_un_cliente_nuevo_sin_nombre():
    assert s.quien_escribe({"etapa": "potencial"}, "la doctora") == ""
    assert "viene seguido" in s.quien_escribe({"etapa": "frecuente", "etapa_manual": True}, "la doctora")


# ------------------------------------------------------------------ lo que llega de Meta
def test_RF51_meta_video_audio_sticker_y_reaccion_se_leen_con_su_tipo():
    def aviso(m):
        return {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {"messages": [m]}}]}]}

    video = reglas.extraer_mensajes(aviso({"id": "w1", "from": CLIENTE, "type": "video", "video": {"id": "V1", "caption": "esto vi"}}))[0]
    audio = reglas.extraer_mensajes(aviso({"id": "w2", "from": CLIENTE, "type": "audio", "audio": {"id": "A1"}}))[0]
    reaccion = reglas.extraer_mensajes(aviso({"id": "w3", "from": CLIENTE, "type": "reaction", "reaction": {"emoji": "❤️"}}))[0]
    assert (video.tipo, video.texto, video.media_id) == ("video", "esto vi", "V1")
    assert (audio.tipo, audio.media_id) == ("audio", "A1")
    assert (reaccion.tipo, reaccion.texto) == ("reaction", "❤️")
    assert reglas.entrada_de("video", "esto vi") == "[Mandó un video; no puedes verlo, con este texto: «esto vi»]"
    assert reglas.entrada_de("reaction", "❤️") is None
    assert reglas.entrada_de("text", "  ") is None


# ------------------------------------------------------------------ el asistente real
class ClienteFalso:
    def __init__(self, respuestas=None, errores=None):
        self.messages, self.pedidos = self, []
        self.respuestas = list(respuestas or [])
        self.errores = list(errores or [])

    def create(self, **kwargs):
        self.pedidos.append(kwargs)
        if self.errores:
            raise self.errores.pop(0)
        if self.respuestas:
            return self.respuestas.pop(0)
        return N(content=[N(type="text", text="Listo")], usage=N(input_tokens=5, output_tokens=1))


def test_RF51_las_fotos_van_con_el_ultimo_mensaje_del_cliente():
    cliente = ClienteFalso()
    Asistente("k", "claude-sonnet-5-5", "manual", cliente=cliente).responder(
        [{"role": "user", "content": "Hola"}, {"role": "assistant", "content": "¡Hola!"}, {"role": "user", "content": "[Mandó una foto]"}],
        imagenes=[(b"jpg", "image/jpeg")])
    ultimo = cliente.pedidos[0]["messages"][-1]
    assert ultimo["content"][0]["type"] == "image" and ultimo["content"][0]["source"]["media_type"] == "image/jpeg"
    assert ultimo["content"][-1] == {"type": "text", "text": "[Mandó una foto]"}
    assert cliente.pedidos[0]["messages"][0] == {"role": "user", "content": "Hola"}


def test_RF53_el_razonamiento_entre_herramientas_vuelve_tal_cual_y_sin_textos_vacios():
    pensar = N(type="thinking", thinking="ver", signature="firma", model_dump=lambda exclude_none=True: {"type": "thinking", "thinking": "ver", "signature": "firma"})
    uso = N(type="tool_use", id="t1", name="enviar_botones", input={"texto": "x", "opciones": ["a"]})
    primera = N(content=[pensar, N(type="text", text=""), uso], usage=N(input_tokens=5, output_tokens=1))
    cliente = ClienteFalso([primera])
    r = Asistente("k", "claude-sonnet-5-5", "manual", cliente=cliente).responder(
        [{"role": "user", "content": "Hola"}], herramientas=[{"name": "enviar_botones"}], ejecutar=lambda n, e: {"ok": True})
    devuelto = cliente.pedidos[1]["messages"][1]["content"]
    assert devuelto[0] == {"type": "thinking", "thinking": "ver", "signature": "firma"}
    assert [b["type"] for b in devuelto] == ["thinking", "tool_use"] and r.texto == "Listo"


def test_RF53_si_el_modelo_no_acepta_las_opciones_de_razonamiento_sigue_sin_ellas():
    pedido = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    error = anthropic.BadRequestError("thinking.type: between_tools no es válido", response=httpx.Response(400, request=pedido), body=None)
    cliente = ClienteFalso(errores=[error])
    asistente = Asistente("k", "claude-sonnet-5-5", "manual", cliente=cliente)
    r = asistente.responder([{"role": "user", "content": "Hola"}])
    asistente.responder([{"role": "user", "content": "Hola"}])
    assert r.texto == "Listo" and "thinking" in cliente.pedidos[0]
    assert "thinking" not in cliente.pedidos[1] and "output_config" not in cliente.pedidos[1]
    assert "thinking" not in cliente.pedidos[2]


def test_RF53_otro_error_400_no_se_esconde():
    pedido = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    error = anthropic.BadRequestError("messages: vacío", response=httpx.Response(400, request=pedido), body=None)
    with pytest.raises(anthropic.BadRequestError):
        Asistente("k", "claude-sonnet-5-5", "manual", cliente=ClienteFalso(errores=[error])).responder([{"role": "user", "content": "Hola"}])


def test_RF55_el_horario_de_la_agenda_entra_al_manual_y_manda_sobre_el_texto():
    from bot import manual
    agenda = {"turnos": [{"dia": 3, "desde": "18:30", "hasta": "22:00", "sede": "Top Center"},
                         {"dia": 0, "desde": "18:30", "hasta": "22:00", "sede": "Top Center"}]}
    texto = reglas.texto_horario(agenda)
    assert texto.splitlines()[0] == "- lunes: 18:30 a 22:00 (Top Center)" and "- jueves:" in texto
    assert "No atiende: martes, miércoles, viernes, sábado, domingo." in texto
    m = manual.componer("$info", {"info": {"horario": "lunes, martes y miércoles"}, "agenda": agenda})
    assert m.index("Horario cargado en la agenda") < m.index("lunes, martes y miércoles")
    assert reglas.texto_horario({}) == "" and "agenda" not in manual.componer("$info", {"info": {"horario": "x"}})


def test_RF56_la_cache_dura_una_hora_y_cuenta_en_el_gasto():
    uso = N(input_tokens=100, output_tokens=10, cache_creation_input_tokens=1000, cache_read_input_tokens=5000)
    cliente = ClienteFalso([N(content=[N(type="text", text="Hola")], usage=uso)])
    r = Asistente("k", "claude-sonnet-5-5", "manual", cliente=cliente).responder([{"role": "user", "content": "Hola"}])
    assert cliente.pedidos[0]["system"][0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert r.entrada == 100 + 2000 + 500 and r.salida == 10


def test_RF56_si_la_api_no_acepta_la_cache_de_una_hora_sigue_con_la_de_cinco_minutos():
    pedido = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    error = anthropic.BadRequestError("cache_control.ttl: not supported", response=httpx.Response(400, request=pedido), body=None)
    cliente = ClienteFalso(errores=[error])
    r = Asistente("k", "claude-haiku-5-5", "manual", cliente=cliente).responder([{"role": "user", "content": "Hola"}])
    assert r.texto == "Listo" and cliente.pedidos[-1]["system"][0]["cache_control"] == {"type": "ephemeral"}


def test_RF56_sin_credito_en_anthropic_queda_un_aviso_claro(servicios, almacen, empresa, asistente, mensaje, ahora):
    asistente.error = RuntimeError("Error code: 400 - Your credit balance is too low to access the Anthropic API.")
    assert servicios.atender(empresa, mensaje("Hola"), ahora) == s.SIN_CREDITO
    eventos = " ".join(e["detalle"] for e in almacen.eventos(empresa["id"]))
    assert "Se acabó el crédito de Claude" in eventos


def test_RF58_sin_credito_no_le_escribe_al_cliente_y_avisa_al_dueno_una_vez_por_dia(servicios, almacen, empresa, asistente, whatsapp, mensaje, ahora):
    almacen.actualizar_empresa(empresa["id"], {"dueno_numero": "59169246105"}, ahora)
    empresa = almacen.empresa(empresa["id"])
    asistente.error = RuntimeError("Error code: 400 - Your credit balance is too low to access the Anthropic API.")
    assert servicios.atender(empresa, mensaje("Hola"), ahora) == s.SIN_CREDITO
    assert servicios.atender(empresa, mensaje("¿Hola?"), ahora) == s.SIN_CREDITO
    assert [n for n, _ in whatsapp.enviados] == ["59169246105"]  # al cliente nada; al dueño, un aviso
    assert "se acabó el crédito de Claude" in whatsapp.enviados[0][1] and "al mes" in whatsapp.enviados[0][1]


def test_RF58_el_costo_real_de_cada_llamada_se_guarda_y_da_el_gasto_del_mes(almacen, empresa, ahora):
    from datetime import timedelta
    uso = N(input_tokens=1000, output_tokens=200, cache_creation_input_tokens=0, cache_read_input_tokens=10000)
    r = Asistente("k", "claude-haiku-5-5", "manual", cliente=ClienteFalso([N(content=[N(type="text", text="Hola")], usage=uso)])).responder(
        [{"role": "user", "content": "Hola"}])
    assert abs(r.costo - (1000 * 0.10 + 10000 * 0.10 * 0.1 + 200 * 0.50) / 1e6) < 1e-12
    hoy = ahora.date()
    for i in range(7):
        almacen.sumar_uso(empresa["id"], hoy - timedelta(days=i), 1, 1, 0.10)
    cr = reglas.resumen_credito(5, hoy - timedelta(days=6), almacen.uso(empresa["id"], hoy - timedelta(days=10)), hoy, 2, 10)
    assert round(cr["gasto_diario"], 2) == 0.10 and round(cr["gasto_mensual"], 2) == 3.00 and round(cr["gastado"], 2) == 0.70


def test_RF59_respuesta_rapida_por_palabra_clave_sin_llamar_a_claude(servicios, almacen, empresa, asistente, whatsapp, ahora):
    almacen.actualizar_empresa(empresa["id"], {"respuestas_rapidas": "info, información, quiero info => ¡Hola! Te cuento 😊\\n¿Qué te interesa?"}, ahora)
    empresa = almacen.empresa(empresa["id"])
    assert servicios.atender(empresa, MensajeEntrante("w1", CLIENTE, "text", "Hola, INFO!!"), ahora) == s.RAPIDA
    assert whatsapp.enviados == [(CLIENTE, "¡Hola! Te cuento 😊\n¿Qué te interesa?")] and asistente.historiales == []
    # Si dice algo más, responde Claude
    assert servicios.atender(empresa, MensajeEntrante("w2", CLIENTE, "text", "info del botox por favor cuánto cuesta"), ahora) == s.RESPONDIDO
    assert len(asistente.historiales) == 1


def test_RF59_las_reglas_rapidas_se_leen_y_comparan_sin_acentos():
    r = reglas.leer_respuestas_rapidas("piso pélvico, piso pelvico => Sí, te ayudamos\nlinea sin flecha\n=> sin clave")
    assert r == [(("piso pelvico", "piso pelvico"), "Sí, te ayudamos")]
    assert reglas.respuesta_rapida("Buenas tardes, Piso Pélvico 🙏", r) == "Sí, te ayudamos"
    assert reglas.respuesta_rapida("tengo dolor de piso pélvico", r) is None
