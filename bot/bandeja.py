"""v3.46: los avisos que suenan en el celular quedan guardados en la app, y cada uno abre a la persona (BOT-RF-134).

Pedido de Hugo del 31/12/2026: «que en la app aparezcan todos los avisos que le salen en las notificaciones y manden directo a su detalle
con el número y la persona», y «cuando los revise, leído y se archive; si no los lee, quedan como pendientes». Se guardan con la empresa (campo «bandeja»), del más viejo al más nuevo:

    {"id", "titulo", "texto", "enlace": a dónde lleva si no es de nadie, "numeros": [...], "citas": [ids], "privado": solo la dueña, "vistos": [usuarios que lo abrieron], "fecha"}
"""
from __future__ import annotations

from datetime import datetime, timedelta

MAXIMO = 200
DIAS = 30  # los leídos; los que nadie abrió siguen hasta que alguien los lea
PERSONAS = 12  # las que entran en un aviso («Hoy tienes 9 citas»)
ENLACE = "/negocio/avisos"


def con_uno_mas(avisos: list[dict], titulo: str, texto: str, enlace: str, ahora: datetime, numeros=(), citas=(), privado: bool = False) -> list[dict]:
    """La lista con el aviso nuevo al final, sin los leídos que ya son viejos."""
    nuevo = {"id": max((a["id"] for a in avisos), default=0) + 1, "titulo": titulo[:120], "texto": texto[:600], "enlace": enlace, "privado": privado, "vistos": [],
             "numeros": list(dict.fromkeys(n for n in numeros if n))[:PERSONAS], "citas": list(dict.fromkeys(citas))[:PERSONAS], "fecha": ahora.isoformat()}
    return [*(a for a in avisos if not a["vistos"] or ahora - datetime.fromisoformat(a["fecha"]) <= timedelta(days=DIAS)), nuevo][-MAXIMO:]


def de(empresa: dict, duena: bool) -> list[dict]:
    """Los que puede ver esta persona, del más nuevo al más viejo."""
    return [a for a in reversed(empresa.get("bandeja") or []) if duena or not a["privado"]]


def sin_leer(empresa: dict, usuario: dict) -> int:
    return sum(usuario["id"] not in a["vistos"] for a in de(empresa, usuario["rol"] == "dueno"))


def enlace_de(aviso: dict) -> str:
    """A dónde lleva la notificación. Ahí queda leído, y si no es de nadie sigue a su pantalla (por ejemplo, «Mi bot»)."""
    return f"{ENLACE}/{aviso['id']}"
