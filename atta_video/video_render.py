"""`video render`: export the final mp4 of an assembled video.

Pipeline, stopping at the first stage that fails:

1. `hyperframes check`
2. `hyperframes snapshot`
3. `hyperframes render` to a temporary file inside `out/`; the resolution comes
   from the composition (`data-width`/`data-height`), never from CLI flags
4. `ffmpeg` in two passes: measure with `loudnorm` (`print_format=json`), then
   apply it with the measured values, AAC 48 kHz 192 kbps (video copied, not
   re-encoded) to a second temporary; `"reducir_ruido": true` in config.json
   puts a noise filter before `loudnorm` in both passes (off by default)
5. `ffprobe` verifies the size of the format (`formato` in `config.json`:
   1080x1920 vertical by default, 1920x1080 horizontal, 1080x1080 cuadrado)
   and reads the duration
6. `os.replace` moves the result to `out/<nombre><sufijo>.mp4` (`-horizontal`,
   `-cuadrado`, nothing for vertical)

Temporaries are always removed, and a previous mp4 is never touched on error.
The `hyperframes` subcommands and flags live in the constants below; they were
checked against HyperFrames 0.10.15 (`render` takes no size flags).
"""

import errno
import json
import math
import os
import shutil
import subprocess

from atta_video.doctor import INSTALAR_HYPERFRAMES
from atta_video.video_armar import (
    AUSENTE, FORMATOS, FormatoInvalido, validar_formato,
)
from atta_video.video_nuevo import _consejo, _corto, _err, _motivo, _mostrar
from atta_video.video_voz import INSTALAR, _isdir, _isfile

VERTICAL = FORMATOS["vertical"]
HYPERFRAMES_CHECK = ("hyperframes", "check")
HYPERFRAMES_SNAPSHOT = ("hyperframes", "snapshot")
HYPERFRAMES_RENDER = ("hyperframes", "render")
OPCION_SALIDA = "--output"
FILTRO_AUDIO = "loudnorm=I=-16:TP=-1.5:LRA=11"
FILTRO_MEDIR = FILTRO_AUDIO + ":print_format=json"
FILTRO_RUIDO = "afftdn=nr=20:nf=-35"
# ffmpeg prints `input_*`; the second pass takes them as `measured_*`.
MEDIDAS = (
    ("input_i", "measured_I"),
    ("input_tp", "measured_TP"),
    ("input_lra", "measured_LRA"),
    ("input_thresh", "measured_thresh"),
)
TIMEOUT_ETAPA = 1800
TIMEOUT_PROBE = 60
# How much of a failing tool's output reaches stderr.
MAX_LINEAS = 20
MAX_LINEA = 500
MOTIVOS = {
    errno.EPERM: "operación no permitida",
    errno.ENOENT: "no existe",
    errno.EACCES: "permiso denegado",
    errno.ENOSPC: "no queda espacio en el disco",
    errno.EROFS: "sistema de archivos de solo lectura",
}
HERRAMIENTAS = (
    ("hyperframes", INSTALAR_HYPERFRAMES),
    ("ffmpeg", INSTALAR["ffmpeg"]),
    ("ffprobe", INSTALAR["ffmpeg"]),
)


class Fallo(Exception):
    """A user-facing error message; the command exits with code 1."""


def _ejecutar(argv, nombre, timeout, salida=None, con_stderr=False):
    """Run a tool; return its stdout, or (stdout, stderr) with `con_stderr`."""
    try:
        res = subprocess.run(
            argv, capture_output=True, text=True, errors="replace", timeout=timeout
        )
    except subprocess.TimeoutExpired:
        raise Fallo(
            f"{nombre} no terminó en {timeout} s;"
            " revisa la instalación y vuelve a ejecutar"
        ) from None
    except OSError as exc:
        raise Fallo(
            f"no se pudo ejecutar {nombre}: {_motivo_es(exc)};"
            " revisa la instalación y vuelve a ejecutar"
        ) from None
    if res.returncode != 0 or (salida is not None and not _isfile(salida)):
        raise Fallo(
            f"{nombre} falló (código {res.returncode});"
            " revisa la instalación y vuelve a ejecutar"
            + _detalle((res.stdout or "") + "\n" + (res.stderr or ""))
        )
    if con_stderr:
        return res.stdout or "", res.stderr or ""
    return res.stdout or ""


def _leer_medicion(texto):
    """Map the last `{...}` block of loudnorm's stderr to the second-pass options."""
    malo = Fallo(
        "ffmpeg no devolvió la medición del volumen; comprueba que el audio"
        " del video no esté en silencio y vuelve a ejecutar"
    )
    fin = texto.rfind("}")
    inicio = texto.rfind("{", 0, fin)
    if fin < 0 or inicio < 0:
        raise malo
    try:
        datos = json.loads(texto[inicio : fin + 1])
        medidas = []
        for clave, opcion in MEDIDAS:
            valor = float(datos[clave])
            if not math.isfinite(valor):
                raise ValueError(clave)
            medidas.append(f"{opcion}={valor:g}")
    except (ValueError, KeyError, TypeError, RecursionError, AttributeError):
        raise malo from None
    return ":".join(medidas)


def _reducir_ruido(carpeta):
    """True only when config.json says `"reducir_ruido": true`.

    A missing or unreadable config.json means no noise reduction; any other
    value than true/false is an error.
    """
    try:
        with open(os.path.join(carpeta, "config.json"), encoding="utf-8") as f:
            config = json.load(f)
    except (OSError, ValueError, RecursionError):
        return False
    if not isinstance(config, dict) or "reducir_ruido" not in config:
        return False
    valor = config["reducir_ruido"]
    if not isinstance(valor, bool):
        raise Fallo("reducir_ruido de config.json debe ser true o false")
    return valor


def _detalle(texto):
    """The tool's own output, one indented line each, so the user sees why."""
    lineas = [linea for linea in texto.splitlines() if linea.strip()]
    if not lineas:
        return ""
    mostradas = [
        "  " + _corto(linea.rstrip(), MAX_LINEA) for linea in lineas[:MAX_LINEAS]
    ]
    if len(lineas) > MAX_LINEAS:
        mostradas.append(f"  … ({len(lineas) - MAX_LINEAS} líneas más)")
    return "\n" + "\n".join(mostradas)


def _motivo_es(exc):
    return MOTIVOS.get(exc.errno) or _motivo(exc)


def _formato(carpeta):
    """The format of `config.json`; `vertical` when it can't say otherwise.

    Render never validates the rest of the config: a missing or unreadable
    file, or one that is not a JSON object, is the vertical format. An invalid
    `formato` raises `Fallo`.
    """
    ruta = os.path.join(carpeta, "config.json")
    try:
        if not _isfile(ruta):
            return VERTICAL
        with open(ruta, encoding="utf-8") as f:
            config = json.load(f)
    except (OSError, ValueError, RecursionError):
        return VERTICAL
    if not isinstance(config, dict):
        return VERTICAL
    try:
        return FORMATOS[validar_formato(config.get("formato", AUSENTE))]
    except FormatoInvalido as exc:
        raise Fallo(str(exc)) from None


def _medir(ruta, fmt=VERTICAL):
    """Return the duration in seconds after checking the video has the size
    of the format."""
    argv = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height:format=duration",
        "-of", "json", ruta,
    ]
    texto = _ejecutar(argv, "ffprobe", TIMEOUT_PROBE)
    malo = Fallo(
        "ffprobe no devolvió datos válidos del video;"
        " revisa la instalación y vuelve a ejecutar"
    )
    try:
        datos = json.loads(texto)
        flujo = datos["streams"][0]
        ancho, alto = flujo["width"], flujo["height"]
        duracion = float(datos["format"]["duration"])
    except (ValueError, KeyError, IndexError, TypeError, RecursionError):
        raise malo from None
    if not math.isfinite(duracion) or duracion < 0:
        raise malo
    if (ancho, alto) != (fmt.ancho, fmt.alto):
        raise Fallo(
            f"El video exportado mide {_corto(str(ancho))}×{_corto(str(alto))}"
            f" y se esperaba {fmt.ancho}×{fmt.alto} por el formato"
            f" {fmt.nombre} de config.json; no se publicó el mp4. Ejecuta de"
            " nuevo atta-video video armar y luego atta-video video render"
        )
    return duracion


def _quitar(*rutas):
    for ruta in rutas:
        try:
            os.remove(ruta)
        except OSError:
            pass


def _exportar(carpeta, nombre, mostrada, fmt=VERTICAL, reducir=False):
    salida = os.path.join(carpeta, "out")
    try:
        os.makedirs(salida, exist_ok=True)
    except OSError as exc:
        raise Fallo(
            f"No se pudo crear {mostrada}/out: {_motivo_es(exc)};"
            f" {_consejo(exc)} y vuelve a ejecutar"
        ) from None
    pid = os.getpid()
    bruto = os.path.join(salida, f".{nombre}.{pid}.render.mp4")
    final = os.path.join(salida, f".{nombre}.{pid}.final.mp4")
    destino = os.path.join(salida, f"{nombre}{fmt.sufijo}.mp4")
    try:
        _ejecutar([*HYPERFRAMES_CHECK, carpeta], "hyperframes check", TIMEOUT_ETAPA)
        _ejecutar(
            [*HYPERFRAMES_SNAPSHOT, carpeta], "hyperframes snapshot", TIMEOUT_ETAPA
        )
        _ejecutar(
            [*HYPERFRAMES_RENDER, carpeta, OPCION_SALIDA, bruto],
            "hyperframes render", TIMEOUT_ETAPA, bruto,
        )
        previo = FILTRO_RUIDO + "," if reducir else ""
        _, informe = _ejecutar(
            [
                "ffmpeg", "-y", "-i", bruto, "-vn",
                "-af", previo + FILTRO_MEDIR, "-f", "null", "-",
            ],
            "ffmpeg", TIMEOUT_ETAPA, con_stderr=True,
        )
        medido = _leer_medicion(informe)
        _ejecutar(
            [
                "ffmpeg", "-y", "-i", bruto, "-c:v", "copy",
                "-c:a", "aac", "-ar", "48000", "-b:a", "192k",
                "-af", f"{previo}{FILTRO_AUDIO}:{medido}", final,
            ],
            "ffmpeg", TIMEOUT_ETAPA, final,
        )
        duracion = _medir(final, fmt)
        try:
            os.replace(final, destino)
        except OSError as exc:
            raise Fallo(
                f"No se pudo escribir {mostrada}/out/{_mostrar(nombre)}{fmt.sufijo}.mp4:"
                f" {_motivo_es(exc)}; {_consejo(exc)} y vuelve a ejecutar"
            ) from None
        return duracion
    finally:
        _quitar(bruto, final)


def video_render(carpeta):
    base = carpeta.rstrip("/") or carpeta
    mostrada = _mostrar(base)
    if not _isdir(carpeta):
        return _err(
            f"No existe la carpeta de video {_mostrar(carpeta)}. Créala con:"
            " atta-video video nuevo <nombre> --personaje <personaje>"
        )
    if not _isfile(os.path.join(carpeta, "index.html")):
        return _err(
            f"Falta armar el video. Ejecuta: atta-video video armar {mostrada}"
        )
    try:
        fmt = _formato(carpeta)
    except Fallo as exc:
        return _err(str(exc))
    faltan = [
        f"Falta {nombre}. Instálalo con: {instalar} y vuelve a ejecutar"
        for nombre, instalar in HERRAMIENTAS
        if shutil.which(nombre) is None
    ]
    if faltan:
        return _err("\n".join(faltan))
    nombre = os.path.basename(base)
    try:
        reducir = _reducir_ruido(carpeta)
        duracion = _exportar(carpeta, nombre, mostrada, fmt, reducir)
    except Fallo as exc:
        return _err(str(exc))
    ruta = "/".join([mostrada, "out", f"{_mostrar(nombre)}{fmt.sufijo}.mp4"])
    print(f"Video listo: {ruta} ({duracion:.1f} s)")
    return 0
