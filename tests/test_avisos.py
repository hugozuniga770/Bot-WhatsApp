"""v3.16: avisos de cita (confirmación, recordatorios, seguimiento, reagendar). Requisitos BOT-RF-72 a 78."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from bot import avisos as V
from bot.reglas import MensajeEntrante
from bot.servicios import DERIVADO, RAPIDA, Servicios
from bot.whatsapp import Envio
from conftest import CLIENTE, DUENO, AsistenteFalso, WhatsAppFalso

ZONA = "America/La_Paz"
BO = ZoneInfo(ZONA)
SEDES = ("Top Center | top center | Av. Beni #142, piso 13 B | El consultorio es casi el último, de color naranja. | https://maps.app.goo.gl/top\n"
         "Clínica INCOR | incor, centro de la mujer | Clínica INCOR | Ve al Centro de la Mujer y pregunta por la Dra. Giovanna Daza. | https://maps.app.goo.gl/incor\n"
         "CIES Regional | cies, sies | CIES Regional | Saca tu ficha en ventanilla y ve al consultorio 315, piso 3. | https://maps.app.goo.gl/cies")


class WhatsAppAvisos(WhatsAppFalso):
    def __init__(self):
        super().__init__()
        self.botones, self.plantillas_enviadas, self.creadas = [], [], []
        self.estados = {p["nombre"]: "APPROVED" for p in V.PLANTILLAS.values()}

    def enviar_botones(self, numero, texto, opciones):
        self.botones.append((numero, texto, list(opciones)))
        return Envio(self.ok)

    def enviar_plantilla(self, numero, nombre, idioma, parametros):
        self.plantillas_enviadas.append((numero, nombre, idioma, list(parametros)))
        return Envio(self.ok, None if self.ok else 131042, "" if self.ok else "problema de pago")

    def crear_plantilla(self, waba_id, definicion):
        self.creadas.append((waba_id, definicion))
        self.estados[definicion["name"]] = "PENDING"
        return Envio(True)

    def plantillas(self, waba_id):
        return dict(self.estados)


@pytest.fixture
def con_avisos(almacen, empresa, ahora):
    aprobadas = {p["nombre"]: "APPROVED" for p in V.PLANTILLAS.values()}
    return almacen.actualizar_empresa(empresa["id"], {
        "avisos": {"activo": True, "plantillas": True, "doctora": "la Dra. Giovanna Daza"}, "sedes_info": SEDES,
        "dueno_nombre": "la Dra. Giovanna", "coexistencia": {"waba_id": "123"},
        "avisos_plantillas": {"estados": aprobadas, "revisado": ahora.isoformat()}}, ahora)


def _cita(almacen, empresa, ahora, cuando_local: datetime, sede="Top Center", estado="confirmada", telefono=CLIENTE,
          nombre="Ana Pérez", servicio="Piso pélvico: escapes de orina"):
    paciente = almacen.paciente_por_telefono(empresa["id"], telefono) or almacen.crear_paciente(empresa["id"], nombre, telefono, ahora)
    inicio = cuando_local.replace(tzinfo=BO)
    return almacen.crear_cita(empresa["id"], {"paciente_id": paciente["id"], "inicio": inicio, "fin": inicio + timedelta(minutes=30),
                                              "sede": sede, "servicio": servicio, "estado": estado}, ahora)


def _servicios(almacen, whatsapp, asistente=None):
    return Servicios(almacen, lambda e: whatsapp, lambda e: asistente or AsistenteFalso())


def _bo(texto):  # «2026-11-09 09:00» en Bolivia -> UTC
    return datetime.fromisoformat(texto).replace(tzinfo=BO)


# ------------------------------------------------------------------ BOT-RF-72: cuándo va cada aviso
def test_RF72_calendario_de_avisos_de_una_cita_de_la_tarde(almacen, con_avisos, ahora):
    cfg = V.config(con_avisos)
    cita = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 9, 19, 0))  # lunes 19:00, se confirma el sábado
    assert V.que_toca(cita, cfg, ahora, ZONA) == ["confirmacion"]
    marcada = {**cita, "avisos": {"para": cita["inicio"].isoformat(), "enviados": {"confirmacion": ahora.isoformat()}}}
    assert V.que_toca(marcada, cfg, _bo("2026-11-09 08:59"), ZONA) == []
    assert V.que_toca(marcada, cfg, _bo("2026-11-09 09:00"), ZONA) == ["dia"]
    assert V.que_toca(marcada, cfg, _bo("2026-11-09 18:00"), ZONA) == ["hora"]
    assert V.que_toca(marcada, cfg, _bo("2026-11-09 18:45"), ZONA) == []  # menos de 20 min: ya no
    assert V.que_toca(marcada, cfg, _bo("2026-11-09 21:30"), ZONA) == ["despues"]
    assert V.que_toca(marcada, cfg, _bo("2026-11-09 23:00"), ZONA) == []  # de noche no se escribe…
    assert V.que_toca(marcada, cfg, _bo("2026-11-10 07:30"), ZONA) == ["despues"]  # …va a la mañana


def test_RF72_cita_temprano_recordatorio_la_vispera_y_confirmacion_reciente(almacen, con_avisos, ahora):
    cfg = V.config(con_avisos)
    temprano = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 11, 8, 0), sede="CIES Regional")
    assert V.momento_dia(temprano, cfg, ZONA) == (_bo("2026-11-10 19:00"), True)
    assert V.parametros("dia", temprano, con_avisos, ZONA)[1] == "de mañana"
    # Confirmada hoy a las 10:00 para hoy a las 19:00: no hace falta el recordatorio del día
    hoy = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 7, 19, 0), telefono="59171111111")
    reciente = {**hoy, "avisos": {"para": hoy["inicio"].isoformat(), "enviados": {"confirmacion": _bo("2026-11-07 10:00").isoformat()}}}
    assert V.que_toca(reciente, cfg, _bo("2026-11-07 12:00"), ZONA) == []
    # Y si las dos tocan en la misma vuelta (se encendieron los avisos el mismo día), sale solo la confirmación
    assert V.que_toca(hoy, cfg, _bo("2026-11-07 12:00"), ZONA) == ["confirmacion"]


# ------------------------------------------------------------------ BOT-RF-73: cómo se manda, sin duplicar
def test_RF73_dentro_de_24h_mensaje_normal_fuera_plantilla_y_sin_duplicados(almacen, con_avisos, ahora):
    whatsapp = WhatsAppAvisos()
    s = _servicios(almacen, whatsapp)
    cita = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 9, 19, 0))
    almacen.agregar(con_avisos["id"], CLIENTE, "user", "Hola, quiero mi cita", ahora - timedelta(hours=2))
    assert s.enviar_avisos(con_avisos, ahora) == [(cita["id"], "confirmacion", ahora.isoformat())]
    [(numero, texto)] = whatsapp.enviados
    assert numero == CLIENTE and "Hola, Ana. Tu cita con la Dra. Giovanna Daza quedó agendada para el lunes 9 de noviembre a las 19:00" in texto
    assert "color naranja" in texto and "https://maps.app.goo.gl/top" in texto and "escapes" not in texto
    assert s.enviar_avisos(con_avisos, ahora + timedelta(minutes=1)) == []  # no se repite
    # El lunes a las 09:00 ya pasaron más de 24 h: va la plantilla con botones de Meta
    lunes = _bo("2026-11-09 09:00")
    assert [t for _, t, _ in s.enviar_avisos(con_avisos, lunes)] == ["dia"]
    [(numero, nombre, idioma, params)] = whatsapp.plantillas_enviadas
    assert (nombre, idioma, params[:4]) == ("recordatorio_cita", "es", ["Ana", "de hoy", "19:00", "Top Center (Av. Beni #142, piso 13 B)"])
    assert all("\n" not in p for p in params)
    # Queda en el historial para que Claude sepa qué se le dijo
    assert "Te recordamos tu cita de hoy a las 19:00" in almacen.historial(con_avisos["id"], CLIENTE)[-1]["content"]


def test_RF73_si_se_mueve_la_cita_los_avisos_se_rehacen(almacen, con_avisos, ahora):
    whatsapp = WhatsAppAvisos()
    s = _servicios(almacen, whatsapp)
    cita = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 9, 19, 0))
    s.enviar_avisos(con_avisos, ahora)
    nuevo = _bo("2026-11-11 18:30")
    almacen.actualizar_cita(con_avisos["id"], cita["id"], {"inicio": nuevo, "fin": nuevo + timedelta(minutes=30)}, ahora)
    s.enviar_avisos(con_avisos, ahora + timedelta(minutes=5))
    assert len(whatsapp.plantillas_enviadas) == 2  # una confirmación por cada hora (fuera de 24 h: plantilla)
    assert whatsapp.plantillas_enviadas[-1][3][1:3] == ["miércoles 11 de noviembre", "18:30"]


def test_RF73_sin_plantillas_y_fuera_de_24h_no_se_manda_y_queda_anotado(almacen, con_avisos, ahora):
    almacen.actualizar_empresa(con_avisos["id"], {"avisos": {**con_avisos["avisos"], "plantillas": False}}, ahora)
    empresa = almacen.empresa(con_avisos["id"])
    whatsapp = WhatsAppAvisos()
    cita = _cita(almacen, empresa, ahora, datetime(2026, 11, 9, 19, 0))
    [(_, _, resultado)] = _servicios(almacen, whatsapp).enviar_avisos(empresa, ahora)
    assert resultado == "omitido: fuera de las 24 horas, sin plantillas"
    assert not whatsapp.enviados and not whatsapp.plantillas_enviadas
    assert almacen.cita(empresa["id"], cita["id"])["avisos"]["enviados"]["confirmacion"] == resultado


def test_RF73_solo_usa_plantillas_aprobadas_y_revisa_su_estado_cada_media_hora(almacen, con_avisos, ahora):
    whatsapp = WhatsAppAvisos()
    whatsapp.estados = {"cita_confirmada": "PENDING"}
    cita = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 9, 19, 0))
    s = _servicios(almacen, whatsapp)
    luego = ahora + timedelta(minutes=31)  # el estado guardado ya tiene más de 30 minutos: se pregunta a Meta
    [(_, _, resultado)] = s.enviar_avisos(almacen.empresa(con_avisos["id"]), luego)
    assert resultado == "omitido: plantilla sin aprobar" and not whatsapp.plantillas_enviadas
    assert almacen.empresa(con_avisos["id"])["avisos_plantillas"]["estados"]["cita_confirmada"] == "PENDING"
    assert almacen.cita(con_avisos["id"], cita["id"])["avisos"]["enviados"]["confirmacion"] == resultado


def test_RF73_apagado_no_manda_nada(almacen, empresa, ahora):
    whatsapp = WhatsAppAvisos()
    _cita(almacen, empresa, ahora, datetime(2026, 11, 9, 19, 0))
    assert _servicios(almacen, whatsapp).enviar_avisos(empresa, ahora) == []


# ------------------------------------------------------------------ BOT-RF-74: a quién no
def test_RF74_no_escribe_a_quien_pidio_baja_ni_a_numeros_de_prueba_ni_a_la_duena(almacen, con_avisos, ahora):
    whatsapp = WhatsAppAvisos()
    s = _servicios(almacen, whatsapp)
    c1 = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 9, 19, 0))
    almacen.actualizar_paciente(con_avisos["id"], c1["paciente_id"], {"sin_recordatorios": True})
    _cita(almacen, con_avisos, ahora, datetime(2026, 11, 9, 20, 0), telefono="59100000000")
    _cita(almacen, con_avisos, ahora, datetime(2026, 11, 9, 21, 0), telefono=DUENO)
    resultados = [r for _, _, r in s.enviar_avisos(con_avisos, ahora)]
    assert resultados == ["omitido: pidió no recibir recordatorios", "omitido: número que no recibe avisos",
                          "omitido: número que no recibe avisos"]
    assert not whatsapp.enviados and not whatsapp.plantillas_enviadas


# ------------------------------------------------------------------ BOT-RF-75: textos e indicaciones por sede
@pytest.mark.parametrize("sede, frase", [
    ("Clínica INCOR", "Ve al Centro de la Mujer y pregunta por la Dra. Giovanna Daza."),
    ("cies", "consultorio 315, piso 3"),
    ("Consultorio Top Center (piso 13)", "color naranja"),
])
def test_RF75_cada_sede_lleva_sus_indicaciones_y_su_mapa(almacen, con_avisos, ahora, sede, frase):
    cita = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 9, 19, 0), sede=sede)
    texto = V.texto("hora", V.parametros("hora", cita, con_avisos, ZONA), V.config(con_avisos))
    assert frase in texto and "¿Ya estás en camino?" in texto and "escapes" not in texto


def test_RF75_sede_desconocida_no_inventa_datos(almacen, con_avisos, ahora):
    cita = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 9, 19, 0), sede="Prosalud")
    params = V.parametros("confirmacion", cita, con_avisos, ZONA)
    assert params[3:] == ["Prosalud", "La doctora te espera.", "pídela respondiendo a este mensaje."]
    assert V.primer_nombre("Paciente de WhatsApp") == "qué tal"


def test_RF75_las_plantillas_para_meta_son_de_utilidad_en_espanol_con_ejemplos():
    cfg = {**V.CONFIG_POR_DEFECTO, "doctora": "la Dra. Giovanna Daza"}
    for tipo, p in V.PLANTILLAS.items():
        d = V.definicion_meta(tipo, cfg)
        assert d["category"] == "UTILITY" and d["language"] == "es" and d["name"] == p["nombre"]
        cuerpo = d["components"][0]
        assert "{doctora}" not in cuerpo["text"] and cuerpo["text"].count("{{") == len(cuerpo["example"]["body_text"][0])
        assert all(len(b) <= 20 for b in p["botones"])


# ------------------------------------------------------------------ BOT-RF-76: respuestas del paciente
def _responder(almacen, empresa, whatsapp, texto, ahora, asistente=None):
    s = _servicios(almacen, whatsapp, asistente)
    almacen.agregar(empresa["id"], CLIENTE, "user", "hola", ahora - timedelta(hours=1))  # dentro de 24 h
    return s, s.atender(empresa, MensajeEntrante(f"w.{texto}", CLIENTE, "text", texto), ahora)


def _con_seguimiento(almacen, empresa, ahora):
    cita = _cita(almacen, empresa, ahora, datetime(2026, 11, 7, 10, 0))
    almacen.actualizar_cita(empresa["id"], cita["id"], {"avisos": {"para": cita["inicio"].isoformat(),
                                                                   "enviados": {"despues": ahora.isoformat()}}}, ahora)
    return cita


@pytest.mark.parametrize("texto, clave", [("Sí asistí", "asistio"), ("si fui", "asistio"),
                                          ("No pude asistir", "no_asistio"), ("no llegué", "no_asistio")])
def test_RF76_responde_al_seguimiento_sin_claude_y_lo_anota(almacen, con_avisos, ahora, texto, clave):
    whatsapp = WhatsAppAvisos()
    cita = _con_seguimiento(almacen, con_avisos, ahora)
    _, resultado = _responder(almacen, con_avisos, whatsapp, texto, ahora)
    assert resultado == RAPIDA
    assert almacen.cita(con_avisos["id"], cita["id"])["avisos"]["respuesta"] == clave
    assert whatsapp.enviados[-1] == (CLIENTE, V.RESPUESTAS[clave].format(nombre="Ana"))
    if clave == "no_asistio":  # la doctora se entera
        assert any(n == DUENO and "dijo que no pudo asistir" in t for n, t in whatsapp.enviados)


def test_RF76_necesito_ayuda_pasa_a_la_doctora(almacen, con_avisos, ahora):
    whatsapp = WhatsAppAvisos()
    _con_seguimiento(almacen, con_avisos, ahora)
    _, resultado = _responder(almacen, con_avisos, whatsapp, "Necesito ayuda", ahora)
    assert resultado == DERIVADO and almacen.pausado_hasta(con_avisos["id"], CLIENTE) > ahora
    assert any(n == DUENO and "pidió ayuda" in t for n, t in whatsapp.enviados)


def test_RF76_reprogramar_desde_el_recordatorio_avisa_a_la_doctora(almacen, con_avisos, ahora):
    whatsapp = WhatsAppAvisos()
    cita = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 9, 19, 0))
    almacen.actualizar_cita(con_avisos["id"], cita["id"], {"avisos": {"para": cita["inicio"].isoformat(),
                                                                      "enviados": {"dia": ahora.isoformat()}}}, ahora)
    _, resultado = _responder(almacen, con_avisos, whatsapp, "Necesito reprogramar", ahora)
    assert resultado == RAPIDA and "¿Qué día y horario te vendrían mejor?" in whatsapp.enviados[-1][1]
    assert any(n == DUENO and "pidió reprogramar su cita del lunes 9 de noviembre a las 19:00" in t for n, t in whatsapp.enviados)


def test_RF76_sin_recordatorios_en_cualquier_momento(almacen, con_avisos, ahora):
    whatsapp = WhatsAppAvisos()
    cita = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 9, 19, 0))
    _, resultado = _responder(almacen, con_avisos, whatsapp, "sin recordatorios", ahora)
    assert resultado == RAPIDA and almacen.paciente(con_avisos["id"], cita["paciente_id"])["sin_recordatorios"] is True


def test_RF76_lo_que_no_es_respuesta_a_un_aviso_lo_contesta_claude(almacen, con_avisos, ahora):
    whatsapp, asistente = WhatsAppAvisos(), AsistenteFalso()
    asistente.respuestas = ["La consulta cuesta Bs 250."]
    _con_seguimiento(almacen, con_avisos, ahora)
    _, resultado = _responder(almacen, con_avisos, whatsapp, "¿Cuánto cuesta la consulta?", ahora, asistente)
    assert resultado not in (RAPIDA, DERIVADO) and whatsapp.enviados[-1][1] == "La consulta cuesta Bs 250."
    # Sin aviso pendiente, «sí fui» no se lee como respuesta
    assert V.leer_respuesta("si fui", set()) is None


# ------------------------------------------------------------------ BOT-RF-77: no asistió o cancelada
def test_RF77_no_asistio_y_cancelada_preguntan_si_quiere_reagendar(almacen, con_avisos, ahora):
    whatsapp = WhatsAppAvisos()
    s = _servicios(almacen, whatsapp)
    falto = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 7, 10, 0), estado="no_asistio")
    cancelada = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 10, 19, 0), estado="cancelada", telefono="59172222222", nombre="Lidia")
    vieja = _cita(almacen, con_avisos, ahora - timedelta(days=5), datetime(2026, 11, 8, 19, 0), estado="cancelada", telefono="59173333333")
    hechos = {(c, t) for c, t, _ in s.enviar_avisos(con_avisos, ahora)}
    assert hechos == {(falto["id"], "no_asistio"), (cancelada["id"], "cancelada")}
    nombres = {p[1] for p in whatsapp.plantillas_enviadas}
    assert nombres == {"cita_no_asistio", "cita_cancelada"} and vieja["id"] not in {c for c, _ in hechos}
    assert s.enviar_avisos(con_avisos, ahora + timedelta(minutes=1)) == []


# ------------------------------------------------------------------ BOT-RF-78: panel
def test_RF78_el_admin_configura_los_avisos_y_crea_las_plantillas(admin, almacen, empresa, ahora, whatsapp):
    web, csrf = admin
    r = web.post(f"/panel/empresas/{empresa['id']}/avisos", data={"csrf": csrf, "activo": "1", "plantillas": "1",
                                                                 "hora_dia": "08:30", "horas_despues": "3",
                                                                 "doctora": "la Dra. Giovanna Daza", "sedes_info": SEDES})
    assert r.status_code == 302
    e = almacen.empresa(empresa["id"])
    assert e["avisos"]["activo"] and e["avisos"]["hora_dia"] == "08:30" and len(V.leer_sedes(e["sedes_info"])) == 3

    falso = WhatsAppAvisos()
    falso.estados = {}
    for metodo in ("crear_plantilla", "plantillas"):
        setattr(whatsapp, metodo, getattr(falso, metodo))
    almacen.actualizar_empresa(empresa["id"], {"coexistencia": {"waba_id": "123456"}}, ahora)
    web.post(f"/panel/empresas/{empresa['id']}/avisos", data={"csrf": csrf, "activo": "1", "plantillas": "1", "sedes_info": SEDES,
                                                         "copias": "Jorge Alvarez | 591 60222780 | Giovanna\n\n"})
    assert almacen.empresa(empresa["id"])["avisos"]["copias"] == "Jorge Alvarez | 591 60222780 | Giovanna"
    web.post(f"/panel/empresas/{empresa['id']}/plantillas", data={"csrf": csrf, "accion": "crear"})
    assert sorted(d["name"] for _, d in falso.creadas) == sorted(p["nombre"] for p in V.PLANTILLAS.values())
    assert all(w == "123456" for w, _ in falso.creadas)
    pagina = web.get(f"/panel/empresas/{empresa['id']}").get_data(as_text=True)
    assert "en revisión" in pagina and "Avisos de cita" in pagina


# ------------------------------------------------------------------ BOT-RF-79: «Por confirmar» con la hora del paciente
@pytest.fixture
def con_horario(almacen, con_avisos, ahora):
    turnos = [{"dia": d, "desde": "18:30", "hasta": "22:00", "sede": "Top Center"} for d in (0, 2, 4, 5)]
    return almacen.actualizar_empresa(con_avisos["id"], {"agenda": {"duracion": 60, "turnos": turnos}}, ahora)


def _pedido(preferencia, fecha="", hora="", sede="Top Center"):
    return {"nombre": "Ana Pérez", "motivo": "Tirse", "sede": sede, "preferencia": preferencia, "notas": "", "fecha": fecha, "hora": hora}


def test_RF79_por_confirmar_con_dia_y_hora_del_paciente_recibe_avisos(almacen, con_horario, ahora):
    from bot import agenda as A

    whatsapp = WhatsAppAvisos()
    cita = A.cita_de_pedido(almacen, con_horario, CLIENTE, _pedido("el viernes a las 19:15"), ahora, ZONA)
    assert cita["estado"] == "por_confirmar" and cita["avisos"]["hora_del_paciente"] is True
    hechos = _servicios(almacen, whatsapp).enviar_avisos(almacen.empresa(con_horario["id"]), ahora)
    assert [t for _, t, _ in hechos] == ["confirmacion"]
    assert whatsapp.plantillas_enviadas[0][3][1:3] == ["viernes 13 de noviembre", "19:15"]
    # La marca se conserva al anotar el aviso
    assert almacen.cita(con_horario["id"], cita["id"])["avisos"]["hora_del_paciente"] is True


@pytest.mark.parametrize("preferencia", [
    "que la doctora me llame",            # sin día ni hora: la hora la puso el bot
    "el viernes",                         # sin hora
    "el martes a las 19:00",              # martes no hay atención en Top Center
    "el viernes a las 16:30",             # fuera del horario
    "hoy sábado 7 de noviembre a las 10:00",  # ya pasó
])
def test_RF79_si_la_hora_la_puso_el_bot_o_no_hay_atencion_no_se_avisa(almacen, con_horario, ahora, preferencia):
    from bot import agenda as A

    cita = A.cita_de_pedido(almacen, con_horario, CLIENTE, _pedido(preferencia), ahora, ZONA)
    assert cita["avisos"]["hora_del_paciente"] is False
    assert _servicios(almacen, WhatsAppAvisos()).enviar_avisos(almacen.empresa(con_horario["id"]), ahora) == []


def test_RF79_marcar_las_que_ya_estaban_sin_crear_ni_mover(almacen, con_horario, ahora):
    from bot import agenda as A

    def vieja(numero, texto, inicio_local):
        t = almacen.anotar_contacto(con_horario["id"], numero, ahora)
        almacen.actualizar_contacto(con_horario["id"], t["id"], {"pedido": texto, "pedido_fecha": ahora - timedelta(hours=1)})
        c = _cita(almacen, con_horario, ahora, inicio_local, estado="por_confirmar", telefono=numero, nombre=texto.split(":")[0])
        return almacen.actualizar_cita(con_horario["id"], c["id"], {"avisos": {}}, ahora)

    olivia = vieja("59171111111", "Olivia: Tirse · Top Center · Viernes, de 18:30 a 22:00", datetime(2026, 11, 13, 18, 30))
    nelsy = vieja("59172222222", "Nelsy: Piso pélvico · que la doctora la llame", datetime(2026, 11, 7, 16, 30))
    antes = len(almacen.citas(con_horario["id"], ahora - timedelta(days=5), ahora + timedelta(days=30)))
    marcadas = A.marcar_horas_del_paciente(almacen, con_horario, ahora, ZONA)
    assert [c["id"] for c in marcadas] == [olivia["id"]]
    assert almacen.cita(con_horario["id"], nelsy["id"])["avisos"]["hora_del_paciente"] is False
    assert len(almacen.citas(con_horario["id"], ahora - timedelta(days=5), ahora + timedelta(days=30))) == antes


# ------------------------------------------------------------------ BOT-RF-80: «llama a la doctora» y «Escribirle» (v3.18)
def test_RF80_el_aviso_de_una_hora_dice_a_que_numero_llamar(almacen, con_avisos, ahora):
    cfg = {**V.config(con_avisos), "telefono": "75013150"}
    definicion = V.definicion_meta("hora", cfg)
    assert definicion["name"] == "cita_una_hora_llamar"
    assert "Si tienes algún problema, llama a la doctora por favor al 75013150." in definicion["components"][0]["text"]
    sin_numero = V.cuerpo_fijo("hora", V.config(con_avisos))
    assert "llama a la doctora por favor. ¡Te esperamos!" in sin_numero and "{telefono}" not in sin_numero


def test_RF80_mientras_meta_no_aprueba_la_nueva_usa_la_anterior(almacen, con_avisos, ahora):
    cita = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 9, 19, 0))
    almacen.actualizar_cita(con_avisos["id"], cita["id"], {"avisos": {"para": cita["inicio"].isoformat(), "enviados": {
        "confirmacion": "enviado", "dia": "enviado"}}}, ahora)
    whatsapp = WhatsAppAvisos()
    whatsapp.estados = {"cita_en_una_hora": "APPROVED", "cita_una_hora_llamar": "PENDING"}
    s = _servicios(almacen, whatsapp)
    s.enviar_avisos(almacen.empresa(con_avisos["id"]), _bo("2026-11-09 18:15"))
    assert [n for _, n, _, _ in whatsapp.plantillas_enviadas] == ["cita_en_una_hora"]
    assert almacen.empresa(con_avisos["id"])["avisos_plantillas"]["estados"] == {
        **{p["nombre"]: "FALTA" for p in V.PLANTILLAS.values()}, "cita_una_hora_llamar": "PENDING", "cita_en_una_hora": "APPROVED"}
    assert V.plantilla_aprobada("hora", {"cita_en_una_hora": "APPROVED", "cita_una_hora_llamar": "APPROVED"}) == "cita_una_hora_llamar"
    assert V.plantilla_aprobada("hora", {}) is None


def test_RF80_escribirle_desde_la_agenda_abre_el_chat_con_el_mensaje_listo(web, almacen, con_avisos, ahora):
    from test_negocio import _sesion

    cita = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 9, 19, 0), servicio="Valoración")
    cancelada = _cita(almacen, con_avisos, ahora, datetime(2026, 11, 9, 20, 0), estado="cancelada", telefono="59171111111")
    texto = V.mensaje_para_confirmar(cita, con_avisos, ZONA)
    assert texto.startswith("Hola, ") and "Soy la Dra. Giovanna Daza." in texto
    assert "¿Me confirmas tu cita del lunes 9 de noviembre a las 19:00 en Top Center? Te espero." in texto
    assert "Valoración" not in texto  # el motivo no va en el mensaje
    _sesion(web, almacen, con_avisos, ahora)
    dia = web.get("/negocio/dia?d=2026-11-09").get_data(as_text=True)
    assert dia.count('class="wa-cita"') == 1  # la cancelada no tiene botón
    assert f'href="https://wa.me/{cita["paciente_telefono"]}?text=' in dia and "Me%20confirmas%20tu%20cita" in dia
    assert "Escribirle por WhatsApp" in web.get(f"/negocio/citas/{cita['id']}").get_data(as_text=True)
    assert "Escribirle por WhatsApp" not in web.get(f"/negocio/citas/{cancelada['id']}").get_data(as_text=True)


# ------------------------------------------------------------------ BOT-RF-81: copia de los avisos de pacientes (v3.19)
JORGE = "59160222780"


def test_RF81_las_copias_se_leen_de_una_linea_por_persona(almacen, con_avisos, ahora):
    e = {**con_avisos, "avisos": {**con_avisos["avisos"], "copias": "Jorge Alvarez | +591 60222780 | Giovanna\n"
                                                                     "Sin número | 123\nRosa | 591 70000001"}}
    assert V.copias(e) == [{"nombre": "Jorge", "numero": JORGE, "llamar": "Giovanna"},
                           {"nombre": "Rosa", "numero": "59170000001", "llamar": "Giovanna"}]  # por defecto, de «la Dra. Giovanna Daza»
    assert V.texto_para_copia(V.copias(e)[0], "📅 Ana pidió reprogramar.") == \
        "Jorge, 📅 Ana pidió reprogramar. 👉 Llámale a Giovanna y avísale para no perder al paciente."


class SinVentanaParaJorge(WhatsAppAvisos):
    def enviar_texto(self, numero, texto):
        self.enviados.append((numero, texto))
        return Envio(numero != JORGE, None if numero != JORGE else 131047)


def test_RF81_jorge_recibe_el_aviso_y_si_no_hay_ventana_va_la_plantilla(almacen, con_avisos, ahora):
    almacen.actualizar_empresa(con_avisos["id"], {"avisos": {**con_avisos["avisos"], "copias": "Jorge Alvarez | 591 60222780 | Giovanna"}}, ahora)
    e = almacen.empresa(con_avisos["id"])
    cita = _cita(almacen, e, ahora, datetime(2026, 11, 9, 19, 0))
    almacen.actualizar_cita(e["id"], cita["id"], {"avisos": {"para": cita["inicio"].isoformat(), "enviados": {"dia": ahora.isoformat()}}}, ahora)
    whatsapp = WhatsAppAvisos()
    _responder(almacen, e, whatsapp, "Necesito reprogramar", ahora)
    a_jorge = [t for n, t in whatsapp.enviados if n == JORGE]
    assert len(a_jorge) == 1 and a_jorge[0].startswith("Jorge, 📅 Ana Pérez") and "pidió reprogramar" in a_jorge[0]
    assert a_jorge[0].endswith("Llámale a Giovanna y avísale para no perder al paciente.")
    assert any(n == DUENO for n, _ in whatsapp.enviados)  # la dueña lo sigue recibiendo, sin agregado

    # Jorge no escribió al negocio en 24 horas: va la plantilla aprobada
    sin = SinVentanaParaJorge()
    almacen.actualizar_cita(e["id"], cita["id"], {"avisos": {"para": cita["inicio"].isoformat(), "enviados": {"dia": ahora.isoformat()}}}, ahora)
    _responder(almacen, e, sin, "reprogramar", ahora + timedelta(minutes=5))  # otro texto: otro id de mensaje
    [(numero, nombre, _, params)] = sin.plantillas_enviadas
    assert (numero, nombre, params[0], params[2]) == (JORGE, "aviso_para_equipo", "Jorge", "Giovanna") and "pidió reprogramar" in params[1]


# ------------------------------------------------------------------ BOT-RF-89: avisos que Meta no entregó después (v3.25)
def test_RF89_si_meta_avisa_despues_que_no_entrego_el_aviso_a_jorge_va_la_plantilla(almacen, con_avisos, ahora):
    from bot.reglas import FallaDeEntrega
    almacen.actualizar_empresa(con_avisos["id"], {"avisos": {**con_avisos["avisos"], "copias": "Jorge Alvarez | 591 60222780 | Giovanna"}}, ahora)
    e = almacen.empresa(con_avisos["id"])
    cita = _cita(almacen, e, ahora, datetime(2026, 11, 9, 19, 0))
    almacen.actualizar_cita(e["id"], cita["id"], {"avisos": {"para": cita["inicio"].isoformat(), "enviados": {"dia": ahora.isoformat()}}}, ahora)
    whatsapp = WhatsAppAvisos()  # Meta acepta el texto...
    s, _ = _responder(almacen, e, whatsapp, "Necesito reprogramar", ahora)
    assert not whatsapp.plantillas_enviadas
    # ...y unos segundos después avisa que no lo entregó (131047): el aviso va con la plantilla
    assert s.registrar_falla(e, FallaDeEntrega("wamid.1", JORGE, 131047), ahora) == "aviso_rescatado"
    [(numero, nombre, _, params)] = whatsapp.plantillas_enviadas
    assert (numero, nombre, params[0], params[2]) == (JORGE, "aviso_para_equipo", "Jorge", "Giovanna") and "pidió reprogramar" in params[1]
    # otra falla a Jorge sin aviso pendiente, o de otro código, queda registrada como siempre
    assert s.registrar_falla(e, FallaDeEntrega("wamid.2", JORGE, 131047), ahora) == "falla_registrada"
    assert s.registrar_falla(e, FallaDeEntrega("wamid.3", CLIENTE, 131047), ahora) == "falla_registrada"
    assert len(whatsapp.plantillas_enviadas) == 1


def test_RF89_un_mensaje_que_meta_entrega_mas_de_24_horas_tarde_no_se_responde(almacen, con_avisos, ahora):
    s = _servicios(almacen, WhatsAppAvisos())
    viejo = MensajeEntrante("w.viejo", CLIENTE, "text", "hola", enviado=int((ahora - timedelta(hours=30)).timestamp()))
    assert s.atender(con_avisos, viejo, ahora) == "viejo"
    otro_viejo = MensajeEntrante("w.viejo2", CLIENTE, "text", "?", enviado=int((ahora - timedelta(hours=29)).timestamp()))
    assert s.atender(con_avisos, otro_viejo, ahora) == "viejo"
    pendientes = [e for e in almacen.eventos(con_avisos["id"]) if "escríbele tú desde el celular" in e["detalle"]]
    assert len(pendientes) == 1  # queda en la Actividad para que la dueña le escriba (una vez por día)
    reciente = MensajeEntrante("w.nuevo", CLIENTE, "text", "hola", enviado=int((ahora - timedelta(minutes=2)).timestamp()))
    assert s.atender(con_avisos, reciente, ahora) != "viejo"
    sin_hora = MensajeEntrante("w.sin", CLIENTE, "text", "hola otra vez")
    assert s.atender(con_avisos, sin_hora, ahora) != "viejo"
