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


def _check_pose(base, pose, errores):
    nombre = pose.get("nombre") if isinstance(pose, dict) else None
    if not isinstance(nombre, str) or not nombre:
        errores.append("Una pose no tiene nombre")
        return
    archivo = pose.get("archivo")
    if not isinstance(archivo, str):
        errores.append(f"La pose {nombre} no indica su archivo")
    else:
        error = _check_file(base, archivo, f"La pose {nombre}")
        if error:
            errores.append(error)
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
