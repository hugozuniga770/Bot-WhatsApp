"""v3.38: contestar «está caro» y no dejar salir un precio que no esté en la lista (ideas 30, 31 y 50 de Hugo, 28/12/2026).

- `seccion_manual`: cómo contestar cuando a alguien le parece caro. Sale de 45 páginas leídas (docs/fuentes-esta-caro.md);
  lo que incluye cada tratamiento lo escribe cada negocio en su panel (`incluye`).
- `fuera_de_lista`: los montos y descuentos de un mensaje que el negocio no tiene escritos en ninguna parte.
"""
from __future__ import annotations

import re

from . import aprendizaje, reservas

LARGO_INCLUYE = 3000
MINIMO_SIN_MONEDA = 20

CARO = """
# Si le parece caro, si compara o si lo va a pensar
Quien dice «está caro» casi siempre sigue interesado: le falta saber qué recibe, o de verdad no le alcanza. Tu tarea es entender cuál de las dos es, no ganarle la discusión.
1. Dale la razón en lo que siente, en pocas palabras y sin pedir perdón por el precio («Sí, la entiendo, es un gasto que se piensa»).
2. Dile UNA cosa concreta que incluye ese tratamiento, la que tenga que ver con lo que te contó. Solo lo que está escrito en este manual.
3. Termina con un paso chico o con una sola pregunta. No hagas las dos cosas.
Según lo que diga:
- «Está caro» sin más: pregúntale si es por el monto o si quiere saber qué incluye. Si ya te contó qué le molesta, no preguntes: dile qué incluye para eso.
- «En otro lado cuesta menos»: no hables mal de nadie. Dile que compare qué incluye, con qué producto y quién lo aplica, y cuéntale cómo es aquí.
- «¿Me hace un descuento?», «¿lo último?»: si arriba hay una promoción que le sirve, dísela. Si no hay, dile con cariño que ese es el precio y que le puedes dejar anotada la consulta a {dueno}. No prometas rebajas, cuotas ni regalos.
- «No me alcanza», «no tengo plata ahora»: respétalo y no insistas. Si en el manual hay una primera visita o una sesión suelta que cueste menos, nómbrala una vez. Si no, dile que puede escribir cuando quiera.
- «Lo voy a pensar», «le aviso»: dile que está bien. Puedes preguntar una sola vez qué duda le quedó. Si ya lo preguntaste, despídete con amabilidad.
- Pregunta cuánto le saldrá en total: dale el precio de la lista y dile que las sesiones que necesita las define {dueno} en la consulta. No hagas la suma.
Nunca: asustar con lo que le puede pasar si no se trata, meter apuro («últimos cupos», «solo hoy»), prometer resultados, decir que «es una inversión», ni ofrecer otro tratamiento a quien acaba de decir que está caro.
El precio se dice en el primer mensaje en que lo piden, si está en la lista. Los precios se copian de la lista tal cual: no los sumes, no los redondees y no des un «más o menos». Si no está, di que {dueno} se lo confirma.
"""

INCLUYE = """
## Qué incluye cada tratamiento (para explicar el precio)
{incluye}
"""

CORREGIR = """

# Corrige tu respuesta antes de mandarla
Ibas a escribir esto: «{texto}»
Pero {montos} no está en la información del negocio. Escríbelo de nuevo sin ese dato: usa solo precios de la lista, sin sumar ni redondear y sin prometer descuentos. Si el precio no está, di que {dueno} se lo confirma. Responde solo con el mensaje corregido, sin explicar el cambio.
"""

RESPALDO = {"usted": "Para no darle un precio equivocado, se lo confirma {dueno}. ¿Le dejo anotado para que le escriba?",
            "tu": "Para no darte un precio equivocado, te lo confirma {dueno}. ¿Te dejo anotado para que te escriba?"}

_NUM = r"(?<![\d.,])(\d{1,3}(?:[.,]\d{3})++(?!\d)(?:[.,]\d{1,2}(?!\d))?|\d++(?:[.,]\d{1,2}(?!\d))?)(\s*mil\b)?"
_MONEDA = r"(?:\$us\b|us\$|usd\b|\$|d[oó]lares\b|bolivianos\b|bs\b)"
_ANTES = re.compile(r"(?:\$us|us\$|usd|\$|\bbs)\.?\s*" + _NUM.replace(r"(?<![\d.,])", ""), re.I)
_DESPUES = re.compile(_NUM + r"\s*" + _MONEDA, re.I)
_RANGO = re.compile(_NUM + r"\s*(?:a|o|y|-|–|hasta)\s*" + _NUM + r"\s*" + _MONEDA, re.I)
_HASTA = re.compile(r"(?:\$us|us\$|usd|\$|\bbs)\.?\s*[\d.,]+(?:\s*mil\b)?\s*(?:a|o|y|-|–|hasta)\s*" + _NUM, re.I)  # «Bs 250 - 999»: el segundo
_VERBO = re.compile(r"\b(?:cuestan?|valen?|sale|salen|queda|cobra|cobramos|precio(?:\s+es)?)\s+(?:(?:solo|a|en|de|desde|unos)\s+)*" + _NUM
                    + r"(?!\s*(?:[:%h]|sesi|min|d[ií]a|mes|semana|a[ñn]o|veces|vez|cita|persona|de\s+\w+))", re.I)
_PORCIENTO = re.compile(r"(\d++(?:[.,]\d+)?)\s*(?:%|por\s+ciento)", re.I)
_REBAJA = re.compile(r"descuento|rebaj|promo|menos|oferta", re.I)
_TODOS = re.compile(_NUM)
# «15 a 20 minutos», «4 sesiones», «10 %»: no son precios, así que no dan permiso para decir «Bs 20» ni «20 % de descuento»
_MEDIDA = re.compile(r"\d++(?:[.,]\d+)?(?:[^\S\n]*(?:a|o|y|-|–|hasta)[^\S\n]*\d++(?:[.,]\d+)?)?[^\S\n]*(?:%|por[^\S\n]+ciento|min(?:uto)?s?\b|horas?\b|hs?\b|d[ií]as?\b|semanas?\b|mes(?:es)?\b"
                     r"|a[ñn]os?\b|sesi[oó]n(?:es)?\b|aplicaci[oó]n(?:es)?\b|veces\b|zonas?\b|ml\b|cc\b|unidades\b)", re.I)


def _valor(numero: str, mil: str | None = "") -> float:
    """'2.100' y '2,100' -> 2100; '250,50' -> 250.5; '2' con «mil» -> 2000."""
    m = re.fullmatch(r"(\d{1,3}(?:[.,]\d{3})+|\d+)(?:[.,](\d{1,2}))?", numero)
    valor = float(re.sub(r"[.,]", "", m[1]) + "." + (m[2] or "0"))
    return valor * 1000 if (mil or "").strip() else valor


def montos(texto: str) -> dict[float, str]:
    """Los montos de dinero que nombra un mensaje: {valor: como está escrito}."""
    salida = {}
    for patron in (_RANGO, _ANTES, _DESPUES, _VERBO, _HASTA):
        for m in patron.finditer(_MEDIDA.sub(" ", texto or "") if patron is _HASTA else texto or ""):
            grupos = m.groups()
            for numero, mil in zip(grupos[::2], grupos[1::2]):
                if patron in (_VERBO, _HASTA) and _valor(numero, mil) < MINIMO_SIN_MONEDA:
                    continue  # «queda a 2 cuadras»: sin moneda, un número chico no es un precio
                salida.setdefault(_valor(numero, mil), f"{numero}{mil or ''}")
    return salida


def con_moneda(precio: str) -> str:
    """La casilla de precio de la imagen: cada número es un precio («desde 2 mil», «Bs 250 - 999»), salvo minutos o sesiones."""
    return "\n".join([precio, *(f"Bs {m[0]}" for m in _TODOS.finditer(_MEDIDA.sub(" ", precio)))])


def numeros(texto: str) -> set[float]:
    return {_valor(m[1], m[2]) for m in _TODOS.finditer(texto or "")}


def _permisos(texto: str) -> set:
    """Lo que un texto del negocio deja decir: sus montos, y sus porcentajes como ("%", 10.0)."""
    return set(montos(texto)) | numeros(_MEDIDA.sub(" ", texto or "")) | {("%", _valor_porciento(m[1])) for m in _PORCIENTO.finditer(texto or "")}


def de_la_empresa(empresa: dict) -> set:
    """Todos los números que el negocio escribió o que el bot aprendió de la dueña. El horario y la dirección no cuentan."""
    info = empresa.get("info") or {}
    cobro = reservas.cobro(empresa)
    partes = [str(v or "") for campo, v in info.items() if campo not in ("horario", "ubicacion")]
    partes += [str(empresa.get(campo) or "") for campo in ("instrucciones_extra", "consejos", "sugerir", "incluye")]
    partes += [aprendizaje.seccion_manual(empresa), str(cobro.get("instrucciones") or "")]
    permitidos = _permisos("\n".join(partes))
    for sede in cobro.get("valoracion") or {}:
        if (precio := reservas.precio_valoracion(empresa, sede)) is not None:
            permitidos |= {precio, reservas.adelanto_de(empresa, precio)}
    return permitidos


def de_la_duena(tarjeta: dict | None) -> set:
    """Los números que ella le escribió a mano a esa persona: si le dio un precio, el bot lo puede repetir."""
    return _permisos("\n".join(texto for de, texto in (tarjeta or {}).get("extracto") or []
                             if de == "negocio" and not str(texto).startswith("[Automático]")))


def de_lo_dicho(texto: str) -> set:
    """v3.51: los montos que la dueña nombró al pedirle al bot que le escriba a alguien."""
    return _permisos(texto)


def fuera_de_lista(texto: str, permitidos: set) -> list[str]:
    """Lo que el mensaje dice de dinero y no está en la lista; [] si está todo bien."""
    malos = [f"«{escrito}»" for valor, escrito in montos(texto).items() if valor not in permitidos]
    if _REBAJA.search(texto or ""):
        malos += [f"«{m[1]} %»" for m in _PORCIENTO.finditer(texto) if ("%", _valor_porciento(m[1])) not in permitidos]
    return malos


def _valor_porciento(numero: str) -> float:
    return float(numero.replace(",", "."))


def seccion_manual(empresa: dict, dueno: str) -> str:
    if not empresa.get("vender_mejor"):
        return ""
    incluye = (empresa.get("incluye") or "").strip()
    return CARO.replace("{dueno}", dueno) + (INCLUYE.replace("{incluye}", incluye) if incluye else "")
