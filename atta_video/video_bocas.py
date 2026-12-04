"""`video bocas`: per-scene mouth timeline from the word timings of `video voz`.

Reads `voz/escena-N.json` (only the words and their times, never the audio or
the character) and writes `voz/escena-N.bocas.json` with
`{"bocas": [[t, "boca"], ...]}`, the timeline `animacion.py` accepts.

Spanish letter -> mouth map (`MAPA`, plus the rules in `secuencia`):

- a, e, i, o, u -> A, E, I, O, U; y -> I; w -> U.
- m, b, p -> mbp; f, v -> FV; l, d, t, n, ñ -> L.
- s, z, x -> S; c before e/i -> S; ch -> S.
- r, rr -> r.
- g, j, k, q -> E; c before a/o/u, a consonant or the end -> E.
- h is silent. Case and accents are ignored; anything else is skipped.

Rhythm limit: a word lasting d seconds gets at most floor(12 * d) timeline
entries inside [inicio, fin], the closing `silencio` included. Extra letters
are dropped, consonants before vowels, and the rest is spread evenly.
"""

import json
import math
import os
import re
import tempfile
import unicodedata

from atta_video.personaje import BOCAS, SILENCIO
from atta_video.video_nuevo import _consejo, _err, _motivo, _mostrar
from atta_video.video_voz import _isdir, _isfile, _ruta

MAPA = {
    "a": "A", "e": "E", "i": "I", "o": "O", "u": "U", "y": "I", "w": "U",
    "m": "mbp", "b": "mbp", "p": "mbp",
    "f": "FV", "v": "FV",
    "l": "L", "d": "L", "t": "L", "n": "L", "ñ": "L",
    "s": "S", "z": "S", "x": "S",
    "r": "r",
    "g": "E", "j": "E", "k": "E", "q": "E",
}
VOCALES = "aeiouyw"
POR_SEGUNDO = 12
ESCENA_RE = re.compile(r"escena-([0-9]+)\.json", re.ASCII)


class Invalida(Exception):
    """A scene file that cannot be used."""


def _letras(texto):
    texto = unicodedata.normalize("NFC", texto).lower()
    salida = []
    for c in texto:
        if c == "ñ":
            salida.append(c)
            continue
        for d in unicodedata.normalize("NFD", c):
            if unicodedata.category(d) != "Mn" and d in "abcdefghijklmnopqrstuvwxyz":
                salida.append(d)
    return salida


def _fusionar(pares):
    resultado = []
    for boca, vocal in pares:
        if resultado and resultado[-1][0] == boca:
            resultado[-1] = (boca, resultado[-1][1] or vocal)
        else:
            resultado.append((boca, vocal))
    return resultado


def secuencia(texto):
    """Return [(boca, es_vocal)] for one word, consecutive repeats merged."""
    letras = _letras(texto)
    pares = []
    i = 0
    while i < len(letras):
        c = letras[i]
        siguiente = letras[i + 1] if i + 1 < len(letras) else ""
        if c == "c":
            if siguiente == "h":
                pares.append(("S", False))
                i += 2
                continue
            pares.append(("S" if siguiente in ("e", "i") else "E", False))
        elif c in MAPA:  # "h" is silent: it is not in the map
            pares.append((MAPA[c], c in VOCALES))
        i += 1
    return _fusionar(pares)


def _repartir(indices, cuantos):
    n = len(indices)
    return [indices[(2 * j + 1) * n // (2 * cuantos)] for j in range(cuantos)]


def _recortar(pares, tope):
    if len(pares) <= tope:
        return pares
    vocales = [i for i, (_, v) in enumerate(pares) if v]
    consonantes = [i for i, (_, v) in enumerate(pares) if not v]
    if len(vocales) >= tope:
        quedan = _repartir(vocales, tope)
    else:
        quedan = vocales + _repartir(consonantes, tope - len(vocales))
    return _fusionar([pares[i] for i in sorted(quedan)])


def _palabra(texto, inicio, fin):
    """Mouth entries (without the closing silence) for one word."""
    tope = math.floor(POR_SEGUNDO * (fin - inicio)) - 1
    if tope < 1:
        return []
    pares = _recortar(secuencia(texto), tope)
    d = fin - inicio
    k = len(pares)
    return [(inicio + d * i / k, boca) for i, (boca, _) in enumerate(pares)]


def linea_de_bocas(palabras):
    """Build the [[t, boca], ...] timeline from validated word dicts."""
    salida = []

    def agregar(t, boca):
        if salida and salida[-1][0] == t and salida[-1][1] == SILENCIO:
            salida.pop()
        if salida and salida[-1][1] == boca:
            return
        salida.append([float(t), boca])

    for p in palabras:
        entradas = _palabra(p["palabra"], p["inicio"], p["fin"])
        if not entradas:
            continue
        for t, boca in entradas:
            agregar(t, boca)
        agregar(p["fin"], SILENCIO)
    if not salida or salida[0][0] > 0:
        salida.insert(0, [0.0, SILENCIO])
    return salida


def _numero(valor):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise Invalida()
    try:
        valor = float(valor)
    except OverflowError:
        raise Invalida() from None
    if not math.isfinite(valor):
        raise Invalida()
    return valor


def _validar(data):
    if not isinstance(data, dict):
        raise Invalida()
    if "palabras" not in data:
        return None
    palabras = data["palabras"]
    if not isinstance(palabras, list):
        raise Invalida()
    resultado = []
    previo = 0.0
    for item in palabras:
        if not isinstance(item, dict):
            raise Invalida()
        texto = item.get("palabra")
        if not isinstance(texto, str) or "\0" in texto:
            raise Invalida()
        inicio = _numero(item.get("inicio"))
        fin = _numero(item.get("fin"))
        if inicio < 0 or fin < inicio or inicio < previo:
            raise Invalida()
        previo = fin
        resultado.append({"palabra": texto, "inicio": inicio, "fin": fin})
    return resultado


def descubrir(carpeta_voz):
    """[(numero, ruta)] of every escena-N.json, ordered by number."""
    try:
        nombres = os.listdir(carpeta_voz)
    except OSError:
        return []
    encontradas = []
    for nombre in nombres:
        m = ESCENA_RE.fullmatch(nombre)
        ruta = os.path.join(carpeta_voz, nombre)
        if m and _isfile(ruta):
            encontradas.append((m.group(1), ruta))
    encontradas.sort(key=lambda e: (int(e[0]), e[0]))
    return encontradas


def _quitar(*rutas):
    for ruta in rutas:
        try:
            os.unlink(ruta)
        except OSError:
            pass


def _escribir(carpeta_voz, mostrada, escenas):
    """Write every timeline: all temp files first, then replace each one."""
    temporales = []
    destinos = []
    antes = {}
    puestos = []
    actual = None
    try:
        for n, datos in escenas:
            actual = f"escena-{n}.bocas.json"
            fd, tmp = tempfile.mkstemp(
                dir=carpeta_voz, prefix=f".escena-{n}.", suffix=".bocas.json.tmp"
            )
            temporales.append(tmp)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(json.dumps(datos, ensure_ascii=False, indent=2) + "\n")
            os.chmod(tmp, 0o644)
            destinos.append(os.path.join(carpeta_voz, actual))
        for (n, _), tmp, destino in zip(escenas, temporales, destinos):
            actual = f"escena-{n}.bocas.json"
            try:
                with open(destino, "rb") as f:
                    antes[destino] = f.read()
            except OSError:
                antes[destino] = None
            os.replace(tmp, destino)
            puestos.append(destino)
    except OSError as exc:
        _quitar(*temporales)
        for destino in puestos:
            _restaurar(carpeta_voz, destino, antes.get(destino))
        return (
            f"No se pudo escribir {mostrada}/{actual}: {_motivo(exc)};"
            f" {_consejo(exc)} y vuelve a ejecutar"
        )
    return None


def _restaurar(carpeta_voz, destino, contenido):
    if contenido is None:
        _quitar(destino)
        return
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=carpeta_voz, prefix=".escena-", suffix=".bocas.json.tmp"
        )
        with os.fdopen(fd, "wb") as f:
            f.write(contenido)
        os.chmod(tmp, 0o644)
        os.replace(tmp, destino)
    except OSError:
        if tmp:
            _quitar(tmp)


def video_bocas(carpeta):
    base = carpeta.rstrip("/") or carpeta
    if not _isdir(carpeta):
        return _err(
            f"No existe la carpeta de video {_mostrar(carpeta)}. Créala con:"
            " atta-video video nuevo <nombre> --personaje <personaje>"
        )
    falta = f"Falta la voz. Ejecuta: atta-video video voz {_mostrar(carpeta)}"
    carpeta_voz = os.path.join(carpeta, "voz")
    encontradas = descubrir(carpeta_voz) if _isdir(carpeta_voz) else []
    if not encontradas:
        return _err(falta)

    escenas = []
    for n, ruta in encontradas:
        mostrada_escena = _ruta(base, "voz", f"escena-{n}.json")
        try:
            with open(ruta, "rb") as f:
                data = json.loads(f.read().decode("utf-8"))
            palabras = _validar(data)
        except (OSError, ValueError, RecursionError, Invalida):
            return _err(
                f"{mostrada_escena} no tiene tiempos por palabra válidos:"
                f" ejecuta atta-video video voz {_mostrar(base)}"
            )
        if palabras is None:
            return _err(falta)
        escenas.append((n, {"bocas": linea_de_bocas(palabras)}))

    error = _escribir(carpeta_voz, _ruta(base, "voz"), escenas)
    if error:
        return _err(error)
    total = len(escenas)
    unidad = "escena" if total == 1 else "escenas"
    print(f"Bocas: {total} {unidad}")
    return 0
