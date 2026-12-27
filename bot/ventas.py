"""Herramientas de venta del bot por WhatsApp (v3.6).

Claude las puede usar en cualquier conversación de WhatsApp (con o sin agenda):
- pedir_cita: anota el pedido de cita en la tarjeta del cliente, lo deja en la Actividad y le
  avisa al dueño. El bot sigue atendiendo (antes se «pasaba a la dueña» y se callaba 12 h).
- enviar_botones: un mensaje con hasta 3 botones para elegir con un toque.
- enviar_imagen_servicios: arma una imagen prolija con servicios y precios (como una carta) y la manda.

La imagen se arma aquí con Pillow y las fuentes libres de bot/fuentes. Se guarda en la tabla de
archivos y se sirve en una dirección firmada (/img/<slug>/<id>?f=…) para que Meta la pueda bajar.
"""
import io
import re
import unicodedata
from datetime import datetime
from pathlib import Path

FUENTES = Path(__file__).parent / "fuentes"
MAX_ITEMS = 14
LARGO_BOTON = 20

HERRAMIENTAS = [
    {
        "name": "pedir_cita",
        "description": (
            "Registra el pedido de cita, valoración o llamada del cliente para que la dueña lo confirme o lo llame. "
            "Úsala apenas tengas su nombre, el motivo y el día u horario que prefiere para la cita o para que lo llamen (y la sede, si hay varias). "
            "Para agendar NO pases la conversación a la dueña: usa esta herramienta y sigue atendiendo."),
        "input_schema": {
            "type": "object",
            "properties": {
                "nombre": {"type": "string", "description": "Nombre del cliente"},
                "motivo": {"type": "string", "description": "Motivo de consulta o servicio que quiere"},
                "sede": {"type": "string", "description": "Sede o lugar elegido (vacío si hay uno solo)"},
                "preferencia": {"type": "string", "description": "Día y hora que prefiere para la cita o para que lo llamen, en sus palabras (por ejemplo: «que me llamen hoy a las 15:00»)"},
                "notas": {"type": "string", "description": "Algo más que la dueña deba saber (opcional)"},
                "fecha": {"type": "string", "description": "El día que pidió, como AAAA-MM-DD (calcúlalo con la fecha de hoy si dijo «mañana», «el viernes»…). Vacío si no dijo un día."},
                "acompanantes": {"type": "array", "maxItems": 5, "description": "Si la misma persona pide para alguien más (por ejemplo, ella y su hija), las otras personas. Vacío si viene sola.",
                                 "items": {"type": "object", "required": ["nombre"], "properties": {
                                     "nombre": {"type": "string", "description": "Nombre de esa persona; si no lo sabes, cómo la llamó («su hija»)"},
                                     "motivo": {"type": "string", "description": "Lo que se quiere hacer esa persona"},
                                     "hora": {"type": "string", "description": "HH:MM, solo si pidió otra hora para ella"}}}},
                "hora": {"type": "string", "description": "La hora que pidió, como HH:MM en 24 horas (19:00 si dijo «7 de la noche»). Vacío si no dijo una hora."},
            },
            "required": ["nombre", "motivo", "preferencia"],
        },
    },
    {
        "name": "enviar_botones",
        "description": (
            "Manda un mensaje con 1 a 3 botones para que el cliente elija con un toque (por ejemplo: sedes, "
            "«Quiero agendar», «Ver precios»). Cada opción tiene como máximo 20 letras. Ese mensaje ya lleva tu "
            "texto: después de usarla no escribas nada más en esta respuesta."),
        "input_schema": {
            "type": "object",
            "properties": {
                "texto": {"type": "string", "description": "El mensaje que va arriba de los botones"},
                "opciones": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 3},
            },
            "required": ["texto", "opciones"],
        },
    },
    {
        "name": "enviar_imagen_servicios",
        "description": (
            "Arma y manda una imagen prolija con una lista de servicios y sus precios, con el nombre del negocio "
            "(como una carta de precios). Úsala cuando pregunten qué servicios o precios hay, o para mostrar las "
            "opciones de un área. Usa SOLO servicios y precios que están en el manual; si uno no tiene precio "
            "publicado, deja el precio vacío. Después escribe una frase corta invitando a agendar."),
        "input_schema": {
            "type": "object",
            "properties": {
                "titulo": {"type": "string", "description": "Título de la imagen, por ejemplo «Medicina estética»"},
                "items": {
                    "type": "array", "minItems": 1, "maxItems": MAX_ITEMS,
                    "items": {"type": "object", "properties": {
                        "nombre": {"type": "string"},
                        "precio": {"type": "string", "description": "Por ejemplo «Bs 500»; vacío si no hay precio publicado"},
                        "detalle": {"type": "string", "description": "Una frase muy corta (opcional)"},
                    }, "required": ["nombre"]},
                },
                "pie": {"type": "string", "description": "Nota corta al pie, por ejemplo «Precios sujetos a valoración»"},
            },
            "required": ["titulo", "items"],
        },
    },
]
# v3.11: el QR de pago del negocio (el que se sube en Cobros), aunque el bot no agende con adelanto
HERRAMIENTA_QR = {
    "name": "enviar_qr_pago",
    "description": (
        "Manda al cliente la imagen del QR de pago del negocio. Úsala SOLO cuando el cliente quiere pagar o reservar "
        "con un pago y pregunta cómo hacerlo (por ejemplo: «pásame el QR», «a qué cuenta deposito», «cómo pago», «quiero "
        "reservar, cómo hago el pago»). No la uses solo porque preguntan un precio. Después escribe una frase corta: que "
        "cuando pague mande la foto del comprobante por este chat."),
    "input_schema": {"type": "object", "properties": {}},
}
# v3.28: pedido de Hugo («si te piden la ubicación, pues pon la ubicación, con la URL»)
HERRAMIENTA_UBICACION = {
    "name": "enviar_ubicacion",
    "description": (
        "Manda la ubicación del consultorio con su dirección, cómo llegar y un botón que abre Google Maps. Úsala SIEMPRE que pregunten "
        "dónde están, la dirección, cómo llegar o por un consultorio. Si todavía no eligió consultorio, deja la sede vacía: manda todos. "
        "Ese mensaje ya lleva los datos: después no repitas la dirección; a lo sumo una frase corta."),
    "input_schema": {"type": "object", "properties": {"sede": {"type": "string", "description": "El consultorio por el que pregunta (vacío: todos)"}}},
}
NOMBRES = {h["name"] for h in HERRAMIENTAS} | {HERRAMIENTA_QR["name"], HERRAMIENTA_UBICACION["name"]}

def instrucciones(dueno: str, con_pedido: bool = True, con_qr: bool = False, datos_pago: str = "", con_ubicacion: bool = False) -> str:
    """Lo que se suma al manual cuando el bot tiene las herramientas de WhatsApp."""
    lineas = ["", "", "# Herramientas de WhatsApp"]
    if con_pedido:
        lineas.append(f"- Para agendar usa pedir_cita apenas tengas nombre, motivo y día u horario preferido (y la sede si hay varias). "
                      f"Después dile que su pedido quedó registrado y que {dueno} le confirma el día y la hora por este chat. "
                      f"No le pases la conversación a {dueno} para agendar.")
    lineas += ["- Cuando pregunten por servicios o precios, puedes usar enviar_imagen_servicios con los del manual (una vez por "
               "conversación, salvo que pidan otra área) y después invita a agendar con una pregunta corta.",
               "- Para que elija rápido (sedes, días, «Quiero agendar»), puedes usar enviar_botones. Después de usarla no escribas nada más."]
    if con_ubicacion:
        lineas.append("- Si preguntan dónde están o cómo llegar, usa enviar_ubicacion en esa misma respuesta. Nunca digas solo el nombre del consultorio.")
    if con_qr:
        lineas.append(f"- Si el cliente quiere pagar o pregunta cómo pagar, usa enviar_qr_pago y dile que, cuando pague, mande la foto "
                      f"del comprobante por este chat. Si manda la foto de un comprobante, agradécele y dile que {dueno} lo revisa y "
                      f"le confirma; si tienes su nombre y lo que quiere, anótalo con pedir_cita (en notas: «mandó comprobante de pago»). "
                      f"Nunca confirmes tú un pago ni inventes montos: el monto es el precio del manual.")
        if datos_pago:
            lineas.append(f"- Datos para pagar (dalos si los piden por escrito): {datos_pago}")
    return "\n".join(lineas) + "\n"


def herramientas(con_pedido: bool = True, con_qr: bool = False, con_ubicacion: bool = False) -> list[dict]:
    return [h for h in HERRAMIENTAS if con_pedido or h["name"] != "pedir_cita"] + ([HERRAMIENTA_QR] if con_qr else []) \
        + ([HERRAMIENTA_UBICACION] if con_ubicacion else [])


AVISO_PEDIDO = "📅 Pedido de cita en WhatsApp: {nombre} ({telefono}). Motivo: {motivo}. {sede}Prefiere: {preferencia}.{notas} Confírmale por el chat."


def _limpio(texto, largo: int) -> str:
    """Sin saltos de línea raros ni caracteres de control; como mucho `largo` letras."""
    texto = re.sub(r"\s+", " ", str(texto or "")).strip()
    return "".join(ch for ch in texto if unicodedata.category(ch)[0] != "C")[:largo]


def resumen_pedido(entrada: dict) -> dict:
    p = {campo: _limpio(entrada.get(campo), 120 if campo != "notas" else 300)
         for campo in ("nombre", "motivo", "sede", "preferencia", "notas")}
    # v3.15: día y hora para anotarlo en la agenda como «Por confirmar» (si no vienen bien, se leen de la preferencia)
    fecha, hora = _limpio(entrada.get("fecha"), 10), _limpio(entrada.get("hora"), 5)
    p["fecha"] = fecha if re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha) else ""
    p["hora"] = hora if re.fullmatch(r"\d{1,2}:\d{2}", hora) else ""
    p["acompanantes"] = []  # v3.32: «para mí y para mi hija»
    for a in (entrada.get("acompanantes") if isinstance(entrada.get("acompanantes"), list) else [])[:5]:
        if isinstance(a, dict) and (nombre := _limpio(a.get("nombre"), 80)):
            otra = _limpio(a.get("hora"), 5)
            p["acompanantes"].append({"nombre": nombre, "motivo": _limpio(a.get("motivo"), 80), "hora": otra if re.fullmatch(r"\d{1,2}:\d{2}", otra) else ""})
    return p


def texto_acompanantes(pedido: dict) -> str:
    """«viene con Sofía (limpieza facial) y Marta», o «»."""
    partes = [a["nombre"] + (f" ({', '.join(x for x in (a['motivo'], a['hora']) if x)})" if a["motivo"] or a["hora"] else "") for a in pedido.get("acompanantes") or []]
    return "viene con " + (", ".join(partes[:-1]) + " y " + partes[-1] if len(partes) > 1 else partes[0]) if partes else ""


def botones_validos(opciones) -> list[str]:
    salida = []
    for o in opciones or []:
        o = _limpio(o, LARGO_BOTON)
        if o and o.casefold() not in (x.casefold() for x in salida):
            salida.append(o)
    return salida[:3]


# ------------------------------------------------------------------ imagen de servicios
def _sin_emojis(texto: str) -> str:
    """Las fuentes no tienen emojis: se quitan para que no salgan cuadraditos."""
    return "".join(ch for ch in texto if ord(ch) < 0x2190 or 0x2500 <= ord(ch) < 0x2600).strip()


def _fuente(nombre: str, tam: int):
    from PIL import ImageFont
    return ImageFont.truetype(str(FUENTES / nombre), tam)


def _partir(dibujo, texto: str, fuente, ancho: int) -> list[str]:
    palabras, lineas, actual = texto.split(), [], ""
    for p in palabras:
        prueba = f"{actual} {p}".strip()
        if dibujo.textlength(prueba, font=fuente) <= ancho or not actual:
            actual = prueba
        else:
            lineas.append(actual)
            actual = p
    if actual:
        lineas.append(actual)
    return lineas


def imagen_servicios(negocio: str, titulo: str, items: list[dict], pie: str = "") -> bytes:
    """Una imagen de 1080 px de ancho con la lista de servicios y precios. Devuelve el PNG."""
    from PIL import Image, ImageDraw

    fondo, tinta, suave, acento, linea = (251, 247, 242), (40, 36, 33), (110, 100, 92), (176, 125, 62), (226, 214, 200)
    ancho, margen = 1080, 84
    items = [{"nombre": _sin_emojis(_limpio(i.get("nombre"), 60)), "precio": _sin_emojis(_limpio(i.get("precio"), 24)),
              "detalle": _sin_emojis(_limpio(i.get("detalle"), 110))} for i in (items or [])[:MAX_ITEMS] if _limpio(i.get("nombre"), 60)]
    f_negocio, f_titulo = _fuente("DejaVuSerif-Bold.ttf", 54), _fuente("DejaVuSans.ttf", 34)
    f_item, f_precio, f_detalle, f_pie = (_fuente("DejaVuSans-Bold.ttf", 34), _fuente("DejaVuSans-Bold.ttf", 34),
                                          _fuente("DejaVuSans.ttf", 26), _fuente("DejaVuSans.ttf", 26))
    borrador = ImageDraw.Draw(Image.new("RGB", (ancho, 10)))
    filas, alto = [], 300
    for it in items:
        ancho_precio = borrador.textlength(it["precio"], font=f_precio) if it["precio"] else 0
        nombre = _partir(borrador, it["nombre"], f_item, ancho - 2 * margen - ancho_precio - 40)
        detalle = _partir(borrador, it["detalle"], f_detalle, ancho - 2 * margen) if it["detalle"] else []
        h = len(nombre) * 44 + len(detalle) * 34 + 38
        filas.append((it, nombre, detalle, h))
        alto += h
    pie_lineas = _partir(borrador, _sin_emojis(_limpio(pie, 160)), f_pie, ancho - 2 * margen) if pie else []
    alto += 60 + len(pie_lineas) * 34 + 70
    alto = max(alto, 700)

    img = Image.new("RGB", (ancho, alto), fondo)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, ancho, 14], fill=acento)
    y = 80
    d.text((ancho // 2, y), _sin_emojis(_limpio(negocio, 40)) or "Servicios", font=f_negocio, fill=acento, anchor="mt")
    y += 84
    d.text((ancho // 2, y), _sin_emojis(_limpio(titulo, 60)), font=f_titulo, fill=tinta, anchor="mt")
    y += 70
    d.line([margen + 280, y, ancho - margen - 280, y], fill=acento, width=3)
    y += 56
    for it, nombre, detalle, h in filas:
        for i, l in enumerate(nombre):
            d.text((margen, y + i * 44), l, font=f_item, fill=tinta)
        if it["precio"]:
            d.text((ancho - margen, y), it["precio"], font=f_precio, fill=acento, anchor="ra")
        yy = y + len(nombre) * 44
        for l in detalle:
            d.text((margen, yy), l, font=f_detalle, fill=suave)
            yy += 34
        y += h
        d.line([margen, y - 18, ancho - margen, y - 18], fill=linea, width=2)
    y += 20
    for l in pie_lineas:
        d.text((ancho // 2, y), l, font=f_pie, fill=suave, anchor="mt")
        y += 34
    d.rectangle([0, alto - 14, ancho, alto], fill=acento)
    salida = io.BytesIO()
    img.save(salida, format="PNG", optimize=True)
    return salida.getvalue()


def descripcion_imagen(titulo: str, items: list[dict]) -> str:
    """Lo que queda en el historial para que Claude sepa qué imagen mandó."""
    partes = [f"{_limpio(i.get('nombre'), 60)} {_limpio(i.get('precio'), 24)}".strip() for i in (items or [])[:MAX_ITEMS]]
    return f"[Mandaste una imagen «{_limpio(titulo, 60)}»: {', '.join(partes)}]"


def ahora_iso(ahora: datetime) -> str:
    return ahora.isoformat(timespec="minutes")
