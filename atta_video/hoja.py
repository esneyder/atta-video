"""Contact sheet (hoja.html): one row per pose, one column per mouth."""

import json
import math
import os
import re
import struct
import tempfile
from dataclasses import dataclass, field
from html import escape

from atta_video.personaje import (
    BOCAS, FIX, ROTACION_MAXIMA, cabe_en_float, caja_valida,
    escala_x_cabe, validar_personaje,
)

NOMBRE_ARCHIVO = "hoja.html"
OJOS_CERRADOS = "ojos cerrados"
REPOSO = "reposo"
# Without the pose's natural size the canvas can't be scaled as a whole, so
# the mouth and marks keep natural coordinates while the pose is shrunk with
# object-fit: the cell says so instead of showing a silent misalignment.
AVISO_TAMANO = (
    "Tamaño de la pose desconocido:"
    " la boca y las marcas pueden no estar alineadas."
)
CAMBIADO = (
    "personaje.json cambió mientras se generaba la hoja:"
    " vuelve a ejecutar el comando"
)
# Bytes read from each image to find its natural size (PNG IHDR, <svg> tag).
_CABECERA = 64 * 1024
_MEDIDA = re.compile(r"(\d{1,9}(?:\.\d{1,9})?)(?:px)?")
_ATRIBUTO = re.compile(r"""(?<![\w:-])([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")

ALTO_CELDA = 240
# Widest box: a pose wider than 4:1 is shrunk to fit it (whole canvas, one
# factor) instead of stretching every column of the grid.
ANCHO_MAXIMO = 4 * ALTO_CELDA
STYLE = (
    "body{font-family:sans-serif}"
    "table.hoja{border-collapse:separate;border-spacing:12px}"
    "th{font-weight:bold;text-align:center;vertical-align:top;"
    "min-width:6em;overflow-wrap:anywhere}"
    "th[scope=row]{text-align:left;position:sticky;left:0;z-index:1;"
    "background:#fff}"
    "thead th{position:sticky;top:0;z-index:1;background:#fff}"
    "thead td{position:sticky;top:0;left:0;z-index:2;background:#fff}"
    ".desplaza{overflow:auto;max-height:100vh}"
    ".aviso{margin:4px 0 0;color:#a00;font-size:small;"
    "overflow-wrap:anywhere}"
    ".celda{margin:0}"
    ".caja{box-sizing:content-box;position:relative;overflow:hidden;"
    "border:1px solid #666;"
    "background:conic-gradient(#ccc 25%,#fff 0 50%,#ccc 0 75%,#fff 0)"
    " 0 0/16px 16px}"
    ".lienzo{position:relative;display:inline-block}"
    ".caja .lienzo{position:absolute}"
    ".caja .lienzo.libre{position:static;display:block;height:100%}"
    ".lienzo img{display:block}"
    ".lienzo img.encima{position:absolute}"
    ".lienzo.libre img{max-width:100%;max-height:100%;object-fit:contain}"
    ".marca{position:absolute;width:0;height:0;pointer-events:none}"
    ".marca::before,.marca::after{content:'';position:absolute;"
    "background:#f0f;box-shadow:0 0 0 1px #fff}"
    ".borde-caja{position:absolute;box-sizing:border-box;"
    "outline:2px dashed #0a0;pointer-events:none}"
    ".marca::before{left:-10px;top:-1px;width:21px;height:3px}"
    ".marca::after{left:-1px;top:-10px;width:3px;height:21px}"
    "figcaption{overflow-wrap:anywhere}"
)


@dataclass
class Resultado:
    ruta: str = None
    celdas: int = 0
    errores: list = field(default_factory=list)


def _num(value):
    return repr(value) if isinstance(value, float) else str(value)


def _medida(texto):
    """Parse an SVG length in px (or unitless); None for other units."""
    m = _MEDIDA.fullmatch(texto.strip())
    if not m:
        return None
    valor = float(m.group(1))
    return valor if math.isfinite(valor) and valor > 0 else None


def _tamano_png(cabecera):
    if cabecera[:8] != b"\x89PNG\r\n\x1a\n" or cabecera[12:16] != b"IHDR":
        return None
    if len(cabecera) < 24:
        return None
    ancho, alto = struct.unpack(">II", cabecera[16:24])
    return (ancho, alto) if ancho and alto else None


def _tamano_svg(cabecera):
    texto = cabecera.decode("utf-8", "replace")
    etiqueta = re.search(r"<svg\b[^>]*>", texto)
    if not etiqueta:
        return None
    attrs = {
        m.group(1): m.group(2) if m.group(2) is not None else m.group(3)
        for m in _ATRIBUTO.finditer(etiqueta.group(0))
    }
    ancho = _medida(attrs.get("width", ""))
    alto = _medida(attrs.get("height", ""))
    if ancho and alto:
        return ancho, alto
    partes = re.split(r"[\s,]+", attrs.get("viewBox", "").strip())
    if len(partes) == 4:
        ancho, alto = _medida(partes[2]), _medida(partes[3])
        if ancho and alto:
            return ancho, alto
    return None


def _tamano(ruta, rel, cache):
    """Natural (width, height) of an image, or None if it can't be read."""
    if rel in cache:
        return cache[rel]
    tamano = None
    if not os.path.isabs(rel):
        try:
            with open(os.path.join(ruta, rel), "rb") as f:
                cabecera = f.read(_CABECERA)
        except (OSError, ValueError):
            cabecera = b""
        tamano = _tamano_png(cabecera) or _tamano_svg(cabecera)
    cache[rel] = tamano
    return tamano


def _dims(tamano):
    if not tamano:
        return ""
    ancho, alto = (int(v) if float(v).is_integer() else v for v in tamano)
    return f' width="{_num(ancho)}" height="{_num(alto)}"'


def _img(src, alt="", extra=""):
    return (
        f'<img src="{escape(src, quote=True)}"'
        f' alt="{escape(alt, quote=True)}"{extra}>'
    )


def _giro_css(rotacion, escala_x):
    """CSS functions turning and narrowing an image around its center."""
    piezas = []
    if rotacion != 0:
        piezas.append(f"rotate({_num(rotacion)}deg)")
    if escala_x != 1:
        piezas.append(f"scale({_num(escala_x)}, 1)")
    return " ".join(piezas)


def _centrada(punto, escala, natural, rotacion=0, escala_x=1):
    """Style and size attributes placing the image's center on `punto`.

    `escala` None means no scaling (eyes). `rotacion` and `escala_x` turn and
    narrow the image around its center; with the defaults nothing is added.
    """
    x, y = punto["x"], punto["y"]
    giro = _giro_css(rotacion, escala_x)
    if natural:
        try:
            ancho, alto = natural
            if escala is not None and escala != 1:
                ancho, alto = ancho * escala, alto * escala
                dims = f' width="{_num(ancho)}" height="{_num(alto)}"'
            else:
                dims = _dims(natural)
            estilo = f"left:{_num(x - ancho / 2)}px;top:{_num(y - alto / 2)}px"
            if giro:
                estilo += f";transform:{giro};transform-origin:center"
            return estilo, dims
        except OverflowError:
            pass
    transformacion = "translate(-50%,-50%)"
    if rotacion != 0:
        transformacion += f" rotate({_num(rotacion)}deg)"
    if escala_x != 1:
        transformacion += f" scale({_num(escala * escala_x)}, {_num(escala)})"
    elif escala is not None:
        transformacion += f" scale({_num(escala)})"
    estilo = f"left:{_num(x)}px;top:{_num(y)}px;transform:{transformacion}"
    return estilo, ""


def _marca(clase, punto):
    return (
        f'<span class="marca {clase}"'
        f' style="left:{_num(punto["x"])}px;top:{_num(punto["y"])}px"></span>'
    )


def _borde_caja(caja):
    return (
        '<span class="borde-caja"'
        f' style="left:{_num(caja["x"])}px;top:{_num(caja["y"])}px;'
        f'width:{_num(caja["ancho"])}px;height:{_num(caja["alto"])}px"></span>'
    )


def _vacia():
    return '<figure class="celda"><div class="caja"></div></figure>'


def _celda(
    pose, etiqueta, parte, punto, tamano, escala, natural, caja, marcas,
    giro=(0, 1),
):
    """One cell; with `escala` or a `giro` the part is centered on `punto`."""
    rotulo = f"{pose['nombre']} · {etiqueta}"
    ancho_caja, tam_pose = caja
    if escala is None and giro == (0, 1):
        estilo = f"left:{_num(punto['x'])}px;top:{_num(punto['y'])}px"
        dims = tamano(parte)
    else:
        estilo, dims = _centrada(punto, escala, natural(parte), *giro)
    lienzo = _img(pose["archivo"], extra=tamano(pose["archivo"])) + _img(
        parte, rotulo, f' class="encima" style="{estilo}"{dims}'
    )
    if marcas:
        lienzo += _marca("boca", pose["boca"]) + _marca("ojos", pose["ojos"])
        if "caja" in pose:
            lienzo += _borde_caja(pose["caja"])
    if tam_pose:
        factor = ALTO_CELDA / tam_pose[1]
        arriba = "0"
        if tam_pose[0] * factor > ancho_caja:
            factor = ancho_caja / tam_pose[0]
            arriba = f"{_num((ALTO_CELDA - tam_pose[1] * factor) / 2)}px"
        izq = (ancho_caja - tam_pose[0] * factor) / 2
        attrs = (
            f' style="left:{_num(izq)}px;top:{arriba};'
            f"transform:scale({_num(factor)});"
            'transform-origin:0 0"'
        )
        clase, aviso = "lienzo", ""
    else:
        attrs, clase = "", "lienzo libre"
        aviso = f'<p class="aviso">{escape(AVISO_TAMANO)}</p>'
    return (
        f'<figure class="celda"><div class="caja"><div class="{clase}"{attrs}>'
        f"{lienzo}</div></div>{aviso}"
        f"<figcaption>{escape(rotulo)}</figcaption></figure>"
    )


def _partes(pose, data, columna):
    """(image, point, scale, turn) for a column of `pose`, or None if empty."""
    escala = pose["boca"].get("escala", 1)
    giro = (pose["boca"].get("rotacion", 0), pose["boca"].get("escala_x", 1))
    if columna == OJOS_CERRADOS:
        if not pose.get("parpadea", True):
            return None
        giro_ojos = (pose["ojos"].get("rotacion", 0), 1)
        imagen = pose.get("ojos_cerrados", data["ojos_cerrados"])
        return imagen, pose["ojos"], None, giro_ojos
    if columna == REPOSO:
        if "reposo" not in pose:
            return None
        return pose["reposo"], pose["boca"], escala, giro
    propias = pose.get("bocas", {})
    imagen = propias.get(columna, data["bocas"][columna])
    return imagen, pose["boca"], escala, giro


def _tabla(ruta, data, poses, marcas):
    """Return (table html, cells with an image, box width in px)."""
    cache = {}

    def tamano(rel):
        return _dims(_tamano(ruta, rel, cache))

    def natural(rel):
        return _tamano(ruta, rel, cache)

    ancho = ALTO_CELDA
    tamanos = [natural(pose["archivo"]) for pose in poses]
    for tam in tamanos:
        if tam:
            try:
                ancho = max(ancho, math.ceil(tam[0] * ALTO_CELDA / tam[1]))
            except OverflowError:
                pass
    ancho = min(ancho, ANCHO_MAXIMO)
    columnas = list(BOCAS) + [OJOS_CERRADOS]
    if any("reposo" in p for p in poses):
        columnas.append(REPOSO)
    cabecera = "<td></td>" + "".join(
        f'<th scope="col">{escape(c)}</th>' for c in columnas
    )
    filas, total = [], 0
    for pose, tam in zip(poses, tamanos):
        caja = (ancho, tam)
        tds = []
        for columna in columnas:
            partes = _partes(pose, data, columna)
            if partes is None:
                tds.append(_vacia())
                continue
            parte, punto, escala, giro = partes
            tds.append(
                _celda(
                    pose, columna, parte, punto, tamano, escala, natural,
                    caja, marcas, giro,
                )
            )
            total += 1
        filas.append(
            f'<tr><th scope="row">{escape(pose["nombre"])}</th>'
            + "".join(f"<td>{t}</td>" for t in tds)
            + "</tr>"
        )
    tabla = (
        '<div class="desplaza"><table class="hoja"><thead><tr>'
        f'{cabecera}</tr></thead><tbody>{"".join(filas)}</tbody></table></div>'
    )
    return tabla, total, ancho


def _documento(data, tabla, ancho):
    nombre = escape(data["nombre"])
    caja = f".caja{{width:{ancho}px;height:{ALTO_CELDA}px}}"
    return (
        "<!DOCTYPE html>\n<html lang=\"es\"><head>"
        '<meta charset="utf-8">'
        f"<title>Hoja de {nombre}</title><style>{STYLE}{caja}</style></head>"
        f"<body><h1>{nombre}</h1>{tabla}</body></html>\n"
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
            vista = memoryview(datos)
            while vista:
                vista = vista[os.write(fd, vista):]
        finally:
            os.close(fd)
        # os.chmod on the path is portable; os.fchmod is Unix-only.
        os.chmod(tmp, _modo_por_umask())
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
    except (ValueError, RecursionError):
        return None, f"personaje.json no es JSON válido: {FIX}"


def _es_numero(valor):
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def _es_punto(valor):
    return (
        isinstance(valor, dict)
        and _es_numero(valor.get("x"))
        and _es_numero(valor.get("y"))
    )


def _forma_valida(data):
    """True if the re-read data still has every key the sheet uses."""
    if not isinstance(data, dict) or not isinstance(data.get("nombre"), str):
        return False
    bocas, poses = data.get("bocas"), data.get("poses")
    if not isinstance(bocas, dict) or not isinstance(poses, list) or not poses:
        return False
    if not all(isinstance(bocas.get(b), str) for b in BOCAS):
        return False
    if not isinstance(data.get("ojos_cerrados"), str):
        return False
    return all(
        isinstance(p, dict)
        and isinstance(p.get("nombre"), str)
        and isinstance(p.get("archivo"), str)
        and _es_punto(p.get("boca"))
        and _es_punto(p.get("ojos"))
        and _escala_valida(p["boca"])
        and _giro_valido(p["boca"], p["ojos"])
        and ("reposo" not in p or (isinstance(p["reposo"], str) and p["reposo"]))
        and ("parpadea" not in p or isinstance(p["parpadea"], bool))
        and ("ojos_cerrados" not in p or _ruta_valida(p["ojos_cerrados"]))
        and ("bocas" not in p or _bocas_validas(p["bocas"]))
        and ("caja" not in p or caja_valida(p["caja"]))
        for p in poses
    )


def _ruta_valida(valor):
    return isinstance(valor, str) and bool(valor)


def _bocas_validas(bocas):
    return isinstance(bocas, dict) and all(
        _ruta_valida(bocas[b]) for b in BOCAS if b in bocas
    )


def _escala_valida(boca):
    if "escala" not in boca:
        return True
    escala = boca["escala"]
    if not _es_numero(escala):
        return False
    if isinstance(escala, float) and not math.isfinite(escala):
        return False
    return escala > 0


def _numero_finito(valor):
    # Huge ints cannot go through math.isfinite (OverflowError).
    return _es_numero(valor) and (isinstance(valor, int) or math.isfinite(valor))


def _rotacion_valida(punto):
    if "rotacion" not in punto:
        return True
    valor = punto["rotacion"]
    return _numero_finito(valor) and -ROTACION_MAXIMA <= valor <= ROTACION_MAXIMA


def _giro_valido(boca, ojos):
    if "escala_x" in boca:
        escala_x = boca["escala_x"]
        if (
            not _numero_finito(escala_x)
            or not cabe_en_float(escala_x)
            or escala_x <= 0
            # Runs after _escala_valida; the cell is drawn at the product.
            or not escala_x_cabe(boca.get("escala", 1), escala_x)
        ):
            return False
    return _rotacion_valida(boca) and _rotacion_valida(ojos)


def _coordenada_no_finita(poses):
    for pose in poses:
        for parte in ("boca", "ojos"):
            for eje in ("x", "y"):
                valor = pose[parte][eje]
                if isinstance(valor, float) and not math.isfinite(valor):
                    return (
                        f"La pose {pose['nombre']} tiene una coordenada no"
                        f" válida en {parte}.{eje}: {valor!r}."
                        " Usa un número finito en personaje.json"
                    )
    return None


def generar_hoja(ruta, pose=None, marcas=False):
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
    if not _forma_valida(data):
        res.errores.append(CAMBIADO)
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
    tabla, celdas, ancho = _tabla(ruta, data, poses, marcas)
    error = _escribir(ruta, _documento(data, tabla, ancho))
    if error:
        res.errores.append(error)
        return res
    res.ruta = os.path.join(ruta, NOMBRE_ARCHIVO)
    res.celdas = celdas
    return res
