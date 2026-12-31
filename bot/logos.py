"""v3.45: el logo de cada negocio (BOT-RF-131). El panel siempre es oscuro, así que un logo negro o azul marino se perdería.

Al subirlo se recorta lo vacío y se guarda entero, sin deformarlo: si sobre lo oscuro no se vería, va sobre una placa clara.
De ahí salen también el ícono cuadrado de la app y los dos colores del negocio. Se guarda en la base (tabla `archivos`), porque
el disco de Render se borra en cada publicación; al cambiarlo, el anterior no se borra.
"""
from __future__ import annotations

import colorsys
import io

from .marca import _luz, contraste, mezclar

TIPOS = ("image/png", "image/jpeg", "image/webp")
MAX_PIXELES, LADO, ICONO, CHICO = 40_000_000, 1000, 512, 240
OSCURO, PLACA = "#1a1a1c", "#faf8f5"
SE_PIERDE, CUANTO = 2.2, .12  # contraste con el que ya no se distingue, y qué parte del logo hace falta para poner la placa


class LogoIlegible(ValueError):
    """No es una imagen que se pueda usar."""


def _hex(p) -> str:
    return "#%02x%02x%02x" % tuple(p[:3])


def _abrir(datos: bytes):
    from PIL import Image, ImageOps
    try:
        with Image.open(io.BytesIO(datos)) as img:
            if img.width * img.height > MAX_PIXELES:
                raise LogoIlegible("La imagen es demasiado grande.")
            img = ImageOps.exif_transpose(img).convert("RGBA")
    except LogoIlegible:
        raise
    except Exception as e:  # Pillow avisa de una imagen rota con varios errores distintos
        raise LogoIlegible("No se pudo abrir la imagen.") from e
    img.thumbnail((LADO, LADO))
    return img


def _borde(img) -> str | None:
    """El color del fondo de un logo sin transparencia, si es uno solo."""
    from PIL import Image
    chico = img.convert("RGB").resize((60, 60), Image.Resampling.BILINEAR)
    puntos = [chico.getpixel(p) for i in range(60) for p in ((i, 0), (i, 59), (0, i), (59, i))]
    medio = sorted(puntos)[len(puntos) // 2]
    return _hex(medio) if sum(max(abs(a - b) for a, b in zip(p, medio)) < 24 for p in puntos) > len(puntos) * .92 else None


def _colores(img, sin: str | None = None) -> list[tuple[int, str]]:
    """(cuánto ocupa, color) de lo que se ve del logo, sin contar su fondo."""
    from PIL import Image
    chico = img.copy()
    chico.thumbnail((160, 160))
    vistos = [p[:3] for p in chico.get_flattened_data() if p[3] > 128]
    if sin:
        vistos = [p for p in vistos if max(abs(a - b) for a, b in zip(_hexa(sin), p)) > 40]
    if not vistos:
        return []
    fila = Image.new("RGB", (len(vistos), 1))
    fila.putdata(vistos)
    fila = fila.quantize(8, method=Image.Quantize.MEDIANCUT).convert("RGB")
    return sorted(((n, _hex(c)) for n, c in fila.getcolors(256)), reverse=True)


def _hexa(c: str) -> tuple[int, int, int]:
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def _dos_colores(colores: list[tuple[int, str]], fondo: str | None) -> dict:
    """El color que resalta es el más vivo que más ocupa; el de fondo, su oscuro (o el del propio logo). Sin color: gris elegante."""
    total = sum(n for n, _ in colores) or 1
    vivos = []
    for n, c in colores:
        _, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in _hexa(c)))
        if s > .28 and v > .3 and n > total * .02:
            vivos.append((n * s * v, c))
    acento = max(vivos)[1] if vivos else "#d8cfc0"
    oscuros = [c for n, c in colores if _luz(c) < .05 and n > total * .1 and max(_hexa(c)) - min(_hexa(c)) > 12]
    if fondo and _luz(fondo) < .05:
        return {"fondo": fondo, "acento": acento}
    return {"fondo": oscuros[0] if oscuros else mezclar(acento, "#000000", .24) if vivos else "#1b1b1d", "acento": acento}


def _con_placa(img, color: str, margen: float):
    """El logo entero sobre una placa de ese color, con las puntas redondeadas."""
    from PIL import Image, ImageDraw
    aire = round(min(img.size) * margen)
    placa = Image.new("RGBA", (img.width + 2 * aire, img.height + 2 * aire), color)
    placa.alpha_composite(img, (aire, aire))
    grande = Image.new("L", (placa.width * 2, placa.height * 2), 0)
    ImageDraw.Draw(grande).rounded_rectangle((0, 0, grande.width - 1, grande.height - 1), radius=min(grande.size) * .12, fill=255)
    placa.putalpha(grande.resize(placa.size, Image.Resampling.LANCZOS))
    return placa


def _png(img) -> bytes:
    salida = io.BytesIO()
    img.save(salida, format="PNG", optimize=True)
    return salida.getvalue()


def preparar(datos: bytes) -> dict:
    """{"logo": PNG listo para el fondo oscuro, "placa": su color si lleva, "fondo", "acento": sus colores, "chico": si se puede ver borroso}."""
    from PIL import Image, ImageChops
    img = _abrir(datos)
    chico, placa = max(img.size) < CHICO, None
    if img.getextrema()[3][0] == 255:  # sin nada transparente: trae su propio fondo
        fondo = _borde(img)
        colores = _colores(img, fondo)
        if fondo:  # se recorta lo que sobra alrededor y se le deja un margen parejo
            lisa = Image.new("RGB", img.size, fondo)
            r, v, a = ImageChops.difference(img.convert("RGB"), lisa).split()
            distinto = ImageChops.lighter(ImageChops.lighter(r, v), a)
            caja = distinto.point(lambda x: 255 if x > 24 else 0).getbbox()
            if not caja:
                raise LogoIlegible("La imagen está vacía.")
            if _luz(fondo) < .05:  # hecho para fondo oscuro: se le quita el suyo y queda sobre el del panel, sin recuadro
                img.putalpha(distinto.point(lambda x: max(0, min(255, (x - 10) * 6))))
                img = img.crop(caja)
            else:
                placa = fondo
                img = _con_placa(img.crop(caja), placa, .16)
        else:
            img = _con_placa(img, "#000000", 0)
    else:
        caja = img.getchannel("A").point(lambda v: 255 if v > 12 else 0).getbbox()
        if not caja:
            raise LogoIlegible("La imagen está vacía.")
        img, fondo = img.crop(caja), None
        colores = _colores(img)
        total = sum(n for n, _ in colores) or 1
        if sum(n for n, c in colores if contraste(c, OSCURO) < SE_PIERDE) > total * CUANTO:
            placa = PLACA
            img = _con_placa(img, placa, .16)
    return {"logo": _png(img), "placa": placa, "chico": chico, **_dos_colores(colores, fondo)}


def icono(datos: bytes, fondo: str, placa: str | None = None, propio: bool = False) -> bytes:
    """Cuadrado de 512 para la pantalla del celular. El logo entra completo en el centro, que es lo que Android no recorta.
    Si lleva placa, el ícono entero es de ese color: así el logo queda más grande y sin recuadro."""
    from PIL import Image, ImageOps
    img = _abrir(datos)
    base = Image.new("RGBA", (ICONO, ICONO), placa or fondo)
    if propio:  # subieron un ícono: ocupa todo
        img = ImageOps.fit(img, (ICONO, ICONO), Image.Resampling.LANCZOS)
    else:
        lado = round(ICONO * (.84 if placa else .7))  # la placa ya trae aire
        img = ImageOps.contain(img, (lado, lado), Image.Resampling.LANCZOS)
    base.alpha_composite(img, ((ICONO - img.width) // 2, (ICONO - img.height) // 2))
    return _png(base.convert("RGB"))
