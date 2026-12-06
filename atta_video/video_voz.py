"""`video voz`: per-scene voice audio (mp3) and word timings.

Speech comes from ElevenLabs when ELEVENLABS_API_KEY is set, otherwise from
the macOS `say` voice. Word timings come from whisper.cpp (`whisper-cli`).
The API key is only read from the environment and only sent in the
`xi-api-key` header: it never reaches files, output or error messages.
"""

import collections
import http.client
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from atta_video.ejemplo import PERSONAJES, nombre_valido
from atta_video.personaje import _load
from atta_video.video_nuevo import _consejo, _corto, _err, _mostrar, _motivo

CLAVE = "ELEVENLABS_API_KEY"
MODELO_ENV = "ATTA_WHISPER_MODEL"


def modelo_predeterminado():
    return os.path.join(
        os.path.expanduser("~"), ".cache", "atta-video", "ggml-small.bin"
    )


VOZ_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
URL = "https://api.elevenlabs.io/v1/text-to-speech/{}?output_format=mp3_44100_128"
MODELO_TTS = "eleven_multilingual_v2"
TIMEOUT = 60
TIMEOUT_VOCES = 30
TIMEOUT_HERRAMIENTA = 300
TIMEOUT_WHISPER = 1800
MAX_AUDIO = 50 * 1024 * 1024
UMBRAL = 90
# ElevenLabs voice_settings.speed range; 1 is the voice's normal pace.
VELOCIDAD_MIN = 0.7
VELOCIDAD_MAX = 1.2
VOCES_LOCALES = ("Paulina", "Mónica")
VOZ_LOCAL_RE = re.compile(r"^(.+?)\s+[a-z]{2,3}[_-][A-Za-z0-9]+\s")
ENCABEZADO_RE = re.compile(r"^##(?!#)(.*)$")
ESCENA_RE = re.compile(r"Escena (\d+)")
REGLA_GUION = "usa «## Escena 1», «## Escena 2»… en orden, con texto"
INSTALAR = {
    "ffmpeg": "brew install ffmpeg",
    "whisper-cli": "brew install whisper-cpp",
}


class Fallo(Exception):
    """A user-facing error message; the command exits with code 1."""


class _SinRedireccion(HTTPRedirectHandler):
    """Refuse redirects: a 3xx comes back as HTTPError, never re-sent."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = build_opener(_SinRedireccion)


def _abrir(req, timeout):
    return _OPENER.open(req, timeout=timeout)


urlopen = _abrir


def _colgado(nombre, segundos):
    return Fallo(
        f"{nombre} no terminó en {segundos} s;"
        " revisa la instalación y vuelve a ejecutar"
    )


def _ruta(*partes):
    return "/".join(_mostrar(p) for p in partes)


def _isdir(ruta):
    try:
        return os.path.isdir(ruta)
    except (ValueError, OSError):
        return False


def _isfile(ruta):
    try:
        return os.path.isfile(ruta)
    except (ValueError, OSError):
        return False


def _leer_config(carpeta):
    archivo = os.path.join(carpeta, "config.json")
    mostrada = _ruta(carpeta, "config.json")
    if not _isfile(archivo):
        raise Fallo(
            f"Falta config.json en {_mostrar(carpeta)}: créalo con"
            " atta-video video nuevo <nombre> --personaje <personaje>"
        )
    try:
        with open(archivo, "rb") as f:
            data = json.loads(f.read().decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        raise Fallo(
            f"{mostrada} no es un objeto JSON válido:"
            " corrígelo y vuelve a ejecutar"
        )
    if "personaje" not in data:
        raise Fallo(
            f'Falta "personaje" en {mostrada}: añade el nombre de una'
            " carpeta de personajes/"
        )
    personaje = data["personaje"]
    if not isinstance(personaje, str) or not nombre_valido(personaje):
        mostrado = _corto(personaje) if isinstance(personaje, str) else _corto(
            json.dumps(personaje)
        )
        raise Fallo(
            f"El personaje de config.json no es válido: {mostrado}."
            " Usa el nombre de una carpeta de personajes/"
            " (letras, números, - o _)"
        )
    if not _isdir(os.path.join(PERSONAJES, personaje)):
        raise Fallo(
            f"No existe el personaje {personaje} en {PERSONAJES}/."
            f" Créalo con: atta-video personaje crear {personaje}"
        )
    return data


def leer_guion(texto):
    """Return [(number, text)] from `## Escena N` blocks, or raise Fallo."""
    escenas = []
    actual = None
    for linea in texto.splitlines():
        m = ENCABEZADO_RE.match(linea)
        if m:
            titulo = m.group(1).strip()
            n = ESCENA_RE.fullmatch(titulo)
            if n is None:
                raise Fallo(
                    f"Encabezado no válido en guion.md: «## {_corto(titulo)}»;"
                    f" {REGLA_GUION}"
                )
            actual = [int(n.group(1)), []]
            escenas.append(actual)
        elif actual is not None and linea.strip():
            actual[1].append(linea.strip())
    if not escenas:
        raise Fallo(f"guion.md no tiene escenas: {REGLA_GUION}")
    resultado = []
    for esperado, (numero, lineas) in enumerate(escenas, start=1):
        if numero != esperado:
            raise Fallo(
                f"guion.md tiene la Escena {numero} donde va la {esperado}:"
                f" {REGLA_GUION}"
            )
        if not lineas:
            raise Fallo(f"La Escena {numero} de guion.md está vacía: {REGLA_GUION}")
        resultado.append((numero, " ".join(lineas)))
    return resultado


def _leer_escenas(carpeta):
    archivo = os.path.join(carpeta, "guion.md")
    if not _isfile(archivo):
        raise Fallo(
            f"Falta guion.md en {_mostrar(carpeta)}: créalo con"
            " atta-video video nuevo <nombre> --personaje <personaje>"
        )
    try:
        with open(archivo, "rb") as f:
            texto = f.read().decode("utf-8")
    except (OSError, ValueError) as exc:
        motivo = _motivo(exc) if isinstance(exc, OSError) else "no es UTF-8"
        raise Fallo(
            f"No se pudo leer {_ruta(carpeta, 'guion.md')}: {motivo};"
            " corrígelo y vuelve a ejecutar"
        ) from None
    return leer_guion(texto)


def _validar_voz(voz, origen):
    if not isinstance(voz, str) or VOZ_RE.fullmatch(voz) is None:
        mostrada = _corto(voz) if isinstance(voz, str) else _corto(json.dumps(voz))
        raise Fallo(
            f"La voz de {origen} no es válida: {mostrada}. Usa el id de"
            " ElevenLabs: de 1 a 64 letras, números, - o _"
        )
    return voz


def _voz_efectiva(carpeta, config):
    if "voz" in config:
        return _validar_voz(config["voz"], "config.json")
    ruta = os.path.join(PERSONAJES, config["personaje"])
    data = {}
    if os.path.lexists(os.path.join(ruta, "personaje.json")):
        data, error = _load(ruta)
        if error:
            raise Fallo(error)
    if "voz" not in data:
        raise Fallo(
            'Falta la voz: define "voz" en personaje.json o en config.json'
            f" de {_mostrar(carpeta)}"
        )
    return _validar_voz(data["voz"], "personaje.json")


def _voz_local(say):
    try:
        res = subprocess.run(
            [say, "-v", "?"], capture_output=True, text=True, errors="replace",
            timeout=TIMEOUT_VOCES,
        )
        salida = res.stdout or ""
    except subprocess.TimeoutExpired:
        raise _colgado("say", TIMEOUT_VOCES) from None
    except OSError:
        salida = ""
    nombres = set()
    for linea in salida.splitlines():
        m = VOZ_LOCAL_RE.match(linea)
        if m:
            nombres.add(unicodedata.normalize("NFC", m.group(1).strip()))
    for voz in VOCES_LOCALES:
        if voz in nombres:
            return voz
    raise Fallo(
        "Falta la voz Paulina o Mónica de macOS: instálala en Ajustes del"
        " Sistema > Accesibilidad > Contenido hablado y vuelve a ejecutar"
    )


def _herramientas(local):
    """Check external tools before writing anything; return their paths."""
    faltan = []
    rutas = {}
    nombres = (["say"] if local else []) + ["ffmpeg", "whisper-cli"]
    for nombre in nombres:
        rutas[nombre] = shutil.which(nombre)
        if rutas[nombre] is None:
            if nombre == "say":
                faltan.append(
                    "Falta say (voz local de macOS): ejecuta en macOS o define"
                    f" {CLAVE} y vuelve a ejecutar"
                )
            else:
                faltan.append(
                    f"Falta {nombre}: instálalo ({INSTALAR[nombre]})"
                    " y vuelve a ejecutar"
                )
    modelo = os.environ.get(MODELO_ENV) or modelo_predeterminado()
    if not _isfile(modelo):
        faltan.append(
            f"Falta el modelo small de whisper en {_mostrar(modelo)}:"
            f" descarga ggml-small.bin ahí o define {MODELO_ENV}"
            " y vuelve a ejecutar"
        )
    if faltan:
        raise Fallo("\n".join(faltan))
    rutas["modelo"] = modelo
    return rutas


def _ejecutar(argv, nombre, salida, timeout=TIMEOUT_HERRAMIENTA):
    try:
        res = subprocess.run(
            argv, capture_output=True, text=True, errors="replace", timeout=timeout
        )
    except subprocess.TimeoutExpired:
        raise _colgado(nombre, timeout) from None
    except OSError as exc:
        raise Fallo(
            f"no se pudo ejecutar {nombre}: {_motivo(exc)};"
            " revisa la instalación y vuelve a ejecutar"
        ) from None
    if res.returncode != 0 or not _isfile(salida):
        raise Fallo(
            f"{nombre} falló (código {res.returncode});"
            " revisa la instalación y vuelve a ejecutar"
        )


def _peticion(texto, voz, clave, velocidad=None):
    datos = {"text": texto, "model_id": MODELO_TTS}
    if velocidad is not None:
        datos["voice_settings"] = {"speed": velocidad}
    cuerpo = json.dumps(datos).encode("utf-8")
    req = Request(
        URL.format(voz),
        data=cuerpo,
        headers={"Content-Type": "application/json", "Accept": "audio/mpeg"},
        method="POST",
    )
    # Unredirected: urllib never copies it to a redirect target.
    req.add_unredirected_header("xi-api-key", clave)
    return req


def _elevenlabs(texto, voz, clave, destino, velocidad=None):
    req = _peticion(texto, voz, clave, velocidad)
    error = None
    try:
        with urlopen(req, timeout=TIMEOUT) as resp:
            audio = resp.read(MAX_AUDIO + 1)
    except HTTPError as exc:
        # Never echo the body or headers: they may contain the key.
        error = f"ElevenLabs respondió {exc.code}: revisa {CLAVE} y la voz {voz}"
        exc.close()
    except (URLError, OSError, http.client.HTTPException, ValueError):
        error = "No se pudo conectar con ElevenLabs: revisa la red y vuelve a ejecutar"
    if error:
        raise Fallo(error)
    if not audio:
        raise Fallo(f"ElevenLabs no devolvió audio: revisa la voz {voz}")
    if len(audio) > MAX_AUDIO:
        raise Fallo(
            f"ElevenLabs devolvió un audio de más de {MAX_AUDIO} bytes:"
            " acorta la escena y vuelve a ejecutar"
        )
    with open(destino, "wb") as f:
        f.write(audio)


def _local(texto, voz, rutas, tmp, n, destino):
    entrada = os.path.join(tmp, f"escena-{n}.txt")
    aiff = os.path.join(tmp, f"escena-{n}.aiff")
    with open(entrada, "w", encoding="utf-8") as f:
        f.write(texto)
    # Text goes through a file so a leading "-" is never read as an option.
    _ejecutar([rutas["say"], "-v", voz, "-o", aiff, "-f", entrada], "say", aiff)
    _ejecutar(
        [rutas["ffmpeg"], "-nostdin", "-y", "-loglevel", "error", "-i", aiff,
         "-codec:a", "libmp3lame", "-q:a", "2", destino],
        "ffmpeg",
        destino,
    )


def _tiempos(mp3, rutas, tmp, n):
    """Run whisper-cli on `mp3` and return [{"palabra", "inicio", "fin"}]."""
    wav = os.path.join(tmp, f"escena-{n}.wav")
    _ejecutar(
        [rutas["ffmpeg"], "-nostdin", "-y", "-loglevel", "error", "-i", mp3,
         "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", wav],
        "ffmpeg",
        wav,
    )
    prefijo = os.path.join(tmp, f"escena-{n}-whisper")
    salida = prefijo + ".json"
    _ejecutar(
        [rutas["whisper-cli"], "-m", rutas["modelo"], "-l", "es", "-ml", "1",
         "-sow", "-oj", "-np", "-of", prefijo, "-f", wav],
        "whisper-cli",
        salida,
        timeout=TIMEOUT_WHISPER,
    )
    invalido = Fallo(
        "whisper-cli no devolvió tiempos por palabra válidos;"
        " revisa el modelo small y vuelve a ejecutar"
    )
    try:
        with open(salida, "rb") as f:
            data = json.loads(f.read().decode("utf-8", "replace"))
    except (OSError, ValueError, RecursionError):
        raise invalido from None
    items = data.get("transcription") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise invalido
    palabras = []
    for item in items:
        offsets = item.get("offsets") if isinstance(item, dict) else None
        texto = item.get("text") if isinstance(item, dict) else None
        if not isinstance(offsets, dict) or not isinstance(texto, str):
            raise invalido
        inicio, fin = offsets.get("from"), offsets.get("to")
        if not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            for v in (inicio, fin)
        ):
            raise invalido
        palabra = texto.strip()
        if not palabra or (palabra.startswith("[") and palabra.endswith("]")):
            continue
        palabras.append(
            {"palabra": palabra, "inicio": inicio / 1000, "fin": fin / 1000}
        )
    return palabras


def _normalizar(texto):
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFD", texto.lower())
        if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"[^\w\s]|_", " ", sin_acentos).split()


def porcentaje(guion, reconocidas):
    """Whole percent (rounded down) of script words found in `reconocidas`."""
    esperadas = collections.Counter(_normalizar(guion))
    total = sum(esperadas.values())
    if total == 0:
        return 100
    oidas = collections.Counter(_normalizar(" ".join(reconocidas)))
    acertadas = sum((esperadas & oidas).values())
    return acertadas * 100 // total


def _quitar(*rutas):
    for ruta in rutas:
        try:
            os.unlink(ruta)
        except OSError:
            pass


def _temporal(carpeta_voz, n, extension):
    """A unique hidden file in `carpeta_voz`, so parallel runs never collide."""
    fd, ruta = tempfile.mkstemp(
        dir=carpeta_voz, prefix=f".escena-{n}.", suffix=f".{extension}.tmp"
    )
    os.close(fd)
    # mkstemp makes 0600 files; the final mp3/json keep the usual 0644.
    os.chmod(ruta, 0o644)
    return ruta


def _guardar(carpeta_voz, mostrada, n, mp3, datos):
    """Place escena-N.mp3 and escena-N.json as a pair, or keep the old pair.

    The old pair is moved aside first (json before mp3, so a json never
    stands without its mp3) and restored if placing the new pair fails.
    """
    final_mp3 = os.path.join(carpeta_voz, f"escena-{n}.mp3")
    final_json = os.path.join(carpeta_voz, f"escena-{n}.json")
    creados = []
    apartados = []
    puestos = []
    try:
        tmp_mp3 = _temporal(carpeta_voz, n, "mp3")
        creados.append(tmp_mp3)
        tmp_json = _temporal(carpeta_voz, n, "json")
        creados.append(tmp_json)
        shutil.copyfile(mp3, tmp_mp3)
        with open(tmp_json, "w", encoding="utf-8") as f:
            f.write(json.dumps(datos, ensure_ascii=False, indent=2) + "\n")
        for final, extension in ((final_json, "json"), (final_mp3, "mp3")):
            if os.path.lexists(final):
                copia = _temporal(carpeta_voz, n, f"{extension}.bak")
                creados.append(copia)
                os.replace(final, copia)
                apartados.append((copia, final))
        os.replace(tmp_mp3, final_mp3)
        puestos.append(final_mp3)
        os.replace(tmp_json, final_json)
        puestos.append(final_json)
    except OSError as exc:
        _quitar(*puestos)
        # Restore mp3 before json, the reverse of how they were moved aside.
        for copia, final in reversed(apartados):
            try:
                os.replace(copia, final)
            except OSError:
                creados.remove(copia)  # keep the only copy of the old file
        _quitar(*creados)
        raise Fallo(
            f"no se pudo escribir {mostrada}/escena-{n}: {_motivo(exc)};"
            f" {_consejo(exc)} y vuelve a ejecutar"
        ) from None
    _quitar(*(copia for copia, _ in apartados))


def _leer_pronunciacion(config):
    """Validated `pronunciacion` map of config.json ({} when absent)."""
    if "pronunciacion" not in config:
        return {}
    mapa = config["pronunciacion"]
    if not isinstance(mapa, dict):
        raise Fallo(
            'pronunciacion de config.json debe ser un objeto:'
            ' {"palabra": "cómo se dice"}'
        )
    for clave, valor in mapa.items():
        if not isinstance(valor, str):
            raise Fallo(
                f"Cada pronunciación de config.json debe ser un texto: {_corto(clave)}"
            )
    return {c: v for c, v in mapa.items() if c.strip()}


def _leer_velocidad(config):
    """Validated ElevenLabs `velocidad` of config.json (None when absent)."""
    if "velocidad" not in config:
        return None
    valor = config["velocidad"]
    if (
        isinstance(valor, bool)
        or not isinstance(valor, (int, float))
        or not VELOCIDAD_MIN <= valor <= VELOCIDAD_MAX
    ):
        raise Fallo(
            f"velocidad de config.json debe ser un número entre {VELOCIDAD_MIN}"
            f" y {VELOCIDAD_MAX} (1 es la normal)"
        )
    return valor


def _pronunciar(texto, mapa):
    """Replace whole words of `texto` (ignoring case) in a single pass."""
    if not mapa:
        return texto
    claves = sorted(mapa, key=len, reverse=True)
    patron = re.compile(
        r"(?<!\w)(?:" + "|".join(f"({re.escape(c)})" for c in claves) + r")(?!\w)",
        re.IGNORECASE,
    )
    return patron.sub(lambda m: mapa[claves[m.lastindex - 1]], texto)


def _escena(n, texto, motor, voz, clave, rutas, tmp, carpeta_voz, mostrada,
            velocidad=None):
    mp3 = os.path.join(tmp, f"escena-{n}.mp3")
    if motor == "elevenlabs":
        _elevenlabs(texto, voz, clave, mp3, velocidad)
    else:
        _local(texto, voz, rutas, tmp, n, mp3)
    palabras = _tiempos(mp3, rutas, tmp, n)
    datos = {"texto": texto, "motor": motor, "palabras": palabras}
    _guardar(carpeta_voz, mostrada, n, mp3, datos)
    p = porcentaje(texto, [w["palabra"] for w in palabras])
    if p < UMBRAL:
        sys.stderr.write(f"Escena {n}: la voz dice {p}% del guion\n")


def video_voz(carpeta, escenas=None):
    escenas_pedidas = escenas
    try:
        if not _isdir(carpeta):
            raise Fallo(
                f"No existe la carpeta de video {_mostrar(carpeta)}. Créala con:"
                " atta-video video nuevo <nombre> --personaje <personaje>"
            )
        config = _leer_config(carpeta)
        pronunciacion = _leer_pronunciacion(config)
        velocidad = _leer_velocidad(config)
        escenas = _leer_escenas(carpeta)
        if escenas_pedidas:
            for n in sorted(set(escenas_pedidas)):
                if not 1 <= n <= len(escenas):
                    raise Fallo(
                        f"La escena {n} no existe en guion.md:"
                        f" usa un número entre 1 y {len(escenas)}"
                    )
            elegidas = set(escenas_pedidas)
            escenas = [e for e in escenas if e[0] in elegidas]
        clave = os.environ.get(CLAVE, "")
        if clave:
            motor = "elevenlabs"
            voz = _voz_efectiva(carpeta, config)
            rutas = _herramientas(local=False)
        else:
            motor = "local"
            rutas = _herramientas(local=True)
            voz = _voz_local(rutas["say"])
    except Fallo as exc:
        return _err(str(exc))

    carpeta_voz = os.path.join(carpeta, "voz")
    mostrada = _ruta(carpeta.rstrip("/") or carpeta, "voz")
    try:
        os.makedirs(carpeta_voz, exist_ok=True)
    except OSError as exc:
        return _err(
            f"No se pudo crear {mostrada}: {_motivo(exc)};"
            f" {_consejo(exc)} y vuelve a ejecutar"
        )

    if motor == "elevenlabs":
        total = len(escenas)
        unidad = "escena" if total == 1 else "escenas"
        sys.stdout.write(f"Voz: ElevenLabs ({voz}) — {total} {unidad}\n")
    else:
        sys.stdout.write(f"Voz: respaldo local (sin {CLAVE})\n")
    sys.stdout.flush()

    with tempfile.TemporaryDirectory(prefix="atta-voz-") as tmp:
        for n, texto in escenas:
            try:
                _escena(
                    n, _pronunciar(texto, pronunciacion), motor, voz, clave,
                    rutas, tmp, carpeta_voz, mostrada, velocidad,
                )
            except Fallo as exc:
                return _err(f"Escena {n}: {exc}")
            except OSError as exc:
                return _err(
                    f"Escena {n}: no se pudo preparar el audio: {_motivo(exc)};"
                    f" {_consejo(exc)} y vuelve a ejecutar"
                )
    return 0
