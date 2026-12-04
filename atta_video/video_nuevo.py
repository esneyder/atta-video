"""`video nuevo`: create a neutral video folder with a sample script."""

import json
import os
import re
import shutil
import sys

from atta_video.ejemplo import PERSONAJES, listar_personajes

VIDEOS = "videos"
NAME_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
EJEMPLO = "atta-video video nuevo demo --personaje luna"

GUION = """# Guion de ejemplo

## Escena 1

Presentación: el personaje saluda y dice de qué trata el video.

## Escena 2

Desarrollo: el personaje explica la idea principal con un ejemplo sencillo.

## Escena 3

Cierre: el personaje resume lo dicho y se despide.
"""


def _escribir(ruta, texto):
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(texto)


def _err(texto):
    sys.stderr.write(texto + "\n")
    return 1


def _mostrar(texto):
    return texto if texto.isprintable() else repr(texto)


def video_nuevo(nombre, personaje):
    if NAME_RE.fullmatch(nombre) is None:
        return _err(
            f"Nombre de video no válido en el argumento nombre: {_mostrar(nombre)}."
            " Usa minúsculas, números, guiones o guiones bajos (máximo 64)."
            f" Ejemplo: {EJEMPLO}"
        )
    try:
        os.listdir(PERSONAJES)
    except OSError as exc:
        motivo = exc.strerror or str(exc)
        return _err(
            f"No se pudo leer la carpeta personajes/: {motivo}."
            " Crea un personaje con: atta-video personaje crear <nombre>"
        )
    disponibles = [carpeta for carpeta, _ in listar_personajes()]
    if personaje not in disponibles:
        if disponibles:
            lista = "Personajes disponibles: " + ", ".join(disponibles)
        else:
            lista = "No hay personajes disponibles."
        return _err(f"No existe el personaje {_mostrar(personaje)}. {lista}")

    destino = os.path.join(VIDEOS, nombre)
    mostrada = f"{VIDEOS}/{nombre}"
    paso = "crear la carpeta"
    creada = False
    try:
        os.makedirs(VIDEOS, exist_ok=True)
        try:
            os.mkdir(destino)
        except FileExistsError:
            return _err(
                f"Ya existe {mostrada}. Elige otro nombre o borra la carpeta."
            )
        creada = True
        paso = "escribir guion.md"
        _escribir(os.path.join(destino, "guion.md"), GUION)
        paso = "escribir config.json"
        config = json.dumps({"personaje": personaje}, ensure_ascii=False, indent=2)
        _escribir(os.path.join(destino, "config.json"), config + "\n")
    except OSError as exc:
        if creada:
            shutil.rmtree(destino, ignore_errors=True)
        motivo = exc.strerror or str(exc)
        return _err(
            f"No se pudo {paso}: {motivo}. No se creó {mostrada};"
            " revisa los permisos y vuelve a ejecutar."
        )
    sys.stdout.write(f"Video creado en {mostrada}\n")
    return 0
