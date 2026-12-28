"""v3.37: el bot manda a la página web del negocio (BOT-RF-120, pedido de Hugo, 28/12/2026).

Hasta aquí la dirección solo salía con la confirmación de una cita: a quien preguntaba un precio nunca se le nombraba.
El botón va pegado a la respuesta, en el mismo mensaje: no gasta un mensaje más de los que cobra Meta.

Las partes de la página se escriben en el panel (`web_partes`), una por línea: «nombre, otras palabras: /ruta».
La primera es la general, para quien pregunta sin decir de qué.
"""
from __future__ import annotations

import re

from . import reglas

BOTON = "Ver en la página"
INVITA = "En nuestra página están los detalles y las horas libres para reservar 👇"
NOTA = "[Mandaste la página web:"
LARGO = 1024  # lo que admite un mensaje con botón
NOMBRE = "enviar_pagina"

_NOTA = re.compile(r"\s*\[Mandaste la página web:[^\]]*\]")
_INTERES = re.compile(r"\b(?:precios?|cuanto (?:cuesta|cuestan|vale|valen|sale|esta|cobran?|es)|costos?|tratamientos?|servicios?|info|informacion|promo|promos|promocion|promociones"
                      r"|catalogo|pagina|sitio web|agendar|reservar?|(?:una|sacar|pedir) cita|horarios?|horas? libres?)\b")
_DESDE_LA_WEB = re.compile(r"\bvi (?:en )?la pagina web\b")  # así empiezan los mensajes de los botones de la página
_URGENTE = re.compile(r"\b(?:urgente|urgencia|emergencia|sangr\w*|hemorragia|fiebre|desmay\w*|no puedo respirar|reaccion|infeccion|infectad\w*|hinchad\w*"
                      r"|(?:mucho|fuerte|insoportable) dolor|dolor (?:muy )?(?:fuerte|insoportable)|reclamo|queja|estafa\w*|devolucion)\b")


def leer_partes(texto: str) -> list[dict]:
    """«Faciales, bótox: /faciales» -> [{"nombre", "palabras", "ruta"}]. Lo que no trae una ruta del mismo sitio se ignora."""
    partes = []
    for linea in str(texto or "").splitlines():
        nombres, _, ruta = linea.rpartition(":")
        ruta, nombres = ruta.strip(), [n.strip() for n in nombres.split(",") if n.strip()]
        if nombres and re.fullmatch(r"/(?!/)[A-Za-z0-9/_#.-]*", ruta):
            partes.append({"nombre": nombres[0], "palabras": [p for p in map(reglas._plano, nombres) if p], "ruta": ruta})
    return partes


def partes(empresa: dict) -> list[dict]:
    return leer_partes(empresa.get("web_partes", "")) or [{"nombre": "Inicio", "palabras": ["inicio"], "ruta": "/"}]


def activa(empresa: dict) -> bool:
    return bool(empresa.get("web_sugerir") and empresa.get("web_url"))


def nombradas(empresa: dict, texto: str) -> list[dict]:
    plano = f" {reglas._plano(texto)} "
    return [p for p in partes(empresa) if any(f" {x} " in plano for x in p["palabras"])]


def parte_de(empresa: dict, nombre: str) -> dict:
    """La que pidió Claude; si no existe, la general."""
    return next(iter(nombradas(empresa, nombre)), partes(empresa)[0])


def que_mandar(empresa: dict, pregunto: str, respuesta: str, historial: list[dict]) -> dict | None:
    """La parte que va con esta respuesta aunque Claude no la haya pedido: una vez por charla y solo si viene al caso."""
    plano = reglas._plano(pregunto)
    if not activa(empresa) or _URGENTE.search(plano) or any(m["role"] == "assistant" and NOTA in m["content"] for m in historial):
        return None
    if _DESDE_LA_WEB.search(plano) or any(m["role"] == "user" and _DESDE_LA_WEB.search(reglas._plano(m["content"])) for m in historial):
        return None  # escribe desde los botones de la página: ya la vio
    de_eso = nombradas(empresa, pregunto)
    if not de_eso and not _INTERES.search(plano):
        return None
    if not de_eso:
        de_eso = nombradas(empresa, respuesta)
    return de_eso[0] if len(de_eso) == 1 else partes(empresa)[0]


def sin_nota(texto: str) -> str:
    return _NOTA.sub("", texto).strip()


def mandar(whatsapp, numero: str, empresa: dict, texto: str, parte: dict, invitar: bool):
    """(envío, lo que queda en el historial). Si el botón falla, sale el mismo texto con la dirección a la vista."""
    enlace = empresa["web_url"] + parte["ruta"]
    completo = f"{texto}\n\n{INVITA}" if invitar and texto else texto or INVITA
    envio = whatsapp.enviar_enlace(numero, completo, BOTON, enlace) if len(completo) <= LARGO and hasattr(whatsapp, "enviar_enlace") else None
    if not envio:
        envio = whatsapp.enviar_texto(numero, f"{completo}\n{enlace}")
    return envio, f"{completo} {NOTA} {parte['nombre']}]"


def herramienta(empresa: dict) -> dict:
    nombres = [p["nombre"] for p in partes(empresa)]
    return {
        "name": NOMBRE,
        "description": (
            "Pega a tu respuesta un botón que abre la página web del negocio, donde se ven los tratamientos con sus precios y las horas libres para "
            "reservar. Úsala cuando pregunten precios, tratamientos, promociones o cómo reservar, o cuando pidan la página. Primero responde tú lo que "
            "preguntó: el botón acompaña, no reemplaza. Una vez por conversación, salvo que la pidan o pasen a otro tema. No la uses con quien cuenta "
            "una urgencia o un reclamo, ni con quien escribió desde la página."),
        "input_schema": {"type": "object", "required": ["parte"], "properties": {
            "parte": {"type": "string", "enum": nombres, "description": f"Qué parte se abre. «{nombres[0]}» si no dijo qué le interesa."}}},
    }


INSTRUCCIONES = ("- El negocio tiene página web. Usa enviar_pagina para que la persona vea ahí los tratamientos, los precios y las horas libres. El botón va "
                 "pegado a tu respuesta: escribe la respuesta igual y di en pocas palabras qué va a ver. No escribas la dirección ni digas que no hay página.\n")
