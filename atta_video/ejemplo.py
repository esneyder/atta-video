"""Example character generation and listing for `personaje crear/listar`."""

import json
import os
import re
import shutil

from atta_video.personaje import BOCAS, SILENCIO, validar_personaje

PERSONAJES = "personajes"
NAME_RE = re.compile(r"[\w-]+")


class YaExiste(Exception):
    pass


def nombre_valido(nombre):
    return NAME_RE.fullmatch(nombre) is not None


XMLNS = "http://www.w3.org/2000/svg"
BOCA_FRENTE = {"x": 32, "y": 44}
BOCA_PERFIL = {"x": 38, "y": 44}
OJOS_FRENTE = {"x": 24, "y": 24}
OJOS_PERFIL = {"x": 30, "y": 24}
# Reference face rectangles (x0, y0, x1, y1) of each pose.
CARA_FRENTE = (12, 12, 52, 56)
CARA_PERFIL = (16, 12, 48, 56)

_TRAZO = (
    'fill="none" stroke="#5a1f1f" stroke-width="1.5" stroke-linecap="round"'
)
_RELLENO = 'fill="#8b2c2c"'

# Mouth drawings on a 16x16 canvas, one distinct shape per key.
_BOCAS = {
    "r": f'<path d="M3 9 Q8 4 13 9" {_TRAZO}/>',
    "A": f'<ellipse cx="8" cy="8" rx="5" ry="6" {_RELLENO}/>',
    "E": f'<rect x="2" y="6" width="12" height="4" rx="2" {_RELLENO}/>',
    "I": f'<path d="M2 10 H14" {_TRAZO}/><path d="M4 6 H12" {_TRAZO}/>',
    "O": f'<circle cx="8" cy="8" r="4" {_RELLENO}/>',
    "U": f'<ellipse cx="8" cy="8" rx="2.5" ry="3" {_RELLENO}/>',
    "mbp": f'<path d="M2 7 Q8 12 14 7" {_TRAZO}/>',
    "FV": (
        f'<path d="M2 5 H14 V9 H2 Z" {_RELLENO}/>'
        '<path d="M4 9 H12 V11 H4 Z" fill="#fff"/>'
    ),
    "L": f'<path d="M2 4 H14 L8 12 Z" {_RELLENO}/>',
    "S": f'<path d="M2 9 L5 6 L8 9 L11 6 L14 9" {_TRAZO}/>',
}
_SILENCIO = f'<path d="M3 8 H13" {_TRAZO}/>'


def _svg(ancho, alto, cuerpo):
    return (
        f'<svg xmlns="{XMLNS}" width="{ancho}" height="{alto}"'
        f' viewBox="0 0 {ancho} {alto}">{cuerpo}</svg>\n'
    )


def _boca(clave):
    return _svg(16, 16, _SILENCIO if clave == SILENCIO else _BOCAS[clave])


def _pose(cara, ojos):
    x0, y0, x1, y1 = cara
    cuerpo = (
        f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}"'
        ' rx="10" fill="#f2c9a0" stroke="#7a4a2a"/>'
    )
    for dx in (4, 12):
        cx, cy = ojos["x"] + dx, ojos["y"] + 4
        cuerpo += (
            f'<circle cx="{cx}" cy="{cy}" r="3" fill="#fff" stroke="#222"/>'
            f'<circle cx="{cx}" cy="{cy}" r="1.5" fill="#222"/>'
        )
    return _svg(64, 64, cuerpo)


def _ojos_cerrados():
    return _svg(
        16,
        8,
        f'<path d="M1 2 Q4 7 7 2" {_TRAZO}/><path d="M9 2 Q12 7 15 2" {_TRAZO}/>',
    )


def _files(nombre):
    """Return {relative path: text} for the example character."""
    files = {}
    poses = []
    datos = (
        ("frente", CARA_FRENTE, BOCA_FRENTE, OJOS_FRENTE),
        ("perfil", CARA_PERFIL, BOCA_PERFIL, OJOS_PERFIL),
    )
    for pose, cara, boca, ojos in datos:
        archivo = f"pose_{pose}.svg"
        files[archivo] = _pose(cara, ojos)
        poses.append(
            {
                "nombre": pose,
                "archivo": archivo,
                "boca": dict(boca),
                "ojos": dict(ojos),
            }
        )
    bocas = {}
    for clave in BOCAS + (SILENCIO,):
        archivo = f"boca_{clave}.svg"
        files[archivo] = _boca(clave)
        bocas[clave] = archivo
    files["ojos_cerrados.svg"] = _ojos_cerrados()
    data = {
        "nombre": nombre,
        "poses": poses,
        "bocas": bocas,
        "ojos_cerrados": "ojos_cerrados.svg",
    }
    files["personaje.json"] = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    return files


def crear_personaje(nombre, base=PERSONAJES):
    """Create base/<nombre> with a valid example; return its path.

    Raises YaExiste if the path exists; on OSError removes what it created
    and re-raises.
    """
    destino = os.path.join(base, nombre)
    if os.path.lexists(destino):
        raise YaExiste(nombre)
    base_creada = not os.path.lexists(base)
    try:
        os.makedirs(base, exist_ok=True)
        os.mkdir(destino)
        for rel, text in _files(nombre).items():
            with open(os.path.join(destino, rel), "w", encoding="utf-8") as f:
                f.write(text)
    except OSError:
        if os.path.isdir(destino) and not os.path.islink(destino):
            shutil.rmtree(destino, ignore_errors=True)
        if base_creada and os.path.isdir(base):
            try:
                os.rmdir(base)
            except OSError:
                pass
        raise
    return destino


def listar_personajes(base=PERSONAJES):
    """Return [(carpeta, Resultado)] for each direct subfolder, sorted."""
    try:
        entries = sorted(os.listdir(base))
    except OSError:
        return []
    found = []
    for name in entries:
        ruta = os.path.join(base, name)
        if os.path.isdir(ruta):
            found.append((name, validar_personaje(ruta)))
    return found
