"""`personaje variante`: a new pose made by rotating a zone of another one."""

import base64
import copy
import json
import math
import os
import re
import stat
import tempfile
import xml.etree.ElementTree as ET

from atta_video.ejemplo import nombre_valido
from atta_video.hoja import _tamano
from atta_video.personaje import IMAGE_EXTENSIONS, _exists, _is_outside, _load
from atta_video.video_nuevo import _corto

MAX_PUNTOS = 100
MAX_NUMERO = 20
MAX_GRADOS = 90
XMLNS = "http://www.w3.org/2000/svg"
PREFIJO = "atta-variante"
# Same mark language as the sheet (hoja.py: dashed green outline).
COLOR_MARCA = "#0a0"

NUMERO = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", re.ASCII)
_DECLARACION = re.compile(r"<\?xml.*?\?>|<!DOCTYPE[^>\[]*>|<!--.*?-->", re.S)
_RAIZ = re.compile(r"<svg\b[^>]*>", re.S)
_MEDIDAS = re.compile(
    r"""\s(?:width|height|x|y)\s*=\s*(?:"[^"]*"|'[^']*')""", re.S
)

ERR_ZONA = (
    "Cada punto de la zona debe ser x,y con números."
    ' Ejemplo: --zona "0,0 10,0 10,10"'
)
ERR_PIVOTE = "El pivote debe ser x,y con números. Ejemplo: --pivote 100,100"
ERR_GRADOS_NUMERO = "Los grados deben ser un número entre -90 y 90"
ERR_GRADOS_RANGO = "Los grados deben estar entre -90 y 90"


class VarianteError(Exception):
    """A failure with its message already written for the user."""


def _numero(texto):
    """Parse a finite number from short text, or None."""
    if len(texto) > MAX_NUMERO or not NUMERO.fullmatch(texto):
        return None
    valor = float(texto)
    return valor if math.isfinite(valor) else None


def _largo(texto):
    return len(texto) > MAX_NUMERO


def _fmt(valor):
    if float(valor).is_integer():
        return str(int(valor))
    return repr(round(float(valor), 6))


def _parse_zona(texto):
    tokens = texto.split()
    if len(tokens) < 3:
        raise VarianteError("La zona necesita al menos 3 puntos")
    if len(tokens) > MAX_PUNTOS:
        raise VarianteError(f"La zona admite como máximo {MAX_PUNTOS} puntos")
    puntos = []
    for token in tokens:
        partes = token.split(",")
        if len(partes) == 2 and any(_largo(p) for p in partes):
            raise VarianteError(
                f"Cada número admite como máximo {MAX_NUMERO} caracteres"
            )
        valores = [_numero(p) for p in partes] if len(partes) == 2 else []
        if len(valores) != 2 or None in valores:
            raise VarianteError(ERR_ZONA)
        puntos.append(tuple(valores))
    return puntos


def _parse_pivote(texto):
    partes = texto.split(",")
    if len(partes) != 2:
        raise VarianteError(ERR_PIVOTE)
    if any(_largo(p) for p in partes):
        raise VarianteError(
            f"Cada número del pivote admite como máximo {MAX_NUMERO} caracteres"
        )
    valores = [_numero(p) for p in partes]
    if None in valores:
        raise VarianteError(ERR_PIVOTE)
    return tuple(valores)


def _parse_grados(texto):
    grados = _numero(texto)
    if grados is None:
        raise VarianteError(ERR_GRADOS_NUMERO)
    if not -MAX_GRADOS <= grados <= MAX_GRADOS:
        raise VarianteError(ERR_GRADOS_RANGO)
    return grados


def _carpeta(ruta):
    nombre = os.path.basename(ruta.rstrip("/"))
    return nombre or os.path.basename(os.path.abspath(ruta))


def _pose_base(ruta, pose, nombre):
    """Check the base pose's image; return its relative path."""
    archivo = pose.get("archivo")
    if not isinstance(archivo, str):
        raise VarianteError(
            f"La pose {nombre} no tiene un archivo de imagen."
            " Revisa personaje.json y vuelve a ejecutar."
        )
    mostrado = _corto(archivo)
    if _is_outside(ruta, archivo):
        raise VarianteError(
            f"La pose {nombre} apunta a {mostrado}, que está fuera de la"
            " carpeta del personaje"
        )
    if not archivo.lower().endswith(IMAGE_EXTENSIONS):
        raise VarianteError(
            f"La pose {nombre} usa {mostrado}, que no es SVG ni PNG"
        )
    if not _exists(ruta, archivo):
        raise VarianteError(
            f"La pose {nombre} apunta a {mostrado}, que no existe"
        )
    return archivo


def _prefijo(texto):
    """An id prefix that no id of the base drawing can collide with."""
    prefijo, n = PREFIJO, 1
    while prefijo in texto:
        n += 1
        prefijo = f"{PREFIJO}{n}"
    return prefijo


def _leer(ruta, archivo, nombre):
    try:
        with open(os.path.join(ruta, archivo), "rb") as f:
            return f.read()
    except OSError:
        raise VarianteError(_error_lectura(nombre, archivo)) from None


def _svg_base(ruta, archivo, ancho, alto, nombre):
    """The base SVG as a nested <svg> of exactly ancho x alto."""
    try:
        texto = _leer(ruta, archivo, nombre).decode("utf-8")
    except ValueError:
        raise VarianteError(_error_lectura(nombre, archivo)) from None
    texto = _DECLARACION.sub("", texto).strip()
    raiz = _RAIZ.match(texto)
    if not raiz or not texto.endswith("</svg>"):
        raise VarianteError(_error_lectura(nombre, archivo))
    etiqueta = _MEDIDAS.sub("", raiz.group(0))
    extra = f' x="0" y="0" width="{_fmt(ancho)}" height="{_fmt(alto)}"'
    if "viewBox" not in etiqueta:
        extra += f' viewBox="0 0 {_fmt(ancho)} {_fmt(alto)}"'
    etiqueta = etiqueta.replace("<svg", "<svg" + extra, 1)
    return etiqueta + texto[raiz.end():]


def _error_lectura(nombre, archivo):
    return (
        f"No se pudo leer la pose {nombre}. Revisa {_corto(archivo)}"
        " y vuelve a ejecutar."
    )


def _contenido_base(ruta, archivo, ancho, alto, nombre):
    """Markup of the base drawing, with no reference to outside files.

    Poses are shown as <img> in the sheet and the video, and an SVG loaded
    that way loads no external resource, so a PNG base is embedded as a
    data: URI instead of being linked.
    """
    if archivo.lower().endswith(".svg"):
        return _svg_base(ruta, archivo, ancho, alto, nombre)
    datos = base64.b64encode(_leer(ruta, archivo, nombre)).decode("ascii")
    return (
        f'<image href="data:image/png;base64,{datos}" x="0" y="0"'
        f' width="{_fmt(ancho)}" height="{_fmt(alto)}"/>'
    )


def _generar_svg(base, ancho, alto, zona, pivote, grados):
    p = _prefijo(base)
    puntos = " ".join(f"{_fmt(x)},{_fmt(y)}" for x, y in zona)
    contorno = "M" + " L".join(f"{_fmt(x)} {_fmt(y)}" for x, y in zona) + " Z"
    w, h = _fmt(ancho), _fmt(alto)
    giro = f"rotate({_fmt(grados)} {_fmt(pivote[0])} {_fmt(pivote[1])})"
    trazo = _fmt(max(1.0, round(max(ancho, alto) / 400, 2)))
    svg = (
        f'<svg xmlns="{XMLNS}" width="{w}" height="{h}"'
        f' viewBox="0 0 {w} {h}">\n'
        f'<defs>\n<g id="{p}-base">{base}</g>\n'
        f'<clipPath id="{p}-fuera"><path clip-rule="evenodd"'
        f' fill-rule="evenodd" d="M0 0 H{w} V{h} H0 Z {contorno}"/>'
        "</clipPath>\n"
        f'<clipPath id="{p}-dentro"><path d="{contorno}"/></clipPath>\n'
        "</defs>\n"
        f'<use href="#{p}-base" clip-path="url(#{p}-fuera)"/>\n'
        f'<g transform="{giro}">\n'
        f'<g clip-path="url(#{p}-dentro)"><use href="#{p}-base"/></g>\n'
        f'<polygon points="{puntos}" fill="none" stroke="{COLOR_MARCA}"'
        f' stroke-width="{trazo}" stroke-dasharray="{trazo} {trazo}"/>\n'
        "</g>\n</svg>\n"
    )
    try:
        ET.fromstring(svg)
    except ET.ParseError:
        raise VarianteError(
            "No se pudo leer la pose base como SVG."
            " Revisa el archivo y vuelve a ejecutar."
        ) from None
    return svg


def _sin_escribir(destino, exc):
    motivo = exc.strerror or str(exc)
    return VarianteError(
        f"No se pudo escribir {_corto(destino)}: {motivo}."
        f" Revisa los permisos de {_corto(destino)} y vuelve a ejecutar."
    )


def _escribir_atomico(carpeta, final, datos, modo):
    """Write bytes to `final` through a temp file in `carpeta`."""
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=carpeta, prefix=".atta-", suffix=".tmp")
        with os.fdopen(fd, "wb") as f:
            f.write(datos)
        os.chmod(tmp, modo)
        os.replace(tmp, final)
        tmp = None
    finally:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass


def _modo(ruta):
    return stat.S_IMODE(os.stat(ruta).st_mode)


def crear_variante(personaje, base, nuevo, zona, pivote, grados):
    """Create the pose `nuevo` from `base`; return the success message."""
    ruta = personaje.rstrip("/") or personaje
    data, error = _load(ruta)
    if error:
        raise VarianteError(error.replace(ruta, _corto(ruta)))
    carpeta = _carpeta(ruta)
    poses = data.get("poses")
    poses = poses if isinstance(poses, list) else []
    nombres = [p.get("nombre") for p in poses if isinstance(p, dict)]
    pose = next(
        (p for p in poses if isinstance(p, dict) and p.get("nombre") == base),
        None,
    )
    if pose is None:
        raise VarianteError(
            f"No existe la pose {_corto(base)} en {_corto(carpeta)}"
        )
    if nuevo in nombres:
        raise VarianteError(
            f"Ya existe la pose {_corto(nuevo)} en {_corto(carpeta)}"
        )
    if not nombre_valido(nuevo):
        raise VarianteError(
            f"Nombre de pose no válido: {_corto(nuevo)}."
            " Usa letras, números, guiones o guiones bajos."
        )
    relativo = f"poses/{nuevo}.svg"
    if _is_outside(ruta, "poses"):
        raise VarianteError(
            "La carpeta poses apunta fuera de la carpeta del personaje."
            " Revisa poses y vuelve a ejecutar."
        )
    final_svg = os.path.join(ruta, "poses", f"{nuevo}.svg")
    if os.path.lexists(final_svg):
        raise VarianteError(
            f"Ya existe {relativo}; usa otro nombre o bórralo"
        )
    puntos = _parse_zona(zona)
    centro = _parse_pivote(pivote)
    giro = _parse_grados(grados)
    nombre_base = _corto(base)
    archivo = _pose_base(ruta, pose, nombre_base)
    tamano = _tamano(ruta, archivo, {})
    if not tamano:
        raise VarianteError(
            f"No se pudo leer el tamaño de la pose {nombre_base}."
            f" Revisa {_corto(archivo)} y vuelve a ejecutar."
        )
    ancho, alto = tamano
    contenido = _contenido_base(ruta, archivo, ancho, alto, nombre_base)
    svg = _generar_svg(contenido, ancho, alto, puntos, centro, giro)

    nueva = copy.deepcopy(pose)
    nueva["nombre"] = nuevo
    nueva["archivo"] = relativo
    data["poses"].append(nueva)
    texto = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    _publicar(ruta, final_svg, svg, texto, archivo)
    return (
        f"Pose {_corto(nuevo)} creada desde {nombre_base}"
        f" (zona girada {_fmt(giro)}°)"
    )


def _publicar(ruta, final_svg, svg, texto, archivo):
    """Write the SVG, then personaje.json; undo the SVG if the JSON fails."""
    carpeta_poses = os.path.dirname(final_svg)
    json_final = os.path.join(ruta, "personaje.json")
    creada = False
    svg_escrito = False
    try:
        modo_svg = _modo(os.path.join(ruta, archivo))
        modo_json = _modo(json_final)
        if not os.path.isdir(carpeta_poses):
            os.makedirs(carpeta_poses)
            creada = True
        _escribir_atomico(carpeta_poses, final_svg, svg.encode("utf-8"), modo_svg)
        svg_escrito = True
        _escribir_atomico(ruta, json_final, texto.encode("utf-8"), modo_json)
    except OSError as exc:
        destino = json_final if svg_escrito else final_svg
        if svg_escrito:
            try:
                os.remove(final_svg)
            except OSError:
                pass
        if creada:
            try:
                os.rmdir(carpeta_poses)
            except OSError:
                pass
        raise _sin_escribir(destino, exc) from None
