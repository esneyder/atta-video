"""Validation of the character folder format (personaje.json + parts)."""

import json
import math
import os
from dataclasses import dataclass, field

BOCAS = ("r", "A", "E", "I", "O", "U", "mbp", "FV", "L", "S")
SILENCIO = "silencio"
IMAGE_EXTENSIONS = (".svg", ".png")
FIX = "corrige el archivo y vuelve a ejecutar"


@dataclass
class Resultado:
    nombre: str = None
    poses: int = 0
    errores: list = field(default_factory=list)


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_scale(value):
    return _is_number(value) and math.isfinite(value) and value > 0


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
