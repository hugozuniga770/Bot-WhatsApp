"""v3.27: qué pestañas ve cada negocio en su panel. Las elige el administrador en /panel (BOT-RF-100).

Una pestaña escondida tampoco se abre con su dirección (la ficha de una cita sí: también se llega desde «Hoy» y «Mes»). Los datos se siguen guardando: solo no se muestran.
"""
# clave: (nombre en el menú, endpoints de la pestaña, endpoints que se bloquean si está escondida)
VISTAS = {
    "hoy": ("Hoy", ("hoy", "pendientes", "resolver")),
    "semana": ("Agenda", ("semana", "dia")),
    "mes": ("Mes", ("mes",)),
    "clientes": ("Clientes", ("clientes", "cliente", "reactivar_bot", "etapa_cliente", "clasificar_cliente", "borrar_cliente")),
    "pacientes": ("Pacientes", ("pacientes", "paciente", "borrar_paciente")),
    "opiniones": ("Opiniones", ("opiniones",)),
    "horario": ("Horario", ("horario", "nuevo_bloqueo", "borrar_bloqueo")),
    "pagos": ("Pagos", ("pagos", "cobros")),
    "credito": ("Crédito", ("credito", "guardar_saldo", "guardar_modelo")),
    "solicitudes": ("Pedir un cambio", ("solicitudes",)),
}
# las que hacen marcar la pestaña como actual, además de las propias
DENTRO_DE = {"semana": ("nueva_cita", "cita"), "hoy": ("solicitudes", "preguntar")}
CON_DINERO = ("pagos", "credito")  # v3.28: lo que no ve un asistente si el administrador así lo eligió
ACCIONES_CON_DINERO = ("archivo", "aprobar_pago", "rechazar_pago")
CON_RECORDATORIOS = ("hoy", "solicitudes")  # solo existen si el negocio tiene activados los recordatorios


def existentes(empresa: dict) -> list[str]:
    """Las pestañas que este negocio podría ver, según lo que tiene activado."""
    cfg = (empresa or {}).get("recordatorios") or {}
    return [v for v in VISTAS if (v not in CON_RECORDATORIOS or cfg.get("activo")) and (v != "opiniones" or cfg.get("automatico"))]


def visibles(empresa: dict) -> list[str]:
    ocultas = (empresa or {}).get("vistas_ocultas") or []
    return [v for v in existentes(empresa) if v not in ocultas] or ["semana"]


def bloqueada(empresa: dict, endpoint: str) -> bool:
    """Si `endpoint` (sin el prefijo «negocio.») es de una pestaña que el administrador escondió."""
    ven = visibles(empresa)
    if endpoint == "dia" and "mes" in ven:  # cada fecha del mes abre su día
        return False
    return any(endpoint in VISTAS[v][1] for v in existentes(empresa) if v not in ven)


def pestanas(empresa: dict, endpoint: str) -> list[tuple[str, str, bool]]:
    """[(endpoint, nombre, es la actual)] para el menú. «Pedir un cambio» es un botón dentro de «Hoy», salvo que «Hoy» no se vea."""
    ven = visibles(empresa)
    return [(suyos[0], nombre, endpoint in suyos + (DENTRO_DE.get(v, ()) if not (v == "hoy" and endpoint == "solicitudes" and "hoy" not in ven) else ()))
            for v, (nombre, suyos) in VISTAS.items() if v in ven and not (v == "solicitudes" and "hoy" in ven)]


# v3.45: en el panel con los colores del negocio, el menú va abajo, como en una app: lo de todos los días a la vista y lo demás en «Más»
PRINCIPALES = ("hoy", "semana", "preguntar", "pacientes")


def menu(empresa: dict, endpoint: str) -> dict:
    """{«principales»: [(clave, endpoint, nombre, es la actual)], «otras»: [(endpoint, nombre, es la actual)]}."""
    todas = {e: (n, actual) for e, n, actual in pestanas(empresa, endpoint)}
    if empresa.get("preguntas_duena"):
        if endpoint == "preguntar" and "hoy" in todas:
            todas["hoy"] = (todas["hoy"][0], False)
        todas["preguntar"] = ("Mi bot", endpoint == "preguntar")
    if "semana" in todas and "mes" in todas:  # v3.46: el mes se elige dentro de «Agenda»
        todas["semana"] = (todas["semana"][0], todas["semana"][1] or todas.pop("mes")[1])
        todas.pop("mes", None)
    return {"principales": [(e, e, *todas[e]) for e in PRINCIPALES if e in todas],
            "otras": [(e, *v) for e, v in todas.items() if e not in PRINCIPALES]}
