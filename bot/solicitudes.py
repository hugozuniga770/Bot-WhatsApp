"""v3.26: lo que un negocio le pide a quien administra el bot (BOT-RF-93, pedido de Hugo del 27/12/2026).

La dueña escribe en su panel qué necesita (o manda «Solicitud: …» desde su WhatsApp personal). A Hugo le
llega el aviso y la solicitud queda en su panel, lista para copiarla y pasársela a Claude. Una solicitud
nunca cambia nada sola: siempre pasa por quien administra.
"""
import re

ESTADOS = {"nueva": "Nueva", "en_marcha": "En marcha", "lista": "Resuelto", "descartada": "No se hará"}
ABIERTAS = ("nueva", "en_marcha")
LARGO_MAXIMO = 2000
LARGO_AVISO = 300
ENLACE_ADMIN = "/panel/solicitudes"
ENLACE_NEGOCIO = "/negocio/solicitudes"


def limpiar(texto: str) -> str:
    """Sin espacios de más ni líneas vacías repetidas."""
    lineas = [re.sub(r"[ \t]+", " ", linea).strip() for linea in (texto or "").replace("\r", "").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lineas)).strip()[:LARGO_MAXIMO]


def leer_mensaje(texto: str) -> str | None:
    """«Solicitud: que el bot diga…» -> «que el bot diga…». «Solicitud» sola -> "". Otra cosa -> None."""
    m = re.match(r"\s*solicitud\s*(?:[:.,;-]+(.*)|)$", texto or "", re.I | re.S)
    return limpiar(m.group(1) or "") if m else None


def texto_de_aviso(solicitud: dict, empresa: dict) -> tuple[str, str]:
    urgente = "URGENTE. " if solicitud["urgente"] else ""
    texto = " ".join(solicitud["texto"].split())
    return (f"{urgente}Solicitud n.º {solicitud['id']} de {empresa.get('nombre') or 'un negocio'}",
            texto if len(texto) <= LARGO_AVISO else texto[:LARGO_AVISO - 1].rstrip() + "…")


def texto_para_claude(solicitud: dict, empresa: dict, fecha: str) -> str:
    """Lo que se copia con «Copiar para Claude»."""
    return (f"Solicitud n.º {solicitud['id']} de {empresa.get('nombre') or 'un negocio'} ({solicitud['autor']}, {fecha}"
            f"{', urgente' if solicitud['urgente'] else ''}):\n«{solicitud['texto']}»")


def texto_de_estado(solicitud: dict) -> tuple[str, str]:
    """El aviso a la dueña cuando cambia el estado."""
    titulos = {"en_marcha": "Ya estamos con tu solicitud", "lista": "Resuelto: lo que pediste ya está", "descartada": "Respuesta a tu solicitud",
               "nueva": "Tu solicitud está anotada"}
    pedido = " ".join(solicitud["texto"].split())
    return titulos[solicitud["estado"]], solicitud["respuesta"] or (pedido if len(pedido) <= 120 else pedido[:119].rstrip() + "…")
