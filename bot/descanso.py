"""v3.34: si WhatsApp no entrega por falta de pago (131042), el bot descansa: no llama a Claude (BOT-RF-116).

Lo que falta contestar se guarda en la empresa (campo «descanso») y se contesta cuando Meta vuelve a entregar. Para
saberlo, cada tanto sale un saludo fijo a alguien que espera: si Meta lo rechaza, no le llega nada y no cuesta nada.

    {"activo": bool, "desde": iso, "prueba": {"numero", "id", "fecha", "rechazada"} | None,
     "rechazados": [números a los que Meta no entregó en este descanso],
     "esperando": {número: {"envios": [[método, argumentos, opciones, reserva sin pagar o None]], "msg": {…} | None, "tipos", "fotos", "videos", "paciente", "intentos"}}}
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta

from .reglas import MensajeEntrante
from .whatsapp import Envio

SIN_PAGO = 131042
VENTANA = timedelta(hours=24)            # después, WhatsApp ya no deja contestar con un mensaje normal
DE_LA_CHARLA = ("charla", "retomado", "ubicacion")  # v3.36: lo que se sabe de un chat que nadie siguió no se pierde en la fila
INTENTOS = 3                             # veces que se repite un envío que falla por otra cosa (sin conexión, por ejemplo)
ENTRE_PRUEBAS = timedelta(minutes=10)
SIN_RECHAZO = timedelta(minutes=2)       # Meta rechaza en segundos: si en este rato no lo hizo, el saludo salió
ENVIOS = ("enviar_texto", "enviar_botones", "enviar_enlace", "enviar_imagen")
DE_ANUNCIO = "[Llegó desde un anuncio de Meta."
YA_NO_VALE = ("\n\n# Ojo\nLa reserva de la que le hablaste ya no está en pie: el horario se liberó o cambió. No le pidas ese pago; mira cómo "
              "está su reserva o los turnos libres antes de contestarle.\n")
SALUDO = {"usted": "Hola, recibimos su mensaje. En un momento le respondemos.",
          "tu": "Hola, recibimos tu mensaje. En un momento te respondemos."}
PAGOS = "https://business.facebook.com/billing_hub/accounts"


def estado(empresa: dict) -> dict:
    d = empresa.get("descanso") or {}
    return {"activo": bool(d.get("activo")), "desde": d.get("desde"), "prueba": d.get("prueba"),
            "rechazados": list(d.get("rechazados") or []), "esperando": dict(d.get("esperando") or {})}


def descansa(empresa: dict) -> bool:
    return bool(empresa.get("descansar")) and estado(empresa)["activo"]


def es_libre(d: dict, numero: str, historial: list[dict], retomado: bool = False) -> bool:
    """Quien llegó por un anuncio puede tener la conversación gratis: se le contesta, salvo que Meta ya lo haya rechazado.
    `retomado`: el bot estaba callado y no guardó de dónde llegó, así que se prueba una vez."""
    return numero not in d["rechazados"] and (retomado or any(m["role"] == "user" and DE_ANUNCIO in m["content"] for m in historial))


def nueva() -> dict:
    return {"envios": [], "msg": None, "tipos": [], "fotos": [], "videos": [], "textos": [], "paciente": False, "intentos": 0}


def con_mensaje(espera: dict | None, msg: MensajeEntrante, rafaga: dict) -> dict:
    """Suma lo que acaba de escribir la persona a lo que ya tenía sin contestar."""
    e = {**nueva(), **(espera or {}), **{k: rafaga[k] for k in DE_LA_CHARLA if rafaga.get(k)}}
    return {**e, "msg": asdict(msg), "tipos": e["tipos"] + rafaga["tipos"], "fotos": e["fotos"] + rafaga["fotos"],
            "videos": e["videos"] + rafaga["videos"], "textos": e["textos"] + rafaga.get("textos", []), "paciente": e["paciente"] or bool(rafaga.get("paciente"))}


def a_quien_probar(d: dict, sirve) -> str | None:
    """El que sigue en la fila, para no escribirle siempre al mismo. `sirve(numero)`: si todavía se le puede escribir."""
    fila = list(d["esperando"])
    ultimo = (d["prueba"] or {}).get("numero")
    if ultimo in fila:
        corte = fila.index(ultimo) + 1
        fila = fila[corte:] + fila[:corte]
    return next((n for n in fila if sirve(n)), None)


def sigue_en_pie(reserva: list | None, cita: dict | None, ahora: datetime) -> bool:
    """Si lo que se escribió cuando había una reserva sin pagar todavía se puede mandar."""
    if not reserva:
        return True
    return bool(cita) and cita["inicio"].isoformat() == reserva[1] and (
        cita["estado"] in ("por_revisar", "confirmada")
        or cita["estado"] == "pendiente_pago" and not (cita.get("reserva_vence") and cita["reserva_vence"] <= ahora))


def salio(prueba: dict | None, ahora: datetime) -> bool:
    return bool(prueba) and not prueba["rechazada"] and ahora - datetime.fromisoformat(prueba["fecha"]) >= SIN_RECHAZO


def toca_probar(prueba: dict | None, ahora: datetime) -> bool:
    return not prueba or ahora - datetime.fromisoformat(prueba["fecha"]) >= ENTRE_PRUEBAS


class Anotador:
    """El WhatsApp de siempre, pero cuenta qué se le mandó al paciente, por si Meta avisa después que no lo entregó."""

    def __init__(self, whatsapp, numero: str, anotar):
        self._whatsapp, self._numero, self._anotar = whatsapp, numero, anotar

    def __getattr__(self, nombre):
        metodo = getattr(self._whatsapp, nombre)
        if nombre not in ENVIOS:
            return metodo

        def enviar(numero, *args, **opciones):
            envio = metodo(numero, *args, **opciones)
            if numero == self._numero and self._anotar([nombre, list(args), opciones], envio):
                return Envio(True, detalle="en espera")  # sale al volver: para el historial es como si ya se hubiera mandado
            return envio
        return enviar
