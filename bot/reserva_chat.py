"""v3.47: el bot agenda por el chat a quien no se registra en la página (BOT-RF-140, pedido de Hugo, 31/12/2026).

Pregunta de a poco lo mismo que preguntaba el cuestionario de /reservar y la cita entra igual a la agenda
(`reserva_web.guardar`): con el mismo control de horario y cupos, y el mismo resumen con el mapa y el QR.
La página se ofrece una vez; si a los ESPERA minutos la persona no aparece en la agenda, el bot le ofrece hacerlo por aquí. A quién
se está esperando queda en la empresa (campo «sin_reservar»): {número: desde cuándo}.
"""
from __future__ import annotations

import re

from datetime import datetime, timedelta

from . import agenda, avisos, pagina, reglas, reserva_web, reservas

VER, AGENDAR = "ver_horas_libres", "agendar_cita"
NOMBRES = (VER, AGENDAR)
NOTA = "[Agendaste su cita]"
ESPERA = 5  # minutos
VENCE = timedelta(hours=3)  # si el bot estuvo apagado, pasado esto ya no se pregunta
MAX_DIAS = 8  # días por consulta: alcanza para ofrecer y no llena el mensaje de horas

HERRAMIENTAS = [
    {"name": VER,
     "description": "Los próximos días con horas libres en la agenda, por consultorio. Úsala siempre antes de ofrecer o aceptar una hora; nunca inventes horas.",
     "input_schema": {"type": "object", "properties": {
         "sede": {"type": "string", "description": "El consultorio que prefiere. Vacío para ver todos."},
         "desde": {"type": "string", "description": "AAAA-MM-DD: a partir de qué día mirar, si pidió uno. Vacío: desde hoy."}}}},
    {"name": AGENDAR,
     "description": "Anota la cita en la agenda. Úsala solo cuando la persona ya dijo que sí al resumen que le hiciste (día, hora y consultorio). El sistema le "
                    "manda solo el resumen con el mapa y, si corresponde, el QR.",
     "input_schema": {"type": "object", "required": ["nombre", "motivo", "sede", "fecha", "hora", "dijo_que_si"], "properties": {
         "nombre": {"type": "string", "description": "Nombre de quien se va a atender"},
         "apellido": {"type": "string", "description": "Apellido. Vacío si no lo dio."},
         "motivo": {"type": "string", "description": "Qué se quiere atender, en pocas palabras"},
         "sede": {"type": "string", "description": "El consultorio, como salió en ver_horas_libres"},
         "fecha": {"type": "string", "description": "AAAA-MM-DD, como salió en ver_horas_libres"},
         "hora": {"type": "string", "description": "HH:MM, como salió en ver_horas_libres"},
         "correo": {"type": "string", "description": "Solo si lo dio por su cuenta; no lo pidas"},
         "cambiar": {"type": "boolean", "description": "true solo si ya tiene una cita y quiere moverla a este día y hora"},
         "dijo_que_si": {"type": "boolean", "description": "true si le resumiste la cita y sus condiciones y aceptó"}}}},
]

QUE_HACER = {
    "falta_nombre": "Pregúntale a nombre de quién la anotas.",
    "falta_el_si": "Todavía no se anotó. Resúmele en una frase el día, la hora y el consultorio, con las condiciones, y pregúntale si está bien.",
    "ya_tiene": "Ya tiene esa cita. Pregúntale si la quiere cambiar; si dice que sí, repite con cambiar en true.",
    "menos_de_24_horas": "Faltan menos de 24 horas y ya hay un pago: no la muevas tú. Dile que se lo consultas a la persona a cargo y pásale la conversación.",
    "ocupado": "Esa hora se acaba de llenar. Usa ver_horas_libres y ofrécele otra.",
    "muy_pronto": "Esa hora ya pasó. Usa ver_horas_libres y ofrécele otra.",
    "dia_bloqueado": "Ese día no se atiende. Usa ver_horas_libres y ofrécele otro.",
    "turno_invalido": "Esa hora no está en la agenda. Usa ver_horas_libres y ofrécele una de las que salen.",
}


PREGUNTA = {
    "usted": "{hola}vi que su cita todavía no quedó anotada en la página 😊 Si quiere, me da los datos por aquí y yo la agendo. ¿Qué día le queda mejor?",
    "tu": "{hola}vi que tu cita todavía no quedó anotada en la página 😊 Si quieres, me das los datos por aquí y yo la agendo. ¿Qué día te queda mejor?",
}
_YA_PREGUNTO = re.compile(r"¿[^?]*\b(?:d[ií]as?|horas?|horario|nombre|consultorio|ma[ñn]ana|tarde|agend\w+|anot\w+)\b[^?]*\?", re.I)


def ya_pregunto(texto: str) -> bool:
    """El bot ya le está pidiendo los datos por el chat: no hace falta otro mensaje."""
    return bool(_YA_PREGUNTO.search(texto or ""))


def pregunta(empresa: dict, tarjeta: dict | None) -> str:
    nombre = reserva_web.nombre_conocido(tarjeta or {})
    texto = PREGUNTA[reglas.trato(empresa)].format(hola=f"{nombre}, " if nombre else "")
    return texto[0].upper() + texto[1:]


def toca_preguntar(desde: str, ahora: datetime) -> bool | None:
    """None: todavía no pasaron los minutos."""
    paso = ahora - datetime.fromisoformat(desde)
    return None if paso < timedelta(minutes=ESPERA) else paso < VENCE


def activa(empresa: dict) -> bool:
    return bool(empresa.get("agendar_chat") and (empresa.get("agenda") or {}).get("turnos"))


def _sede(empresa: dict, nombre: str) -> str:
    """El consultorio como está en la agenda, aunque lo nombren de otra manera («Clínica INCOR» es «INCOR»). «» si no se reconoce."""
    plano = reglas._plano(nombre or "")
    if not plano:
        return ""
    ficha = avisos.sede_de(empresa, nombre)
    for s in agenda.sedes(empresa):
        suyo = reglas._plano(s)
        if suyo in plano or plano in suyo or ficha and avisos.sede_de(empresa, s) == ficha:
            return s
    return ""


def horas(libres: list[dict], empresa: dict, entrada: dict) -> dict:
    """Lo que ve Claude: hasta MAX_DIAS días con sus horas."""
    sede, desde = _sede(empresa, str(entrada.get("sede") or "")), str(entrada.get("desde") or "")
    dias = [d for d in libres if (not sede or d["sede"] == sede) and d["fecha"] >= desde][:MAX_DIAS]
    return {"dias": dias} if dias else {"dias": [], "nota": "No hay horas libres para eso en la agenda. Ofrécele otro día u otro consultorio, o anota lo que prefiere con pedir_cita."}


def leer(empresa: dict, entrada: dict) -> tuple[dict, str]:
    """(el pedido para `reserva_web.guardar`, qué falta). El apellido se pide, pero no se exige."""
    p, _ = reserva_web.leer(entrada)
    p["turno"] = f"{str(entrada.get('fecha') or '').strip()}T{str(entrada.get('hora') or '').strip().zfill(5)}|{_sede(empresa, str(entrada.get('sede') or ''))}"
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", p["correo"]):
        p["correo"] = ""
    if len(p["nombre"]) < 2:
        return p, "falta_nombre"
    return p, "" if entrada.get("dijo_que_si") is True else "falta_el_si"


def instrucciones(empresa: dict, cita: dict | None, paga: bool, zona: str, con_pagina: bool = False) -> str:
    dueno = empresa.get("dueno_nombre") or "la persona a cargo"
    pago = (" y que la consulta se paga antes con el QR que le va a llegar (un día antes de la cita), y que ese pago no se devuelve" if paga else "")
    if cita:
        c = reserva_web.para_mostrar(cita, zona)
        suya = (f"- Ya tiene una cita: {c['dia']} a las {c['hora']} en {c['sede']}"
                f"{' (falta que ' + dueno + ' la confirme)' if cita['estado'] == agenda.POR_CONFIRMAR else ''}. No la anotes de nuevo. Si la quiere mover, haz lo mismo con «cambiar».\n")
    else:
        suya = "- No tiene ninguna cita por delante, aunque el historial diga que tuvo una.\n"
    return ("\n# Agendar por este chat (vale sobre cualquier otra indicación de cómo agendar)\n"
            + (f"- La primera vez que quiera una cita, ofrécele la página con enviar_pagina y la parte «{pagina.RESERVAR}», y dile que si le es más cómodo lo hacen por aquí. Solo "
               "una vez. Si sigue escribiendo por este chat, te da algún dato o no quiere entrar, agéndala tú sin volver a mandarla a la página.\n" if con_pagina and not cita else
               "- Agendas tú, aquí mismo. No mandes a nadie a la página para reservar ni le digas que se registre.\n") +
            "- Para anotarla necesitas: qué se quiere atender, en qué consultorio, qué día, a qué hora, y su nombre y apellido. Usa lo que ya te dijo y no lo vuelvas a preguntar. El teléfono no lo pidas: ya lo tienes.\n"
            "- Lo que falte, pregúntalo como en una charla: una sola cosa por mensaje, y siempre después de responder lo que te preguntó. Nunca mandes una lista de datos para "
            "llenar ni digas «necesito que me des». El nombre y el apellido van juntos y al final («¿A nombre de quién la anoto?»); si solo da el nombre, sigue con eso.\n"
            f"- Antes de hablar de horas usa {VER} y ofrece 2 o 3 que le sirvan. Si pidió una hora que no está, dile la más cercana.\n"
            f"- Con todo eso, resúmelo en una frase y pregunta si está bien, contándole de paso que la puede cambiar hasta 24 horas antes{pago}. Cuando diga que sí, usa {AGENDAR}.\n"
            "- El sistema le manda solo el resumen con el mapa. No lo repitas ni escribas nada más, salvo que te haya preguntado otra cosa.\n"
            "- Si duda o no quiere agendar todavía, no insistas: responde y deja la puerta abierta.\n"
            f"- pedir_cita queda solo para esto: quiere que la llamen, viene con otra persona, pide un domingo, o ninguna hora libre le sirve. Ahí {dueno} confirma.\n" + suya)


def pedir_cita(herramienta: dict) -> dict:
    """La misma herramienta, para lo que no entra solo en la agenda."""
    return {**herramienta, "description": "Deja anotado para la persona a cargo un pedido que no puedes agendar tú: quiere que la llamen, viene con otra persona, pide un "
                                          f"domingo, o ninguna hora libre le sirve. Para una cita normal usa {AGENDAR}."}


def paga_antes(almacen, empresa: dict, numero: str) -> bool:
    """Si le va a llegar el QR: hay uno cargado y nunca se atendió."""
    return bool(reservas.cobro(empresa).get("qr_id")) and reservas.es_paciente_nuevo(almacen, empresa["id"], almacen.paciente_por_telefono(empresa["id"], numero))


def resultado(r: dict) -> dict:
    """Lo que se le cuenta a Claude después de anotar."""
    if not r["ok"]:
        return {**r, "que_hacer": QUE_HACER.get(r["motivo"], "No se anotó. Ofrécele otra hora.")}
    if not r["whatsapp"]:
        return {**r, "que_hacer": "La cita quedó anotada, pero el resumen no salió: dile tú el día, la hora y el consultorio en una frase."}
    return {**r, "que_hacer": "Listo: ya le llegó el resumen con el mapa y, si le tocaba, el QR. No escribas nada más, salvo que te haya preguntado otra cosa."}
