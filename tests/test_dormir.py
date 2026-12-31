"""v3.44 (C-76, BOT-RF-127): de madrugada el bot se deja dormir para no pasar las horas gratis de Render."""
from datetime import datetime, time, timezone
from types import SimpleNamespace

import pytest
import requests

from bot import app as modulo
from bot import vigilancia as G


@pytest.mark.parametrize("hora, duerme", [
    (time(23, 44), False), (time(23, 45), True), (time(3, 0), True), (time(6, 59), True), (time(7, 0), False), (time(15, 0), False)])
def test_RF127_duerme_solo_de_madrugada(hora, duerme):
    assert modulo.toca_dormir(hora, modulo.horario_de_dormir({})) is duerme


def test_RF127_se_puede_apagar_o_cambiar():
    assert modulo.horario_de_dormir({"DORMIR": "0"}) is None
    assert not modulo.toca_dormir(time(3, 0), None)
    assert modulo.horario_de_dormir({"DORMIR": "01:00 - 05:30"}) == (time(1, 0), time(5, 30))
    assert modulo.toca_dormir(time(2, 0), (time(1, 0), time(5, 30)))
    assert not modulo.toca_dormir(time(6, 0), (time(1, 0), time(5, 30)))


def test_RF127_mal_escrito_usa_el_de_siempre():
    assert modulo.horario_de_dormir({"DORMIR": "de noche"}) == modulo.horario_de_dormir({})


@pytest.mark.parametrize("hora, visitas", [(3, 0), (15, 1)])
def test_RF127_de_madrugada_no_se_visita(monkeypatch, hora, visitas):
    class Fin(Exception):
        pass

    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 1, 5, hora, 0, tzinfo=tz)

    vueltas, pedidos = [], []

    def dormir(_):
        vueltas.append(1)
        if len(vueltas) > 1:
            raise Fin

    monkeypatch.setattr("time.sleep", dormir)
    monkeypatch.setattr(modulo, "datetime", Reloj)
    monkeypatch.setattr(requests, "get", lambda url, timeout: pedidos.append(url))
    with pytest.raises(Fin):
        modulo._mantener_despierto("https://bot.example", 1, "America/La_Paz", modulo.horario_de_dormir({}))
    assert pedidos == ["https://bot.example/salud"] * visitas


# ------------------------------------------------------------------ aviso de las horas de Render
ENTORNO = {"RENDER": "true", "AVISO_NEON_NUMERO": "+591 69 000 000"}


def _contexto(almacen, servicios):
    return SimpleNamespace(almacen=almacen, servicios=servicios)


def _utc(dia, hora=12):
    return datetime(2027, 1, dia, hora, tzinfo=timezone.utc)


def test_RF127_suma_lo_despierto_por_mes(almacen_contrato):
    assert almacen_contrato.sumar_despierto("2027-01", 1020) == 1020
    assert almacen_contrato.sumar_despierto("2027-01", 900) == 1920
    assert almacen_contrato.sumar_despierto("2027-02", 60) == 60


def test_RF127_cuenta_desde_que_arranca_sin_repetir(almacen, servicios, empresa):
    reloj = SimpleNamespace(t=0.0)
    v = G.VigilanteRender(ENTORNO, lambda: reloj.t)
    for t in (120, 1020, 1920):  # al arrancar, y cada vuelta
        reloj.t = t
        assert v.revisar(_contexto(almacen, servicios), _utc(2)) == "bien"
    assert almacen.sumar_despierto("2027-01", 0) == 1920


@pytest.mark.parametrize("por_dia, avisa", [(18, False), (24, True)])
def test_RF127_avisa_solo_si_no_van_a_alcanzar(almacen, servicios, empresa, whatsapp, por_dia, avisa):
    almacen.sumar_despierto("2027-01", por_dia * 9 * 3600)
    v = G.VigilanteRender(ENTORNO, lambda: 0.0)
    assert v.revisar(_contexto(almacen, servicios), _utc(10, 0)) == ("avisado" if avisa else "bien")
    assert bool(whatsapp.enviados) is avisa
    if avisa:
        numero, texto = whatsapp.enviados[-1]
        assert numero == "59169000000" and "750 horas" in texto
        assert v.revisar(_contexto(almacen, servicios), _utc(10, 1)) == "ya avisado"


def test_RF127_desde_700_avisa_aunque_falte_poco(almacen, servicios, empresa, whatsapp):
    almacen.sumar_despierto("2027-01", 630 * 3600)
    assert G.VigilanteRender(ENTORNO, lambda: 0.0).revisar(_contexto(almacen, servicios), _utc(31, 12)) == "avisado"


@pytest.mark.parametrize("cambio", [{"RENDER": ""}, {"AVISO_NEON_NUMERO": ""}, {"MANTENER_DESPIERTO": "0"}])
def test_RF127_apagado_fuera_del_plan_gratis(almacen, servicios, empresa, cambio):
    assert G.VigilanteRender({**ENTORNO, **cambio}).revisar(_contexto(almacen, servicios), _utc(20)) == "apagado"
