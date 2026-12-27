"""v3.29: después de cada cita, la doctora cuenta por WhatsApp cuántas sesiones faltan, cada cuánto y cuánto cobró
(pedido de Hugo del 27/12/2026: «preguntarle cuántas sesiones, cada cuánto y cuánto le cobró»).

- **Pregunta** (BOT-RF-107): cuando el paciente terminó la encuesta (o ella dijo que vino). Una sola para varios pacientes.
- **Respuesta** (BOT-RF-107): escribe como quiera; el modelo económico la pasa a datos y el bot le repite lo que anotó.
- **Seguimiento** (BOT-RF-108): cuando toca la siguiente sesión y no hay cita, el bot le escribe al paciente.
- **Cuentas** (BOT-RF-109): de noche, quién vino y cuánto entró en cada consultorio; el domingo, la semana.

Este módulo solo decide y arma textos: no manda mensajes ni guarda nada. Eso lo hace servicios.py.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, time, timedelta

from . import avisos, encuesta, pendientes, reglas

HORARIO = (time(8, 0), time(22, 30))
ESPERA = timedelta(minutes=20)       # si el paciente dejó la encuesta a medias, no se espera más que esto
RECIENTE = timedelta(hours=36)       # no se pregunta por citas más viejas
VIGENCIA = timedelta(hours=20)       # hasta cuándo un mensaje de ella puede ser la respuesta (o una corrección)
MAXIMO = 12
CIERRE = (time(22, 15), time(23, 30))    # el resumen de la noche: Top Center atiende hasta las 22:00
SEMANA = (time(18, 0), time(21, 0))      # el de la semana, el domingo
SEGUIR = (time(10, 0), time(19, 0))      # a qué hora se le escribe al paciente «ya te toca»
TARDE = 14                               # días después de la fecha que tocaba en que ya no se le escribe

_PARECE = re.compile(r"\d|\b(?:sesi\w+|cobr\w+|pag\w+|deb\w+|sald\w+|nada|ninguna|semana\w*|quincen\w*|mensual|mes|dias?|qr|transf\w*|tarjeta|efectivo|gratis|"
                     r"una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)\b")

SISTEMA = """Pasas a datos lo que una doctora contesta por WhatsApp sobre los pacientes que atendió hoy.
Responde SOLO un JSON, sin explicación: {"responde": true, "pacientes": [{"n": 1, "sesiones": 5, "cada_dias": 7, "cobrado": 250, "debe": 0, "pago": "qr", "nota": ""}]}
- "n" es el número del paciente en la lista. Incluye solo a los pacientes de los que habla.
- "sesiones": cuántas sesiones le FALTAN después de la de hoy. Si dice que ya no necesita más, 0.
- "cada_dias": cada cuántos días (cada semana = 7, cada quince días = 15, cada mes = 30).
- "cobrado": lo que cobró hoy, en bolivianos. "debe": lo que le quedó debiendo. "pago": efectivo, qr, transferencia u otro.
- "nota": una indicación para el paciente, si la da. Copia sus palabras.
- Lo que no dijo va en null. Nunca calcules ni supongas un número que no escribió.
- Un paciente puede tener dos visitas en la lista: usa la fecha y la hora para saber cuál es; si no dice cuál, es la más nueva.
- Si no nombra a nadie, habla del paciente marcado «última pregunta», siempre que haya uno solo así.
- Si no se sabe de qué paciente habla, no lo incluyas.
- Si el mensaje trata de otra cosa, responde {"responde": false, "pacientes": []}."""


# ------------------------------------------------------------------ qué preguntar
def por_preguntar(almacen, empresa: dict, ahora: datetime, zona: str) -> list[dict]:
    """Los que vinieron y todavía no se le preguntó a la doctora, del primero al último."""
    if not pendientes.config(empresa)["sesiones"] or not HORARIO[0] <= avisos._local(ahora, zona).time() <= HORARIO[1]:
        return []
    listos = [s for s in almacen.seguimientos(empresa["id"], limite=60) if s["asistio"] and not s["preguntado"]
              and s["inicio"] <= ahora <= s["inicio"] + RECIENTE
              and (s["paso"] in ("proxima", "fin") or ahora - s["actualizada"] >= ESPERA)]
    return sorted(listos, key=lambda s: (s["inicio"], s["id"]))[:MAXIMO]


def _uno(s: dict, zona: str, con_dia: bool = False) -> str:
    detalle = encuesta.resumen(s)
    texto = f"{s['paciente_nombre']} ({avisos._local(s['inicio'], zona):{'%d/%m %H:%M' if con_dia else '%H:%M'}}{', ' + s['sede'] if s.get('sede') else ''})"
    texto += f": {detalle}." if detalle else "."
    if s.get("faltan"):
        texto += f" Le {'queda' if s['faltan'] == 1 else 'quedan'} {_sesiones(s['faltan'])}."
    return texto


def texto_pregunta(seguimientos: list[dict], zona: str) -> str:
    primero = avisos.primer_nombre(seguimientos[0]["paciente_nombre"])
    if len(seguimientos) == 1:
        return (f"Vino {_uno(seguimientos[0], zona)}\n\n¿Cuántas sesiones le faltan, cada cuánto y cuánto cobraste? "
                "Por ejemplo: «5 más, cada semana, 250 por QR». Si no necesita más: «ninguna, 250».")
    con_dia = len({reglas.dia_local(s["inicio"], zona) for s in seguimientos}) > 1
    return ("Vinieron:\n" + "\n".join(f"• {_uno(s, zona, con_dia)}" for s in seguimientos)
            + f"\n\n¿Cuántas sesiones le faltan a cada uno, cada cuánto y cuánto cobraste? Por ejemplo: «{primero} 5 más, cada semana, 250».")


# ------------------------------------------------------------------ qué contestó
def parece_respuesta(texto: str) -> bool:
    return bool(_PARECE.search(reglas._plano(texto)))


def para_leer(texto: str, seguimientos: list[dict], ahora: datetime, zona: str, ultimas: list[int] | None = None) -> str:
    """`ultimas`: las citas de la última pregunta, para saber de quién habla si no lo nombra."""
    lista = "\n".join(f"{i}. {s['paciente_nombre']}, {avisos._local(s['inicio'], zona):%d/%m %H:%M}{' (última pregunta)' if s.get('cita_id') in (ultimas or []) else ''}" for i, s in enumerate(seguimientos, 1))
    return f"Visitas (hoy es {avisos._local(ahora, zona):%d/%m}):\n{lista}\n\nMensaje de la doctora:\n<<<{texto[:1500]}>>>"


def _entero(valor, tope: int) -> int | None:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor != int(valor) or not 0 <= valor <= tope:
        return None
    return int(valor)


def _monto(valor) -> float | None:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not 0 <= valor <= 100000:
        return None
    return round(float(valor), 2)


def leer(respuesta: str, cuantos: int) -> list[dict] | None:
    """[{«n», «faltan», «cada_dias», «cobrado», «saldo», «metodo_pago», «indicacion»}] solo con lo que dijo; None si hablaba de otra cosa."""
    m = re.search(r"\{.*\}", respuesta or "", re.S)
    try:
        datos = json.loads(m.group(0)) if m else {}
    except ValueError:
        return []
    if not isinstance(datos, dict) or datos.get("responde") is False:
        return None
    salida, vistos = [], set()
    for p in datos.get("pacientes") if isinstance(datos.get("pacientes"), list) else []:
        n = _entero(p.get("n"), cuantos) if isinstance(p, dict) else None
        if not n or n in vistos:
            continue
        cada = _entero(p.get("cada_dias"), 365)
        pago = str(p.get("pago") or "").strip().lower()
        leido = {"faltan": _entero(p.get("sesiones"), 100), "cada_dias": cada or None, "cobrado": _monto(p.get("cobrado")), "saldo": _monto(p.get("debe")),
                 "metodo_pago": pago if pago in reglas.METODOS_PAGO else None, "indicacion": str(p.get("nota") or "").strip()[:300] or None}
        leido = {k: v for k, v in leido.items() if v is not None}
        if leido:
            vistos.add(n)
            salida.append({"n": n, **leido})
    return salida


def _bs(monto) -> str:
    entero = f"{monto:,.0f}".replace(",", ".") if monto == int(monto) else f"{monto:,.2f}".translate(str.maketrans(",.", ".,"))
    return f"Bs {entero}"


def _sesiones(n: int) -> str:
    return "1 sesión" if n == 1 else f"{n} sesiones"


def _cada(dias: int) -> str:
    return {1: "cada día", 7: "cada semana", 14: "cada 2 semanas", 15: "cada 15 días", 30: "cada mes"}.get(dias, f"cada {dias} días")


def texto_plan(s: dict, con_dinero: bool = True) -> str:
    """«Le faltan 5 sesiones, cada semana. Debe Bs 100», para la ficha y el «Anotado»."""
    partes = []
    if s.get("faltan") is not None:
        partes.append("ya no le faltan sesiones" if s["faltan"] == 0 else f"le {'falta' if s['faltan'] == 1 else 'faltan'} {_sesiones(s['faltan'])}"
                      + (f", {_cada(s['cada_dias'])}" if s.get("cada_dias") else ""))
    if con_dinero and s.get("cobrado") is not None:
        partes.append(f"cobraste {_bs(s['cobrado'])}" + (f" ({'QR' if s['metodo_pago'] == 'qr' else s['metodo_pago']})" if s.get("metodo_pago") not in (None, "", "otro") else ""))
    if con_dinero and s.get("saldo"):
        partes.append(f"te debe {_bs(s['saldo'])}")
    if s.get("indicacion"):
        partes.append(f"nota: «{s['indicacion']}»")
    return "; ".join(partes)


def texto_anotado(anotados: list[dict], sin_contestar: list[str]) -> str:
    lineas = [f"• {a['paciente_nombre']}: {texto_plan(a)}." for a in anotados]
    texto = "Anotado ✅\n" + "\n".join(lineas) + "\nSi algo está mal, escríbemelo de nuevo."
    if sin_contestar:
        texto += f"\n\n¿Y {pendientes._juntar(sin_contestar)}?"
    return texto


NO_ENTENDI = "No lo entendí bien. ¿Me lo escribes así? «{nombre} 5 más, cada semana, 250»."


# ------------------------------------------------------------------ «ya te toca tu sesión»
def les_toca(almacen, empresa: dict, ahora: datetime, zona: str) -> list[dict]:
    """El último seguimiento de cada paciente al que ya le toca otra sesión y no tiene cita."""
    if not pendientes.config(empresa)["sesiones"] or not SEGUIR[0] <= avisos._local(ahora, zona).time() <= SEGUIR[1]:
        return []
    eid, salida = empresa["id"], []
    con_cita = {c["paciente_id"] for c in almacen.citas(eid, ahora, ahora + timedelta(days=90)) if c["estado"] in pendientes.VIVAS}
    for s in almacen.planes(eid):
        if s["paciente_id"] in con_cita:
            continue
        toca = reglas.dia_local(s["inicio"], zona) + timedelta(days=s["cada_dias"])
        antes = 2 if s["cada_dias"] >= 7 else 1 if s["cada_dias"] > 1 else 0
        hoy = reglas.dia_local(ahora, zona)
        if toca - timedelta(days=antes) <= hoy <= toca + timedelta(days=TARDE):
            salida.append(s)
    return salida


# ------------------------------------------------------------------ las cuentas
def cuentas(almacen, empresa: dict, desde: datetime, hasta: datetime) -> dict:
    """{«vinieron», «no», «entro», «por_sede»: [(sede, monto)], «sin_cobro»: nombres, «deben»: [(nombre, monto)]}"""
    citas = [c for c in almacen.citas(empresa["id"], desde, hasta) if desde <= c["inicio"] < hasta]
    vinieron = [c for c in citas if c["estado"] == "atendida"]
    sedes: dict[str, float] = {}
    for c in vinieron:
        if c["cobrado"]:
            sede = c.get("sede") or "Sin consultorio"
            sedes[sede] = sedes.get(sede, 0) + c["cobrado"]
    ids = {c["id"] for c in vinieron}
    deben = [(s["paciente_nombre"], s["saldo"]) for s in almacen.seguimientos(empresa["id"], limite=400) if s["cita_id"] in ids and s["saldo"]]
    return {"vinieron": len(vinieron), "no": [c["paciente_nombre"] for c in citas if c["estado"] == "no_asistio"], "entro": sum(sedes.values()),
            "por_sede": sorted(sedes.items(), key=lambda x: -x[1]), "sin_cobro": [c["paciente_nombre"] for c in vinieron if c["cobrado"] is None], "deben": deben}


def texto_cuentas(titulo: str, c: dict) -> str | None:
    if not c["vinieron"] and not c["no"]:
        return None
    lineas = [f"{titulo}: {'vino 1 paciente' if c['vinieron'] == 1 else 'vinieron ' + str(c['vinieron']) + ' pacientes' if c['vinieron'] else 'no vino nadie'}."]
    if c["no"]:
        lineas.append(f"{'No vino' if len(c['no']) == 1 else 'No vinieron'}: {pendientes._juntar(c['no'])}.")
    if c["entro"]:
        lineas.append(f"Entró {_bs(c['entro'])}" + (f": {', '.join(f'{s} {_bs(m)}' for s, m in c['por_sede'])}." if len(c["por_sede"]) > 1 else f" en {c['por_sede'][0][0]}."))
    if c["sin_cobro"]:
        lineas.append(f"Falta anotar cuánto cobraste a {pendientes._juntar(c['sin_cobro'])}.")
    if c["deben"]:
        lineas.append(f"Te {'debe' if len(c['deben']) == 1 else 'deben'}: {pendientes._juntar([f'{n} {_bs(m)}' for n, m in c['deben']])}.")
    return "\n".join(lineas)


def resumenes(almacen, empresa: dict, ahora: datetime, zona: str) -> list[tuple[str, str]]:
    """[(clave, texto)]: el de hoy, de noche, y el de la semana, el domingo. Los que ya se entregaron (`cuentas_enviadas`) no salen de nuevo."""
    if not pendientes.config(empresa)["sesiones"]:
        return []
    ya = empresa.get("cuentas_enviadas") or []
    hora, hoy, salida = avisos._local(ahora, zona).time(), reglas.dia_local(ahora, zona), []
    if SEMANA[0] <= hora <= SEMANA[1] and hoy.weekday() == 6:
        desde, _ = reglas.rango_del_dia(hoy - timedelta(days=6), zona)
        if f"semana:{hoy}" not in ya and (t := texto_cuentas("📊 Esta semana", cuentas(almacen, empresa, desde, ahora))):
            salida.append((f"semana:{hoy}", t))
    if CIERRE[0] <= hora <= CIERRE[1]:
        desde, hasta = reglas.rango_del_dia(hoy, zona)
        if f"dia:{hoy}" not in ya and (t := texto_cuentas("🌙 Hoy", cuentas(almacen, empresa, desde, hasta))):
            salida.append((f"dia:{hoy}", t))
    return salida
