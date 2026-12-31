"""Filtros para las plantillas: dinero, tokens, fechas y tiempos relativos."""
import re
from datetime import date, datetime

from markupsafe import Markup, escape

from . import reglas
from .seguridad import token_csrf

MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def dinero(valor) -> str:
    if valor is None:
        return "—"
    valor = float(valor)
    if 0 < valor < 0.01:
        return f"USD {valor:.4f}"
    return f"USD {valor:,.2f}"


def tokens(n) -> str:
    n = int(n or 0)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} M".replace(".", ",")
    if n >= 1_000:
        return f"{n / 1_000:.1f} mil".replace(".", ",")
    return str(n)


def fecha(d) -> str:
    if d is None:
        return "—"
    if isinstance(d, datetime):
        d = d.date()
    return f"{d.day} {MESES[d.month - 1]}"


def fecha_anio(d) -> str:
    """'4 ene 2027': para fechas que pueden caer en otro año."""
    if d is None:
        return "—"
    if isinstance(d, datetime):
        d = d.date()
    return f"{d.day} {MESES[d.month - 1]} {d.year}"


def duracion(dias) -> tuple:
    """(cifra, unidad) para mostrar en grande: 298 -> (298, 'días'); 2922 -> (8, 'años')."""
    dias = int(dias or 0)
    if dias >= 365:
        anios = dias // 365
        return anios, "año" if anios == 1 else "años"
    return dias, "día" if dias == 1 else "días"


def telefono(numero: str) -> str:
    numero = numero or ""
    if numero.startswith("591") and len(numero) == 11:
        return f"+591 {numero[3:]}"
    return f"+{numero}" if numero else "—"


MESES_LARGOS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
                "octubre", "noviembre", "diciembre")


def dia_largo(d) -> str:
    """'lunes 9 de nov'"""
    if isinstance(d, datetime):
        d = d.date()
    return f"{reglas.DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]}"


_TELEFONO = re.compile(r"\+\d{8,15}\b")


def con_telefonos(texto: str) -> Markup:
    """v3.45: el texto tal cual, con cada «+591…» para tocar y llamar."""
    return Markup(_TELEFONO.sub(lambda m: f'<a href="tel:{m[0]}">{m[0]}</a>', str(escape(texto))))


def registrar_filtros(app):
    from zoneinfo import ZoneInfo

    from .app import ctx

    def hora(momento) -> str:
        return momento.astimezone(ZoneInfo(ctx().config.zona_horaria)).strftime("%H:%M") if momento else "—"

    def dia_local(momento):
        return momento.astimezone(ZoneInfo(ctx().config.zona_horaria)).date()

    app.jinja_env.filters.update(con_telefonos=con_telefonos, fecha_anio=fecha_anio, dinero=dinero, tokens=tokens, fecha=fecha, telefono=telefono, duracion=duracion,
                                 hora=hora, dia_local=dia_local, dia_largo=dia_largo, bs=reglas.bolivianos,
                                 estado_cita=lambda e: reglas.ESTADOS_CITA.get(e, e),
                                 etapa=lambda e: reglas.ETAPAS.get(e, e),
                                 mes_largo=lambda m: MESES_LARGOS[m - 1])

    @app.context_processor
    def comunes():
        ahora = ctx().ahora()
        return {"ahora": ahora, "csrf": token_csrf, "hace": lambda dt: reglas.hace(dt, ahora),
                # v3.8: elección del modelo de IA en el formulario de la empresa
                "modelos": reglas.MODELOS, "costo_cada_100": reglas.costo_cada_100,
                "modelo_por_defecto": reglas.MODELO_POR_DEFECTO}
