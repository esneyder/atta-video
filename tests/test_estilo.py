import contextlib
import errno
import http.client
import http.server
import io
import json
import os
import shutil
import socket
import tempfile
import threading
import unittest
from unittest import mock
from urllib.error import HTTPError, URLError

from atta_video import estilo
from atta_video.cli import main

SECRET = "rk-test-9f3c1e7a-SECRETO-unico-42"
STYLE_ID = "229b2a75-05e4-4580-85f9-b47ee521a00d"
FALTA_CLAVE = (
    "Falta RECRAFT_API_KEY. Créala en tu cuenta de Recraft y expórtala"
    " antes de ejecutar\n"
)
CONTEO = "Usa de 1 a 5 imágenes de referencia\n"
PNG = b"\x89PNG\r\n\x1a\nfake-png-"
JPG = b"\xff\xd8\xff\xe0fake-jpg-"
ORIGINAL = {
    "nombre": "Luna",
    "poses": [{"nombre": "frente", "archivo": "poses/frente.svg"}],
    "voz": "abc123",
    "ojos_cerrados": "ojos.svg",
}


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class FakeRecraft:
    def __init__(self, body=None, error=None):
        self.requests = []
        self.body = (
            json.dumps({"id": STYLE_ID, "style": "any"}).encode("utf-8")
            if body is None else body
        )
        self.error = error

    def urlopen(self, req, timeout=None):
        self.requests.append((req, timeout))
        if self.error is not None:
            raise self.error
        return io.BytesIO(self.body)


def _partes_crudas(req):
    """Yield (headers text, bytes) for each part of a multipart body."""
    tipo = req.get_header("Content-type")
    boundary = tipo.split("boundary=", 1)[1].encode("ascii")
    for parte in req.data.split(b"--" + boundary)[1:]:
        if parte.startswith(b"--"):
            break
        cabeceras, _, cuerpo = parte[2:].partition(b"\r\n\r\n")
        yield cabeceras.decode("utf-8"), cuerpo[:-2]


def partes(req):
    """Return {field name: (filename, content type, bytes)} of the file parts."""
    resultado = {}
    for texto, cuerpo in _partes_crudas(req):
        if 'filename="' not in texto:
            continue
        nombre = texto.split('name="', 1)[1].split('"', 1)[0]
        archivo = texto.split('filename="', 1)[1].split('"', 1)[0]
        ctype = texto.split("Content-Type: ", 1)[1].split("\r\n", 1)[0]
        resultado[nombre] = (archivo, ctype, cuerpo)
    return resultado


def campos(req):
    """Return {field name: text} of the non-file parts of a multipart body."""
    resultado = {}
    for texto, cuerpo in _partes_crudas(req):
        if 'filename="' in texto:
            continue
        nombre = texto.split('name="', 1)[1].split('"', 1)[0]
        resultado[nombre] = cuerpo.decode("utf-8")
    return resultado


class EstiloBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="atta-estilo-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.luna = os.path.join(self.tmp, "luna")
        os.mkdir(self.luna)
        self.json = os.path.join(self.luna, "personaje.json")
        self.original = (json.dumps(ORIGINAL, indent=2) + "\n").encode("utf-8")
        with open(self.json, "wb") as f:
            f.write(self.original)
        self.fake = FakeRecraft()
        patcher = mock.patch.object(estilo, "urlopen", self.fake.urlopen)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {"RECRAFT_API_KEY": SECRET})
        env.start()
        self.addCleanup(env.stop)

    def imagen(self, nombre, datos=PNG):
        ruta = os.path.join(self.tmp, nombre)
        with open(ruta, "wb") as f:
            f.write(datos + nombre.encode("utf-8"))
        return ruta

    def imagenes(self, n):
        return [self.imagen(f"ref{i}.png") for i in range(1, n + 1)]

    def leer_json(self):
        with open(self.json, "rb") as f:
            return f.read()

    def assert_sin_cambios(self):
        self.assertEqual(self.leer_json(), self.original)
        restos = [n for n in os.listdir(self.luna) if n != "personaje.json"]
        self.assertEqual(restos, [])

    def assert_sin_clave(self, out, err):
        self.assertNotIn(SECRET, out)
        self.assertNotIn(SECRET, err)
        for raiz, _, archivos in os.walk(self.tmp):
            for nombre in archivos:
                with open(os.path.join(raiz, nombre), "rb") as f:
                    self.assertNotIn(SECRET.encode("utf-8"), f.read(), nombre)

    def assert_error(self, argv, mensaje, llamadas=0):
        code, out, err = run(argv)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, mensaje)
        self.assertNotIn("Traceback", err)
        self.assertEqual(len(self.fake.requests), llamadas)
        self.assert_sin_cambios()
        self.assert_sin_clave(out, err)
        return err


class ExitoTest(EstiloBase):
    def test_tres_imagenes_crea_y_guarda_el_estilo(self):
        refs = self.imagenes(3)
        code, out, err = run(["personaje", "estilo", self.luna] + refs)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"Estilo de Recraft creado: {STYLE_ID}\n")
        with open(self.json, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["estilo_recraft"], STYLE_ID)
        self.assertEqual(list(data), list(ORIGINAL) + ["estilo_recraft"])
        for clave, valor in ORIGINAL.items():
            self.assertEqual(data[clave], valor)
        self.assertEqual(sorted(os.listdir(self.luna)), ["personaje.json"])

        self.assertEqual(len(self.fake.requests), 1)
        req, timeout = self.fake.requests[0]
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.full_url, "https://external.api.recraft.ai/v1/styles")
        self.assertEqual(timeout, estilo.TIMEOUT)
        self.assertEqual(req.get_header("Authorization"), f"Bearer {SECRET}")
        # Unredirected: urllib never copies it to a redirect target.
        self.assertNotIn("Authorization", req.headers)
        enviados = partes(req)
        self.assertEqual(sorted(enviados), ["file1", "file2", "file3"])
        for i, ruta in enumerate(refs, start=1):
            with open(ruta, "rb") as f:
                self.assertEqual(enviados[f"file{i}"][2], f.read())
            self.assertEqual(enviados[f"file{i}"][1], "image/png")
        self.assert_sin_clave(out, err)

    def test_crea_el_estilo_con_el_modelo_vectorial_de_generar(self):
        code, _, err = run(["personaje", "estilo", self.luna] + self.imagenes(1))
        self.assertEqual((code, err), (0, ""))
        req, _ = self.fake.requests[0]
        self.assertEqual(campos(req), {"model": "recraftv4_styles_vector"})
        self.assertEqual(estilo.MODELO, "recraftv4_styles_vector")

    def test_cinco_imagenes_y_jpg(self):
        refs = self.imagenes(3) + [
            self.imagen("a.jpg", JPG), self.imagen("b.JPEG", JPG)
        ]
        code, out, err = run(["personaje", "estilo", self.luna] + refs)
        self.assertEqual((code, out, err),
                         (0, f"Estilo de Recraft creado: {STYLE_ID}\n", ""))
        enviados = partes(self.fake.requests[0][0])
        self.assertEqual(len(enviados), 5)
        self.assertEqual(enviados["file4"][1], "image/jpeg")
        self.assertEqual(enviados["file5"][1], "image/jpeg")

    def test_una_imagen_y_nombre_con_comillas_no_rompe_el_multipart(self):
        ref = self.imagen('raro"\r\nX: y.png')
        code, out, _ = run(["personaje", "estilo", self.luna, ref])
        self.assertEqual(code, 0)
        enviados = partes(self.fake.requests[0][0])
        self.assertEqual(list(enviados), ["file1"])
        self.assertNotIn('"', enviados["file1"][0])
        self.assertNotIn("\n", enviados["file1"][0])

    def test_imagen_de_exactamente_5_mb_se_acepta(self):
        ruta = os.path.join(self.tmp, "grande.png")
        with open(ruta, "wb") as f:
            f.truncate(estilo.MAX_IMAGEN)
        code, _, err = run(["personaje", "estilo", self.luna, ruta])
        self.assertEqual((code, err), (0, ""))

    def test_crear_estilo_devuelve_el_id(self):
        self.assertEqual(
            estilo.crear_estilo(self.luna, self.imagenes(1)), (STYLE_ID, None)
        )


VIEJO = "viejo-1b2c"
YA_TIENE = (
    f"El personaje luna ya tiene estilo de Recraft ({VIEJO})."
    " Usa --reemplazar para crear uno nuevo\n"
)


class ReemplazarTest(EstiloBase):
    def con_estilo(self, valor=VIEJO):
        data = dict(ORIGINAL)
        data["estilo_recraft"] = valor
        data["extra"] = 1
        self.original = (json.dumps(data, indent=2) + "\n").encode("utf-8")
        with open(self.json, "wb") as f:
            f.write(self.original)
        return data

    def test_sin_reemplazar_se_detiene_antes_de_llamar(self):
        self.con_estilo()
        code, out, err = run(
            ["personaje", "estilo", self.luna] + self.imagenes(3)
        )
        self.assertEqual((code, out, err), (1, "", YA_TIENE))
        self.assertEqual(self.fake.requests, [])
        self.assert_sin_cambios()
        self.assert_sin_clave(out, err)

    def test_sin_reemplazar_no_lee_las_imagenes(self):
        self.con_estilo()
        code, out, err = run(["personaje", "estilo", self.luna, "/no/existe.png"])
        self.assertEqual((code, out, err), (1, "", YA_TIENE))
        self.assertEqual(self.fake.requests, [])

    def test_con_reemplazar_reemplaza_y_muestra_el_anterior(self):
        data = self.con_estilo()
        for argv in (
            ["personaje", "estilo", self.luna, "--reemplazar"],
            ["personaje", "estilo", "--reemplazar", self.luna],
        ):
            with self.subTest(argv=argv):
                with open(self.json, "wb") as f:
                    f.write(self.original)
                self.fake.requests.clear()
                code, out, err = run(argv + self.imagenes(1))
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(
                    out,
                    f"Estilo de Recraft creado: {STYLE_ID}"
                    f" (reemplaza a {VIEJO})\n",
                )
                self.assertEqual(len(self.fake.requests), 1)
                with open(self.json, encoding="utf-8") as f:
                    nuevo = json.load(f)
                self.assertEqual(nuevo, dict(data, estilo_recraft=STYLE_ID))
                self.assertEqual(list(nuevo), list(data))
                self.assertEqual(sorted(os.listdir(self.luna)), ["personaje.json"])
                self.assert_sin_clave(out, err)

    def test_reemplazar_sin_estilo_previo_crea_sin_aviso(self):
        code, out, err = run(
            ["personaje", "estilo", "--reemplazar", self.luna] + self.imagenes(1)
        )
        self.assertEqual(
            (code, out, err), (0, f"Estilo de Recraft creado: {STYLE_ID}\n", "")
        )

    def test_estilo_vacio_o_nulo_no_cuenta(self):
        for valor in ("", None):
            with self.subTest(valor=valor):
                self.con_estilo(valor)
                code, out, err = run(
                    ["personaje", "estilo", self.luna] + self.imagenes(1)
                )
                self.assertEqual(
                    (code, out, err),
                    (0, f"Estilo de Recraft creado: {STYLE_ID}\n", ""),
                )

    def test_id_anterior_con_salto_de_linea_queda_en_una_linea(self):
        self.con_estilo("a\nb")
        code, out, err = run(
            ["personaje", "estilo", self.luna] + self.imagenes(1)
        )
        self.assertEqual(code, 1)
        self.assertEqual(err.count("\n"), 1)
        self.assertIn("('a\\nb')", err)
        self.assertEqual(self.fake.requests, [])

    def test_estilo_guardado_durante_la_llamada_no_se_pisa(self):
        original_urlopen = self.fake.urlopen

        def guarda_otro_y_responde(req, timeout=None):
            self.con_estilo()
            return original_urlopen(req, timeout)

        with mock.patch.object(estilo, "urlopen", guarda_otro_y_responde):
            code, out, err = run(
                ["personaje", "estilo", self.luna] + self.imagenes(1)
            )
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(
            err,
            f"Se creó el estilo de Recraft {STYLE_ID}, pero personaje.json"
            f" ya tiene otro estilo de Recraft ({VIEJO}) guardado durante la"
            " llamada y no se cambió; para usar el nuevo, pon"
            f' "estilo_recraft": "{STYLE_ID}" en personaje.json a mano\n',
        )
        self.assert_sin_cambios()
        self.assert_sin_clave(out, err)


class ClaveTest(EstiloBase):
    def test_sin_clave(self):
        del os.environ["RECRAFT_API_KEY"]
        self.assert_error(
            ["personaje", "estilo", self.luna] + self.imagenes(3), FALTA_CLAVE
        )

    def test_clave_vacia(self):
        os.environ["RECRAFT_API_KEY"] = ""
        self.assert_error(
            ["personaje", "estilo", self.luna] + self.imagenes(3), FALTA_CLAVE
        )

    def test_clave_antes_que_el_personaje(self):
        del os.environ["RECRAFT_API_KEY"]
        self.assert_error(
            ["personaje", "estilo", os.path.join(self.tmp, "no")]
            + self.imagenes(1),
            FALTA_CLAVE,
        )


class ConteoTest(EstiloBase):
    def test_sin_imagenes(self):
        self.assert_error(["personaje", "estilo", self.luna], CONTEO)

    def test_seis_imagenes(self):
        self.assert_error(
            ["personaje", "estilo", self.luna] + self.imagenes(6), CONTEO
        )

    def test_conteo_antes_que_la_clave(self):
        del os.environ["RECRAFT_API_KEY"]
        self.assert_error(["personaje", "estilo", self.luna], CONTEO)
        self.assert_error(
            ["personaje", "estilo", self.luna] + self.imagenes(6), CONTEO
        )


class PersonajeTest(EstiloBase):
    def test_carpeta_inexistente(self):
        ruta = os.path.join(self.tmp, "no")
        self.assert_error(
            ["personaje", "estilo", ruta] + self.imagenes(1),
            f"La carpeta {ruta} no existe\n",
        )

    def test_carpeta_con_nul_o_vacia(self):
        for ruta, mostrada in (("lu\x00na", "'lu\\x00na'"), ("", '""')):
            with self.subTest(ruta=ruta):
                self.assert_error(
                    ["personaje", "estilo", ruta] + self.imagenes(1),
                    f"La carpeta {mostrada} no existe\n",
                )

    def test_sin_personaje_json(self):
        os.remove(self.json)
        code, out, err = run(["personaje", "estilo", self.luna] + self.imagenes(1))
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, f"Falta personaje.json en {self.luna}\n")
        self.assertEqual(self.fake.requests, [])
        self.assertFalse(os.path.exists(self.json))

    def test_json_invalido_o_no_objeto(self):
        for contenido, mensaje in (
            (b"{no", "personaje.json no es JSON válido"),
            (b"[1, 2]", "personaje.json debe ser un objeto JSON"),
        ):
            with self.subTest(contenido=contenido):
                self.original = contenido
                with open(self.json, "wb") as f:
                    f.write(contenido)
                err = self.assert_error(
                    ["personaje", "estilo", self.luna] + self.imagenes(1),
                    mensaje + ": corrige el archivo y vuelve a ejecutar\n",
                )
                self.assertTrue(err)

    def test_personaje_antes_que_las_imagenes(self):
        ruta = os.path.join(self.tmp, "no")
        self.assert_error(
            ["personaje", "estilo", ruta, os.path.join(self.tmp, "falta.png")],
            f"La carpeta {ruta} no existe\n",
        )


class ImagenTest(EstiloBase):
    def test_imagen_inexistente_o_directorio(self):
        falta = os.path.join(self.tmp, "falta.png")
        carpeta = os.path.join(self.tmp, "dir.png")
        os.mkdir(carpeta)
        for ruta in (falta, carpeta):
            with self.subTest(ruta=ruta):
                self.assert_error(
                    ["personaje", "estilo", self.luna, self.imagen("ok.png"), ruta],
                    f"No se encontró la imagen {ruta}:"
                    " revisa la ruta y vuelve a ejecutar\n",
                )

    def test_extension_no_permitida(self):
        for nombre in ("ref.gif", "ref.webp", "ref", "ref.png.txt"):
            with self.subTest(nombre=nombre):
                ruta = self.imagen(nombre)
                self.assert_error(
                    ["personaje", "estilo", self.luna, ruta],
                    f"La imagen {ruta} no es PNG ni JPG:"
                    " usa un archivo .png, .jpg o .jpeg\n",
                )

    def test_imagen_de_mas_de_5_mb(self):
        ruta = os.path.join(self.tmp, "enorme.png")
        with open(ruta, "wb") as f:
            f.truncate(estilo.MAX_IMAGEN + 1)
        self.assertEqual(estilo.MAX_IMAGEN, 5 * 1024 * 1024)
        self.assert_error(
            ["personaje", "estilo", self.luna, ruta],
            f"La imagen {ruta} pesa más de 5 MB: redúcela y vuelve a ejecutar\n",
        )

    def test_entradas_raras_sin_traceback(self):
        for ruta, mostrada in (
            ("ref\x00.png", "'ref\\x00.png'"),
            ("", '""'),
            ("ref\udcff.png", "'ref\\udcff.png'"),
        ):
            with self.subTest(ruta=ruta):
                self.assert_error(
                    ["personaje", "estilo", self.luna, ruta],
                    f"No se encontró la imagen {mostrada}:"
                    " revisa la ruta y vuelve a ejecutar\n",
                )

    def test_imagen_ilegible(self):
        ruta = self.imagen("ref.png")
        real_open = open

        def falla(archivo, *args, **kwargs):
            if archivo == ruta:
                raise PermissionError(errno.EACCES, "Permission denied", ruta)
            return real_open(archivo, *args, **kwargs)

        with mock.patch("builtins.open", falla):
            code, out, err = run(["personaje", "estilo", self.luna, ruta])
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(
            err,
            f"No se pudo leer la imagen {ruta}: Permission denied;"
            " revisa los permisos y vuelve a ejecutar\n",
        )
        self.assertEqual(self.fake.requests, [])
        self.assert_sin_cambios()


class RedTest(EstiloBase):
    def ejecutar(self):
        return ["personaje", "estilo", self.luna] + self.imagenes(3)

    def test_errores_http(self):
        for codigo in (401, 402, 404, 422, 500, 503):
            with self.subTest(codigo=codigo):
                self.fake.requests = []
                self.fake.error = HTTPError(
                    estilo.URL, codigo, "error", {"X-Clave": SECRET},
                    io.BytesIO(f'{{"error": "{SECRET}"}}'.encode("utf-8")),
                )
                self.assert_error(
                    self.ejecutar(),
                    f"Recraft respondió {codigo}: revisa RECRAFT_API_KEY"
                    " y tus créditos\n",
                    llamadas=1,
                )

    def test_red_caida(self):
        for error in (
            URLError("sin red"),
            socket.timeout("timed out"),
            TimeoutError("timed out"),
            ConnectionResetError(errno.ECONNRESET, "reset"),
            http.client.RemoteDisconnected("cerrado"),
        ):
            with self.subTest(error=error):
                self.fake.requests = []
                self.fake.error = error
                self.assert_error(
                    self.ejecutar(),
                    "No se pudo conectar con Recraft: revisa la red y vuelve"
                    " a ejecutar\n",
                    llamadas=1,
                )

    def test_respuesta_sin_id_valido(self):
        mensaje = (
            "Recraft no devolvió un id de estilo válido: el estilo puede"
            " haberse creado y costado créditos; revísalo en tu cuenta de"
            " Recraft antes de volver a ejecutar\n"
        )
        for body in (
            b"",
            b"no es json",
            b"\xff\xfe",
            b"[1]",
            b'{"style": "any"}',
            b'{"id": 5}',
            b'{"id": ""}',
            b'{"id": null}',
            b'{"id": "a\\nb"}',
            json.dumps({"id": "x" * (estilo.MAX_ID + 1)}).encode(),
            json.dumps({"id": SECRET}).encode(),
            b'{"id": "ok", "pad": "' + b"x" * estilo.MAX_RESPUESTA + b'"}',
            b"[" * 100000 + b"]" * 100000,
        ):
            with self.subTest(body=body[:40]):
                self.fake.requests = []
                self.fake.body = body
                self.assert_error(self.ejecutar(), mensaje, llamadas=1)

    def test_id_en_el_limite(self):
        self.fake.body = json.dumps({"id": "x" * estilo.MAX_ID}).encode()
        code, out, _ = run(self.ejecutar())
        self.assertEqual(code, 0)
        self.assertEqual(out, f"Estilo de Recraft creado: {'x' * estilo.MAX_ID}\n")

    def test_redireccion_no_se_sigue_ni_reenvia_la_clave(self):
        vistos = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                largo = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(largo)
                vistos.append((self.path, self.headers.get("Authorization")))
                self.send_response(302)
                self.send_header("Location", "/otro")
                self.send_header("Content-Length", "0")
                self.end_headers()

            do_GET = do_POST

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/v1/styles"
        with mock.patch.object(estilo, "URL", url), \
                mock.patch.object(estilo, "urlopen", estilo._abrir):
            code, out, err = run(self.ejecutar())
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(
            err,
            "Recraft respondió 302: revisa RECRAFT_API_KEY y tus créditos\n",
        )
        self.assertEqual(vistos, [("/v1/styles", f"Bearer {SECRET}")])
        self.assert_sin_cambios()
        self.assert_sin_clave(out, err)


class EscrituraTest(EstiloBase):
    def test_fallo_al_escribir_muestra_el_id_y_borra_el_temporal(self):
        refs = self.imagenes(2)
        with mock.patch(
            "os.replace",
            side_effect=PermissionError(errno.EACCES, "Permission denied"),
        ):
            code, out, err = run(["personaje", "estilo", self.luna] + refs)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(
            err,
            f"Se creó el estilo de Recraft {STYLE_ID}, pero no se pudo escribir"
            f" {self.luna}/personaje.json: Permission denied; añade"
            f' "estilo_recraft": "{STYLE_ID}" a personaje.json a mano\n',
        )
        self.assert_sin_cambios()
        self.assert_sin_clave(out, err)

    def test_interrupcion_borra_el_temporal(self):
        with mock.patch("os.replace", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                estilo.crear_estilo(self.luna, self.imagenes(1))
        self.assert_sin_cambios()

    def test_cambios_durante_la_llamada_se_conservan(self):
        cambiado = dict(ORIGINAL, bocas={"a": "bocas/a.svg"}, nombre="Luna 2")
        original_urlopen = self.fake.urlopen

        def edita_y_responde(req, timeout=None):
            with open(self.json, "w", encoding="utf-8") as f:
                json.dump(cambiado, f, indent=2)
            return original_urlopen(req, timeout)

        with mock.patch.object(estilo, "urlopen", edita_y_responde):
            code, out, err = run(
                ["personaje", "estilo", self.luna] + self.imagenes(1)
            )
        self.assertEqual(
            (code, out, err), (0, f"Estilo de Recraft creado: {STYLE_ID}\n", "")
        )
        with open(self.json, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data, dict(cambiado, estilo_recraft=STYLE_ID))
        self.assertEqual(list(data), list(cambiado) + ["estilo_recraft"])
        self.assert_sin_clave(out, err)

    def test_personaje_json_roto_durante_la_llamada_conserva_el_id(self):
        original_urlopen = self.fake.urlopen

        def rompe_y_responde(req, timeout=None):
            with open(self.json, "w", encoding="utf-8") as f:
                f.write("{roto")
            return original_urlopen(req, timeout)

        with mock.patch.object(estilo, "urlopen", rompe_y_responde):
            code, out, err = run(
                ["personaje", "estilo", self.luna] + self.imagenes(1)
            )
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(
            err.startswith(
                f"Se creó el estilo de Recraft {STYLE_ID}, pero no se pudo"
                f" escribir {self.luna}/personaje.json: "
            ),
            err,
        )
        self.assertTrue(
            err.endswith(
                f'; añade "estilo_recraft": "{STYLE_ID}" a personaje.json'
                " a mano\n"
            ),
            err,
        )
        self.assertNotIn("Traceback", err)
        with open(self.json, encoding="utf-8") as f:
            self.assertEqual(f.read(), "{roto")
        self.assertEqual(os.listdir(self.luna), ["personaje.json"])
        self.assert_sin_clave(out, err)

    def test_conserva_los_permisos_de_personaje_json(self):
        os.chmod(self.json, 0o600)
        code, _, _ = run(["personaje", "estilo", self.luna] + self.imagenes(1))
        self.assertEqual(code, 0)
        self.assertEqual(os.stat(self.json).st_mode & 0o777, 0o600)

    def test_id_con_comillas_da_una_pista_json_valida(self):
        ident = 'a"b\\c'
        self.fake.body = json.dumps({"id": ident}).encode("utf-8")
        with mock.patch(
            "os.replace",
            side_effect=PermissionError(errno.EACCES, "Permission denied"),
        ):
            code, _, err = run(
                ["personaje", "estilo", self.luna] + self.imagenes(1)
            )
        self.assertEqual(code, 1)
        pista = err.split("; añade ", 1)[1].split(" a personaje.json", 1)[0]
        self.assertEqual(json.loads("{" + pista + "}"), {"estilo_recraft": ident})
        self.assert_sin_cambios()


class ClaveInvalidaTest(EstiloBase):
    def test_clave_con_saltos_o_no_latin1(self):
        mensaje = (
            "RECRAFT_API_KEY no es válida: tiene saltos de línea u otros"
            " caracteres no permitidos; cópiala de nuevo de tu cuenta de"
            " Recraft y expórtala antes de ejecutar\n"
        )
        for clave in ("abc\r\nX-Otro: 1", "abc\n", "abc\x1b", "clave→ñ€"):
            with self.subTest(clave=clave), \
                    mock.patch.dict(os.environ, {"RECRAFT_API_KEY": clave}):
                code, out, err = run(
                    ["personaje", "estilo", self.luna] + self.imagenes(1)
                )
                self.assertEqual((code, out, err), (1, "", mensaje))
                self.assertNotIn(clave, err)
                self.assertEqual(self.fake.requests, [])
                self.assert_sin_cambios()

    def test_conteo_antes_que_la_clave_invalida(self):
        with mock.patch.dict(os.environ, {"RECRAFT_API_KEY": "a\nb"}):
            self.assert_error(["personaje", "estilo", self.luna], CONTEO)


class LecturaRespuestaTest(EstiloBase):
    def test_fallo_al_leer_la_respuesta_avisa_de_creditos(self):
        class Respuesta(io.BytesIO):
            def __init__(self, error):
                super().__init__(b"")
                self.error = error

            def read(self, *args):
                raise self.error

        mensaje = (
            "Se perdió la conexión al leer la respuesta de Recraft: el estilo"
            " puede haberse creado y costado créditos; revísalo en tu cuenta"
            " de Recraft antes de volver a ejecutar\n"
        )
        for error in (
            socket.timeout("timed out"),
            ConnectionResetError(errno.ECONNRESET, "reset"),
            http.client.IncompleteRead(b"x"),
        ):
            with self.subTest(error=error):
                self.fake.requests = []

                def responde(req, timeout=None, error=error):
                    self.fake.requests.append((req, timeout))
                    return Respuesta(error)

                with mock.patch.object(estilo, "urlopen", responde):
                    code, out, err = run(
                        ["personaje", "estilo", self.luna] + self.imagenes(1)
                    )
                self.assertEqual((code, out, err), (1, "", mensaje))
                self.assertEqual(len(self.fake.requests), 1)
                self.assert_sin_cambios()
                self.assert_sin_clave(out, err)


if __name__ == "__main__":
    unittest.main()
