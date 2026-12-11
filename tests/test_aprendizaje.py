"""Familia y amigos, anuncios y aprender de la dueña (v3.7). Requisitos BOT-RF-48 a 50."""
from datetime import timedelta

from bot import aprendizaje, reglas
from bot.manual import componer
from bot.reglas import EcoDelNegocio, MensajeEntrante
from bot.servicios import IGNORADO, RESPONDIDO
from conftest import CLIENTE

FAMILIA = "59171058024"


# ------------------------------------------------------------------ BOT-RF-48: familia y amigos
def test_RF48_a_la_familia_no_se_le_responde_ni_se_guarda_lo_que_escribe(servicios, almacen, empresa, whatsapp, ahora):
    almacen.actualizar_empresa(empresa["id"], {"numeros_ignorados": f"{FAMILIA}, 59175013151"}, ahora)
    e = almacen.empresa(empresa["id"])
    assert servicios.atender(e, MensajeEntrante("w1", FAMILIA, "text", "Mami, ¿vienes a almorzar?"), ahora) == IGNORADO
    assert whatsapp.enviados == []
    t = almacen.contacto_por_numero(empresa["id"], FAMILIA)
    assert (t["etapa"], t["etapa_manual"], t["extracto"], t["por_clasificar"]) == ("familia", True, [], False)
    # Lo que la dueña le responde a mano tampoco se guarda ni se aprende
    assert servicios.registrar_eco(e, EcoDelNegocio("eco1", FAMILIA, "text", "Sí hijo, llego a la una"), ahora) == IGNORADO
    assert almacen.historial(empresa["id"], FAMILIA) == [] and not aprendizaje.config_de(almacen.empresa(empresa["id"]))["pendientes"]


# ------------------------------------------------------------------ BOT-RF-49: anuncios de clic a WhatsApp
def test_RF49_si_llega_desde_un_anuncio_claude_sabe_cual(servicios, almacen, empresa, asistente, payload, ahora):
    datos = payload({"from": CLIENTE, "id": "w2", "type": "text", "text": {"body": "¡Hola! Quiero más información"},
                     "referral": {"source_url": "https://fb.me/abc", "source_type": "ad", "headline": "Piso pélvico",
                                  "body": "¿Escapes de orina? Recupera tu bienestar", "ctwa_clid": "x"}})
    msg = reglas.extraer_mensajes(datos)[0]
    assert "Título: Piso pélvico" in msg.anuncio and "Escapes de orina" in msg.anuncio
    assert servicios.atender(empresa, msg, ahora) == RESPONDIDO
    enviado = asistente.historiales[-1][-1]["content"]
    assert enviado.startswith("[Llegó desde un anuncio de Meta. Título: Piso pélvico") and enviado.endswith("Quiero más información")


def test_RF49_el_manual_explica_anuncios_info_y_molestias_sin_diagnosticar(config, empresa):
    manual = componer(config.plantilla_manual, empresa)
    for frase in ("Si escriben por un anuncio o solo dicen «info»", "Cuando cuentan una molestia o un dolor",
                  "Nunca diagnostiques", "llame ya mismo a Rosa a este mismo número", "emergencia grave"):
        assert frase in manual


# ------------------------------------------------------------------ BOT-RF-50: aprender de la dueña
def test_RF50_aprende_de_las_respuestas_a_mano_y_lo_suma_al_manual(servicios, almacen, empresa, asistente, config, mensaje, ahora):
    for i, (pregunta, respuesta) in enumerate([("¿Atienden sábados?", "Sí, los sábados atendemos de 9 a 13 en Top Center"),
                                               ("¿Aceptan QR?", "Sí, aceptamos QR, efectivo y transferencia bancaria"),
                                               ("¿Hay estacionamiento?", "Sí, el edificio Top Center tiene parqueo para clientes")]):
        servicios.atender(empresa, mensaje(pregunta, numero=f"5917000020{i}"), ahora)
        servicios.registrar_eco(almacen.empresa(empresa["id"]), EcoDelNegocio(f"eco{i}", f"5917000020{i}", "text", respuesta), ahora)
    datos = aprendizaje.config_de(almacen.empresa(empresa["id"]))
    assert [p["p"] for p in datos["pendientes"]] == ["¿Atienden sábados?", "¿Aceptan QR?", "¿Hay estacionamiento?"]
    asistente.respuestas = ['{"datos": ["Los sábados se atiende de 9 a 13 en Top Center.", "Se acepta QR, efectivo y transferencia.", '
                            '"Llamar a Ana al 70012345"]}']
    assert servicios.aprender(almacen.empresa(empresa["id"]), ahora + timedelta(minutes=5)) == 2  # el teléfono no pasa
    e = almacen.empresa(empresa["id"])
    assert aprendizaje.config_de(e)["pendientes"] == []
    assert "¿Aceptan QR?" in asistente.historiales[-1][0]["content"] and "Ahora no respondes a un cliente" in asistente.extra_sistema
    manual = componer(config.plantilla_manual, e)
    assert "Lo que aprendiste de las respuestas de Rosa" in manual and "Se acepta QR, efectivo y transferencia." in manual
    # Con menos de 3 pendientes no gasta crédito
    assert servicios.aprender(e, ahora) == 0


def test_RF50_el_admin_ve_y_borra_lo_aprendido(admin, almacen, empresa, ahora):
    almacen.actualizar_empresa(empresa["id"], {"aprendido": {"pendientes": [], "datos": [
        {"texto": "Dato bueno", "fecha": ahora.isoformat()}, {"texto": "Dato malo", "fecha": ahora.isoformat()}]}}, ahora)
    web, csrf = admin
    html = web.get(f"/panel/empresas/{empresa['id']}").get_data(as_text=True)
    assert "Lo que el bot aprendió" in html and "Dato malo" in html
    web.post(f"/panel/empresas/{empresa['id']}/aprendido/borrar", data={"csrf": csrf, "indice": "1"})
    assert [d["texto"] for d in aprendizaje.config_de(almacen.empresa(empresa["id"]))["datos"]] == ["Dato bueno"]
    web.post(f"/panel/empresas/{empresa['id']}/aprendido/borrar", data={"csrf": csrf, "todo": "1"})
    assert aprendizaje.config_de(almacen.empresa(empresa["id"]))["datos"] == []


def test_RF57_aprende_de_los_errores_del_bot_y_de_como_habla_la_duena():
    from bot import aprendizaje as a
    datos = {"datos": [], "pendientes": [{"p": "¿cuánto cuesta?", "b": "No tenemos ese servicio", "r": "Mira, primero te evalúo y por 250 te hago la primera sesión"}]}
    texto = a.texto_para_aprender(datos)
    assert "El bot había respondido: No tenemos ese servicio" in texto and "Respuesta a mano:" in texto
    assert "Correcciones" in a.SISTEMA and "Forma de hablar" in a.SISTEMA
    assert len(a.leer('{"datos": ["uno uno uno", "dos dos dos", "tres tres", "cuatro cuatro", "cinco cinco", "seis seis seis", "siete siete"]}')) == 6


# ------------------------------------------------------------------ BOT-RF-82: sin límite y repaso de todo lo guardado (v3.20)
def test_RF82_no_hay_limite_y_lo_viejo_solo_sale_si_se_reemplaza(ahora):
    from bot import aprendizaje as a
    datos = {"pendientes": [], "datos": [{"texto": f"Regla número {i}", "fecha": ahora.isoformat()} for i in range(1, 46)]}
    assert a.sumar(datos, ["El piso pélvico cuesta Bs 250 la sesión."], ahora) == 1 and len(datos["datos"]) == 46
    assert datos["datos"][0]["texto"] == "Regla número 1"  # no se borró nada
    # Cambió el precio: la regla vieja (número 46 en la lista que vio Claude) se reemplaza
    respuesta = '{"datos": ["El piso pélvico cuesta Bs 280 la sesión."], "quitar": [46, 999, "x"]}'
    quitar = a.leer_quitar(respuesta, datos["datos"])
    assert quitar == ["El piso pélvico cuesta Bs 250 la sesión."]
    a.sumar(datos, a.leer(respuesta), ahora, quitar)
    textos = [d["texto"] for d in datos["datos"]]
    assert "El piso pélvico cuesta Bs 280 la sesión." in textos and "El piso pélvico cuesta Bs 250 la sesión." not in textos
    assert len(textos) == 46
    # Sin nada nuevo no se quita nada
    assert a.sumar(datos, [], ahora, ["Regla número 1"]) == 0 and len(datos["datos"]) == 46
    assert "1. Regla número 1" in a.texto_para_aprender(datos) and '"quitar"' in a.SISTEMA


def test_RF82_repasa_todas_las_respuestas_a_mano_y_recupera_lo_perdido(servicios, almacen, empresa, asistente, mensaje, ahora):
    from bot import aprendizaje as a
    almacen.actualizar_empresa(empresa["id"], {"pausa_horas": 2}, ahora)
    charla = [("59170000301", "¿Atienden sábados?", ["Sí, los sábados atendemos de 9 a 13 en Top Center",
                                                    "Y si quieres te anoto para este sábado mismo"]),
              ("59170000302", "¿Aceptan QR?", ["Sí, aceptamos QR, efectivo y transferencia bancaria"])]
    t = ahora
    for numero, pregunta, respuestas in charla:
        servicios.atender(empresa, mensaje(pregunta, numero=numero), t)
        for j, r in enumerate(respuestas):
            t += timedelta(minutes=10)
            servicios.registrar_eco(almacen.empresa(empresa["id"]), EcoDelNegocio(f"eco{numero}{j}", numero, "text", r), t)
    # El viejo límite había borrado todo
    almacen.actualizar_empresa(empresa["id"], {"aprendido": {"pendientes": [], "datos": []}}, t)
    eventos, chats = almacen.chats_con_respuestas_a_mano(empresa["id"])
    pares = a.emparejar(eventos, chats, timedelta(hours=2))
    assert [p["r"] for p in pares] == ["Sí, los sábados atendemos de 9 a 13 en Top Center",
                                       "Y si quieres te anoto para este sábado mismo",  # la segunda, sin evento propio
                                       "Sí, aceptamos QR, efectivo y transferencia bancaria"]
    assert pares[0]["p"] == "¿Atienden sábados?" and pares[0]["b"]  # con lo que había dicho el bot
    asistente.respuestas = ['{"datos": ["Los sábados se atiende de 9 a 13 en Top Center.", "Se acepta QR, efectivo y transferencia."]}']
    r = servicios.reaprender(almacen.empresa(empresa["id"]), t + timedelta(minutes=5))
    assert r == {"respuestas": 3, "sumados": 2, "quitados": 0, "total": 2}
    assert "Repaso de las 3 respuestas a mano guardadas" in almacen.eventos(empresa["id"], 1)[0]["detalle"]


def test_RF82_el_admin_lanza_el_repaso_desde_el_panel(admin, almacen, empresa, ahora):
    web, csrf = admin
    r = web.post(f"/panel/empresas/{empresa['id']}/aprendido/reaprender", data={"csrf": csrf, "formato": "json", "solo_contar": "1"})
    assert r.get_json() == {"respuestas": 0, "sabe": 0}
    assert "Volver a aprender de todas sus respuestas guardadas" in web.get(f"/panel/empresas/{empresa['id']}").get_data(as_text=True)
