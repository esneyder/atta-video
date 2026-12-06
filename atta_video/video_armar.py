"""`video armar`: build `index.html` (a HyperFrames composition) for a video.

Joins three layers into `videos/<nombre>/index.html`:

- character: the pose of the character plus the mouth and closed-eyes images
  that `animacion.cuadro` returns at every mouth change and blink;
- subtitles: phrase chunks of up to 28 characters, with the spoken word in the
  accent colour (`color_acento` in `config.json`, `#RGB` or `#RRGGBB`,
  default `#FFD400`);
- background: `fondo` in `config.json` (`#RGB` or `#RRGGBB`, default `#1a1a1a`)
  paints the frame behind the character;
- subtitle text colour: optional `color_subtitulos` in `config.json`
  (`#RGB` or `#RRGGBB`, default white, with a halo that contrasts with it);
- music: `musica.*` of the video folder, lowered while the voice speaks.

The character body breathes, sways and bounces at the start of every
subtitle chunk, unless `"movimiento": false` is set in `config.json`.

Scenes play one after another; each lasts the end of its last word plus a
half-second tail. The output is deterministic and written atomically.
"""

import html
import json
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
from collections import namedtuple
from urllib.parse import quote

from atta_video.animacion import (
    DURACION_PARPADEO,
    INICIO_PARPADEO,
    PERIODO_PARPADEO,
    _pose_cruda,
    _reposo,
    cuadro,
)
from atta_video.ejemplo import PERSONAJES
from atta_video.hoja import _tamano
from atta_video.personaje import caja_valida
from atta_video.video_bocas import Invalida, _numero, _validar, descubrir
from atta_video.video_nuevo import _consejo, _corto, _err, _motivo, _mostrar
from atta_video.video_voz import (
    Fallo,
    _isdir,
    _isfile,
    _leer_config,
    _leer_escenas,
    _ruta,
)

LIMITE_TROZO = 28
CIERRES = ".?!:"
# Seconds: about one frame. Each word starts at least this after the previous
# one and is highlighted at least this long, when the scene has room for it.
MIN_SUBTITULO = 0.04
ACENTO_DEFECTO = "#FFD400"
FONDO_DEFECTO = "#1a1a1a"
ACENTO_RE = re.compile(r"#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})", re.ASCII)
COLA = 0.5
MAXIMO = 86400.0
# Voice volume and music volume outside the voice are separate knobs that
# happen to share a value; under the voice the music drops to VOLUMEN_BAJO.
VOLUMEN_VOZ = 1.0
VOLUMEN_ALTO = 1.0
VOLUMEN_BAJO = 0.15
ANCHO, ALTO = 1080, 1920
# Mouth x scales (escala * escala_x) below this keep significant digits.
ESCALA_X_DIMINUTA = 0.01
IMAGENES = "personaje"
PREFIJO = IMAGENES + "/"
DIGITOS_ESCENA = 6
APOYO = "_apoyo"
EXTENSIONES_APOYO = (".png", ".jpg", ".jpeg", ".svg")
# Subtitles of the vertical format: anchored to the bottom, up to two lines
# (chunks of at most LIMITE_TROZO characters wrap at most once).
SUBTITULO_ABAJO = 200
SUBTITULO_LETRA = 84
SUBTITULO_INTERLINEA = 1.2
SUBTITULO_LINEAS = 2
# Scene with a support image: the picture is drawn large from the top of the
# frame, centred; the character is scaled to fit between it and the subtitles.
PISTA_APOYO = 6
APOYO_ARRIBA = 60
APOYO_ALTO_MAX = 1056
APOYO_ANCHO_MAX = 972
SEPARACION = 40
# Output formats: size, mp4 suffix and layout limits. The vertical row keeps
# the constants above; `lado` puts the character in the left half and the
# support image in the right one, `siempre` places the character even in a
# scene without a support image (the vertical one fills the frame).
# `separacion_subtitulo` is the gap kept between the character and the
# subtitles; `holgura` sizes the character so its body movement (sway,
# breathing and bounce) stays inside its zone, `separacion` from the sides.
# `subtitulo_lineas` is the height of the subtitle band in lines and
# `trozo_max` the longest chunk allowed (None: no limit). A chunk of
# LIMITE_TROZO characters takes at most three lines in horizontal and square
# even with 1 em glyphs and one line lost to word wrapping; a longer one (a
# long correction or word) is rejected there instead of covering the
# character. The vertical format keeps its two lines and no limit.
Formato = namedtuple(
    "Formato",
    "nombre ancho alto sufijo subtitulo_abajo subtitulo_letra"
    " subtitulo_lineas trozo_max apoyo_arriba"
    " apoyo_alto_max apoyo_ancho_max separacion lado siempre"
    " separacion_subtitulo holgura derecha",
    defaults=(False,),
)
FORMATOS = {
    "vertical": Formato(
        nombre="vertical", ancho=ANCHO, alto=ALTO, sufijo="",
        subtitulo_abajo=SUBTITULO_ABAJO, subtitulo_letra=SUBTITULO_LETRA,
        subtitulo_lineas=SUBTITULO_LINEAS, trozo_max=None,
        apoyo_arriba=APOYO_ARRIBA, apoyo_alto_max=APOYO_ALTO_MAX,
        apoyo_ancho_max=APOYO_ANCHO_MAX, separacion=SEPARACION,
        lado=False, siempre=False, separacion_subtitulo=0, holgura=False,
    ),
    "horizontal": Formato(
        nombre="horizontal", ancho=1920, alto=1080, sufijo="-horizontal",
        subtitulo_abajo=40, subtitulo_letra=72,
        subtitulo_lineas=3, trozo_max=LIMITE_TROZO,
        apoyo_arriba=40, apoyo_alto_max=740, apoyo_ancho_max=880,
        separacion=40,
        lado=True, siempre=True, separacion_subtitulo=40, holgura=True,
    ),
    "cuadrado": Formato(
        nombre="cuadrado", ancho=1080, alto=1080, sufijo="-cuadrado",
        subtitulo_abajo=40, subtitulo_letra=64,
        subtitulo_lineas=3, trozo_max=LIMITE_TROZO,
        apoyo_arriba=30, apoyo_alto_max=360, apoyo_ancho_max=960,
        separacion=30,
        lado=False, siempre=True, separacion_subtitulo=30, holgura=True,
    ),
}
VERTICAL = FORMATOS["vertical"]
AUSENTE = object()
MENSAJE_LADO = (
    'lado_personaje de config.json debe ser "izquierda" o "derecha"'
)
MENSAJE_FORMATO = (
    'formato de config.json debe ser "vertical", "horizontal" o "cuadrado"'
)
# Body movement, a function of the time alone: the height grows RESPIRACION
# (a fraction) over RESPIRACION_PERIODO seconds, the body sways BALANCEO
# degrees each way over BALANCEO_PERIODO seconds, and every subtitle chunk
# starts a bounce of REBOTE pixels upwards that lasts REBOTE_DURACION seconds.
RESPIRACION = 0.015
RESPIRACION_PERIODO = 3.0
BALANCEO = 1.5
BALANCEO_PERIODO = 4.0
REBOTE = 12
REBOTE_DURACION = 0.25
# The movement is sampled this often (seconds) into CSS keyframes.
MOVIMIENTO_PASO = 1 / 30
# The breathing scale is written with five decimals: at three, the top of the
# frame would jump about 2 px every other frame instead of gliding.
ESCALA_FORMATO = ".5f"
PISTA_CUERPO = 7

# Gesture: poses that alternate inside one scene, every `cada` seconds.
GESTO_CADA = 0.5
GESTO_CADA_MIN = 0.1
GESTO_CADA_MAX = 2
GESTO_POSES_MIN = 2

# Mouth opening by voice volume: the height of the speech mouths follows the
# loudness of the scene, measured in fixed windows of the decoded voice.
VOLUMEN_MIN = 0.85
VOLUMEN_MAX = 1.15
VOLUMEN_VENTANA = 0.05
VOLUMEN_MUESTREO = 8000
VOLUMEN_PERCENTIL_BAJO = 0.10
VOLUMEN_PERCENTIL_ALTO = 0.90
VOLUMEN_TIMEOUT = 60
# A spread between the percentiles of at most this share of the loud one is
# codec noise on a steady voice, not a range to normalise.
VOLUMEN_RANGO_MIN = 0.1
BOCAS_FIJAS = ("mbp", "silencio", "r")


class _Error(Exception):
    """A user-facing problem; the message is already the final text."""


class FormatoInvalido(_Error):
    """The `formato` of config.json is not one of the three names."""


def validar_formato(valor=AUSENTE):
    """The format name for the `formato` value of config.json (or its absence).

    Absent means `vertical`; anything but the three exact strings raises
    FormatoInvalido with MENSAJE_FORMATO.
    """
    if valor is AUSENTE:
        return "vertical"
    if isinstance(valor, str) and valor in FORMATOS:
        return valor
    raise FormatoInvalido(MENSAJE_FORMATO)


def validar_lado(valor=AUSENTE):
    """The side of the character for the `lado_personaje` value of config.json.

    Absent means `izquierda`; anything but the two exact strings raises
    _Error with MENSAJE_LADO.
    """
    if valor is AUSENTE:
        return "izquierda"
    if isinstance(valor, str) and valor in ("izquierda", "derecha"):
        return valor
    raise _Error(MENSAJE_LADO)


def _subtitulo_arriba(fmt):
    return (
        fmt.alto - fmt.subtitulo_abajo
        - fmt.subtitulo_lineas * fmt.subtitulo_letra * SUBTITULO_INTERLINEA
    )


def _libre_abajo(fmt):
    """Bottom of the band the character may use, `separacion_subtitulo`
    above the subtitles."""
    return _subtitulo_arriba(fmt) - fmt.separacion_subtitulo


def _zona(fmt):
    """Width of the character zone: with the support image beside it, what
    is left of the frame after the image (`apoyo_ancho_max`, `separacion`
    from the right edge) and a `separacion` gap; half the frame (960 px) by
    default, less with a wider `apoyo_ancho`. The whole frame otherwise."""
    if fmt.lado:
        return fmt.ancho - fmt.apoyo_ancho_max - 2 * fmt.separacion
    return fmt.ancho


def _centro_x(fmt):
    """Centre x of the character zone: the left part in horizontal (the
    right part with `fmt.derecha`); its width shrinks with `apoyo_ancho`."""
    if fmt.lado and fmt.derecha:
        return fmt.ancho - _zona(fmt) // 2
    return _zona(fmt) // 2 if fmt.lado else fmt.ancho / 2


def _centro_apoyo(fmt):
    """Centre x of the support image: against the right margin in
    horizontal (against the left margin with `fmt.derecha`)."""
    if fmt.lado and fmt.derecha:
        return fmt.separacion + fmt.apoyo_ancho_max // 2
    if fmt.lado:
        return fmt.ancho - fmt.separacion - fmt.apoyo_ancho_max // 2
    return fmt.ancho // 2


def _n(valor):
    return format(round(float(valor), 3), ".3f")


def _giro(grados):
    """` rotate(..deg)` for a non-zero angle, else nothing (output unchanged)."""
    if grados == 0:
        return ""
    return f" rotate({format(grados, 'g')}deg)"


def _escala_boca(escala, escala_x, volumen=1.0):
    """Scale arguments: x is narrowed by `escala_x` before the rotation.

    `volumen` only changes y (the opening); with 1.0 the text is unchanged.

    `escala` already includes the fit of the pose in the frame, so the x
    scale can overflow even with a valid personaje.json: OverflowError then
    becomes the usual "personaje.json no sirve" error. An x scale below
    ESCALA_X_DIMINUTA keeps 3 significant digits instead of 3 decimals,
    which would round it to 0.000 (invisible mouth) or 0.001.
    """
    if escala_x == 1 and volumen == 1:
        return _n(escala)
    alto = _n(float(escala) * volumen)
    if escala_x == 1:
        return f"{_n(escala)}, {alto}"
    ancho = float(escala) * float(escala_x)
    if not math.isfinite(ancho):
        raise OverflowError("escala * escala_x no cabe en un float")
    if ancho < ESCALA_X_DIMINUTA:
        return f"{format(ancho, '.3g')}, {alto}"
    return f"{_n(ancho)}, {alto}"


def _e(texto):
    return html.escape(texto, quote=True)


def _acento(config):
    if "color_acento" not in config:
        return ACENTO_DEFECTO
    valor = config["color_acento"]
    if not isinstance(valor, str) or ACENTO_RE.fullmatch(valor) is None:
        raise _Error(
            'El "color_acento" de config.json no es válido. Usa un color'
            ' #RGB o #RRGGBB, por ejemplo "#FFD400", o quita la clave'
        )
    return valor


def _fondo(config):
    if "fondo" not in config:
        return FONDO_DEFECTO
    valor = config["fondo"]
    if not isinstance(valor, str) or ACENTO_RE.fullmatch(valor) is None:
        raise _Error(
            'El "fondo" de config.json no es válido. Usa un color'
            ' #RGB o #RRGGBB, por ejemplo "#1a1a1a", o quita la clave'
        )
    return valor


def _color_subtitulos(config):
    """The validated `color_subtitulos` of config.json, or None when absent."""
    if "color_subtitulos" not in config:
        return None
    valor = config["color_subtitulos"]
    if not isinstance(valor, str) or ACENTO_RE.fullmatch(valor) is None:
        raise _Error(
            'El "color_subtitulos" de config.json no es válido. Usa un color'
            ' #RGB o #RRGGBB, por ejemplo "#1a1a1a", o quita la clave'
        )
    return valor


APOYO_ANCHO_MAXIMO = 1200
MENSAJE_APOYO_ANCHO = (
    'apoyo_ancho de config.json debe ser un número entero entre {minimo} y'
    ' {maximo} (solo con "formato": "horizontal")'
)


def _con_apoyo_ancho(config, fmt):
    """`fmt` with the `apoyo_ancho` of config.json as its support width.

    Optional; only for a format with the image beside the character. The
    height cap stays: horizontal's already reaches the subtitle band. The
    cap on the width (APOYO_ANCHO_MAXIMO) leaves the character a zone of at
    least 640 px, and a 16:10 image stops growing at 1184 px (height cap).
    """
    if "apoyo_ancho" not in config:
        return fmt
    valor = config["apoyo_ancho"]
    if (
        not fmt.lado
        or isinstance(valor, bool)
        or not isinstance(valor, int)
        or not fmt.apoyo_ancho_max <= valor <= APOYO_ANCHO_MAXIMO
    ):
        raise _Error(MENSAJE_APOYO_ANCHO.format(
            minimo=FORMATOS["horizontal"].apoyo_ancho_max,
            maximo=APOYO_ANCHO_MAXIMO))
    return fmt._replace(apoyo_ancho_max=valor)


def _luminancia(color):
    """WCAG relative luminance (0 black .. 1 white) of #RGB or #RRGGBB."""
    hexa = color[1:]
    if len(hexa) == 3:
        hexa = "".join(c * 2 for c in hexa)
    canales = []
    for i in (0, 2, 4):
        c = int(hexa[i:i + 2], 16) / 255
        canales.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * canales[0] + 0.7152 * canales[1] + 0.0722 * canales[2]


def _movimiento_activo(config):
    """True unless config.json says `"movimiento": false`; only booleans."""
    if "movimiento" not in config:
        return True
    valor = config["movimiento"]
    if not isinstance(valor, bool):
        raise _Error(
            'El "movimiento" de config.json no es válido: usa true o false,'
            " o quita la clave"
        )
    return valor


def _apertura_activa(config):
    """True unless config.json says `"apertura_por_volumen": false`."""
    if "apertura_por_volumen" not in config:
        return True
    valor = config["apertura_por_volumen"]
    if not isinstance(valor, bool):
        raise _Error(
            'El "apertura_por_volumen" de config.json no es válido: usa true'
            " o false, o quita la clave"
        )
    return valor


def _percentil(ordenados, fraccion):
    """Linear interpolation between the closest ranks of a sorted list."""
    posicion = fraccion * (len(ordenados) - 1)
    abajo = int(posicion)
    arriba = min(abajo + 1, len(ordenados) - 1)
    return ordenados[abajo] + (ordenados[arriba] - ordenados[abajo]) * (
        posicion - abajo
    )


def _factores_de_volumen(ruta):
    """Opening factor of each VOLUMEN_VENTANA window of a voice file.

    The RMS of each window is normalised by scene: the quietest 10 % maps to
    VOLUMEN_MIN and the loudest 10 % to VOLUMEN_MAX, clamped outside them.
    None when the audio can't be measured (no ffmpeg, a failure, no samples)
    or has no range to normalise: the mouths then keep their scale.
    """
    try:
        res = subprocess.run(
            ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", ruta,
             "-f", "s16le", "-ac", "1", "-ar", str(VOLUMEN_MUESTREO), "-"],
            capture_output=True, stdin=subprocess.DEVNULL,
            timeout=VOLUMEN_TIMEOUT,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None
    tamano = int(VOLUMEN_VENTANA * VOLUMEN_MUESTREO)
    ventanas = len(res.stdout) // 2 // tamano
    if ventanas == 0:
        return None
    total = ventanas * tamano
    datos = struct.unpack(f"<{total}h", res.stdout[: total * 2])
    rms = [
        math.sqrt(sum(m * m for m in datos[i:i + tamano]) / tamano)
        for i in range(0, total, tamano)
    ]
    ordenados = sorted(rms)
    bajo = _percentil(ordenados, VOLUMEN_PERCENTIL_BAJO)
    alto = _percentil(ordenados, VOLUMEN_PERCENTIL_ALTO)
    if alto - bajo <= alto * VOLUMEN_RANGO_MIN:
        return None
    rango = VOLUMEN_MAX - VOLUMEN_MIN
    return [
        round(min(VOLUMEN_MAX, max(
            VOLUMEN_MIN, VOLUMEN_MIN + rango * (v - bajo) / (alto - bajo)
        )), 2)
        for v in rms
    ]


def _ventana_de_volumen(inicio, t):
    """Index of the VOLUMEN_VENTANA window visible at `t` in a scene at `inicio`.

    Window changes sit at `inicio + i * VOLUMEN_VENTANA` (see `_cambios`); the
    index is settled against those same sums so a change time never reads as
    the window before it.
    """
    i = int((t - inicio) / VOLUMEN_VENTANA)
    while inicio + (i + 1) * VOLUMEN_VENTANA <= t:
        i += 1
    while i > 0 and inicio + i * VOLUMEN_VENTANA > t:
        i -= 1
    return i


def _volumen_de_boca(personaje, pose, imagen, linea, factores, inicio, t, vd):
    """Opening factor of the mouth drawn at `t` in a scene that starts at `inicio`.

    1.0 for mbp, silencio, r, the pose's reposo and anything outside the voice
    or past the measured audio.
    """
    local = t - inicio
    if not factores or not 0 <= local < vd:
        return 1.0
    clave = None
    for desde, nombre in linea:
        if desde > local:
            break
        clave = nombre
    if clave is None or clave in BOCAS_FIJAS:
        return 1.0
    if imagen == _reposo(_pose_cruda(personaje, pose)):
        return 1.0
    i = _ventana_de_volumen(inicio, t)
    return factores[i] if i < len(factores) else 1.0


def _movimiento(t, inicios_de_trozo):
    """(scale, angle in degrees, y offset in px) of the body at `t` seconds.

    Pure: `t` and the chunk starts are seconds from the start of the video.
    The offset is negative (upwards); with overlapping bounces the highest
    one wins, so it never passes REBOTE.
    """
    escala = 1 + RESPIRACION * (1 - math.cos(2 * math.pi * t / RESPIRACION_PERIODO)) / 2
    angulo = BALANCEO * math.sin(2 * math.pi * t / BALANCEO_PERIODO)
    desplazamiento = 0.0
    for inicio in inicios_de_trozo:
        if inicio <= t < inicio + REBOTE_DURACION:
            salto = -REBOTE * math.sin(math.pi * (t - inicio) / REBOTE_DURACION)
            desplazamiento = min(desplazamiento, salto)
    return escala, angulo, desplazamiento


def _es_texto(valor):
    """True when `valor` is a str without NUL that encodes as UTF-8."""
    if not isinstance(valor, str) or "\x00" in valor:
        return False
    try:
        valor.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _correcciones(config):
    """The validated `correcciones` of config.json as [(key, value)].

    Keys keep their config.json order, so the first one wins when two keys
    match the same word. Empty keys are validated but never match a word.
    """
    if "correcciones" not in config:
        return []
    crudo = config["correcciones"]
    if not isinstance(crudo, dict):
        raise _Error(
            'El "correcciones" de config.json debe ser un objeto con la'
            " palabra mal escrita como clave y la corrección como texto;"
            " corrígelo o quita la clave"
        )
    for clave, valor in crudo.items():
        if not _es_texto(valor):
            raise _Error(
                "Cada corrección de config.json debe ser un texto:"
                f" {_corto(clave)}"
            )
    return [(clave, valor) for clave, valor in crudo.items() if clave]


def _corregir(escenas, reemplazos):
    """Apply the corrections to whole words, in a single pass, keeping times.

    Each key is its own regex group, so the value comes from the key that
    matched (also for case-folded letters such as «ſ»). Longer keys go
    first; the stable sort keeps config.json order between equal lengths.
    The recognised text stays in "reconocida", so a word corrected to ""
    keeps its time and the neighbouring words keep theirs.
    """
    if not reemplazos:
        return
    orden = sorted(reemplazos, key=lambda par: len(par[0]), reverse=True)
    patron = re.compile(
        r"(?<!\w)(?:"
        + "|".join(f"({re.escape(clave)})" for clave, _ in orden)
        + r")(?!\w)",
        re.IGNORECASE,
    )
    valores = [valor for _, valor in orden]
    for esc in escenas:
        esc["palabras"] = [
            dict(p, reconocida=p["palabra"],
                 palabra=_sustituir(patron, valores, p["palabra"]))
            for p in esc["palabras"]
        ]


def _sustituir(patron, valores, texto):
    """Replace each match; punctuation the value already carries at an edge
    is not written twice. Of the word's run of non-alphanumerics glued to an
    edge of the match, the longest part next to the match that the value
    already starts (left edge) or ends (right edge) with is dropped."""
    salida = []
    cursor = 0
    for m in patron.finditer(texto):
        valor = valores[m.lastindex - 1]
        ini, fin = m.start(), m.end()
        izq = ini
        while izq > cursor and not texto[izq - 1].isalnum():
            izq -= 1
        der = fin
        while der < len(texto) and not texto[der].isalnum():
            der += 1
        for corte in range(izq, ini):
            if valor.startswith(texto[corte:ini]):
                ini = corte
                break
        for corte in range(der, fin, -1):
            if valor.endswith(texto[fin:corte]):
                fin = corte
                break
        salida.append(texto[cursor:ini])
        salida.append(valor)
        cursor = fin
    salida.append(texto[cursor:])
    return "".join(salida)


def _leer_json(ruta):
    with open(ruta, "rb") as f:
        return json.loads(f.read().decode("utf-8"))


def _palabras(ruta, mostrada, comando):
    mensaje = (
        f"{mostrada} no tiene tiempos por palabra válidos:"
        f" ejecuta atta-video video {comando}"
    )
    try:
        palabras = _validar(_leer_json(ruta))
    except (OSError, ValueError, RecursionError, Invalida):
        raise _Error(mensaje) from None
    if palabras is None or any(p["fin"] > MAXIMO for p in palabras):
        raise _Error(mensaje)
    return palabras


def _linea(ruta, mostrada, comando):
    mensaje = (
        f"{mostrada} no es una línea de bocas válida:"
        f" ejecuta atta-video video {comando}"
    )
    try:
        data = _leer_json(ruta)
        if not isinstance(data, dict) or not isinstance(data.get("bocas"), list):
            raise Invalida()
        salida = []
        previo = None
        for entrada in data["bocas"]:
            if not isinstance(entrada, list) or len(entrada) != 2:
                raise Invalida()
            t = _numero(entrada[0])
            boca = entrada[1]
            if not isinstance(boca, str) or not boca or "\0" in boca:
                raise Invalida()
            if previo is not None and t < previo:
                raise Invalida()
            previo = t
            salida.append([t, boca])
    except (OSError, ValueError, RecursionError, Invalida):
        raise _Error(mensaje) from None
    return salida


def _personaje(nombre):
    ruta = os.path.join(PERSONAJES, nombre, "personaje.json")
    mostrada = _ruta(PERSONAJES, nombre, "personaje.json")
    try:
        data = _leer_json(ruta)
    except (OSError, ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        raise _Error(
            f"{mostrada} no es un personaje válido: corrígelo o valídalo con"
            f" atta-video personaje validar {_ruta(PERSONAJES, nombre)}"
        )
    poses = data.get("poses")
    if (
        not isinstance(poses, list)
        or not poses
        or not isinstance(poses[0], dict)
        or not isinstance(poses[0].get("nombre"), str)
    ):
        raise _Error(
            f"{mostrada} no tiene poses válidas: añade al menos una pose con"
            " nombre"
        )
    return data, poses[0]["nombre"]


def _dentro(raiz, ruta):
    raiz = os.path.realpath(raiz)
    return os.path.realpath(ruta).startswith(raiz + os.sep)


def _imagen_apoyo(numero, ruta, carpeta, base):
    """Validate the support image of a scene; return (copy key, source path)."""
    video = _mostrar(base)
    mostrada = _corto(ruta)
    raiz = os.path.realpath(carpeta)
    origen = os.path.join(carpeta, ruta)
    try:
        real = os.path.realpath(origen)
    except (ValueError, OSError):
        real = None
    if (
        os.path.isabs(ruta)
        or ".." in ruta.replace("\\", "/").split("/")
        or real is None
        or not real.startswith(raiz + os.sep)
        or real.startswith(os.path.join(raiz, IMAGENES) + os.sep)
    ):
        raise _Error(
            f"La imagen de la escena {numero} ({mostrada}) debe estar dentro"
            f" de {video}: usa una ruta relativa a esa carpeta"
        )
    if not _isfile(origen):
        raise _Error(
            f"La imagen de la escena {numero} ({mostrada}) no existe en"
            f" {video}"
        )
    extension = os.path.splitext(ruta)[1].lower()
    if extension not in EXTENSIONES_APOYO:
        raise _Error(
            f"La imagen de la escena {numero} debe ser PNG, JPG o SVG"
        )
    return f"{APOYO}/escena-{numero}{extension}", origen


def _gesto(numero, entrada):
    """Validate the `gesto` and `cada` of one scene: (pose names, seconds)."""
    lista = entrada["gesto"]
    if not isinstance(lista, list) or not all(
        isinstance(p, str) and p and "\0" not in p for p in lista
    ):
        raise _Error(
            f"El gesto de la escena {numero} debe ser una lista de nombres de"
            " pose; corrígelo en config.json"
        )
    if len(lista) < GESTO_POSES_MIN:
        raise _Error(
            f"El gesto de la escena {numero} necesita al menos"
            f" {GESTO_POSES_MIN} poses"
        )
    cada = entrada.get("cada", GESTO_CADA)
    # NaN fails both comparisons and an infinity fails one of them; comparing
    # (instead of converting) also copes with integers of any size.
    if (
        isinstance(cada, bool)
        or not isinstance(cada, (int, float))
        or not GESTO_CADA_MIN <= cada <= GESTO_CADA_MAX
    ):
        raise _Error(
            f'"cada" del gesto de la escena {numero} debe estar entre'
            " 0,1 y 2 segundos"
        )
    return lista, cada


def _poses_por_escena(carpeta, base, config, nombre, personaje):
    """Validate `escenas` of config.json.

    Return ({scene: pose name}, {scene: (copy key, source path)},
    {scene: (pose names, seconds per pose)}).
    """
    if "escenas" not in config:
        return {}, {}, {}
    crudo = config["escenas"]
    if not isinstance(crudo, dict):
        raise _Error(
            'El "escenas" de config.json debe ser un objeto con el número de'
            " escena como clave; corrígelo o quita la clave"
        )
    if not crudo:
        return {}, {}, {}
    mapa = {}
    for clave, entrada in crudo.items():
        # The length cap keeps int() below Python's digit limit.
        if (
            len(clave) > DIGITOS_ESCENA
            or re.fullmatch(r"[1-9][0-9]*", clave) is None
        ):
            raise _Error(
                f"La clave de escenas {_corto(clave)} no es un número de"
                ' escena; usa "1", "2", …'
            )
        mapa[int(clave)] = entrada
    poses = {}
    imagenes = {}
    gestos = {}
    for numero in sorted(mapa):
        entrada = mapa[numero]
        if not isinstance(entrada, dict) or not (
            "pose" in entrada or "imagen" in entrada or "gesto" in entrada
        ):
            raise _Error(
                f"La escena {numero} de config.json debe ser un objeto con"
                ' "pose"; corrígelo'
            )
        if "gesto" in entrada:
            if "pose" in entrada:
                raise _Error(
                    f'La escena {numero} tiene "pose" y "gesto": usa solo uno'
                )
            gestos[numero] = _gesto(numero, entrada)
        if "imagen" in entrada:
            ruta = entrada["imagen"]
            if not isinstance(ruta, str) or not ruta or "\0" in ruta:
                raise _Error(
                    f"La imagen de la escena {numero} debe ser un texto no"
                    " vacío; corrígela en config.json"
                )
            imagenes[numero] = ruta
        if "pose" in entrada:
            pose = entrada["pose"]
            if not isinstance(pose, str) or not pose or "\0" in pose:
                raise _Error(
                    f"La pose de la escena {numero} debe ser un texto no"
                    " vacío; corrígelo en config.json"
                )
            poses[numero] = pose
    total = len(_leer_escenas(carpeta))
    for numero in sorted(set(poses) | set(imagenes) | set(gestos)):
        if numero > total:
            raise _Error(
                f"config.json menciona la escena {numero}, pero guion.md"
                f" tiene {total} escenas"
            )
    nombres = [
        p["nombre"]
        for p in personaje["poses"]
        if isinstance(p, dict) and isinstance(p.get("nombre"), str)
    ]
    apoyos = {}
    for numero in sorted(set(poses) | set(imagenes) | set(gestos)):
        if numero in imagenes:
            apoyos[numero] = _imagen_apoyo(
                numero, imagenes[numero], carpeta, base
            )
        if numero in poses and poses[numero] not in nombres:
            lista = ", ".join(_mostrar(n) for n in nombres)
            raise _Error(
                f"La escena {numero} pide la pose {_mostrar(poses[numero])},"
                f" que no existe en el personaje {nombre}. Poses: {lista}"
            )
        for pose in gestos.get(numero, ((), None))[0]:
            if pose not in nombres:
                lista = ", ".join(_mostrar(n) for n in nombres)
                raise _Error(
                    f"El gesto de la escena {numero} usa la pose"
                    f" {_corto(pose)}, que no existe en el personaje"
                    f" {nombre}. Poses: {lista}"
                )
    return poses, apoyos, gestos


def _imagen(nombre, ruta, usadas):
    """Validate an image of the character and record it for the copy.

    HyperFrames rejects assets above the project root, so every image the
    video uses is copied to `<video>/personaje/<ruta>` and referenced there.
    """
    carpeta = os.path.join(PERSONAJES, nombre)
    origen = os.path.join(carpeta, ruta) if isinstance(ruta, str) else ""
    if (
        not isinstance(ruta, str)
        or not ruta
        or "\0" in ruta
        or os.path.isabs(ruta)
        or ".." in ruta.replace("\\", "/").split("/")
        or not _isfile(origen)
        or not _dentro(carpeta, origen)
    ):
        raise _Error(
            f"No se encuentra la imagen {_mostrar(str(ruta))} del personaje"
            f" {nombre}: revisa personajes/{nombre}/personaje.json"
        )
    usadas[ruta] = origen
    return PREFIJO + ruta


def _pose_visible(gesto, inicio, cada, t):
    """The pose of a gesture visible at `t`: gesto[floor((t - inicio) / cada)].

    Pose changes sit at `inicio + k * cada`; the index is settled against
    those same sums so a change time never reads as the step before it.
    """
    k = int((t - inicio) / cada)
    while inicio + (k + 1) * cada <= t:
        k += 1
    while k > 0 and inicio + k * cada > t:
        k -= 1
    return gesto[k % len(gesto)]


def _cambios(inicio, vd, linea, cada=None, factores=None):
    """Instants of a scene where the mouth, the eyes or the pose may change.

    With `cada` (a gesture) the pose changes at `inicio + k * cada`. With
    `factores` (the volume windows) every window whose factor differs from
    the previous one is an instant too.
    """
    fin = inicio + vd
    tiempos = {inicio}
    k = 1
    while cada is not None and inicio + k * cada < fin:
        tiempos.add(inicio + k * cada)
        k += 1
    for t, _ in linea:
        if inicio <= inicio + t < fin:
            tiempos.add(inicio + t)
    k = 0
    while INICIO_PARPADEO + PERIODO_PARPADEO * k < vd:
        a = INICIO_PARPADEO + PERIODO_PARPADEO * k
        for t in (a, a + DURACION_PARPADEO):
            if inicio <= t < fin:
                tiempos.add(t)
        k += 1
    for i in range(1, len(factores or ())):
        t = inicio + i * VOLUMEN_VENTANA
        if factores[i] != factores[i - 1] and t < fin:
            tiempos.add(t)
    return sorted(tiempos)


def _tramos(valores, fin):
    """[(inicio, fin, valor)] merging equal consecutive values."""
    salida = []
    for i, (t, v) in enumerate(valores):
        siguiente = valores[i + 1][0] if i + 1 < len(valores) else fin
        if salida and salida[-1][2] == v and salida[-1][1] == t:
            salida[-1] = (salida[-1][0], siguiente, v)
        else:
            salida.append((t, siguiente, v))
    return salida


def _encaje(nombre, archivo, tamanos, fmt=VERTICAL):
    """(scale, dx, dy) that `object-fit: contain` applies to a pose image.

    Anchors in personaje.json are pixels of the pose image; the frame draws
    the pose scaled and centred, so anchors must follow the same mapping.
    None when the pose's natural size can't be read: anchors stay as given.
    """
    tamano = _tamano(os.path.join(PERSONAJES, nombre), archivo, tamanos)
    if not tamano:
        return None
    ancho, alto = tamano
    factor = min(fmt.ancho / ancho, fmt.alto / alto)
    return (
        factor, (fmt.ancho - ancho * factor) / 2,
        (fmt.alto - alto * factor) / 2,
    )


def _al_cuadro(encaje, x, y):
    if encaje is None:
        return x, y, 1.0
    factor, dx, dy = encaje
    return dx + x * factor, dy + y * factor, factor


def _apoyo(origen, fmt=VERTICAL):
    """(style, height) of the support image of a scene.

    The picture is as large as the limits allow, whole and undistorted,
    centred (in the right half for the horizontal format), from the format's
    `apoyo_arriba`. An unreadable size (JPG, bare SVG) gets the
    maximum box and `object-fit: contain` does the fitting.
    """
    tamano = _tamano(os.path.dirname(origen), os.path.basename(origen), {})
    if tamano:
        ancho, alto = tamano
        factor = min(fmt.apoyo_ancho_max / ancho, fmt.apoyo_alto_max / alto)
        ancho, alto = ancho * factor, alto * factor
        izquierda = _n((2 * _centro_apoyo(fmt) - ancho) / 2)
        medidas = f"width:{_n(ancho)}px;height:{_n(alto)}px"
        arriba = _n(fmt.apoyo_arriba)
    else:
        ancho, alto = fmt.apoyo_ancho_max, fmt.apoyo_alto_max
        izquierda = (2 * _centro_apoyo(fmt) - ancho) // 2
        medidas = f"width:{ancho}px;height:{alto}px"
        arriba = fmt.apoyo_arriba
    estilo = (
        f"position:absolute;left:{izquierda}px;top:{arriba}px;{medidas};"
        "object-fit:contain"
    )
    return estilo, alto


def _caja_de(personaje, nombre_pose):
    """The `caja` of the first pose called `nombre_pose`, or None."""
    for pose in personaje["poses"]:
        if isinstance(pose, dict) and pose.get("nombre") == nombre_pose:
            caja = pose.get("caja")
            if "caja" in pose and not caja_valida(caja):
                raise _Error(
                    f"La caja de la pose {_corto(nombre_pose)} de"
                    " personaje.json no es válida: ejecuta atta-video"
                    " personaje validar"
                )
            return caja
    return None


def _colocar(region, libre, fmt=VERTICAL):
    """(scale, cx, cy, yc): `region` = (cx, cy, width, height) in pose pixels.

    The region is scaled to fit the free band `libre` = (top, bottom), at
    the width of the character zone, and its centre lands on the middle of
    that band. With `fmt.holgura` the region is sized so the body movement
    keeps it inside the band and `fmt.separacion` from the zone sides.
    """
    cx, cy, ancho, alto = region
    arriba, abajo = libre
    zona = float(_zona(fmt))
    if not fmt.holgura:
        factor = min(zona / ancho, (abajo - arriba) / alto)
        return factor, cx, cy, (arriba + abajo) / 2
    return _colocar_con_holgura(cx, cy, ancho, alto, arriba, abajo,
                                zona, fmt.separacion)


def _colocar_con_holgura(cx, cy, ancho, alto, arriba, abajo, zona, margen):
    """`_colocar` for a body that moves around the bottom centre of its region.

    At the extremes (sway ±BALANCEO, scale 1 + RESPIRACION, bounce REBOTE)
    a region of `ancho` x `alto` scaled by `factor` reaches
    escala * factor * (ancho/2 cos a + alto sin a) to each side, its bottom
    corners dip escala * factor * ancho/2 sin a and its top rises
    escala * factor * (alto cos a + ancho/2 sin a) + REBOTE. The factor is the
    largest that keeps that envelope inside the zone and the band, and the
    envelope is centred vertically in the band.
    """
    a = math.radians(BALANCEO)
    escala = 1 + RESPIRACION
    lado = escala * (ancho / 2 * math.cos(a) + alto * math.sin(a))
    hondo = escala * ancho / 2 * math.sin(a)
    alzado = escala * (alto * math.cos(a) + ancho / 2 * math.sin(a))
    factor = min(
        (zona / 2 - margen) / lado,
        (abajo - arriba - REBOTE) / (alzado + hondo),
    )
    sobra = abajo - arriba - REBOTE - factor * (alzado + hondo)
    base = abajo - factor * hondo - sobra / 2
    return factor, cx, cy, base - factor * alto / 2


def _cuadros_de_movimiento(numero, inicio, vd, inicios):
    """The `@keyframes` of one scene's body, sampled from `_movimiento`.

    Besides the regular samples, the start and end of every bounce get one,
    so the linear interpolation keeps their exact times.
    """
    tiempos = {0.0, vd}
    for k in range(1, int(vd / MOVIMIENTO_PASO) + 1):
        tiempos.add(k * MOVIMIENTO_PASO)
    for ini in inicios:
        for t in (ini, ini + REBOTE_DURACION):
            if inicio < t < inicio + vd:
                tiempos.add(t - inicio)
    cuadros = {}
    for rel in sorted(tiempos):
        escala, angulo, salto = _movimiento(inicio + rel, inicios)
        porcentaje = format(round(100 * rel / vd, 4), ".4f")
        cuadros[porcentaje] = (
            f"      {porcentaje}% {{ transform: translateY({_n(salto)}px)"
            f" rotate({_n(angulo)}deg) scale({format(escala, ESCALA_FORMATO)}) }}"
        )
    return (
        f"    @keyframes cuerpo-{numero} {{\n"
        + "\n".join(cuadros.values())
        + "\n    }"
    )


def _zona_de_pose(encaje, caja, reducida, fmt=VERTICAL):
    """(centre x, bottom y) of the pose zone in the frame.

    `caja` is the pose box (or None for the whole image); `reducida` is the
    (factor, yc, region height) of a scene with a support image, whose zone
    `_colocar` already placed. A pose of unreadable size is the whole frame.
    """
    if reducida is not None:
        factor, yc, alto = reducida
        return _centro_x(fmt), yc + alto * factor / 2
    if encaje is None:
        # No readable size: the pose fills the frame, so its `caja` (already
        # validated by the caller) cannot be placed and the frame is the zone.
        return _centro_x(fmt), fmt.alto
    if caja is None:
        return _centro_x(fmt), fmt.alto - encaje[2]
    x, y, _ = _al_cuadro(encaje, caja["x"] + caja["ancho"] / 2, caja["y"] + caja["alto"])
    return x, y


def _colocacion_de_pose(nombre, personaje, pose_img, nombre_pose, tamanos,
                        alto_apoyo, fmt=VERTICAL):
    """(region, placement) of a pose beside a support image.

    The region is the `caja` of the pose (the whole image without one);
    `_colocar` scales it into the band under the image. Without a readable
    size the pose is taken as the full frame.
    """
    tam = _tamano(os.path.join(PERSONAJES, nombre),
                  pose_img["archivo"], tamanos) or (fmt.ancho, fmt.alto)
    caja = _caja_de(personaje, nombre_pose)
    if caja is None:
        region = (tam[0] / 2, tam[1] / 2, tam[0], tam[1])
    else:
        region = (
            caja["x"] + caja["ancho"] / 2,
            caja["y"] + caja["alto"] / 2,
            caja["ancho"], caja["alto"],
        )
    if alto_apoyo is None or fmt.lado:
        arriba = fmt.apoyo_arriba
    else:
        arriba = fmt.apoyo_arriba + alto_apoyo + fmt.separacion
    libre = (arriba, _libre_abajo(fmt))
    return tam, caja, region, _colocar(region, libre, fmt)


def _capa_personaje(nombre, personaje, pose, escenas, usadas, mapa, apoyos,
                    gestos=None, estilos=None, volumenes=None, fmt=VERTICAL):
    """The character layer. With a list in `estilos` the body moves.

    `volumenes` maps a scene number to its opening factors; without it every
    mouth keeps its scale.

    The pose, mouths and eyes of every scene go inside one `cuerpo` element
    that carries the movement, and its `@keyframes` are appended to `estilos`.
    A scene with a gesture shows one pose clip per stretch of the same pose;
    mouths and eyes follow the pose visible at each instant.
    """
    lineas = []
    tamanos = {}
    gestos = gestos or {}
    inicios = _inicios_de_trozos(escenas) if estilos is not None else []
    for numero, esc in enumerate(escenas):
        inicio, vd = esc["inicio"], esc["vd"]
        fin = inicio + vd
        gesto, cada = gestos.get(int(esc["n"]), (None, None))
        fija = mapa.get(int(esc["n"]), pose)
        datos = {
            "pose": fija,
            "voz_inicio": inicio,
            "voz_duracion": vd,
            "duracion": vd,
            "bocas": esc["linea"],
        }
        visibles, bocas, ojos = [], [], []
        imagenes = {}
        factores = (volumenes or {}).get(int(esc["n"]))
        for t in _cambios(inicio, vd, esc["linea"], cada, factores):
            if gesto:
                datos["pose"] = _pose_visible(gesto, inicio, cada, t)
            visible = datos["pose"]
            c = cuadro(personaje, datos, t)
            imagenes.setdefault(visible, c["pose"])
            colocacion = c["pose"]["boca"]
            escala = c["escala"]
            visibles.append((t, visible))
            bocas.append((t, (
                visible, c["boca"], colocacion["x"], colocacion["y"], escala,
                c["rotacion"], c["escala_x"],
                _volumen_de_boca(
                    personaje, visible, c["boca"], esc["linea"], factores,
                    inicio, t, vd,
                ),
            )))
            ojos.append((t, (
                visible, c["ojos"], c["pose"]["ojos"]["x"],
                c["pose"]["ojos"]["y"], c["ojos_rotacion"],
            )))
        # Every pose of the gesture is checked, even one the scene is too
        # short to show.
        for extra in gesto or ():
            if extra not in imagenes:
                datos["pose"] = extra
                imagenes[extra] = cuadro(personaje, datos, inicio)["pose"]
        primera = gesto[0] if gesto else fija
        con_apoyo = int(esc["n"]) in apoyos
        reducido = con_apoyo or fmt.siempre
        encajes = {
            n: _encaje(nombre, img["archivo"], tamanos, fmt)
            for n, img in imagenes.items()
        }
        cajas = {}
        colocaciones = {}
        if reducido:
            alto_apoyo = None
            if con_apoyo:
                clave, origen = apoyos[int(esc["n"])]
                estilo_apoyo, alto_apoyo = _apoyo(origen, fmt)
                lineas.append(
                    _etiqueta_img(
                        f'class="apoyo" src="{_e(PREFIJO + clave)}" alt=""'
                        f' style="{estilo_apoyo}"',
                        inicio, fin, PISTA_APOYO,
                    )
                )
            for n, img in imagenes.items():
                colocaciones[n] = _colocacion_de_pose(
                    nombre, personaje, img, n, tamanos, alto_apoyo, fmt
                )
                cajas[n] = colocaciones[n][1]
        elif estilos is not None:
            for n in imagenes:
                cajas[n] = _caja_de(personaje, n)
        if estilos is not None:
            reducida = None
            if reducido:
                factor_p, _, _, yc = colocaciones[primera][3]
                reducida = (factor_p, yc, colocaciones[primera][2][3])
            x, y = _zona_de_pose(
                encajes[primera], cajas.get(primera), reducida, fmt
            )
            estilos.append(_cuadros_de_movimiento(numero, inicio, vd, inicios))
            lineas.append(
                f'    <div id="{{id}}" class="clip cuerpo"'
                f' style="transform-origin:{_n(x)}px {_n(y)}px;'
                f'animation:cuerpo-{numero} {_n(vd)}s linear 1 both"'
                f' data-start="{_n(inicio)}" data-duration="{_n(vd)}"'
                f' data-track-index="{PISTA_CUERPO}">'
            )
        for ini, fn, visible in _tramos(visibles, fin):
            pose_src = _imagen(nombre, imagenes[visible]["archivo"], usadas)
            atributos = f'class="pose" src="{_e(pose_src)}" alt=""'
            if reducido:
                tam, _, _, (factor_p, cx, cy, yc) = colocaciones[visible]
                atributos += (
                    f' style="left:{_n(_centro_x(fmt) - cx * factor_p)}px;'
                    f"top:{_n(yc - cy * factor_p)}px;"
                    f"width:{_n(tam[0] * factor_p)}px;"
                    f'height:{_n(tam[1] * factor_p)}px;object-fit:contain"'
                )
            lineas.append(_etiqueta_img(atributos, ini, fn, 0))
        for ini, fn, (visible, boca, x, y, escala, rotacion,
                      escala_x, volumen) in _tramos(bocas, fin):
            src = _imagen(nombre, boca, usadas)
            encaje = encajes[visible]
            if reducido:
                factor_p, cx, cy, yc = colocaciones[visible][3]
                x = _centro_x(fmt) + (x - cx) * factor_p
                y = yc + (y - cy) * factor_p
                factor = factor_p
            else:
                x, y, factor = _al_cuadro(encaje, x, y)
            estilo = (
                f"left:{_n(x)}px;top:{_n(y)}px;"
                f"transform:translate(-50%,-50%){_giro(rotacion)}"
                f" scale({_escala_boca(escala * factor, escala_x, volumen)})"
            )
            lineas.append(
                _etiqueta_img(
                    f'class="boca" src="{_e(src)}" alt="" style="{estilo}"',
                    ini, fn, 1,
                )
            )
        for ini, fn, (visible, cerrados, x, y, rotacion) in _tramos(ojos, fin):
            if cerrados is None:
                continue
            src = _imagen(nombre, cerrados, usadas)
            encaje = encajes[visible]
            if reducido:
                factor_p, cx, cy, yc = colocaciones[visible][3]
                x = _centro_x(fmt) + (x - cx) * factor_p
                y = yc + (y - cy) * factor_p
                factor = factor_p
            else:
                x, y, factor = _al_cuadro(encaje, x, y)
            estilo = (
                f"left:{_n(x)}px;top:{_n(y)}px;"
                f"transform:translate(-50%,-50%){_giro(rotacion)}"
            )
            if encaje is not None or reducido:
                estilo += f" scale({_n(factor)})"
            lineas.append(
                _etiqueta_img(
                    f'class="ojos" src="{_e(src)}" alt="" style="{estilo}"',
                    ini, fn, 2,
                )
            )
        if estilos is not None:
            lineas.append("    </div>")
    return [x for x in lineas if x]


def _etiqueta_img(atributos, inicio, fin, pista):
    if fin - inicio < 0.001:
        return ""
    atributos = atributos.replace('class="', 'class="clip ', 1)
    return (
        f'    <img id="{{id}}" {atributos}'
        f' data-start="{_n(inicio)}" data-duration="{_n(fin - inicio)}"'
        f' data-track-index="{pista}">'
    )


def _trozos(palabras):
    """Group non-empty words into chunks of at most LIMITE_TROZO characters.

    Each word is stripped of surrounding spaces, so «Hola. » closes its chunk
    and the chunk text has single spaces between words.
    """
    trozos = []
    actual = []
    for p in palabras:
        texto = p["palabra"].strip()
        if not texto:
            continue
        p = dict(p, palabra=texto)
        if actual and len(" ".join(q["palabra"] for q in actual + [p])) > LIMITE_TROZO:
            trozos.append(actual)
            actual = []
        actual.append(p)
        if texto[-1] in CIERRES:
            trozos.append(actual)
            actual = []
    if actual:
        trozos.append(actual)
    return trozos


def _ms(segundos):
    """Seconds to whole milliseconds: times are rounded once, then chained."""
    return round(segundos * 1000)


def _normalizar(palabras, base, limite):
    """The words of one scene with the ms "a"-"b" during which each one is active.

    Each word starts at least MIN_SUBTITULO after the previous one and is
    active until the next one starts; the last one until its own end, and at
    least MIN_SUBTITULO. When those times do not fit before `limite` (the end
    of the scene, in ms), they are scaled proportionally from the first
    word's start so the last one ends at `limite`.
    """
    minimo = _ms(MIN_SUBTITULO)
    marcas = []
    for p in palabras:
        t = _ms(base + p["inicio"])
        marcas.append(max(t, marcas[-1] + minimo) if marcas else t)
    if not marcas:
        return []
    marcas.append(max(_ms(base + palabras[-1]["fin"]), marcas[-1] + minimo))
    primera, ultima = marcas[0], marcas[-1]
    if ultima > limite:
        marcas = [
            primera + (t - primera) * (limite - primera) // (ultima - primera)
            for t in marcas
        ]
    return [
        dict(p, a=marcas[k], b=marcas[k + 1]) for k, p in enumerate(palabras)
    ]


def _trozos_de_escena(esc):
    """The subtitle chunks of a scene, words with their ms "a"-"b"."""
    base = esc["inicio"]
    validas = [
        p for p in esc["palabras"]
        if p.get("reconocida", p["palabra"]).strip()
    ]
    palabras = _normalizar(validas, base, _ms(base + esc["vd"]))
    return _trozos(palabras)


def _comprobar_trozos(escenas, fmt):
    """Reject a chunk longer than the format allows (see `trozo_max`)."""
    if fmt.trozo_max is None:
        return
    for esc in escenas:
        for trozo in _trozos_de_escena(esc):
            texto = " ".join(p["palabra"] for p in trozo)
            if len(texto) > fmt.trozo_max:
                raise _Error(
                    f"La escena {int(esc['n'])} tiene un subtítulo de"
                    f" {len(texto)} caracteres ({_corto(texto, 60)}) y en"
                    f" formato {fmt.nombre} caben como mucho {fmt.trozo_max}:"
                    " acórtalo con las correcciones de config.json o usa"
                    ' "formato": "vertical"'
                )


def _inicio_de_trozo(trozo):
    """The ms "a" of the first word of a chunk that is shown, or None.

    Words with `b <= a` are never shown, so they do not start the chunk.
    """
    for p in trozo:
        if p["b"] > p["a"]:
            return p["a"]
    return None


def _inicios_de_trozos(escenas):
    """Start (seconds from the start of the video) of every shown chunk."""
    inicios = []
    for esc in escenas:
        for trozo in _trozos_de_escena(esc):
            inicio = _inicio_de_trozo(trozo)
            if inicio is not None:
                inicios.append(inicio / 1000)
    return inicios


def _capa_subtitulos(escenas, acento):
    lineas = []
    for esc in escenas:
        for trozo in _trozos_de_escena(esc):
            for p in trozo:
                if p["b"] <= p["a"]:
                    continue
                texto = " ".join(
                    f'<span style="color:{acento}">{_e(q["palabra"])}</span>'
                    if q is p
                    else _e(q["palabra"])
                    for q in trozo
                )
                lineas.append(
                    '    <div id="{id}" class="clip subtitulo" data-role="subtitulo"'
                    f' data-start="{_n(p["a"] / 1000)}"'
                    f' data-duration="{_n((p["b"] - p["a"]) / 1000)}"'
                    f' data-track-index="3">{texto}</div>'
                )
    return lineas


def _capa_voz(escenas):
    return [
        '    <audio id="{id}" data-role="voz"'
        f' src="voz/escena-{esc["n"]}.mp3"'
        f' data-start="{_n(esc["inicio"])}" data-duration="{_n(esc["vd"])}"'
        f' data-track-index="4" data-volume="{_n(VOLUMEN_VOZ)}"></audio>'
        for esc in escenas
    ]


def _buscar_musica(carpeta):
    try:
        nombres = sorted(os.listdir(carpeta))
    except OSError:
        return None
    for nombre in nombres:
        if nombre.startswith("musica.") and _isfile(os.path.join(carpeta, nombre)):
            return nombre
    return None


def _intervalos_de_voz(escenas):
    intervalos = []
    for esc in escenas:
        fin = esc["palabras"][-1]["fin"] if esc["palabras"] else 0.0
        if fin <= 0:
            continue
        a, b = esc["inicio"], esc["inicio"] + fin
        if intervalos and abs(intervalos[-1][1] - a) < 0.0005:
            intervalos[-1] = (intervalos[-1][0], b)
        else:
            intervalos.append((a, b))
    return intervalos


def _tramos_de_musica(total, voz):
    tramos = []
    cursor = 0.0
    for a, b in voz:
        if a > cursor:
            tramos.append((cursor, a, VOLUMEN_ALTO))
        tramos.append((a, b, VOLUMEN_BAJO))
        cursor = b
    if cursor < total:
        tramos.append((cursor, total, VOLUMEN_ALTO))
    return tramos


def _capa_musica(carpeta, escenas, total):
    nombre = _buscar_musica(carpeta)
    if nombre is None:
        return []
    src = quote(nombre)
    salida = []
    for a, b, volumen in _tramos_de_musica(total, _intervalos_de_voz(escenas)):
        if b - a < 0.001:
            continue
        salida.append(
            f'    <audio id="{{id}}" data-role="musica" src="{_e(src)}"'
            f' data-start="{_n(a)}" data-duration="{_n(b - a)}"'
            f' data-media-start="{_n(a)}" data-track-index="5"'
            f' data-volume="{_n(volumen)}"></audio>'
        )
    return salida


def _estilo(fmt):
    return f"""    html, body {{ margin: 0; background: #000; }}
    #root {{ position: relative; width: {fmt.ancho}px; height: {fmt.alto}px;
      overflow: hidden; background: {FONDO_DEFECTO}; color: #FFFFFF; }}
    .pose {{ position: absolute; left: 0; top: 0; width: 100%; height: 100%;
      object-fit: contain; }}
    .boca, .ojos {{ position: absolute; }}
    .subtitulo {{ position: absolute; left: 0; right: 0; bottom: {fmt.subtitulo_abajo}px;
      text-align: center; font: 700 {fmt.subtitulo_letra}px/{SUBTITULO_INTERLINEA} sans-serif;
      padding: 0 70px; overflow-wrap: anywhere;
      text-shadow: 0 0 8px #000, 0 0 3px #000; }}"""


ESTILO_CUERPO = """    .cuerpo { position: absolute; left: 0; top: 0; width: 100%; height: 100%; }"""


def _documento(acento, total, capas, estilos_movimiento=None, fmt=VERTICAL,
               fondo=FONDO_DEFECTO, color_subtitulos=None):
    # Every timed element needs a unique id: HyperFrames only renders media
    # it can find by id. Ids follow document order, so output stays stable.
    cuerpo = "\n".join(
        c.replace('id="{id}"', f'id="clip-{i}"', 1) for i, c in enumerate(capas)
    )
    # The movement rules are added only when the body moves: None means
    # `"movimiento": false`, a list (even empty) holds the scenes' keyframes.
    base = _estilo(fmt)
    if estilos_movimiento is None:
        estilo = base
    else:
        estilo = "\n".join([base, ESTILO_CUERPO, *estilos_movimiento])
    if fondo != FONDO_DEFECTO:
        estilo = estilo.replace(
            f"background: {FONDO_DEFECTO};", f"background: {fondo};", 1
        )
    if color_subtitulos is not None:
        # Dark text gets a light halo; the default halo is dark, for light text.
        halo = "#fff" if _luminancia(color_subtitulos) < 0.5 else "#000"
        estilo = estilo.replace(
            "padding: 0 70px; overflow-wrap: anywhere;\n"
            "      text-shadow: 0 0 8px #000, 0 0 3px #000;",
            f"padding: 0 70px; overflow-wrap: anywhere; color: {color_subtitulos};\n"
            f"      text-shadow: 0 0 8px {halo}, 0 0 3px {halo};",
            1,
        )
    return (
        "<!doctype html>\n"
        '<html lang="es">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        "  <title>Video</title>\n"
        f"  <style>\n{estilo}\n  </style>\n"
        "</head>\n"
        "<body>\n"
        # Clips are timed by data-start alone: no script timeline to wait for.
        '  <div id="root" data-composition-id="video" data-no-timeline'
        ' data-start="0"'
        f' data-width="{fmt.ancho}" data-height="{fmt.alto}"'
        f' data-duration="{_n(total)}">\n'
        f"{cuerpo}\n"
        "  </div>\n"
        "</body>\n"
        "</html>\n"
    )


def _borrar(ruta):
    """Remove a leftover file, link or folder; never follow a link."""
    if ruta is None or not os.path.lexists(ruta):
        return
    try:
        if os.path.isdir(ruta) and not os.path.islink(ruta):
            shutil.rmtree(ruta, ignore_errors=True)
        else:
            os.unlink(ruta)
    except OSError:
        pass


def _copiar(destino, usadas):
    os.chmod(destino, 0o755)
    for ruta, origen in sorted(usadas.items()):
        final = os.path.join(destino, ruta)
        os.makedirs(os.path.dirname(final), mode=0o755, exist_ok=True)
        shutil.copyfile(origen, final)
        os.chmod(final, 0o644)


def _escribir(carpeta, mostrada, texto, usadas):
    """Publish `personaje/` and `index.html` together, or leave both as they were.

    Both are prepared in temporary names first. The previous `personaje/`
    is set aside and only removed once the new `index.html` is in place;
    on any failure (Ctrl+C included) it is put back.
    """
    imagenes = os.path.join(carpeta, IMAGENES)
    nueva = vieja = tmp = None
    accion = f"copiar las imágenes del personaje en {mostrada}/{IMAGENES}"
    try:
        nueva = tempfile.mkdtemp(dir=carpeta, prefix=".personaje.", suffix=".tmp")
        _copiar(nueva, usadas)
        accion = f"escribir {mostrada}/index.html"
        fd, tmp = tempfile.mkstemp(dir=carpeta, prefix=".index.", suffix=".html.tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(texto)
        os.chmod(tmp, 0o644)
        if os.path.lexists(imagenes):
            vieja = nueva + ".viejo"
            os.rename(imagenes, vieja)
        puesta = False
        try:
            os.rename(nueva, imagenes)
            puesta = True
            os.replace(tmp, os.path.join(carpeta, "index.html"))
            tmp = None
        except BaseException:
            if puesta:
                os.rename(imagenes, nueva)
            if vieja is not None:
                os.rename(vieja, imagenes)
                vieja = None
            raise
    except OSError as exc:
        return (
            f"No se pudo {accion}: {_motivo(exc)};"
            f" {_consejo(exc)} y vuelve a ejecutar"
        )
    finally:
        _borrar(tmp)
        _borrar(nueva)
        _borrar(vieja)
    return None


def _reunir(carpeta, base):
    carpeta_voz = os.path.join(carpeta, "voz")
    encontradas = descubrir(carpeta_voz) if _isdir(carpeta_voz) else []
    if not encontradas:
        raise _Error(f"Falta la voz. Ejecuta: atta-video video voz {_mostrar(base)}")
    for n, _ in encontradas:
        if not _isfile(os.path.join(carpeta_voz, f"escena-{n}.bocas.json")):
            raise _Error(
                "Falta la sincronía labial. Ejecuta: atta-video video bocas"
                f" {_mostrar(base)}"
            )
    for n, _ in encontradas:
        if not _isfile(os.path.join(carpeta_voz, f"escena-{n}.mp3")):
            raise _Error(
                f"Falta {_ruta(base, 'voz', f'escena-{n}.mp3')}. Ejecuta:"
                f" atta-video video voz {_mostrar(base)}"
            )
    escenas = []
    cursor = 0.0
    for n, ruta in encontradas:
        palabras = _palabras(ruta, _ruta(base, "voz", f"escena-{n}.json"), f"voz {_mostrar(base)}")
        linea = _linea(
            os.path.join(carpeta_voz, f"escena-{n}.bocas.json"),
            _ruta(base, "voz", f"escena-{n}.bocas.json"),
            f"bocas {_mostrar(base)}",
        )
        fin = palabras[-1]["fin"] if palabras else 0.0
        vd = fin + COLA
        escenas.append(
            {
                "n": n, "inicio": cursor, "vd": vd, "palabras": palabras,
                "linea": linea, "comando": f"bocas {_mostrar(base)}",
                "archivo": _ruta(base, "voz", f"escena-{n}.bocas.json"),
            }
        )
        cursor += vd
    return escenas, cursor


def video_armar(carpeta):
    base = carpeta.rstrip("/") or carpeta
    if not _isdir(carpeta):
        return _err(
            f"No existe la carpeta de video {_mostrar(carpeta)}. Créala con:"
            " atta-video video nuevo <nombre> --personaje <personaje>"
        )
    try:
        config = _leer_config(carpeta)
        fmt = FORMATOS[validar_formato(config.get("formato", AUSENTE))]
        if fmt.lado and validar_lado(
            config.get("lado_personaje", AUSENTE)
        ) == "derecha":
            fmt = fmt._replace(derecha=True)
        fmt = _con_apoyo_ancho(config, fmt)
        acento = _acento(config)
        fondo = _fondo(config)
        color_subtitulos = _color_subtitulos(config)
        reemplazos = _correcciones(config)
        movimiento = _movimiento_activo(config)
        apertura = _apertura_activa(config)
        escenas, total = _reunir(carpeta, base)
        _corregir(escenas, reemplazos)
        _comprobar_trozos(escenas, fmt)
        nombre = config["personaje"]
        personaje, pose = _personaje(nombre)
        mapa, apoyos, gestos = _poses_por_escena(
            carpeta, base, config, nombre, personaje
        )
        claves = personaje.get("bocas")
        for esc in escenas:
            for _, boca in esc["linea"]:
                if isinstance(claves, dict) and boca not in claves:
                    raise _Error(
                        f"{esc['archivo']} usa la boca {_mostrar(boca)} que no"
                        " existe en el personaje: ejecuta"
                        f" atta-video video {esc['comando']}"
                    )
        usadas = {clave: origen for clave, origen in apoyos.values()}
        estilos = [] if movimiento else None
        volumenes = None
        if apertura:
            volumenes = {
                int(esc["n"]): _factores_de_volumen(
                    os.path.join(carpeta, "voz", f"escena-{esc['n']}.mp3")
                )
                for esc in escenas
            }
        try:
            capas = (
                _capa_personaje(
                    nombre, personaje, pose, escenas, usadas, mapa, apoyos,
                    gestos, estilos, volumenes, fmt
                )
                + _capa_subtitulos(escenas, acento)
                + _capa_voz(escenas)
                + _capa_musica(carpeta, escenas, total)
            )
        except (ValueError, TypeError, OverflowError, KeyError):
            raise _Error(
                f"{_ruta(PERSONAJES, nombre, 'personaje.json')} no sirve para"
                " animar al personaje (poses, bocas u ojos cerrados): corrígelo"
                " o valídalo con atta-video personaje validar"
                f" {_ruta(PERSONAJES, nombre)}"
            ) from None
    except Fallo as exc:
        return _err(str(exc))
    except _Error as exc:
        return _err(str(exc))
    error = _escribir(
        carpeta, _ruta(base), _documento(
            acento, total, capas, estilos, fmt, fondo, color_subtitulos
        ),
        usadas
    )
    if error:
        return _err(error)
    print(f"Video armado en {_ruta(base, 'index.html')}")
    return 0
