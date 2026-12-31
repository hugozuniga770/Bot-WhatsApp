"""Tarjetas de clientes (v3.5): una por cada persona que escribe al WhatsApp del negocio.

De dónde salen los datos (todo queda separado por empresa, BOT-RF-12):
- Mensajes que llegan al bot: número, nombre de perfil de WhatsApp y el texto.
- Respuestas a mano desde el celular (coexistencia) y respuestas del bot.
- Historial de 6 meses de la coexistencia: fechas, cuántos mensajes y los últimos textos.
- Contactos guardados en el celular: el nombre con que la dueña los agendó.

La etapa (cliente potencial, cliente, frecuente, no interesado, familia, proveedor) la propone
la IA con los últimos mensajes; si la persona tiene citas atendidas en la agenda, manda la
agenda. Lo que la dueña elige a mano no lo vuelve a cambiar nadie (D-47).
"""
import json
import re

from . import reglas

ETAPAS = reglas.ETAPAS
ETAPAS_SIN_BOT = reglas.ETAPAS_SIN_BOT
ETAPAS_IA = ("potencial", "cliente", "frecuente", "no_interesado")  # la IA solo sugiere familia/otro
CITAS_FRECUENTE = 3
NOMBRES_DE = {"cliente": "escribió", "negocio": "respondiste tú", "bot": "respondió el bot"}

CLASIFICADOR_SISTEMA = """Ordenas los contactos del WhatsApp de un negocio: {negocio}.
Te paso los últimos mensajes de UNA persona con el negocio ("Cliente" es la persona; "Negocio" es la dueña; "Bot" es el asistente).
Responde SOLO con un JSON, sin texto antes ni después:
{{"etapa": "potencial|cliente|frecuente|no_interesado", "interes": "...", "resumen": "...", "sugerencia": "familia|otro|"}}
- etapa: "potencial" si consulta o pide precios pero todavía no vino; "cliente" si ya se atendió o pagó una sesión; "frecuente" si se ve que viene seguido o hizo varias sesiones; "no_interesado" si dijo que no le interesa o pidió que no le escriban.
- interes: el servicio o tema que le interesa, en 2 a 6 palabras (vacío si no se sabe).
- resumen: una frase corta (máximo 20 palabras) de lo último que pasó, para que la dueña sepa qué hacer.
- sugerencia: "familia" si parece familiar o amigo de la dueña (trato personal, sin consultas del negocio); "otro" si es un proveedor, un banco, publicidad o un trámite; si no, "".
No inventes: si no está claro, deja "potencial" y los otros campos vacíos."""


def nombre_de(contacto: dict) -> str:
    """El nombre que puso la dueña, el de su agenda o el del perfil de WhatsApp."""
    for campo in ("nombre", "nombre_agenda", "nombre_perfil"):
        if (contacto.get(campo) or "").strip():
            return contacto[campo].strip()
    return ""


def etapa_efectiva(contacto: dict, citas: dict | None = None) -> str:
    """La etapa que se muestra: la elegida a mano, o la de la agenda si ya vino, o la de la IA."""
    etapa = contacto.get("etapa") or "potencial"
    if contacto.get("etapa_manual"):
        return etapa
    atendidas = ((citas or {}).get(contacto.get("numero") or "") or {}).get("atendidas", 0)
    if atendidas >= CITAS_FRECUENTE:
        return "frecuente"
    if atendidas >= 1 and etapa in ("potencial", "no_interesado", "cliente"):
        return "cliente"
    return etapa


def para_mostrar(contactos: list[dict], citas: dict) -> list[dict]:
    """Agrega a cada tarjeta su nombre, la etapa que se ve y sus citas."""
    salida = []
    for c in contactos:
        info = (citas or {}).get(c.get("numero") or "") or {"atendidas": 0, "proximas": 0}
        salida.append({**c, "nombre_visible": nombre_de(c), "etapa_visible": etapa_efectiva(c, citas),
                       "citas_atendidas": info["atendidas"], "citas_proximas": info["proximas"],
                       "ultimo_texto": NOMBRES_DE.get(c.get("ultimo_de") or "", "")})
    return salida


def contar(cuenta_por_etapa: dict) -> list[tuple[str, str, int]]:
    """[(etapa, nombre, cantidad)] en el orden de ETAPAS, para los filtros del panel."""
    return [(clave, nombre, int(cuenta_por_etapa.get(clave, 0))) for clave, nombre in ETAPAS.items()]


def texto_para_clasificar(contacto: dict) -> str:
    nombres = {"cliente": "Cliente", "negocio": "Negocio", "bot": "Bot"}
    lineas = [f"{nombres.get(de, 'Cliente')}: {texto}" for de, texto in (contacto.get("extracto") or []) if texto]
    cabeza = f"Nombre: {nombre_de(contacto) or 'sin nombre'}" + (" (está guardado en la agenda del celular)" if contacto.get("en_agenda") else "")
    return cabeza + "\n\n" + "\n".join(lineas[-reglas.LINEAS_EXTRACTO:])


def leer_clasificacion(texto: str) -> dict | None:
    """El JSON que devuelve la IA, con valores seguros. None si no se entiende."""
    m = re.search(r"\{.*\}", texto or "", re.S)
    if not m:
        return None
    try:
        datos = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(datos, dict):
        return None
    etapa = str(datos.get("etapa") or "").strip()
    sugerencia = str(datos.get("sugerencia") or "").strip()
    return {
        "etapa": etapa if etapa in ETAPAS_IA else "potencial",
        "interes": str(datos.get("interes") or "").strip()[:80],
        "resumen": str(datos.get("resumen") or "").strip()[:240],
        "sugerencia": sugerencia if sugerencia in ETAPAS_SIN_BOT else "",
    }


def cambios_por_etapa_manual(etapa: str) -> dict:
    """Al marcar a alguien como familia o proveedor, el bot deja de responderle y se borran sus
    mensajes guardados y el resumen (no hacen falta para el negocio)."""
    cambios = {"etapa": etapa, "etapa_manual": True, "sugerencia": ""}
    if etapa in ETAPAS_SIN_BOT:
        cambios.update(extracto=[], resumen="", interes="", por_clasificar=False, llamar=None, llamar_por="")
    return cambios
