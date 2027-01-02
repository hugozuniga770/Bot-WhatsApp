"""Agenda de cada negocio (v3.0): accesos, citas, pacientes y horario.

Lee y guarda con el almacén y decide con `reglas`. Las rutas (negocio.py y panel.py)
solo reciben el formulario y llaman a estas funciones.

Todo lo de un negocio se busca SIEMPRE con su `empresa_id`: un usuario de una empresa
no puede ver ni tocar lo de otra (BOT-RF-21).
"""
import secrets
import threading
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from werkzeug.security import check_password_hash, generate_password_hash

from . import avisos, reglas

# Hash de una contraseña cualquiera: se compara cuando el usuario no existe, para que
# la respuesta tarde lo mismo y no delate qué usuarios existen.
_HASH_DE_RELLENO = generate_password_hash("relleno-que-nunca-coincide")
_LETRAS_CLAVE = "abcdefghjkmnpqrstuvwxyz23456789"  # sin 0/o ni 1/l, que se confunden

# Mirar si un horario está libre y guardar la cita tiene que ser un solo paso: si no, el bot
# y la asistente (o dos pacientes) podrían tomar el mismo turno a la vez. Render corre un solo
# proceso (--workers 1), así que alcanza con un candado por negocio dentro del proceso (D-34).
_candados: dict[int, threading.Lock] = {}
_candados_lock = threading.Lock()


def candado(empresa_id: int) -> threading.Lock:
    with _candados_lock:
        return _candados.setdefault(empresa_id, threading.Lock())


# ------------------------------------------------------------------ accesos
def clave_temporal() -> str:
    """Una contraseña fácil de dictar por WhatsApp, por ejemplo 'kp4m-7xrt-q9ad'."""
    return "-".join("".join(secrets.choice(_LETRAS_CLAVE) for _ in range(4)) for _ in range(3))


def crear_usuario(almacen, empresa_id: int, nombre: str, usuario: str, rol: str, ahora: datetime):
    """(usuario, clave temporal, errores). La clave se muestra una sola vez; se guarda su hash."""
    usuario = reglas.normalizar_usuario(usuario)
    errores = reglas.errores_de_usuario(usuario, nombre)
    if rol not in reglas.ROLES:
        errores["rol"] = "Elige el rol."
    if not errores and almacen.usuario_por_login(usuario):
        errores["usuario"] = "Ese usuario ya existe. Prueba con otro, por ejemplo agregando el nombre del negocio."
    if errores:
        return None, None, errores
    clave = clave_temporal()
    try:
        nuevo = almacen.crear_usuario(empresa_id, usuario, nombre.strip(), rol, generate_password_hash(clave), ahora)
    except ValueError:
        return None, None, {"usuario": "Ese usuario ya existe. Prueba con otro."}
    return nuevo, clave, {}


def restablecer_clave(almacen, usuario_id: int) -> str:
    clave = clave_temporal()
    almacen.actualizar_usuario(usuario_id, {"clave_hash": generate_password_hash(clave), "debe_cambiar": True})
    for h in almacen.huellas_de(usuario_id):  # v3.45: si perdió el celular, ese celular ya no entra
        almacen.borrar_huella(h["credencial"])
    return clave


def autenticar(almacen, usuario: str, clave: str, ahora: datetime) -> dict | None:
    encontrado = almacen.usuario_por_login(reglas.normalizar_usuario(usuario))
    valido = check_password_hash(encontrado["clave_hash"] if encontrado else _HASH_DE_RELLENO, clave or "")
    if not encontrado or not valido or not encontrado["activo"]:
        return None
    return almacen.actualizar_usuario(encontrado["id"], {"ultimo_ingreso": ahora})


def cambiar_clave(almacen, usuario: dict, actual: str, nueva: str, repetida: str) -> dict:
    if not check_password_hash(usuario["clave_hash"], actual or ""):
        return {"actual": "La contraseña actual no es correcta."}
    errores = reglas.errores_de_clave(nueva, repetida)
    if not errores and nueva == actual:
        errores = {"nueva": "Elige una contraseña distinta de la temporal."}
    if not errores:
        almacen.actualizar_usuario(usuario["id"], {"clave_hash": generate_password_hash(nueva), "debe_cambiar": False})
    return errores


# ------------------------------------------------------------------ pacientes
def leer_paciente(form) -> tuple[dict, dict]:
    datos = {"nombre": " ".join(form.get("nombre", "").split()),
             "telefono": reglas.normalizar_numero(form.get("telefono", ""))}
    errores = {}
    if not datos["nombre"]:
        errores["nombre"] = "Escribe el nombre del paciente."
    if datos["telefono"] and not 8 <= len(datos["telefono"]) <= 15:
        errores["telefono"] = "Escribe el número con código de país, por ejemplo 591 70000000."
    return datos, errores


def guardar_paciente(almacen, empresa_id: int, form, ahora: datetime, paciente_id: int | None = None):
    """(paciente, errores). Un teléfono no se puede repetir dentro del mismo negocio."""
    datos, errores = leer_paciente(form)
    if not errores and datos["telefono"]:
        otro = almacen.paciente_por_telefono(empresa_id, datos["telefono"])
        if otro and otro["id"] != paciente_id:
            errores["telefono"] = f"Ese número ya es de {otro['nombre']}."
    if errores:
        return None, errores
    if paciente_id:
        return almacen.actualizar_paciente(empresa_id, paciente_id, datos), {}
    return almacen.crear_paciente(empresa_id, datos["nombre"], datos["telefono"], ahora), {}


# ------------------------------------------------------------------ citas
def _numero(texto: str, campo: str, errores: dict, nombre: str):
    texto = (texto or "").strip().replace(",", ".")
    if not texto:
        return None
    try:
        valor = float(texto)
        if valor < 0:
            raise ValueError
        return valor
    except ValueError:
        errores[campo] = f"{nombre}: escribe solo el monto, por ejemplo 125."
        return None


def guardar_cita(almacen, empresa: dict, form, ahora: datetime, zona: str, cita: dict | None = None):
    with candado(empresa["id"]):
        return _guardar_cita(almacen, empresa, form, ahora, zona, cita)


def _guardar_cita(almacen, empresa: dict, form, ahora: datetime, zona: str, cita: dict | None = None):
    """Crea o cambia (reprograma) una cita. (cita, errores).

    El paciente puede ser uno que ya existe (paciente_id) o uno nuevo (nombre y teléfono):
    si el teléfono ya está, se usa ese paciente. No deja guardar si el horario
    choca con otra cita que lo ocupa.
    """
    eid = empresa["id"]
    errores = {}

    paciente = None
    if form.get("paciente_id", "").isdigit():
        paciente = almacen.paciente(eid, int(form["paciente_id"]))
        if not paciente:
            errores["paciente"] = "Ese paciente no existe."
    elif not cita:
        datos, errores_p = leer_paciente(form)
        errores.update(errores_p)
        if not errores_p:
            paciente = almacen.paciente_por_telefono(eid, datos["telefono"]) if datos["telefono"] else None
    else:
        paciente = almacen.paciente(eid, cita["paciente_id"])

    try:
        dia = date.fromisoformat(form.get("fecha", ""))
    except ValueError:
        dia, errores["fecha"] = None, "Elige la fecha."
    inicio = reglas.momento_local(dia, form.get("hora", ""), zona) if dia else None
    if dia and not inicio:
        errores["hora"] = "Escribe la hora así: 10:30."
    duracion = int(_numero(form.get("duracion", ""), "duracion", errores, "Duración")
                   or (empresa.get("agenda") or {}).get("duracion") or reglas.DURACION_POR_DEFECTO)
    if not 5 <= duracion <= 480:
        errores["duracion"] = "La duración va de 5 a 480 minutos."
    adelanto = _numero(form.get("adelanto", ""), "adelanto", errores, "Adelanto") or 0.0

    if inicio and "duracion" not in errores:
        fin = inicio + timedelta(minutes=duracion)
        ocupadas = reglas.sin_lugar(inicio, fin, almacen.citas(eid, inicio, fin), empresa.get("agenda") or {}, salvo_id=cita["id"] if cita else None)
        if ocupadas:
            o = ocupadas[0]
            errores["hora"] = (f"Ese horario ya está ocupado por {o['paciente_nombre']} "
                               f"({o['inicio'].astimezone(inicio.tzinfo):%H:%M} a {o['fin'].astimezone(inicio.tzinfo):%H:%M}).")
    sede = form.get("sede", "").strip()[:60]
    igual = bool(cita and dia and reglas.dia_local(cita["inicio"], zona) == dia and cita["sede"] == sede)  # corregir otra cosa de la cita no se frena
    if dia and not igual and (problema := fuera_de_sus_dias(empresa, dia, sede)):
        errores["fecha"] = f"{problema} Elige otro día u otro consultorio."
    if errores:
        return None, errores

    if not paciente:  # paciente nuevo: se crea recién cuando todo lo demás está bien
        paciente = almacen.crear_paciente(eid, datos["nombre"], datos["telefono"], ahora)
    valores = {"paciente_id": paciente["id"], "inicio": inicio, "fin": inicio + timedelta(minutes=duracion),
               "sede": sede, "servicio": " ".join(form.get("servicio", "").split())[:120],
               "adelanto": adelanto}
    if cita:
        return almacen.actualizar_cita(eid, cita["id"], valores, ahora), {}
    return almacen.crear_cita(eid, {**valores, "estado": "confirmada", "origen": "panel"}, ahora), {}


def cambiar_estado(almacen, empresa_id: int, cita: dict, estado: str, form, ahora: datetime, sin_dinero: bool = False):
    """(cita, errores). Al marcar 'Atendida' se anota cuánto se cobró y cómo (para las cuentas)."""
    if estado not in reglas.ESTADOS_CITA:
        return None, {"estado": "Estado desconocido."}
    cambios, errores = {"estado": estado}, {}
    if estado == "atendida" and not sin_dinero:  # v3.28: quien no ve dinero la marca sin monto; lo anota la dueña
        cobrado = _numero(form.get("cobrado", ""), "cobrado", errores, "Cobrado")
        metodo = form.get("metodo_pago", "")
        if cobrado is None and "cobrado" not in errores:
            errores["cobrado"] = "Escribe cuánto se cobró en la cita (0 si no se cobró nada)."
        if metodo not in reglas.METODOS_PAGO:
            errores["metodo_pago"] = "Elige cómo pagó."
        cambios.update(cobrado=cobrado, metodo_pago=metodo)
    elif estado == "confirmada":
        agenda = (almacen.empresa(empresa_id) or {}).get("agenda") or {}
        ocupadas = reglas.sin_lugar(cita["inicio"], cita["fin"], almacen.citas(empresa_id, cita["inicio"], cita["fin"]), agenda, salvo_id=cita["id"])
        if ocupadas:
            errores["estado"] = f"No se puede volver a confirmar: ese horario ya lo tiene {ocupadas[0]['paciente_nombre']}."
    if errores:
        return None, errores
    if cita["estado"] == POR_CONFIRMAR and estado == "confirmada" and cita.get("paciente_telefono"):
        tarjeta = almacen.contacto_por_numero(empresa_id, cita["paciente_telefono"])
        if tarjeta and tarjeta.get("pedido"):
            almacen.actualizar_contacto(empresa_id, tarjeta["id"], {"pedido": ""})
    return almacen.actualizar_cita(empresa_id, cita["id"], cambios, ahora), {}


# ------------------------------------------------------------------ horario
def leer_horario(form) -> tuple[dict, dict]:
    """El formulario trae filas dia_N, sede_N, desde_N, hasta_N. Las filas vacías se ignoran."""
    turnos, i = [], 0
    while f"dia_{i}" in form:
        fila = {k: form.get(f"{k}_{i}", "").strip() for k in ("dia", "sede", "desde", "hasta")}
        i += 1
        if not (fila["desde"] or fila["hasta"] or fila["sede"]):
            continue
        fila["dia"] = int(fila["dia"]) if fila["dia"].isdigit() else None
        fila["sede"] = fila["sede"][:60]
        turnos.append(fila)
    errores = {f"fila_{k}": v for k, v in reglas.errores_de_horario(turnos).items()}
    try:
        duracion = int(form.get("duracion", "") or reglas.DURACION_POR_DEFECTO)
        if not 5 <= duracion <= 240:
            raise ValueError
    except ValueError:
        duracion, errores["duracion"] = reglas.DURACION_POR_DEFECTO, "La duración del turno va de 5 a 240 minutos."
    try:
        cupos = int(form.get("cupos", "") or 1)
        if not 1 <= cupos <= 30:
            raise ValueError
    except ValueError:
        cupos, errores["cupos"] = 1, "Los pacientes a la misma hora van de 1 a 30."
    cerrados = reglas.leer_dias_del_anio(form.get("cerrados", ""))
    if cerrados is None:
        cerrados, errores["cerrados"] = [], "Escribe cada día así: 25/06, separados por comas."
    if not errores:  # con errores no se ordena, para que cada error quede en su fila del formulario
        turnos.sort(key=lambda t: (t["dia"], reglas.leer_hora(t["desde"])))
    return {"duracion": duracion, "turnos": turnos, "cupos": cupos, "cerrados": cerrados}, errores


# ------------------------------------------------------------------ v3.15: pedidos del bot en la agenda
POR_CONFIRMAR = "por_confirmar"
ACTIVAS = (POR_CONFIRMAR, "pendiente_pago", "por_revisar", "confirmada")


def _es_numero_de_prueba(telefono: str) -> bool:
    """59100000000 y parecidos (los del simulador del panel) no van a la agenda."""
    return len(telefono) < 10 or len(set(telefono[3:])) <= 1


def dia_pedido(pedido: dict, desde: date) -> date | None:
    """El día que pidió: el que calculó Claude o el que se lee de sus palabras."""
    try:
        return date.fromisoformat(pedido.get("fecha") or "")
    except ValueError:
        return reglas.fecha_de_preferencia(pedido.get("preferencia") or "", desde)[0]


def sin_dia(cita: dict) -> bool:
    """v3.43: el paciente no dijo qué día viene: el que tiene la cita lo puso el bot y nadie lo cambió."""
    puesto = (cita.get("avisos") or {}).get("dia_inventado")
    return cita["estado"] == POR_CONFIRMAR and bool(puesto) and datetime.fromisoformat(puesto) == cita["inicio"]


def _cuando(empresa: dict, pedido: dict, desde: date, ahora: datetime, zona: str) -> tuple[datetime, bool]:
    """El inicio de la cita «Por confirmar»: lo que pidió, o lo más cercano que tenga sentido.

    Día: el que dio Claude (AAAA-MM-DD) o el que se lee de la preferencia; si ya pasó o no dijo, hoy.
    Hora: la que pidió; si no, el primer turno del horario ese día (en su sede); si no, la próxima
    media hora (si es hoy) o las 09:00.

    v3.17: también dice si el día y la hora son **los que pidió el paciente** (no ya pasados, no puestos
    por el bot) y caen dentro del horario de atención: esas citas se tratan como confirmadas.
    """
    hoy = reglas.dia_local(ahora, zona)
    leido_dia, leida_hora = reglas.fecha_de_preferencia(" ".join(pedido.get(k, "") for k in ("preferencia", "notas")), desde)
    try:
        dia = date.fromisoformat(pedido.get("fecha", ""))
    except ValueError:
        dia = leido_dia
    del_paciente = dia is not None and dia >= hoy
    if dia is None or dia < hoy:
        dia = hoy
    hora = pedido.get("hora") or leida_hora
    inicio = reglas.momento_local(dia, hora, zona) if hora else None
    turnos = reglas.turnos_del_horario(dia, empresa.get("agenda") or {}, zona)
    del_paciente = bool(del_paciente and inicio and inicio >= ahora
                        and any(t["inicio"] <= inicio < t["fin"] for t in turnos))
    if inicio is None:
        sede = (pedido.get("sede") or "").casefold()
        turno = next((t for t in turnos if sede and sede in (t.get("sede") or "").casefold()), turnos[0] if turnos else None)
        inicio = turno["inicio"] if turno else reglas.momento_local(dia, "09:00", zona)
    if inicio < ahora:
        media_hora = ahora.astimezone(inicio.tzinfo).replace(second=0, microsecond=0)
        inicio = media_hora + timedelta(minutes=30 - media_hora.minute % 30)
    return inicio, del_paciente


def cita_de_pedido(almacen, empresa: dict, numero: str, pedido: dict, ahora: datetime, zona: str,
                   desde: date | None = None) -> dict | None:
    """v3.15: el pedido de cita del bot queda en la agenda como «Por confirmar» (no ocupa el horario).

    Si el paciente ya tiene una cita por confirmar que no pasó, se actualiza (no se duplica); si ya
    tiene una cita en curso (por pagar, por revisar o confirmada), no se toca nada.
    """
    with candado(empresa["id"]):
        eid = empresa["id"]
        telefono = reglas.normalizar_numero(numero)
        if _es_numero_de_prueba(telefono):
            return None
        paciente = almacen.paciente_por_telefono(eid, telefono) or \
            almacen.crear_paciente(eid, (pedido.get("nombre") or "Paciente de WhatsApp")[:80], telefono, ahora)
        futuras = [c for c in almacen.citas_de_paciente(eid, paciente["id"]) if c["estado"] in ACTIVAS and c["fin"] > ahora]
        if any(c["estado"] != POR_CONFIRMAR for c in futuras):
            return None
        desde = desde or reglas.dia_local(ahora, zona)
        inicio, del_paciente = _cuando(empresa, pedido, desde, ahora, zona)
        dia = dia_pedido(pedido, desde) or reglas.fecha_de_preferencia(pedido.get("notas") or "", desde)[0]
        inventado = "" if dia and dia >= reglas.dia_local(ahora, zona) else inicio.isoformat()
        sede = (pedido.get("sede") or "")[:60] or ("" if inventado else sede_del_dia(empresa, inicio.astimezone(ZoneInfo(zona)).date()))
        su_dia = inicio.astimezone(ZoneInfo(zona)).date()
        if fuera_de_sus_dias(empresa, su_dia, sede) or inventado and es_a_pedido(empresa, su_dia, sede):  # v3.50: nadie queda en un día que ese consultorio no atiende
            otro = _proximo_dia(almacen, empresa, sede_conocida(empresa, sede), max(inicio, ahora), zona)
            if otro:
                inicio, del_paciente, inventado = otro, False, otro.isoformat()
        duracion = int((empresa.get("agenda") or {}).get("duracion") or reglas.DURACION_POR_DEFECTO)
        pagar = {"pago": "esperando"} if es_a_pedido(empresa, inicio.astimezone(ZoneInfo(zona)).date(), sede) else {}  # su comprobante se guarda en esta cita
        datos = {"inicio": inicio, "fin": inicio + timedelta(minutes=duracion), "sede": sede,
                 "servicio": (pedido.get("motivo") or "")[:120]}
        if futuras:
            datos["avisos"] = {**pagar, **(futuras[0].get("avisos") or {}), "hora_del_paciente": del_paciente, "dia_inventado": inventado}
            cita = almacen.actualizar_cita(eid, futuras[0]["id"], datos, ahora)
        else:
            datos["avisos"] = {**pagar, "hora_del_paciente": del_paciente, "dia_inventado": inventado}
            cita = almacen.crear_cita(eid, {**datos, "paciente_id": paciente["id"], "estado": POR_CONFIRMAR, "origen": "bot"}, ahora)
        for otra in pedido.get("acompanantes") or []:
            _cita_de_acompanante(almacen, empresa, cita, telefono, otra, ahora, zona)
        return cita


def _cita_de_acompanante(almacen, empresa: dict, cita: dict, telefono: str, otra: dict, ahora: datetime, zona: str) -> None:
    """v3.32: la hija que viene con la madre: su propia ficha y su propia cita, sin teléfono (los avisos le llegan a la
    madre por su cita). Si ya estaba anotada con esa persona, se mueve en vez de duplicarse."""
    eid = empresa["id"]
    de_ella = [(p, c) for p in almacen.pacientes(eid, otra["nombre"]) if not p["telefono"] and p["nombre"].casefold() == otra["nombre"].casefold()
               for c in almacen.citas_de_paciente(eid, p["id"]) if (c.get("avisos") or {}).get("con") == telefono]
    dia = cita["inicio"].astimezone(ZoneInfo(zona)).date()
    inicio = (reglas.momento_local(dia, otra["hora"], zona) if otra.get("hora") else None) or cita["inicio"]
    datos = {"inicio": inicio, "fin": inicio + (cita["fin"] - cita["inicio"]), "sede": cita["sede"],
             "servicio": " · ".join(x for x in (otra.get("motivo"), f"viene con {cita['paciente_nombre']}") if x)[:120]}
    propia = bool((cita.get("avisos") or {}).get("hora_del_paciente"))
    if inicio != cita["inicio"]:  # pidió otra hora: vale solo si el negocio atiende a esa hora y todavía no pasó
        propia = propia and inicio >= ahora and any(t["inicio"] <= inicio < t["fin"] for t in reglas.turnos_del_horario(dia, empresa.get("agenda") or {}, zona))
    datos["avisos"] = {"hora_del_paciente": propia, "con": telefono, "dia_inventado": inicio.isoformat() if sin_dia(cita) else ""}
    futura = next((c for _, c in de_ella if c["estado"] in ACTIVAS and c["fin"] > ahora), None)
    if futura:
        if futura["estado"] == POR_CONFIRMAR:
            almacen.actualizar_cita(eid, futura["id"], datos, ahora)
        return
    paciente = de_ella[0][0] if de_ella else almacen.crear_paciente(eid, otra["nombre"], "", ahora)
    almacen.crear_cita(eid, {**datos, "paciente_id": paciente["id"], "estado": POR_CONFIRMAR, "origen": "bot"}, ahora)


# ------------------------------------------------------------------ v3.41: «Ya la agendé» y «Ya vino», desde «Hoy»
DIAS_ENCUESTA = avisos.DIAS_ENCUESTA


def cita_en_curso(citas: list[dict], ahora: datetime) -> dict | None:
    """De las citas de una persona, la que se cambia al agendarla: la que está por confirmar o, si no, la próxima."""
    vivas = sorted((c for c in citas if c["estado"] in ACTIVAS and c["fin"] > ahora), key=lambda c: c["inicio"])
    return next((c for c in vivas if c["estado"] == POR_CONFIRMAR), vivas[0] if vivas else None)


def cerrar_pendiente(almacen, empresa_id: int, tarjeta: dict | None, ahora: datetime) -> None:
    """Deja de salir en «Pendientes» hasta que vuelva a escribir."""
    if tarjeta:
        almacen.actualizar_contacto(empresa_id, tarjeta["id"], {"pedido": "", "cerrado": ahora, "llamar": None, "llamar_por": ""})


YA_LE_LLAMO = "Ya le llamaste el "


def ya_le_llamo(tarjeta: dict) -> bool:
    return bool(tarjeta.get("llamar")) and (tarjeta.get("llamar_por") or "").startswith(YA_LE_LLAMO)


def anotar_llamada(almacen, empresa_id: int, tarjeta: dict, cita: dict | None, ahora: datetime, zona: str) -> bool:
    """v3.46: ya le llamó. Con una cita acordada queda resuelta; si no, pasa a «En comunicación» (v3.53) hasta que acuerden el día.
    Devuelve si falta acordarlo."""
    if cita and cita["estado"] != POR_CONFIRMAR and not sin_dia(cita):
        cerrar_pendiente(almacen, empresa_id, tarjeta, ahora)
        return False
    antes = tarjeta.get("llamar_por") or ""
    antes = antes.split(". ", 1)[1] if ya_le_llamo(tarjeta) and ". " in antes else "" if ya_le_llamo(tarjeta) else antes
    almacen.actualizar_contacto(empresa_id, tarjeta["id"], {"llamar": ahora, "llamar_por": f"{YA_LE_LLAMO}{avisos._local(ahora, zona):%d/%m a las %H:%M}. {antes}".strip()})
    return True


def anotar_comentario(almacen, empresa_id: int, tarjeta: dict, texto: str, ahora: datetime, zona: str) -> None:
    """Suma un comentario con su fecha, sin borrar los que ya tenía. v3.53: si comenta, es que ya habló con la persona."""
    notas = f"{tarjeta.get('notas') or ''}\n{avisos._local(ahora, zona):%d/%m}: {texto}".strip()
    almacen.actualizar_contacto(empresa_id, tarjeta["id"], {"notas": notas[-2000:], "hablado": ahora})


def _ultimo_servicio(almacen, empresa_id: int, paciente: dict | None) -> str:
    """Para qué vino o iba a venir la última vez: así una cita nueva no queda «Sin detalle»."""
    return next((c["servicio"] for c in almacen.citas_de_paciente(empresa_id, paciente["id"]) if c["servicio"]), "") if paciente else ""


def agendar_desde_hoy(almacen, empresa: dict, tarjeta: dict | None, cita: dict | None, nombre: str, form, ahora: datetime, zona: str,
                      paciente: dict | None = None):
    """«Ya la agendé»: (cita confirmada, errores). Si ya tenía una cita en curso, se mueve en vez de duplicarla.
    `paciente`: si ya tiene ficha y no hay una cita que mover.

    Los avisos al paciente (confirmación, recordatorio y encuesta) salen solos, como en cualquier cita confirmada."""
    eid = empresa["id"]
    with candado(eid):
        mover = cita if cita and cita["estado"] in ACTIVAS else None
        pedido = leer_pedido_guardado((tarjeta or {}).get("pedido") or "", sedes(empresa))
        try:
            inicio = reglas.momento_local(date.fromisoformat(form.get("fecha", "")), form.get("hora", ""), zona)
        except ValueError:
            inicio = None
        if not inicio:
            return None, {"fecha": "Elige el día y la hora."}
        if inicio <= ahora:
            return None, {"fecha": "Ese día y esa hora ya pasaron. Si ya vino, usa «Ya vino»."}
        datos = {"fecha": form.get("fecha", ""), "hora": form.get("hora", ""), "sede": form.get("sede", (cita or {}).get("sede") or ""),
                 "servicio": form.get("servicio") or (cita["servicio"] if cita else pedido["motivo"]),
                 "adelanto": str(mover["adelanto"] or "") if mover else ""}
        if mover:
            datos["duracion"] = str(int((mover["fin"] - mover["inicio"]).total_seconds() // 60))
        elif cita or paciente:
            datos["paciente_id"] = str(cita["paciente_id"] if cita else paciente["id"])
        else:
            datos.update(nombre=pedido["nombre"] or nombre, telefono=tarjeta["numero"] if tarjeta else form.get("telefono", ""))
        if not datos["servicio"]:
            de_quien = paciente or (almacen.paciente_por_telefono(eid, datos["telefono"]) if datos.get("telefono") else None)
            datos["servicio"] = _ultimo_servicio(almacen, eid, de_quien)
        nueva, errores = _guardar_cita(almacen, empresa, datos, ahora, zona, mover)
        if errores:
            return None, errores
        if nueva["estado"] in (POR_CONFIRMAR, "pendiente_pago"):  # con un comprobante por revisar, sigue por revisar
            nueva = almacen.actualizar_cita(eid, nueva["id"], {"estado": "confirmada", "reserva_vence": None}, ahora)
        cerrar_pendiente(almacen, eid, tarjeta, ahora)
        return nueva, {}


def vino_desde_hoy(almacen, empresa: dict, tarjeta: dict | None, cita: dict | None, nombre: str, form, ahora: datetime, zona: str,
                   paciente: dict | None = None):
    """«Ya vino»: (cita atendida, errores). La encuesta sale en la próxima vuelta de los avisos."""
    eid, hoy = empresa["id"], reglas.dia_local(ahora, zona)
    with candado(eid):
        try:
            dia = date.fromisoformat(form.get("fecha", ""))
        except ValueError:
            return None, {"fecha": "Elige qué día vino."}
        if dia > hoy:
            return None, {"fecha": "Ese día todavía no llegó. Para una cita que viene, usa «Ya la agendé»."}
        pedido = leer_pedido_guardado((tarjeta or {}).get("pedido") or "", sedes(empresa))
        paciente = almacen.paciente(eid, cita["paciente_id"]) if cita else paciente or (almacen.paciente_por_telefono(eid, tarjeta["numero"]) if tarjeta else None)
        es_ese_dia = lambda c: reglas.dia_local(c["inicio"], zona) == dia  # noqa: E731
        elegida = bool(cita and cita["estado"] in ACTIVAS and es_ese_dia(cita))  # si vino dos veces el mismo día, vale la que tocó
        ya = next((c for c in almacen.citas_de_paciente(eid, paciente["id"]) if c["estado"] == "atendida" and es_ese_dia(c)), None) if paciente else None
        if ya and not elegida:  # tocó dos veces, o el paciente ya lo había dicho en la encuesta
            cerrar_pendiente(almacen, eid, tarjeta, ahora)
            return ya, {}
        if cita and (cita["estado"] not in ACTIVAS or (cita["inicio"] > ahora and cita["estado"] != POR_CONFIRMAR and not es_ese_dia(cita))):
            cita = None  # la próxima cita confirmada es otra: no se toca
        if not (cita and es_ese_dia(cita)) and paciente:  # la que tenía ese mismo día es la que vale
            cita = next((c for c in almacen.citas_de_paciente(eid, paciente["id"]) if c["estado"] in ACTIVAS and es_ese_dia(c)), cita)
        dicha = reglas.momento_local(dia, form.get("hora", ""), zona)  # v3.46: solo si ella dijo a qué hora vino
        if dicha and dicha <= ahora:
            inicio = dicha
        elif cita and cita["inicio"] <= ahora and es_ese_dia(cita):
            inicio = cita["inicio"]
        elif dia == hoy:
            inicio = ahora.replace(second=0, microsecond=0)
        else:  # no se le pregunta la hora: el primer turno de ese día
            turnos = reglas.turnos_del_horario(dia, empresa.get("agenda") or {}, zona)
            inicio = turnos[0]["inicio"] if turnos else reglas.momento_local(dia, "09:00", zona)
        duracion = (cita["fin"] - cita["inicio"]) if cita else timedelta(
            minutes=int((empresa.get("agenda") or {}).get("duracion") or reglas.DURACION_POR_DEFECTO))
        datos = {"inicio": inicio, "fin": inicio + duracion, "sede": form.get("sede", (cita or {}).get("sede") or "").strip()[:60], "estado": "atendida"}
        if cita:
            cita = almacen.actualizar_cita(eid, cita["id"], {**datos, "reserva_vence": None}, ahora)
        else:
            paciente = paciente or almacen.crear_paciente(eid, (pedido["nombre"] or nombre)[:80], tarjeta["numero"] if tarjeta else "", ahora)
            cita = almacen.crear_cita(eid, {**datos, "paciente_id": paciente["id"], "servicio": (pedido["motivo"] or _ultimo_servicio(almacen, eid, paciente))[:120],
                                            "origen": "panel"}, ahora)
        cita = almacen.actualizar_cita(eid, cita["id"], {"avisos": {**avisos.estado_avisos(cita), "encuesta": True}}, ahora)
        cerrar_pendiente(almacen, eid, tarjeta, ahora)
        return cita, {}


def leer_pedido_guardado(texto: str, sedes_conocidas: list[str]) -> dict:
    """La tarjeta guarda el pedido como «Nombre: motivo · sede · preferencia · notas» (la sede puede faltar)."""
    nombre, _, resto = (texto or "").partition(": ")
    partes = [x.strip() for x in resto.split(" · ") if x.strip()]
    sede = next((x for x in partes[1:] if any(s.casefold() in x.casefold() or x.casefold() in s.casefold() for s in sedes_conocidas)), "")
    return {"nombre": nombre.strip(), "motivo": partes[0] if partes else "", "sede": sede if len(sede) <= 60 else "",
            "preferencia": " · ".join(x for x in partes[1:] if x != sede), "notas": ""}


def pedidos_a_agenda(almacen, empresa: dict, ahora: datetime, zona: str, dias: int = 4) -> dict:
    """v3.15: pasa a la agenda los pedidos sin confirmar de los últimos `dias` días que todavía no estén.

    «Hoy», «mañana» y los días de la semana se leen desde el día en que se hizo el pedido.
    """
    desde = ahora - timedelta(days=dias)
    conocidas = sedes(empresa) + ["Top Center", "Clínica INCOR", "INCOR", "CIES"]
    creadas, saltadas = [], []
    for t in almacen.contactos(empresa["id"], con_chat=False, limite=2000):
        if not t.get("pedido") or not t.get("pedido_fecha") or t["pedido_fecha"] < desde:
            continue
        pedido = leer_pedido_guardado(t["pedido"], conocidas)
        cita = cita_de_pedido(almacen, empresa, t["numero"], pedido, ahora, zona, desde=reglas.dia_local(t["pedido_fecha"], zona))
        (creadas if cita else saltadas).append({"nombre": pedido["nombre"] or t.get("nombre") or t["numero"],
                                                "cita": cita})
    return {"creadas": creadas, "saltadas": saltadas}


def marcar_horas_del_paciente(almacen, empresa: dict, ahora: datetime, zona: str) -> list[dict]:
    """v3.17: a las «Por confirmar» que ya estaban (anteriores a la marca), les pone `hora_del_paciente` si su
    día y hora salen del pedido guardado en la tarjeta. No mueve ni crea citas."""
    eid, marcadas = empresa["id"], []
    conocidas = sedes(empresa) + ["Top Center", "Clínica INCOR", "INCOR", "CIES"]
    for cita in almacen.citas(eid, ahora, ahora + timedelta(days=60)):
        avisos = cita.get("avisos") or {}
        if cita["estado"] != POR_CONFIRMAR or "hora_del_paciente" in avisos:
            continue
        tarjeta = almacen.contacto_por_numero(eid, cita.get("paciente_telefono", ""))
        if not tarjeta or not tarjeta.get("pedido") or not tarjeta.get("pedido_fecha"):
            continue
        pedido = leer_pedido_guardado(tarjeta["pedido"], conocidas)
        inicio, del_paciente = _cuando(empresa, pedido, reglas.dia_local(tarjeta["pedido_fecha"], zona), ahora, zona)
        marca = bool(del_paciente and inicio == cita["inicio"])
        almacen.actualizar_cita(eid, cita["id"], {"avisos": {**avisos, "hora_del_paciente": marca}}, ahora)
        if marca:
            marcadas.append(cita)
    return marcadas


def sedes(empresa: dict) -> list[str]:
    vistas = []
    for t in (empresa.get("agenda") or {}).get("turnos", []):
        if t.get("sede") and t["sede"] not in vistas:
            vistas.append(t["sede"])
    return vistas


def sede_conocida(empresa: dict, nombre: str) -> str:
    """El consultorio como está en la agenda, aunque lo nombren de otra manera («Clínica INCOR» es «INCOR»). «» si no se reconoce."""
    plano = reglas._plano(nombre or "")
    if not plano:
        return ""
    ficha = avisos.sede_de(empresa, nombre)
    for s in sedes(empresa):
        suyo = reglas._plano(s)
        if suyo in plano or plano in suyo or ficha and avisos.sede_de(empresa, s) == ficha:
            return s
    return ""


def dias_de(empresa: dict, sede: str) -> set[int]:
    return {t["dia"] for t in (empresa.get("agenda") or {}).get("turnos", []) if t.get("sede") == sede}


def es_a_pedido(empresa: dict, dia: date, sede: str) -> bool:
    """v3.50: ese día ese consultorio atiende solo a pedido y con la reserva pagada (en Sentirse Única, sábado y domingo en Top Center)."""
    conocida = sede_conocida(empresa, sede)
    return bool(conocida) and dia.weekday() in reglas.a_pedido(empresa.get("agenda") or {}).get(conocida, []) and dia.weekday() not in dias_de(empresa, conocida)


def fuera_de_sus_dias(empresa: dict, dia: date, sede: str) -> str:
    """v3.50: «» si ese consultorio atiende ese día; si no, qué días atiende, para decirlo.
    Solo en los negocios que tienen días a pedido: en los demás no cambia nada."""
    conocida = sede_conocida(empresa, sede)
    if not conocida or not reglas.a_pedido(empresa.get("agenda") or {}) or dia.weekday() in dias_de(empresa, conocida) or es_a_pedido(empresa, dia, conocida):
        return ""
    return f"{conocida} atiende solo {reglas.en_palabras(dias_de(empresa, conocida))}; el {dia:%d/%m} es {reglas.DIAS[dia.weekday()]}."


def sede_del_dia(empresa: dict, dia: date) -> str:
    """v3.50: si no dijo el consultorio y ese día atiende uno solo, es ese."""
    if not reglas.a_pedido(empresa.get("agenda") or {}):
        return ""
    ese_dia = [s for s in sedes(empresa) if dia.weekday() in dias_de(empresa, s) or es_a_pedido(empresa, dia, s)]
    return ese_dia[0] if len(ese_dia) == 1 else ""


def _proximo_dia(almacen, empresa: dict, sede: str, desde: datetime, zona: str) -> datetime | None:
    """El primer turno de ese consultorio en uno de sus días, desde ese momento."""
    dia, cfg = reglas.dia_local(desde, zona), empresa.get("agenda") or {}
    bloqueos = almacen.bloqueos(empresa["id"], dia, dia + timedelta(days=60))
    for n in range(60):
        este = dia + timedelta(days=n)
        if reglas.esta_bloqueado(este, bloqueos) or reglas.cerrado_siempre(este, cfg):
            continue
        for t in reglas.turnos_del_horario(este, cfg, zona):
            if t["sede"] == sede and t["inicio"] >= desde:
                return t["inicio"]
    return None


def leer_bloqueo(form) -> tuple[dict, dict]:
    try:
        desde = date.fromisoformat(form.get("desde", ""))
        hasta = date.fromisoformat(form.get("hasta", "") or form.get("desde", ""))
    except ValueError:
        return {}, {"bloqueo": "Elige las fechas."}
    if hasta < desde:
        return {}, {"bloqueo": "La fecha final tiene que ser igual o posterior a la inicial."}
    return {"desde": desde, "hasta": hasta, "motivo": " ".join(form.get("motivo", "").split())[:80]}, {}


# ------------------------------------------------------------------ vistas
def dias_con_agenda(almacen, empresa: dict, dias: list[date], zona: str) -> list[dict]:
    """La agenda de cada día de la lista (una semana o un día), con una sola consulta a la base."""
    desde, _ = reglas.rango_del_dia(dias[0], zona)
    _, hasta = reglas.rango_del_dia(dias[-1], zona)
    citas = almacen.citas(empresa["id"], desde, hasta)
    bloqueos = almacen.bloqueos(empresa["id"], dias[0], dias[-1])
    return [reglas.agenda_del_dia(d, empresa.get("agenda") or {}, citas, bloqueos, zona) for d in dias]


def resumen_paciente(citas: list[dict]) -> dict:
    """Cuántas citas tuvo (sin las canceladas) y cuánto pagó en total.

    Los adelantos cuentan siempre, también los de citas canceladas, porque no se devuelven.
    Lo cobrado en la cita se suma solo en las atendidas.
    """
    return {
        "citas": sum(1 for c in citas if c["estado"] != "cancelada"),
        "pagado": sum(c["adelanto"] or 0 for c in citas) + sum(c["cobrado"] or 0 for c in citas if c["estado"] == "atendida"),
    }


# ------------------------------------------------------------------ cobros y adelantos (v3.1)
def leer_cobro(form, sedes: list[str], actual: dict) -> tuple[dict, dict]:
    """El formulario de Cobros: (configuración, errores). El QR se maneja aparte (es un archivo)."""
    errores = {}
    nuevo = {"activo": form.get("activo") == "1", "qr_id": actual.get("qr_id"),
             "instrucciones": form.get("instrucciones", "").strip()[:800],
             "aviso_numero": reglas.normalizar_numero(form.get("aviso_numero", ""))}
    for campo, nombre, minimo, maximo in (("porcentaje", "El porcentaje", 1, 100), ("plazo_horas", "El plazo", 0.5, 48)):
        try:
            valor = float((form.get(campo) or "").replace(",", "."))
            if not minimo <= valor <= maximo:
                raise ValueError
            nuevo[campo] = valor
        except ValueError:
            errores[campo] = f"{nombre} va de {minimo:g} a {maximo:g}."
    if nuevo["aviso_numero"] and not 8 <= len(nuevo["aviso_numero"]) <= 15:
        errores["aviso_numero"] = "Escribe el número con código de país, por ejemplo 591 70000000."
    nuevo["valoracion"], nuevo["ubicaciones"] = {}, {}
    for i, sede in enumerate(sedes):
        texto = (form.get(f"valoracion_{i}") or "").replace(",", ".").strip()
        if texto:
            try:
                precio = float(texto)
                if precio < 0:
                    raise ValueError
                nuevo["valoracion"][sede] = precio
            except ValueError:
                errores[f"valoracion_{i}"] = "Escribe solo el precio en bolivianos, por ejemplo 250."
        ubicacion = " ".join((form.get(f"ubicacion_{i}") or "").split())[:300]
        if ubicacion:
            nuevo["ubicaciones"][sede] = ubicacion
    if nuevo["activo"] and not nuevo["valoracion"]:
        errores["activo"] = "Para que el bot agende, carga el precio de la valoración de al menos una sede."
    return nuevo, errores
