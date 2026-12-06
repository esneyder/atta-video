"""`atta-video doctor`: check the pipeline dependencies (read-only).

The output is a contract that install.sh parses: one line per dependency,
`✓ <name>` or `✗ <name>`, and after each `✗` a line `  Instalar: <command>`.
"""

import os
import re
import shutil
import subprocess
import sys
import unicodedata

from atta_video.video_bocas import buscar_rhubarb
from atta_video.video_voz import (
    CLAVE,
    INSTALAR,
    modelo_predeterminado,
    MODELO_ENV,
    TIMEOUT_VOCES,
    VOCES_LOCALES,
    VOZ_LOCAL_RE,
)

NODE_MINIMO = 22
TIMEOUT_NODE = 10
# Not node@22: that formula is keg-only and leaves node out of the PATH.
INSTALAR_NODE = "brew install node"
INSTALAR_FFMPEG = INSTALAR["ffmpeg"]
INSTALAR_WHISPER = INSTALAR["whisper-cli"]
# -f fails on HTTP errors and the .part file is renamed only after a complete
# download, so a failed one never leaves a model that doctor accepts.
INSTALAR_MODELO = (
    'mkdir -p "$HOME/.cache/atta-video" && curl -fL -o'
    ' "$HOME/.cache/atta-video/ggml-small.bin.part"'
    " https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin"
    ' && mv "$HOME/.cache/atta-video/ggml-small.bin.part"'
    ' "$HOME/.cache/atta-video/ggml-small.bin"'
)
# Official package (npm, github.com/heygen-com/hyperframes), pinned.
INSTALAR_HYPERFRAMES = "npm install -g hyperframes@0.10.11"
INSTALAR_VOZ = (
    "Ajustes del Sistema > Accesibilidad > Contenido hablado > Voz del sistema"
)
INSTALAR_CLAVE = f"export {CLAVE}=<tu clave>"
INSTALAR_RHUBARB = (
    "descarga la versión 1.14.0 desde"
    " https://github.com/DanielSWolf/rhubarb-lip-sync/releases y deja"
    " rhubarb en el PATH o define ATTA_RHUBARB"
)
NODE_RE = re.compile(r"v(\d+)\.")
AYUDA = (
    "Comprueba node >= 22, ffmpeg, whisper, HyperFrames, la voz local,"
    f" {CLAVE} y rhubarb, y muestra cómo instalar lo que falta. Sale con 0 si"
    f" están todas las obligatorias ({CLAVE} y rhubarb son opcionales) y con 1"
    " si falta alguna."
    " El modelo whisper small se busca en este archivo:"
    " ~/.cache/atta-video/ggml-small.bin"
    f" (o en {MODELO_ENV})."
)


def _run(argv, timeout=TIMEOUT_NODE):
    """Return the stdout of argv, or None when it fails or hangs."""
    try:
        res = subprocess.run(
            argv, capture_output=True, text=True, errors="replace",
            timeout=timeout, stdin=subprocess.DEVNULL,
        )
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    return res.stdout


def _salida(run, argv):
    try:
        out = run(argv)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return ""
    return out if isinstance(out, str) else ""


def _node(which, run):
    node = which("node")
    if node is None:
        return False
    m = NODE_RE.match(_salida(run, [node, "--version"]).strip())
    return bool(m) and int(m.group(1)) >= NODE_MINIMO


def _whisper(which, env, isfile):
    """Return one install command covering whatever is missing, or None.

    When both the binary and the model are missing, a single command installs
    both, so one install.sh pass leaves whisper green.
    """
    modelo = env.get(MODELO_ENV) or modelo_predeterminado()
    try:
        existe = bool(isfile(modelo))
    except (ValueError, OSError, TypeError):
        existe = False
    pasos = []
    if which("whisper-cli") is None:
        pasos.append(INSTALAR_WHISPER)
    if not existe:
        pasos.append(INSTALAR_MODELO)
    return " && ".join(pasos) or None


def _voz_local(which, run):
    say = which("say")
    if say is None:
        return False
    nombres = set()
    for linea in _salida(run, [say, "-v", "?"]).splitlines():
        m = VOZ_LOCAL_RE.match(linea)
        if m:
            nombres.add(unicodedata.normalize("NFC", m.group(1).strip()))
    return any(voz in nombres for voz in VOCES_LOCALES)


def comprobar(which=shutil.which, run=_run, env=None, isfile=os.path.isfile):
    """Return [(name, mandatory, install command or None when present)]."""
    env = os.environ if env is None else env
    return [
        ("node", True, None if _node(which, run) else INSTALAR_NODE),
        ("ffmpeg", True,
         None if which("ffmpeg") is not None else INSTALAR_FFMPEG),
        ("whisper", True, _whisper(which, env, isfile)),
        ("hyperframes", True,
         None if which("hyperframes") is not None else INSTALAR_HYPERFRAMES),
        ("voz local", True, None if _voz_local(which, run) else INSTALAR_VOZ),
        (CLAVE, False, None if env.get(CLAVE) else INSTALAR_CLAVE),
        ("rhubarb", False,
         None if buscar_rhubarb(which, env, isfile) else INSTALAR_RHUBARB),
    ]


def doctor(which=shutil.which, run=None, env=None, isfile=os.path.isfile):
    """Print the dependency report; return 0 when all mandatory ones exist."""
    if run is None:
        def run(argv):
            name = os.path.basename(argv[0])
            return _run(argv, TIMEOUT_VOCES if name == "say" else TIMEOUT_NODE)
    lineas = []
    faltan = 0
    for nombre, obligatorio, instalar in comprobar(which, run, env, isfile):
        if instalar is None:
            lineas.append(f"✓ {nombre}")
            continue
        lineas.append(f"✗ {nombre}")
        lineas.append(f"  Instalar: {instalar}")
        if obligatorio:
            faltan += 1
    if faltan:
        lineas.append(f"Faltan dependencias obligatorias: {faltan}.")
    else:
        lineas.append("Todo listo.")
    sys.stdout.write("".join(f"{linea}\n" for linea in lineas))
    return 1 if faltan else 0
