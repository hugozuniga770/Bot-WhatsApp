"""v3.26: lo que la dueña tiene pendiente con sus pacientes, y los recordatorios que le llegan solos
(pedido de Hugo del 27/12/2026: «tienes un paciente nuevo», «tienes que escribirle», «mañana tiene una
cita pero está por confirmar»).

- **Pantalla «Hoy»** (BOT-RF-90): quién espera respuesta, qué citas faltan confirmar, qué pagos revisar.
- **Recordatorios** (BOT-RF-91): apenas alguien pide cita; una vez más si pasó una hora (se puede cambiar)
  y nadie le escribió; a la mañana, el día de hoy; a la noche, el día de mañana.

Nunca se nombra el motivo de la consulta: el aviso se ve con el celular bloqueado.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

from . import agenda, avisos, clientes, encargos, reglas, reservas
from .formato import telefono

CONFIG_POR_DEFECTO = {
    "activo": False,     # la pantalla «Hoy», las solicitudes y los recordatorios
    "whatsapp": False,   # además de la notificación del panel, mandarlos por WhatsApp (Meta los cobra)
    "numero": "",        # a qué WhatsApp (vacío: el personal de la dueña)
    "minutos": 60,       # cuánto puede esperar un paciente antes del recordatorio
    "automatico": False,  # v3.27: encuesta al paciente, la cita se marca sola y todo le llega a la dueña por WhatsApp
    "sesiones": False,   # v3.29: después de cada cita, preguntarle a la dueña sesiones y cobro, y avisar al paciente cuando le toca
    "por_app": False,    # v3.45: lo que va a la dueña le llega por la app (notificación y chat) y ya no por WhatsApp
    "google": "",        # v3.27: enlace para dejar una reseña en Google (va al final de la encuesta)
}
DIAS_PEDIDO = 7          # en la pantalla; los más viejos siguen en Clientes → Pidieron cita
DIAS_SIN_RESPUESTA = 3
LARGO_MOTIVO = 160
ESPERA_CHARLA = timedelta(hours=1)  # v3.43: antes, la persona todavía puede estar eligiendo el día con el bot
MAXIMO_CONTACTOS = 1000
DIAS_SIN_CERRAR = 14     # v3.41: hasta cuándo se pregunta qué pasó con quien solo quedó «Ya le confirmé»
VIGENCIA_RECORDATORIO = timedelta(hours=24)  # más viejo que esto, no se recuerda uno por uno: va en el resumen
HORARIO = (time(8, 0), time(21, 0))
MANANA = (time(8, 0), time(11, 0))   # cuándo sale el resumen de hoy
NOCHE = (time(19, 0), time(21, 30))  # y el de mañana
PREGUNTA = (time(21, 0), time(21, 30))  # v3.27: «¿vinieron?», por los que no contestaron la encuesta
MAXIMO_NOMBRES = 4
MAXIMO_CITAS = 8
VIVAS = ("por_confirmar", "pendiente_pago", "por_revisar", "confirmada")
ENLACE = "/negocio/hoy"
ENLACE_PENDIENTES = "/negocio/pendientes"  # v3.42: los que esperan respuesta ya no salen en «Hoy»


_PIDE_LLAMADA = re.compile(
    r"\bllam(?:ame|eme|enme|arme|enos|arnos)\b|\b(?:me|nos) (?:\w+ ){0,3}?llam(?:a|as|e|en|ar|aria|arian)\b(?! (?:mucho )?la atencion)"
    r"|\b(?:una|recibir) llamad(?:a|ita)\b"
    r"|\bhablar (?:\w+ ){0,3}?con (?:la |el |una |un )?(?:dra|dr|doctora|doctor|licenciada|persona|alguien|duena|encargada)\b")
_NO_QUIERE_LLAMADA = re.compile(r"\bno (?:me|nos) (?:\w+ ){0,2}?llam|\bno (?:quiero|necesito) (?:\w+ ){0,3}?(?:llam|hablar)")
_QUIERE_VENIR = re.compile(
    r"\b(?:agendar(?:me)?|reservar|(?:sacar|pedir|quiero|quisiera|necesito|hacer) (?:una |mi )?(?:cita|reserva)"
    r"|(?:quiero|quisiera|gustaria|puedo|podria|deseo) (?:ir|asistir|pasar)|(?:voy|vamos) a ir)\b")
_NO_QUIERE_VENIR = re.compile(r"\b(?:no|ya no) (?:\w+ ){0,2}?(?:quiero|quisiera|puedo|podria|voy|vamos|deseo)\b|\bcancelar\b")


def pide_llamada(texto: str) -> bool:
    """v3.43: pide que le llamen o hablar con la doctora."""
    t = reglas._plano(texto)
    return bool(_PIDE_LLAMADA.search(t)) and not _NO_QUIERE_LLAMADA.search(t)


def quiere_venir(texto: str) -> bool:
    t = reglas._plano(texto)
    return bool(_QUIERE_VENIR.search(t)) and not _NO_QUIERE_VENIR.search(t)


def config(empresa: dict) -> dict:
    cfg = {**CONFIG_POR_DEFECTO, **(empresa.get("recordatorios") or {})}
    cfg["automatico"] = bool(cfg["activo"] and cfg["automatico"])
    cfg["sesiones"] = bool(cfg["automatico"] and cfg["sesiones"])
    cfg["por_app"] = bool(cfg["activo"] and cfg["por_app"])
    cfg["whatsapp"] = bool(cfg["whatsapp"] or cfg["automatico"])
    return cfg


def numero_de_la_duena(empresa: dict) -> str:
    return config(empresa)["numero"] or empresa.get("dueno_numero") or ""


def _nombre(tarjeta: dict) -> str:
    return clientes.nombre_de(tarjeta) or telefono(tarjeta["numero"])


def _ya_le_escribio(tarjeta: dict) -> bool:
    """La última respuesta que recibió el paciente fue de la dueña (a mano) y no del bot."""
    ultimos = [tarjeta["ultimo_de"]] + [de for de, _ in reversed(tarjeta.get("extracto") or [])]
    return next((de for de in ultimos if de in ("negocio", "bot")), "") == "negocio"


def en_comunicacion(tarjeta: dict, empresa: dict, ahora: datetime) -> bool:
    """v3.53: le toca contestar a la persona: la dueña le escribió, le llamó o dejó un comentario, o el bot le escribió porque ella lo pidió.
    Apenas la persona escribe, deja de estarlo y vuelve a «Pendientes»."""
    escribio, hablado = tarjeta.get("escribio"), tarjeta.get("hablado") or (tarjeta["llamar"] if agenda.ya_le_llamo(tarjeta) else None)
    if hablado and (not escribio or hablado >= escribio):
        return True
    return tarjeta["ultimo_de"] != "cliente" and (_ya_le_escribio(tarjeta) or encargos.espera_respuesta(empresa, tarjeta["numero"], ahora))


def recientes(items: list[dict]) -> list[dict]:
    """Del último que escribió al primero (pedido de Hugo del 02/01/2027)."""
    return sorted(items, key=lambda i: i["escribio"] or i["desde"], reverse=True)


def _cerrado(tarjeta: dict) -> bool:
    """v3.41: la dueña ya lo resolvió en «Hoy» y la persona no volvió a escribir."""
    return bool(tarjeta.get("cerrado")) and (tarjeta["ultimo_de"] != "cliente" or tarjeta["ultimo_contacto"] <= tarjeta["cerrado"])


def _ignorado(tarjeta: dict, ignorados) -> bool:
    return tarjeta["numero"] in ignorados or bool(tarjeta.get("etapa_manual") and tarjeta.get("etapa") in clientes.ETAPAS_SIN_BOT)


def _base(t: dict) -> dict:
    return {"id": t["id"], "numero": t["numero"], "nombre": _nombre(t), "es_telefono": reglas.canal_de(t["numero"]) == "whatsapp",
            "escribio": t.get("escribio"), "comentario": t.get("notas") or "", "motivo": t.get("llamar_por") or ""}


def sin_dia(almacen, empresa: dict, ahora: datetime, ya_estan) -> list[dict]:
    """v3.43: los que escribieron que quieren venir, dejaron de contestar y no hay ni pedido ni cita. `ya_estan`: números de las otras listas."""
    eid, desde = empresa["id"], ahora - timedelta(days=DIAS_PEDIDO)
    con_cita = {c.get("paciente_telefono") for c in almacen.citas(eid, desde, ahora + timedelta(days=60)) if c["estado"] != "cancelada"}
    ignorados = reglas.lista_de_numeros(empresa.get("numeros_ignorados", ""))
    salida = []
    for t in almacen.contactos(eid, limite=MAXIMO_CONTACTOS):
        ultimo = t.get("ultimo_contacto")
        if not ultimo or not desde <= ultimo <= ahora - ESPERA_CHARLA or t["numero"] in ya_estan or t["numero"] in con_cita \
                or _ignorado(t, ignorados) or t.get("etapa") == "no_interesado" or _ya_le_escribio(t):
            continue
        dichas = [texto for de, texto in t.get("extracto") or [] if de == "cliente"]
        if t.get("cerrado"):  # ya se resolvió: solo vuelve si lo pide de nuevo
            dichas = [] if _cerrado(t) else dichas[-1:]
        if dicho := next((x for x in reversed(dichas) if quiere_venir(x)), ""):
            salida.append({**_base(t), "tipo": "sin_dia", "desde": ultimo, "escrito": en_comunicacion(t, empresa, ahora), "pedido": "", "cita": None,
                           "motivo": f"Dijo: «{reglas.recortar(dicho, LARGO_MOTIVO)}»"})
    return recientes(salida)


def sin_cerrar(almacen, empresa: dict, ahora: datetime) -> list[dict]:
    """v3.41: los que pidieron cita y quedaron solo como «Ya le confirmé» (antes no había otra opción): no tienen una cita
    anotada, así que no les llegan ni los recordatorios ni la encuesta. Falta decir si vinieron o para cuándo quedaron."""
    eid, desde = empresa["id"], ahora - timedelta(days=DIAS_SIN_CERRAR)
    con_cita = {c.get("paciente_telefono") for c in almacen.citas(eid, desde, ahora + timedelta(days=60))
                if c["estado"] != "por_confirmar" or c["fin"] > ahora}
    ignorados = reglas.lista_de_numeros(empresa.get("numeros_ignorados", ""))
    return sorted(({**_base(t), "tipo": "cerrado", "desde": t["pedido_fecha"], "escrito": True, "pedido": "", "cita": None}
                   for t in almacen.contactos(eid, limite=MAXIMO_CONTACTOS) if not t.get("pedido") and not t.get("cerrado") and t.get("pedido_fecha")
                   and t["pedido_fecha"] >= desde and t["numero"] not in con_cita and not _ignorado(t, ignorados)),
                  key=lambda i: i["desde"], reverse=True)


def lista(almacen, empresa: dict, ahora: datetime, zona: str) -> dict:
    """{«escribir»: a quién escribirle, «confirmar»: citas por confirmar, «pagos»: comprobantes, «citas»: las de hoy,
    «hablando»: los números con los que ya está en comunicación}."""
    eid = empresa["id"]
    hoy = reglas.dia_local(ahora, zona)
    desde, _ = reglas.rango_del_dia(hoy, zona)
    _, hasta = reglas.rango_del_dia(hoy + timedelta(days=DIAS_PEDIDO), zona)
    citas = almacen.citas(eid, desde, hasta)
    pausas = almacen.pausas_activas(eid, ahora)
    ignorados = reglas.lista_de_numeros(empresa.get("numeros_ignorados", ""))
    # Los pagos se miran con las mismas fechas que la pestaña Pagos: el de ayer sigue faltando revisar
    pagos = [c for c in almacen.citas(eid, ahora - timedelta(days=2), ahora + timedelta(days=reservas.DIAS_A_MIRAR + 2))
             if reservas.pago_por_revisar(c)]
    por_confirmar = [c for c in citas if c["estado"] == "por_confirmar" and c["fin"] > ahora]

    escribir, quitados, hablando, vistos = [], {}, set(), set()
    for t in almacen.contactos(eid, limite=MAXIMO_CONTACTOS):
        vistos.add(t["numero"])
        if _cerrado(t):
            quitados[t["numero"]] = t["cerrado"]
        if _ignorado(t, ignorados):
            continue
        base, hablan = _base(t), en_comunicacion(t, empresa, ahora)
        if hablan:
            hablando.add(t["numero"])
        if t.get("pedido") and t.get("pedido_fecha") and ahora - t["pedido_fecha"] <= timedelta(days=DIAS_PEDIDO):
            cita = next((c for c in por_confirmar if c.get("paciente_telefono") == t["numero"]), None)
            escribir.append({**base, "tipo": "pedido", "desde": t["pedido_fecha"], "escrito": hablan,
                             "pedido": t["pedido"], "cita": cita, "llamada": agenda.ya_le_llamo(t)})
        elif t.get("llamar") and ahora - t["llamar"] <= timedelta(days=DIAS_PEDIDO):
            # v3.43: sigue aquí hasta que ella lo resuelva, aunque el bot haya seguido la charla
            escribir.append({**base, "tipo": "llamada" if agenda.ya_le_llamo(t) else "espera", "desde": t["llamar"], "escrito": hablan, "pedido": "", "cita": None,
                             "llamada": agenda.ya_le_llamo(t)})
        elif t["numero"] in pausas and not _cerrado(t) and t["ultimo_de"] in ("bot", "cliente") and t.get("ultimo_contacto") \
                and ahora - t["ultimo_contacto"] <= timedelta(days=DIAS_SIN_RESPUESTA):
            # El bot le pasó el chat (y se calló), o ella respondió y el paciente volvió a escribir
            escribir.append({**base, "tipo": "espera", "desde": t["ultimo_contacto"], "escrito": hablan,
                             "pedido": "", "cita": None})
    for numero in {c.get("paciente_telefono") for c in por_confirmar} - vistos - {None, ""}:  # tiene cita y nunca escribió: no salió arriba
        if (t := almacen.contacto_por_numero(eid, numero)) and en_comunicacion(t, empresa, ahora):
            hablando.add(numero)
    con_pedido = {i["cita"]["id"] for i in escribir if i["cita"]}
    return {
        "escribir": sorted(recientes(escribir), key=lambda i: i["escrito"]),
        "confirmar": [c for c in por_confirmar if c["id"] not in con_pedido  # v3.41: ni las que quitó de la lista
                      and not (c.get("paciente_telefono") in quitados and c["actualizada"] <= quitados[c["paciente_telefono"]])],
        "hablando": hablando,
        "pagos": pagos,
        "citas": [c for c in citas if reglas.dia_local(c["inicio"], zona) == hoy and c["estado"] in VIVAS and not agenda.sin_dia(c)],
    }


# ------------------------------------------------------------------ textos
def _juntar(partes: list[str], maximo: int = MAXIMO_NOMBRES) -> str:
    """«Ana, Luis y Eva», o «Ana, Luis, Eva, Sol y 3 más»."""
    if len(partes) > maximo:
        return f"{', '.join(partes[:maximo])} y {len(partes) - maximo} más"
    return partes[0] if len(partes) == 1 else f"{', '.join(partes[:-1])} y {partes[-1]}"


def _hora(cita: dict, zona: str) -> str:
    return f"{avisos._local(cita['inicio'], zona):%H:%M}"


def _citas(n: int) -> str:
    return "1 cita" if n == 1 else f"{n} citas"


def texto_paciente_nuevo(nombre: str, preferencia: str, sede: str, nuevo: bool) -> tuple[str, str]:
    cuando = f" Prefiere: {preferencia}." if preferencia else ""
    return (f"{'Paciente nuevo' if nuevo else 'Pedido de cita'}: {nombre}",
            f"Pidió una cita{' en ' + sede if sede else ''}.{cuando} Escríbele o llama lo antes posible para confirmar.")


def texto_sin_escribir(items: list[dict], ahora: datetime) -> tuple[str, str]:
    if len(items) == 1:
        i = items[0]
        que = "pidió una cita" if i["tipo"] == "pedido" else "pidió hablar contigo"
        return f"{i['nombre']} espera tu respuesta", f"{que[:1].upper()}{que[1:]} {reglas.hace(i['desde'], ahora)}. Escríbele o llama lo antes posible."
    return f"{len(items)} pacientes esperan tu respuesta", f"Escríbeles o llama lo antes posible: {_juntar([i['nombre'] for i in items])}."


def enlace_de(titulo: str, hoy: date) -> str:
    """A dónde lleva la notificación de un recordatorio."""
    if titulo.startswith("Mañana tienes"):
        return f"{ENLACE}?d={hoy + timedelta(days=1)}"
    return ENLACE_PENDIENTES if titulo.endswith("tu respuesta") or titulo == "Pendientes de hoy" else ENLACE


def texto_del_dia(citas: list[dict], esperan: list[dict], zona: str) -> tuple[str, str] | None:
    """El resumen de la mañana, o None si no hay nada que decir."""
    if not citas and not esperan:
        return None
    partes = []
    if citas:
        partes.append(_juntar([f"{_hora(c, zona)} {c['paciente_nombre']}{' (por confirmar)' if c['estado'] == 'por_confirmar' else ''}"
                               for c in citas], MAXIMO_CITAS) + ".")
    if esperan:
        partes.append(f"{'Espera' if len(esperan) == 1 else 'Esperan'} tu respuesta: {_juntar([i['nombre'] for i in esperan])}.")
    return (f"Hoy tienes {_citas(len(citas))}" if citas else "Pendientes de hoy"), " ".join(partes)


def texto_de_manana(citas: list[dict], zona: str) -> tuple[str, str] | None:
    if not citas:
        return None
    faltan = [c for c in citas if c["estado"] == "por_confirmar"]
    titulo = f"Mañana tienes {_citas(len(citas))}"
    if not faltan:
        return titulo, _juntar([f"{_hora(c, zona)} {c['paciente_nombre']}" for c in citas], MAXIMO_CITAS) + "."
    return titulo, (f"{'Falta' if len(faltan) == 1 else 'Faltan'} confirmar: "
                    f"{_juntar([f'''{c['paciente_nombre']} a las {_hora(c, zona)}''' for c in faltan])}. "
                    f"{'Escríbele' if len(faltan) == 1 else 'Escríbeles'} o llama hoy.")


def whatsapp_de_hoy(citas: list[dict], esperan: list[dict], zona: str, nombre: str) -> str:
    """v3.27: la lista de la mañana con los números para tocar y llamar, y quién ya dijo que viene."""
    lineas = [f"Buenos días{', ' + nombre if nombre else ''} ☀️"]
    if citas:
        lineas += ["", f"Hoy tienes {_citas(len(citas))}:"]
        faltan = 0
        for c in citas:
            respuesta = avisos.estado_avisos(c)["respuesta"]
            numero = f" 👉 {reglas.etiqueta_contacto(c['paciente_telefono'])}" if c.get("paciente_telefono") else ""
            como = {"asistira": "✅ viene", "reprogramar": "🔁 quiere cambiarla" + numero}.get(respuesta)
            faltan += como is None
            lineas.append(f"• {_hora(c, zona)} {c['paciente_nombre']}{', ' + c['sede'] if c.get('sede') else ''}: {como or 'falta confirmar' + numero}")
        if faltan:
            lineas += ["", "Llama a los que faltan: toca el número." if faltan > 1 else "Llama a quien falta: toca el número."]
    if esperan:
        lineas += ["", "Esperan que les escribas o llames:"]
        lineas += [f"• {i['nombre']}{' 👉 ' + reglas.etiqueta_contacto(i['numero']) if i['es_telefono'] else ''}" for i in esperan[:MAXIMO_CITAS]]
    return "\n".join(lineas)


# ------------------------------------------------------------------ qué recordar en esta vuelta
def recordar(almacen, empresa: dict, ahora: datetime, zona: str, largos: dict | None = None, de_quien: dict | None = None) -> list[tuple[str, str]]:
    """[(título, texto)] que tocan ahora. Cada uno sale una sola vez (queda anotado en el almacén).

    En `largos` deja, por título, el texto completo para WhatsApp cuando es distinto al de la notificación.
    En `de_quien`, de qué personas y citas habla cada uno: {«numeros», «citas»}."""
    de_quien = {} if de_quien is None else de_quien
    cfg = config(empresa)
    hora = avisos._local(ahora, zona).time()
    if not cfg["activo"] or not HORARIO[0] <= hora <= NOCHE[1]:
        return []
    eid, hoy, salida = empresa["id"], reglas.dia_local(ahora, zona), []
    p = lista(almacen, empresa, ahora, zona)
    esperan = [i for i in p["escribir"] if not i["escrito"]]  # con los que ya está en comunicación no se los recuerda
    clave = lambda i: f"recordar:{i['tipo']}:{i['id']}:{i['desde'].isoformat()}"  # noqa: E731

    if MANANA[0] <= hora <= MANANA[1]:
        citas = [c for c in p["citas"] if c["fin"] > ahora]
        if (t := texto_del_dia(citas, esperan, zona)) and almacen.es_nuevo(eid, f"recordar:hoy:{hoy}", ahora):
            salida.append(t)
            de_quien[t[0]] = {"citas": [c["id"] for c in citas], "numeros": [i["numero"] for i in esperan]}
            if largos is not None and cfg["automatico"]:
                largos[t[0]] = whatsapp_de_hoy(citas, esperan, zona, avisos.primer_nombre(empresa.get("dueno_nombre") or "") if empresa.get("dueno_nombre") else "")
            for i in esperan:  # ya van en el resumen: no se repiten uno por uno en esta vuelta
                almacen.es_nuevo(eid, clave(i), ahora)

    if hora <= HORARIO[1]:
        espera = timedelta(minutes=cfg["minutos"])
        tarde = [i for i in esperan if espera <= ahora - i["desde"] <= VIGENCIA_RECORDATORIO and almacen.es_nuevo(eid, clave(i), ahora)]
        if tarde:
            salida.append(texto_sin_escribir(tarde, ahora))
            de_quien[salida[-1][0]] = {"numeros": [i["numero"] for i in tarde]}

    if NOCHE[0] <= hora <= NOCHE[1] and not cfg["automatico"]:  # v3.27: en automático va la lista de la mañana
        desde, hasta = reglas.rango_del_dia(hoy + timedelta(days=1), zona)
        citas = [c for c in almacen.citas(eid, desde, hasta) if c["estado"] in VIVAS]
        if (t := texto_de_manana(citas, zona)) and almacen.es_nuevo(eid, f"recordar:manana:{hoy}", ahora):
            salida.append(t)
            de_quien[t[0]] = {"citas": [c["id"] for c in citas]}
    return salida


def sin_saber_si_vinieron(almacen, empresa: dict, ahora: datetime, zona: str) -> list[dict]:
    """v3.27: las citas de hoy y de ayer que ya pasaron y nadie dijo si el paciente vino. Se preguntan una sola vez."""
    if not config(empresa)["automatico"] or not PREGUNTA[0] <= avisos._local(ahora, zona).time() <= PREGUNTA[1]:
        return []
    antes = (empresa.get("pregunta_duena") or {}).get("fecha")
    if antes and reglas.dia_local(datetime.fromisoformat(antes), zona) == reglas.dia_local(ahora, zona):
        return []  # una sola pregunta por noche: la que recién terminó va en la de mañana
    return [c for c in almacen.citas(empresa["id"], ahora - timedelta(hours=36), ahora - timedelta(minutes=90))
            if c["fin"] <= ahora - timedelta(minutes=90) and avisos.cuenta_como_confirmada(c)
            and almacen.es_nuevo(empresa["id"], f"vino:{c['id']}:{c['inicio'].isoformat()}", ahora)]
