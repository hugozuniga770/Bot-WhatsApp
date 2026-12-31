"""Panel de cada negocio (/negocio): la agenda que usan la dueña y su asistente (v3.0).

Cada usuario entra con su usuario y contraseña y ve SOLO su empresa: todas las
consultas usan g.empresa["id"]. No ve llaves, créditos ni otras empresas (eso es
del panel de administración).
"""
from datetime import date, datetime, timedelta
from functools import wraps
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from flask import (Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, session,
                   url_for)

from . import agenda as A
from . import avisos as V
from . import clientes as K
from . import empresas as E
from . import pendientes as P
from . import app_android, huella, marca, preguntas, reglas, retomar, tablero
from . import encuesta as Q
from . import solicitudes as S
from . import vistas as W
from .formato import telefono
from .app import ctx
from .notificaciones import es_de, leer_suscripcion
from .sesiones import texto_plan
from .seguridad import Limitador, exigir_csrf, ip_cliente, token_csrf

negocio = Blueprint("negocio", __name__, url_prefix="/negocio")


def limitador() -> Limitador:
    return current_app.extensions.setdefault("limitador_negocio", Limitador())


def requiere_usuario(vista):
    """Exige un usuario activo de una empresa. Si tiene una contraseña temporal, lo manda a cambiarla."""
    @wraps(vista)
    def envoltura(*args, **kwargs):
        c = ctx()
        if session.get("usuario_id") and request.cookies.get(huella.COOKIE):  # v3.45: con huella, se vuelve a pedir si pasó un rato
            visto, momento = session.get("visto") or 0, int(c.ahora().timestamp())
            if momento - visto > huella.SIN_USAR.total_seconds():
                session.pop("usuario_id")
            elif momento - visto > 300:
                session["visto"] = momento
        usuario = c.almacen.usuario(session["usuario_id"]) if session.get("usuario_id") else None
        if not usuario or not usuario["activo"]:
            session.pop("usuario_id", None)
            return redirect(url_for("negocio.entrar", siguiente=request.path))
        if request.method == "POST":
            exigir_csrf()
        g.usuario = usuario
        g.empresa = c.almacen.empresa(usuario["empresa_id"])
        if usuario["debe_cambiar"] and request.endpoint != "negocio.clave":
            return redirect(url_for("negocio.clave"))
        g.sin_dinero = bool(g.empresa.get("asistente_sin_dinero") and usuario["rol"] == "asistente")
        if g.sin_dinero:  # v3.28: solo para esta persona
            g.empresa = {**g.empresa, "vistas_ocultas": [*(g.empresa.get("vistas_ocultas") or []), *W.CON_DINERO]}
            if request.endpoint.removeprefix("negocio.") in W.ACCIONES_CON_DINERO:
                abort(403)
        if W.bloqueada(g.empresa, request.endpoint.removeprefix("negocio.")):  # v3.27: la escondió el administrador
            return redirect(_portada(g.empresa))
        return vista(*args, **kwargs)
    return envoltura


def _sin_tocar_dinero(form, cita: dict | None = None):
    """v3.28: quien no ve dinero tampoco cambia el adelanto que ya estaba anotado."""
    if not g.sin_dinero:
        return form
    adelanto = (cita or {}).get("adelanto")
    return {**form.to_dict(), "adelanto": f"{adelanto:g}" if adelanto else ""}


def _zona() -> str:
    return ctx().config.zona_horaria


def _hoy() -> date:
    return reglas.dia_local(ctx().ahora(), _zona())


def _fecha(texto: str, por_defecto: date) -> date:
    try:
        return date.fromisoformat(texto)
    except (TypeError, ValueError):
        return por_defecto


def _cita_o_404(cid: int) -> dict:
    return ctx().almacen.cita(g.empresa["id"], cid) or abort(404)


def _paciente_o_404(pid: int) -> dict:
    return ctx().almacen.paciente(g.empresa["id"], pid) or abort(404)


# ------------------------------------------------------------------ acceso
@negocio.route("/entrar", methods=["GET", "POST"])
def entrar():
    error = None
    if request.method == "POST":
        exigir_csrf()
        ip = ip_cliente()
        c = ctx()
        if limitador().bloqueado(ip):
            error = "Demasiados intentos. Espera 15 minutos y vuelve a probar."
        else:
            usuario = A.autenticar(c.almacen, request.form.get("usuario", ""), request.form.get("clave", ""), c.ahora())
            if usuario:
                limitador().limpiar(ip)
                empresa = _abrir_sesion(usuario)
                return _recordar_marca(redirect(url_for(".clave") if usuario["debe_cambiar"] else _siguiente(empresa)), empresa["slug"])
            limitador().fallo(ip)
            error = "Usuario o contraseña incorrectos."
    return render_template("negocio/acceso.html", modo="entrar", error=error, errores={}, siguiente=request.args.get("siguiente", ""),
                           con_huella=bool(request.cookies.get(huella.COOKIE))), (401 if error else 200)


def _abrir_sesion(usuario: dict) -> dict:
    """Deja la sesión abierta y devuelve la empresa."""
    admin = session.get("admin")  # v3.12.1: no cierra el panel del admin en el mismo navegador
    session.clear()
    if admin:
        session["admin"] = True
    session["usuario_id"], session["visto"] = usuario["id"], int(ctx().ahora().timestamp())
    session.permanent = True
    token_csrf()
    return ctx().almacen.empresa(usuario["empresa_id"])


def _siguiente(empresa: dict) -> str:
    siguiente = request.args.get("siguiente", "")
    return siguiente if siguiente.startswith("/negocio") else _portada(empresa)


def _galleta(respuesta, nombre: str, valor: str):
    respuesta.set_cookie(nombre, valor, max_age=400 * 86400, httponly=True, samesite="Lax", secure=ctx().config.cookie_segura, path="/negocio")
    return respuesta


def _recordar_marca(respuesta, slug: str):
    """v3.45: para que la pantalla de entrar ya salga con los colores de su negocio."""
    return _galleta(respuesta, marca.COOKIE, slug)


# ------------------------------------------------------------------ huella (v3.45)
def _sitio() -> tuple[str, str]:
    """(dominio, origen) del panel. El de Render si está puesto: el navegador firma con esa dirección."""
    origen = ctx().config.url_publica or request.url_root.rstrip("/")
    return urlsplit(origen).hostname or "", origen


def _guardar_reto(reto: str) -> None:
    session["reto"] = [reto, int(ctx().ahora().timestamp())]


def _tomar_reto() -> str:
    """Cada reto sirve una vez y por pocos minutos."""
    reto, desde = session.pop("reto", None) or ("", 0)
    return reto if ctx().ahora().timestamp() - desde <= huella.VIGENCIA.total_seconds() else ""


@negocio.post("/huella/opciones")
@requiere_usuario
def huella_opciones():
    opciones, reto = huella.para_activar(ctx().almacen, g.usuario, _sitio()[0], g.empresa.get("nombre") or "Agenda")
    _guardar_reto(reto)
    return jsonify(opciones)


@negocio.post("/huella")
@requiere_usuario
def activar_huella():
    reto = _tomar_reto()
    if not reto or not huella.activar(ctx().almacen, g.usuario, request.get_json(silent=True), reto, *_sitio(), ctx().ahora()):
        return jsonify(error="No se pudo activar la huella."), 400
    session["visto"] = int(ctx().ahora().timestamp())
    return _galleta(jsonify(ok=True), huella.COOKIE, "1")


@negocio.post("/huella/quitar")
@requiere_usuario
def quitar_huella():
    for h in ctx().almacen.huellas_de(g.usuario["id"]):
        ctx().almacen.borrar_huella(h["credencial"])
    flash("Listo, ahora se entra solo con la contraseña.", "ok")
    respuesta = redirect(url_for(".clave"))
    respuesta.delete_cookie(huella.COOKIE, path="/negocio")
    return respuesta


@negocio.post("/huella/entrar/opciones")
def huella_para_entrar():
    exigir_csrf()
    opciones, reto = huella.para_entrar(_sitio()[0])
    _guardar_reto(reto)
    return jsonify(opciones)


@negocio.post("/huella/entrar")
def entrar_con_huella():
    exigir_csrf()
    c, ip, reto = ctx(), ip_cliente(), _tomar_reto()
    if limitador().bloqueado(ip):
        return jsonify(error="Demasiados intentos. Espera 15 minutos y vuelve a probar."), 429
    usuario = huella.entrar(c.almacen, request.get_json(silent=True), reto, *_sitio(), c.ahora()) if reto else None
    if not usuario:
        limitador().fallo(ip)
        return jsonify(error="No reconocimos esa huella. Entra con tu contraseña."), 401
    limitador().limpiar(ip)
    empresa = _abrir_sesion(usuario)
    return _galleta(_recordar_marca(jsonify(ir=_siguiente(empresa)), empresa["slug"]), huella.COOKIE, "1")


# ------------------------------------------------------------------ colores de cada negocio (v3.45)
def marca_actual() -> dict | None:
    """El estilo de quien está mirando: el de su negocio, o el del último que entró en este celular."""
    if g.get("empresa"):
        return marca.de(g.empresa)
    slug = request.args.get("negocio") or request.cookies.get(marca.COOKIE)
    return marca.de(ctx().almacen.empresa_por_slug(slug)) if slug else None


@negocio.get("/marca/<slug>.css")
def estilo(slug):
    m = marca.de(ctx().almacen.empresa_por_slug(slug)) or abort(404)
    return current_app.response_class(marca.css(m), mimetype="text/css")


@negocio.get("/icono.png")
def icono():
    """El ícono de las notificaciones: el del negocio de este celular."""
    m = marca_actual()
    return redirect((m or {}).get("icono") or url_for("static", filename="icono-192.png"))


@negocio.post("/salir")
@requiere_usuario
def salir():
    session.pop("usuario_id", None)
    return redirect(url_for(".entrar"))


@negocio.route("/clave", methods=["GET", "POST"])
@requiere_usuario
def clave():
    errores = {}
    if request.method == "POST":
        errores = A.cambiar_clave(ctx().almacen, g.usuario, request.form.get("actual", ""),
                                  request.form.get("nueva", ""), request.form.get("repetida", ""))
        if not errores:
            flash("Listo, tu contraseña quedó cambiada.", "ok")
            return redirect(url_for(".semana") if "semana" in W.visibles(g.empresa) else _portada(g.empresa))
    return render_template("negocio/acceso.html", modo="clave", errores=errores, error=None, huellas=len(ctx().almacen.huellas_de(g.usuario["id"])))


# ------------------------------------------------------------------ agenda
def _portada(empresa: dict) -> str:
    """Lo primero que se ve al entrar: «Hoy» si está activado, y si no la primera pestaña que puede ver."""
    return url_for("negocio." + W.VISTAS[W.visibles(empresa)[0]][1][0])


@negocio.get("/")
def inicio():
    """También es donde abre la app, que dice de qué negocio es: así la primera pantalla ya sale con sus colores."""
    respuesta = _a_la_portada()
    slug = request.args.get("negocio", "")
    return _recordar_marca(respuesta, slug) if slug and ctx().almacen.empresa_por_slug(slug) else respuesta


@requiere_usuario
def _a_la_portada():
    return redirect(_portada(g.empresa))


@negocio.get("/semana")
@requiere_usuario
def semana():
    dia = _fecha(request.args.get("d", ""), _hoy())
    dias = reglas.semana_de(dia)
    return render_template("negocio/agenda.html", vista="semana", dias=A.dias_con_agenda(ctx().almacen, g.empresa, dias, _zona()),
                           hoy=_hoy(), anterior=dias[0] - timedelta(days=7), siguiente=dias[0] + timedelta(days=7))


@negocio.get("/dia")
@requiere_usuario
def dia():
    d = _fecha(request.args.get("d", ""), _hoy())
    return render_template("negocio/agenda.html", vista="dia", dias=A.dias_con_agenda(ctx().almacen, g.empresa, [d], _zona()),
                           hoy=_hoy(), anterior=d - timedelta(days=1), siguiente=d + timedelta(days=1))


@negocio.get("/mes")
@requiere_usuario
def mes():
    hoy = _hoy()
    try:
        anio, m = (int(x) for x in request.args.get("m", "").split("-"))
        date(anio, m, 1)
    except ValueError:
        anio, m = hoy.year, hoy.month
    semanas = reglas.cuadricula_mes(anio, m)
    todos = [d for s in semanas for d in s]
    por_dia = {a["dia"]: a for a in A.dias_con_agenda(ctx().almacen, g.empresa, todos, _zona())}
    anterior = date(anio - (m == 1), (m - 2) % 12 + 1, 1)
    siguiente = date(anio + (m == 12), m % 12 + 1, 1)
    return render_template("negocio/mes.html", semanas=semanas, por_dia=por_dia, anio=anio, mes=m, hoy=hoy,
                           anterior=anterior, siguiente=siguiente)


# ------------------------------------------------------------------ hoy, solicitudes y crédito (v3.26)
def _solo_si_activo() -> None:
    if not P.config(g.empresa)["activo"]:
        abort(404)


def _para_resolver(citas: list[dict], volver: str) -> dict:
    """Lo que usan los botones de cada paciente (plantilla `_resolver.html`)."""
    c = ctx()
    comentarios = {t: (c.almacen.contacto_por_numero(g.empresa["id"], t) or {}).get("notas") or ""
                   for t in {x["paciente_telefono"] for x in citas if x.get("paciente_telefono")}}
    return {"comentarios": comentarios, "sedes": A.sedes(g.empresa), "encuesta": P.config(g.empresa)["automatico"], "hoy": _hoy(),
            "ahora": c.ahora(), "vivas": P.VIVAS, "avisa": V.config(g.empresa)["activo"], "volver": volver,
            "sin_dia": A.sin_dia}


def _pendientes() -> dict:
    """Quién espera respuesta, qué falta confirmar o cobrar, y quién quedó solo como «Ya le confirmé»."""
    c = ctx()
    p = P.lista(c.almacen, g.empresa, c.ahora(), _zona())
    if g.sin_dinero:
        p["pagos"] = []
    sin_escribir, sin_cerrar = [i for i in p["escribir"] if not i["escrito"]], P.sin_cerrar(c.almacen, g.empresa, c.ahora())
    ya_estan = {i["numero"] for i in p["escribir"] + sin_cerrar} | {x.get("paciente_telefono") for x in p["confirmar"]}
    return {"p": p, "llamar": [i for i in sin_escribir if i["tipo"] == "espera"],
            "por_venir": [i for i in sin_escribir if i["tipo"] == "pedido"] + P.sin_dia(c.almacen, g.empresa, c.ahora(), ya_estan),
            "escritos": [i for i in p["escribir"] if i["escrito"]], "sin_cerrar": sin_cerrar}


@negocio.get("/hoy")
@requiere_usuario
def hoy():
    """v3.42: solo quienes vienen ese día (hoy, o el que se elija con las flechas). Lo demás está en «Pendientes»."""
    _solo_si_activo()
    c, eid = ctx(), g.empresa["id"]
    dia = _fecha(request.args.get("d", ""), _hoy())
    desde, hasta = reglas.rango_del_dia(dia, _zona())
    citas = [x for x in c.almacen.citas(eid, desde, hasta) if reglas.dia_local(x["inicio"], _zona()) == dia and not A.sin_dia(x)]
    x = _pendientes()
    return render_template("negocio/hoy.html", dia=dia, citas=citas, anterior=dia - timedelta(days=1), siguiente=dia + timedelta(days=1),
                           pendientes=len(x["llamar"]) + len(x["por_venir"]) + len(x["escritos"]) + len(x["p"]["confirmar"]) + len(x["p"]["pagos"]) + len(x["sin_cerrar"]),
                           abiertas=len(c.almacen.solicitudes(eid, None, S.ABIERTAS)), con_solicitudes="solicitudes" in W.visibles(g.empresa),
                           clave_push=c.notificador.clave_publica,
                           **_para_resolver(citas, url_for(".hoy", d=dia.isoformat()) if dia != _hoy() else url_for(".hoy")))


@negocio.get("/pendientes")
@requiere_usuario
def pendientes():
    """v3.42: los que esperan una respuesta, vengan o no hoy."""
    _solo_si_activo()
    c, x = ctx(), _pendientes()
    en_curso: dict = {}  # la cita que ya tiene cada persona de la lista: «Ya la agendé» la mueve
    for cita in c.almacen.citas(g.empresa["id"], c.ahora() - timedelta(days=1), c.ahora() + timedelta(days=60)):
        en_curso.setdefault(cita.get("paciente_telefono"), []).append(cita)
    for i in x["llamar"] + x["por_venir"] + x["escritos"]:
        i["sede"] = A.leer_pedido_guardado(i["pedido"], A.sedes(g.empresa))["sede"]
        i["en_curso"] = i["cita"] or A.cita_en_curso(en_curso.get(i["numero"], []), c.ahora())
    return render_template("negocio/pendientes.html", **x, **_para_resolver(x["p"]["confirmar"], url_for(".pendientes")))


@negocio.post("/hoy/<accion>")
@requiere_usuario
def resolver(accion):
    """v3.41: lo que la dueña resuelve desde «Hoy»: «Ya la agendé», «Ya vino», «Canceló», «No vino», un comentario, o quitarlo de la lista."""
    _solo_si_activo()
    c = ctx()
    eid, ahora, form = g.empresa["id"], c.ahora(), request.form
    cita = _cita_o_404(int(form["cita"])) if form.get("cita", "").isdigit() else None
    numero = (cita or {}).get("paciente_telefono") or ""
    tarjeta = _contacto_o_404(int(form["contacto"])) if form.get("contacto", "").isdigit() else \
        c.almacen.contacto_por_numero(eid, numero) if numero else None
    if not cita and not tarjeta or cita and tarjeta and tarjeta["numero"] != numero:
        abort(404)
    nombre = cita["paciente_nombre"] if cita else K.nombre_de(tarjeta) or telefono(tarjeta["numero"])
    if not cita and accion in ("agendar", "vino") and (paciente := c.almacen.paciente_por_telefono(eid, tarjeta["numero"])):
        cita = A.cita_en_curso(c.almacen.citas_de_paciente(eid, paciente["id"]), ahora)
    destino = form.get("volver") or ""
    volver = redirect(destino if destino.split("?")[0] in (url_for(".hoy"), url_for(".pendientes")) else url_for(".hoy"))
    if accion == "comentario":
        if not tarjeta and not numero:
            abort(404)
        tarjeta = tarjeta or c.almacen.anotar_contacto(eid, numero, ahora)
        texto = S.limpiar(form.get("comentario", ""))[:2000]
        c.almacen.actualizar_contacto(eid, tarjeta["id"], {"notas": texto})
        flash(f"Comentario de {nombre} {'guardado' if texto else 'borrado'}.", "ok")
    elif accion == "quitar":
        A.cerrar_pendiente(c.almacen, eid, tarjeta, ahora)
        flash(f"{nombre} ya no sale en la lista.", "ok")
    elif accion in ("cancelo", "falto"):
        if not cita:
            abort(404)
        if cita["estado"] not in P.VIVAS:
            flash(f"La cita de {nombre} ya estaba como «{reglas.ESTADOS_CITA[cita['estado']]}».", "error")
        elif accion == "falto" and cita["inicio"] > ahora:
            flash(f"La cita de {nombre} todavía no llegó. Si no va a venir, usa «Canceló».", "error")
        else:
            A.cambiar_estado(c.almacen, eid, cita, "cancelada" if accion == "cancelo" else "no_asistio", form, ahora)
            A.cerrar_pendiente(c.almacen, eid, tarjeta, ahora)
            flash(f"Anotado: {nombre} {'canceló' if accion == 'cancelo' else 'no vino a'} su cita del {R.texto_dia(cita['inicio'], _zona())}.", "ok")
    elif accion in ("agendar", "vino"):
        hacer = A.agendar_desde_hoy if accion == "agendar" else A.vino_desde_hoy
        nueva, errores = hacer(c.almacen, g.empresa, tarjeta, cita, nombre, form, ahora, _zona())
        if errores:
            flash(f"{nombre}: {' '.join(errores.values())}", "error")
            return volver
        dia = R.texto_dia(nueva["inicio"], _zona())
        if accion == "agendar":
            flash(f"La cita de {nombre} quedó para el {dia} a las {nueva['inicio'].astimezone(ZoneInfo(_zona())):%H:%M}.", "ok")
        else:
            pronto = P.config(g.empresa)["automatico"] and ahora - nueva["inicio"] <= timedelta(days=A.DIAS_ENCUESTA)
            flash(f"Anotado: {nombre} vino el {dia}." + (" El bot le pregunta cómo le fue." if pronto else ""), "ok")
    else:
        abort(404)
    return volver


@negocio.route("/preguntar", methods=["GET", "POST"])
@requiere_usuario
def preguntar():
    """v3.35 y v3.45: el chat con el bot. Lo que le avisa y le pregunta a la dueña (solo lo ve ella) y las preguntas por la agenda."""
    if not g.empresa.get("preguntas_duena"):
        abort(404)
    c, duena = ctx(), g.usuario["rol"] == "dueno"
    if request.method == "POST":
        if texto := request.form.get("texto", "").strip():
            c.servicios.conversar(g.empresa, texto, c.ahora(), duena)
        else:
            flash("Escribe tu pregunta.", "error")
        return redirect(url_for(".preguntar") + "#ultimo")
    chat = [m for m in g.empresa.get("chat_app") or [] if duena or not m.get("privado")]
    if not chat and not g.empresa.get("chat_app"):  # lo último que preguntó antes de la v3.45
        for t in (g.empresa.get("preguntas") or [])[-1:]:
            chat = [{"de": "yo", "texto": t["pregunta"], "fecha": t["fecha"]}, {"de": "bot", "texto": t["respuesta"], "fecha": t["fecha"], "personas": t.get("personas")}]
    chat = [{**m, "cuando": datetime.fromisoformat(m["fecha"]), "personas": m.get("personas") or []} for m in chat]
    if chat:  # los botones de escribir, solo en lo último: los de antes ya se usaron
        chat[-1]["personas"] = [{**p, "cita": c.almacen.cita(g.empresa["id"], p["cita"]) if p["cita"] else None} for p in chat[-1]["personas"]]
    return render_template("negocio/preguntar.html", chat=chat, largo=preguntas.LARGO, clave_push=c.notificador.clave_publica)


@negocio.route("/solicitudes", methods=["GET", "POST"])
@requiere_usuario
def solicitudes():
    """Lo que el negocio le pide a quien administra el bot. Pedir no cambia nada solo."""
    _solo_si_activo()
    c = ctx()
    error, texto = None, ""
    if request.method == "POST":
        texto = S.limpiar(request.form.get("texto", ""))
        if len(texto) < 5:
            error = "Escribe qué necesitas."
        else:
            s = c.servicios.crear_solicitud(g.empresa, g.usuario["nombre"], texto, request.form.get("urgente") == "1", "panel", c.ahora())
            flash(f"Enviada: es tu solicitud n.º {s['id']}. Aquí ves cuándo está lista.", "ok")
            return redirect(url_for(".solicitudes"))
    return render_template("negocio/solicitudes.html", solicitudes=c.almacen.solicitudes(g.empresa["id"], 50), estados=S.ESTADOS,
                           error=error, texto=texto, maximo=S.LARGO_MAXIMO)


@negocio.post("/notificaciones")
@requiere_usuario
def notificaciones():
    """Guarda (o quita) este celular para recibir los avisos del negocio, o dice si ya los recibe."""
    c = ctx()
    datos = request.get_json(silent=True) or {}
    suscripcion = leer_suscripcion(datos.get("suscripcion") if isinstance(datos, dict) else None)
    if not suscripcion:
        return jsonify(error="El navegador mandó una suscripción que no se reconoce."), 400
    propia = es_de(c.almacen, suscripcion["endpoint"], g.empresa["id"], g.usuario["id"])
    if datos.get("consultar"):
        return jsonify(activa=propia)
    if not datos.get("activa"):
        if propia:
            c.almacen.borrar_suscripcion(suscripcion["endpoint"])
        return jsonify(ok=True)
    c.almacen.guardar_suscripcion(g.empresa["id"], g.usuario["id"], suscripcion["endpoint"], suscripcion, c.ahora())
    c.ejecutar(c.notificador.enviar, suscripcion, "Notificaciones activadas", "Aquí te avisamos cuando un paciente te necesite.", P.ENLACE)
    return jsonify(ok=True)


@negocio.get("/opiniones")
@requiere_usuario
def opiniones():
    """v3.27: las notas y lo que contaron los pacientes después de sus citas."""
    todas = ctx().almacen.seguimientos(g.empresa["id"])
    return render_template("negocio/opiniones.html", puntuacion=Q.puntuacion(todas), google=P.config(g.empresa)["google"],
                           opiniones=[s for s in todas if s["nota"] or s["comentario"] or s["motivo"]][:100])


@negocio.get("/credito")
@requiere_usuario
def credito():
    """Cuánto saldo de Claude queda, para cuántos días, y qué inteligencia usa el bot."""
    c = ctx()
    r = tablero.resumen(g.empresa, c.almacen, c.ahora(), _zona())
    cr, dias = r["credito"], {}
    if cr["estado"] in ("ok", "poco"):
        uso = c.almacen.uso(g.empresa["id"], _hoy() - timedelta(days=7))
        actual = g.empresa.get("modelo") or reglas.MODELO_POR_DEFECTO
        dias = {m: cr["dias"] if m == actual else reglas.dias_con_modelo(cr["restante"], uso, _hoy(), m) for m, _, _ in reglas.MODELOS}
    return render_template("negocio/credito.html", r=r, cr=cr, dias=dias, modelo=g.empresa.get("modelo") or reglas.MODELO_POR_DEFECTO)


def _solo_dueno() -> bool:
    if g.usuario["rol"] == "dueno":
        return True
    flash("Esto lo cambia la dueña o el dueño.", "error")
    return False


@negocio.post("/credito/saldo")
@requiere_usuario
def guardar_saldo():
    c = ctx()
    if not _solo_dueno():
        return redirect(url_for(".credito"))
    valor = request.form.get("saldo_usd", "").strip().replace(",", ".")
    errores = reglas.errores_de_formato({"saldo_usd": valor})
    if errores or not valor:
        flash(errores.get("saldo_usd", "Escribe cuántos dólares tiene la cuenta."), "error")
    else:
        c.almacen.actualizar_empresa(g.empresa["id"], {"saldo_usd": float(valor), "saldo_desde": _hoy().isoformat()}, c.ahora())
        c.almacen.registrar_evento(g.empresa["id"], "saldo", f"{g.usuario['nombre']} actualizó el saldo a USD {float(valor):.2f}.", c.ahora())
        flash("Saldo guardado. La cuenta de días empieza de nuevo desde hoy.", "ok")
    return redirect(url_for(".credito"))


@negocio.post("/credito/modelo")
@requiere_usuario
def guardar_modelo():
    c = ctx()
    if not _solo_dueno():
        return redirect(url_for(".credito"))
    nombres = {clave: nombre for clave, nombre, _ in reglas.MODELOS}
    modelo = request.form.get("modelo", "")
    if modelo not in nombres:
        flash("Elige una de las opciones.", "error")
    elif modelo != g.empresa.get("modelo"):
        c.almacen.actualizar_empresa(g.empresa["id"], {"modelo": modelo, **E.precios_por_modelo(g.empresa, {"modelo": modelo})}, c.ahora())
        c.almacen.registrar_evento(g.empresa["id"], "modelo", f"{g.usuario['nombre']} cambió la inteligencia del bot a {nombres[modelo]}.", c.ahora())
        flash(f"Listo: desde el próximo mensaje el bot responde con {nombres[modelo]}.", "ok")
    return redirect(url_for(".credito"))


# ------------------------------------------------------------------ citas
@negocio.route("/citas/nueva", methods=["GET", "POST"])
@requiere_usuario
def nueva_cita():
    c = ctx()
    errores, valores = {}, request.args
    if request.method == "POST":
        cita, errores = A.guardar_cita(c.almacen, g.empresa, _sin_tocar_dinero(request.form), c.ahora(), _zona())
        if not errores:
            flash(f"Cita guardada: {cita['paciente_nombre']}.", "ok")
            return redirect(url_for(".dia", d=reglas.dia_local(cita["inicio"], _zona()).isoformat()))
        valores = request.form
    paciente = None
    if valores.get("paciente_id", "").isdigit():
        paciente = c.almacen.paciente(g.empresa["id"], int(valores["paciente_id"]))
    return render_template("negocio/cita.html", cita=None, paciente=paciente, valores=valores, errores=errores,
                           sedes=A.sedes(g.empresa), hoy=_hoy())


@negocio.route("/citas/<int:cid>", methods=["GET", "POST"])
@requiere_usuario
def cita(cid):
    c = ctx()
    actual = _cita_o_404(cid)
    errores, valores = {}, None
    if request.method == "POST":
        cambiada, errores = A.guardar_cita(c.almacen, g.empresa, _sin_tocar_dinero(request.form, actual), c.ahora(), _zona(), cita=actual)
        if not errores:
            flash("Cita actualizada.", "ok")
            return redirect(url_for(".cita", cid=cid))
        valores = request.form
    comprobante = c.almacen.archivo(g.empresa["id"], actual["comprobante_id"]) if actual.get("comprobante_id") else None
    return render_template("negocio/cita.html", cita=actual, paciente=None, valores=valores, errores=errores,
                           comprobante_pdf=bool(comprobante) and reglas.tipo_de_archivo(comprobante["datos"]) == "application/pdf",
                           sedes=A.sedes(g.empresa), hoy=_hoy())


@negocio.post("/citas/<int:cid>/estado")
@requiere_usuario
def estado_cita(cid):
    c = ctx()
    actual = _cita_o_404(cid)
    estado = request.form.get("estado", "")
    _, errores = A.cambiar_estado(c.almacen, g.empresa["id"], actual, estado, request.form, c.ahora(), sin_dinero=g.sin_dinero)
    if errores:
        flash(" ".join(errores.values()), "error")
    else:
        flash(f"La cita quedó como «{reglas.ESTADOS_CITA[estado]}».", "ok")
    return redirect(url_for(".cita", cid=cid))


# ------------------------------------------------------------------ pacientes
@negocio.route("/pacientes", methods=["GET", "POST"])
@requiere_usuario
def pacientes():
    c = ctx()
    errores, valores = {}, None
    if request.method == "POST":
        paciente, errores = A.guardar_paciente(c.almacen, g.empresa["id"], request.form, c.ahora())
        if not errores:
            flash(f"Paciente agregado: {paciente['nombre']}.", "ok")
            return redirect(url_for(".paciente", pid=paciente["id"]))
        valores = request.form
    buscar = request.args.get("q", "")
    return render_template("negocio/pacientes.html", pacientes=c.almacen.pacientes(g.empresa["id"], buscar),
                           buscar=buscar, errores=errores, valores=valores)


@negocio.route("/pacientes/<int:pid>", methods=["GET", "POST"])
@requiere_usuario
def paciente(pid):
    c = ctx()
    actual = _paciente_o_404(pid)
    errores, valores = {}, None
    if request.method == "POST":
        actual_nuevo, errores = A.guardar_paciente(c.almacen, g.empresa["id"], request.form, c.ahora(), paciente_id=pid)
        if not errores:
            flash("Datos del paciente guardados.", "ok")
            return redirect(url_for(".paciente", pid=pid))
        valores = request.form
    citas = c.almacen.citas_de_paciente(g.empresa["id"], pid)
    return render_template("negocio/paciente.html", paciente=actual, citas=citas, resumen=A.resumen_paciente(citas),
                           seguimientos={s["cita_id"]: {**s, "plan": plan[:1].upper() + plan[1:] if (plan := texto_plan(s, not g.sin_dinero)) else ""}
                                         for s in c.almacen.seguimientos(g.empresa["id"], pid)},
                           errores=errores, valores=valores)


@negocio.post("/pacientes/<int:pid>/borrar")
@requiere_usuario
def borrar_paciente(pid):
    actual = _paciente_o_404(pid)
    ctx().almacen.borrar_paciente(g.empresa["id"], pid)
    flash(f"Se borró a {actual['nombre']} y sus citas.", "ok")
    return redirect(url_for(".pacientes"))


# ------------------------------------------------------------------ clientes (v3.5)
def _contacto_o_404(cid: int) -> dict:
    return ctx().almacen.contacto(g.empresa["id"], cid) or abort(404)


@negocio.get("/clientes")
@requiere_usuario
def clientes():
    """Una tarjeta por persona que escribió, ordenadas por la última conversación."""
    c = ctx()
    eid = g.empresa["id"]
    etapa = request.args.get("etapa", "")
    etapa = etapa if etapa in K.ETAPAS or etapa == "pedidos" else ""
    buscar = request.args.get("q", "").strip()[:60]
    citas = c.almacen.citas_por_telefono(eid, c.ahora())
    pausas = c.almacen.pausas_activas(eid, c.ahora())
    tarjetas = [{**t, "pausado_hasta": pausas.get(t["numero"])}
                for t in K.para_mostrar(c.almacen.contactos(eid, buscar=buscar), citas)]
    cuenta: dict = {}
    for t in tarjetas:
        cuenta[t["etapa_visible"]] = cuenta.get(t["etapa_visible"], 0) + 1
    pedidos = sum(1 for t in tarjetas if t.get("pedido"))
    if etapa == "pedidos":
        tarjetas = sorted([t for t in tarjetas if t.get("pedido")], key=lambda t: t["pedido_fecha"] or t["creado"], reverse=True)
    elif etapa:
        tarjetas = [t for t in tarjetas if t["etapa_visible"] == etapa]
    return render_template("negocio/clientes.html", tarjetas=tarjetas, etapas=K.contar(cuenta), etapa=etapa, buscar=buscar,
                           total=sum(cuenta.values()), pedidos=pedidos)


@negocio.route("/clientes/<int:cid>", methods=["GET", "POST"])
@requiere_usuario
def cliente(cid):
    c = ctx()
    eid = g.empresa["id"]
    actual = _contacto_o_404(cid)
    if request.method == "POST":
        etapa = request.form.get("etapa", "")
        cambios = {"nombre": request.form.get("nombre", "").strip()[:80],
                   "interes": request.form.get("interes", "").strip()[:80],
                   "notas": request.form.get("notas", "").strip()[:2000]}
        if etapa in K.ETAPAS and etapa != K.etapa_efectiva(actual, c.almacen.citas_por_telefono(eid, c.ahora())):
            cambios.update(K.cambios_por_etapa_manual(etapa))
        elif etapa == "auto":
            cambios.update(etapa_manual=False, por_clasificar=bool(actual.get("extracto")))
        c.almacen.actualizar_contacto(eid, cid, cambios)
        flash("Tarjeta guardada." + (" El bot ya no le responde." if cambios.get("etapa") in K.ETAPAS_SIN_BOT else ""), "ok")
        return redirect(url_for(".cliente", cid=cid))
    citas = c.almacen.citas_por_telefono(eid, c.ahora())
    tarjeta = K.para_mostrar([actual], citas)[0]
    pausa = c.almacen.pausado_hasta(eid, actual["numero"])
    tarjeta["pausado_hasta"] = pausa if reglas.esta_pausado(pausa, c.ahora()) else None
    paciente = c.almacen.paciente_por_telefono(eid, actual["numero"])
    return render_template("negocio/cliente.html", t=tarjeta, paciente=paciente, etapas=K.ETAPAS, e=g.empresa)


@negocio.post("/clientes/<int:cid>/reactivar")
@requiere_usuario
def reactivar_bot(cid):
    """El bot vuelve a responder en ese chat (estaba callado porque respondiste tú o porque pidió una persona)."""
    c = ctx()
    actual = _contacto_o_404(cid)
    c.almacen.pausar(g.empresa["id"], actual["numero"], c.ahora())
    if actual["numero"] in retomar.estado(g.empresa)["esperando"]:  # v3.36
        c.ejecutar(c.servicios.retomar_chat, g.empresa["id"], actual["numero"], c.ahora(), True)
        flash("Listo: el bot contesta ahora lo que esta persona había escrito.", "ok")
    else:
        flash("Listo: el bot vuelve a responder en este chat desde el próximo mensaje.", "ok")
    return redirect(url_for(".cliente", cid=cid))


@negocio.post("/clientes/<int:cid>/pedido-listo")
@requiere_usuario
def pedido_listo(cid):
    """La dueña ya confirmó (o descartó) el pedido de cita: deja de salir como pendiente."""
    actual = _contacto_o_404(cid)
    A.cerrar_pendiente(ctx().almacen, g.empresa["id"], actual, ctx().ahora())
    flash(f"Pedido de {K.nombre_de(actual) or telefono(actual['numero'])} marcado como atendido.", "ok")
    destino = request.form.get("volver") or ""
    return redirect(destino if destino.startswith(("/negocio/clientes", "/negocio/hoy", "/negocio/pendientes")) else url_for(".clientes", etapa="pedidos"))


@negocio.post("/clientes/<int:cid>/etapa")
@requiere_usuario
def etapa_cliente(cid):
    """Cambio rápido desde la tarjeta (por ejemplo, aceptar la sugerencia de la IA)."""
    actual = _contacto_o_404(cid)
    etapa = request.form.get("etapa", "")
    if etapa not in K.ETAPAS:
        abort(400)
    ctx().almacen.actualizar_contacto(g.empresa["id"], cid, K.cambios_por_etapa_manual(etapa))
    nombre = K.nombre_de(actual) or telefono(actual["numero"])
    flash(f"{nombre}: «{K.ETAPAS[etapa]}»." + (" El bot ya no le responde." if etapa in K.ETAPAS_SIN_BOT else ""), "ok")
    return redirect(request.form.get("volver") if (request.form.get("volver") or "").startswith("/negocio/clientes") else url_for(".clientes"))


@negocio.post("/clientes/<int:cid>/clasificar")
@requiere_usuario
def clasificar_cliente(cid):
    c = ctx()
    actual = _contacto_o_404(cid)
    if not actual.get("extracto"):
        flash("Todavía no hay mensajes de texto para que la IA la ordene.", "error")
        return redirect(url_for(".cliente", cid=cid))
    try:
        c.servicios.clasificar_contacto(g.empresa, actual, c.ahora())
        flash("La IA leyó los últimos mensajes y actualizó la tarjeta.", "ok")
    except Exception:
        flash("La IA no respondió ahora (¿crédito o conexión?). Vuelve a probar en un rato.", "error")
    return redirect(url_for(".cliente", cid=cid))


@negocio.post("/clientes/<int:cid>/borrar")
@requiere_usuario
def borrar_cliente(cid):
    actual = _contacto_o_404(cid)
    ctx().almacen.borrar_contacto(g.empresa["id"], cid)
    flash(f"Se borró la tarjeta de {K.nombre_de(actual) or telefono(actual["numero"])}. Si vuelve a escribir, se crea otra.", "ok")
    return redirect(url_for(".clientes"))


# ------------------------------------------------------------------ horario y bloqueos
@negocio.route("/horario", methods=["GET", "POST"])
@requiere_usuario
def horario():
    c = ctx()
    errores, propuesta = {}, None
    if request.method == "POST":
        propuesta, errores = A.leer_horario(request.form)
        if not errores:
            c.almacen.actualizar_empresa(g.empresa["id"], {"agenda": propuesta}, c.ahora())
            flash("Horario guardado. Los turnos libres de la agenda ya salen con este horario.", "ok")
            return redirect(url_for(".horario"))
    hoy = _hoy()
    return render_template("negocio/horario.html", agenda=propuesta or g.empresa.get("agenda") or {}, errores=errores,
                           bloqueos=c.almacen.bloqueos(g.empresa["id"], hoy, hoy + timedelta(days=730)), hoy=hoy)


@negocio.post("/horario/bloqueos")
@requiere_usuario
def nuevo_bloqueo():
    datos, errores = A.leer_bloqueo(request.form)
    if errores:
        flash(errores["bloqueo"], "error")
    else:
        ctx().almacen.crear_bloqueo(g.empresa["id"], datos["desde"], datos["hasta"], datos["motivo"])
        flash("Días bloqueados: la agenda ya no ofrece turnos libres en esas fechas.", "ok")
    return redirect(url_for(".horario") + "#bloqueos")


@negocio.post("/horario/bloqueos/<int:bid>/borrar")
@requiere_usuario
def borrar_bloqueo(bid):
    if not ctx().almacen.borrar_bloqueo(g.empresa["id"], bid):
        abort(404)
    flash("Bloqueo quitado.", "ok")
    return redirect(url_for(".horario") + "#bloqueos")


# ------------------------------------------------------------------ pagos y cobros (v3.1, etapa 2)
from . import reservas as R  # noqa: E402

TIPOS_QR = ("image/png", "image/jpeg", "image/webp")
CONFIRMACION = {
    "usted": "✅ ¡Listo, {nombre}! Su cita quedó confirmada: {dia} a las {hora} en {sede}.{ubicacion} Si necesita reprogramar, avísenos con 24 horas de anticipación.",
    "tu": "✅ ¡Listo, {nombre}! Tu cita quedó confirmada: {dia} a las {hora} en {sede}.{ubicacion} Si necesitas reprogramar, avísanos con 24 horas de anticipación.",
}
PAGO_RECIBIDO = {  # v3.39: pagó una reserva de la página que todavía falta confirmar
    "usted": "✅ Recibimos su pago, {nombre}. Le confirmamos por aquí su cita del {dia} a las {hora} en {sede}.",
    "tu": "✅ Recibimos tu pago, {nombre}. Te confirmamos por aquí tu cita del {dia} a las {hora} en {sede}.",
}
RECHAZO_WEB = {
    "usted": "No pudimos confirmar su pago{motivo}. Revise el comprobante y mándelo de nuevo por aquí antes de su cita del {dia} a las {hora}.",
    "tu": "No pudimos confirmar tu pago{motivo}. Revisa el comprobante y mándalo de nuevo por aquí antes de tu cita del {dia} a las {hora}.",
}


def _sin_pago(cita: dict) -> dict:
    return {k: v for k, v in (cita.get("avisos") or {}).items() if k != "pago"}


RECHAZO = {
    "usted": "No pudimos confirmar su pago{motivo}. Revise el comprobante y mándelo de nuevo por aquí en las próximas {plazo:g} horas para no perder su horario del {dia} a las {hora}.",
    "tu": "No pudimos confirmar tu pago{motivo}. Revisa el comprobante y mándalo de nuevo por aquí en las próximas {plazo:g} horas para no perder tu horario del {dia} a las {hora}.",
}


@negocio.app_context_processor
def pestanas():
    """v3.27: el menú, con las pestañas que el administrador dejó a la vista."""
    if not g.get("empresa") or not request.path.startswith("/negocio"):
        return {}
    return {"pestanas": W.pestanas(g.empresa, (request.endpoint or "").removeprefix("negocio."))}


@negocio.app_context_processor
def colores():
    """v3.45: `marca` es el estilo del negocio (None: el panel de siempre)."""
    if not request.path.startswith("/negocio") or not (m := marca_actual()):
        return {}
    menu = W.menu(g.empresa, (request.endpoint or "").removeprefix("negocio.")) if g.get("empresa") else None
    return {"marca": m, "tonos": marca.tonos(m), "fuentes_de": marca.FUENTES, "menu": menu, "app_android": app_android.de(m["slug"])}


@negocio.app_context_processor
def enlaces_whatsapp():
    """v3.18: «Escribirle» en cada cita: abre el chat de la paciente con el mensaje de la doctora ya escrito."""
    if not g.get("empresa") or not request.path.startswith("/negocio"):
        return {}
    from urllib.parse import quote

    def escribirle(cita: dict) -> str:
        numero = "".join(ch for ch in str(cita.get("paciente_telefono") or "") if ch.isdigit())
        if not numero or cita.get("estado") in ("cancelada", "atendida", "no_asistio"):
            return ""
        return f"https://wa.me/{numero}?text={quote(V.mensaje_para_confirmar(cita, g.empresa, _zona()))}"

    return {"escribirle": escribirle}


@negocio.app_context_processor
def pagos_pendientes():
    """Cantidad de comprobantes por revisar, para la pestaña Pagos."""
    if not g.get("empresa") or not request.path.startswith("/negocio"):
        return {}
    c = ctx()
    ahora = c.ahora()
    citas = c.almacen.citas(g.empresa["id"], ahora - timedelta(days=2), ahora + timedelta(days=R.DIAS_A_MIRAR + 2))
    return {"pagos_por_revisar": sum(1 for x in citas if R.pago_por_revisar(x))}


@negocio.get("/pagos")
@requiere_usuario
def pagos():
    c = ctx()
    ahora = c.ahora()
    R.vencer(c.almacen, g.empresa, ahora) if R.activo(g.empresa) else None
    citas = c.almacen.citas(g.empresa["id"], ahora - timedelta(days=2), ahora + timedelta(days=R.DIAS_A_MIRAR + 2))
    return render_template("negocio/pagos.html",
                           por_revisar=[x for x in citas if R.pago_por_revisar(x)],
                           esperando=[x for x in citas if x["estado"] == "pendiente_pago"])


@negocio.get("/archivos/<int:aid>")
@requiere_usuario
def archivo(aid):
    from .app import respuesta_de_archivo
    a = ctx().almacen.archivo(g.empresa["id"], aid) or abort(404)
    return respuesta_de_archivo(a["datos"], f"comprobante-{aid}")


@negocio.post("/citas/<int:cid>/aprobar")
@requiere_usuario
def aprobar_pago(cid):
    c = ctx()
    actual = _cita_o_404(cid)
    if not (R.pago_por_revisar(actual) or R.espera_comprobante(actual) or actual["estado"] == "pendiente_pago"):
        flash("Esa cita no tiene un pago por revisar.", "error")
        return redirect(url_for(".cita", cid=cid))
    try:
        monto = float((request.form.get("monto") or "").replace(",", ".") or actual.get("adelanto_pedido") or 0)
        if monto < 0:
            raise ValueError
    except ValueError:
        flash("Escribe el monto recibido, por ejemplo 125.", "error")
        return redirect(url_for(".cita", cid=cid))
    ahora = c.ahora()
    sin_confirmar = actual["estado"] == "por_confirmar"  # v3.39: el pago se aprueba, pero el día y la hora los confirma la dueña
    cita = c.almacen.actualizar_cita(g.empresa["id"], cid, {"estado": actual["estado"] if sin_confirmar else "confirmada", "adelanto": monto, "reserva_vence": None,
                                                            "avisos": _sin_pago(actual)}, ahora)
    r = R.resumen(cita, _zona())
    ubicacion = R.cobro(g.empresa)["ubicaciones"].get(cita["sede"], "")
    texto = (PAGO_RECIBIDO if sin_confirmar else CONFIRMACION)[reglas.trato(g.empresa)].format(nombre=(cita["paciente_nombre"] or "").split(" ")[0], dia=r["dia"], hora=r["hora"], sede=r["sede"],
                                ubicacion=f" Ubicación: {ubicacion}." if ubicacion else "")
    envio = c.servicios.avisar(g.empresa, cita["paciente_telefono"], texto, ahora)
    c.almacen.registrar_evento(g.empresa["id"], "pago", f"{g.usuario['nombre']} aprobó el adelanto de Bs {monto:g} de {cita['paciente_nombre']}.", ahora)
    if sin_confirmar:
        flash("Pago aprobado. La cita sigue «Por confirmar»." + ("" if envio else " WhatsApp no dejó avisarle al paciente: avísale tú."), "ok" if envio else "error")
    elif envio:
        flash("Pago aprobado: la cita quedó confirmada y el bot le avisó al paciente.", "ok")
    else:
        flash("Pago aprobado y cita confirmada, pero WhatsApp no dejó avisarle (pasaron más de 24 h desde su último mensaje). Avísale tú.", "error")
    return redirect(url_for(".cita", cid=cid))


@negocio.post("/citas/<int:cid>/rechazar")
@requiere_usuario
def rechazar_pago(cid):
    c = ctx()
    actual = _cita_o_404(cid)
    if not R.pago_por_revisar(actual):
        flash("Esa cita no tiene un comprobante por revisar.", "error")
        return redirect(url_for(".cita", cid=cid))
    ahora = c.ahora()
    plazo = float(R.cobro(g.empresa)["plazo_horas"])
    de_la_web = actual["estado"] != "por_revisar"  # v3.39: la cita de la página no se cancela sola; se le pide otra foto
    cambios = {"comprobante_id": None, "avisos": {**(actual.get("avisos") or {}), "pago": "esperando"}} if de_la_web else \
        {"estado": "pendiente_pago", "reserva_vence": ahora + timedelta(hours=plazo)}
    cita = c.almacen.actualizar_cita(g.empresa["id"], cid, cambios, ahora)
    r = R.resumen(cita, _zona())
    motivo = " ".join(request.form.get("motivo", "").split())[:200]
    texto = (RECHAZO_WEB if de_la_web else RECHAZO)[reglas.trato(g.empresa)].format(motivo=f": {motivo}" if motivo else "", plazo=plazo, dia=r["dia"], hora=r["hora"])
    envio = c.servicios.avisar(g.empresa, cita["paciente_telefono"], texto, ahora)
    c.almacen.registrar_evento(g.empresa["id"], "pago", f"{g.usuario['nombre']} rechazó el comprobante de {cita['paciente_nombre']}.", ahora)
    flash(("Comprobante rechazado. El bot le pidió otro al paciente." if de_la_web else "Comprobante rechazado. El paciente tiene un nuevo plazo para mandarlo.") if envio
          else "Comprobante rechazado, pero WhatsApp no dejó avisarle. Avísale tú.", "ok" if envio else "error")
    return redirect(url_for(".cita", cid=cid))


@negocio.route("/cobros", methods=["GET", "POST"])
@requiere_usuario
def cobros():
    c = ctx()
    if g.usuario["rol"] != "dueno":
        flash("Los cobros los configura la dueña o el dueño.", "error")
        return redirect(url_for(".semana"))
    sedes = A.sedes(g.empresa)
    actual = R.cobro(g.empresa)
    errores = {}
    if request.method == "POST":
        nuevo, errores = A.leer_cobro(request.form, sedes, actual)
        archivo_qr = request.files.get("qr")
        if archivo_qr and archivo_qr.filename:
            datos = archivo_qr.read(2 * 1024 * 1024 + 1)
            if reglas.tipo_de_archivo(datos) not in TIPOS_QR:  # por sus bytes, no por lo que declara el navegador
                errores["qr"] = "El QR tiene que ser una imagen PNG, JPG o WEBP."
            elif len(datos) > 2 * 1024 * 1024:
                errores["qr"] = "La imagen del QR pesa más de 2 MB."
            else:
                nuevo["qr_id"] = c.almacen.guardar_archivo(g.empresa["id"], "qr", reglas.tipo_de_archivo(datos), datos, c.ahora())
        if request.form.get("quitar_qr"):
            nuevo["qr_id"] = None
        if not errores:
            g.empresa = c.almacen.actualizar_empresa(g.empresa["id"], {"cobro": nuevo}, c.ahora())
            c.almacen.registrar_evento(g.empresa["id"], "cobros", f"{g.usuario['nombre']} actualizó los cobros y adelantos.", c.ahora())
            flash("Cobros guardados." + (" El bot ya agenda y cobra adelantos." if R.activo(g.empresa) else ""), "ok")
            return redirect(url_for(".cobros"))
        actual = {**actual, **nuevo}
    return render_template("negocio/cobros.html", cobro=actual, sedes=sedes, errores=errores,
                           tiene_horario=bool((g.empresa.get("agenda") or {}).get("turnos")))
