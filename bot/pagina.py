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
RESERVAR = "Reservar cita"  # v3.39: el cuestionario de esa persona (reserva_web.py)
BOTON_RESERVA = "Elegir día y hora"
INVITA_RESERVA = "Aquí puedes ver los días y las horas libres, y reservar en un minuto 👇"
INVITA_LAS_DOS = "Aquí se ven los días y las horas libres, y se reserva en un minuto 👇 Si es más cómodo, lo hacemos por este chat."
INVITA_VER = "En nuestra página puedes ver todos los tratamientos 👇"  # v3.47: se agenda por el chat
INVITA = "En nuestra página están los detalles y las horas libres para reservar 👇"
NOTA = "[Mandaste la página web:"
LARGO = 1024  # lo que admite un mensaje con botón
NOMBRE = "enviar_pagina"
YA_RESERVO = "[Reservó en la página web]"

_NOTA = re.compile(r"\s*\[Mandaste la página web:[^\]]*\]")
_INTERES = re.compile(r"\b(?:precios?|cuanto (?:cuesta|cuestan|vale|valen|sale|esta|cobran?|es)|costos?|tratamientos?|servicios?|info|informacion|promo|promos|promocion|promociones"
                      r"|catalogo|pagina|sitio web|agendar|reservar?|(?:una|sacar|pedir) cita|horarios?|horas? libres?)\b")
_VER = re.compile(r"\b(?:precios?|cuanto (?:cuesta|cuestan|vale|valen|sale|cobran?)|costos?|tratamientos?|servicios?|info|informacion|promo|promos|promocion|promociones"
                  r"|catalogo|pagina|sitio web)\b")
_DESDE_LA_WEB = re.compile(r"\bvi (?:en )?la pagina web\b")  # así empiezan los mensajes de los botones de la página
_QUIERE_CITA = re.compile(r"\b(?:agendar(?:me)?|reservar|reserva|(?:sacar|pedir|quiero|quisiera|necesito|hacer) (?:una |mi )?cita)\b")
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


def parte_de(empresa: dict, nombre: str, reserva: dict | None = None) -> dict:
    """La que pidió Claude; si no existe, la general."""
    if reserva and nombre == RESERVAR:
        return reserva
    return next(iter(nombradas(empresa, nombre)), partes(empresa)[0])


def que_mandar(empresa: dict, pregunto: str, respuesta: str, historial: list[dict], reserva: dict | None = None,
               con_cita: bool = True, solo_mostrar: bool = False) -> dict | None:
    """La parte que va con esta respuesta aunque Claude no la haya pedido: una vez por charla y solo si viene al caso.
    `con_cita`: todavía tiene una cita por delante; si ya pasó o se canceló, puede volver a reservar.
    `solo_mostrar` (v3.47): también se agenda por el chat. El enlace para reservar va una sola vez, a quien quiere su cita; los
    tratamientos, a quien los mira y nunca en medio de una reserva."""
    plano = reglas._plano(pregunto)
    del_bot = [m["content"] for m in historial if m["role"] == "assistant"]
    if not activa(empresa) or _URGENTE.search(plano) or con_cita and any(YA_RESERVO in x for x in del_bot):
        return None
    if solo_mostrar and reserva and _QUIERE_CITA.search(plano) and not con_cita and not any(f"{NOTA} {RESERVAR}]" in x for x in del_bot):
        return las_dos(reserva)
    if solo_mostrar:
        reserva = None
    if reserva and _QUIERE_CITA.search(plano) and not any(NOTA in x for x in del_bot[-1:]):
        return reserva  # quiere su cita: aunque el enlace ya esté más arriba en la charla
    if any(NOTA in x for x in del_bot):
        return None
    if _DESDE_LA_WEB.search(plano) or any(m["role"] == "user" and _DESDE_LA_WEB.search(reglas._plano(m["content"])) for m in historial):
        return None  # escribe desde los botones de la página: ya la vio
    if solo_mostrar and any(_QUIERE_CITA.search(x) for x in (plano, *(reglas._plano(m["content"]) for m in historial if m["role"] == "user"))):
        return None
    de_eso = nombradas(empresa, pregunto)
    if not de_eso and not (_VER if solo_mostrar else _INTERES).search(plano):
        return None
    if reserva:
        return reserva  # ahí mismo elige qué quiere atenderse, el día y la hora
    if not de_eso:
        de_eso = nombradas(empresa, respuesta)
    parte = de_eso[0] if len(de_eso) == 1 else partes(empresa)[0]
    return para_mostrar(parte) if solo_mostrar else parte


def las_dos(reserva: dict) -> dict:
    return {**reserva, "invita": INVITA_LAS_DOS}


def para_mostrar(parte: dict) -> dict:
    return {**parte, "invita": INVITA_VER}


def invita(parte: dict) -> str:
    return parte.get("invita") or (INVITA_RESERVA if parte["nombre"] == RESERVAR else INVITA)


def sin_nota(texto: str) -> str:
    """La respuesta sola, sin la invitación ni la nota: para no repetir el mismo mensaje."""
    if NOTA not in texto:
        return texto
    return _NOTA.sub("", texto).strip().removesuffix(INVITA).removesuffix(INVITA_RESERVA).removesuffix(INVITA_VER).removesuffix(INVITA_LAS_DOS).strip()


def mandar(whatsapp, numero: str, empresa: dict, texto: str, parte: dict, invitar: bool):
    """(envío, lo que queda en el historial). Si el botón falla, sale el mismo texto con la dirección a la vista."""
    enlace = empresa["web_url"] + parte["ruta"]
    completo = f"{texto}\n\n{invita(parte)}" if invitar and texto else texto or invita(parte)
    envio = whatsapp.enviar_enlace(numero, completo, BOTON_RESERVA if parte["nombre"] == RESERVAR else BOTON, enlace) if len(completo) <= LARGO and hasattr(whatsapp, "enviar_enlace") else None
    if not envio:
        envio = whatsapp.enviar_texto(numero, f"{completo}\n{enlace}")
    return envio, f"{completo} {NOTA} {parte['nombre']}]"


def herramienta(empresa: dict, con_reserva: bool = False, solo_mostrar: bool = False) -> dict:
    nombres = ([RESERVAR] if con_reserva else []) + [p["nombre"] for p in partes(empresa)]
    return {
        "name": NOMBRE,
        "description": _SOLO_MOSTRAR if solo_mostrar else (
            "Pega a tu respuesta un botón que abre la página web del negocio, donde se ven los tratamientos con sus precios y las horas libres para "
            "reservar. Úsala cuando pregunten precios, tratamientos, promociones o cómo reservar, o cuando pidan la página. Primero responde tú lo que "
            "preguntó: el botón acompaña, no reemplaza. Una vez por conversación, salvo que la pidan o pasen a otro tema. No la uses con quien cuenta "
            "una urgencia o un reclamo, ni con quien escribió desde la página."),
        "input_schema": {"type": "object", "required": ["parte"], "properties": {
            "parte": {"type": "string", "enum": nombres, "description": f"Qué parte se abre. «{nombres[0]}» si no dijo qué le interesa."}}},
    }


def instrucciones(con_reserva: bool = False, con_cita: bool = False, solo_mostrar: bool = False) -> str:
    if solo_mostrar:
        return _MOSTRAR
    return _GENERAL + (_RESERVA + (_CON_CITA if con_cita else _SIN_CITA) if con_reserva else "")


_SOLO_MOSTRAR = ("Pega a tu respuesta un botón que abre la página web del negocio, para que la persona vea los tratamientos con sus precios. Úsala cuando quiera ver qué "
                 "tratamientos o promociones hay, o cuando pida la página. Para agendar vale lo que dice «Agendar». Primero responde lo que preguntó. Una vez "
                 "por conversación, salvo que la pidan o pasen a otro tema. No la uses con quien cuenta una urgencia o un reclamo, ni con quien escribió desde la página.")
_MOSTRAR = ("- El negocio tiene página web, con los tratamientos y sus precios. Usa enviar_pagina con quien quiera ver qué más hay. El botón va "
            "pegado a tu respuesta: escribe la respuesta igual y di en pocas palabras qué va a ver. No escribas la dirección ni digas que no hay página.\n")
_GENERAL = ("- El negocio tiene página web. Usa enviar_pagina para que la persona vea ahí los tratamientos, los precios y las horas libres. El botón va "
            "pegado a tu respuesta: escribe la respuesta igual y di en pocas palabras qué va a ver. No escribas la dirección ni digas que no hay página.\n")
_RESERVA = (f"- Para agendar, lo primero es enviar_pagina con la parte «{RESERVAR}»: la persona elige ahí el día y la hora, pone su nombre y la cita entra sola a "
            "la agenda; el resumen y el QR le llegan después por este chat. No le pidas esos datos aquí ni inventes horas libres. Si prefiere hacerlo por el chat, o la "
            "página no le funciona, sigue tú como siempre.\n")
_CON_CITA = "- Esta persona ya tiene una cita por delante en la agenda: no la anotes de nuevo.\n"
_SIN_CITA = "- Esta persona no tiene ninguna cita por delante, aunque el historial diga que reservó antes: si quiere otra, manda la página.\n"
