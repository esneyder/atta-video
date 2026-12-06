"""Validation of the character folder format (personaje.json + parts)."""

import json
import math
import os
import re
import shutil
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

BOCAS = ("r", "A", "E", "I", "O", "U", "mbp", "FV", "L", "S")
SILENCIO = "silencio"
IMAGE_EXTENSIONS = (".svg", ".png")
FIX = "corrige el archivo y vuelve a ejecutar"
ROTACION_MAXIMA = 45


@dataclass
class Resultado:
    nombre: str = None
    poses: int = 0
    errores: list = field(default_factory=list)


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_scale(value):
    return _is_number(value) and math.isfinite(value) and value > 0


def _is_rotation(value):
    return (
        _is_number(value)
        and _is_finite(value)
        and -ROTACION_MAXIMA <= value <= ROTACION_MAXIMA
    )


def cabe_en_float(value):
    """True if the number converts to a finite float (no huge ints)."""
    try:
        return math.isfinite(float(value))
    except OverflowError:
        return False


def escala_x_cabe(escala, escala_x):
    """True if `escala * escala_x` is a finite float, so CSS can draw it."""
    if not (cabe_en_float(escala) and cabe_en_float(escala_x)):
        return False
    return math.isfinite(float(escala) * float(escala_x))


def _is_positive(value):
    # escala_x multiplies a float scale, so it must fit in a float.
    return (
        _is_number(value)
        and _is_finite(value)
        and cabe_en_float(value)
        and value > 0
    )


def _is_narrowing(boca):
    """`boca.escala_x` is valid alone and times `boca.escala`.

    An invalid `escala` has its own error, so the product is not checked.
    """
    escala_x = boca["escala_x"]
    if not _is_positive(escala_x):
        return False
    escala = boca.get("escala", 1)
    return not _is_scale(escala) or escala_x_cabe(escala, escala_x)


def _is_point(value):
    return (
        isinstance(value, dict)
        and _is_number(value.get("x"))
        and _is_number(value.get("y"))
    )


def _is_finite(value):
    # Huge ints cannot go through math.isfinite (OverflowError).
    return isinstance(value, int) or math.isfinite(value)


def caja_valida(caja):
    """True when `caja` is {x, y, ancho, alto}: numbers, size > 0, origin >= 0."""
    if not isinstance(caja, dict):
        return False
    for clave in ("x", "y", "ancho", "alto"):
        valor = caja.get(clave)
        if not _is_number(valor) or not _is_finite(valor):
            return False
    return (
        caja["x"] >= 0 and caja["y"] >= 0
        and caja["ancho"] > 0 and caja["alto"] > 0
    )


def _fuera_de_imagen(caja, tamano):
    ancho, alto = tamano
    try:
        return caja["x"] + caja["ancho"] > ancho or caja["y"] + caja["alto"] > alto
    except OverflowError:
        return True


def _is_outside(base, rel):
    if os.path.isabs(rel):
        return True
    try:
        real_base = os.path.realpath(base)
        real = os.path.realpath(os.path.join(base, rel))
    except (ValueError, OSError):
        # Unresolvable path (e.g. embedded NUL): cannot name a file, so the
        # existence check reports it as missing.
        return False
    try:
        return os.path.commonpath([real_base, real]) != real_base
    except ValueError:
        # Different drives on Windows: the path is outside the folder.
        return True


def _exists(base, rel):
    try:
        return os.path.isfile(os.path.join(base, rel))
    except (ValueError, OSError):
        return False


def _check_file(base, rel, subject, *, plural=False, image=True):
    """Return the error line for a referenced file, or None when it is fine.

    `subject` is the part ("La pose X"); `plural` picks the verb form.
    """
    verb = "apuntan" if plural else "apunta"
    if _is_outside(base, rel):
        return (
            f"{subject} apunta a {rel}, que está fuera de la carpeta del personaje"
        )
    if image and not rel.lower().endswith(IMAGE_EXTENSIONS):
        return f"{subject} usa {rel}, que no es SVG ni PNG"
    if not _exists(base, rel):
        return f"{subject} {verb} a {rel}, que no existe"
    return None


def _load(ruta):
    """Return (data, error); error stops validation."""
    if not os.path.isdir(ruta):
        return None, f"La carpeta {ruta} no existe"
    archivo = os.path.join(ruta, "personaje.json")
    if not os.path.isfile(archivo):
        if os.path.lexists(archivo):
            return None, f"personaje.json no es JSON válido: {FIX}"
        return None, f"Falta personaje.json en {ruta}"
    try:
        with open(archivo, "rb") as f:
            data = json.loads(f.read().decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return None, f"personaje.json no es JSON válido: {FIX}"
    if not isinstance(data, dict):
        return None, f"personaje.json debe ser un objeto JSON: {FIX}"
    return data, None


def _check_caja(base, archivo, error_archivo, nombre, caja, errores):
    if not caja_valida(caja):
        errores.append(
            f"La caja de la pose {nombre} debe tener x, y, ancho y alto"
            " numéricos, con ancho y alto mayores que 0 y x e y no negativos"
        )
        return
    if not isinstance(archivo, str) or error_archivo:
        return
    # hoja.py imports this module, so the import cannot be at the top.
    from atta_video.hoja import _tamano

    tamano = _tamano(base, archivo, {})
    if tamano and _fuera_de_imagen(caja, tamano):
        errores.append(
            f"La caja de la pose {nombre} se sale de la imagen"
            f" ({tamano[0]}×{tamano[1]})"
        )


def _check_pose(base, pose, errores):
    nombre = pose.get("nombre") if isinstance(pose, dict) else None
    if not isinstance(nombre, str) or not nombre:
        errores.append("Una pose no tiene nombre")
        return
    archivo = pose.get("archivo")
    error_archivo = None
    if not isinstance(archivo, str):
        errores.append(f"La pose {nombre} no indica su archivo")
    else:
        error_archivo = _check_file(base, archivo, f"La pose {nombre}")
        if error_archivo:
            errores.append(error_archivo)
    if "caja" in pose:
        _check_caja(base, archivo, error_archivo, nombre, pose["caja"], errores)
    boca = pose.get("boca")
    if not _is_point(boca):
        errores.append(f"La pose {nombre} no indica dónde va la boca")
    if not _is_point(pose.get("ojos")):
        errores.append(f"La pose {nombre} no indica dónde van los ojos")
    if _is_point(boca) and "escala" in boca and not _is_scale(boca["escala"]):
        errores.append(
            f"La escala de la boca de la pose {nombre} debe ser un número mayor que 0"
        )
    if _is_point(boca) and "rotacion" in boca and not _is_rotation(boca["rotacion"]):
        errores.append(
            f"La rotación de la boca de la pose {nombre} debe estar entre"
            f" -{ROTACION_MAXIMA} y {ROTACION_MAXIMA} grados"
        )
    if _is_point(boca) and "escala_x" in boca and not _is_narrowing(boca):
        errores.append(
            f"La escala_x de la boca de la pose {nombre} debe ser un número mayor que 0"
        )
    if "reposo" in pose:
        reposo = pose["reposo"]
        sujeto = f"La boca de reposo de la pose {nombre}"
        if not isinstance(reposo, str) or not reposo:
            errores.append(f"{sujeto} debe ser la ruta de una imagen")
        else:
            error = _check_file(base, reposo, sujeto)
            if error:
                errores.append(error)
    if "parpadea" in pose and not isinstance(pose["parpadea"], bool):
        errores.append(f"El parpadeo de la pose {nombre} debe ser true o false")
    if "bocas" in pose:
        _check_bocas_pose(base, nombre, pose["bocas"], errores)
    if "ojos_cerrados" in pose:
        ojos = pose["ojos_cerrados"]
        sujeto = f"Los ojos cerrados de la pose {nombre}"
        if not isinstance(ojos, str) or not ojos:
            errores.append(f"{sujeto} deben ser la ruta de una imagen")
        else:
            error = _check_file(base, ojos, sujeto, plural=True)
            if error:
                errores.append(error)


def _check_bocas_pose(base, nombre, bocas, errores):
    if not isinstance(bocas, dict):
        errores.append(
            f"Las bocas de la pose {nombre} deben ser un objeto con una imagen por sonido"
        )
        return
    validos = BOCAS + (SILENCIO,)
    for clave, rel in bocas.items():
        if clave not in validos:
            errores.append(
                f"La pose {nombre} define la boca {clave}, que no es un sonido "
                f"válido ({', '.join(validos)})"
            )
            continue
        sujeto = f"La boca {clave} de la pose {nombre}"
        if not isinstance(rel, str) or not rel:
            errores.append(f"{sujeto} debe ser la ruta de una imagen")
            continue
        error = _check_file(base, rel, sujeto)
        if error:
            errores.append(error)


def validar_personaje(ruta):
    """Validate the character folder `ruta` and return a Resultado.

    Never raises for bad content: every problem becomes a line in `errores`.
    """
    res = Resultado()
    data, fatal = _load(ruta)
    if fatal:
        res.errores.append(fatal)
        return res
    errores = res.errores

    nombre = data.get("nombre")
    if isinstance(nombre, str):
        res.nombre = nombre
    else:
        errores.append("El personaje no tiene nombre")

    poses = data.get("poses")
    if isinstance(poses, list) and poses:
        res.poses = len(poses)
        for pose in poses:
            _check_pose(ruta, pose, errores)
    else:
        errores.append("El personaje no tiene poses")

    bocas = data.get("bocas")
    if not isinstance(bocas, dict):
        bocas = {}
    for clave in BOCAS + (SILENCIO,):
        rel = bocas.get(clave)
        if not isinstance(rel, str):
            errores.append(f"Falta la boca {clave}")
            continue
        error = _check_file(ruta, rel, f"La boca {clave}")
        if error:
            errores.append(error)

    ojos = data.get("ojos_cerrados")
    if not isinstance(ojos, str):
        errores.append("Falta la imagen de ojos cerrados")
    else:
        error = _check_file(ruta, ojos, "Los ojos cerrados", plural=True)
        if error:
            errores.append(error)

    # `voz` is an ElevenLabs voice id, not a file path.
    if "voz" in data and (not isinstance(data["voz"], str) or not data["voz"]):
        errores.append("La voz debe ser un id de ElevenLabs (texto no vacío)")
    return res


# --- personaje desde-svg ---------------------------------------------------

LIENZO_ANCHO = 1080
LIENZO_ALTO = 1920
PERSONAJES = "personajes"
FRENTE = "frente"
# Mouth scale (width, height) factors, applied from the top edge.
FACTORES_BOCA = {
    "A": (1.00, 1.15),
    "E": (1.05, 0.80),
    "I": (1.08, 0.50),
    "O": (0.70, 1.00),
    "U": (0.50, 0.70),
    "FV": (0.95, 0.32),
    "L": (0.90, 0.85),
    "S": (1.00, 0.38),
    "r": (1.00, 0.55),
}
COLOR_TRAZO = "#5a1f1f"
GROSOR_MBP = 0.12  # closed-mouth stroke width, as a fraction of the mouth height
MIN_GROSOR_MBP = 2
MAX_VALOR_BOCA = 32
BLANCOS = ("#fff", "#ffffff", "white", "rgb(255,255,255)")
FILL_ESTILO_RE = re.compile(r"(?:^|;)\s*fill\s*:\s*([^;]*)", re.IGNORECASE)


class DesdeSvgError(Exception):
    """A user-facing failure of `personaje desde-svg`; the message is stderr."""


def _fmt_json(valor):
    """A number rounded to 3 decimals, kept numeric for personaje.json."""
    return float(f"{valor:.3f}") + 0.0


def _parsear_zona(texto, corto):
    fallo = DesdeSvgError(
        "La zona de la boca debe ser x,y,ancho,alto con números y ancho y"
        f" alto mayores que 0: {corto(texto)}. Escribe --boca x,y,ancho,alto"
    )
    from atta_video import bocas

    partes = texto.split(",")
    if len(partes) != 4:
        raise fallo
    valores = []
    for parte in partes:
        parte = parte.strip()
        if len(parte) > MAX_VALOR_BOCA or not bocas.NUM_RE.fullmatch(parte):
            raise fallo
        valor = float(parte)
        if not math.isfinite(valor):
            raise fallo
        valores.append(valor)
    if valores[2] <= 0 or valores[3] <= 0:
        raise fallo
    return tuple(valores)


def _leer_dibujo(dibujo, corto):
    from atta_video import bocas

    nombre = corto(dibujo)
    try:
        with open(dibujo, "rb") as f:
            datos = f.read(bocas.MAX_BYTES + 1)
    except FileNotFoundError:
        raise DesdeSvgError(f"No se encontró el dibujo {nombre}: revisa la ruta")
    except OSError as exc:
        raise DesdeSvgError(
            f"No se pudo leer el dibujo {nombre}: {exc.strerror or exc}."
            " Revisa los permisos y vuelve a ejecutar"
        )
    corregir = f"No se pudo leer el dibujo {nombre}: %s. Corrige el SVG y vuelve a ejecutar"
    try:
        raiz = bocas.parsear_hoja(datos)
        formas = bocas.listar_formas(raiz)
    except bocas.BocasError as exc:
        raise DesdeSvgError(corregir % corto(str(exc)))
    except bocas._Unsupported as exc:
        raise DesdeSvgError(corregir % f"no se admite {corto(str(exc))}")
    except (RecursionError, ValueError, OverflowError) as exc:
        raise DesdeSvgError(corregir % "el dibujo es demasiado complejo")
    return raiz, formas


def _tamano_dibujo(raiz):
    """(x, y, ancho, alto) of the drawing from viewBox or width/height."""
    from atta_video import bocas

    try:
        crudo = raiz.get("viewBox")
        if crudo is not None:
            valores = bocas._numeros(crudo, "viewBox")
            if len(valores) == 4 and valores[2] > 0 and valores[3] > 0:
                return tuple(valores)
        if raiz.get("width") is not None and raiz.get("height") is not None:
            ancho = bocas._numero(raiz.get("width"), "width")
            alto = bocas._numero(raiz.get("height"), "height")
            if ancho > 0 and alto > 0:
                return (0.0, 0.0, ancho, alto)
    except bocas._Unsupported:
        pass
    return None


def _es_blanco(el):
    relleno = el.get("fill")
    m = None
    for m in FILL_ESTILO_RE.finditer(el.get("style") or ""):
        pass
    if m is not None:
        relleno = m.group(1)
    if relleno is None:
        return False
    return re.sub(r"\s+", "", relleno).lower() in BLANCOS


def _es_fondo(forma, tamano):
    from atta_video import bocas

    if bocas._local(forma.elemento.tag) != "rect" or not _es_blanco(forma.elemento):
        return False
    x, y, ancho, alto = tamano
    x0, y0, x1, y1 = forma.caja
    return x0 <= x and y0 <= y and x1 >= x + ancho and y1 >= y + alto


def _dentro(caja, zona):
    x, y, ancho, alto = zona
    return (
        x <= caja[0] and caja[2] <= x + ancho
        and y <= caja[1] and caja[3] <= y + alto
    )


def _matriz(a, d, e, f):
    def num(valor):
        # More decimals than bocas._fmt: scale factors need them to stay
        # within 0.01 px of the box on a 1080x1920 canvas.
        texto = f"{valor:.6f}".rstrip("0").rstrip(".")
        return "0" if texto in ("", "-0") else texto

    return f"matrix({num(a)} 0 0 {num(d)} {num(e)} {num(f)})"


def _svg_lienzo(raiz, conservar, indice, matriz=None, extra=None):
    """A 1080x1920 transparent SVG with the kept shapes under `matriz`."""
    from atta_video import bocas

    svg = ET.Element(
        "svg",
        {
            "xmlns": bocas.SVG_NS,
            "width": str(LIENZO_ANCHO),
            "height": str(LIENZO_ALTO),
            "viewBox": f"0 0 {LIENZO_ANCHO} {LIENZO_ALTO}",
        },
    )
    if extra is not None:
        svg.append(extra)
    elif conservar:
        contenido = bocas._copiar_boca(raiz, conservar)
        if contenido is not None:
            defs = [
                bocas._copiar_profundo(d)
                for d in bocas._defs_necesarias(contenido, indice)
            ]
            defs = [d for d in defs if d is not None]
            if defs:
                nodo = ET.SubElement(svg, "defs")
                for d in defs:
                    nodo.append(d)
            g = ET.SubElement(svg, "g", {"transform": matriz})
            g.append(contenido)
    return ET.tostring(svg, encoding="unicode") + "\n"


def _calcular_desde_svg(raiz, formas, zona, nombre, dibujo_corto, zona_corta):
    """Return ({relative path: text}, number of mouth pieces removed)."""
    from atta_video import bocas

    tamano = _tamano_dibujo(raiz)
    if tamano is None:
        raise DesdeSvgError(
            f"El dibujo {dibujo_corto} no indica su tamaño."
            " Agrega viewBox a la etiqueta <svg> y vuelve a ejecutar"
        )
    vx, vy, ancho, alto = tamano
    formas = [f for f in formas if not _es_fondo(f, tamano)]
    piezas = [f for f in formas if _dentro(f.caja, zona)]
    if not piezas:
        raise DesdeSvgError(
            f"No hay piezas dentro de la zona de la boca {zona_corta}"
        )
    s = min(LIENZO_ANCHO / ancho, LIENZO_ALTO / alto)
    # Drawing space -> canvas: centred; the mouth zone centre goes to the
    # canvas centre in the mouth files.
    tx = (LIENZO_ANCHO - ancho * s) / 2 - vx * s
    ty = (LIENZO_ALTO - alto * s) / 2 - vy * s
    zx, zy = zona[0] + zona[2] / 2, zona[1] + zona[3] / 2
    boca = {"x": _fmt_json(s * zx + tx), "y": _fmt_json(s * zy + ty)}
    centro_x, centro_y = LIENZO_ANCHO / 2, LIENZO_ALTO / 2
    bx, by = centro_x - s * zx, centro_y - s * zy

    indice = bocas._definiciones(raiz)
    quitadas = {id(f.elemento) for f in piezas}
    resto = {id(f.elemento) for f in formas} - quitadas
    archivos = {
        "pose_frente.svg": _svg_lienzo(raiz, resto, indice, _matriz(s, s, tx, ty)),
        "boca_silencio.svg": _svg_lienzo(
            raiz, quitadas, indice, _matriz(s, s, bx, by)
        ),
    }
    u0 = min(f.caja[0] for f in piezas)
    u1 = max(f.caja[2] for f in piezas)
    v0 = min(f.caja[1] for f in piezas)
    v1 = max(f.caja[3] for f in piezas)
    ucx = (u0 + u1) / 2
    for clave, (fx, fy) in FACTORES_BOCA.items():
        # Top edge and horizontal centre of the pieces stay fixed.
        archivos[f"boca_{clave}.svg"] = _svg_lienzo(
            raiz, quitadas, indice,
            _matriz(s * fx, s * fy, bx + s * ucx * (1 - fx), by + s * v0 * (1 - fy)),
        )
    mitad = (u1 - u0) * s / 2
    cx, cy = bx + s * ucx, by + s * (v0 + v1) / 2
    fmt = bocas._fmt
    linea = ET.Element(
        "line",
        {
            "x1": fmt(cx - mitad), "y1": fmt(cy),
            "x2": fmt(cx + mitad), "y2": fmt(cy),
            "stroke": COLOR_TRAZO,
            "stroke-width": fmt(max(MIN_GROSOR_MBP, (v1 - v0) * s * GROSOR_MBP)),
            "stroke-linecap": "round",
            "fill": "none",
        },
    )
    archivos["boca_mbp.svg"] = _svg_lienzo(raiz, None, indice, extra=linea)
    archivos["ojos_cerrados.svg"] = _svg_lienzo(raiz, None, indice)
    data = {
        "nombre": nombre,
        "poses": [
            {
                "nombre": FRENTE,
                "archivo": "pose_frente.svg",
                "boca": boca,
                # Placeholder until the eyes are added: `validar` requires it.
                "ojos": {"x": _fmt_json(centro_x), "y": _fmt_json(centro_y)},
                "parpadea": False,
            }
        ],
        "bocas": {
            clave: f"boca_{clave}.svg" for clave in BOCAS + (SILENCIO,)
        },
        "ojos_cerrados": "ojos_cerrados.svg",
    }
    archivos["personaje.json"] = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    return archivos, len(piezas)


def crear_desde_svg(dibujo, zona_texto, nombre, base=PERSONAJES):
    """Create base/<nombre> from the drawing; return (path, pieces removed).

    Raises DesdeSvgError with the stderr line; nothing is left behind.
    """
    # Imported here: ejemplo and video_nuevo import this module at load time.
    from atta_video.ejemplo import nombre_valido
    from atta_video.video_nuevo import _corto

    if not nombre_valido(nombre):
        raise DesdeSvgError(
            f"Nombre de personaje no válido: {_corto(nombre)}."
            " Usa letras, números, guiones o guiones bajos."
        )
    dibujo_corto = _corto(dibujo)
    if not dibujo.lower().endswith(".svg"):
        raise DesdeSvgError(
            f"El dibujo debe ser SVG: {dibujo_corto}."
            " Vectorízalo primero con atta-video personaje vectorizar"
        )
    destino = os.path.join(base, nombre)
    if os.path.lexists(destino):
        raise DesdeSvgError(f"Ya existe el personaje {nombre}")
    zona = _parsear_zona(zona_texto, _corto)
    raiz, formas = _leer_dibujo(dibujo, _corto)
    archivos, quitadas = _calcular_desde_svg(
        raiz, formas, zona, nombre, dibujo_corto, _corto(zona_texto)
    )
    base_creada = not os.path.lexists(base)
    try:
        os.makedirs(base, exist_ok=True)
        os.mkdir(destino)
        for rel, texto in archivos.items():
            with open(os.path.join(destino, rel), "w", encoding="utf-8") as f:
                f.write(texto)
    except OSError as exc:
        if os.path.isdir(destino) and not os.path.islink(destino):
            shutil.rmtree(destino, ignore_errors=True)
        if base_creada and os.path.isdir(base):
            try:
                os.rmdir(base)
            except OSError:
                pass
        raise DesdeSvgError(
            f"No se pudo crear el personaje {nombre}: {exc.strerror or exc}."
            " Revisa los permisos de personajes/ y vuelve a ejecutar"
        )
    return destino, quitadas
