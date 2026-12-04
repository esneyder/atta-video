"""Trace a PNG or JPG drawing into a layered SVG with potrace."""

import os
import re
import shutil
import subprocess
import sys
import tempfile

EXTENSIONS = (".png", ".jpg", ".jpeg")
COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")
G_RE = re.compile(r"<g\b([^>]*)>(.*?)</g>", re.S)
FILL_ATTR_RE = re.compile(r"\sfill=(\"[^\"]*\"|'[^']*')")
POTRACE_TIMEOUT = 60
WHITE = (255, 255, 255)


class VectorizarError(Exception):
    """A user-facing failure; the message is printed to stderr."""


def _shown(value):
    return repr(value) if "\x00" in value else value


def parse_color(value):
    """Return the lowercase #rrggbb form of value, or None if invalid."""
    if not isinstance(value, str) or not COLOR_RE.fullmatch(value):
        return None
    return value.lower()


def _rgb(hex_color):
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def _dist(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b))


def asignar_capas(pixels, paleta):
    """Map each (r, g, b, a) pixel to a palette index, or None for background.

    Alpha below 128, or a pixel strictly closer to white than to every palette
    color, is background. Otherwise the nearest color wins (first on ties).
    """
    rgbs = [_rgb(c) for c in paleta]
    result = []
    for r, g, b, a in pixels:
        if a < 128:
            result.append(None)
            continue
        best, best_d = 0, None
        for i, color in enumerate(rgbs):
            d = _dist((r, g, b), color)
            if best_d is None or d < best_d:
                best, best_d = i, d
        if _dist((r, g, b), WHITE) < best_d:
            result.append(None)
        else:
            result.append(best)
    return result


def interior_cerrado(fondo, ancho, alto):
    """Background pixels not reachable from the image border (4-neighbors)."""
    alcanzado = [False] * (ancho * alto)
    stack = []
    for x in range(ancho):
        stack.append(x)
        stack.append((alto - 1) * ancho + x)
    for y in range(alto):
        stack.append(y * ancho)
        stack.append(y * ancho + ancho - 1)
    while stack:
        i = stack.pop()
        if alcanzado[i] or not fondo[i]:
            continue
        alcanzado[i] = True
        x, y = i % ancho, i // ancho
        if x > 0:
            stack.append(i - 1)
        if x < ancho - 1:
            stack.append(i + 1)
        if y > 0:
            stack.append(i - ancho)
        if y < alto - 1:
            stack.append(i + ancho)
    return [bool(f) and not r for f, r in zip(fondo, alcanzado)]


def _pbm(mask, ancho, alto):
    rows = []
    for y in range(alto):
        row = mask[y * ancho:(y + 1) * ancho]
        rows.append("".join("1" if v else "0" for v in row))
    return f"P1\n{ancho} {alto}\n" + "\n".join(rows) + "\n"


def _cargar(ruta):
    try:
        from PIL import Image
    except ImportError:
        raise VectorizarError("Falta Pillow. Instálalo con: pip install Pillow")
    try:
        with Image.open(ruta) as img:
            if img.format not in ("PNG", "JPEG"):
                raise ValueError("not png/jpeg")
            rgba = img.convert("RGBA")
            ancho, alto = rgba.size
            data = rgba.tobytes()
    except Exception:
        raise VectorizarError(
            f"No se pudo leer el dibujo: {_shown(ruta)}."
            " Comprueba que existe y que es un PNG o JPG válido."
        )
    pixels = [tuple(data[i:i + 4]) for i in range(0, len(data), 4)]
    return ancho, alto, pixels


def _trazar(mask, ancho, alto, color, tmpdir, run, indice):
    pbm = os.path.join(tmpdir, f"capa{indice}.pbm")
    with open(pbm, "w", encoding="ascii") as handle:
        handle.write(_pbm(mask, ancho, alto))
    fallo = VectorizarError(
        f"potrace falló al trazar el color {color}."
        " Revisa el dibujo y vuelve a ejecutar."
    )
    try:
        done = run(
            ["potrace", "--svg", "-o", "-", pbm],
            capture_output=True,
            text=True,
            check=True,
            timeout=POTRACE_TIMEOUT,
            shell=False,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        raise fallo
    stdout = getattr(done, "stdout", None)
    match = G_RE.search(stdout) if isinstance(stdout, str) else None
    if not match:
        raise fallo
    attrs = FILL_ATTR_RE.sub("", " " + match.group(1).strip()).rstrip()
    body = FILL_ATTR_RE.sub("", match.group(2))
    return f'<g{attrs} fill="{color}">{body}</g>'


def _escribir(salida, contenido):
    carpeta = os.path.dirname(salida) or "."
    tmp = None
    try:
        os.makedirs(carpeta, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=carpeta, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(contenido)
        os.replace(tmp, salida)
        tmp = None
    except OSError as exc:
        motivo = exc.strerror or str(exc)
        raise VectorizarError(
            f"No se pudo escribir {_shown(salida)}: {motivo}."
            " Revisa los permisos y vuelve a ejecutar."
        )
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _validar(dibujo, colores, salida, relleno):
    base = os.path.basename(dibujo)
    if os.path.splitext(base)[1].lower() not in EXTENSIONS:
        raise VectorizarError(f"El dibujo debe ser PNG o JPG: {_shown(base)}")
    paleta = []
    for valor in colores.split(","):
        color = parse_color(valor)
        if color is None:
            raise VectorizarError(_color_invalido(valor))
        if color in paleta:
            raise VectorizarError(
                f"Color repetido: {color}. Cada color va una sola vez."
            )
        paleta.append(color)
    fill = None
    if relleno is not None:
        fill = parse_color(relleno)
        if fill is None:
            raise VectorizarError(_color_invalido(relleno))
    if (
        not isinstance(salida, str)
        or "\x00" in salida
        or not salida.lower().endswith(".svg")
    ):
        raise VectorizarError(
            f"La salida debe ser un archivo .svg: {_shown(str(salida))}."
        )
    return paleta, fill


def _color_invalido(valor):
    return (
        f"Color no válido: {_shown(valor)}."
        " Usa el formato #rrggbb, por ejemplo #1a1918."
    )


def vectorizar(
    dibujo, colores, salida, relleno=None, which=shutil.which, run=subprocess.run
):
    try:
        paleta, fill = _validar(dibujo, colores, salida, relleno)
        if which("potrace") is None:
            raise VectorizarError("Falta potrace. Instálalo con: brew install potrace")
        ancho, alto, pixels = _cargar(dibujo)
        capas = asignar_capas(pixels, paleta)
        grupos = []
        with tempfile.TemporaryDirectory() as tmpdir:
            if fill is not None:
                interior = interior_cerrado(
                    [c is None for c in capas], ancho, alto
                )
                if any(interior):
                    grupos.append(
                        _trazar(interior, ancho, alto, fill, tmpdir, run, "r")
                    )
                else:
                    grupos.append(f'<g fill="{fill}"></g>')
            for i, color in enumerate(paleta):
                mask = [c == i for c in capas]
                if any(mask):
                    grupos.append(_trazar(mask, ancho, alto, color, tmpdir, run, i))
                else:
                    grupos.append(f'<g fill="{color}"></g>')
        svg = (
            '<?xml version="1.0" standalone="no"?>\n'
            f'<svg version="1.0" xmlns="http://www.w3.org/2000/svg" '
            f'width="{ancho}" height="{alto}" viewBox="0 0 {ancho} {alto}">\n'
            + "\n".join(grupos)
            + "\n</svg>\n"
        )
        _escribir(salida, svg)
    except VectorizarError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    n = len(paleta)
    sys.stdout.write(
        f"Vectorizado: {salida} ({n} {'color' if n == 1 else 'colores'})\n"
    )
    return 0
