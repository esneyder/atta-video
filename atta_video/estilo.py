"""`personaje estilo`: create a Recraft style from 1 to 5 reference images.

The API key is only read from RECRAFT_API_KEY and only sent in the
`Authorization` header, which is never copied to a redirect: it never reaches
files, output or error messages. Every check runs before the network call.
"""

import http.client
import json
import os
import stat
import tempfile
import uuid
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from atta_video.personaje import _load
from atta_video.video_nuevo import _mostrar, _motivo

CLAVE = "RECRAFT_API_KEY"
# https://www.recraft.ai/docs/api-reference/endpoints#create-style: multipart
# files under any field name; `model` defaults to recraftv4_styles.
URL = "https://external.api.recraft.ai/v1/styles"
# A style must be used with the model it was created with
# (https://www.recraft.ai/docs/api-reference/styles): `personaje estilo` and
# `personaje generar` both use this vector model so the SVG sheets match.
MODELO = "recraftv4_styles_vector"
TIMEOUT = 60
MIN_IMAGENES = 1
MAX_IMAGENES = 5
MAX_IMAGEN = 5 * 1024 * 1024
MAX_RESPUESTA = 64 * 1024
MAX_ID = 200
TIPOS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
REVISA = "revísalo en tu cuenta de Recraft antes de volver a ejecutar"


class EstiloError(Exception):
    """A user-facing error line; the command exits with code 1."""


class _SinRedireccion(HTTPRedirectHandler):
    """Refuse redirects: a 3xx comes back as HTTPError, never re-sent."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = build_opener(_SinRedireccion)


def _abrir(req, timeout):
    return _OPENER.open(req, timeout=timeout)


urlopen = _abrir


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


def _extension(ruta):
    return os.path.splitext(ruta)[1].lower()


def _leer_imagen(ruta):
    mostrada = _mostrar(ruta)
    if not _isfile(ruta):
        raise EstiloError(
            f"No se encontró la imagen {mostrada}:"
            " revisa la ruta y vuelve a ejecutar"
        )
    if _extension(ruta) not in TIPOS:
        raise EstiloError(
            f"La imagen {mostrada} no es PNG ni JPG:"
            " usa un archivo .png, .jpg o .jpeg"
        )
    grande = EstiloError(
        f"La imagen {mostrada} pesa más de 5 MB: redúcela y vuelve a ejecutar"
    )
    try:
        if os.path.getsize(ruta) > MAX_IMAGEN:
            raise grande
        with open(ruta, "rb") as f:
            datos = f.read(MAX_IMAGEN + 1)
    except OSError as exc:
        raise EstiloError(
            f"No se pudo leer la imagen {mostrada}: {_motivo(exc)};"
            " revisa los permisos y vuelve a ejecutar"
        ) from None
    if len(datos) > MAX_IMAGEN:
        raise grande
    return datos


def _multipart(imagenes):
    """Return (content type, body) with the images as file1..fileN."""
    boundary = uuid.uuid4().hex
    partes = [
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="model"\r\n\r\n'
        f"{MODELO}\r\n".encode("ascii")
    ]
    for n, (extension, datos) in enumerate(imagenes, start=1):
        # A fixed filename: the user's path never reaches the headers.
        partes.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file{n}";'
            f' filename="imagen{n}{extension}"\r\n'
            f"Content-Type: {TIPOS[extension]}\r\n\r\n".encode("ascii")
            + datos
            + b"\r\n"
        )
    partes.append(f"--{boundary}--\r\n".encode("ascii"))
    return f"multipart/form-data; boundary={boundary}", b"".join(partes)


def _peticion(imagenes, clave):
    tipo, cuerpo = _multipart(imagenes)
    req = Request(
        URL,
        data=cuerpo,
        headers={"Content-Type": tipo, "Accept": "application/json"},
        method="POST",
    )
    # Unredirected: urllib never copies it to a redirect target.
    req.add_unredirected_header("Authorization", f"Bearer {clave}")
    return req


def _id_valido(respuesta, clave):
    if len(respuesta) > MAX_RESPUESTA:
        return None
    try:
        data = json.loads(respuesta.decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    ident = data.get("id") if isinstance(data, dict) else None
    if (
        not isinstance(ident, str)
        or not 0 < len(ident) <= MAX_ID
        or not ident.isprintable()
        or clave in ident
    ):
        return None
    return ident


def _recraft(imagenes, clave):
    req = _peticion(imagenes, clave)
    error = None
    try:
        resp = urlopen(req, timeout=TIMEOUT)
    except HTTPError as exc:
        # Never echo the body or headers: they may contain the key.
        error = f"Recraft respondió {exc.code}: revisa {CLAVE} y tus créditos"
        exc.close()
    except (URLError, OSError, http.client.HTTPException, ValueError):
        error = (
            "No se pudo conectar con Recraft: revisa la red y vuelve a ejecutar"
        )
    if error:
        raise EstiloError(error)
    try:
        with resp:
            respuesta = resp.read(MAX_RESPUESTA + 1)
    except (OSError, http.client.HTTPException, ValueError):
        # The request was sent: the style may exist and may have cost credits.
        error = (
            "Se perdió la conexión al leer la respuesta de Recraft: el estilo"
            f" puede haberse creado y costado créditos; {REVISA}"
        )
    if error:
        raise EstiloError(error)
    ident = _id_valido(respuesta, clave)
    if ident is None:
        raise EstiloError(
            "Recraft no devolvió un id de estilo válido: el estilo puede"
            f" haberse creado y costado créditos; {REVISA}"
        )
    return ident


def _sin_guardar(personaje, ident, motivo):
    """The style exists in Recraft: the error keeps its id visible."""
    carpeta = personaje.rstrip("/") or personaje
    pista = json.dumps(ident, ensure_ascii=False)
    return EstiloError(
        f"Se creó el estilo de Recraft {ident}, pero no se pudo escribir"
        f" {_mostrar(carpeta)}/personaje.json: {motivo}; añade"
        f' "estilo_recraft": {pista} a personaje.json a mano'
    )


def _guardar(personaje, data, ident):
    """Replace personaje.json atomically; the temp file never outlives us."""
    final = os.path.join(personaje, "personaje.json")
    texto = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    tmp = None
    try:
        modo = stat.S_IMODE(os.stat(final).st_mode)
        fd, tmp = tempfile.mkstemp(dir=personaje, prefix=".atta-", suffix=".tmp")
        with os.fdopen(fd, "wb") as f:
            f.write(texto.encode("utf-8"))
        os.chmod(tmp, modo)
        os.replace(tmp, final)
        tmp = None
    except BaseException as exc:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        if not isinstance(exc, OSError):
            raise
        raise _sin_guardar(personaje, ident, _motivo(exc)) from None


def _clave_valida(clave):
    """A key with control or non-latin-1 characters cannot be a header."""
    try:
        clave.encode("latin-1")
    except UnicodeEncodeError:
        return False
    return clave.isprintable()


def _estilo_actual(data):
    """The saved style id, or None when the field is missing or empty."""
    actual = data.get("estilo_recraft")
    return None if actual in (None, "") else actual


def mostrar_id(ident):
    if isinstance(ident, str):
        return _mostrar(ident)
    return json.dumps(ident, ensure_ascii=False)


def crear_estilo(personaje, imagenes, reemplazar=False):
    """Create the Recraft style and save its id.

    Return (new id, replaced id or None) or raise EstiloError. Without
    `reemplazar`, a saved style stops the command before any network call.
    """
    if not MIN_IMAGENES <= len(imagenes) <= MAX_IMAGENES:
        raise EstiloError("Usa de 1 a 5 imágenes de referencia")
    clave = os.environ.get(CLAVE, "")
    if not clave:
        raise EstiloError(
            f"Falta {CLAVE}. Créala en tu cuenta de Recraft y expórtala"
            " antes de ejecutar"
        )
    if not _clave_valida(clave):
        raise EstiloError(
            f"{CLAVE} no es válida: tiene saltos de línea u otros caracteres"
            " no permitidos; cópiala de nuevo de tu cuenta de Recraft y"
            " expórtala antes de ejecutar"
        )
    if not _isdir(personaje):
        raise EstiloError(f"La carpeta {_mostrar(personaje)} no existe")
    data, error = _load(personaje)
    if error:
        raise EstiloError(error)
    actual = _estilo_actual(data)
    if actual is not None and not reemplazar:
        nombre = os.path.basename(personaje.rstrip("/")) or personaje
        raise EstiloError(
            f"El personaje {_mostrar(nombre)} ya tiene estilo de Recraft"
            f" ({mostrar_id(actual)}). Usa --reemplazar para crear uno nuevo"
        )
    leidas = [(_extension(ruta), _leer_imagen(ruta)) for ruta in imagenes]
    ident = _recraft(leidas, clave)
    # Re-read after the upload: keep any edit made while Recraft answered.
    data, error = _load(personaje)
    if error:
        raise _sin_guardar(
            personaje, ident, "cambió durante la llamada y ya no se puede leer"
        )
    anterior = _estilo_actual(data)
    if anterior is not None and not reemplazar:
        # Saved by someone else while Recraft answered: never overwrite it.
        pista = json.dumps(ident, ensure_ascii=False)
        raise EstiloError(
            f"Se creó el estilo de Recraft {ident}, pero personaje.json ya"
            f" tiene otro estilo de Recraft ({mostrar_id(anterior)}) guardado"
            " durante la llamada y no se cambió; para usar el nuevo, pon"
            f' "estilo_recraft": {pista} en personaje.json a mano'
        )
    data["estilo_recraft"] = ident
    _guardar(personaje, data, ident)
    return ident, anterior
