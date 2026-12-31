"""v3.44 (C-76, BOT-RF-127): de madrugada el bot se deja dormir para no pasar las horas gratis de Render."""
from datetime import datetime, time

import pytest
import requests

from bot import app as modulo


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
