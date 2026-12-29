"""v3.36: que nadie quede callado (BOT-RF-118).

Una respuesta automática (del anuncio de Facebook o de la app WhatsApp Business) sale uno o dos segundos después de que
escribe la persona. Meta la avisa igual que una respuesta a mano, pero no lo es: el bot no se calla por ella.

Y si alguien del negocio contestó a mano, el bot se calla, pero si la persona vuelve a escribir y nadie le contesta en
unos minutos, el bot sigue. Lo que falta contestar se guarda en la empresa (campo «retomar»):

    {"pausas": {número: hasta cuándo se calló porque contestaron a mano},
     "esperando": {número: {lo de descanso.nueva(), "primero": iso, "ultimo": iso, "sin_anotar": [mensajes], "charla", "ubicacion"}}}
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta

from . import avisos, descanso, reglas
from .reglas import MensajeEntrante

AL_INSTANTE = 3                          # segundos: nadie lee y contesta a mano tan rápido
ESPERA_ECO = 2.5                         # la respuesta automática puede llegar antes que el mensaje que la causó
RECIENTE = 10                            # segundos: si el aviso llega más tarde que eso, ya no hace falta esperar
CHARLANDO = 30                           # segundos: si la persona acaba de escribir, es a ese mensaje que le contestan a mano
LLEGADAS = 5                             # cuántos mensajes de cada persona se recuerdan para comparar
MENSAJES = 10
MINUTOS_MAX = 720
PREFIJO = "[Respuesta automática de WhatsApp, no la escribiste tú] "
NADA = "[NADA]"
NOTA = ("\n\n# Ojo\nEn este chat alguien del negocio contestó a mano y después nadie siguió. Sigue tú desde donde quedó: no saludes de "
        "nuevo, no repitas lo que ya se dijo ni lo contradigas. Si hablan de algo que no sabes, usa la marca de siempre para pasar "
        f"el chat a una persona. Si lo último no espera respuesta (un «ok», un «gracias», una despedida), contesta solo {NADA}\n")
NOTA_DEMORA = ("\n\n# Ojo\nEsta persona escribió hace unas horas y solo le llegó una respuesta automática: nadie le contestó de verdad. Discúlpate "
               "por la demora en pocas palabras y contesta lo que preguntó, sin repetir la respuesta automática.\n")
NOTA_PASADO = ("\n\n# Ojo\nA esta persona se le dijo que alguien del negocio le iba a escribir, y pasaron varios minutos sin que nadie le conteste. "
               "Sigue tú: discúlpate por la espera en pocas palabras y ayúdala con lo que sí sabes (precios, consultorios, horarios, reservar). No le "
               "digas otra vez que la pasas con alguien ni que ya le van a escribir. Si lo que pide solo lo puede "
               "resolver una persona (un resultado, algo que hablaron entre ellas), dile que lo verá en cuanto pueda y ofrece lo que sí puedes hacer. "
               "Si cuenta un dolor o una molestia, no des un diagnóstico ni cambies lo que le indicaron; si parece grave, que vaya a emergencias. "
               f"Si no puedes agregar nada útil, contesta solo {NADA}\n")
NOTA_PACIENTE = (f"\n\n# Si ya es paciente, en este chat\nEn este chat no vale la regla de contestar solo con {reglas.MARCA_PACIENTE}: ya se le avisó "
                 "a la doctora y ahora atiendes tú. No escribas esa marca: contesta lo que pregunta, como a cualquier persona.\n")
NADIE_SIGUIO = "[Pasaron unos minutos y nadie del negocio le contestó]"
DESDE_EL_CELULAR = "desde el WhatsApp Business]"  # cómo se guarda una respuesta a mano que no es texto


def minutos(empresa: dict) -> int:
    """Cuánto espera el bot antes de seguir él. 0: no sigue."""
    return max(0, min(int(empresa.get("retomar_min") or 0), MINUTOS_MAX))


def estado(empresa: dict) -> dict:
    d = empresa.get("retomar") or {}
    return {"pausas": dict(d.get("pausas") or {}), "esperando": dict(d.get("esperando") or {})}


def con_anuncio(anuncio: str, entrada: str) -> str:
    return f"{descanso.DE_ANUNCIO} {anuncio}]\n{entrada}" if anuncio else entrada


def rafaga_de(msg: MensajeEntrante, ve_video: bool) -> dict:
    return {"tipos": [msg.tipo], "fotos": [msg.media_id] if msg.tipo == "image" and msg.media_id else [],
            "videos": [msg.media_id] if ve_video else [], "textos": [msg.texto] if msg.texto else [],
            "paciente": msg.tipo == "text" and reglas.dice_paciente_antiguo(msg.texto)}


def con_mensaje(espera: dict | None, msg: MensajeEntrante, rafaga: dict, en_historial: bool, ahora: datetime) -> dict:
    """Suma un mensaje a lo que esa persona tiene sin contestar."""
    e = {"primero": ahora.isoformat(), "sin_anotar": [], **descanso.con_mensaje(espera, msg, rafaga), "ultimo": ahora.isoformat()}
    if not en_historial:
        e["sin_anotar"] = [*e["sin_anotar"], asdict(msg)][-MENSAJES:]
    return e


def nota_automatica(textos: list[str]) -> str:
    if not textos:
        return ""
    return ("\n\n# Ojo\nA su último mensaje WhatsApp ya le contestó solo, con una respuesta automática que no escribiste tú: «"
            + " ".join(textos)[:600] + "». No la repitas: contesta lo que preguntó y completa lo que le falte (si nombra un consultorio "
            "sin su enlace de Google Maps, mándaselo).\n")


# ------------------------------------------------------------------ los que ya estaban callados al publicar
def contesto_a_mano(tarjeta: dict) -> bool:
    """Lo último que se le dijo salió del celular del negocio (si salió del bot, es que el bot pasó el chat a una persona)."""
    return next((quien for quien, _ in reversed(tarjeta.get("extracto") or []) if quien != "cliente"), "") == "negocio"


def callado_por_automatica(tarjeta: dict, hasta: datetime, horas: float) -> bool:
    """La única respuesta del negocio salió segundos después del primer mensaje de esa persona."""
    primero = tarjeta.get("primer_contacto")
    return bool(primero) and abs((hasta - timedelta(hours=horas) - primero).total_seconds()) <= AL_INSTANTE + ESPERA_ECO


def solo_automatica(tarjeta: dict, chat: list[tuple[str, str, datetime]]) -> bool:
    """v3.36.2: lo último que se le dijo salió segundos después de su mensaje, y no fue el bot. Las respuestas del bot se guardan con
    la misma hora que el mensaje que contestan; las del celular del negocio, con la hora en que salieron."""
    if not chat or chat[-1][0] != "assistant":
        return False
    _, texto, salio = chat[-1]
    llegadas = [fecha for rol, _, fecha in chat if rol == "user"]
    if tarjeta.get("ultimo_de") == "cliente":  # si la automática se avisó primero, su mensaje quedó solo en la tarjeta
        llegadas.append(tarjeta["ultimo_contacto"])
    return any(abs((salio - f).total_seconds()) <= AL_INSTANTE + ESPERA_ECO for f in llegadas) \
        and (contesto_a_mano(tarjeta) or texto.endswith(DESDE_EL_CELULAR))


def rescate(tarjeta: dict, ahora: datetime, automatica: bool = False, pasado: bool = False) -> dict | None:
    """Lo que escribió y nadie le contestó, sacado de su tarjeta. None si no espera nada. `automatica`: solo le contestó una respuesta
    automática, que no cuenta. `pasado`: lo último fue el bot diciéndole que le iban a escribir, y tampoco cuenta."""
    no_cuenta = "negocio" if automatica else "bot" if pasado else ""
    ultimo, lineas = tarjeta.get("ultimo_contacto"), tarjeta.get("extracto") or []
    if tarjeta.get("ultimo_de") != "cliente" and not no_cuenta or not ultimo or ahora - ultimo >= descanso.VENTANA:
        return None
    dichas = [i for i, (quien, _) in enumerate(lineas) if quien != "cliente"]
    if no_cuenta and dichas:  # pueden ser varias seguidas
        final = dichas[-1]
        while dichas and dichas[-1] == final and lineas[final][0] == no_cuenta:
            dichas.pop()
            final -= 1
    corte = dichas[-1] + 1 if dichas else 0
    if not (textos := [texto for quien, texto in lineas[corte:] if quien == "cliente"]):
        return None
    msg = MensajeEntrante(f"rescate:{tarjeta['numero']}:{int(ultimo.timestamp())}", tarjeta["numero"], "text", "\n".join(textos))
    dichos = "\n".join(f"{'Paciente' if quien == 'cliente' else 'Negocio'}: {texto}" for quien, texto in lineas)
    sin_mapa = any(quien == "cliente" and avisos.pide_ubicacion(texto) for quien, texto in lineas) \
        and not any(quien != "cliente" and "https://" in texto for quien, texto in lineas)
    return {**con_mensaje(None, msg, rafaga_de(msg, False), False, ahora), "primero": ultimo.isoformat(), "ultimo": ultimo.isoformat(),
            "ubicacion": sin_mapa, "demora": automatica, "charla": f"\n\n# Lo último que se habló en este chat\n{dichos}\n"}
