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


def _svg(label):
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">'
        f'<text x="4" y="32">{label}</text></svg>\n'
    )


def _files(nombre):
    """Return {relative path: text} for the example character."""
    files = {}
    poses = []
    for index, pose in enumerate(("frente", "perfil"), start=1):
        archivo = f"pose_{pose}.svg"
        files[archivo] = _svg(pose)
        poses.append(
            {
                "nombre": pose,
                "archivo": archivo,
                "boca": {"x": 32, "y": 48 + index},
                "ojos": {"x": 32, "y": 24 + index},
            }
        )
    bocas = {}
    for clave in BOCAS + (SILENCIO,):
        archivo = f"boca_{clave}.svg"
        files[archivo] = _svg(clave)
        bocas[clave] = archivo
    files["ojos_cerrados.svg"] = _svg("ojos cerrados")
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
