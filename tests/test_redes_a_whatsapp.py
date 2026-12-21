"""v3.23: en Messenger, Instagram y TikTok cada respuesta lleva al WhatsApp del negocio. Requisito BOT-RF-87."""
from bot import reglas
from bot.empresas import leer_formulario
from bot.servicios import RESPONDIDO
from test_canales import PSID, IGSID, _conectar

CIERRE = "Escríbenos aquí y seguimos tu conversación 👉 wa.me/59175013150"


def test_RF87_cierre_se_agrega_en_las_redes_y_no_en_whatsapp():
    empresa = {"whatsapp_redes": "59175013150"}
    assert reglas.cierre_redes("Cuesta Bs 180.", empresa, "messenger") == "Cuesta Bs 180.\n\n" + CIERRE
    assert reglas.cierre_redes("Cuesta Bs 180.", empresa, "instagram").endswith(CIERRE)
    assert reglas.cierre_redes("Cuesta Bs 180.", empresa, "whatsapp") == "Cuesta Bs 180."


def test_RF87_sin_numero_o_sin_texto_no_cambia_nada():
    assert reglas.cierre_redes("Hola", {}, "messenger") == "Hola"
    assert reglas.cierre_redes("", {"whatsapp_redes": "59175013150"}, "messenger") == ""


def test_RF87_no_se_repite_si_ya_trae_el_enlace():
    texto = "Agenda aquí: https://wa.me/59175013150"
    assert reglas.cierre_redes(texto, {"whatsapp_redes": "59175013150"}, "messenger") == texto


def test_RF87_respeta_el_largo_maximo_del_canal():
    largo = "a" * 1200
    salida = reglas.cierre_redes(largo, {"whatsapp_redes": "59175013150"}, "instagram")
    assert len(salida) <= reglas.LIMITE_TEXTO["instagram"]
    assert salida.endswith(CIERRE) and "…" in salida


def test_RF87_el_formulario_guarda_solo_los_digitos():
    cambios, _, _ = leer_formulario({"nombre": "X", "whatsapp_redes": "+591 750-13150"}, es_admin=True)
    assert cambios["whatsapp_redes"] == "59175013150"


def test_RF87_messenger_e_instagram_responden_con_el_cierre(servicios, almacen, empresa, mensaje, whatsapp, ahora, config):
    empresa = _conectar(almacen, empresa, ahora, config)
    empresa = almacen.actualizar_empresa(empresa["id"], {"whatsapp_redes": "59175013150"}, ahora)
    assert servicios.atender(empresa, mensaje("¿Cuánto cuesta?", numero=PSID), ahora) == RESPONDIDO
    assert servicios.atender(empresa, mensaje("¿Dónde están?", numero=IGSID), ahora) == RESPONDIDO
    assert [n for n, _ in whatsapp.enviados] == [PSID, IGSID]
    assert all(t.endswith(CIERRE) for _, t in whatsapp.enviados)
    assert almacen.historial(empresa["id"], PSID)[-1]["content"].endswith(CIERRE)


def test_RF87_whatsapp_no_lleva_el_cierre(servicios, almacen, empresa, mensaje, whatsapp, ahora):
    empresa = almacen.actualizar_empresa(empresa["id"], {"whatsapp_redes": "59175013150"}, ahora)
    servicios.atender(empresa, mensaje("¿Cuánto cuesta?"), ahora)
    assert whatsapp.enviados and not any("wa.me/" in t for _, t in whatsapp.enviados)
