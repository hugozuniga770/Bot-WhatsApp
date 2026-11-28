"""El bot aprende de las respuestas que la dueña da a mano desde el celular (v3.7, D-50).

1. Cuando la dueña responde a mano (coexistencia), se guarda la última pregunta del cliente y su
   respuesta (como mucho 30 pendientes). Los chats de familia y amigos no se guardan.
2. La tarea de fondo, con 3 o más pendientes, le pide a Claude que saque solo datos generales y
   útiles para otros clientes (precios, cómo trabaja, indicaciones, políticas), sin nada personal.
3. Esos datos (como mucho 40) van al manual en «Lo que aprendiste de las respuestas de …». Si
   contradicen la información del negocio, vale la información del negocio. En el panel se ven y
   se borran uno por uno.
"""
import json
import re

MAX_PENDIENTES = 30
MAX_DATOS = 40

SISTEMA = """

# Ahora no respondes a un cliente
Te paso preguntas de clientes y cómo respondió {dueno} a mano. Saca SOLO datos generales que sirvan para responder a otros clientes: precios, qué incluye un servicio, cómo trabaja, indicaciones antes o después de un tratamiento, horarios o políticas.
No incluyas nombres, teléfonos, fechas u horas de una cita, datos de salud de una persona, ni nada personal o de un solo cliente. No repitas lo que ya sabes (está en el manual o en la lista que te paso).
Responde SOLO con un JSON: {{"datos": ["frase corta y clara", ...]}} (como mucho 5; vacío si no hay nada nuevo)."""


def config_de(empresa: dict) -> dict:
    d = dict((empresa or {}).get("aprendido") or {})
    d["pendientes"] = list(d.get("pendientes") or [])
    d["datos"] = list(d.get("datos") or [])
    return d


def texto_para_aprender(datos: dict) -> str:
    ya = "\n".join(f"- {x['texto']}" for x in datos["datos"]) or "(nada todavía)"
    pares = "\n\n".join(f"Cliente: {p['p']}\nRespuesta: {p['r']}" for p in datos["pendientes"])
    return f"Lo que ya aprendiste:\n{ya}\n\nRespuestas nuevas:\n\n{pares}"


def leer(texto: str) -> list[str]:
    m = re.search(r"\{.*\}", texto or "", re.S)
    if not m:
        return []
    try:
        lista = json.loads(m.group(0)).get("datos") or []
    except (ValueError, AttributeError):
        return []
    salida = []
    for x in lista[:5]:
        x = re.sub(r"\s+", " ", str(x or "")).strip()[:240]
        if len(x) >= 8 and not re.search(r"\d{7,}", x):  # nada que parezca un teléfono
            salida.append(x)
    return salida


def sumar(datos: dict, nuevos: list[str], ahora) -> int:
    vistos = {d["texto"].casefold() for d in datos["datos"]}
    sumados = 0
    for x in nuevos:
        if x.casefold() not in vistos:
            datos["datos"].append({"texto": x, "fecha": ahora.isoformat()})
            vistos.add(x.casefold())
            sumados += 1
    datos["datos"] = datos["datos"][-MAX_DATOS:]
    return sumados


def seccion_manual(empresa: dict) -> str:
    datos = config_de(empresa)["datos"]
    if not datos:
        return ""
    dueno = empresa.get("dueno_nombre") or "la persona a cargo"
    lineas = "\n".join(f"- {d['texto']}" for d in datos)
    return (f"\n# Lo que aprendiste de las respuestas de {dueno}\n"
            f"Esto lo respondió {dueno} a otros clientes. Si algo contradice la información del negocio de arriba, vale lo de arriba.\n"
            f"{lineas}\n")
