"""BOT-RF-88: página pública de Hugo Zuniga Automatizaciones y su política de privacidad."""


def test_RF88_la_pagina_del_proveedor_es_publica(web):
    r = web.get("/automatizaciones")
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "Hugo Zuniga Automatizaciones" in html
    assert "wa.me/59169246105" in html
    assert "/automatizaciones/privacidad" in html


def test_RF88_la_privacidad_del_proveedor_es_publica(web):
    r = web.get("/automatizaciones/privacidad")
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "Política de privacidad" in html and "Anthropic" in html and "Neon" in html


def test_RF88_la_raiz_sigue_llevando_al_panel(web):
    assert web.get("/").status_code in (301, 302)
