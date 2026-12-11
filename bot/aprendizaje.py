"""El bot aprende de las respuestas que la dueña da a mano desde el celular (v3.7, D-50).

1. Cuando la dueña responde a mano (coexistencia), se guarda la última pregunta del cliente y su
   respuesta (como mucho 30 pendientes). Los chats de familia y amigos no se guardan.
2. La tarea de fondo, con 3 o más pendientes, le pide a Claude que saque solo datos generales y
   útiles para otros clientes (precios, cómo trabaja, indicaciones, políticas), sin nada personal.
3. Esos datos (sin límite desde v3.20; antes se borraban los más viejos pasados los 40) van al manual en «Lo que aprendiste de las respuestas de …». Si
   contradicen la información del negocio, vale la información del negocio. En el panel se ven y
   se borran uno por uno.
"""
import json
import re

MAX_PENDIENTES = 30
MAX_DATOS = None  # v3.20: sin límite (pedido de Hugo). Lo viejo solo se quita si una regla nueva lo reemplaza
MAX_QUITAR = 6

SISTEMA = """

# Ahora no respondes a un cliente: aprendes de {dueno}
Te paso conversaciones en las que {dueno} respondió a mano. A veces también va lo que el bot había respondido antes.
Saca reglas cortas y generales que sirvan para responder mejor a otros clientes, de tres tipos:
1. Datos: precios, qué incluye un servicio, cómo trabaja, indicaciones, horarios o políticas.
2. Correcciones: si {dueno} respondió distinto o mejor que el bot (el bot se equivocó, no supo, fue frío o no llevó a la llamada), escribe la regla que el bot debe seguir. Por ejemplo: «Cuando preguntan por X, no digas Y: di Z y ofrece que la doctora la llame».
3. Forma de hablar: frases o maneras típicas de {dueno} para saludar, dar confianza o cerrar la cita (por ejemplo: «Mira, primero tengo que evaluarte…»). Escríbelas como guía de estilo.
No incluyas nombres, teléfonos, fechas u horas de una cita, datos de salud de una persona, ni nada personal o de un solo cliente. No repitas lo que ya está en la lista que te paso.
Si una regla nueva corrige o reemplaza a una de la lista (por ejemplo, cambió un precio o {dueno} ahora lo hace distinto), pon el número de la vieja en "quitar". No quites nada que siga siendo cierto.
Responde SOLO con un JSON: {{"datos": ["frase corta y clara", ...], "quitar": [números]}} (como mucho 6 datos; vacío si no hay nada nuevo)."""


def config_de(empresa: dict) -> dict:
    d = dict((empresa or {}).get("aprendido") or {})
    d["pendientes"] = list(d.get("pendientes") or [])
    d["datos"] = list(d.get("datos") or [])
    return d


def texto_para_aprender(datos: dict) -> str:
    ya = "\n".join(f"{i}. {x['texto']}" for i, x in enumerate(datos["datos"], 1)) or "(nada todavía)"
    pares = "\n\n".join((f"Cliente: {p['p']}\n" + (f"El bot había respondido: {p['b']}\n" if p.get("b") else "")
                          + f"Respuesta a mano: {p['r']}") for p in datos["pendientes"])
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
    for x in lista[:6]:
        x = re.sub(r"\s+", " ", str(x or "")).strip()[:240]
        if len(x) >= 8 and not re.search(r"\d{7,}", x):  # nada que parezca un teléfono
            salida.append(x)
    return salida


# Textos que manda el propio bot aunque el chat esté en pausa (avisos de cita): no son respuestas a mano
_DEL_BOT = ("Tu cita con ", "Te recordamos tu cita", "Queríamos saber si pudiste asistir", "Vimos que no pudiste venir",
            "quedó cancelada. ¿Pasó algo?", "Recibimos tu comprobante", "No pudimos confirmar tu pago")


def emparejar(eventos: list[tuple], chats: dict, pausa) -> list[dict]:
    """v3.20: las respuestas a mano de la dueña en el historial, con la pregunta anterior y lo que había dicho el bot.

    El evento «manual» solo se anota en la primera respuesta (la que pausa el chat). Las que siguen, mientras el
    chat está en pausa, también son de ella: el bot no escribe en un chat pausado (salvo los avisos de cita).
    """
    marcas: dict[str, set] = {}
    for fecha, ultimos in eventos:
        marcas.setdefault(ultimos, set()).add(fecha)
    pares = []
    for numero, mensajes in chats.items():
        propias, hasta = marcas.get(numero[-4:], set()), None
        for i, m in enumerate(mensajes):
            if m["rol"] != "assistant":
                continue
            texto = m["texto"] or ""
            if m["fecha"] in propias or (hasta and m["fecha"] <= hasta and not any(x in texto for x in _DEL_BOT)):
                hasta = m["fecha"] + pausa
                antes = mensajes[:i]
                pares.append({"numero": numero, "fecha": m["fecha"], "r": texto,
                              "p": next((x["texto"] for x in reversed(antes) if x["rol"] == "user"), ""),
                              "b": next((x["texto"] for x in reversed(antes) if x["rol"] == "assistant"), "")})
            elif not any(x in texto for x in _DEL_BOT):
                hasta = None  # respondió el bot: la pausa ya había terminado
    return sorted(pares, key=lambda x: x["fecha"])


def leer_quitar(texto: str, lista: list[dict]) -> list[str]:
    """Los textos de las reglas viejas que Claude dice que quedaron reemplazadas (por número de la lista que vio)."""
    m = re.search(r"\{.*\}", texto or "", re.S)
    try:
        numeros = (json.loads(m.group(0)).get("quitar") or []) if m else []
    except (ValueError, AttributeError):
        return []
    salida = []
    for n in numeros if isinstance(numeros, list) else []:
        if isinstance(n, int) and 1 <= n <= len(lista) and lista[n - 1]["texto"] not in salida:
            salida.append(lista[n - 1]["texto"])
    return salida[:MAX_QUITAR]


def sumar(datos: dict, nuevos: list[str], ahora, quitar: list[str] = ()) -> int:
    """Suma lo nuevo (sin repetir). Lo viejo solo sale si una regla nueva lo reemplaza (`quitar`, por texto)."""
    if nuevos and quitar:
        fuera = {q.casefold() for q in quitar}
        datos["datos"] = [d for d in datos["datos"] if d["texto"].casefold() not in fuera]
    vistos = {d["texto"].casefold() for d in datos["datos"]}
    sumados = 0
    for x in nuevos:
        if x.casefold() not in vistos:
            datos["datos"].append({"texto": x, "fecha": ahora.isoformat()})
            vistos.add(x.casefold())
            sumados += 1
    if MAX_DATOS:
        datos["datos"] = datos["datos"][-MAX_DATOS:]
    return sumados


def seccion_manual(empresa: dict) -> str:
    datos = config_de(empresa)["datos"]
    if not datos:
        return ""
    dueno = empresa.get("dueno_nombre") or "la persona a cargo"
    lineas = "\n".join(f"- {d['texto']}" for d in datos)
    return (f"\n# Lo que aprendiste de las respuestas de {dueno}\n"
            f"Son datos, correcciones a errores del bot y la forma de hablar de {dueno}, sacados de sus respuestas a otros clientes. "
            f"Síguelos e imita su forma de hablar. Si algo contradice la información del negocio de arriba, vale lo de arriba.\n"
            f"{lineas}\n")
