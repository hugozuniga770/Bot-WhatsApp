"""v3.16: avisos de cita por WhatsApp (pedido de la doctora del 10/12/2026).

- **Confirmación** cuando la cita queda confirmada: sede, día, hora, cómo llegar y el mapa.
- **Recordatorio del día** (09:00, o la víspera a las 19:00 si la cita es temprano) con «Sí, asistiré» /
  «Necesito reprogramar».
- **Una hora antes**: «¿ya estás en camino?», con las indicaciones de llegada.
- **Después** (2 horas tras la cita, si sigue «confirmada»): «¿pudiste asistir?» con «Sí asistí» /
  «No pude asistir» / «Necesito ayuda».
- **No asistió / cancelada** (cuando la doctora la marca así): qué pasó y si quiere reagendar.

Reglas: un aviso de cada tipo por cita (si la cita se mueve, los avisos se rehacen para la hora nueva);
nada a quien pidió no recibir recordatorios; nunca se nombra el motivo de la consulta. Dentro de las 24
horas desde el último mensaje del paciente va como mensaje normal; fuera, con la plantilla aprobada
por Meta (si están activas) o no va (queda anotado por qué).
"""
from __future__ import annotations

import re
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from . import reglas

CONFIG_POR_DEFECTO = {
    "activo": False,           # el motor no manda nada hasta activarlo en el panel
    "plantillas": False,       # fuera de las 24 h: usar plantillas de Meta (tienen costo)
    "hora_dia": "09:00",       # recordatorio del mismo día
    "temprano_hasta": "11:00",  # citas antes de esta hora: el recordatorio va la víspera
    "hora_vispera": "19:00",
    "horas_despues": 2,        # seguimiento de asistencia, horas después de terminar la cita
    "doctora": "",             # «la Dra. Giovanna Daza» (si no, el nombre de la dueña)
    "telefono": "",            # v3.18: al que llamar si tiene un problema (va en el aviso de 1 hora antes)
    "copias": "",              # v3.19: otras personas que reciben los avisos de pacientes: «Nombre | número | a quién llamar»
}
VENTANA = timedelta(hours=23, minutes=30)  # margen antes de las 24 h de Meta
DIAS_ENCUESTA = 7  # v3.41: si vino hace más, ya no se le pregunta cómo le fue
HORARIO_AMABLE = (time(7, 30), time(21, 30))  # avisos que no dependen de la hora de la cita
TIPOS = ("confirmacion", "dia", "hora", "despues", "no_asistio", "cancelada")

# ------------------------------------------------------------------ plantillas (una sola fuente de texto)
# {{n}} son los parámetros; {doctora} se fija al crear la plantilla. El mismo texto se usa como mensaje
# normal dentro de las 24 horas.
PLANTILLAS = {
    "confirmacion": {
        "nombre": "cita_confirmada",
        "cuerpo": "Hola, {{1}}. Tu cita con {doctora} quedó agendada para el {{2}} a las {{3}}, en {{4}}. {{5}} "
                  "Ubicación: {{6}} Si necesitas cambiarla, responde a este mensaje. Si no quieres recibir "
                  "recordatorios, responde «sin recordatorios».",
        "botones": [],
        "ejemplo": ["Ana", "miércoles 9 de diciembre", "18:30", "Top Center", "Sube al piso 13, oficina B.",
                    "https://maps.app.goo.gl/ejemplo"],
    },
    "dia": {
        "nombre": "recordatorio_cita",
        "cuerpo": "Hola, {{1}}. Te recordamos tu cita {{2}} a las {{3}} con {doctora}, en {{4}}. {{5}} "
                  "Ubicación: {{6}} ¿Podrás asistir?",
        "botones": ["Sí, asistiré", "Necesito reprogramar"],
        "ejemplo": ["Ana", "de hoy", "18:30", "Top Center", "Sube al piso 13, oficina B.", "https://maps.app.goo.gl/ejemplo"],
    },
    "hora": {
        # v3.18: con «llama a la doctora». Mientras Meta no la apruebe se usa la anterior (mismos parámetros)
        "nombre": "cita_una_hora_llamar",
        "antes": "cita_en_una_hora",
        "cuerpo": "Hola, {{1}}. Tu cita con {doctora} es dentro de una hora, a las {{2}}, en {{3}}. {{4}} "
                  "Ubicación: {{5}} ¿Ya estás en camino? Si tienes algún problema, llama a la doctora por "
                  "favor{telefono}. ¡Te esperamos!",
        "botones": [],
        "ejemplo": ["Ana", "18:30", "Top Center", "Sube al piso 13, oficina B.", "https://maps.app.goo.gl/ejemplo"],
    },
    "despues": {
        "nombre": "seguimiento_cita",
        "cuerpo": "Hola, {{1}}. Queríamos saber si pudiste asistir a tu cita del {{2}} con {doctora}.",
        "botones": ["Sí asistí", "No pude asistir", "Necesito ayuda"],
        "ejemplo": ["Ana", "miércoles 9 de diciembre"],
    },
    "no_asistio": {
        "nombre": "cita_no_asistio",
        "cuerpo": "Hola, {{1}}. Vimos que no pudiste venir a tu cita del {{2}} con {doctora}. ¿Pasó algo? "
                  "Si quieres, te ayudamos a buscar otro día.",
        "botones": ["Quiero reagendar", "No, gracias"],
        "ejemplo": ["Ana", "miércoles 9 de diciembre"],
    },
    "cancelada": {
        "nombre": "cita_cancelada",
        "cuerpo": "Hola, {{1}}. Tu cita del {{2}} con {doctora} quedó cancelada. ¿Pasó algo? "
                  "Si quieres, te ayudamos a buscar otro día.",
        "botones": ["Quiero reagendar", "No, gracias"],
        "ejemplo": ["Ana", "miércoles 9 de diciembre"],
    },
    # v3.29: ya le toca la siguiente sesión, según lo que dijo la doctora después de la cita anterior
    "sesion": {
        "nombre": "toca_tu_sesion",
        "cuerpo": "Hola, {{1}}. Ya te toca tu próxima sesión con {doctora}, en {{2}}. ¿Qué día y hora te quedan bien? "
                  "Si no quieres recibir recordatorios, responde «sin recordatorios».",
        "botones": [],
        "ejemplo": ["Ana", "Top Center"],
    },
    # v3.19: la copia de un aviso de paciente para el equipo, cuando no escribió al negocio en 24 horas
    "equipo": {
        "nombre": "aviso_para_equipo",
        "cuerpo": "Hola, {{1}}. Hay un aviso de un paciente: {{2}} Llámale a {{3}} y avísale para no perder al paciente.",
        "botones": [],
        "ejemplo": ["Jorge", "Pedido de cita en WhatsApp: Ana (+591 70000000). Prefiere: viernes 18:30.", "Giovanna"],
    },
    # v3.26: recordatorios para la dueña (paciente que espera, citas de mañana), fuera de las 24 horas
    "duena": {
        "nombre": "recordatorio_agenda",
        "cuerpo": "Hola, {{1}}. Tienes un recordatorio de tu agenda: {{2}} Puedes ver el detalle en tu panel de citas.",
        "botones": [],
        "ejemplo": ["Giovanna", "Mañana tienes 3 citas. Falta confirmar: Ana a las 18:30."],
    },
    # v3.50.1: a quien quedó sin respuesta y ya pasaron las 24 horas (lo manda el admin desde el panel)
    "pendiente": {
        "nombre": "consulta_pendiente",
        "cuerpo": "Hola, {{1}}. Perdón por la demora: el mensaje que le escribiste a {doctora} quedó sin respuesta. "
                  "Si todavía necesitas ayuda, responde aquí y seguimos con tu consulta.",
        "botones": [],
        "ejemplo": ["Ana"],
    },
    # v3.51: lo que la dueña le pide al bot que le diga a un paciente que no escribió en 24 horas
    "mensaje": {
        "nombre": "mensaje_del_consultorio",
        "cuerpo": "Hola, {{1}}. Te escribimos de parte de {doctora}: {{2}} Puedes responder a este mensaje y te ayudamos por aquí.",
        "botones": [],
        "ejemplo": ["Ana", "¿qué se te ofrece? Queremos ayudarte con tu consulta."],
    },
    # v3.21: aviso técnico para Hugo (por ejemplo, la base de Neon por agotar sus horas gratis)
    "tecnico": {
        "nombre": "aviso_tecnico_bot",
        "cuerpo": "Hola, {{1}}. Tienes un aviso técnico del sistema de atención por WhatsApp: {{2}} "
                  "Revísalo cuando puedas, por favor.",
        "botones": [],
        "ejemplo": ["Hugo", "la base de datos del bot ya usó 95 de sus 100 horas gratis de este mes."],
    },
}

# ------------------------------------------------------------------ respuestas del paciente
RESPUESTAS = {
    "asistira": "¡Perfecto, {nombre}! Te esperamos. 😊",
    "reprogramar": "Claro, {nombre}. ¿Qué día y horario te vendrían mejor? La doctora te confirma el nuevo horario.",
    "asistio": "¡Gracias por confirmarlo, {nombre}! ¿Cómo te fue en la consulta? Si necesitas ayuda con tu próxima "
               "cita, aquí estamos para orientarte.",
    "no_asistio": "Gracias por avisarnos, {nombre}. No te preocupes. ¿Qué pasó? Podemos ayudarte a buscar otro "
                  "horario: ¿qué día te vendría mejor?",
    "ayuda": "Claro, {nombre}. Le aviso a la doctora para que te escriba. Si en unos minutos no te escribe, llámala.",
    "no_gracias": "Entendido, {nombre}. Cuando quieras volver a agendar, escríbenos. 😊",
    "baja": "Listo, {nombre}. No te enviaremos más recordatorios. Si necesitas algo, escríbenos.",
}

_FRASES = [
    ("baja", r"\b(sin recordatorios|no (me )?(mande[ns]?|envie[ns]?|escriba[ns]?)( mas)? recordatorios|ya no (quiero|deseo) "
             r"recordatorios|no quiero (mas )?recordatorios|stop|baja de recordatorios)\b"),
    ("ayuda", r"\b(necesito ayuda|ayuda)\b"),
    ("reprogramar", r"\b(necesito reprogramar|reprogramar|reagendar|quiero reagendar|cambiar (mi |la )?(cita|hora|fecha)|"
                    r"otro dia|no (voy a )?pod(re|ria) (ir|asistir))\b"),
    ("no_gracias", r"^(no gracias|no, gracias|no por ahora|no)$"),
    ("no_asistio", r"\b(no pude (asistir|ir|venir|llegar)|no fui|no asisti|no llegue|no pude)\b"),
    ("asistio", r"\b(si asisti|si fui|ya fui|asisti|fui a la cita|si pude)\b"),
    ("asistira", r"\b(si,? asistire|asistire|si voy|ahi estare|alla estare|confirmo|si,? ire|ire|estoy en camino|"
                 r"ya voy|en camino|voy saliendo)\b"),
]


def config(empresa: dict) -> dict:
    cfg = {**CONFIG_POR_DEFECTO, **(empresa.get("avisos") or {})}
    if not cfg["doctora"]:
        cfg["doctora"] = empresa.get("dueno_nombre") or "la doctora"
    recordatorios = empresa.get("recordatorios") or {}
    if recordatorios.get("activo") and recordatorios.get("automatico"):
        # v3.27: se pregunta la víspera a todos, así en la mañana la dueña ya sabe a quién llamar; y la encuesta, a la hora
        cfg.update(temprano_hasta="23:59", horas_despues=1)
    return cfg


def leer_respuesta(texto: str, esperando: set[str]) -> str | None:
    """«Sí asistí», «no pude ir», «sin recordatorios»… -> la clave de RESPUESTAS que corresponde.

    Solo se leen respuestas cortas (hasta 8 palabras) y de las que ese aviso espera; lo demás lo
    contesta Claude con el aviso en el historial.
    """
    plano = reglas._plano(texto)
    if not plano or len(plano.split()) > 8:
        return None
    for clave, patron in _FRASES:
        if (clave == "baja" or clave in esperando) and re.search(patron, plano):
            return clave
    return None


ESPERA = {"dia": {"asistira", "reprogramar"}, "hora": {"asistira", "reprogramar"},
          "despues": {"asistio", "no_asistio", "ayuda", "reprogramar"},
          "no_asistio": {"reprogramar", "no_gracias"}, "cancelada": {"reprogramar", "no_gracias"}}


# ------------------------------------------------------------------ sedes: cómo llegar
def leer_sedes(texto: str) -> list[dict]:
    """Una sede por línea: «Nombre | otros nombres, separados, por comas | dirección | cómo llegar | mapa | aviso».

    v3.49: el aviso es opcional y va siempre que se manda esa sede (por ejemplo, que el local de al lado no es del negocio)."""
    sedes = []
    for linea in (texto or "").splitlines():
        partes = [p.strip() for p in linea.split("|")]
        if not partes[0] or partes[0].startswith("#"):
            continue
        partes += [""] * (6 - len(partes))
        alias = [a.strip() for a in partes[1].split(",") if a.strip()]
        sedes.append({"nombre": partes[0], "alias": alias, "direccion": partes[2], "indicaciones": partes[3],
                      "mapa": partes[4], "aviso": partes[5]})
    return sedes


def sede_de(empresa: dict, sede: str) -> dict | None:
    """La sede de la cita en la lista del panel (por nombre u otro nombre, sin importar mayúsculas)."""
    texto = (sede or "").casefold()
    if not texto:
        return None
    for s in leer_sedes(empresa.get("sedes_info", "")):
        nombres = [s["nombre"], *s["alias"]]
        if any(n.casefold() in texto or texto in n.casefold() for n in nombres if n):
            return s
    return None


def con_mapa(empresa: dict) -> list[dict]:
    """Las sedes que tienen enlace de Maps cargado."""
    return [s for s in leer_sedes(empresa.get("sedes_info", "")) if s["mapa"].startswith("https://")]


def texto_ubicacion(sede: dict) -> str:
    return "\n".join(x for x in (f"📍 {sede['nombre']}", sede["direccion"] if sede["direccion"] != sede["nombre"] else "",
                                 sede["indicaciones"], sede["aviso"], sede["mapa"]) if x)


_PIDE_UBICACION = re.compile(r"\bubicacion(?:es)?\b|\bdirecci?on(?:es)?\b|\bdonde (?:es|esta|estan|queda|quedan|atiende|atienden|se encuentra|se encuentran|se ubica|se ubican|los encuentro|es el consultorio)\b"
                             r"|\bcomo (?:llego|llegar|se llega)\b|\bgoogle maps\b|\bmapa\b|\ben que (?:zona|parte|lugar|calle)\b")


def pide_ubicacion(texto: str) -> bool:
    return bool(_PIDE_UBICACION.search(reglas._plano(texto)))


# ------------------------------------------------------------------ cuándo toca cada aviso
def _local(momento: datetime, zona: str) -> datetime:
    return momento.astimezone(ZoneInfo(zona))


def _hhmm(texto: str, por_defecto: str) -> time:
    try:
        h, m = (texto or por_defecto).split(":")
        return time(int(h), int(m))
    except ValueError:
        h, m = por_defecto.split(":")
        return time(int(h), int(m))


def momento_dia(cita: dict, cfg: dict, zona: str) -> tuple[datetime, bool]:
    """Cuándo va el recordatorio del día y si es la víspera («mañana») o el mismo día («hoy»)."""
    inicio = _local(cita["inicio"], zona)
    if inicio.time() < _hhmm(cfg["temprano_hasta"], "11:00"):
        vispera = inicio.date() - timedelta(days=1)
        return datetime.combine(vispera, _hhmm(cfg["hora_vispera"], "19:00"), inicio.tzinfo), True
    return datetime.combine(inicio.date(), _hhmm(cfg["hora_dia"], "09:00"), inicio.tzinfo), False


def estado_avisos(cita: dict) -> dict:
    """Los avisos de la cita, vacíos si la cita se movió de hora desde que se mandaron."""
    avisos = cita.get("avisos") or {}
    propio = {"hora_del_paciente": bool(avisos.get("hora_del_paciente"))}  # v3.17: se conserva aunque se mueva
    if avisos.get("con"):
        propio["con"] = avisos["con"]  # v3.32: el teléfono de quien la trae
    if avisos.get("dia_inventado"):
        propio["dia_inventado"] = avisos["dia_inventado"]  # v3.43: el paciente no dijo qué día y lo puso el bot
    if avisos.get("encuesta"):
        propio["encuesta"] = True  # v3.41: la dueña dijo que vino y falta mandarle la encuesta
    if avisos.get("pago"):
        propio["pago"] = avisos["pago"]  # v3.39: «esperando» el comprobante o por «revisar»
    if avisos.get("para") != cita["inicio"].isoformat():
        return {"para": cita["inicio"].isoformat(), "enviados": {}, "respuesta": "", **propio}
    return {"para": avisos["para"], "enviados": dict(avisos.get("enviados") or {}), "respuesta": avisos.get("respuesta", ""),
            **({"consejo": True} if avisos.get("consejo") else {}), **propio}


def cuenta_como_confirmada(cita: dict) -> bool:
    """v3.17 (pedido de Hugo, 10/12): una «Por confirmar» cuyo día y hora pidió el paciente, dentro del horario,
    recibe los avisos como si estuviera confirmada. Las que tienen una hora puesta por el bot, no."""
    return cita["estado"] == "confirmada" or (
        cita["estado"] == "por_confirmar" and bool((cita.get("avisos") or {}).get("hora_del_paciente")))


def _enviado_hace_menos(marca: str | None, ahora: datetime, plazo: timedelta) -> bool:
    try:
        return bool(marca) and ahora - datetime.fromisoformat(marca) < plazo
    except ValueError:
        return False  # «omitido: …» o «error: …»


def en_horario_amable(ahora: datetime, zona: str) -> bool:
    desde, hasta = HORARIO_AMABLE
    return desde <= _local(ahora, zona).time() <= hasta


def que_toca(cita: dict, cfg: dict, ahora: datetime, zona: str) -> list[str]:
    """Los avisos que corresponde mandar ahora a esta cita (puede ser ninguno)."""
    enviados = estado_avisos(cita)["enviados"]
    hecho = lambda t: t in enviados  # noqa: E731
    reciente = (ahora - (cita.get("actualizada") or cita["inicio"])) <= timedelta(days=2)
    amable = en_horario_amable(ahora, zona)
    toca = []
    if cuenta_como_confirmada(cita):
        falta = cita["inicio"] - ahora
        if not hecho("confirmacion") and reciente and falta > timedelta(minutes=75) and amable:
            toca.append("confirmacion")
        cuando, _ = momento_dia(cita, cfg, zona)
        # Si la confirmación salió hace menos de 6 horas, ya sabe de su cita: no hace falta el del día
        # (y si la confirmación va en esta misma vuelta, tampoco: serían dos mensajes seguidos)
        if not hecho("dia") and cuando <= ahora and falta > timedelta(minutes=75) \
                and "confirmacion" not in toca \
                and not _enviado_hace_menos(enviados.get("confirmacion"), ahora, timedelta(hours=6)):
            toca.append("dia")
        if not hecho("hora") and timedelta(minutes=20) <= falta <= timedelta(minutes=60):
            toca.append("hora")
        despues = cita["fin"] + timedelta(hours=float(cfg["horas_despues"] or 2))
        if not hecho("despues") and despues <= ahora <= despues + timedelta(hours=14) and amable:
            toca.append("despues")
    elif cita["estado"] == "atendida":  # v3.41: solo si la dueña tocó «Ya vino»
        if (cita.get("avisos") or {}).get("encuesta") and not hecho("despues") and amable \
                and timedelta(hours=1) <= ahora - cita["inicio"] <= timedelta(days=DIAS_ENCUESTA):
            toca.append("despues")
    elif cita["estado"] == "no_asistio":
        if not hecho("no_asistio") and not hecho("despues") and reciente and amable:
            toca.append("no_asistio")
    elif cita["estado"] == "cancelada":
        if not hecho("cancelada") and reciente and cita["inicio"] > ahora - timedelta(hours=1) and amable:
            toca.append("cancelada")
    return toca


# ------------------------------------------------------------------ textos
def primer_nombre(nombre: str) -> str:
    n = (nombre or "").strip().split()
    if not n or n[0].casefold() in ("paciente", "cliente"):
        return "qué tal"
    return n[0][:1].upper() + n[0][1:]


def parametros(tipo: str, cita: dict, empresa: dict, zona: str, ahora: datetime | None = None) -> list[str]:
    """Los valores de {{1}}, {{2}}… para la plantilla (y para el mensaje normal)."""
    from . import reservas

    cfg = config(empresa)
    nombre = primer_nombre(cita.get("paciente_nombre", ""))
    dia = reservas.texto_dia(cita["inicio"], zona)
    hora = f"{_local(cita['inicio'], zona):%H:%M}"
    sede_info = sede_de(empresa, cita.get("sede", ""))
    sede = (sede_info or {}).get("nombre") or cita.get("sede") or "el consultorio"
    if sede_info and sede_info.get("direccion"):
        sede = f"{sede} ({sede_info['direccion']})"
    llegar = (sede_info or {}).get("indicaciones") or "La doctora te espera."
    if sede_info and sede_info["aviso"]:
        llegar = f"{llegar} {sede_info['aviso']}"
    mapa = (sede_info or {}).get("mapa") or "pídela respondiendo a este mensaje."
    if tipo == "confirmacion":
        return [nombre, dia, hora, sede, llegar, mapa]
    if tipo == "dia":
        _, vispera = momento_dia(cita, cfg, zona)
        if ahora:  # la cita se anotó tarde y el aviso de la víspera sale el mismo día: es «de hoy»
            vispera = reglas.dia_local(ahora, zona) < reglas.dia_local(cita["inicio"], zona)
        return [nombre, "de mañana" if vispera else "de hoy", hora, sede, llegar, mapa]
    if tipo == "hora":
        return [nombre, hora, sede, llegar, mapa]
    if tipo == "sesion":
        return [nombre, sede]
    return [nombre, dia]


def cuerpo_fijo(tipo: str, cfg: dict) -> str:
    """El texto de la plantilla con lo que se fija al crearla (la doctora y el teléfono)."""
    telefono = re.sub(r"[^\d+ ]", "", str(cfg.get("telefono") or "")).strip()
    return PLANTILLAS[tipo]["cuerpo"].replace("{doctora}", cfg["doctora"]) \
        .replace("{telefono}", f" al {telefono}" if telefono else "")


def nombres_de_plantillas() -> list[str]:
    """Todas las plantillas que se miran en Meta: las actuales y las anteriores que siguen sirviendo."""
    return [n for p in PLANTILLAS.values() for n in (p["nombre"], p.get("antes")) if n]


def estados_propios(estados: dict) -> dict:
    """De todas las plantillas de la cuenta, las de los avisos (las anteriores solo si existen)."""
    actuales = {p["nombre"] for p in PLANTILLAS.values()}
    return {n: estados.get(n, "FALTA") for n in nombres_de_plantillas() if n in actuales or n in estados}


def plantilla_aprobada(tipo: str, estados: dict) -> str | None:
    """El nombre de la plantilla aprobada para este aviso: la actual o, mientras tanto, la anterior."""
    p = PLANTILLAS[tipo]
    for nombre in (p["nombre"], p.get("antes")):
        if nombre and (estados or {}).get(nombre) == "APPROVED":
            return nombre
    return None


def _llamar_por_defecto(cfg: dict) -> str:
    """«la Dra. Giovanna Daza» -> «Giovanna»."""
    palabras = [p for p in (cfg.get("doctora") or "").split() if p.lower().strip(".") not in ("la", "el", "dra", "dr", "doctora", "doctor", "lic")]
    return palabras[0] if palabras else "la doctora"


def copias(empresa: dict) -> list[dict]:
    """v3.19: quién más recibe los avisos de pacientes. Una persona por línea: «Nombre | número | a quién llamar»."""
    cfg = config(empresa)
    gente = []
    for linea in str(cfg.get("copias") or "").splitlines():
        partes = [p.strip() for p in linea.split("|")]
        numero = reglas.normalizar_numero(partes[1]) if len(partes) > 1 else ""
        if not partes[0] or not 8 <= len(numero) <= 15:
            continue
        gente.append({"nombre": partes[0].split()[0], "numero": numero,
                      "llamar": (partes[2] if len(partes) > 2 and partes[2] else _llamar_por_defecto(cfg))})
    return gente


def texto_para_copia(copia: dict, aviso: str) -> str:
    return f"{copia['nombre']}, {aviso.strip()} 👉 Llámale a {copia['llamar']} y avísale para no perder al paciente."


def mensaje_para_confirmar(cita: dict, empresa: dict, zona: str) -> str:
    """v3.18: el mensaje que la doctora manda ella misma desde la agenda (botón «Escribirle»)."""
    from . import reservas

    cfg = config(empresa)
    nombre = primer_nombre(cita.get("paciente_nombre", ""))
    saludo = f"Hola, {nombre}." if nombre != "qué tal" else "Hola, ¿qué tal?"
    quien = cfg["doctora"]  # «la Dra. Giovanna Daza» -> «Soy la Dra. Giovanna Daza»
    sede = (sede_de(empresa, cita.get("sede", "")) or {}).get("nombre") or cita.get("sede") or ""
    return (f"{saludo} Soy {quien}. ¿Me confirmas tu cita del {reservas.texto_dia(cita['inicio'], zona)} a las "
            f"{_local(cita['inicio'], zona):%H:%M}{' en ' + sede if sede else ''}? Te espero.")


def texto(tipo: str, params: list[str], cfg: dict) -> str:
    cuerpo = cuerpo_fijo(tipo, cfg)
    for i, valor in enumerate(params, 1):
        cuerpo = cuerpo.replace("{{%d}}" % i, valor)
    return cuerpo


def definicion_meta(tipo: str, cfg: dict) -> dict:
    """La plantilla tal como se crea en WhatsApp Manager (categoría utilidad, español)."""
    p = PLANTILLAS[tipo]
    componentes = [{"type": "BODY", "text": cuerpo_fijo(tipo, cfg),
                    "example": {"body_text": [p["ejemplo"]]}}]
    if p["botones"]:
        componentes.append({"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": b} for b in p["botones"]]})
    return {"name": p["nombre"], "language": "es", "category": "UTILITY", "components": componentes}


LARGO_PARAMETRO = 900


def en_partes(texto: str, largo: int = LARGO_PARAMETRO) -> list[str]:
    """El texto en partes que entran en un parámetro, cortando entre renglones (así no se parte un paciente en dos)."""
    partes = [""]
    for renglon in str(texto or "").split("\n"):
        if partes[-1].strip() and len(partes[-1]) + 1 + len(renglon) > largo:
            partes.append("")
        partes[-1] = f"{partes[-1]}\n{renglon}" if partes[-1] else renglon
    return partes


def limpiar_parametro(valor: str) -> str:
    """Meta no acepta saltos de línea, tabulaciones ni más de 4 espacios seguidos en un parámetro."""
    return re.sub(r"\s{2,}", " ", str(valor or "").replace("\n", " ").replace("\t", " ")).strip()[:LARGO_PARAMETRO] or "-"
