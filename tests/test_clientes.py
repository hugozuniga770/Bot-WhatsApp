"""Tarjetas de clientes (v3.5). Requisitos BOT-RF-40 a 43."""
from datetime import timedelta

from bot import clientes as K
from bot import reglas
from bot.reglas import MensajeEntrante
from bot.servicios import EN_REVISION, RESPONDIDO, SIN_BOT, Servicios
from conftest import CLIENTE, AsistenteFalso, csrf_de
from test_negocio import _sesion

NEGOCIO = "59175013150"
PNID = "1356784717512542"


def _webhook(campo, valor):
    return {"object": "whatsapp_business_account", "entry": [{"id": "WABA", "changes": [{"field": campo, "value": {
        "messaging_product": "whatsapp", "metadata": {"display_phone_number": NEGOCIO, "phone_number_id": PNID}, **valor}}]}]}


# ------------------------------------------------------------------ BOT-RF-40: de dónde salen las tarjetas
def test_RF40_lee_el_nombre_de_perfil_de_quien_escribe(payload):
    datos = payload({"from": CLIENTE, "id": "wamid.1", "type": "text", "text": {"body": "Hola"}})
    datos["entry"][0]["changes"][0]["value"]["contacts"] = [{"wa_id": CLIENTE, "profile": {"name": "Ana Pérez"}}]
    assert reglas.extraer_mensajes(datos)[0].nombre == "Ana Pérez"


def test_RF40_lee_los_contactos_del_celular_y_el_historial_sin_fotos():
    agenda = reglas.extraer_agenda(_webhook("smb_app_state_sync", {"state_sync": [
        {"type": "contact", "contact": {"full_name": "Tía Marta", "first_name": "Marta", "phone_number": "+591 70000001"}, "action": "add"},
        {"type": "contact", "contact": {"phone_number": "59170000002"}, "action": "remove"},
        {"type": "contact", "contact": {"full_name": "Sin número"}, "action": "add"}]}), {"whatsapp": PNID})
    assert agenda == [{"numero": "59170000001", "nombre": "Tía Marta", "accion": "add"},
                      {"numero": "59170000002", "nombre": "", "accion": "remove"}]
    chats = reglas.extraer_historial(_webhook("history", {"history": [{"metadata": {"phase": 0, "progress": 50}, "threads": [
        {"id": "59170000003", "messages": [
            {"from": "59170000003", "id": "a", "timestamp": "1764000000", "type": "text", "text": {"body": "¿Cuánto cuesta la depilación?"}},
            {"from": NEGOCIO, "id": "b", "timestamp": "1764000100", "type": "text", "text": {"body": "Bs 150 la sesión"}},
            {"from": NEGOCIO, "id": "c", "timestamp": "1764000200", "type": "media_placeholder"}]}]}]}), {"whatsapp": PNID})
    assert len(chats) == 1
    chat = chats[0]
    assert (chat["numero"], chat["mensajes"], chat["ultimo_de"]) == ("59170000003", 3, "negocio")
    assert chat["lineas"] == [("cliente", "¿Cuánto cuesta la depilación?"), ("negocio", "Bs 150 la sesión")]
    assert chat["primero"] < chat["ultimo"]
    # De otro número de la misma app: nada
    assert reglas.extraer_historial(_webhook("history", {"history": []}), {"whatsapp": "otro"}) == []


def test_RF40_cada_persona_que_escribe_tiene_su_tarjeta_aunque_el_bot_este_en_prueba(servicios, almacen, empresa, ahora):
    almacen.actualizar_empresa(empresa["id"], {"estado": "revision"}, ahora)
    msg = MensajeEntrante("wamid.x", CLIENTE, "text", "Hola, ¿atienden sábados?", "", "Ana")
    assert servicios.atender(almacen.empresa(empresa["id"]), msg, ahora) == EN_REVISION
    t = almacen.contacto_por_numero(empresa["id"], CLIENTE)
    assert (t["nombre_perfil"], t["mensajes"], t["ultimo_de"], t["etapa"]) == ("Ana", 1, "cliente", "potencial")
    assert t["extracto"] == [["cliente", "Hola, ¿atienden sábados?"]] and t["por_clasificar"]
    # El mismo mensaje reenviado por Meta no cuenta dos veces
    servicios.atender(almacen.empresa(empresa["id"]), msg, ahora)
    assert almacen.contacto_por_numero(empresa["id"], CLIENTE)["mensajes"] == 1


def test_RF40_la_respuesta_del_bot_y_la_de_la_duena_quedan_en_la_tarjeta(servicios, almacen, empresa, mensaje, ahora):
    assert servicios.atender(empresa, mensaje("Hola"), ahora) == RESPONDIDO
    t = almacen.contacto_por_numero(empresa["id"], CLIENTE)
    assert t["extracto"][-1][0] == "bot" and t["ultimo_de"] == "bot"
    servicios.registrar_eco(empresa, reglas.EcoDelNegocio("eco.1", CLIENTE, "text", "Te espero el lunes"), ahora + timedelta(minutes=1))
    t = almacen.contacto_por_numero(empresa["id"], CLIENTE)
    assert t["extracto"][-1] == ["negocio", "Te espero el lunes"] and t["ultimo_de"] == "negocio"


def test_RF40_historial_y_agenda_arman_tarjetas_una_sola_vez(servicios, almacen, empresa, ahora):
    chat = {"numero": "59170000003", "primero": ahora - timedelta(days=90), "ultimo": ahora - timedelta(days=2),
            "ultimo_de": "cliente", "mensajes": 7, "lineas": [("cliente", "Quiero una cita")]}
    assert servicios.registrar_historial(empresa, [chat], ahora) == 1
    assert servicios.registrar_historial(empresa, [chat], ahora) == 0  # Meta lo reenvió
    servicios.registrar_agenda(empresa, [{"numero": "59170000003", "nombre": "Carla Vaca", "accion": "add"}], ahora)
    t = almacen.contacto_por_numero(empresa["id"], "59170000003")
    assert (t["mensajes"], t["primer_contacto"], t["ultimo_contacto"]) == (7, chat["primero"], chat["ultimo"])
    assert (t["nombre_agenda"], t["en_agenda"], K.nombre_de(t)) == ("Carla Vaca", True, "Carla Vaca")
    # Un contacto de la agenda que nunca escribió no aparece en la lista
    servicios.registrar_agenda(empresa, [{"numero": "59170000009", "nombre": "Plomero", "accion": "add"}], ahora)
    assert [c["numero"] for c in almacen.contactos(empresa["id"])] == ["59170000003"]


# ------------------------------------------------------------------ BOT-RF-41: la IA las ordena
class Clasificador(AsistenteFalso):
    def __init__(self, texto):
        super().__init__()
        self.respuestas = [texto]


def test_RF41_la_ia_propone_etapa_interes_y_resumen_sin_pisar_lo_elegido_a_mano(almacen, empresa, whatsapp, asistente, ahora):
    ia = Clasificador('Claro: {"etapa": "potencial", "interes": "Depilación láser", "resumen": "Pidió precios", "sugerencia": ""}')
    servicios = Servicios(almacen, lambda e: whatsapp, lambda e: asistente, fabrica_clasificador=lambda e: ia)
    t = almacen.anotar_contacto(empresa["id"], CLIENTE, ahora, fecha=ahora, de="cliente",
                                lineas_despues=[("cliente", "¿Precio de depilación?")], por_clasificar=True)
    assert servicios.clasificar_pendientes(empresa, ahora) == 1
    t = almacen.contacto(empresa["id"], t["id"])
    assert (t["etapa"], t["interes"], t["resumen"], t["por_clasificar"]) == ("potencial", "Depilación láser", "Pidió precios", False)
    assert "¿Precio de depilación?" in ia.historiales[0][0]["content"]
    # Si la dueña ya eligió la etapa, la IA solo actualiza interés y resumen
    almacen.actualizar_contacto(empresa["id"], t["id"], {"etapa": "frecuente", "etapa_manual": True, "por_clasificar": True})
    ia.respuestas = ['{"etapa": "no_interesado", "interes": "Masajes", "resumen": "Preguntó por masajes", "sugerencia": "familia"}']
    servicios.clasificar_pendientes(empresa, ahora)
    t = almacen.contacto(empresa["id"], t["id"])
    assert (t["etapa"], t["interes"], t["sugerencia"]) == ("frecuente", "Masajes", "")


def test_RF41_la_ia_nunca_marca_familia_sola_y_un_json_raro_no_rompe_nada():
    assert K.leer_clasificacion('{"etapa": "familia", "sugerencia": "familia"}') == {
        "etapa": "potencial", "interes": "", "resumen": "", "sugerencia": "familia"}
    assert K.leer_clasificacion("no sé") is None
    assert K.leer_clasificacion('{"etapa": "cliente", "interes": "' + "x" * 300 + '"}')["interes"] == "x" * 80


def test_RF41_si_la_ia_falla_la_tarjeta_queda_para_la_proxima_vuelta(almacen, empresa, whatsapp, asistente, ahora):
    ia = Clasificador("{}")
    ia.error = RuntimeError("sin crédito")
    servicios = Servicios(almacen, lambda e: whatsapp, lambda e: asistente, fabrica_clasificador=lambda e: ia)
    t = almacen.anotar_contacto(empresa["id"], CLIENTE, ahora, fecha=ahora, lineas_despues=[("cliente", "Hola")], por_clasificar=True)
    assert servicios.clasificar_pendientes(empresa, ahora) == 0
    assert almacen.contacto(empresa["id"], t["id"])["por_clasificar"]


def test_RF41_quien_ya_vino_es_cliente_y_con_tres_citas_frecuente():
    t = {"numero": CLIENTE, "etapa": "potencial", "etapa_manual": False}
    assert K.etapa_efectiva(t, {CLIENTE: {"atendidas": 1, "proximas": 0}}) == "cliente"
    assert K.etapa_efectiva(t, {CLIENTE: {"atendidas": 3, "proximas": 0}}) == "frecuente"
    assert K.etapa_efectiva({**t, "etapa": "familia", "etapa_manual": True}, {CLIENTE: {"atendidas": 5}}) == "familia"


# ------------------------------------------------------------------ BOT-RF-42: familia y proveedores
def test_RF42_a_familia_y_proveedores_el_bot_no_les_responde(servicios, almacen, empresa, mensaje, whatsapp, ahora):
    t = almacen.anotar_contacto(empresa["id"], CLIENTE, ahora, fecha=ahora, lineas_despues=[("cliente", "Hola hija")])
    almacen.actualizar_contacto(empresa["id"], t["id"], K.cambios_por_etapa_manual("familia"))
    assert almacen.contacto(empresa["id"], t["id"])["extracto"] == []  # sus mensajes no se guardan
    assert servicios.atender(empresa, mensaje("¿Vienes a almorzar?"), ahora) == SIN_BOT
    assert whatsapp.enviados == []
    # Vuelve a "automática": el bot le responde otra vez
    almacen.actualizar_contacto(empresa["id"], t["id"], {"etapa_manual": False, "etapa": "potencial"})
    assert servicios.atender(empresa, mensaje("Hola"), ahora) == RESPONDIDO


# ------------------------------------------------------------------ BOT-RF-43: el panel del negocio
def test_RF43_la_duena_ve_las_tarjetas_filtra_y_cambia_la_etapa(web, almacen, empresa, ahora):
    csrf = _sesion(web, almacen, empresa, ahora)
    eid = empresa["id"]
    ana = almacen.anotar_contacto(eid, CLIENTE, ahora, fecha=ahora, de="cliente", nombre_perfil="Ana",
                                  lineas_despues=[("cliente", "¿Precio?")])
    almacen.actualizar_contacto(eid, ana["id"], {"interes": "Depilación láser", "resumen": "Pidió precios"})
    tia = almacen.anotar_contacto(eid, "59170000077", ahora, fecha=ahora - timedelta(days=1), de="cliente")
    almacen.actualizar_contacto(eid, tia["id"], {"sugerencia": "familia"})
    html = web.get("/negocio/clientes").get_data(as_text=True)
    assert "Ana" in html and "Depilación láser" in html and "Pidió precios" in html
    assert "La IA cree que es familia o amigo" in html and "Cliente potencial" in html
    # Aceptar la sugerencia la pasa a familia (y el bot ya no le responde)
    r = web.post(f"/negocio/clientes/{tia['id']}/etapa", data={"csrf": csrf, "etapa": "familia", "volver": "/negocio/clientes"})
    assert r.headers["Location"].endswith("/negocio/clientes")
    assert almacen.contacto(eid, tia["id"])["etapa"] == "familia"
    filtrado = web.get("/negocio/clientes?etapa=familia").get_data(as_text=True)
    assert "+591 70000077" in filtrado and "Ana" not in filtrado
    # En la tarjeta se edita nombre, etapa y notas
    web.post(f"/negocio/clientes/{ana['id']}", data={"csrf": csrf, "nombre": "Ana Pérez", "etapa": "cliente",
                                                    "interes": "Láser", "notas": "Prefiere sábados"})
    t = almacen.contacto(eid, ana["id"])
    assert (t["nombre"], t["etapa"], t["etapa_manual"], t["notas"]) == ("Ana Pérez", "cliente", True, "Prefiere sábados")
    detalle = web.get(f"/negocio/clientes/{ana['id']}").get_data(as_text=True)
    assert "Prefiere sábados" in detalle and "¿Precio?" in detalle and "wa.me/" + CLIENTE in detalle


def test_RF43_cada_negocio_ve_solo_sus_tarjetas_y_sin_sesion_nada(web, almacen, empresa, ahora):
    from bot.empresas import crear_empresa
    otra = crear_empresa(almacen, "Otra Tienda", ahora)
    ajena = almacen.anotar_contacto(otra["id"], CLIENTE, ahora, fecha=ahora, nombre_perfil="Secreta")
    assert web.get("/negocio/clientes").status_code == 302  # sin sesión, a entrar
    csrf = _sesion(web, almacen, empresa, ahora)
    assert "Secreta" not in web.get("/negocio/clientes").get_data(as_text=True)
    assert web.get(f"/negocio/clientes/{ajena['id']}").status_code == 404
    assert web.post(f"/negocio/clientes/{ajena['id']}/etapa", data={"csrf": csrf, "etapa": "familia"}).status_code == 404
    assert almacen.contacto(otra["id"], ajena["id"])["etapa"] == "potencial"


def test_RF40_webhook_firmado_con_historial_y_contactos_arma_las_tarjetas(web, almacen, empresa, config, firmar, ahora):
    from bot.cifrado import Cifrador
    from conftest import SECRETO_META
    almacen.actualizar_empresa(empresa["id"], {"meta_app_secret_cif": Cifrador(config.clave_maestra).cifrar(SECRETO_META),
                                               "phone_number_id": PNID}, ahora)
    historial = _webhook("history", {"history": [{"metadata": {"phase": 1, "progress": 100}, "threads": [
        {"id": "59170000005", "messages": [{"from": "59170000005", "id": "h1", "timestamp": "1763000000", "type": "text",
                                             "text": {"body": "¿Tienen turno para masajes?"}}]}]}]})
    agenda = _webhook("smb_app_state_sync", {"state_sync": [
        {"type": "contact", "contact": {"full_name": "Lucía Rojas", "phone_number": "59170000005"}, "action": "add"}]})
    for datos in (historial, agenda):
        cuerpo, firma = firmar(datos)
        r = web.post(f"/webhook/{empresa['slug']}", data=cuerpo, headers={"X-Hub-Signature-256": firma, "Content-Type": "application/json"})
        assert r.status_code == 200
    t = almacen.contacto_por_numero(empresa["id"], "59170000005")
    assert K.nombre_de(t) == "Lucía Rojas" and t["extracto"] == [["cliente", "¿Tienen turno para masajes?"]] and t["por_clasificar"]
