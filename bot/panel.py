"""Panel del administrador (/panel): empresas, salud, creditos y acciones."""
from datetime import datetime

from flask import Blueprint, current_app, flash, g, jsonify, redirect, render_template, request, session, url_for

from . import agenda as A
from . import empresas as E
from . import consejos, huella, logos, marca, precios, reglas, retomar, tablero
from . import encuesta as Q
from . import pendientes as P
from . import solicitudes as S
from . import vistas as W
from .almacen import BaseDeDatosNoDisponible
from .app import ctx
from .manual import CAMPOS_NEGOCIO, componer
from .negocio import galleta, guardar_reto, sitio, tomar_reto
from .notificaciones import es_de, leer_suscripcion
from .seguridad import SESION_ADMIN, SESION_NEGOCIO, Limitador, exigir_csrf, ip_cliente, password_correcta, renovar_sesion, requiere_admin
from .web_publica import leer_web

panel = Blueprint("panel", __name__, url_prefix="/panel")


def limitador() -> Limitador:
    # Uno por aplicacion (no global), para que cada app y cada test tenga el suyo.
    return current_app.extensions.setdefault("limitador", Limitador())

MENSAJE_PRUEBA = "✅ Prueba de {nombre}: el bot de WhatsApp está conectado y puede enviar mensajes."
EXPLICACION_ENVIO = {
    131047: "WhatsApp solo deja escribirle a un número que le escribió al negocio en las últimas 24 horas. Desde ese celular, mándale un mensaje al número del negocio y vuelve a probar.",
    131030: "Ese número no está en la lista de destinatarios de prueba de Meta. Agrégalo en Meta → WhatsApp → Configuración de la API.",
    190: "El token de Meta no es válido o venció. Cárgalo de nuevo en Editar.",
}


def url_base() -> str:
    return ctx().config.url_publica or request.url_root.rstrip("/")


def _empresa_o_404(eid: int) -> dict:
    empresa = ctx().almacen.empresa(eid)
    if not empresa:
        from flask import abort
        abort(404)
    return empresa


# ------------------------------------------------------------------ sesion
@panel.route("/entrar", methods=["GET", "POST"])
def entrar():
    error = None
    if request.method == "POST":
        exigir_csrf()
        ip = ip_cliente()
        if limitador().bloqueado(ip):
            error = "Demasiados intentos. Espera 15 minutos y vuelve a probar."
        elif password_correcta(request.form.get("password", ""), ctx().config.admin_password):
            limitador().limpiar(ip)
            _abrir_sesion(_llave_de_este_aparato())
            return redirect(_siguiente())
        else:
            limitador().fallo(ip)
            error = "Contraseña incorrecta."
    return render_template("entrar.html", error=error, siguiente=request.args.get("siguiente", ""),
                           con_huella=bool(request.cookies.get(huella.COOKIE))), (401 if error else 200)


def _abrir_sesion(llave: str = "") -> None:
    renovar_sesion(*SESION_NEGOCIO)  # v3.12.1: sin cerrar la agenda del negocio abierta en el mismo navegador
    session["admin"], session["visto_admin"] = True, int(ctx().ahora().timestamp())
    if llave:
        session["llave_admin"] = llave


def _llave_de_este_aparato() -> str:
    """v3.48.1: la huella que se activó aquí, aunque hoy entre con la contraseña: si se quitan las huellas, esta sesión también se cierra."""
    llave = request.cookies.get(huella.COOKIE, "")
    guardada = ctx().almacen.huella(llave) if llave else None
    return llave if guardada and guardada["usuario_id"] is None else ""


def _cerrar_sesion() -> None:
    for clave in SESION_ADMIN:
        session.pop(clave, None)


def _siguiente() -> str:
    siguiente = request.args.get("siguiente", "")
    return siguiente if siguiente.startswith("/panel") else url_for(".inicio")


@panel.post("/salir")
@requiere_admin
def salir():
    _cerrar_sesion()  # v3.12.1: la agenda del negocio sigue abierta si estaba
    return redirect(url_for(".entrar"))


# ------------------------------------------------------------------ Face ID o huella del administrador (v3.48, BOT-RF-142)
@panel.before_request
def volver_a_pedir_la_huella():
    """Donde activó la huella se vuelve a pedir tras 12 horas sin uso. Si quitó las huellas desde otro aparato, esta sesión se cierra."""
    if not session.get("admin"):
        return
    if request.cookies.get(huella.COOKIE):
        visto, momento = session.get("visto_admin") or 0, int(ctx().ahora().timestamp())
        if momento - visto > huella.SIN_USAR.total_seconds():
            return _cerrar_sesion()
        if momento - visto > 300:
            session["visto_admin"] = momento
    llave = session.get("llave_admin")
    if llave and not ctx().almacen.huella(llave):
        _cerrar_sesion()


@panel.get("/acceso")
@requiere_admin
def acceso():
    c = ctx()
    return render_template("acceso.html", huellas=len(c.almacen.huellas_de(None)), clave_push=c.notificador.clave_publica)


@panel.post("/huella/opciones")
@requiere_admin
def huella_opciones():
    opciones, reto = huella.para_activar(ctx().almacen, huella.ADMIN, sitio()[0], marca.PANEL["nombre"])
    guardar_reto(reto)
    return jsonify(opciones)


@panel.post("/huella")
@requiere_admin
def activar_huella():
    c, credencial, reto = ctx(), request.get_json(silent=True), tomar_reto()
    if not reto or not huella.activar(c.almacen, huella.ADMIN, credencial, reto, *sitio(), c.ahora()):
        return jsonify(error="No se pudo activar la huella."), 400
    session["visto_admin"], session["llave_admin"] = int(c.ahora().timestamp()), credencial["id"]
    return galleta(jsonify(ok=True), huella.COOKIE, credencial["id"], "/panel")


@panel.post("/huella/quitar")
@requiere_admin
def quitar_huella():
    for h in ctx().almacen.huellas_de(None):
        ctx().almacen.borrar_huella(h["credencial"])
    session.pop("llave_admin", None)  # la de este aparato sigue abierta; las de los demás se cierran
    flash("Listo, ahora se entra solo con la contraseña. En los otros celulares se cerró la sesión.", "ok")
    respuesta = redirect(url_for(".acceso"))
    respuesta.delete_cookie(huella.COOKIE, path="/panel")
    return respuesta


@panel.post("/huella/entrar/opciones")
def huella_para_entrar():
    exigir_csrf()
    opciones, reto = huella.para_entrar(sitio()[0])
    guardar_reto(reto)
    return jsonify(opciones)


@panel.post("/huella/entrar")
def entrar_con_huella():
    exigir_csrf()
    ip, reto = ip_cliente(), tomar_reto()
    if limitador().bloqueado(ip):
        return jsonify(error="Demasiados intentos. Espera 15 minutos y vuelve a probar."), 429
    llave = huella.entrar_admin(ctx().almacen, request.get_json(silent=True), reto, *sitio()) if reto else ""
    if not llave:
        limitador().fallo(ip)
        return jsonify(error="No reconocimos esa huella. Entra con tu contraseña."), 401
    limitador().limpiar(ip)
    _abrir_sesion(llave)
    return galleta(jsonify(ir=_siguiente()), huella.COOKIE, llave, "/panel")


# ------------------------------------------------------------------ la app del administrador: negro y grises (v3.48, BOT-RF-141)
@panel.app_context_processor
def colores():
    if not request.path.startswith("/panel"):
        return {}
    return {"marca": marca.PANEL, "tonos": marca.tonos(marca.PANEL), "fuentes_de": marca.FUENTES, "por_resolver": _por_resolver() if session.get("admin") else 0}


def _por_resolver() -> int:
    if "por_resolver" not in g:
        try:
            g.por_resolver = len(ctx().almacen.solicitudes(limite=None, estados=S.ABIERTAS))
        except BaseDeDatosNoDisponible:  # la pantalla que avisa que la base no respondió también lleva el menú
            g.por_resolver = 0
    return g.por_resolver


@panel.get("/estilo.css")
def estilo():
    return current_app.response_class(marca.css(marca.PANEL), mimetype="text/css")


# ------------------------------------------------------------------ inicio y empresas
@panel.get("/")
@requiere_admin
def inicio():
    c = ctx()
    resumenes = [{**tablero.resumen(e, c.almacen, c.ahora(), c.config.zona_horaria), "icono": (marca.de(e) or {}).get("icono")} for e in c.almacen.empresas()]
    return render_template("panel.html", resumenes=resumenes, clave_push=c.notificador.clave_publica,
                           activas=sum(r["empresa"]["estado"] == "activa" for r in resumenes), respuestas=sum(r["hoy"]["llamadas"] for r in resumenes))


# ------------------------------------------------------------------ solicitudes de los negocios (v3.26)
@panel.get("/solicitudes")
@requiere_admin
def solicitudes():
    c = ctx()
    negocios = {e["id"]: e for e in c.almacen.empresas()}
    cerradas = tuple(e for e in S.ESTADOS if e not in S.ABIERTAS)
    con_negocio = lambda lista: [{**s, "negocio": negocios[s["empresa_id"]]["nombre"],
              "para_claude": S.texto_para_claude(s, negocios[s["empresa_id"]], f"{reglas.dia_local(s['creada'], c.config.zona_horaria):%d/%m/%Y}")}
             for s in lista]  # noqa: E731
    abiertas = sorted(con_negocio(c.almacen.solicitudes(limite=None, estados=S.ABIERTAS)), key=lambda s: (not s["urgente"], s["creada"]))
    return render_template("solicitudes.html", abiertas=abiertas, cerradas=con_negocio(c.almacen.solicitudes(limite=30, estados=cerradas)),
                           estados=S.ESTADOS, clave_push=c.notificador.clave_publica)


@panel.post("/solicitudes/<int:sid>")
@requiere_admin
def cambiar_solicitud(sid):
    c = ctx()
    actual = c.almacen.solicitud(sid)
    estado = request.form.get("estado", "")
    if not actual or estado not in S.ESTADOS:
        flash("Esa solicitud o ese estado no existe.", "error")
        return redirect(url_for(".solicitudes"))
    nueva = c.almacen.actualizar_solicitud(sid, estado, S.limpiar(request.form.get("respuesta", ""))[:500], c.ahora())
    if nueva["estado"] != actual["estado"] or nueva["respuesta"] != actual["respuesta"]:
        c.ejecutar(c.servicios.avisar_de_la_solicitud, _empresa_o_404(actual["empresa_id"]), nueva, c.ahora())
    flash(f"Solicitud n.º {sid}: «{S.ESTADOS[estado]}».", "ok")
    return redirect(url_for(".solicitudes"))


@panel.post("/notificaciones")
@requiere_admin
def notificaciones():
    """Guarda (o quita) el celular del administrador para recibir las solicitudes, o dice si ya las recibe."""
    c = ctx()
    datos = request.get_json(silent=True) or {}
    suscripcion = leer_suscripcion(datos.get("suscripcion") if isinstance(datos, dict) else None)
    if not suscripcion:
        return jsonify(error="El navegador mandó una suscripción que no se reconoce."), 400
    propia = es_de(c.almacen, suscripcion["endpoint"], None, None)
    if datos.get("consultar"):
        return jsonify(activa=propia)
    if not datos.get("activa"):
        if propia:
            c.almacen.borrar_suscripcion(suscripcion["endpoint"])
        return jsonify(ok=True)
    c.almacen.guardar_suscripcion(None, None, suscripcion["endpoint"], suscripcion, c.ahora())
    c.ejecutar(c.notificador.enviar, suscripcion, "Notificaciones activadas", "Aquí te llegan las solicitudes de los negocios.", S.ENLACE_ADMIN)
    return jsonify(ok=True)


@panel.post("/empresas/<int:eid>/recordatorios")
@requiere_admin
def guardar_recordatorios(eid):
    """Enciende «Hoy», las solicitudes y los recordatorios a la dueña de este negocio."""
    from . import avisos as V
    from .coexistencia import config_de

    c, f = ctx(), request.form
    empresa = _empresa_o_404(eid)
    numero = reglas.normalizar_numero(f.get("numero", ""))
    del_negocio = {n for n in (reglas.normalizar_numero(str(x or "")) for x in (empresa.get("whatsapp_redes"), config_de(empresa).get("numero"))) if n}
    if numero and not 8 <= len(numero) <= 15:
        flash("Escribe el WhatsApp con código de país, por ejemplo 591 70000000.", "error")
    elif "1" in (f.get("whatsapp"), f.get("automatico")) and (numero or empresa.get("dueno_numero")) in del_negocio:
        flash("Ese es el WhatsApp del negocio: no puede escribirse a sí mismo. Pon el número personal de la dueña.", "error")
    elif (google := f.get("google", "").strip()) and not Q.enlace_google_valido(google):
        flash("Ese no parece un enlace de reseñas de Google. Cópialo de la ficha del negocio en Google, empieza con https://g.page/ o https://maps.app.goo.gl/.", "error")
    else:
        minutos = int(f.get("minutos", "")) if f.get("minutos", "").isdigit() else P.CONFIG_POR_DEFECTO["minutos"]
        cfg = {"activo": f.get("activo") == "1", "whatsapp": f.get("whatsapp") == "1", "numero": numero, "minutos": max(15, min(minutos, 720)),
               "automatico": f.get("automatico") == "1", "sesiones": f.get("sesiones") == "1", "por_app": f.get("por_app") == "1", "google": google}
        c.almacen.actualizar_empresa(eid, {"recordatorios": cfg}, c.ahora())
        flash(f"Recordatorios a la dueña {'activados' if cfg['activo'] else 'apagados'}.", "ok")
        if cfg["automatico"] and not cfg["activo"]:
            flash("«Todo automático» no hace nada mientras los recordatorios estén apagados: marca «Activar en este negocio».", "error")
        elif cfg["automatico"] and not V.config(empresa)["activo"]:
            flash("Falta encender «Avisos de cita», más abajo: la encuesta sale con esos avisos.", "error")
        elif cfg["automatico"] and not P.numero_de_la_duena({**empresa, "recordatorios": cfg}):
            flash("Falta el WhatsApp personal de la dueña: sin él no le llega nada.", "error")
    return redirect(url_for(".detalle", eid=eid) + "#recordatorios")


@panel.post("/empresas/<int:eid>/atencion")
@requiere_admin
def guardar_atencion(eid):
    """v3.28: cómo atiende el bot de este negocio: ubicación con botón, qué sugerir y mensajes cortos."""
    from . import avisos as V

    c, f = ctx(), request.form
    empresa = _empresa_o_404(eid)
    cambios = {"ubicacion_boton": f.get("ubicacion_boton") == "1", "mensajes_cortos": f.get("mensajes_cortos") == "1",
               "sugerir": f.get("sugerir", "").strip()[:1500], "consejos": consejos.escribir(consejos.leer(f.get("consejos", "")))}
    cambios["vender_mejor"] = f.get("vender_mejor") == "1"
    cambios["cuidar_precios"] = f.get("cuidar_precios") == "1"
    cambios["incluye"] = f.get("incluye", "").strip()[:precios.LARGO_INCLUYE]
    cambios["descansar"] = f.get("descansar") == "1"
    cambios["preguntas_duena"] = f.get("preguntas_duena") == "1"
    cambios["ordenes_duena"] = f.get("ordenes_duena") == "1"
    cambios["mapa_siempre"] = f.get("mapa_siempre") == "1"
    cambios["automaticas"] = f.get("automaticas") == "1"
    retoma = f.get("retomar_min", "").strip()
    cambios["retomar_min"] = min(int(retoma), retomar.MINUTOS_MAX) if retoma.isdecimal() else 0
    cambios["retomar_siempre"] = f.get("retomar_siempre") == "1"
    if not cambios["retomar_min"]:
        cambios["retomar"] = {}
    if not cambios["descansar"]:
        cambios["descanso"] = {}
    if f.get("quitar_groq") == "1":
        cambios["groq_key_cif"] = ""
    elif clave := "".join(f.get("groq_key", "").split()):
        sirve = c.verificador.groq(clave) if clave.startswith("gsk_") else False
        if sirve is False:
            flash("Groq no acepta esa clave: cópiala entera, empieza con gsk_. Lo demás sí se guardó.", "error")
        else:
            cambios["groq_key_cif"] = c.cifrador.cifrar(clave)
            flash("El bot ya entiende audios." if sirve else "Clave guardada, pero Groq no respondió para probarla.", "ok")
    if (web := leer_web(f.get("web_url", ""))) is None:
        flash("La página web tiene que ser una dirección como https://minegocio.com. Lo demás sí se guardó.", "error")
    elif web and not reglas.normalizar_numero(str(empresa.get("whatsapp_redes") or "")):
        flash("Para las reservas desde la web falta el WhatsApp del negocio, en «Editar» («WhatsApp al que mandan…»). Lo demás sí se guardó.", "error")
    else:
        cambios["web_url"] = web
    cambios["web_sugerir"] = f.get("web_sugerir") == "1"
    cambios["web_reservar"] = f.get("web_reservar") == "1"
    cambios["agendar_chat"] = f.get("agendar_chat") == "1"
    cambios["web_confirma"] = " ".join(f.get("web_confirma", "").split())[:200]
    cambios["web_partes"] = f.get("web_partes", "").strip()[:2000]
    if cambios["web_sugerir"] and not cambios.get("web_url", empresa.get("web_url")):
        flash("Para que el bot mande a la página falta su dirección.", "error")
    c.almacen.actualizar_empresa(eid, cambios, c.ahora())
    flash("Listo, el bot ya atiende así.", "ok")
    if cambios["ubicacion_boton"] and not V.con_mapa(empresa):
        flash("Falta el enlace de Maps de cada consultorio: ponlo en «Avisos de cita», en «Cómo llegar».", "error")
    return redirect(url_for(".detalle", eid=eid) + "#atencion")


@panel.post("/empresas/<int:eid>/marca")
@requiere_admin
def guardar_marca(eid):
    """v3.45: los colores y el logo del panel y la app de este negocio."""
    c, f = ctx(), request.form
    empresa = _empresa_o_404(eid)
    antes = {**marca.POR_DEFECTO, **(empresa.get("marca") or {})}
    nueva = {**antes, "activa": f.get("activa") == "1", "fondo": marca.color(f.get("fondo"), antes["fondo"]), "acento": marca.color(f.get("acento"), antes["acento"]),
             "letras": f.get("letras") if f.get("letras") in marca.LETRAS else antes["letras"]}
    subidos = {}
    for cual in ("logo", "icono"):
        archivo = request.files.get(cual)
        if archivo and archivo.filename:
            subidos[cual] = archivo.read()
            if reglas.tipo_de_archivo(subidos[cual]) not in logos.TIPOS:  # por sus bytes, no por lo que declara el navegador
                flash("El logo y el ícono tienen que ser una imagen PNG, JPG o WEBP. No se cambió nada.", "error")
                return redirect(url_for(".detalle", eid=eid) + "#marca")
    try:
        listo = logos.preparar(subidos["logo"]) if "logo" in subidos else None
        if listo:
            if f.get("colores_del_logo") == "1":
                nueva.update(fondo=listo["fondo"], acento=listo["acento"])
            nueva["placa"] = listo["placa"]
            nueva["logo_id"] = c.almacen.guardar_archivo(eid, "logo", "image/png", listo["logo"], c.ahora())
        fondo = marca.tonos(nueva)["fondo"]
        if "icono" in subidos:
            nueva.update(icono_id=c.almacen.guardar_archivo(eid, "icono", "image/png", logos.icono(subidos["icono"], fondo, propio=True), c.ahora()), icono_propio=True)
        elif nueva["logo_id"] and not nueva.get("icono_propio") and (listo or nueva["fondo"] != antes["fondo"] or not nueva["icono_id"]):
            logo = listo["logo"] if listo else c.almacen.archivo(eid, nueva["logo_id"])["datos"]
            nueva["icono_id"] = c.almacen.guardar_archivo(eid, "icono", "image/png", logos.icono(logo, fondo, nueva["placa"]), c.ahora())
    except logos.LogoIlegible as e:
        flash(f"{e} No se cambió nada.", "error")
        return redirect(url_for(".detalle", eid=eid) + "#marca")
    c.almacen.actualizar_empresa(eid, {"marca": nueva}, c.ahora())
    if listo and listo["chico"]:
        flash("El logo quedó guardado, pero es chico y se puede ver borroso. Si tienes uno más grande, súbelo.", "error")
    flash("Listo, así se ve su panel y su app.", "ok")
    return redirect(url_for(".detalle", eid=eid) + "#marca")


@panel.post("/empresas/<int:eid>/vistas")
@requiere_admin
def guardar_vistas(eid):
    """v3.27: las casillas de qué pestañas ve este negocio. Las que no están marcadas se esconden."""
    c = ctx()
    empresa = _empresa_o_404(eid)
    marcadas, existen = set(request.form.getlist("vistas")), W.existentes(empresa)
    if not marcadas & set(existen):
        flash("Deja al menos una pestaña a la vista.", "error")
    else:
        # las que hoy no existen (por ejemplo «Hoy», con los recordatorios apagados) quedan como estaban
        antes = [v for v in empresa.get("vistas_ocultas") or [] if v not in existen]
        c.almacen.actualizar_empresa(eid, {"vistas_ocultas": antes + [v for v in existen if v not in marcadas],
                                              "asistente_sin_dinero": request.form.get("asistente_sin_dinero") == "1"}, c.ahora())
        flash("Listo, así ve su panel este negocio.", "ok")
    return redirect(url_for(".detalle", eid=eid) + "#vistas")


@panel.route("/empresas", methods=["GET", "POST"])
@requiere_admin
def nueva():
    if request.method == "GET":
        return render_template("nueva.html")
    c = ctx()
    nombre = request.form.get("nombre", "").strip()
    if not nombre:
        flash("Escribe el nombre de la empresa.", "error")
        return redirect(url_for(".nueva"))
    empresa = E.crear_empresa(c.almacen, nombre, c.ahora())
    token = E.crear_enlace(c.almacen, empresa["id"], c.ahora())
    c.almacen.registrar_evento(empresa["id"], "creada", "Empresa creada y enlace de alta generado.", c.ahora())
    session["enlace_nuevo"] = {"empresa_id": empresa["id"], "url": f"{url_base()}/alta/{token}"}
    return redirect(url_for(".detalle", eid=empresa["id"]))


@panel.get("/empresas/<int:eid>")
@requiere_admin
def detalle(eid):
    return _detalle(eid)


def _detalle(eid: int, acceso_nuevo: dict | None = None):
    """El detalle de una empresa. `acceso_nuevo` lleva una contraseña temporal recién creada:
    se muestra en esta respuesta y en ninguna otra (no pasa por la sesión ni por una redirección)."""
    c = ctx()
    empresa = _empresa_o_404(eid)
    enlace = session.get("enlace_nuevo")
    if enlace and enlace.get("empresa_id") == eid:
        session.pop("enlace_nuevo")
    else:
        enlace = None
    return render_template(
        "empresa.html",
        r=tablero.resumen(empresa, c.almacen, c.ahora(), c.config.zona_horaria),
        eventos=c.almacen.eventos(eid, 15),
        mascaras=E.mascaras(empresa, c.cifrador), groq=reglas.enmascarar(c.cifrador.descifrar(empresa.get("groq_key_cif", ""))),
        enlace=enlace,
        webhook_url=f"{url_base()}/webhook/{empresa['slug']}",
        privacidad_url=f"{url_base()}/privacidad/{empresa['slug']}",
        eliminar_url=f"{url_base()}/eliminar-datos/{empresa['slug']}",
        manual=componer(c.config.plantilla_manual, empresa),
        usuarios=c.almacen.usuarios_de(eid),
        roles=reglas.ROLES,
        agenda_url=f"{url_base()}/negocio/entrar",
        acceso_nuevo=acceso_nuevo,
        avisos_cfg=_config_avisos(empresa),
        recordatorios=P.config(empresa),
        celulares=len(c.almacen.suscripciones(eid)),
        opiniones=Q.puntuacion(c.almacen.seguimientos(eid)),
        marca_cfg={**marca.POR_DEFECTO, **(empresa.get("marca") or {})},
        marca_vista=marca.de({**empresa, "marca": {**(empresa.get("marca") or {}), "activa": True}}),
        vistas=[(v, W.VISTAS[v][0], v not in (empresa.get("vistas_ocultas") or [])) for v in W.existentes(empresa)],
    )


def _config_avisos(empresa: dict) -> dict:
    from . import avisos as V

    return {"cfg": V.config(empresa), "sedes": V.leer_sedes(empresa.get("sedes_info", "")),
            "plantillas": (empresa.get("avisos_plantillas") or {}).get("estados") or {n: "SIN REVISAR" for n in V.nombres_de_plantillas()},
            "revisado": (empresa.get("avisos_plantillas") or {}).get("revisado", "")}


def _usuario_de(eid: int, uid: int) -> dict:
    usuario = ctx().almacen.usuario(uid)
    if not usuario or usuario["empresa_id"] != eid:
        from flask import abort
        abort(404)
    return usuario


@panel.post("/empresas/<int:eid>/usuarios")
@requiere_admin
def nuevo_usuario(eid):
    c = ctx()
    _empresa_o_404(eid)
    usuario, clave, errores = A.crear_usuario(c.almacen, eid, request.form.get("nombre", ""), request.form.get("usuario", ""),
                                              request.form.get("rol", ""), c.ahora())
    if errores:
        flash(" ".join(errores.values()), "error")
        return redirect(url_for(".detalle", eid=eid) + "#accesos")
    c.almacen.registrar_evento(eid, "acceso", f"Acceso a la agenda creado para {usuario['nombre']} ({reglas.ROLES[usuario['rol']]}).", c.ahora())
    return _detalle(eid, acceso_nuevo={"usuario": usuario, "clave": clave})


@panel.post("/empresas/<int:eid>/usuarios/<int:uid>/clave")
@requiere_admin
def nueva_clave_usuario(eid, uid):
    c = ctx()
    usuario = _usuario_de(eid, uid)
    clave = A.restablecer_clave(c.almacen, uid)
    c.almacen.registrar_evento(eid, "acceso", f"Contraseña temporal nueva para {usuario['nombre']}.", c.ahora())
    return _detalle(eid, acceso_nuevo={"usuario": usuario, "clave": clave})


@panel.post("/empresas/<int:eid>/usuarios/<int:uid>/activo")
@requiere_admin
def activar_usuario(eid, uid):
    c = ctx()
    usuario = _usuario_de(eid, uid)
    activo = not usuario["activo"]
    c.almacen.actualizar_usuario(uid, {"activo": activo})
    texto = f"Acceso de {usuario['nombre']} {'activado' if activo else 'desactivado: ya no puede entrar'}."
    c.almacen.registrar_evento(eid, "acceso", texto, c.ahora())
    flash(texto, "ok")
    return redirect(url_for(".detalle", eid=eid) + "#accesos")


@panel.post("/empresas/<int:eid>/enlace")
@requiere_admin
def nuevo_enlace(eid):
    c = ctx()
    _empresa_o_404(eid)
    token = E.crear_enlace(c.almacen, eid, c.ahora())
    c.almacen.registrar_evento(eid, "enlace", "Nuevo enlace de alta generado.", c.ahora())
    session["enlace_nuevo"] = {"empresa_id": eid, "url": f"{url_base()}/alta/{token}"}
    return redirect(url_for(".detalle", eid=eid) + "#enlace")


@panel.post("/empresas/<int:eid>/verificar")
@requiere_admin
def verificar(eid):
    c = ctx()
    empresa = _empresa_o_404(eid)
    chequeos = verificar_empresa(empresa)
    c.almacen.actualizar_empresa(eid, {"ultima_verificacion": {
        "fecha": c.ahora().isoformat(), "chequeos": [ch.a_dict() for ch in chequeos]}}, c.ahora())
    malos = [ch for ch in chequeos if ch.estado in ("falla", "atencion")]
    c.almacen.registrar_evento(eid, "verificacion", "Verificación: todo bien." if not malos
                               else f"Verificación: {len(malos)} cosa(s) por revisar.", c.ahora())
    flash("Todo funciona." if not malos else f"Hay {len(malos)} cosa(s) por revisar.", "ok" if not malos else "error")
    return redirect(url_for(".detalle", eid=eid))


def verificar_empresa(empresa: dict, nuevos: dict | None = None) -> list:
    """Prueba las llaves guardadas, o las `nuevas` que se estan escribiendo en el formulario."""
    c = ctx()
    s = E.secretos_de(empresa, c.cifrador)
    s.update({k: v for k, v in (nuevos or {}).items() if v})
    datos = {**empresa, **{k: v for k, v in (nuevos or {}).items() if v}}
    return [c.verificador.claude(s["anthropic_key"], datos.get("modelo") or reglas.MODELO_POR_DEFECTO),
            *c.verificador.meta(s["whatsapp_token"], datos.get("phone_number_id", ""),
                                datos.get("meta_app_id", ""), s["meta_app_secret"], c.ahora()),
            *(chequeo_canales(empresa) if nuevos is None else [])]


@panel.post("/empresas/<int:eid>/prueba")
@requiere_admin
def prueba(eid):
    c = ctx()
    empresa = _empresa_o_404(eid)
    if not empresa.get("dueno_numero"):
        flash("Falta el número del dueño para mandarle la prueba.", "error")
        return redirect(url_for(".detalle", eid=eid))
    s = E.secretos_de(empresa, c.cifrador)
    envio = c.verificador.enviar_prueba(s["whatsapp_token"], empresa.get("phone_number_id", ""),
                                        empresa["dueno_numero"], MENSAJE_PRUEBA.format(nombre=empresa["nombre"]))
    if envio.ok:
        # Que Meta lo acepte no garantiza que llegue: si no lo entrega, avisa después por el
        # webhook y el motivo queda en la Actividad (por ejemplo, la regla de las 24 horas).
        c.almacen.registrar_evento(eid, "prueba", "Meta aceptó el mensaje de prueba para el dueño.", c.ahora())
        flash("Meta aceptó el mensaje de prueba. Si en un minuto no llega al WhatsApp del dueño, "
              "recarga esta página: en Actividad aparece el motivo.", "ok")
    else:
        explicacion = EXPLICACION_ENVIO.get(envio.codigo, f"Meta respondió: {envio.detalle or envio.codigo}")
        c.almacen.registrar_evento(eid, "error", f"No se pudo enviar la prueba (código {envio.codigo}).", c.ahora())
        flash(explicacion, "error")
    return redirect(url_for(".detalle", eid=eid))


@panel.post("/empresas/<int:eid>/avisos")
@requiere_admin
def guardar_avisos(eid):
    """v3.16: avisos de cita (activar, horarios, plantillas) y cómo llegar a cada sede."""
    from . import avisos as V

    c = ctx()
    _empresa_o_404(eid)
    f = request.form
    hora = lambda k, d: f.get(k, d) if _re.fullmatch(r"\d{1,2}:\d{2}", f.get(k, "")) else d  # noqa: E731
    try:
        horas_despues = max(1.0, min(12.0, float(f.get("horas_despues", "2"))))
    except ValueError:
        horas_despues = 2.0
    cfg = {"activo": f.get("activo") == "1", "plantillas": f.get("plantillas") == "1",
           "hora_dia": hora("hora_dia", "09:00"), "temprano_hasta": hora("temprano_hasta", "11:00"),
           "hora_vispera": hora("hora_vispera", "19:00"), "horas_despues": horas_despues,
           "doctora": f.get("doctora", "").strip()[:80],
           "telefono": _re.sub(r"[^\d+ ]", "", f.get("telefono", "")).strip()[:20],
           "copias": "\n".join(l.strip() for l in f.get("copias", "").splitlines() if l.strip())[:1000]}
    sedes = "\n".join(l.strip() for l in f.get("sedes_info", "").strip().splitlines() if l.strip())[:4000]
    c.almacen.actualizar_empresa(eid, {"avisos": cfg, "sedes_info": sedes}, c.ahora())
    copias = V.copias({**_empresa_o_404(eid), "avisos": cfg})
    flash(f"Avisos de cita {'activados' if cfg['activo'] else 'guardados (apagados)'}; {len(V.leer_sedes(sedes))} sedes con indicaciones"
          + (f"; los avisos de pacientes también le llegan a {', '.join(c['nombre'] for c in copias)}" if copias else "") + ".", "ok")
    return redirect(url_for(".detalle", eid=eid) + "#avisos")


@panel.post("/empresas/<int:eid>/plantillas")
@requiere_admin
def plantillas_meta(eid):
    """v3.16: crea en Meta las plantillas de los avisos que falten, o revisa su estado."""
    from . import avisos as V
    from . import coexistencia as X2

    c = ctx()
    empresa = _empresa_o_404(eid)
    waba = X2.config_de(empresa)["waba_id"] or empresa.get("waba_id", "")
    if not waba:
        flash("Falta el id de la cuenta de WhatsApp Business (WABA): conecta la coexistencia primero.", "error")
        return redirect(url_for(".detalle", eid=eid) + "#avisos")
    whatsapp = c.servicios.whatsapp_de(empresa)
    estados = whatsapp.plantillas(waba)
    if estados is None:
        flash("Meta no respondió al pedir las plantillas: revisa que el token tenga permiso de administrar la cuenta.", "error")
        return redirect(url_for(".detalle", eid=eid) + "#avisos")
    creadas, errores = [], []
    if request.form.get("accion") == "crear":
        cfg = V.config(empresa)
        solo = request.form.get("solo")  # v3.50.1: crear una sola, sin las demás que falten
        for tipo, p in V.PLANTILLAS.items():
            if p["nombre"] in estados or solo and tipo != solo:
                continue
            envio = whatsapp.crear_plantilla(waba, V.definicion_meta(tipo, cfg))
            (creadas if envio else errores).append(p["nombre"] if envio else f"{p['nombre']} ({envio.detalle or envio.codigo})")
        estados = whatsapp.plantillas(waba) or estados
    propios = V.estados_propios(estados)
    c.almacen.actualizar_empresa(eid, {"avisos_plantillas": {"estados": propios, "revisado": c.ahora().isoformat()}}, c.ahora())
    if creadas:
        c.almacen.registrar_evento(eid, "aviso", f"Plantillas enviadas a revisión de Meta: {', '.join(creadas)}.", c.ahora())
        flash(f"Enviadas a revisión de Meta: {', '.join(creadas)}.", "ok")
    if errores:
        flash(f"Meta no aceptó: {'; '.join(errores)}", "error")
    if not creadas and not errores:
        flash("Estado de las plantillas actualizado.", "ok")
    return redirect(url_for(".detalle", eid=eid) + "#avisos")


@panel.post("/empresas/<int:eid>/pedidos-a-agenda")
@requiere_admin
def pedidos_a_agenda(eid):
    """v3.15: pasa a la agenda, como «Por confirmar», los pedidos de cita sin confirmar de los últimos días."""
    c = ctx()
    empresa = _empresa_o_404(eid)
    try:
        dias = max(1, min(30, int(request.form.get("dias", "4"))))
    except ValueError:
        dias = 4
    if request.form.get("solo_marcar") == "1":  # v3.17: solo marcar las que ya estaban, sin crear ni mover
        marcadas = A.marcar_horas_del_paciente(c.almacen, empresa, c.ahora(), c.config.zona_horaria)
        if request.form.get("formato") == "json":
            return {"marcadas": [{"nombre": x["paciente_nombre"], "inicio": x["inicio"].isoformat()} for x in marcadas]}
        flash(f"{len(marcadas)} citas «Por confirmar» con la hora del paciente recibirán avisos.", "ok")
        return redirect(url_for(".detalle", eid=eid))
    r = A.pedidos_a_agenda(c.almacen, empresa, c.ahora(), c.config.zona_horaria, dias=dias)
    c.almacen.registrar_evento(eid, "pedido", f"{len(r['creadas'])} pedidos pasados a la agenda como «Por confirmar».", c.ahora())
    if request.form.get("formato") == "json":
        return {"creadas": [{"nombre": x["nombre"], "inicio": x["cita"]["inicio"].isoformat(), "sede": x["cita"]["sede"],
                             "servicio": x["cita"]["servicio"]} for x in r["creadas"]],
                "saltadas": [x["nombre"] for x in r["saltadas"]]}
    flash(f"{len(r['creadas'])} pedidos quedaron en la agenda como «Por confirmar»"
          + (f"; {len(r['saltadas'])} ya tenían cita o eran de prueba." if r["saltadas"] else "."), "ok")
    return redirect(url_for(".detalle", eid=eid))


@panel.post("/empresas/<int:eid>/mensaje-cliente")
@requiere_admin
def mensaje_cliente(eid):
    """v3.14: el admin escribe a un cliente desde el número del negocio (queda en la conversación del bot).
    Meta solo deja mandar texto libre si el cliente escribió en las últimas 24 horas.
    v3.50.1: después de las 24 horas, con `pendiente` va la plantilla consulta_pendiente en vez del texto."""
    from . import avisos as V
    c = ctx()
    empresa = _empresa_o_404(eid)
    numero = "".join(ch for ch in request.form.get("numero", "") if ch.isdigit())
    if len(numero) == 8:
        numero = "591" + numero
    texto = request.form.get("texto", "").strip()[:2000]
    plantilla = None
    if request.form.get("pendiente") == "1":
        plantilla = V.plantilla_aprobada("pendiente", (empresa.get("avisos_plantillas") or {}).get("estados") or {})
        if not plantilla:
            flash("Meta todavía no aprobó la plantilla consulta_pendiente: créala o revisa su estado en «Plantillas de Meta».", "error")
            return redirect(url_for(".detalle", eid=eid) + "#avisos")
        nombre = V.limpiar_parametro(request.form.get("nombre", "").strip()[:40] or "buen día").rstrip(".")
        texto = V.texto("pendiente", [nombre], V.config(empresa))
    como_json = request.form.get("formato") == "json"
    if len(numero) < 10 or not texto:
        if como_json:
            return {"ok": False, "motivo": "faltan_datos"}, 400
        flash("Escribe el número del cliente y el mensaje.", "error")
        return redirect(url_for(".detalle", eid=eid))
    if plantilla:
        envio = c.servicios.whatsapp_de(empresa).enviar_plantilla(numero, plantilla, "es", [nombre])
    else:
        s = E.secretos_de(empresa, c.cifrador)
        envio = c.verificador.enviar_prueba(s["whatsapp_token"], empresa.get("phone_number_id", ""), numero, texto)
    ahora = c.ahora()
    if envio.ok:
        c.almacen.agregar(eid, numero, "assistant", texto, ahora)
        c.almacen.registrar_evento(eid, "prueba", f"Mensaje del panel enviado a ...{numero[-4:]}.", ahora)
    else:
        c.almacen.registrar_evento(eid, "error", f"No se pudo escribir a ...{numero[-4:]} (código {envio.codigo}).", ahora)
    if como_json:
        return {"ok": envio.ok, "codigo": envio.codigo, "detalle": envio.detalle}
    if envio.ok:
        flash(f"Mensaje enviado a ...{numero[-4:]}.", "ok")
    else:
        flash(EXPLICACION_ENVIO.get(envio.codigo, f"Meta respondió: {envio.detalle or envio.codigo}"), "error")
    return redirect(url_for(".detalle", eid=eid))


@panel.post("/empresas/<int:eid>/estado")
@requiere_admin
def cambiar_estado(eid):
    c = ctx()
    empresa = _empresa_o_404(eid)
    nuevo = request.form.get("estado", "")
    textos = {"activa": "Bot activado: ya responde a todos los clientes.",
              "pausada": "Bot pausado: no responde a nadie.",
              "revision": "Bot en prueba: solo le responde al dueño."}
    if nuevo not in textos:
        flash("Estado desconocido.", "error")
        return redirect(url_for(".detalle", eid=eid))
    if nuevo == "activa":
        chequeos = (empresa.get("ultima_verificacion") or {}).get("chequeos", [])
        fallas = [ch for ch in chequeos if ch["estado"] == "falla"]
        if not chequeos or fallas:
            flash("Antes de activar, verifica la empresa y resuelve lo que falle.", "error")
            return redirect(url_for(".detalle", eid=eid))
    c.almacen.actualizar_empresa(eid, {"estado": nuevo}, c.ahora())
    c.almacen.registrar_evento(eid, "estado", textos[nuevo], c.ahora())
    flash(textos[nuevo], "ok")
    return redirect(url_for(".detalle", eid=eid))


@panel.post("/empresas/<int:eid>/aprendido/reaprender")
@requiere_admin
def reaprender(eid):
    """v3.20: repasa todas las respuestas a mano guardadas (en segundo plano: tarda unos minutos)."""
    import threading

    c = ctx()
    empresa = _empresa_o_404(eid)
    from datetime import timedelta as _td

    from . import aprendizaje
    eventos, chats = c.almacen.chats_con_respuestas_a_mano(eid)
    cuantas = len(aprendizaje.emparejar(eventos, chats, _td(hours=float(empresa.get("pausa_horas") or 12))))
    if request.form.get("formato") == "json" and request.form.get("solo_contar") == "1":
        return jsonify({"respuestas": cuantas, "sabe": len((empresa.get("aprendido") or {}).get("datos") or [])})
    servicios, ahora = c.servicios, c.ahora()

    def correr():
        try:
            servicios.reaprender(empresa, ahora)
        except Exception:
            import logging
            logging.getLogger(__name__).exception("Falló el repaso de lo aprendido")

    threading.Thread(target=correr, name=f"reaprender-{eid}", daemon=True).start()
    flash(f"Repasando {cuantas} respuestas a mano guardadas. Tarda unos minutos; al terminar queda anotado en la actividad.", "ok")
    if request.form.get("formato") == "json":
        return jsonify({"respuestas": cuantas, "empezado": True})
    return redirect(url_for(".detalle", eid=eid) + "#aprendido")


@panel.post("/empresas/<int:eid>/aprendido/borrar")
@requiere_admin
def borrar_aprendido(eid):
    """Borra un dato que el bot aprendió de las respuestas de la dueña (o todos)."""
    from . import aprendizaje
    c = ctx()
    empresa = _empresa_o_404(eid)
    datos = aprendizaje.config_de(empresa)
    if request.form.get("todo") == "1":
        datos["datos"], texto = [], "Se borró todo lo que el bot había aprendido."
    else:
        try:
            quitado = datos["datos"].pop(int(request.form.get("indice", "")))
            texto = f"Borrado: «{quitado['texto']}»."
        except (ValueError, IndexError):
            flash("Ese dato ya no estaba.", "error")
            return redirect(url_for(".detalle", eid=eid) + "#aprendido")
    c.almacen.actualizar_empresa(eid, {"aprendido": datos}, c.ahora())
    flash(texto, "ok")
    return redirect(url_for(".detalle", eid=eid) + "#aprendido")


@panel.post("/empresas/<int:eid>/token-verificacion")
@requiere_admin
def cambiar_token_verificacion(eid):
    """Cambia el token de verificación del webhook (D-24). No corta nada: Meta sigue
    mandando los mensajes, porque esos se firman con el App Secret y no con este token."""
    c = ctx()
    _empresa_o_404(eid)
    c.almacen.actualizar_empresa(eid, {"verify_token": E.nuevo_token_verificacion()}, c.ahora())
    c.almacen.registrar_evento(eid, "webhook", "Token de verificación cambiado.", c.ahora())
    flash("Token cambiado. El bot sigue recibiendo mensajes igual. Si algún día vuelves a tocar "
          "«Verificar y guardar» en Meta, pega antes este token nuevo.", "ok")
    return redirect(url_for(".detalle", eid=eid) + "#conexion")


@panel.post("/empresas/<int:eid>/saldo")
@requiere_admin
def saldo(eid):
    c = ctx()
    _empresa_o_404(eid)
    errores = reglas.errores_de_formato({"saldo_usd": request.form.get("saldo_usd", "").strip()})
    valor = request.form.get("saldo_usd", "").strip()
    if errores or not valor:
        flash(errores.get("saldo_usd", "Escribe el saldo."), "error")
    else:
        hoy = reglas.dia_local(c.ahora(), c.config.zona_horaria)
        c.almacen.actualizar_empresa(eid, {"saldo_usd": float(valor), "saldo_desde": hoy.isoformat()}, c.ahora())
        c.almacen.registrar_evento(eid, "saldo", f"Saldo actualizado a USD {float(valor):.2f}.", c.ahora())
        flash("Saldo actualizado. La estimación cuenta desde hoy.", "ok")
    return redirect(url_for(".detalle", eid=eid) + "#creditos")


@panel.post("/empresas/<int:eid>/borrar-cliente")
@requiere_admin
def borrar_cliente(eid):
    c = ctx()
    _empresa_o_404(eid)
    crudo = "".join(request.form.get("numero", "").split()).lower()
    # Un chat de Messenger o Instagram se guarda como fb:<PSID> o ig:<IGSID> (D-36): también se borra (C-20)
    numero = crudo if ID_SOCIAL.fullmatch(crudo) else reglas.normalizar_numero(crudo)
    if not (ID_SOCIAL.fullmatch(numero) or 8 <= len(numero) <= 15):
        flash("Escribe el número del cliente con código de país, por ejemplo 591 70000000, o su cuenta de Messenger o Instagram (fb:… o ig:…).", "error")
    else:
        n = c.almacen.borrar_cliente(eid, numero)
        c.servicios.olvidar_espera(eid, numero, c.ahora())
        c.servicios.olvidar_pendiente(eid, numero, c.ahora(), guardar=False)
        c.almacen.registrar_evento(eid, "borrado", f"Datos del cliente ...{numero[-4:]} borrados ({n} mensajes).", c.ahora())
        flash(f"Listo: se borraron {n} mensajes y la pausa de ese cliente." if n else "Ese cliente no tenía mensajes guardados.", "ok")
    return redirect(url_for(".detalle", eid=eid) + "#datos")


@panel.route("/empresas/<int:eid>/editar", methods=["GET", "POST"])
@requiere_admin
def editar(eid):
    c = ctx()
    empresa = _empresa_o_404(eid)
    errores, valores = {}, None
    if request.method == "POST":
        cambios, secretos, errores = E.leer_formulario(request.form, es_admin=True)
        if not errores:
            hoy = reglas.dia_local(c.ahora(), c.config.zona_horaria)
            E.guardar(c.almacen, c.cifrador, empresa, cambios, secretos, hoy, c.ahora())
            c.almacen.registrar_evento(eid, "editada", "Datos de la empresa actualizados.", c.ahora())
            flash("Cambios guardados.", "ok")
            return redirect(url_for(".detalle", eid=eid))
        valores = request.form
    return render_template(
        "formulario.html", modo="admin", empresa=empresa, errores=errores, valores=valores,
        mascaras=E.mascaras(empresa, c.cifrador), campos_negocio=CAMPOS_NEGOCIO,
        webhook_url=f"{url_base()}/webhook/{empresa['slug']}",
        privacidad_url=f"{url_base()}/privacidad/{empresa['slug']}",
        eliminar_url=f"{url_base()}/eliminar-datos/{empresa['slug']}",
        url_accion=url_for(".editar", eid=eid),
        url_probar=url_for(".probar", eid=eid, que="QUE"),
        url_webhook=url_for(".estado_webhook", eid=eid),
    )


@panel.post("/empresas/<int:eid>/probar/<que>")
@requiere_admin
def probar(eid, que):
    return jsonify(probar_desde_formulario(_empresa_o_404(eid), que, request.get_json(silent=True) or {}))


@panel.get("/empresas/<int:eid>/webhook")
@requiere_admin
def estado_webhook(eid):
    return jsonify(estado_del_webhook(_empresa_o_404(eid)))


def probar_desde_formulario(empresa: dict, que: str, datos: dict) -> list[dict]:
    """Prueba en vivo lo que se esta escribiendo (no se guarda nada)."""
    c = ctx()
    nuevos = {k: "".join(str(datos.get(k, "")).split()) for k in
              ("anthropic_key", "whatsapp_token", "meta_app_secret", "meta_app_id", "phone_number_id")}
    s = E.secretos_de(empresa, c.cifrador)
    s.update({k: v for k, v in nuevos.items() if v and k in E.SECRETOS})
    if que == "claude":
        return [c.verificador.claude(s["anthropic_key"], empresa.get("modelo") or reglas.MODELO_POR_DEFECTO).a_dict()]
    if que == "meta":
        return [ch.a_dict() for ch in c.verificador.meta(
            s["whatsapp_token"], nuevos["phone_number_id"] or empresa.get("phone_number_id", ""),
            nuevos["meta_app_id"] or empresa.get("meta_app_id", ""), s["meta_app_secret"], c.ahora())]
    return []


def estado_del_webhook(empresa: dict) -> dict:
    c = ctx()
    ultimo = c.almacen.actividad(empresa["id"]).get("webhook")
    return {"conectado": ultimo is not None,
            "detalle": f"Meta se conectó {reglas.hace(ultimo, c.ahora())}." if ultimo else "Esperando a Meta…"}


# ------------------------------------------------------------------ canales (v3.3)
# Messenger e Instagram se conectan desde una sola pantalla: se elige qué conectar, el bot
# busca solo la página, su cuenta de Instagram y los tokens, y dice qué falta en Meta.
import re as _re

from . import canales as K

CANALES_SOCIALES = ("messenger", "instagram")
ID_SOCIAL = _re.compile(r"(fb|ig):\d{5,40}")


def _token_para_canales(empresa: dict) -> str:
    """El token guardado para buscar páginas; si no hay, el de WhatsApp (suele ser el mismo usuario del sistema)."""
    c = ctx()
    return c.cifrador.descifrar(empresa.get("canal_token_cif", "")) or E.secretos_de(empresa, c.cifrador)["whatsapp_token"]


def _vista_canales(empresa: dict, busqueda: dict | None = None):
    c = ctx()
    actividad = c.almacen.actividad(empresa["id"])
    return render_template(
        "canales.html", e=empresa, k=K.config_de(empresa), busqueda=busqueda,
        whatsapp_listo=bool(empresa.get("phone_number_id") and empresa.get("whatsapp_token_cif")),
        token_guardado=reglas.enmascarar(_token_para_canales(empresa)),
        ultimo={canal: actividad.get(f"webhook_{canal}") for canal in CANALES_SOCIALES},
        ahora=c.ahora(), permisos=K.PERMISOS, nombres=reglas.NOMBRES_CANAL,
        webhook_url=f"{url_base()}/webhook/{empresa['slug']}",
        perfiles=_nombres_de_tarjetas(empresa),
    )


def _nombres_de_tarjetas(empresa: dict) -> dict:
    """{número: nombre} de los candidatos y probadores de WhatsApp, para reconocerlos en Canales (v3.6.1)."""
    from .clientes import nombre_de
    config, salida = K.config_de(empresa), {}
    for numero in config["probadores"] + [x.get("id", "") for x in config["candidatos"]]:
        if numero and reglas.canal_de(numero) == "whatsapp":
            t = ctx().almacen.contacto_por_numero(empresa["id"], numero)
            salida[numero] = nombre_de(t) if t else ""
    return salida


@panel.get("/empresas/<int:eid>/canales")
@requiere_admin
def canales(eid):
    return _vista_canales(_empresa_o_404(eid))


@panel.post("/empresas/<int:eid>/canales/buscar")
@requiere_admin
def canales_buscar(eid):
    """Paso 1: revisar el token y traer las páginas (con su Instagram) a las que llega."""
    c = ctx()
    empresa = _empresa_o_404(eid)
    nuevo = "".join(request.form.get("token", "").split())
    if nuevo and len(nuevo) < 50:
        flash("El token es un texto largo, sin espacios (suele empezar con EAA). Revisa que lo copiaste completo.", "error")
        return redirect(url_for(".canales", eid=eid))
    token = nuevo or _token_para_canales(empresa)
    if not token:
        flash("Pega un token de Meta con los permisos de páginas, o carga primero el de WhatsApp en Editar.", "error")
        return redirect(url_for(".canales", eid=eid))
    secretos = E.secretos_de(empresa, c.cifrador)
    ok, revision = c.conector.revisar_token(token, empresa.get("meta_app_id", ""), secretos["meta_app_secret"])
    if not ok:
        flash(revision, "error")
        return redirect(url_for(".canales", eid=eid))
    ok, paginas = c.conector.paginas(token)
    if not ok:
        flash(paginas, "error")
        return redirect(url_for(".canales", eid=eid))
    if nuevo:
        empresa = c.almacen.actualizar_empresa(eid, {"canal_token_cif": c.cifrador.cifrar(nuevo)}, c.ahora())
    # Los tokens de las páginas no van a la pantalla: se vuelven a pedir al conectar.
    sin_tokens = [{k: v for k, v in p.items() if k != "token"} for p in paginas]
    return _vista_canales(empresa, busqueda={**revision, "paginas": sin_tokens})


@panel.post("/empresas/<int:eid>/canales/conectar")
@requiere_admin
def canales_conectar(eid):
    """Paso 2: con la página elegida, suscribirla a la app, registrar el webhook y guardar."""
    c = ctx()
    empresa = _empresa_o_404(eid)
    elegidos = [canal for canal in CANALES_SOCIALES if request.form.get(canal)]
    pagina_id = request.form.get("pagina_id", "").strip()
    if not pagina_id or not elegidos:
        flash("Elige una página y al menos un canal (Messenger o Instagram).", "error")
        return redirect(url_for(".canales", eid=eid))
    token = _token_para_canales(empresa)
    secretos = E.secretos_de(empresa, c.cifrador)
    app_id, app_secret = empresa.get("meta_app_id", ""), secretos["meta_app_secret"]
    ok, paginas = c.conector.paginas(token)
    pagina = next((p for p in paginas if p["id"] == pagina_id), None) if ok else None
    if not pagina or not pagina.get("token"):
        flash(paginas if not ok else "Esa página ya no aparece con este token. Vuelve a buscar.", "error")
        return redirect(url_for(".canales", eid=eid))

    pasos = []

    def paso(clave, titulo, ok_, detalle):
        pasos.append({"clave": clave, "titulo": titulo, "estado": "ok" if ok_ else "falla", "detalle": detalle})

    ok_rev, revision = c.conector.revisar_token(token, app_id, app_secret)
    if ok_rev:
        faltan = sorted({p for canal in elegidos for p in revision["faltan"][canal]})
        if faltan:
            pasos.append({"clave": "permisos", "titulo": "Permisos del token", "estado": "atencion",
                          "detalle": "Al token le faltan: " + ", ".join(faltan) + ". Genera uno nuevo del usuario del sistema con esos permisos y vuelve a buscar."})
        else:
            paso("permisos", "Permisos del token", True, "El token tiene todos los permisos para lo que elegiste.")
    paso("pagina", f"Página «{pagina['nombre']}»", *c.conector.suscribir_pagina(pagina["id"], pagina["token"]))
    callback = f"{url_base()}/webhook/{empresa['slug']}"
    if "messenger" in elegidos:
        paso("webhook_messenger", "Webhook de Messenger",
             *c.conector.suscribir_app(app_id, app_secret, "page", K.CAMPOS_PAGINA, callback, empresa.get("verify_token", "")))
    if "instagram" in elegidos:
        if not pagina["ig_id"]:
            paso("webhook_instagram", "Instagram", False, "Esta página no tiene una cuenta profesional de Instagram unida. Únela en Meta Business Suite → Configuración → Cuentas de Instagram, y vuelve a buscar.")
        else:
            paso("webhook_instagram", f"Webhook de Instagram (@{pagina['ig_usuario']})",
                 *c.conector.suscribir_app(app_id, app_secret, "instagram", K.CAMPOS_INSTAGRAM, callback, empresa.get("verify_token", "")))

    config = K.config_de(empresa)
    config.update(pagina_id=pagina["id"], pagina_nombre=pagina["nombre"], ig_id=pagina["ig_id"], ig_usuario=pagina["ig_usuario"],
                  messenger="messenger" in elegidos, instagram="instagram" in elegidos and bool(pagina["ig_id"]),
                  pasos=pasos, conectado=c.ahora().isoformat())
    c.almacen.actualizar_empresa(eid, {"canales": config, "pagina_token_cif": c.cifrador.cifrar(pagina["token"])}, c.ahora())
    malos = [p for p in pasos if p["estado"] != "ok"]
    nombres = " e ".join(reglas.NOMBRES_CANAL[canal] for canal in elegidos)
    c.almacen.registrar_evento(eid, "canales", f"Página «{pagina['nombre']}» conectada para {nombres}"
                               + (f" ({len(malos)} cosa(s) por revisar)." if malos else "."), c.ahora())
    flash(f"Listo: {nombres} conectado." if not malos else f"Se guardó la página, pero hay {len(malos)} cosa(s) por revisar abajo.",
          "ok" if not malos else "error")
    return redirect(url_for(".canales", eid=eid))


@panel.post("/empresas/<int:eid>/canales/interruptor")
@requiere_admin
def canales_interruptor(eid):
    c = ctx()
    empresa = _empresa_o_404(eid)
    canal = request.form.get("canal", "")
    if canal not in CANALES_SOCIALES:
        flash("Canal desconocido.", "error")
        return redirect(url_for(".canales", eid=eid))
    config = K.config_de(empresa)
    if not config["pagina_id"] or (canal == "instagram" and not config["ig_id"]):
        flash(f"Primero conecta {reglas.NOMBRES_CANAL[canal]}.", "error")
        return redirect(url_for(".canales", eid=eid))
    config[canal] = request.form.get("activo") == "1"
    c.almacen.actualizar_empresa(eid, {"canales": config}, c.ahora())
    texto = f"{reglas.NOMBRES_CANAL[canal]} {'encendido' if config[canal] else 'apagado'}: el bot {'responde' if config[canal] else 'ya no responde'} ahí."
    c.almacen.registrar_evento(eid, "canales", texto, c.ahora())
    flash(texto, "ok")
    return redirect(url_for(".canales", eid=eid))


@panel.post("/empresas/<int:eid>/canales/probador")
@requiere_admin
def canales_probador(eid):
    """En prueba, en Messenger e Instagram el bot solo responde a las cuentas marcadas aquí."""
    c = ctx()
    empresa = _empresa_o_404(eid)
    destino = "".join(request.form.get("id", "").split()).lower()
    if not ID_SOCIAL.fullmatch(destino):
        destino = reglas.normalizar_numero(destino)  # v3.6.1: también números de WhatsApp
        if not 8 <= len(destino) <= 15:
            flash("Esa cuenta no es válida: escribe el número de WhatsApp con código de país, por ejemplo 591 70000000.", "error")
            return redirect(url_for(".canales", eid=eid) + "#probadores")
    config = K.config_de(empresa)
    if request.form.get("accion") == "quitar":
        config["probadores"] = [x for x in config["probadores"] if x != destino]
        texto = f"La cuenta ...{destino[-4:]} ya no es de prueba."
    else:
        if destino not in config["probadores"]:
            config["probadores"] = config["probadores"] + [destino]
        config["candidatos"] = [x for x in config["candidatos"] if x.get("id") != destino]
        texto = f"La cuenta ...{destino[-4:]} queda para probar: el bot le responde aunque esté en prueba."
    c.almacen.actualizar_empresa(eid, {"canales": config}, c.ahora())
    c.almacen.registrar_evento(eid, "canales", texto, c.ahora())
    flash(texto, "ok")
    return redirect(url_for(".canales", eid=eid))


def chequeo_canales(empresa: dict) -> list:
    """Para Verificar todo: si hay una página conectada, que siga suscrita y su token sirva."""
    from .verificaciones import Chequeo
    c = ctx()
    config = K.config_de(empresa)
    if not config["pagina_id"] or not (config["messenger"] or config["instagram"]):
        return []
    token = c.cifrador.descifrar(empresa.get("pagina_token_cif", ""))
    ok, detalle = c.conector.pagina_suscrita(config["pagina_id"], token, empresa.get("meta_app_id", ""))
    return [Chequeo("canales", f"Messenger e Instagram ({config['pagina_nombre'] or 'página'})", "ok" if ok else "atencion", detalle)]


# ------------------------------------------------------------------ coexistencia (v3.4)
# El bot responde en el número del WhatsApp Business del negocio sin sacarlo de la app del
# celular. La conexión la hace Meta (Embedded Signup) desde esta pantalla; el panel cambia el
# código por el token del negocio, suscribe la app y pide las dos sincronizaciones (D-41 a D-44).
from . import coexistencia as X

NUMERO_ID = _re.compile(r"\d{6,25}")
# La pantalla de coexistencia carga el SDK de Meta: solo ella permite connect.facebook.net y facebook.com.
CSP_COEXISTENCIA = (
    "default-src 'self'; script-src 'self' https://connect.facebook.net; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
    "img-src 'self' data: https://*.facebook.com https://*.fbcdn.net; "
    "frame-src https://*.facebook.com; connect-src 'self' https://*.facebook.com https://*.facebook.net; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)


def _vista_coexistencia(empresa: dict, resultado: dict | None = None):
    c = ctx()
    config = X.config_de(empresa)
    pendientes = [t for t in X.SINCRONIZACIONES if not (config["sincronizacion"].get(t) or {}).get("request_id")]
    puede, motivo = X.puede_sincronizar(config, pendientes[0], c.ahora()) if pendientes else (False, "")
    respuesta = current_app.make_response(render_template(
        "coexistencia.html", e=empresa, x=config, resultado=resultado,
        app_id=empresa.get("meta_app_id", ""), version=c.config.graph_version,
        pendientes=pendientes, puede_sincronizar=puede, motivo_sincronizar=motivo,
        nombres_sync=X.NOMBRES_SINCRONIZACION, prueba=(config.get("prueba") or {}),
        dominio=url_base(), ultimo=c.almacen.actividad(empresa["id"]),
    ))
    respuesta.headers["Content-Security-Policy"] = CSP_COEXISTENCIA
    return respuesta


@panel.get("/empresas/<int:eid>/coexistencia")
@requiere_admin
def coexistencia(eid):
    return _vista_coexistencia(_empresa_o_404(eid))


@panel.post("/empresas/<int:eid>/coexistencia/configuracion")
@requiere_admin
def coexistencia_configuracion(eid):
    """Guarda el ID de la configuración de «Inicio de sesión con Facebook para empresas»."""
    c = ctx()
    empresa = _empresa_o_404(eid)
    config_id = "".join(request.form.get("config_id", "").split())
    if not NUMERO_ID.fullmatch(config_id):
        flash("El ID de la configuración son solo números (lo da Meta al crear la configuración).", "error")
    else:
        config = X.config_de(empresa)
        config["config_id"] = config_id
        c.almacen.actualizar_empresa(eid, {"coexistencia": config}, c.ahora())
        c.almacen.registrar_evento(eid, "coexistencia", "Coexistencia: ID de la configuración de Meta guardado.", c.ahora())
        flash("Listo: ya se puede conectar el WhatsApp Business.", "ok")
    return redirect(url_for(".coexistencia", eid=eid))


def _sincronizar(empresa: dict, config: dict, token: str, pasos: list) -> dict:
    """Asegura los campos del webhook y pide las sincronizaciones que falten, en orden."""
    c = ctx()
    secretos = E.secretos_de(empresa, c.cifrador)
    callback = f"{url_base()}/webhook/{empresa['slug']}"
    ok, detalle = c.conector.suscribir_app(empresa.get("meta_app_id", ""), secretos["meta_app_secret"], "whatsapp_business_account",
                                           X.CAMPOS_WABA, callback, empresa.get("verify_token", ""))
    pasos.append({"clave": "campos", "titulo": "Avisos del celular, historial y contactos", "estado": "ok" if ok else "falla",
                  "detalle": "El webhook recibe lo que se escribe desde el celular, el historial y los contactos." if ok else detalle})
    if not ok:
        return config
    for tipo in X.SINCRONIZACIONES:
        if (config["sincronizacion"].get(tipo) or {}).get("request_id"):
            continue
        puede, motivo = X.puede_sincronizar(config, tipo, c.ahora())
        titulo = f"Sincronizar {X.NOMBRES_SINCRONIZACION[tipo]}"
        if not puede:
            pasos.append({"clave": tipo, "titulo": titulo, "estado": "falla", "detalle": motivo})
            break
        ok, dato = c.registro.sincronizar(config["phone_number_id"], token, tipo)
        if ok:
            config["sincronizacion"] = {**config["sincronizacion"], tipo: {"request_id": dato, "fecha": c.ahora().isoformat()}}
            pasos.append({"clave": tipo, "titulo": titulo, "estado": "ok", "detalle": "Pedida. Meta la manda por partes en los próximos minutos."})
        else:
            if "only available to WhatsApp Business App phone numbers onboarded" in str(dato):
                # Pasó el 28/11/2026 al conectar por el mismo portafolio (C-26): Meta no da esta API
                dato = ("Meta no deja pedir los contactos ni el historial cuando el número se conectó con el token del sistema "
                        "(mismo portafolio, sin terminar su registro). El bot funciona igual; las tarjetas de clientes "
                        "se arman con los mensajes que lleguen desde ahora.")
            pasos.append({"clave": tipo, "titulo": titulo, "estado": "falla", "detalle": dato})
            break
    return config


@panel.post("/empresas/<int:eid>/coexistencia/finalizar")
@requiere_admin
def coexistencia_finalizar(eid):
    """Lo llama la pantalla cuando Meta termina el registro (código + id de la cuenta de WhatsApp)."""
    c = ctx()
    empresa = _empresa_o_404(eid)
    datos = request.get_json(silent=True) or {}
    codigo = str(datos.get("code") or "").strip()
    waba_id = str(datos.get("waba_id") or "").strip()
    pedido_numero = str(datos.get("phone_number_id") or "").strip()
    # v3.4.1: el id de la cuenta de WhatsApp es opcional. Si Meta no mandó su mensaje (pasó el
    # 09/11/2026), se busca con el token: debug_token dice a qué cuentas da acceso (C-22).
    if not codigo or len(codigo) > 2000 or (waba_id and not NUMERO_ID.fullmatch(waba_id)) \
            or (pedido_numero and not NUMERO_ID.fullmatch(pedido_numero)):
        return jsonify({"ok": False, "mensaje": "Meta no devolvió los datos del registro. Vuelve a intentarlo."}), 400
    eventos = [str(e)[:60] for e in (datos.get("eventos") or [])[:10] if isinstance(e, str)]

    pasos = []

    def fallo(clave, titulo, detalle):
        pasos.append({"clave": clave, "titulo": titulo, "estado": "falla", "detalle": detalle})
        meta_dijo = f" Meta avisó: {', '.join(eventos)}." if eventos else " Meta no mandó avisos del registro."
        c.almacen.registrar_evento(eid, "error", f"Coexistencia: no se pudo conectar ({titulo.lower()}: {detalle}).{meta_dijo} "
                                   "No se cambió nada.", c.ahora())
        return jsonify({"ok": False, "mensaje": f"No se pudo conectar: {detalle} No se cambió nada en el bot.", "pasos": pasos})

    secretos = E.secretos_de(empresa, c.cifrador)
    app_id = empresa.get("meta_app_id", "")
    ok, token = c.registro.canjear_codigo(app_id, secretos["meta_app_secret"], codigo)
    if not ok:
        return fallo("codigo", "Código del registro", token)
    pasos.append({"clave": "codigo", "titulo": "Código del registro", "estado": "ok", "detalle": "Meta dio el token del negocio."})

    if not waba_id:
        ok, wabas = c.registro.wabas_del_token(app_id, secretos["meta_app_secret"], token)
        if not ok or not wabas:
            if ok and not eventos:
                # Pasó el 09/11/2026: la ventana se cerró sola, sin pantallas ni código (C-23)
                return fallo("waba", "Cuenta de WhatsApp", "La ventana de Meta se cerró sin mostrar el registro de WhatsApp (no hubo paso del código). "
                             "Revisa que la configuración del inicio de sesión tenga el producto WhatsApp Cloud API.")
            return fallo("waba", "Cuenta de WhatsApp", wabas if not ok else
                         "El registro no dio acceso a ninguna cuenta de WhatsApp. ¿Se confirmó el código en el celular?")
        if len(wabas) > 1:
            con_app = []
            for candidata in wabas:
                ok_n, nums = c.registro.numeros_de(candidata, token)
                if ok_n and any(n.get("is_on_biz_app") for n in nums):
                    con_app.append(candidata)
            if len(con_app) != 1:
                return fallo("waba", "Cuenta de WhatsApp", "El registro dio acceso a varias cuentas de WhatsApp y no se sabe cuál es la del celular.")
            wabas = con_app
        waba_id = wabas[0]

    resultado = _conectar_numero(c, eid, empresa, waba_id, pedido_numero, token, pasos)
    if not resultado["ok"]:
        pasos.pop()  # `fallo` lo vuelve a anotar y además deja el aviso en la Actividad
        return fallo(resultado["clave"], resultado["titulo"], resultado["detalle"])
    return jsonify({"ok": True, "mensaje": resultado["mensaje"], "pasos": pasos})


def _conectar_numero(c, eid: int, empresa: dict, waba_id: str, pedido_numero: str, token: str, pasos: list) -> dict:
    """Revisa que el número esté en la coexistencia, suscribe la cuenta y deja al bot usándolo.

    Lo usan el final del registro de Meta (token del negocio) y la conexión con el token del
    sistema cuando la app y el número están en el mismo portafolio (error 3441128, C-26).
    Devuelve {"ok": True, "mensaje"} o {"ok": False, "clave", "titulo", "detalle"} sin cambiar nada.
    """
    def falla(clave, titulo, detalle):
        pasos.append({"clave": clave, "titulo": titulo, "estado": "falla", "detalle": detalle})
        return {"ok": False, "clave": clave, "titulo": titulo, "detalle": detalle}

    ok, numeros = c.registro.numeros_de(waba_id, token)
    numero = X.elegir_numero(numeros, pedido_numero) if ok else None
    if not numero:
        return falla("numero", "Número de WhatsApp", numeros if not ok else "No se encontró el número en la cuenta de WhatsApp.")
    ok, info = c.registro.numero(str(numero["id"]), token)
    if not ok:
        return falla("numero", "Número de WhatsApp", info)
    if not info.get("is_on_biz_app"):
        # Si el número no está en la app del celular, esto no es coexistencia: no se toca nada.
        return falla("numero", "Número de WhatsApp", "Ese número no está en la app WhatsApp Business del celular.")
    if info.get("platform_type") != "CLOUD_API":
        # Meta: tras la coexistencia, is_on_biz_app = true y platform_type = CLOUD_API. Si no, el
        # paso del código en el celular no se completó y el bot no podría usar el número (v3.4.3, C-24).
        return falla("numero", "Número de WhatsApp", "El número sigue solo en la app del celular: el paso del código en el celular no se completó "
                     f"(Meta dice platform_type = {info.get('platform_type') or 'vacío'}).")
    pasos.append({"clave": "numero", "titulo": "Número de WhatsApp", "estado": "ok",
                  "detalle": f"{info.get('display_phone_number') or numero.get('display_phone_number', '')} "
                             f"({info.get('verified_name') or numero.get('verified_name', '')}), sigue en la app del celular."})

    ok, detalle = c.registro.suscribir_waba(waba_id, token)
    if not ok:
        return falla("waba", "Cuenta de WhatsApp", detalle)
    pasos.append({"clave": "waba", "titulo": "Cuenta de WhatsApp", "estado": "ok", "detalle": detalle})

    # Desde aquí el bot usa el número del negocio. El de prueba queda guardado para volver.
    config = X.config_de(empresa)
    prueba = config.get("prueba") or {}
    if empresa.get("phone_number_id") and str(empresa.get("phone_number_id")) != str(numero["id"]) and not prueba:
        prueba = {"phone_number_id": empresa.get("phone_number_id", ""), "whatsapp_token_cif": empresa.get("whatsapp_token_cif", "")}
    config.update(estado="conectada", waba_id=waba_id, phone_number_id=str(numero["id"]),
                  numero=info.get("display_phone_number") or numero.get("display_phone_number", ""),
                  nombre=info.get("verified_name") or numero.get("verified_name", ""),
                  conectada=c.ahora().isoformat(), sincronizacion={}, prueba=prueba)
    empresa = c.almacen.actualizar_empresa(eid, {"phone_number_id": str(numero["id"]), "whatsapp_token_cif": c.cifrador.cifrar(token),
                                                 "coexistencia": config}, c.ahora())
    config = _sincronizar(empresa, config, token, pasos)
    config["pasos"] = pasos
    c.almacen.actualizar_empresa(eid, {"coexistencia": config}, c.ahora())
    malos = [p for p in pasos if p["estado"] != "ok"]
    c.almacen.registrar_evento(eid, "coexistencia", f"Coexistencia: el bot quedó conectado al número {config['numero']}"
                               + (f" ({len(malos)} cosa(s) por revisar)." if malos else "."), c.ahora())
    return {"ok": True, "mensaje": "Listo: el bot quedó conectado al WhatsApp Business." if not malos else
            "El bot quedó conectado, pero hay cosas por revisar abajo."}


@panel.post("/empresas/<int:eid>/coexistencia/mismo-portafolio")
@requiere_admin
def coexistencia_mismo_portafolio(eid):
    """Meta no comparte el número cuando la app y el WhatsApp están en el mismo portafolio
    (error 3441128). Como la app es del negocio, el bot usa el token del sistema que ya tiene
    (el usuario del sistema debe tener asignada la cuenta de WhatsApp). C-26, D-46."""
    c = ctx()
    empresa = _empresa_o_404(eid)
    waba_id = request.form.get("waba_id", "").strip()
    pedido_numero = request.form.get("phone_number_id", "").strip()
    if not NUMERO_ID.fullmatch(waba_id) or (pedido_numero and not NUMERO_ID.fullmatch(pedido_numero)):
        flash("Escribe el identificador de la cuenta de WhatsApp (solo números) y, si lo tienes, el del número.", "error")
        return redirect(url_for(".coexistencia", eid=eid))
    token = E.secretos_de(empresa, c.cifrador).get("whatsapp_token", "")
    if not token:
        flash("La empresa no tiene guardado el token de WhatsApp (del usuario del sistema).", "error")
        return redirect(url_for(".coexistencia", eid=eid))
    pasos = [{"clave": "codigo", "titulo": "Token del sistema", "estado": "ok",
              "detalle": "Se usa el token de WhatsApp guardado (la app y el número son del mismo portafolio)."}]
    resultado = _conectar_numero(c, eid, empresa, waba_id, pedido_numero, token, pasos)
    if not resultado["ok"]:
        c.almacen.registrar_evento(eid, "error", f"Coexistencia: no se pudo conectar con el token del sistema "
                                   f"({resultado['titulo'].lower()}: {resultado['detalle']}). No se cambió nada.", c.ahora())
        config = X.config_de(c.almacen.empresa(eid))
        config["pasos"] = pasos
        c.almacen.actualizar_empresa(eid, {"coexistencia": config}, c.ahora())
        flash(f"No se pudo conectar: {resultado['detalle']} No se cambió nada en el bot.", "error")
    else:
        flash(resultado["mensaje"], "ok")
    return redirect(url_for(".coexistencia", eid=eid))


@panel.post("/empresas/<int:eid>/coexistencia/sincronizar")
@requiere_admin
def coexistencia_sincronizar(eid):
    c = ctx()
    empresa = _empresa_o_404(eid)
    config = X.config_de(empresa)
    pasos = []
    config = _sincronizar(empresa, config, E.secretos_de(empresa, c.cifrador)["whatsapp_token"], pasos)
    config["pasos"] = (config.get("pasos") or []) + pasos
    c.almacen.actualizar_empresa(eid, {"coexistencia": config}, c.ahora())
    malos = [p for p in pasos if p["estado"] != "ok"]
    flash("Sincronización pedida." if not malos else malos[0]["detalle"], "ok" if not malos else "error")
    return redirect(url_for(".coexistencia", eid=eid))


@panel.post("/empresas/<int:eid>/coexistencia/volver")
@requiere_admin
def coexistencia_volver(eid):
    """El bot vuelve a usar el número de prueba. No desconecta nada en Meta ni en el celular."""
    c = ctx()
    empresa = _empresa_o_404(eid)
    config = X.config_de(empresa)
    prueba = config.get("prueba") or {}
    if not prueba.get("phone_number_id"):
        flash("No hay un número de prueba guardado.", "error")
        return redirect(url_for(".coexistencia", eid=eid))
    config["estado"] = "sin_conectar"
    c.almacen.actualizar_empresa(eid, {"phone_number_id": prueba["phone_number_id"], "whatsapp_token_cif": prueba["whatsapp_token_cif"],
                                       "coexistencia": config}, c.ahora())
    texto = (f"El bot volvió al número de prueba ({prueba['phone_number_id']}). El WhatsApp Business del celular sigue igual; "
             "para cortar la coexistencia del todo, se desconecta desde la app del celular.")
    c.almacen.registrar_evento(eid, "coexistencia", texto, c.ahora())
    flash(texto, "ok")
    return redirect(url_for(".coexistencia", eid=eid))



# ------------------------------------------------------------------ v3.9.1: probar el bot desde el panel
NUMERO_SIMULADOR = "59100000000"  # no es un número real: es el chat de prueba del panel


class _Capturador:
    """Hace de WhatsApp para el simulador: guarda lo que el bot mandaría, sin mandarlo."""
    def __init__(self):
        self.salidas = []

    def _ok(self):
        from .whatsapp import Envio
        return Envio(True, 200)

    def enviar_texto(self, numero, texto):
        self.salidas.append(("texto" if numero == NUMERO_SIMULADOR else "aviso al dueño", texto))
        return self._ok()

    def enviar_botones(self, numero, texto, opciones):
        self.salidas.append(("botones", f"{texto}  [{' | '.join(opciones)}]"))
        return self._ok()

    def enviar_imagen(self, numero, url, pie=""):
        self.salidas.append(("imagen", f"{pie} ({url})"))
        return self._ok()

    def marcar_escribiendo(self, *a, **k):
        return None

    def descargar_media(self, media_id, **_):
        return False, (None, "simulador")


@panel.route("/empresas/<int:eid>/probar", methods=["GET", "POST"])
@requiere_admin
def probar_bot(eid):
    import uuid
    from .reglas import MensajeEntrante
    c = ctx()
    empresa = _empresa_o_404(eid)
    salidas, resultado = [], ""
    if request.method == "POST":
        if request.form.get("reiniciar"):
            c.almacen.borrar_cliente(eid, NUMERO_SIMULADOR)
        else:
            texto = request.form.get("texto", "").strip()[:1500]
            if texto:
                cap = _Capturador()
                msg = MensajeEntrante(f"sim-{uuid.uuid4().hex}", NUMERO_SIMULADOR, "text", texto)
                resultado = c.servicios.simulador(cap).atender(empresa, msg, c.ahora())
                salidas = cap.salidas
    historial = c.almacen.historial(eid, NUMERO_SIMULADOR)[-30:]
    return render_template("probar.html", empresa=empresa, historial=historial, salidas=salidas, resultado=resultado)
