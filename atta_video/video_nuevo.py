"""`video nuevo`: create a neutral video folder with a sample script."""

import errno
import json
import os
import re
import shutil
import sys

from atta_video.ejemplo import PERSONAJES, listar_personajes

VIDEOS = "videos"
NAME_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
EJEMPLO = "atta-video video nuevo demo --personaje luna"
REGLA_NOMBRE = "Usa de 1 a 64 caracteres: minúsculas, números, - o _."
REGLA_PRIMERO = "El primer carácter debe ser una minúscula o un número."
# Longest user-supplied name echoed back, so error lines fit in 80 columns.
MAX_MOSTRADO = 20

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
    if texto == "":
        return '""'
    return texto if texto.isprintable() else repr(texto)


def _corto(texto, maximo=MAX_MOSTRADO):
    texto = _mostrar(texto)
    return texto if len(texto) <= maximo else texto[:maximo] + "…"


def _motivo(exc):
    return exc.strerror or str(exc)


def _consejo(exc):
    if exc.errno == errno.ENOSPC:
        return "revisa el espacio en disco"
    if exc.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
        return "revisa los permisos"
    return "revisa el espacio en disco o los permisos"


def video_nuevo(nombre, personaje):
    if NAME_RE.fullmatch(nombre) is None:
        return _err(
            f"Nombre de video no válido en el argumento nombre: {_corto(nombre)}.\n"
            f"{REGLA_NOMBRE}\n"
            f"{REGLA_PRIMERO}\n"
            f"Ejemplo: {EJEMPLO}"
        )
    try:
        os.listdir(PERSONAJES)
    except FileNotFoundError:
        return _err(
            "No existe la carpeta personajes/."
            " Crea un personaje con: atta-video personaje crear <nombre>"
        )
    except OSError as exc:
        return _err(
            f"No se pudo leer la carpeta personajes/: {_motivo(exc)}."
            " Revisa los permisos de personajes/ y vuelve a ejecutar."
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
    videos_creada = False
    try:
        try:
            os.mkdir(VIDEOS)
            videos_creada = True
        except FileExistsError:
            pass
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
        fallo = f"No se pudo {paso}: {_motivo(exc)}."
        if creada:
            try:
                shutil.rmtree(destino)
            except OSError as rollback:
                return _err(
                    f"{fallo} Quedó una carpeta incompleta en {mostrada}"
                    f" (no se pudo borrar: {_motivo(rollback)});"
                    " bórrala a mano y vuelve a ejecutar."
                )
        if videos_creada:
            try:
                os.rmdir(VIDEOS)
            except OSError:
                # Another process put something in videos/ meanwhile: keep it.
                pass
        return _err(
            f"{fallo} No se creó {mostrada}; {_consejo(exc)}"
            " y vuelve a ejecutar."
        )
    sys.stdout.write(f"Video creado en {mostrada}\n")
    return 0
