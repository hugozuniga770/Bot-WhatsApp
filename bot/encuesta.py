"""v3.27: la encuesta después de la cita (pedido de Hugo del 27/12/2026: «que mi madre no tenga que tocar nada»).

Una hora después de la cita el aviso «despues» pregunta si pudo asistir. Con lo que responde el paciente, sin Claude:

1. «asistio»: si fue, la cita queda «Atendida» sola; si no, «No asistió», y se le pregunta qué pasó.
2. «nota»: del 1 al 5.
3. «como»: cómo se siente y si notó mejoría o alguna molestia.
4. «proxima»: gracias, el enlace de Google (si está cargado) y la invitación a la próxima sesión.

Todo queda en el historial del paciente (tabla «seguimientos»). Una nota de 3 o menos, o una molestia, le avisa a la dueña.
El enlace de Google va a todos los que terminan la encuesta: Google prohíbe pedir reseñas solo a los contentos
(support.google.com/contributionpolicy/answer/7400114, consultada el 27/12/2026).

Este módulo solo decide: no manda mensajes ni guarda nada. Eso lo hace servicios.py.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import timedelta
from urllib.parse import urlsplit

from . import avisos, reglas

ABIERTOS = ("asistio", "nota", "como", "motivo", "proxima")
VIGENCIA = timedelta(days=3)  # después, lo que escriba ya no se toma como respuesta a la encuesta
NOTA_BAJA = 3
LARGO_TEXTO = 600
NUEVA = {"paso": "asistio", "asistio": None, "nota": None, "comentario": "", "motivo": "", "alerta": False, "preguntado": None}
SIN_CERRAR = ("confirmada", "por_confirmar")  # las citas que la encuesta puede dar por atendidas o no asistidas

TEXTOS = {
    "nota": "¡Qué bueno, {nombre}! Del 1 al 5, ¿cómo te fue en tu sesión? (5 es excelente)",
    "nota_molestia": "Gracias por contarme, {nombre}. Le aviso ahora a {doctora}. Y del 1 al 5, ¿cómo te fue en tu sesión?",
    "como": "Gracias, {nombre}. ¿Y cómo te sientes ahora? ¿Notaste alguna mejoría o alguna molestia?",
    "como_baja": "Gracias por decírmelo, {nombre}. Le aviso a {doctora}. ¿Qué pasó? Cuéntame con confianza.",
    "motivo": "Gracias por avisarme, {nombre}. ¿Qué pasó? Si quieres, dime qué día te queda bien y buscamos otro horario.",
    "fin": "Gracias por contarme, {nombre} 😊 Se lo paso a {doctora} para tu próxima sesión.",
    "fin_alerta": "Gracias por contarme, {nombre}. Le aviso ahora a {doctora} para que te llame. Si es fuerte o empeora, "
                  "llámala ya a este mismo número.",
    "fin_baja": "Gracias por contarme, {nombre}. Le aviso ahora a {doctora} para que te llame.",
    "google": "Tu opinión ayuda a otras personas. Si quieres, déjala aquí: {google}",
    "proxima": "Si quieres dejar anotada la siguiente, dime qué día te queda bien.",
    "anotada": "Listo, {nombre}. Le paso a {doctora} que prefieres «{texto}» y te confirma por aquí.",
    "cerrado": "Ese día no se atiende, {nombre}. ¿Qué otro día te queda bien?",
    "otro_dia": "Entiendo, {nombre}, no te preocupes. ¿Qué día te queda bien para tu nueva cita?",
    "pasado": "Entiendo, {nombre}. Le paso tu mensaje a {doctora} para que te busque otro horario.",
}

_NUMEROS = {"uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5}
_NOTA = re.compile(r"^(?:(?:le|te|la|lo|un|una|de|doy|pongo|nota|mi|es|seria|con|califico|puntaje|creo|que|yo) )*"
                   r"([1-5]|uno|dos|tres|cuatro|cinco)\b(?! (?:dias?|semanas?|mes(?:es)?|veces|horas?|anos?|hijos?|sesion(?:es)?))")
_MOLESTIA = (r"(?:dolor\w*|duel\w+|doli\w*|sangr\w*|fiebre|infec\w*|hinch\w*|inflam\w*|ardor|arde\w*|alergi\w*|reaccion\w*|mare\w+|"
             r"molest\w+|moret\w*|quem\w+|mal|peor)")
_SE_FUE = r"(?:desaparecio|disminuyo|bajo|paso|quito|se (?:me )?fue|calmo|mejoro)"
_SIN_MOLESTIA = re.compile(r"\b(?:ya no|no|sin|menos|casi no|nada de|ningun|ninguna|" + _SE_FUE + r")"
                           rf"(?: (?:me|tengo|hay|he|siento|senti|tuve|mas|tenido|ningun|ninguna|nada|de|el|la|mucho))* {_MOLESTIA}\b"
                           rf"|\b{_MOLESTIA}(?: (?:ya|se|me|casi|mucho|que|tenia))* {_SE_FUE}\b")
_NO_BIEN = re.compile(r"\bno (?:me )?(?:siento|senti|estoy|quede)(?: muy| nada| tan)? (?:bien|mejor)\b|\bempeor\w+\b|\bno (?:me|nos) atend\w+\b")
# Solo cuando de verdad dice que faltó: «no me duele nada» habla de cómo está, no de la cita
_NO_FUE = re.compile(r"\bno (?:fui(?! al bano)|asisti|llegue|alcance|pude)\b"
                     r"|\bno (?:me fue posible|me dio (?:el )?tiempo|me alcanzo|me dejaron|me presente|me acorde|logre (?:ir|llegar|asistir))\b"
                     r"|\bno tuve (?:tiempo|como|quien|plata|dinero|permiso|movilidad|transporte|chance|forma)\b"
                     r"|^no(?:$| (?:gracias|doctora|doc|dra|lastimosamente|lamentablemente|porque|voy)\b)")


def leer_asistio(texto: str) -> bool | None:
    """True si dice que fue, False si dice que no, None si no se entiende."""
    plano = re.sub(r"\bno pude (?:responder|contestar|escribir|dormir|descansar|caminar|mover|sentar|levantar|comer|orinar|hacer)\w*", " ", reglas._plano(texto)).strip()  # eso no es faltar
    clave = avisos.leer_respuesta(plano, {"asistio", "no_asistio"})
    if clave:
        return clave == "asistio"
    if _NO_FUE.search(plano) or re.match(r"\s*no\s*[,.;]", texto.lower()):  # «No, me enfermé»
        return False
    if re.match(r"(?:s+i+|sip|claro|por supuesto|obvio)\b", plano) or re.search(r"\b(?:asisti|fui)\b", plano):
        return True
    return None


def leer_nota(texto: str) -> int | None:
    """La nota, solo si escribió un número del 1 al 5: «bien» o «regular» no se convierten en un número."""
    m = _NOTA.match(reglas._plano(texto))
    return (_NUMEROS.get(m.group(1)) or int(m.group(1))) if m else None


def _cuenta_algo(texto: str) -> bool:
    """Si además del número o del «sí» contó algo que valga la pena guardar."""
    return len(texto.split()) > 4 or hay_molestia(texto)


def hay_molestia(texto: str) -> bool:
    plano = reglas._plano(texto)
    if _NO_BIEN.search(plano):
        return True
    return bool(re.search(rf"\b{_MOLESTIA}\b", _SIN_MOLESTIA.sub(" ", plano)))


def pide_un_dia(texto: str, hoy) -> bool:
    """«el viernes a las 5», «puedo el martes»; no «el lunes tuve una reunión» ni «hoy me siento mejor»."""
    dia, hora = reglas.fecha_de_preferencia(texto, hoy)
    plano = reglas._plano(texto)
    if not (dia or hora) or (dia == hoy and not hora) or re.search(r"\b(?:tuve|tenia|estuve|estaba|fue|fui|trabaj\w+|dolio|sali|viaj\w+|siento)\b", plano):
        return False
    return len(plano.split()) <= 7 or bool(re.search(r"\b(?:puedo|podria|quiero|quisiera|para el|me queda|reagend\w+|agend\w+|mejor el)\b", plano))


def enlace_google_valido(enlace: str) -> bool:
    try:
        partes = urlsplit(enlace)
    except ValueError:
        return False
    host = partes.hostname or ""
    return partes.scheme == "https" and not partes.username and (
        host in ("g.page", "goo.gl", "maps.app.goo.gl", "share.google", "google.com") or host.endswith(".google.com"))


@dataclass
class Paso:
    """Qué hacer con una respuesta: qué guardar, qué decirle al paciente y si hay que avisarle a la dueña."""
    cambios: dict = field(default_factory=dict)
    respuesta: str = ""
    alerta: bool = False
    seguir: bool = False   # el mensaje también lo tiene que responder Claude (pregunta algo o quiere otro día)


def _sumar(antes: str, texto: str) -> str:
    return f"{antes}. {texto}".strip(". ")[:LARGO_TEXTO] if antes else texto[:LARGO_TEXTO]


def _cierre(datos: dict, molestia: bool, baja: bool, google: str) -> str:
    """El último mensaje. El enlace de Google va igual para todos, con nota alta o baja."""
    partes = [TEXTOS["fin_alerta" if molestia else "fin_baja" if baja else "fin"].format(**datos)]
    if google:
        partes.append(TEXTOS["google"].format(google=google))
    if not molestia and not baja:
        partes.append(TEXTOS["proxima"])
    return "\n\n".join(partes)


def responder(seguimiento: dict, texto: str, nombre: str, doctora: str, google: str = "") -> Paso | None:
    """El siguiente paso de la encuesta, o None si el mensaje no la responde (entonces sigue la atención normal)."""
    texto = re.sub(r"\s+", " ", texto or "").strip()
    paso, datos = seguimiento["paso"], {"nombre": nombre, "doctora": doctora}
    if not texto:
        return None
    if paso == "asistio":
        fue = leer_asistio(texto)
        if fue is None:
            if hay_molestia(texto) and not seguimiento.get("alerta"):  # no dijo si fue, pero algo le pasa: que ella lo sepa
                return Paso({"comentario": _sumar(seguimiento.get("comentario") or "", texto)}, alerta=True, seguir=True)
            return None
        largo = texto if _cuenta_algo(texto) else ""  # «Sí, y ya me siento mejor» ya cuenta algo
        if not fue:
            if largo:
                return Paso({"asistio": False, "motivo": largo[:LARGO_TEXTO], "paso": "fin"}, seguir=True)
            return Paso({"asistio": False, "paso": "motivo"}, TEXTOS["motivo"].format(**datos))
        molestia = hay_molestia(texto)
        return Paso({"asistio": True, "paso": "nota", "comentario": largo[:LARGO_TEXTO]},
                    TEXTOS["nota_molestia" if molestia else "nota"].format(**datos), alerta=molestia)
    if paso == "nota":
        nota = leer_nota(texto)
        if "?" in texto and nota is None and not hay_molestia(texto):
            return Paso({"paso": "fin"}, seguir=True)
        cambios, contado = {"nota": nota}, seguimiento.get("comentario") or ""
        if nota is None or _cuenta_algo(texto):
            cambios["comentario"] = contado = _sumar(contado, texto)
        baja = nota is not None and nota <= NOTA_BAJA
        molestia = hay_molestia(texto)
        if molestia or (contado and len(contado.split()) > 4):  # ya contó cómo se siente: no se le pregunta otra vez
            return Paso({**cambios, "paso": "proxima"}, _cierre(datos, molestia or bool(seguimiento.get("alerta")), baja, google),
                        alerta=baja or molestia)
        return Paso({**cambios, "paso": "como"}, TEXTOS["como_baja" if baja else "como"].format(**datos), alerta=baja)
    if paso == "como":
        cambios = {"comentario": _sumar(seguimiento.get("comentario") or "", texto), "paso": "proxima"}
        molestia = hay_molestia(texto)
        if "?" in texto and not molestia:
            return Paso({**cambios, "paso": "fin"}, seguir=True)
        baja = bool(seguimiento.get("nota")) and seguimiento["nota"] <= NOTA_BAJA
        return Paso(cambios, _cierre(datos, molestia, baja, google), alerta=molestia or baja)
    if paso == "motivo":
        return Paso({"motivo": texto[:LARGO_TEXTO], "paso": "fin"}, seguir=True)
    if paso == "proxima":
        if hay_molestia(texto):
            return Paso({"comentario": _sumar(seguimiento.get("comentario") or "", texto), "paso": "fin"},
                        TEXTOS["fin_alerta"].format(**datos), alerta=True)
        return Paso({"paso": "fin"}, seguir=True)
    return None


# ------------------------------------------------------------------ lo que ve la dueña
def resumen(seguimiento: dict) -> str:
    """«4 de 5: «me siento mejor»», para el WhatsApp a la dueña y el panel."""
    partes = []
    if seguimiento.get("nota"):
        partes.append(f"puso {seguimiento['nota']} de 5")
    if seguimiento.get("comentario"):
        partes.append(f"dijo «{seguimiento['comentario'][:160]}»")
    return " y ".join(partes)


def puntuacion(seguimientos: list[dict]) -> dict:
    """{«promedio», «cuantos», «por_nota»: [(5, n), …], «respondieron»}"""
    notas = [s["nota"] for s in seguimientos if s.get("nota")]
    return {"promedio": round(sum(notas) / len(notas), 1) if notas else None, "cuantos": len(notas),
            "por_nota": [(n, notas.count(n)) for n in (5, 4, 3, 2, 1)]}


# ------------------------------------------------------------------ «¿vinieron?», a la dueña
_SI = re.compile(r"\b(?:s+i+|vino|vinieron|asistio|asistieron|llego|llegaron)\b")
_NO = re.compile(r"\b(?:no|falto|faltaron|cancelo|cancelaron|tampoco|nadie|ninguno|ninguna|menos|excepto)\b")
_DUDA = re.compile(r"\bno (?:lo |la |me )?(?:se|recuerdo|acuerdo|sabria)\b|\bno estoy segur\w+\b|\bni idea\b|\b(?:quiza|quizas|tal vez)\b")
_SOLO = re.compile(r"\b(?:solo|solamente|unicamente)\b")
_TODOS = re.compile(r"\b(?:tod[oa]s|los dos|las dos|ambos|ambas|los tres|las tres)\b")


# lo que puede acompañar a un «sí» o un «no» que vale para todas: con otra palabra («Pedro no») no se supone nada
_PARA_TODAS = set("""si sii siii no ni ya ok claro bien muy gracias hijo doctora vino vinieron asistio asistieron llego llegaron falto faltaron
cancelo cancelaron tampoco tambien nadie ninguno ninguna todos todas ambos ambas los las el ella ellos ellas dos tres de a su sus cita citas
paciente pacientes hoy ayer""".split())


def _ambiguo(parte: str, nombrados: list[int], citas: list[dict]) -> bool:
    """Dice «Ana» y hay dos: hace falta el apellido."""
    primeros = {c["id"]: reglas._plano(c["paciente_nombre"]).split()[:1] for c in citas}
    dichos = [n for n in primeros.values() if n and n[0] in parte.split()]
    return any(n not in [primeros[i] for i in nombrados] for n in dichos)


def _nombra(parte: str, cita: dict, citas: list[dict]) -> bool:
    """Si esa parte del mensaje nombra a este paciente. Con dos «Ana», hace falta el apellido."""
    nombre = reglas._plano(cita["paciente_nombre"]).split()
    if not nombre:
        return False
    palabras = set(parte.split())
    if nombre[0] not in palabras:
        return False
    iguales = [c for c in citas if reglas._plano(c["paciente_nombre"]).split()[:1] == nombre[:1]]
    return len(iguales) == 1 or bool(set(nombre[1:]) & palabras)


def duda(texto: str) -> bool:
    """«no sé», «no recuerdo»: no es un «no»."""
    return bool(_DUDA.search(reglas._plano(texto)))


def leer_vinieron(texto: str, citas: list[dict]) -> dict[int, bool] | None:
    """Lo que respondió la dueña a «¿vinieron?»: {id de la cita: vino}. None si no se entiende.

    «sí» o «todos» valen para todas; «Luis no» deja a Luis como que faltó y al resto como que vino; «solo Ana», al revés.
    {} si no queda claro quién faltó («no todos», «Ana no» con dos Ana, un nombre que no está): hay que preguntárselo."""
    plano = re.sub(r"\s+", " ", " , ".join(reglas._plano(p) for p in re.split(r"[,.;\n]", texto or "") if reglas._plano(p)))
    if not plano or len(plano.split()) > 30:
        return None
    partes = [p.strip() for p in re.split(r",|\by\b|\bpero\b|\bni\b", plano) if p.strip()]
    dicho, sin_valor, solo, dudosos = {}, [], False, []
    for parte in partes:
        nombrados = [c["id"] for c in citas if _nombra(parte, c, citas)]
        if _ambiguo(parte, nombrados, citas):
            return {}
        if _DUDA.search(parte):  # «Ana sí, Luis no sé»: a Luis no se lo marca
            dudosos, sin_valor = dudosos + sin_valor + nombrados, []
            continue
        valor = False if _NO.search(parte) else True if _SI.search(parte) else None
        if nombrados and valor is not False and _SOLO.search(parte):
            valor = solo = True
        if nombrados and valor is None:
            sin_valor += nombrados  # «Ana y Luis no»: vale lo que diga el siguiente
        elif nombrados:
            dicho.update({i: valor for i in sin_valor + nombrados})
            sin_valor = []
    if sin_valor:
        return None
    if dicho:
        if solo or not any(dicho.values()) or _TODOS.search(plano):
            resto = not solo and not re.search(r"\b(?:nadie|ninguno|ninguna)\b", plano)
            dicho = {**{c["id"]: resto for c in citas if c["id"] not in dudosos}, **dicho}
        return dicho
    if len(plano.split()) > 6 or _DUDA.search(plano):
        return None
    if _NO.search(plano) and re.search(r"\bs+i+\b", plano):
        return None
    if set(plano.replace(",", " ").split()) - _PARA_TODAS and len(citas) > 1:
        return {} if len(partes) == 1 and len(plano.split()) <= 3 and (_NO.search(plano) or _SI.search(plano)) else None
    if _NO.search(plano) and _TODOS.search(plano) and len(citas) > 1:
        return {}
    if _NO.search(plano):
        return {c["id"]: False for c in citas}
    if _SI.search(plano) or _TODOS.search(plano):
        return {c["id"]: True for c in citas}
    return None


def texto_vinieron(citas: list[dict], zona: str, ahora=None) -> str:
    def cuando(c: dict) -> str:
        ayer = ahora and reglas.dia_local(c["inicio"], zona) < reglas.dia_local(ahora, zona)
        return f"{'ayer ' if ayer else ''}{avisos._local(c['inicio'], zona):%H:%M}"

    if len(citas) == 1:
        c = citas[0]
        return f"¿Vino {c['paciente_nombre']} a su cita ({cuando(c)})? Respóndeme «sí» o «no»."
    lista = "\n".join(f"• {cuando(c)} {c['paciente_nombre']}" for c in citas)
    ejemplo = citas[-1]["paciente_nombre"].split()[0]
    return f"Estos pacientes no me contestaron:\n{lista}\n¿Vinieron? Respóndeme «sí», «ninguno» o, por ejemplo, «{ejemplo} no»."
