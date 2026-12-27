"""v3.32: qué hacer antes de la sesión (idea 23, pedido de Hugo del 27/12/2026). Los consejos los dice la doctora; el bot
solo los repite. Van una vez por cita, con la confirmación o con el recordatorio.

Se guardan en la empresa (`consejos`), uno por línea: «láser: no tomes sol tres días antes». La doctora también los puede
mandar por WhatsApp desde su número: «Antes de láser: no tomes sol tres días antes».
"""
from __future__ import annotations

import re
import unicodedata

LARGO = 300
MAXIMO = 40
PARA_TODOS = {"todos", "todo", "todas", "cualquier cita", "la cita", "venir"}
QUITAR = {"nada", "ninguno", "quitar", "borrar"}


def _llano(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", texto))


def leer(texto: str) -> list[tuple[str, str]]:
    """Las líneas «tratamiento: consejo». Las que no tienen los dos puntos no se guardan."""
    salida = []
    for linea in (texto or "").splitlines():
        para, _, consejo = (" ".join(parte.split()) for parte in linea.partition(":"))
        if _llano(para) and consejo:
            salida.append((para[:60], consejo[:LARGO]))
    return salida[:MAXIMO]


def escribir(consejos: list[tuple[str, str]]) -> str:
    return "\n".join(f"{para}: {consejo}" for para, consejo in consejos)


def para_la_cita(empresa: dict, servicio: str) -> str:
    """El consejo del tratamiento de esa cita: el más específico, o el que vale para todas. «» si la doctora no dijo nada."""
    palabras, mejor = set(_llano(servicio).split()), ("", -1)
    for para, consejo in leer(empresa.get("consejos") or ""):
        pide = _llano(para)
        puntos = 0 if pide in PARA_TODOS else len(pide.split()) if set(pide.split()) <= palabras else -1
        if puntos > mejor[1]:
            mejor = (consejo, puntos)
    return mejor[0]


def leer_mensaje(texto: str) -> tuple[str, str] | None:
    """«Antes de la limpieza facial: ven sin maquillaje» -> («limpieza facial», «ven sin maquillaje»). Otra cosa -> None."""
    m = re.fullmatch(r"\s*antes\s+de(?:l|\s+la|\s+el|\s+los|\s+las)?\s+([^:\n]{2,60}?)\s*:\s*(.+)", texto or "", re.I | re.S)
    return (" ".join(m[1].split()), " ".join(m[2].split())[:LARGO]) if m else None


def anotar(actual: str, para: str, consejo: str) -> tuple[str, str]:
    """(consejos nuevos, lo que se le contesta a la doctora)."""
    otros = [(p, c) for p, c in leer(actual) if _llano(p) != _llano(para)]
    donde = "de cualquier cita" if _llano(para) in PARA_TODOS else f"de {para}"
    if _llano(consejo) in QUITAR:
        return escribir(otros), f"Listo, ya no digo nada antes {donde}."
    if len(otros) >= MAXIMO:
        return actual, "Ya hay muchos consejos guardados. Quita uno, por ejemplo: «Antes de láser: nada»."
    return escribir([*otros, (para, consejo)]), f"✅ Antes {donde}, a cada paciente le diré: «{consejo}». Para quitarlo: «Antes de {para}: nada»."


def seccion_manual(empresa: dict) -> str:
    lista = leer(empresa.get("consejos") or "")
    if not lista:
        return ""
    return ("\n# Qué hacer antes de la sesión (lo dice la doctora)\n" + "\n".join(f"- {p}: {c}" for p, c in lista)
            + "\nSi preguntan por otro tratamiento, no inventes: di que la doctora se lo explica.\n")
