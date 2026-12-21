"""v3.21: tareas de fondo juntas cada 15 minutos y aviso de las horas de Neon. Requisito BOT-RF-83."""
from datetime import timedelta
from types import SimpleNamespace

import requests

from bot import app as A
from bot import vigilancia as G
from bot.whatsapp import Envio
from conftest import WhatsAppFalso

ENTORNO = {"NEON_API_KEY": "napi_prueba", "NEON_PROYECTO": "summer-rain-1", "AVISO_NEON_NUMERO": "+591 69 000 000"}


class Respuesta:
    def __init__(self, status, datos):
        self.status_code, self._datos = status, datos

    def json(self):
        return self._datos


def _neon(horas, status=200, periodo="2026-12-01T00:00:00Z"):
    llamadas = []

    def get(url, headers=None, timeout=None):
        llamadas.append((url, headers))
        return Respuesta(status, {"project": {"compute_time_seconds": horas * 3600, "consumption_period_start": periodo}})
    get.llamadas = llamadas
    return get


class WhatsAppConPlantillas(WhatsAppFalso):
    def __init__(self):
        super().__init__()
        self.plantillas_enviadas = []

    def enviar_plantilla(self, numero, nombre, idioma, parametros):
        self.plantillas_enviadas.append((numero, nombre, list(parametros)))
        return Envio(True)


def _contexto(almacen, servicios, ahora):
    return SimpleNamespace(almacen=almacen, servicios=servicios, ahora=lambda: ahora)


def test_RF83_las_tareas_de_fondo_corren_cada_15_minutos_por_defecto():
    assert G.minutos_tareas({}) == 15
    assert G.minutos_tareas({"MINUTOS_TAREAS": "20"}) == 20
    assert G.minutos_tareas({"MINUTOS_TAREAS": "x"}) == 15
    assert G.minutos_tareas({"MINUTOS_TAREAS": "0"}) == 1


def test_RF83_sin_las_variables_el_vigilante_no_consulta_neon(almacen, servicios, empresa, ahora):
    get = _neon(99)
    v = G.VigilanteNeon({}, get)
    assert v.revisar(_contexto(almacen, servicios, ahora), ahora) == "apagado"
    assert get.llamadas == []


def test_RF83_lee_las_horas_de_la_api_de_neon(almacen, servicios, empresa, whatsapp, ahora):
    get = _neon(40)
    v = G.VigilanteNeon(ENTORNO, get)
    assert v.revisar(_contexto(almacen, servicios, ahora), ahora) == "bien"
    url, headers = get.llamadas[0]
    assert url.endswith("/projects/summer-rain-1") and headers["Authorization"] == "Bearer napi_prueba"
    assert whatsapp.enviados == []


def test_RF83_desde_95_horas_avisa_a_hugo_una_vez_por_dia(almacen, servicios, empresa, whatsapp, ahora):
    v = G.VigilanteNeon(ENTORNO, _neon(96.4))
    ctx = _contexto(almacen, servicios, ahora)
    assert v.revisar(ctx, ahora) == "avisado"
    numero, texto = whatsapp.enviados[-1]
    assert numero == "59169000000" and "96 de sus 100 horas" in texto and "summer-rain-1" in texto
    assert v.revisar(ctx, ahora + timedelta(hours=1)) == "espera"      # lee Neon cada 6 horas
    assert v.revisar(ctx, ahora + timedelta(hours=6)) == "ya avisado"  # mismo día
    assert v.revisar(ctx, ahora + timedelta(days=1)) == "avisado"      # al día siguiente, otra vez
    assert len(whatsapp.enviados) == 2


def test_RF83_fuera_de_las_24_horas_usa_la_plantilla_tecnica_aprobada(almacen, empresa, ahora):
    from bot.servicios import Servicios
    w = WhatsAppConPlantillas()
    w.ok = False  # el texto libre falla con 131047
    almacen.actualizar_empresa(empresa["id"], {"avisos_plantillas": {"estados": {"aviso_tecnico_bot": "APPROVED"}}}, ahora)
    s = Servicios(almacen, lambda e: w, lambda e: None)
    assert G.VigilanteNeon(ENTORNO, _neon(97)).revisar(_contexto(almacen, s, ahora), ahora) == "avisado"
    numero, nombre, params = w.plantillas_enviadas[0]
    assert numero == "59169000000" and nombre == "aviso_tecnico_bot" and params[0] == "Hugo"


def test_RF83_si_neon_no_responde_no_avisa_ni_rompe(almacen, servicios, empresa, whatsapp, ahora):
    def caido(*a, **k):
        raise requests.ConnectionError()
    assert G.VigilanteNeon(ENTORNO, caido).revisar(_contexto(almacen, servicios, ahora), ahora) == "sin datos"
    assert G.VigilanteNeon(ENTORNO, _neon(99, status=401)).revisar(_contexto(almacen, servicios, ahora), ahora) == "sin datos"
    assert whatsapp.enviados == []


def test_RF83_una_vuelta_hace_todas_las_tareas_y_sigue_si_una_falla(almacen, empresa, ahora):
    hechas = []

    class ServiciosQueAnotan:
        def vencer_reservas(self, e, a):
            hechas.append("reservas")

        def enviar_avisos(self, e, a):
            hechas.append("avisos")
            raise RuntimeError("falla Meta")

        def clasificar_pendientes(self, e, a):
            hechas.append("tarjetas")

        def aprender(self, e, a):
            hechas.append("aprender")

    almacen.actualizar_empresa(empresa["id"], {"avisos": {"activo": True}, "anthropic_key_cif": "x",
                                               "reservas": {"activo": True}}, ahora)

    class Vigilante:
        def revisar(self, c, a):
            hechas.append("neon")

    A._una_vuelta(_contexto(almacen, ServiciosQueAnotan(), ahora), Vigilante())
    assert hechas[-4:] == ["avisos", "tarjetas", "aprender", "neon"]
