"""v3.45: el panel de cada negocio con sus propios colores (BOT-RF-131, pedido de Hugo del 31/12/2026).

El diseño es uno solo, oscuro y minimalista. Cada negocio elige dos colores (el de fondo y el que resalta), la letra y
su logo (`logos.py`); todos los demás tonos se calculan aquí. Un negocio sin estilo elegido sigue viendo el panel de siempre.
La pantalla de entrar todavía no sabe quién es: usa el último negocio que entró en ese celular (o el que pide la app).
"""
from __future__ import annotations

import re
from pathlib import Path

COOKIE = "marca"
CARPETA = Path(__file__).parent / "static" / "marcas"
LETRAS = {
    "moderna": ("Bricolage Grotesque", "Atkinson Hyperlegible"),
    "elegante": ("Cormorant Garamond", "Jost"),
}
FUENTES = {
    "moderna": "family=Atkinson+Hyperlegible:wght@400;700&family=Bricolage+Grotesque:opsz,wght@12..96,500..800",
    "elegante": "family=Cormorant+Garamond:wght@600;700&family=Jost:wght@400;500;600",
}
POR_DEFECTO = {"activa": False, "fondo": "#1b1d22", "acento": "#8fb4ff", "letras": "moderna", "logo": "", "logo_id": None, "icono_id": None, "placa": None}
# v3.48: el panel del administrador, donde se manejan todas las empresas: negro y grises, sin el color de ninguna (BOT-RF-141).
PANEL = {**POR_DEFECTO, "activa": True, "panel": True, "slug": "panel", "nombre": "Empresas", "fondo": "#0a0b0d", "acento": "#d3d6db", "letras": "elegante",
         "icono": "/static/panel-512.png"}
_COLOR = re.compile(r"#[0-9a-fA-F]{6}")


def color(texto, si_no: str) -> str:
    texto = str(texto or "").strip()
    return texto.lower() if _COLOR.fullmatch(texto) else si_no


def _luz(c: str) -> float:
    """Luminancia relativa (WCAG), de 0 (negro) a 1 (blanco)."""
    canales = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in canales)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(a: str, b: str) -> float:
    claro, oscuro = sorted((_luz(a), _luz(b)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


def mezclar(a: str, b: str, cuanto: float) -> str:
    """`cuanto` de `a` y el resto de `b`."""
    return "#" + "".join(f"{round(int(a[i:i + 2], 16) * cuanto + int(b[i:i + 2], 16) * (1 - cuanto)):02x}" for i in (1, 3, 5))


def de(empresa: dict | None) -> dict | None:
    """El estilo del negocio, ya revisado, o None si usa el panel de siempre. `logo` e `icono` son direcciones, o "" si no tiene.

    El logo subido desde el panel manda; `logo` a secas es uno que viene con el bot (static/marcas)."""
    m = {**POR_DEFECTO, **((empresa or {}).get("marca") or {})}
    if not m["activa"]:
        return None
    propio = m["logo"] if re.fullmatch(r"[a-z0-9-]+", str(m["logo"] or "")) else ""
    logo, icono = (f"/static/marcas/{n}.png" if propio and (CARPETA / f"{n}.png").is_file() else "" for n in (propio, f"{propio}-icono"))
    if m["logo_id"]:
        logo, icono = f"/marca/{empresa['slug']}/{m['logo_id']}.png", f"/marca/{empresa['slug']}/{m['icono_id']}.png" if m["icono_id"] else ""
    return {**m, "slug": empresa["slug"], "nombre": empresa.get("nombre") or "", "fondo": color(m["fondo"], POR_DEFECTO["fondo"]),
            "icono": icono, "acento": color(m["acento"], POR_DEFECTO["acento"]), "letras": m["letras"] if m["letras"] in LETRAS else "moderna", "logo": logo}


def tonos(m: dict) -> dict[str, str]:
    """Del color del negocio salen un fondo siempre oscuro y un acento que siempre se lee encima."""
    fondo = m["fondo"]
    while _luz(fondo) > 0.012:
        fondo = mezclar(fondo, "#000000", .9)
    acento = m["acento"]
    superficie = mezclar("#ffffff", fondo, .06)
    negro = mezclar(fondo, "#000000", .7)
    while contraste(acento, superficie) < 3 or max(contraste("#ffffff", acento), contraste(negro, acento)) < 4.5:
        acento = mezclar(acento, "#ffffff", .95)  # los botones, lo más cerca posible del color de la empresa
    boton = acento
    while contraste(acento, superficie) < 4.6:  # las letras de ese color, un poco más claras si hace falta
        acento = mezclar(acento, "#ffffff", .9)
    tinta = mezclar(m["fondo"], "#ffffff", .08)
    sobre = "#ffffff" if contraste("#ffffff", boton) >= 4.5 else negro
    return {
        "fondo": fondo, "superficie": superficie, "hundido": mezclar("#ffffff", fondo, .1), "linea": mezclar("#ffffff", fondo, .15),
        "tinta": tinta, "tinta-suave": mezclar(tinta, fondo, .68), "tajibo": acento, "tajibo-oscuro": mezclar(acento, "#ffffff", .85),
        "tajibo-claro": mezclar(acento, fondo, .16),
        "boton": boton, "boton-toque": mezclar(boton, "#ffffff", .88), "sobre-acento": sobre, "ok": "#5fcf9a", "atencion": "#e9b949", "falla": "#f08a80", "pendiente": mezclar(tinta, fondo, .5), "barra-fondo": fondo, "barra-texto": tinta,
    }


def css(m: dict) -> str:
    titulos, texto = LETRAS[m["letras"]]
    lineas = [f"  --{k}: {v};" for k, v in tonos(m).items()]
    lineas += [f'  --titulos: "{titulos}", Georgia, serif;' if m["letras"] == "elegante" else f'  --titulos: "{titulos}", system-ui, sans-serif;',
               f'  --texto: "{texto}", "Segoe UI", system-ui, sans-serif;']
    return ":root:root {\n" + "\n".join(lineas) + "\n  color-scheme: dark;\n}\n"
