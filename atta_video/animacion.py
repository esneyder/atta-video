"""Compute the layers of one animation frame for any character."""

import math

from atta_video.personaje import (
    BOCAS, ROTACION_MAXIMA, SILENCIO, cabe_en_float, escala_x_cabe,
)

INICIO_PARPADEO = 2.0
PERIODO_PARPADEO = 4.0
DURACION_PARPADEO = 0.15
CAMPOS_ESCENA = ("pose", "voz_inicio", "voz_duracion", "duracion", "bocas")


def _numero(valor, nombre):
    if (
        isinstance(valor, bool)
        or not isinstance(valor, (int, float))
        or not math.isfinite(valor)
    ):
        raise ValueError(
            f"{nombre} debe ser un número finito; corrige el valor y vuelve a intentarlo"
        )
    return valor


def _texto(valor, nombre):
    if not isinstance(valor, str) or not valor or "\0" in valor:
        raise ValueError(
            f"{nombre} debe ser un texto no vacío y sin caracteres nulos; "
            "corrige personaje.json"
        )
    return valor


def _punto(valor, nombre):
    if not isinstance(valor, dict) or "x" not in valor or "y" not in valor:
        raise ValueError(
            f"{nombre} debe tener x e y; corrige personaje.json"
        )
    return {
        "x": _numero(valor["x"], f"{nombre}: x"),
        "y": _numero(valor["y"], f"{nombre}: y"),
    }


def _pose_cruda(personaje, nombre):
    poses = personaje.get("poses")
    if not isinstance(poses, list):
        raise ValueError("Las poses del personaje deben ser una lista; corrige personaje.json")
    encontrada = None
    for pose in poses:
        if not isinstance(pose, dict) or not isinstance(pose.get("nombre"), str):
            raise ValueError(
                "Cada pose del personaje debe tener un nombre de texto; corrige personaje.json"
            )
        if encontrada is None and pose["nombre"] == nombre:
            encontrada = pose
    if encontrada is None:
        raise ValueError(f"La pose {nombre} no existe en el personaje")
    return encontrada


def _buscar_pose(encontrada):
    return {
        "archivo": _texto(encontrada.get("archivo"), "El archivo de la pose"),
        "boca": _punto(encontrada.get("boca"), "La boca de la pose"),
        "ojos": _punto(encontrada.get("ojos"), "Los ojos de la pose"),
    }


def _escala(encontrada):
    boca = encontrada.get("boca")
    if not isinstance(boca, dict) or "escala" not in boca:
        return 1
    valor = boca["escala"]
    if (
        isinstance(valor, bool)
        or not isinstance(valor, (int, float))
        or (isinstance(valor, float) and not math.isfinite(valor))
        or valor <= 0
    ):
        raise ValueError(
            f"La escala de la boca de la pose {encontrada['nombre']} debe ser "
            "un número mayor que 0; corrige personaje.json"
        )
    return valor


def _numero_de_pose(encontrada, parte, campo, defecto, sujeto, condicion, requisito):
    """Optional number `campo` of the pose's `parte` point, or `defecto`."""
    punto = encontrada.get(parte)
    if not isinstance(punto, dict) or campo not in punto:
        return defecto
    valor = punto[campo]
    # Huge ints cannot go through math.isfinite (OverflowError).
    if (
        isinstance(valor, bool)
        or not isinstance(valor, (int, float))
        or (isinstance(valor, float) and not math.isfinite(valor))
        or not condicion(valor)
    ):
        raise ValueError(
            f"{sujeto} de la pose {encontrada['nombre']} {requisito}; "
            "corrige personaje.json"
        )
    return valor


def _rotacion(encontrada, parte, sujeto):
    return _numero_de_pose(
        encontrada, parte, "rotacion", 0, sujeto,
        lambda v: -ROTACION_MAXIMA <= v <= ROTACION_MAXIMA,
        f"debe estar entre -{ROTACION_MAXIMA} y {ROTACION_MAXIMA} grados",
    )


def _escala_x(encontrada, escala):
    # The mouth is drawn at escala * escala_x, so the product must fit too.
    return _numero_de_pose(
        encontrada, "boca", "escala_x", 1, "La escala_x de la boca",
        lambda v: v > 0 and cabe_en_float(v) and escala_x_cabe(escala, v),
        "debe ser un número mayor que 0",
    )


def _reposo(encontrada):
    if "reposo" not in encontrada:
        return None
    return _texto(
        encontrada["reposo"],
        f"La boca de reposo de la pose {encontrada['nombre']}",
    )


def _bocas_pose(encontrada):
    """Mouth images the pose overrides, keyed by sound; unknown keys are ignored."""
    if "bocas" not in encontrada:
        return {}
    bocas = encontrada["bocas"]
    nombre = encontrada["nombre"]
    if not isinstance(bocas, dict):
        raise ValueError(
            f"Las bocas de la pose {nombre} deben ser un objeto; corrige personaje.json"
        )
    return {
        clave: _texto(bocas[clave], f"La boca {clave} de la pose {nombre}")
        for clave in BOCAS + (SILENCIO,)
        if clave in bocas
    }


def _ojos_pose(encontrada):
    if "ojos_cerrados" not in encontrada:
        return None
    return _texto(
        encontrada["ojos_cerrados"],
        f"Los ojos cerrados de la pose {encontrada['nombre']}",
    )


def _parpadea(encontrada):
    valor = encontrada.get("parpadea", True)
    if not isinstance(valor, bool):
        raise ValueError(
            f"El parpadeo de la pose {encontrada['nombre']} debe ser true o "
            "false; corrige personaje.json"
        )
    return valor


def _validar_linea(linea, bocas):
    if not isinstance(linea, list):
        raise ValueError("La línea de tiempo de bocas debe ser una lista; revisa la escena")
    previo = None
    resultado = []
    for entrada in linea:
        if not isinstance(entrada, (list, tuple)) or len(entrada) != 2:
            raise ValueError(
                "Cada entrada de la línea de tiempo debe ser [tiempo, boca]; revisa la escena"
            )
        inicio = _numero(entrada[0], "El tiempo de la línea de tiempo")
        clave = entrada[1]
        if not isinstance(clave, str) or not clave or "\0" in clave:
            raise ValueError(
                "La boca de la línea de tiempo debe ser un texto no vacío; revisa la escena"
            )
        if clave not in bocas:
            raise ValueError(f"La boca {clave} no existe en el personaje")
        if previo is not None and inicio < previo:
            raise ValueError(
                "La línea de tiempo debe estar ordenada por tiempo; ordénala y reintenta"
            )
        previo = inicio
        resultado.append((inicio, clave))
    return resultado


def _ojos_cerrados(t, duracion):
    if t < 0 or t >= duracion:
        return False
    if t < INICIO_PARPADEO:
        return False
    k = math.floor((t - INICIO_PARPADEO) / PERIODO_PARPADEO)
    inicio = INICIO_PARPADEO + PERIODO_PARPADEO * k
    fin = inicio + DURACION_PARPADEO
    return fin <= duracion and inicio <= t < fin


def cuadro(personaje, escena, t):
    """Return the pose, mouth and eyes layers for scene time ``t`` (seconds)."""
    if not isinstance(personaje, dict):
        raise ValueError("El personaje debe ser un diccionario; carga personaje.json")
    if not isinstance(escena, dict):
        raise ValueError("La escena debe ser un diccionario; revisa la escena")
    for campo in CAMPOS_ESCENA:
        if campo not in escena:
            raise ValueError(f"La escena no indica {campo}")
    t = _numero(t, "El tiempo t")
    voz_inicio = _numero(escena["voz_inicio"], "voz_inicio")
    voz_duracion = _numero(escena["voz_duracion"], "voz_duracion")
    duracion = _numero(escena["duracion"], "duracion")
    if voz_duracion < 0:
        raise ValueError("voz_duracion no puede ser negativa; corrige la escena")
    if duracion < 0:
        raise ValueError("duracion no puede ser negativa; corrige la escena")
    nombre_pose = escena["pose"]
    if not isinstance(nombre_pose, str) or not nombre_pose or "\0" in nombre_pose:
        raise ValueError("La pose de la escena debe ser un texto no vacío; revisa la escena")

    bocas = personaje.get("bocas")
    if not isinstance(bocas, dict):
        raise ValueError("Las bocas del personaje deben ser un diccionario; corrige personaje.json")
    if "silencio" not in bocas:
        try:
            tiene_reposo = "reposo" in _pose_cruda(personaje, nombre_pose)
        except ValueError:
            tiene_reposo = False
        if not tiene_reposo:
            raise ValueError("Falta la boca silencio")
    if "ojos_cerrados" not in personaje:
        raise ValueError("Falta la imagen de ojos cerrados")

    cruda = _pose_cruda(personaje, nombre_pose)
    pose = _buscar_pose(cruda)
    escala = _escala(cruda)
    rotacion = _rotacion(cruda, "boca", "La rotación de la boca")
    escala_x = _escala_x(cruda, escala)
    ojos_rotacion = _rotacion(cruda, "ojos", "La rotación de los ojos")
    reposo = _reposo(cruda)
    parpadea = _parpadea(cruda)
    de_pose = _bocas_pose(cruda)
    ojos_pose = _ojos_pose(cruda)
    linea = _validar_linea(escena["bocas"], bocas)
    if reposo is not None:
        silencio = reposo
    elif SILENCIO in de_pose:
        silencio = de_pose[SILENCIO]
    else:
        silencio = _texto(bocas["silencio"], "La boca silencio")
    if ojos_pose is not None:
        cerrados = ojos_pose
    else:
        cerrados = _texto(personaje["ojos_cerrados"], "La imagen de ojos cerrados")

    local = t - voz_inicio
    boca = silencio
    if 0 <= local < voz_duracion:
        for inicio, clave in linea:
            if inicio <= local:
                if clave in de_pose:
                    boca = de_pose[clave]
                else:
                    boca = _texto(bocas[clave], f"La boca {clave}")
                if reposo is not None and clave in ("r", "silencio"):
                    boca = reposo
            else:
                break
    return {
        "pose": pose,
        "boca": boca,
        "escala": escala,
        "rotacion": rotacion,
        "escala_x": escala_x,
        "ojos_rotacion": ojos_rotacion,
        "ojos": (
            cerrados if parpadea and _ojos_cerrados(t, duracion) else None
        ),
    }
