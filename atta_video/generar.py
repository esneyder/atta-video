"""`personaje generar`: generate a mouth or hand sheet with the saved style.

The API key is only read from RECRAFT_API_KEY and only sent in the
unredirected `Authorization` header of the generation request; the download
of the resulting SVG carries no key. Every local check runs before the
network, and the sheet is published without overwriting any existing file.
"""

import errno
import http.client
import json
import os
import shlex
import socket
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request

from atta_video import bocas, estilo
from atta_video.personaje import _load
from atta_video.video_nuevo import _consejo, _mostrar, _motivo

TIPOS = ("bocas", "manos")
# https://www.recraft.ai/docs/api-reference/endpoints#generate-image: JSON
# body with `prompt`, `style_id`, `model` and `response_format`; the answer
# is {"data": [{"url": ...}]}. Models ending in `_vector` return SVG and the
# V4 Styles line (https://www.recraft.ai/docs/api-reference/styles) requires
# a `style_id` used with the same model it was created with (estilo.MODELO).
URL = "https://external.api.recraft.ai/v1/images/generations"
MAX_HOJA = bocas.MAX_BYTES
# Whole-download deadline (seconds) and read size for the SVG.
PLAZO_DESCARGA = 2 * estilo.TIMEOUT
TROZO = 64 * 1024
MAX_MENSAJE = 300
# 4xx codes a bad or mismatched style_id can cause; only these suggest
# recreating the style.
CODIGOS_ESTILO = (400, 404, 422)
# Errors of a file system without hard links; publishing falls back to an
# exclusive create, which never replaces a file either.
SIN_ENLACES = frozenset(
    getattr(errno, nombre)
    for nombre in ("EPERM", "ENOTSUP", "EOPNOTSUPP", "ENOSYS", "EXDEV")
    if hasattr(errno, nombre)
)
REVISA = estilo.REVISA
CREDITOS = f"la hoja pudo costar créditos; {REVISA}"
PROMPTS = {
    "bocas": (
        "Lip sync mouth sheet for a cartoon character: exactly 10 separate"
        " mouth shapes arranged in 2 rows of 5, evenly spaced, not touching"
        " each other, flat vector art on a transparent background. Top row,"
        " left to right: A, E, I, O, U. Bottom row, left to right:"
        " MBP, FV, L, S, R. The 10 mouths are separate shapes, never joined."
        " Mouths only, no face, no text, no labels, no numbers."
    ),
    "manos": (
        "Hand sheet for a cartoon character: separate hand poses (open palm,"
        " fist, pointing, thumbs up, waving, holding) arranged in a grid,"
        " evenly spaced, not touching each other, flat vector art on a"
        " transparent background. Hands only, no text, no labels."
    ),
}


class GenerarError(Exception):
    """A user-facing error line; the command exits with code 1."""


def _carpeta(personaje):
    carpeta = personaje.rstrip("/") or personaje
    return _mostrar(carpeta.replace(os.sep, "/"))


def _comprobar(tipo, personaje):
    """Run every local check; return (style id, key)."""
    if tipo not in TIPOS:
        raise GenerarError("Usa bocas o manos")
    if not estilo._isdir(personaje):
        raise GenerarError(
            f"La carpeta {_mostrar(personaje)} no existe: revisa la ruta y"
            " vuelve a ejecutar"
        )
    data, error = _load(personaje)
    if error:
        raise GenerarError(error)
    ident = estilo._estilo_actual(data)
    if not isinstance(ident, str) or not ident:
        nombre = os.path.basename(personaje.rstrip("/")) or personaje
        carpeta = _carpeta(personaje)
        raise GenerarError(
            f"El personaje {_mostrar(nombre)} no tiene estilo de Recraft."
            f" Créalo con: atta-video personaje estilo {carpeta} <imágenes>"
        )
    clave = os.environ.get(estilo.CLAVE, "")
    if not clave:
        raise GenerarError(
            f"Falta {estilo.CLAVE}. Créala en tu cuenta de Recraft y"
            " expórtala antes de ejecutar"
        )
    if not estilo._clave_valida(clave):
        raise GenerarError(
            f"{estilo.CLAVE} no es válida: tiene saltos de línea u otros"
            " caracteres no permitidos; cópiala de nuevo de tu cuenta de"
            " Recraft y expórtala antes de ejecutar"
        )
    return ident, clave


def _peticion(tipo, ident, clave):
    cuerpo = json.dumps({
        "prompt": PROMPTS[tipo],
        "style_id": ident,
        "model": estilo.MODELO,
        "n": 1,
        "response_format": "url",
    }).encode("utf-8")
    req = Request(
        URL,
        data=cuerpo,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    # Unredirected: urllib never copies it to a redirect target.
    req.add_unredirected_header("Authorization", f"Bearer {clave}")
    return req


def _es_timeout(exc):
    return isinstance(exc, socket.timeout) or isinstance(
        getattr(exc, "reason", None), socket.timeout
    )


def _mensaje_recraft(cuerpo, clave):
    """The text message of a Recraft error body, or None."""
    try:
        data = json.loads(cuerpo.decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    mensaje = data.get("message")
    error = data.get("error")
    if not isinstance(mensaje, str) and isinstance(error, dict):
        mensaje = error.get("message")
    if not isinstance(mensaje, str) and isinstance(error, str):
        mensaje = error
    if not isinstance(mensaje, str) or not mensaje.strip():
        return None
    oculto = "el mensaje de Recraft contenía tu clave y no se muestra"
    if clave in mensaje:
        return oculto
    mensaje = " ".join(mensaje.split())
    mensaje = "".join(c for c in mensaje if c.isprintable())
    # Cleaning may join a key split by invisible characters: check the whole
    # cleaned text before cutting it, so no key prefix survives the cut.
    if clave in mensaje or clave in "".join(mensaje.split()):
        return oculto
    if len(mensaje) > MAX_MENSAJE:
        mensaje = mensaje[:MAX_MENSAJE] + "…"
    mensaje = _mostrar(mensaje)
    # And the final text, the one that is printed.
    if clave in mensaje or clave in "".join(mensaje.split()):
        return oculto
    return mensaje


def _error_http(exc, clave, personaje):
    try:
        cuerpo = exc.read(estilo.MAX_RESPUESTA + 1) if exc.fp else b""
    except (OSError, http.client.HTTPException, ValueError):
        cuerpo = b""
    finally:
        exc.close()
    if 500 <= exc.code < 600:
        # The request was sent: Recraft may have charged for it.
        return f"Recraft respondió {exc.code}: es un fallo de Recraft; {CREDITOS}"
    mensaje = None
    if 400 <= exc.code < 500 and len(cuerpo) <= estilo.MAX_RESPUESTA:
        mensaje = _mensaje_recraft(cuerpo, clave)
    if mensaje is None:
        return (
            f"Recraft respondió {exc.code}: revisa {estilo.CLAVE} y tus"
            " créditos"
        )
    rechazo = f"Recraft rechazó la solicitud: {mensaje}"
    if exc.code not in CODIGOS_ESTILO:
        # Key, credits or rate limits: a new style would not help.
        return rechazo
    # A style created before both commands shared estilo.MODELO may not match
    # the vector model; the next step is recreating it.
    punto = "" if mensaje.endswith((".", "!", "?", "…")) else "."
    return (
        f"{rechazo}{punto} Si el estilo se creó"
        " con una versión anterior, recréalo con: atta-video personaje estilo"
        f" {_carpeta(personaje)} <imágenes> --reemplazar"
    )


def _generar(tipo, ident, clave, personaje):
    """Ask Recraft for the sheet; return the download URL."""
    error = None
    try:
        resp = estilo.urlopen(_peticion(tipo, ident, clave), timeout=estilo.TIMEOUT)
    except HTTPError as exc:
        # Only a bounded, sanitized message of the body is ever shown.
        error = _error_http(exc, clave, personaje)
    except (URLError, OSError, http.client.HTTPException, ValueError) as exc:
        if _es_timeout(exc):
            error = (
                "Recraft no respondió a tiempo: la hoja puede haberse"
                f" generado y costado créditos; {REVISA}"
            )
        else:
            error = (
                "No se pudo conectar con Recraft: revisa la red y vuelve a"
                " ejecutar"
            )
    if error:
        raise GenerarError(error)
    try:
        with resp:
            respuesta = resp.read(estilo.MAX_RESPUESTA + 1)
    except (OSError, http.client.HTTPException, ValueError):
        error = (
            "Se perdió la conexión al leer la respuesta de Recraft: la hoja"
            f" puede haberse generado y costado créditos; {REVISA}"
        )
    if error:
        raise GenerarError(error)
    url = _url_valida(respuesta, clave)
    if url is None:
        raise GenerarError(
            "Recraft no devolvió la hoja: la respuesta no trae una URL https"
            f" válida; la hoja puede haber costado créditos; {REVISA}"
        )
    return url


def _url_valida(respuesta, clave):
    if len(respuesta) > estilo.MAX_RESPUESTA:
        return None
    try:
        data = json.loads(respuesta.decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    lista = data.get("data") if isinstance(data, dict) else None
    primera = lista[0] if isinstance(lista, list) and lista else None
    url = primera.get("url") if isinstance(primera, dict) else None
    if not isinstance(url, str) or not url.isprintable() or clave in url:
        return None
    try:
        partes = urlsplit(url)
    except ValueError:
        return None
    if partes.scheme != "https" or not partes.hostname:
        return None
    return url


def _descargar(url):
    """Download the SVG without the key and without redirects."""
    req = Request(url, headers={"Accept": "image/svg+xml"}, method="GET")
    fallo = GenerarError(
        "No se pudo descargar la hoja de Recraft: la hoja se generó y pudo"
        f" costar créditos; {REVISA}"
    )
    try:
        resp = estilo.urlopen(req, timeout=estilo.TIMEOUT)
    except HTTPError as exc:
        exc.close()
        raise fallo from None
    except (URLError, OSError, http.client.HTTPException, ValueError):
        raise fallo from None
    # TIMEOUT bounds each read; PLAZO_DESCARGA bounds the whole download,
    # so a server that trickles bytes cannot stretch it out.
    limite = time.monotonic() + PLAZO_DESCARGA
    partes = []
    total = 0
    try:
        with resp:
            while total <= MAX_HOJA:
                trozo = resp.read(min(TROZO, MAX_HOJA + 1 - total))
                if not trozo:
                    break
                partes.append(trozo)
                total += len(trozo)
                if time.monotonic() > limite:
                    raise fallo
    except (OSError, http.client.HTTPException, ValueError):
        raise fallo from None
    return b"".join(partes)


def _validar(tipo, datos, clave):
    """Run the same chain as `personaje bocas`; return an error reason."""
    if clave.encode("latin-1") in datos:
        return "contiene tu clave"
    try:
        try:
            raiz = bocas.parsear_hoja(datos)
            formas = bocas.listar_formas(raiz)
            if tipo == "bocas":
                asignadas = bocas.asignar_nombres(bocas.agrupar(formas))
                bocas.construir_svgs(raiz, asignadas)
            elif not formas:
                return "no tiene formas dibujables"
        except bocas.BocasError as exc:
            return str(exc)
        except bocas._Unsupported as exc:
            return f"usa {exc} no soportado"
    except RecursionError:
        return "demasiado anidada"
    return None


def _umask():
    actual = os.umask(0)
    os.umask(actual)
    return actual


def _escribir_exclusivo(final, datos):
    """Create `final` with `datos`; never replace an existing file."""
    f = open(final, "xb")
    try:
        # The buffered data reaches the disk on flush/close: both stay inside
        # the cleanup so a failed close never leaves a truncated sheet.
        with f:
            f.write(datos)
            f.flush()
    except BaseException:
        try:
            os.remove(final)
        except OSError:
            pass
        raise
    # Published and complete: a chmod failure must not turn it into an error.
    try:
        os.chmod(final, 0o666 & ~_umask())
    except OSError:
        pass


def _publicar(personaje, tipo, datos):
    """Write a temp file in generado/ and link it to the first free N."""
    destino = os.path.join(personaje, "generado")
    creada = False
    tmp = None
    try:
        # Another run may create generado/, or remove it while empty, at
        # any moment: tolerate both instead of failing a paid sheet.
        for intento in range(3):
            if not os.path.isdir(destino):
                try:
                    os.mkdir(destino)
                    creada = True
                except FileExistsError:
                    pass
            try:
                fd, tmp = tempfile.mkstemp(
                    dir=destino, prefix=".atta-", suffix=".tmp"
                )
                break
            except FileNotFoundError:
                if intento == 2:
                    raise
        with os.fdopen(fd, "wb") as f:
            f.write(datos)
        os.chmod(tmp, 0o666 & ~_umask())
        n = 1
        while True:
            final = os.path.join(destino, f"{tipo}-{n}.svg")
            if not os.path.lexists(final):
                try:
                    # link never replaces: a file created meanwhile wins.
                    os.link(tmp, final)
                    break
                except FileExistsError:
                    pass
                except OSError as exc:
                    if exc.errno not in SIN_ENLACES:
                        raise
                    try:
                        _escribir_exclusivo(final, datos)
                        break
                    except FileExistsError:
                        pass
            n += 1
    except BaseException as exc:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        if creada:
            try:
                if not os.listdir(destino):
                    os.rmdir(destino)
            except OSError:
                pass
        if not isinstance(exc, OSError):
            raise
        raise GenerarError(
            f"No se pudo escribir {_carpeta(personaje)}/generado:"
            f" {_motivo(exc)}; {_consejo(exc)} y vuelve a ejecutar. La hoja"
            " se generó y pudo costar créditos"
        ) from None
    # Published and paid for: a temp file that cannot be removed must not
    # turn the success into an error (a rerun would pay again).
    try:
        os.remove(tmp)
    except OSError:
        pass
    return n


def generar_parte(tipo, personaje):
    """Generate the sheet; return the shown path or raise GenerarError."""
    ident, clave = _comprobar(tipo, personaje)
    url = _generar(tipo, ident, clave, personaje)
    datos = _descargar(url)
    if len(datos) > MAX_HOJA:
        motivo = "pesa más de 10 MB"
    else:
        motivo = _validar(tipo, datos, clave)
    if motivo is not None:
        if clave in motivo:
            motivo = "contiene tu clave"
        raise GenerarError(
            f"Recraft no devolvió una hoja SVG válida: {_mostrar(motivo)};"
            f" {CREDITOS}"
        )
    n = _publicar(personaje, tipo, datos)
    return f"{_carpeta(personaje)}/generado/{tipo}-{n}.svg"


def mensaje_exito(personaje, ruta):
    # Quoted so the hint can be copied as is; plain paths stay unchanged.
    return (
        f"Hoja generada: {ruta}. Recórtala con: atta-video personaje bocas"
        f" {shlex.quote(_carpeta(personaje))} {shlex.quote(ruta)}"
    )
