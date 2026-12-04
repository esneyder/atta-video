"""Contact sheet (hoja.html) with every pose x mouth combination."""

import json
import math
import os
import tempfile
from dataclasses import dataclass, field
from html import escape

from atta_video.personaje import BOCAS, validar_personaje

NOMBRE_ARCHIVO = "hoja.html"
OJOS_CERRADOS = "ojos cerrados"

STYLE = (
    "body{font-family:sans-serif}"
    ".hoja{display:flex;flex-wrap:wrap;gap:12px}"
    ".celda{margin:0}"
    ".lienzo{position:relative;display:inline-block}"
    ".lienzo img{display:block}"
    ".lienzo img.encima{position:absolute}"
    "figcaption{overflow-wrap:anywhere}"
)


@dataclass
class Resultado:
    ruta: str = None
    celdas: int = 0
    errores: list = field(default_factory=list)


def _num(value):
    return repr(value) if isinstance(value, float) else str(value)


def _img(src, alt="", extra=""):
    return (
        f'<img src="{escape(src, quote=True)}"'
        f' alt="{escape(alt, quote=True)}"{extra}>'
    )


def _celda(pose, etiqueta, parte, punto):
    estilo = f"left:{_num(punto['x'])}px;top:{_num(punto['y'])}px"
    rotulo = f"{pose['nombre']} · {etiqueta}"
    lienzo = _img(pose["archivo"]) + _img(
        parte, rotulo, f' class="encima" style="{estilo}"'
    )
    return (
        '<figure class="celda"><div class="lienzo">'
        f"{lienzo}</div>"
        f"<figcaption>{escape(rotulo)}</figcaption></figure>"
    )


def _celdas(data, poses):
    celdas = []
    for pose in poses:
        for boca in BOCAS:
            celdas.append(_celda(pose, boca, data["bocas"][boca], pose["boca"]))
        celdas.append(
            _celda(pose, OJOS_CERRADOS, data["ojos_cerrados"], pose["ojos"])
        )
    return celdas


def _documento(data, celdas):
    nombre = escape(data["nombre"])
    return (
        "<!DOCTYPE html>\n<html lang=\"es\"><head>"
        '<meta charset="utf-8">'
        f"<title>Hoja de {nombre}</title><style>{STYLE}</style></head>"
        f"<body><h1>{nombre}</h1>"
        f'<div class="hoja">{"".join(celdas)}</div></body></html>\n'
    )


def _modo_por_umask():
    actual = os.umask(0)
    os.umask(actual)
    return 0o666 & ~actual


def _escribir(ruta, contenido):
    destino = os.path.join(ruta, NOMBRE_ARCHIVO)
    try:
        datos = contenido.encode("utf-8")
    except UnicodeEncodeError:
        return (
            f"No se pudo escribir {destino}: personaje.json tiene texto que"
            " no se puede guardar en UTF-8. Corrige los nombres y rutas"
            " de personaje.json"
        )
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(prefix=".hoja-", suffix=".tmp", dir=ruta)
        try:
            os.fchmod(fd, _modo_por_umask())
            vista = memoryview(datos)
            while vista:
                vista = vista[os.write(fd, vista):]
        finally:
            os.close(fd)
        os.replace(tmp, destino)
        tmp = None
        return None
    except OSError as exc:
        return f"No se pudo escribir {destino}: {exc.strerror or exc}"
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _leer(ruta):
    """Return (data, error) re-reading personaje.json after validation."""
    archivo = os.path.join(ruta, "personaje.json")
    try:
        with open(archivo, "rb") as f:
            return json.loads(f.read().decode("utf-8")), None
    except OSError as exc:
        return None, f"No se pudo leer {archivo}: {exc.strerror or exc}"
    except (ValueError, RecursionError) as exc:
        return None, f"No se pudo leer {archivo}: {exc}"


def _coordenada_no_finita(poses):
    for pose in poses:
        for parte in ("boca", "ojos"):
            for eje in ("x", "y"):
                valor = pose[parte][eje]
                if isinstance(valor, float) and not math.isfinite(valor):
                    return (
                        f"La pose {pose['nombre']} tiene una coordenada no"
                        f" válida en {parte}.{eje}: {valor!r}."
                        " Usa un número finito"
                    )
    return None


def generar_hoja(ruta, pose=None):
    """Write `ruta`/hoja.html and return a Resultado.

    Reuses `validar_personaje`; an invalid character yields its exact errors
    and nothing is written. Never raises for bad content.
    """
    res = Resultado()
    validacion = validar_personaje(ruta)
    if validacion.errores:
        res.errores = list(validacion.errores)
        return res
    data, error = _leer(ruta)
    if error:
        res.errores.append(error)
        return res
    poses = data["poses"]
    if pose is not None:
        elegidas = [p for p in poses if p["nombre"] == pose]
        if not elegidas:
            nombres = ", ".join(p["nombre"] for p in poses)
            res.errores.append(
                f"No hay una pose llamada «{pose}» en {ruta}. Poses: {nombres}"
            )
            return res
        poses = elegidas
    error = _coordenada_no_finita(poses)
    if error:
        res.errores.append(error)
        return res
    celdas = _celdas(data, poses)
    error = _escribir(ruta, _documento(data, celdas))
    if error:
        res.errores.append(error)
        return res
    res.ruta = os.path.join(ruta, NOMBRE_ARCHIVO)
    res.celdas = len(celdas)
    return res
