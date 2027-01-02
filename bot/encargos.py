"""v3.51: la dueña le pide al bot que le escriba a una persona, y él le cuenta qué contestó (BOT-RF-146 y 147).

Pedido de Hugo del 02/01/2027: «háblale a tal paciente y pregúntale qué necesita, y que el bot le diga: buenas tardes, ¿qué se le ofrece?».
Y solicitud n.º 5 de la doctora: si la paciente no responde, mandarle un recordatorio pasado un rato. Se guarda con la empresa (campo «encargos»):

    {número: {"texto": lo que se le escribió, "fecha": iso, "quien": quién lo pidió, "id": el del mensaje en Meta,
              "bot": True si lo escribió el bot (False: le escribió ella a mano y solo pidió el recordatorio),
              "atiende": True mientras el bot sigue esa charla, "contesto": iso o "", "recordar": cuándo toca, iso o "", "recordatorio": el texto,
              "recordado": iso o ""}}

Solo hay uno por persona: el último.
"""
from __future__ import annotations

import difflib
from datetime import datetime, time, timedelta

from . import avisos, reglas

VIGENCIA = timedelta(days=3)             # lo que dura el encargo: después, la persona vuelve a ser atendida como siempre
HORAS = 3                                # cuánto se espera para recordarle, si ella no dijo
HORAS_MAX = 72
DE_DIA = (time(8, 0), time(21, 0))       # un recordatorio nunca sale de noche
MARGEN = timedelta(minutes=30)           # las tareas de fondo corren cada 15 minutos
RECIEN = timedelta(hours=1)              # si ella acaba de escribirle a mano, el recordatorio espera
LARGO = 900
OPCIONES = {"1": "En 1 hora", "3": "En 3 horas", "6": "En 6 horas", "20": "Mañana"}
RECORDATORIO = {
    "tu": "Hola{nombre}, ¿pudiste ver mi mensaje? Si quieres, te ayudo a agendar tu cita o a resolver lo que necesites. 😊",
    "usted": "Hola{nombre}, ¿pudo ver mi mensaje? Si quiere, le ayudo a agendar su cita o a resolver lo que necesite. 😊",
}


def nota(encargo: dict, dueno: str) -> str:
    """Lo que Claude tiene que saber cuando la persona contesta."""
    return ("\n\n# Por qué le escribiste\n" + (f"{dueno} te pidió que le escribieras a esta persona, y le mandaste: «{encargo['texto']}». " if encargo["bot"] else "")
            + f"Ahora está contestando. Atiéndela tú y ayúdala con lo que sí sabes. A {dueno} ya le llega lo que conteste: no digas que la pasas con "
            f"ella, salvo que pida algo que solo {dueno} puede resolver. Si pregunta si eres {dueno}, dile la verdad: eres su asistente. No des diagnósticos ni cambies lo que le indicaron.\n")


def es_el_listo(listo: dict | None, escrito: str, ahora: datetime) -> bool:
    """Si lo que salió de su celular es el mensaje que el bot le dejó escrito, aunque lo haya retocado."""
    if not listo or not escrito or ahora - datetime.fromisoformat(listo["fecha"]) > VIGENCIA:
        return False
    a, b = reglas._plano(listo["texto"]), reglas._plano(escrito)
    return a in b or difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.7


def de(empresa: dict, numero: str, ahora: datetime) -> dict | None:
    """El encargo de esa persona, si todavía vale."""
    e = (empresa.get("encargos") or {}).get(numero)
    if not e:
        return None
    desde = max(e["fecha"], e.get("recordado") or "", e["recordar"])  # v3.52: con un recordatorio puesto sigue valiendo hasta que salga, y después
    return e if ahora - datetime.fromisoformat(desde) <= VIGENCIA else None


def atiende(empresa: dict, numero: str, ahora: datetime) -> bool:
    """Si el bot sigue la charla porque ella se lo pidió, aunque sea un contacto guardado en su celular."""
    return bool((de(empresa, numero, ahora) or {}).get("atiende"))


def espera_respuesta(empresa: dict, numero: str, ahora: datetime) -> bool:
    """El bot le escribió porque ella lo pidió, y todavía no contesta."""
    e = de(empresa, numero, ahora)
    return bool(e and e["bot"] and not e["contesto"] and not e.get("fallo"))


def vigentes(empresa: dict, ahora: datetime) -> dict:
    return {n: e for n in empresa.get("encargos") or {} if (e := de(empresa, n, ahora))}


def cuando_recordar(ahora: datetime, horas: float, cierra: datetime | None, zona: str) -> datetime | None:
    """A las horas que pidió, de día, y antes de que WhatsApp deje de aceptar mensajes (`cierra`; None: sale con plantilla).
    None: no queda un momento que sirva."""
    toca = ahora + timedelta(hours=max(1, min(float(horas), HORAS_MAX)))
    local = avisos._local(toca, zona)
    if local.time() >= DE_DIA[1]:
        local = (local + timedelta(days=1)).replace(hour=8, minute=30, second=0, microsecond=0)
    elif local.time() < DE_DIA[0]:
        local = local.replace(hour=8, minute=30, second=0, microsecond=0)
    toca = local.astimezone(ahora.tzinfo)
    if cierra and toca > cierra - MARGEN:
        local = avisos._local(cierra - MARGEN, zona)
        if local.time() < DE_DIA[0]:  # cierra de madrugada: la noche anterior
            local = (local - timedelta(days=1)).replace(hour=20, minute=30, second=0, microsecond=0)
        elif local.time() >= DE_DIA[1]:
            local = local.replace(hour=20, minute=30, second=0, microsecond=0)
        toca = local.astimezone(ahora.tzinfo)
    return toca if toca - ahora >= MARGEN else None


def es_de_dia(ahora: datetime, zona: str) -> bool:
    return DE_DIA[0] <= avisos._local(ahora, zona).time() < DE_DIA[1]


def texto_de_recordar(encargo: dict, zona: str) -> str:
    momento = avisos._local(datetime.fromisoformat(encargo["recordar"]), zona)
    return f"el {momento:%d/%m} a las {momento:%H:%M}"
