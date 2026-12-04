import errno
import io
import json
import os
import shutil
import socket
import tempfile
import unittest
from unittest import mock
from urllib.error import HTTPError, URLError

from atta_video import estilo, generar
from atta_video.bocas import recortar_bocas
from tests import test_bocas as tb
from tests.test_cli import ENGLISH_ARGPARSE, con_columnas, run

SECRET = "rk-test-9f3c1e7a-SECRETO-unico-42"
STYLE_ID = "229b2a75-05e4-4580-85f9-b47ee521a00d"
DESCARGA = "https://img.recraft.ai/abc/hoja.svg"
HOJA_BOCAS = tb.hoja(10).encode("utf-8")
HOJA_MANOS = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 100">'
    + tb.rect(10, 10, 40, 60) + tb.rect(120, 10, 40, 60)
    + "</svg>"
).encode("utf-8")
FALTA_CLAVE = (
    "Falta RECRAFT_API_KEY. Créala en tu cuenta de Recraft y expórtala"
    " antes de ejecutar\n"
)
CLAVE_MALA = (
    "RECRAFT_API_KEY no es válida: tiene saltos de línea u otros caracteres"
    " no permitidos; cópiala de nuevo de tu cuenta de Recraft y expórtala"
    " antes de ejecutar\n"
)
REVISA = "revísalo en tu cuenta de Recraft antes de volver a ejecutar"


def respuesta_generacion(url=DESCARGA):
    return json.dumps({"created": 1, "data": [{"url": url}]}).encode("utf-8")


class FakeRecraft:
    """Answers the generation call and then the download call in order."""

    def __init__(self, svg=HOJA_BOCAS):
        self.requests = []
        self.respuestas = [respuesta_generacion(), svg]

    def urlopen(self, req, timeout=None):
        self.requests.append((req, timeout))
        # Cyclic: generation, download, generation, download...
        indice = (len(self.requests) - 1) % len(self.respuestas)
        respuesta = self.respuestas[indice]
        if isinstance(respuesta, BaseException):
            raise respuesta
        return io.BytesIO(respuesta)


def http_error(code, body=b"", url=generar.URL):
    return HTTPError(url, code, "error", {}, io.BytesIO(body))


def arbol(raiz):
    estado = {}
    for base, dirs, files in os.walk(raiz):
        for d in dirs:
            estado[os.path.relpath(os.path.join(base, d), raiz) + "/"] = None
        for f in files:
            with open(os.path.join(base, f), "rb") as fh:
                estado[os.path.relpath(os.path.join(base, f), raiz)] = fh.read()
    return estado


class GenerarBase(unittest.TestCase):
    DATA = {"nombre": "Luna", "estilo_recraft": STYLE_ID}

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="atta-generar-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        old = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, old)
        os.makedirs("personajes/luna")
        self.luna = "personajes/luna"
        self.json = os.path.join(self.luna, "personaje.json")
        self.escribir_json(self.DATA)
        self.fake = FakeRecraft()
        patcher = mock.patch.object(estilo, "urlopen", self.fake.urlopen)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {"RECRAFT_API_KEY": SECRET})
        env.start()
        self.addCleanup(env.stop)

    def escribir_json(self, data):
        texto = data if isinstance(data, str) else json.dumps(data, indent=2)
        self.original = texto.encode("utf-8")
        with open(self.json, "wb") as f:
            f.write(self.original)

    def generado(self, nombre):
        return os.path.join(self.luna, "generado", nombre)

    def assert_sin_clave(self, out, err):
        self.assertNotIn(SECRET, out)
        self.assertNotIn(SECRET, err)
        for raiz, _, archivos in os.walk(self.tmp):
            for nombre in archivos:
                with open(os.path.join(raiz, nombre), "rb") as f:
                    self.assertNotIn(SECRET.encode("utf-8"), f.read(), nombre)

    def assert_error(self, argv, mensaje, llamadas):
        antes = arbol(self.tmp)
        code, out, err = run(argv)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, mensaje)
        self.assertNotIn("Traceback", err)
        self.assertEqual(len(self.fake.requests), llamadas)
        self.assertEqual(arbol(self.tmp), antes)
        self.assert_sin_clave(out, err)
        return err


class ExitoTest(GenerarBase):
    def test_bocas_genera_la_hoja_y_se_puede_recortar(self):
        code, out, err = run(["personaje", "generar", "bocas", "personajes/luna"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(
            out,
            "Hoja generada: personajes/luna/generado/bocas-1.svg. Recórtala con:"
            " atta-video personaje bocas personajes/luna"
            " personajes/luna/generado/bocas-1.svg\n",
        )
        with open(self.generado("bocas-1.svg"), "rb") as f:
            self.assertEqual(f.read(), HOJA_BOCAS)
        self.assertEqual(os.listdir(os.path.join(self.luna, "generado")),
                         ["bocas-1.svg"])
        with open(self.json, "rb") as f:
            self.assertEqual(f.read(), self.original)
        self.assert_sin_clave(out, err)
        # The generated sheet is accepted by `personaje bocas`.
        otro = os.path.join(self.tmp, "copia")
        shutil.copytree(self.luna, otro)
        recortar_bocas(otro, os.path.join(otro, "generado", "bocas-1.svg"))
        self.assertEqual(len(os.listdir(os.path.join(otro, "bocas"))), 10)

    def test_peticion_lleva_estilo_prompt_y_clave_solo_en_cabecera(self):
        run(["personaje", "generar", "bocas", "personajes/luna"])
        (req, timeout), (descarga, timeout2) = self.fake.requests
        self.assertEqual(req.full_url, generar.URL)
        self.assertEqual(
            req.full_url, "https://external.api.recraft.ai/v1/images/generations"
        )
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual((timeout, timeout2), (estilo.TIMEOUT, estilo.TIMEOUT))
        self.assertEqual(req.unredirected_hdrs.get("Authorization"),
                         f"Bearer {SECRET}")
        self.assertNotIn("Authorization", req.headers)
        cuerpo = json.loads(req.data.decode("utf-8"))
        self.assertEqual(cuerpo["style_id"], STYLE_ID)
        self.assertEqual(cuerpo["model"], "recraftv4_styles_vector")
        self.assertEqual(cuerpo["model"], estilo.MODELO)
        self.assertIn("2 rows of 5", cuerpo["prompt"])
        self.assertIn("A, E, I, O, U", cuerpo["prompt"])
        self.assertIn("MBP, FV, L, S, R", cuerpo["prompt"])
        self.assertNotIn(SECRET, req.data.decode("utf-8"))
        self.assertEqual(descarga.full_url, DESCARGA)
        self.assertEqual(descarga.get_method(), "GET")
        self.assertIsNone(descarga.get_header("Authorization"))
        self.assertNotIn("Authorization", descarga.unredirected_hdrs)

    def test_manos_genera_su_hoja(self):
        self.fake.respuestas[1] = HOJA_MANOS
        code, out, err = run(["personaje", "generar", "manos", "personajes/luna/"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(
            out,
            "Hoja generada: personajes/luna/generado/manos-1.svg. Recórtala con:"
            " atta-video personaje bocas personajes/luna"
            " personajes/luna/generado/manos-1.svg\n",
        )
        with open(self.generado("manos-1.svg"), "rb") as f:
            self.assertEqual(f.read(), HOJA_MANOS)
        cuerpo = json.loads(self.fake.requests[0][0].data.decode("utf-8"))
        self.assertIn("hand", cuerpo["prompt"])
        self.assertEqual(cuerpo["style_id"], STYLE_ID)

    def test_segunda_ejecucion_no_sobrescribe(self):
        run(["personaje", "generar", "bocas", "personajes/luna"])
        with open(self.generado("bocas-1.svg"), "wb") as f:
            f.write(b"anterior")
        self.fake = FakeRecraft()
        with mock.patch.object(estilo, "urlopen", self.fake.urlopen):
            code, out, err = run(["personaje", "generar", "bocas", "personajes/luna"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("personajes/luna/generado/bocas-2.svg", out)
        with open(self.generado("bocas-1.svg"), "rb") as f:
            self.assertEqual(f.read(), b"anterior")
        with open(self.generado("bocas-2.svg"), "rb") as f:
            self.assertEqual(f.read(), HOJA_BOCAS)

    def test_manos_segunda_vez_crea_manos_2(self):
        for esperado in ("manos-1.svg", "manos-2.svg"):
            self.fake = FakeRecraft(HOJA_MANOS)
            with mock.patch.object(estilo, "urlopen", self.fake.urlopen):
                code, out, err = run(
                    ["personaje", "generar", "manos", "personajes/luna"]
                )
            self.assertEqual((code, err), (0, ""))
            self.assertIn(f"generado/{esperado}.", out)
        self.assertEqual(
            sorted(os.listdir(os.path.join(self.luna, "generado"))),
            ["manos-1.svg", "manos-2.svg"],
        )

    def test_bocas_y_manos_numeran_por_separado(self):
        run(["personaje", "generar", "bocas", "personajes/luna"])
        self.fake = FakeRecraft(HOJA_MANOS)
        with mock.patch.object(estilo, "urlopen", self.fake.urlopen):
            code, out, err = run(["personaje", "generar", "manos", "personajes/luna"])
        self.assertEqual(code, 0)
        self.assertIn("generado/manos-1.svg", out)

    def test_hueco_usa_el_menor_numero_libre(self):
        os.makedirs(os.path.join(self.luna, "generado"))
        with open(self.generado("bocas-2.svg"), "wb") as f:
            f.write(b"dos")
        code, out, err = run(["personaje", "generar", "bocas", "personajes/luna"])
        self.assertEqual(code, 0)
        self.assertIn("generado/bocas-1.svg", out)
        with open(self.generado("bocas-2.svg"), "rb") as f:
            self.assertEqual(f.read(), b"dos")

    def test_enlace_roto_cuenta_como_ocupado(self):
        os.makedirs(os.path.join(self.luna, "generado"))
        os.symlink("no-existe.svg", self.generado("bocas-1.svg"))
        code, out, err = run(["personaje", "generar", "bocas", "personajes/luna"])
        self.assertEqual(code, 0)
        self.assertIn("generado/bocas-2.svg", out)
        self.assertTrue(os.path.islink(self.generado("bocas-1.svg")))

    def test_carrera_no_sobrescribe(self):
        os.makedirs(os.path.join(self.luna, "generado"))
        with open(self.generado("bocas-1.svg"), "wb") as f:
            f.write(b"otro proceso")
        # The check misses bocas-1 (created between check and publish).
        real = os.path.lexists
        with mock.patch.object(
            generar.os.path, "lexists",
            lambda p: False if p.endswith("bocas-1.svg") else real(p),
        ):
            code, out, err = run(["personaje", "generar", "bocas", "personajes/luna"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("generado/bocas-2.svg", out)
        with open(self.generado("bocas-1.svg"), "rb") as f:
            self.assertEqual(f.read(), b"otro proceso")
        restos = [n for n in os.listdir(os.path.join(self.luna, "generado"))
                  if n.endswith(".tmp")]
        self.assertEqual(restos, [])

    def test_pista_de_recorte_se_puede_copiar_con_espacios(self):
        os.makedirs("personajes/mi luna")
        shutil.copy(self.json, "personajes/mi luna/personaje.json")
        code, out, err = run(["personaje", "generar", "bocas", "personajes/mi luna"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(
            out,
            "Hoja generada: personajes/mi luna/generado/bocas-1.svg. Recórtala"
            " con: atta-video personaje bocas 'personajes/mi luna'"
            " 'personajes/mi luna/generado/bocas-1.svg'\n",
        )

    def test_ruta_con_barra_final_se_muestra_sin_ella(self):
        code, out, err = run(["personaje", "generar", "bocas", "personajes/luna//"])
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith(
            "Hoja generada: personajes/luna/generado/bocas-1.svg."), out)


class SinEstiloTest(GenerarBase):
    MENSAJE = (
        "El personaje luna no tiene estilo de Recraft. Créalo con:"
        " atta-video personaje estilo personajes/luna <imágenes>\n"
    )

    def test_sin_estilo_no_llama_a_la_api(self):
        for valor in ("ausente", None, "", 42, ["x"], {"id": "x"}, True):
            with self.subTest(valor=valor):
                data = {"nombre": "Luna"}
                if valor != "ausente":
                    data["estilo_recraft"] = valor
                self.escribir_json(data)
                self.assert_error(
                    ["personaje", "generar", "bocas", "personajes/luna/"],
                    self.MENSAJE, 0,
                )
                self.assertFalse(os.path.exists(os.path.join(self.luna, "generado")))

    def test_sin_estilo_no_exige_clave(self):
        self.escribir_json({"nombre": "Luna"})
        with mock.patch.dict(os.environ, {"RECRAFT_API_KEY": ""}):
            self.assert_error(
                ["personaje", "generar", "manos", "personajes/luna"],
                self.MENSAJE, 0,
            )


class ComprobacionesPreviasTest(GenerarBase):
    def test_sin_clave(self):
        with mock.patch.dict(os.environ, {"RECRAFT_API_KEY": ""}):
            self.assert_error(
                ["personaje", "generar", "bocas", "personajes/luna"], FALTA_CLAVE, 0
            )
        env = dict(os.environ)
        del env["RECRAFT_API_KEY"]
        with mock.patch.dict(os.environ, env, clear=True):
            self.assert_error(
                ["personaje", "generar", "bocas", "personajes/luna"], FALTA_CLAVE, 0
            )

    def test_clave_invalida(self):
        # NUL cannot reach os.environ; DEL is the other control case.
        for clave in ("abc\ndef", "abc\x7f", "clave-ñ-€"):
            with self.subTest(clave=repr(clave)):
                with mock.patch.dict(os.environ, {"RECRAFT_API_KEY": clave}):
                    err = self.assert_error(
                        ["personaje", "generar", "bocas", "personajes/luna"],
                        CLAVE_MALA, 0,
                    )
                    self.assertNotIn(clave, err)

    def test_carpeta_inexistente_o_rara(self):
        for ruta, mostrada in (
            ("personajes/sol", "personajes/sol"),
            ("", '""'),
            ("per\x00sol", repr("per\x00sol")),
            ("personajes/luna/personaje.json", "personajes/luna/personaje.json"),
        ):
            with self.subTest(ruta=repr(ruta)):
                self.assert_error(
                    ["personaje", "generar", "bocas", ruta],
                    f"La carpeta {mostrada} no existe: revisa la ruta y vuelve"
                    " a ejecutar\n",
                    0,
                )

    def test_personaje_json_ausente_o_invalido(self):
        os.remove(self.json)
        self.assert_error(
            ["personaje", "generar", "bocas", "personajes/luna"],
            "Falta personaje.json en personajes/luna\n", 0,
        )
        for texto, mensaje in (
            ("{no json", "personaje.json no es JSON válido"),
            ("[1, 2]", "personaje.json debe ser un objeto JSON"),
            ("[" * 100000, "personaje.json no es JSON válido"),
        ):
            with self.subTest(texto=texto[:10]):
                self.escribir_json(texto)
                self.assert_error(
                    ["personaje", "generar", "bocas", "personajes/luna"],
                    f"{mensaje}: corrige el archivo y vuelve a ejecutar\n", 0,
                )


class RechazoTest(GenerarBase):
    ARGV = ["personaje", "generar", "bocas", "personajes/luna"]

    def rechazo(self, error):
        self.fake.respuestas[0] = error

    def test_4xx_con_mensaje(self):
        self.rechazo(http_error(400, json.dumps(
            {"code": "invalid_style", "message": "Style not found"}
        ).encode("utf-8")))
        self.assert_error(
            self.ARGV,
            "Recraft rechazó la solicitud: Style not found. Si el estilo se"
            " creó con una versión anterior, recréalo con: atta-video personaje"
            " estilo personajes/luna <imágenes> --reemplazar\n",
            1,
        )
        self.assertFalse(os.path.exists(os.path.join(self.luna, "generado")))

    def test_4xx_con_error_anidado(self):
        self.rechazo(http_error(422, json.dumps(
            {"error": {"message": "prompt too long"}}
        ).encode("utf-8")))
        self.assert_error(
            self.ARGV,
            "Recraft rechazó la solicitud: prompt too long. Si el estilo se"
            " creó con una versión anterior, recréalo con: atta-video personaje"
            " estilo personajes/luna <imágenes> --reemplazar\n",
            1,
        )

    def test_mensaje_con_punto_final_no_lo_duplica(self):
        self.rechazo(http_error(400, json.dumps(
            {"message": "Style is incompatible with model."}
        ).encode("utf-8")))
        self.assert_error(
            self.ARGV,
            "Recraft rechazó la solicitud: Style is incompatible with model."
            " Si el estilo se creó con una versión anterior, recréalo con:"
            " atta-video personaje estilo personajes/luna <imágenes>"
            " --reemplazar\n",
            1,
        )

    def test_4xx_sin_mensaje_usable(self):
        for body in (b"<html>no json</html>", b"", b'{"message": 5}',
                     b'{"message": ""}', b"[1]"):
            with self.subTest(body=body):
                self.fake = FakeRecraft()
                self.fake.respuestas[0] = http_error(401, body)
                with mock.patch.object(estilo, "urlopen", self.fake.urlopen):
                    self.assert_error(
                        self.ARGV,
                        "Recraft respondió 401: revisa RECRAFT_API_KEY y tus"
                        " créditos\n",
                        1,
                    )

    def test_mensaje_con_clave_no_la_muestra(self):
        self.rechazo(http_error(401, json.dumps(
            {"message": f"Invalid token {SECRET}"}
        ).encode("utf-8")))
        err = self.assert_error(
            self.ARGV,
            "Recraft rechazó la solicitud: el mensaje de Recraft contenía tu"
            " clave y no se muestra\n",
            1,
        )
        self.assertNotIn(SECRET[:10], err)

    def test_clave_partida_por_caracter_invisible_no_se_muestra(self):
        # Cleaning removes the invisible character and rebuilds the key.
        for sep in ("​", "\x00", "\x1b"):
            with self.subTest(sep=repr(sep)):
                self.fake = FakeRecraft()
                partida = SECRET[:8] + sep + SECRET[8:]
                self.fake.respuestas[0] = http_error(400, json.dumps(
                    {"message": f"Invalid token {partida}"}
                ).encode("utf-8"))
                with mock.patch.object(estilo, "urlopen", self.fake.urlopen):
                    err = self.assert_error(
                        self.ARGV,
                        "Recraft rechazó la solicitud: el mensaje de Recraft"
                        " contenía tu clave y no se muestra. Si el estilo se"
                        " creó con una versión anterior, recréalo con:"
                        " atta-video personaje estilo personajes/luna"
                        " <imágenes> --reemplazar\n",
                        1,
                    )
                self.assertNotIn(SECRET[:10], err)

    def test_clave_partida_en_el_limite_del_recorte_no_se_muestra(self):
        # The split key starts near MAX_MENSAJE: redaction must run on the
        # cleaned text before it is cut, or a key prefix would be printed.
        for inicio in (generar.MAX_MENSAJE - 5, generar.MAX_MENSAJE - 1):
            with self.subTest(inicio=inicio):
                self.fake = FakeRecraft()
                partida = SECRET[:3] + "​" + SECRET[3:]
                self.fake.respuestas[0] = http_error(401, json.dumps(
                    {"message": "x" * inicio + partida}
                ).encode("utf-8"))
                with mock.patch.object(estilo, "urlopen", self.fake.urlopen):
                    err = self.assert_error(
                        self.ARGV,
                        "Recraft rechazó la solicitud: el mensaje de Recraft"
                        " contenía tu clave y no se muestra\n",
                        1,
                    )
                self.assertNotIn(SECRET[:3], err)

    def test_pista_de_estilo_solo_si_aplica(self):
        # Key or credit problems are not fixed by recreating the style.
        for code in (401, 402, 403, 429):
            with self.subTest(code=code):
                self.fake = FakeRecraft()
                self.fake.respuestas[0] = http_error(code, json.dumps(
                    {"message": "Not allowed"}
                ).encode("utf-8"))
                with mock.patch.object(estilo, "urlopen", self.fake.urlopen):
                    self.assert_error(
                        self.ARGV,
                        "Recraft rechazó la solicitud: Not allowed\n",
                        1,
                    )
        for code in (400, 404, 422):
            with self.subTest(code=code):
                self.fake = FakeRecraft()
                self.fake.respuestas[0] = http_error(code, json.dumps(
                    {"message": "Bad style"}
                ).encode("utf-8"))
                with mock.patch.object(estilo, "urlopen", self.fake.urlopen):
                    err = self.assert_error(self.ARGV, mock.ANY, 1)
                self.assertTrue(err.endswith(" --reemplazar\n"), err)

    def test_mensaje_largo_y_con_control_se_acota(self):
        self.rechazo(http_error(400, json.dumps(
            {"message": "linea1\nlinea2\x1b[31m" + "x" * 1000}
        ).encode("utf-8")))
        code, out, err = run(self.ARGV)
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("Recraft rechazó la solicitud: "), err)
        self.assertEqual(err.count("\n"), 1)
        self.assertNotIn("\x1b", err)
        pista = (
            " Si el estilo se creó con una versión anterior, recréalo con:"
            " atta-video personaje estilo personajes/luna <imágenes>"
            " --reemplazar\n"
        )
        self.assertTrue(err.endswith(pista), err)
        mensaje = err[len("Recraft rechazó la solicitud: "):-len(pista)]
        # 300 characters of Recraft's text plus the ellipsis.
        self.assertEqual(len(mensaje), 301)
        self.assertTrue(mensaje.endswith("…"), mensaje)

    def test_5xx(self):
        self.rechazo(http_error(500, b'{"message": "boom"}'))
        self.assert_error(
            self.ARGV,
            "Recraft respondió 500: es un fallo de Recraft; la hoja pudo costar"
            f" créditos; {REVISA}\n",
            1,
        )

    def test_redireccion(self):
        self.rechazo(http_error(302))
        self.assert_error(
            self.ARGV,
            "Recraft respondió 302: revisa RECRAFT_API_KEY y tus créditos\n",
            1,
        )

    def test_red_caida(self):
        self.rechazo(URLError("Name or service not known"))
        self.assert_error(
            self.ARGV,
            "No se pudo conectar con Recraft: revisa la red y vuelve a"
            " ejecutar\n",
            1,
        )

    def test_timeout(self):
        for error in (socket.timeout("timed out"),
                      URLError(socket.timeout("timed out"))):
            with self.subTest(error=error):
                self.fake = FakeRecraft()
                self.fake.respuestas[0] = error
                with mock.patch.object(estilo, "urlopen", self.fake.urlopen):
                    self.assert_error(
                        self.ARGV,
                        "Recraft no respondió a tiempo: la hoja puede haberse"
                        f" generado y costado créditos; {REVISA}\n",
                        1,
                    )


class RespuestaInvalidaTest(GenerarBase):
    ARGV = ["personaje", "generar", "bocas", "personajes/luna"]
    SIN_HOJA = (
        "Recraft no devolvió la hoja: la respuesta no trae una URL https"
        f" válida; la hoja puede haber costado créditos; {REVISA}\n"
    )

    def test_respuesta_no_json_o_sin_url(self):
        for body in (b"no json", b"", b"[]", b'{"data": []}', b'{"data": [5]}',
                     b'{"data": [{"url": 5}]}', b'{"data": [{}]}',
                     b"[" * 100000,
                     b'{"data": [{"url": "' + b"x" * 70000 + b'"}]}'):
            with self.subTest(body=body[:20]):
                self.fake = FakeRecraft()
                self.fake.respuestas[0] = body
                with mock.patch.object(estilo, "urlopen", self.fake.urlopen):
                    self.assert_error(self.ARGV, self.SIN_HOJA, 1)

    def test_descarga_sin_https_no_se_pide(self):
        for url in ("http://img.recraft.ai/a.svg", "file:///etc/passwd",
                    "ftp://x/a.svg", "https://", "https:///a.svg",
                    "https://img.recraft.ai/a\n.svg",
                    f"https://img.recraft.ai/{SECRET}.svg"):
            with self.subTest(url=url):
                self.fake = FakeRecraft()
                self.fake.respuestas[0] = respuesta_generacion(url)
                with mock.patch.object(estilo, "urlopen", self.fake.urlopen):
                    self.assert_error(self.ARGV, self.SIN_HOJA, 1)

    def test_descarga_falla(self):
        mensaje = (
            "No se pudo descargar la hoja de Recraft: la hoja se generó y"
            f" pudo costar créditos; {REVISA}\n"
        )
        for error in (URLError("down"), socket.timeout("t"),
                      http_error(302, url=DESCARGA),
                      http_error(404, url=DESCARGA)):
            with self.subTest(error=error):
                self.fake = FakeRecraft()
                self.fake.respuestas[1] = error
                with mock.patch.object(estilo, "urlopen", self.fake.urlopen):
                    self.assert_error(self.ARGV, mensaje, 2)

    def test_descarga_lenta_tiene_plazo_total(self):
        # Each read is within the timeout, but the whole download is not.
        reloj = [0.0]

        class Lenta(io.BytesIO):
            def read(self, n=-1):
                reloj[0] += generar.PLAZO_DESCARGA / 3
                return super().read(10)

        def urlopen(req, timeout=None):
            self.fake.requests.append((req, timeout))
            if len(self.fake.requests) == 1:
                return io.BytesIO(respuesta_generacion())
            return Lenta(HOJA_BOCAS)

        with mock.patch.object(estilo, "urlopen", urlopen), \
                mock.patch.object(generar.time, "monotonic",
                                  lambda: reloj[0]):
            self.assert_error(
                self.ARGV,
                "No se pudo descargar la hoja de Recraft: la hoja se generó y"
                f" pudo costar créditos; {REVISA}\n",
                2,
            )

    def test_descarga_en_varios_trozos_dentro_del_plazo(self):
        class Trozos(io.BytesIO):
            def read(self, n=-1):
                return super().read(100)

        def urlopen(req, timeout=None):
            self.fake.requests.append((req, timeout))
            if len(self.fake.requests) == 1:
                return io.BytesIO(respuesta_generacion())
            return Trozos(HOJA_BOCAS)

        with mock.patch.object(estilo, "urlopen", urlopen):
            code, out, err = run(self.ARGV)
        self.assertEqual((code, err), (0, ""))
        with open(self.generado("bocas-1.svg"), "rb") as f:
            self.assertEqual(f.read(), HOJA_BOCAS)

    def test_descarga_demasiado_grande(self):
        self.fake.respuestas[1] = b" " * (generar.MAX_HOJA + 1)
        self.assert_error(
            self.ARGV,
            "Recraft no devolvió una hoja SVG válida: pesa más de 10 MB;"
            f" la hoja pudo costar créditos; {REVISA}\n",
            2,
        )

    def assert_hoja_invalida(self, svg, motivo, argv=None):
        self.fake = FakeRecraft(svg)
        with mock.patch.object(estilo, "urlopen", self.fake.urlopen):
            err = self.assert_error(argv or self.ARGV, mock.ANY, 2)
        self.assertTrue(
            err.startswith("Recraft no devolvió una hoja SVG válida: "), err
        )
        self.assertIn(motivo, err)
        self.assertTrue(
            err.endswith(f"; la hoja pudo costar créditos; {REVISA}\n"), err
        )
        self.assertFalse(os.path.exists(os.path.join(self.luna, "generado")))

    def test_svg_invalidos(self):
        casos = (
            (b"", "no es XML válido"),
            (b"<svg", "no es XML válido"),
            (b"<html/>", "la raíz no es <svg>"),
            (b'<!DOCTYPE svg><svg xmlns="http://www.w3.org/2000/svg"/>',
             "DOCTYPE"),
            (tb.hoja(9).encode("utf-8"), "La hoja tiene 9 bocas; se esperan 10"),
            (tb.hoja(10, '<g transform="rotate(10)">'
                     + tb.rect(1, 1, 5, 5) + "</g>").encode("utf-8"),
             "rotate"),
            (("<svg xmlns='http://www.w3.org/2000/svg'>" + "<g>" * 5000
              + "</g>" * 5000 + "</svg>").encode("utf-8"), ""),
        )
        for svg, motivo in casos:
            with self.subTest(motivo=motivo, svg=svg[:30]):
                self.assert_hoja_invalida(svg, motivo)

    def test_recursion_error_es_hoja_invalida(self):
        with mock.patch.object(generar.bocas, "listar_formas",
                               side_effect=RecursionError):
            self.assert_hoja_invalida(HOJA_BOCAS, "demasiado anidada")

    def test_manos_sin_formas_es_invalida(self):
        vacia = b'<svg xmlns="http://www.w3.org/2000/svg"><text>hola</text></svg>'
        self.assert_hoja_invalida(
            vacia, "no tiene formas",
            ["personaje", "generar", "manos", "personajes/luna"],
        )
        self.assert_hoja_invalida(
            tb.hoja(2, '<use href="#a"/>').encode("utf-8").replace(
                b"<rect", b'<rect transform="skewX(5)"', 1),
            "skewX",
            ["personaje", "generar", "manos", "personajes/luna"],
        )

    def test_manos_no_exige_10_formas(self):
        self.fake = FakeRecraft(tb.hoja(3).encode("utf-8"))
        with mock.patch.object(estilo, "urlopen", self.fake.urlopen):
            code, out, err = run(["personaje", "generar", "manos", "personajes/luna"])
        self.assertEqual((code, err), (0, ""))

    def test_svg_con_clave_no_se_publica_ni_se_muestra(self):
        svg = tb.hoja(10, f"<!-- {SECRET} -->").encode("utf-8")
        self.assert_hoja_invalida(svg, "contiene tu clave")


class EscrituraTest(GenerarBase):
    ARGV = ["personaje", "generar", "bocas", "personajes/luna"]

    def assert_fallo_escritura(self, objetivo, nombre):
        def falla(*args, **kwargs):
            raise OSError(errno.ENOSPC, "No space left on device")

        with mock.patch.object(objetivo, nombre, falla):
            self.assert_error(
                self.ARGV,
                "No se pudo escribir personajes/luna/generado: No space left on"
                " device; revisa el espacio en disco y vuelve a ejecutar. La"
                " hoja se generó y pudo costar créditos\n",
                2,
            )
        self.assertFalse(os.path.exists(os.path.join(self.luna, "generado")))

    def test_fallo_al_publicar(self):
        self.assert_fallo_escritura(generar.os, "link")

    def test_fallo_al_crear_temporal(self):
        self.assert_fallo_escritura(generar.tempfile, "mkstemp")

    def test_fallo_al_escribir_temporal(self):
        self.assert_fallo_escritura(generar.os, "fdopen")

    def test_carpeta_generado_existente_queda_igual(self):
        os.makedirs(os.path.join(self.luna, "generado"))
        with open(self.generado("manos-1.svg"), "wb") as f:
            f.write(b"previa")

        def falla(*args, **kwargs):
            raise OSError(errno.EACCES, "Permission denied")

        with mock.patch.object(generar.os, "link", falla):
            self.assert_error(
                self.ARGV,
                "No se pudo escribir personajes/luna/generado: Permission"
                " denied; revisa los permisos y vuelve a ejecutar. La hoja se"
                " generó y pudo costar créditos\n",
                2,
            )

    def assert_publicada(self, out, nombre="bocas-1.svg"):
        self.assertTrue(out.startswith(
            f"Hoja generada: personajes/luna/generado/{nombre}."), out)
        with open(self.generado(nombre), "rb") as f:
            self.assertEqual(f.read(), HOJA_BOCAS)
        restos = [n for n in os.listdir(os.path.join(self.luna, "generado"))
                  if n.endswith(".tmp")]
        return restos

    def test_fallo_al_borrar_temporal_tras_publicar_no_es_error(self):
        # The sheet is already published and paid for: report success.
        def falla(*args, **kwargs):
            raise OSError(errno.EACCES, "Permission denied")

        with mock.patch.object(generar.os, "remove", falla):
            code, out, err = run(self.ARGV)
        self.assertEqual((code, err), (0, ""))
        self.assert_publicada(out)

    def test_sin_enlaces_duros_publica_sin_sobrescribir(self):
        # FAT/exFAT and some network mounts have no hard links.
        os.makedirs(os.path.join(self.luna, "generado"))
        with open(self.generado("bocas-1.svg"), "wb") as f:
            f.write(b"previa")
        real = os.path.lexists
        for numero in (errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP,
                       errno.ENOSYS):
            with self.subTest(errno=numero):
                for n in os.listdir(os.path.join(self.luna, "generado")):
                    if n != "bocas-1.svg":
                        os.remove(self.generado(n))

                def falla(*args, numero=numero, **kwargs):
                    raise OSError(numero, os.strerror(numero))

                # The free-slot check misses bocas-1: the write must not
                # replace it.
                fake = FakeRecraft()
                with mock.patch.object(estilo, "urlopen", fake.urlopen), \
                        mock.patch.object(generar.os, "link", falla), \
                        mock.patch.object(
                            generar.os.path, "lexists",
                            lambda p: False if p.endswith("bocas-1.svg")
                            else real(p)):
                    code, out, err = run(self.ARGV)
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(self.assert_publicada(out, "bocas-2.svg"), [])
                with open(self.generado("bocas-1.svg"), "rb") as f:
                    self.assertEqual(f.read(), b"previa")

    def test_sin_enlaces_duros_y_fallo_al_escribir_no_deja_restos(self):
        def sin_link(*args, **kwargs):
            raise OSError(errno.EPERM, "Operation not permitted")

        real_open = open

        class Roto:
            def __init__(self, f):
                self.f = f

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.f.close()

            def close(self):
                self.f.close()

            def write(self, datos):
                self.f.write(datos[:10])
                raise OSError(errno.ENOSPC, "No space left on device")

        def abrir(ruta, modo="r", *args, **kwargs):
            f = real_open(ruta, modo, *args, **kwargs)
            return Roto(f) if modo == "xb" else f

        with mock.patch.object(generar.os, "link", sin_link), \
                mock.patch("builtins.open", abrir):
            self.assert_error(
                self.ARGV,
                "No se pudo escribir personajes/luna/generado: No space left on"
                " device; revisa el espacio en disco y vuelve a ejecutar. La"
                " hoja se generó y pudo costar créditos\n",
                2,
            )

    def test_sin_enlaces_duros_y_fallo_al_cerrar_no_deja_restos(self):
        # The buffered write only reaches the disk on flush/close.
        def sin_link(*args, **kwargs):
            raise OSError(errno.EPERM, "Operation not permitted")

        real_open = open

        for paso in ("flush", "close"):
            with self.subTest(paso=paso):
                class Roto:
                    def __init__(self, f):
                        self.f = f

                    def __enter__(self):
                        return self

                    def __exit__(self, *exc):
                        self.close()

                    def write(self, datos):
                        return len(datos)

                    def flush(self):
                        if paso == "flush":
                            self.f.write(b"<svg")
                            self.f.close()
                            raise OSError(errno.ENOSPC,
                                          "No space left on device")

                    def close(self):
                        if self.f.closed:
                            return
                        self.f.write(b"<svg")
                        self.f.close()
                        if paso == "close":
                            raise OSError(errno.ENOSPC,
                                          "No space left on device")

                def abrir(ruta, modo="r", *args, **kwargs):
                    f = real_open(ruta, modo, *args, **kwargs)
                    return Roto(f) if modo == "xb" else f

                self.fake = FakeRecraft()
                with mock.patch.object(estilo, "urlopen", self.fake.urlopen), \
                        mock.patch.object(generar.os, "link", sin_link), \
                        mock.patch("builtins.open", abrir):
                    self.assert_error(
                        self.ARGV,
                        "No se pudo escribir personajes/luna/generado: No"
                        " space left on device; revisa el espacio en disco y"
                        " vuelve a ejecutar. La hoja se generó y pudo costar"
                        " créditos\n",
                        2,
                    )
                self.assertFalse(
                    os.path.exists(os.path.join(self.luna, "generado")))

    def test_sin_enlaces_duros_fallo_de_chmod_tras_publicar_no_es_error(self):
        # The sheet is complete and paid for: chmod must not undo success.
        def sin_link(*args, **kwargs):
            raise OSError(errno.EPERM, "Operation not permitted")

        real_chmod = os.chmod

        def chmod(ruta, *args, **kwargs):
            if str(ruta).endswith(".svg"):
                raise OSError(errno.EPERM, "Operation not permitted")
            return real_chmod(ruta, *args, **kwargs)

        with mock.patch.object(generar.os, "link", sin_link), \
                mock.patch.object(generar.os, "chmod", chmod):
            code, out, err = run(self.ARGV)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.assert_publicada(out), [])

    def test_carrera_al_crear_generado(self):
        # Another run creates generado/ between the check and mkdir.
        real = os.path.isdir
        destino = os.path.join(self.luna, "generado")

        def isdir(p):
            if p == destino and not real(p):
                os.mkdir(destino)
                return False
            return real(p)

        with mock.patch.object(generar.os.path, "isdir", isdir):
            code, out, err = run(self.ARGV)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.assert_publicada(out), [])

    def test_otra_ejecucion_borra_generado_vacio(self):
        # Another run removes the empty generado/ before mkstemp.
        real = tempfile.mkstemp
        llamadas = []

        def mkstemp(*args, **kwargs):
            llamadas.append(1)
            if len(llamadas) == 1:
                os.rmdir(kwargs["dir"])
            return real(*args, **kwargs)

        with mock.patch.object(generar.tempfile, "mkstemp", mkstemp):
            code, out, err = run(self.ARGV)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.assert_publicada(out), [])

    def test_generado_es_un_archivo(self):
        with open(os.path.join(self.luna, "generado"), "wb") as f:
            f.write(b"x")
        code, out, err = run(self.ARGV)
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.startswith(
            "No se pudo escribir personajes/luna/generado: "), err)
        with open(os.path.join(self.luna, "generado"), "rb") as f:
            self.assertEqual(f.read(), b"x")


class CantidadTest(GenerarBase):
    ARGV = ["personaje", "generar", "bocas", "personajes/luna"]

    def test_rango_invalido_no_llama_a_la_api(self):
        for valor in ("0", "6", "-1", "99", "100000000000000000000"):
            with self.subTest(valor=valor):
                self.assert_error(
                    self.ARGV + ["--cantidad", valor],
                    "--cantidad debe estar entre 1 y 5\n", 0,
                )

    def test_tres_hojas_con_numeros_libres(self):
        os.makedirs(os.path.join(self.luna, "generado"))
        with open(self.generado("bocas-1.svg"), "wb") as f:
            f.write(b"previa")
        code, out, err = run(self.ARGV + ["--cantidad", "3"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(len(self.fake.requests), 6)
        lineas = out.splitlines()
        self.assertEqual(len(lineas), 3)
        for n, linea in zip((2, 3, 4), lineas):
            self.assertTrue(linea.startswith(
                f"Hoja generada: personajes/luna/generado/bocas-{n}.svg."
                " Recórtala con: "
            ), linea)
            with open(self.generado(f"bocas-{n}.svg"), "rb") as f:
                self.assertEqual(f.read(), HOJA_BOCAS)
        with open(self.generado("bocas-1.svg"), "rb") as f:
            self.assertEqual(f.read(), b"previa")
        self.assert_sin_clave(out, err)

    def test_cantidad_1_y_sin_cantidad_generan_una(self):
        for extra in ([], ["--cantidad", "1"]):
            with self.subTest(extra=extra):
                self.fake.requests.clear()
                shutil.rmtree(os.path.join(self.luna, "generado"), True)
                code, out, err = run(self.ARGV + extra)
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(len(out.splitlines()), 1)
                self.assertEqual(len(self.fake.requests), 2)

    def test_rechazo_en_la_segunda_conserva_la_primera(self):
        self.fake.respuestas = [
            respuesta_generacion(), HOJA_BOCAS,
            http_error(402, '{"message":"sin créditos"}'.encode("utf-8")),
        ]
        code, out, err = run(self.ARGV + ["--cantidad", "3"])
        self.assertEqual(code, 1)
        self.assertEqual(err, "Recraft rechazó la solicitud: sin créditos\n")
        self.assertEqual(len(out.splitlines()), 1)
        self.assertTrue(out.startswith(
            "Hoja generada: personajes/luna/generado/bocas-1.svg"))
        self.assertEqual(os.listdir(os.path.join(self.luna, "generado")),
                         ["bocas-1.svg"])
        self.assertEqual(len(self.fake.requests), 3)
        self.assert_sin_clave(out, err)

    def test_otro_fallo_posterior_conserva_las_previas(self):
        self.fake.respuestas = [
            respuesta_generacion(), HOJA_BOCAS, respuesta_generacion(),
            b"<svg",
        ]
        code, out, err = run(self.ARGV + ["--cantidad", "3"])
        self.assertEqual(code, 1)
        self.assertIn("Recraft no devolvió una hoja SVG válida", err)
        self.assertEqual(len(out.splitlines()), 1)
        self.assertEqual(os.listdir(os.path.join(self.luna, "generado")),
                         ["bocas-1.svg"])
        self.assertEqual(len(self.fake.requests), 4)

    def test_primera_hoja_rechazada_no_deja_nada(self):
        self.fake.respuestas[0] = http_error(402, b'{"message":"sin"}')
        self.assert_error(self.ARGV + ["--cantidad", "2"],
                          "Recraft rechazó la solicitud: sin\n", 1)

    def test_comprobaciones_previas_con_cantidad(self):
        with mock.patch.dict(os.environ, {"RECRAFT_API_KEY": ""}):
            self.assert_error(self.ARGV + ["--cantidad", "3"], FALTA_CLAVE, 0)

    def test_manos_solo_con_cantidad_1(self):
        self.fake.respuestas[1] = HOJA_MANOS
        code, out, err = run(
            ["personaje", "generar", "manos", "personajes/luna",
             "--cantidad", "1"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(len(out.splitlines()), 1)
        for valor in ("2", "6", "0"):
            with self.subTest(valor=valor):
                antes = len(self.fake.requests)
                code, out, err = run(
                    ["personaje", "generar", "manos", "personajes/luna",
                     "--cantidad", valor])
                self.assertEqual((code, out), (1, ""))
                self.assertIn("--cantidad solo aplica a bocas", err)
                self.assertIn("omítelo o usa bocas", err)
                self.assertEqual(len(self.fake.requests), antes)

    def test_prompt_de_bocas(self):
        p = generar.PROMPTS["bocas"]
        for texto in ("2 rows of 5", "A, E, I, O, U", "MBP, FV, L, S, R",
                      "no text, no labels", "no numbers", "separate"):
            self.assertIn(texto, p)

    def test_valor_no_entero_en_espanol(self):
        ejemplo = ("Escribe: atta-video personaje generar bocas <personaje>"
                   " --cantidad 3")
        casos = (["--cantidad", "abc"], ["--cantidad", "1.5"],
                 ["--cantidad", ""], ["--cantidad", "\x00"],
                 ["--cantidad", "\x1b"], ["--cantidad"], ["--cantidad="])
        for columns in ("40", "80"):
            for extra in casos:
                with self.subTest(extra=extra, columns=columns):
                    code, out, err = con_columnas(columns, self.ARGV + extra)
                    self.assertEqual((code, out), (2, ""))
                    self.assertIn("--cantidad", err.splitlines()[-1])
                    self.assertTrue(err.endswith(ejemplo + "\n"), err)
                    for malo in ("Traceback", "invalid int",
                                 "expected one argument", "\x00", "\x1b"):
                        self.assertNotIn(malo, err)
                    self.assertEqual(len(self.fake.requests), 0)

    def test_help_menciona_cantidad(self):
        for columns in ("40", "80"):
            with self.subTest(columns=columns):
                code, out, err = con_columnas(
                    columns, ["personaje", "generar", "--help"])
                self.assertEqual((code, err), (0, ""))
                self.assertIn("--cantidad", out)
                self.assertIn("1 a 5", " ".join(out.split()))
                for line in out.splitlines():
                    self.assertLessEqual(len(line), int(columns), line)
                for frase in ENGLISH_ARGPARSE + ("options:",):
                    self.assertNotIn(frase, out)


class ParserTest(unittest.TestCase):
    PROG = "atta-video personaje generar"
    EJEMPLO = "Escribe: atta-video personaje generar bocas <personaje>"

    def assert_spanish(self, text):
        for phrase in ENGLISH_ARGPARSE + ("options:", "positional arguments:",
                                          "choose from"):
            self.assertNotIn(phrase, text)

    def test_help_en_espanol_a_40_y_80_columnas(self):
        for columns in ("40", "80"):
            with self.subTest(columns=columns):
                code, out, err = con_columnas(
                    columns, ["personaje", "generar", "--help"]
                )
                self.assertEqual((code, err), (0, ""))
                flat = " ".join(out.split())
                for texto in ("uso:", "argumentos:", "opciones:", "{bocas,manos}",
                              "personaje", "RECRAFT_API_KEY", "créditos",
                              "estilo_recraft", "generado/",
                              "Muestra esta ayuda y sale."):
                    self.assertIn(texto, flat)
                self.assert_spanish(out)
                for line in out.splitlines():
                    self.assertLessEqual(len(line), int(columns), line)

    def test_help_no_parte_la_distribucion_de_bocas(self):
        for columns in ("40", "80"):
            with self.subTest(columns=columns):
                code, out, err = con_columnas(
                    columns, ["personaje", "generar", "--help"]
                )
                self.assertEqual((code, err), (0, ""))
                filas = [f.replace(" ", " ") for f in out.splitlines()]
                self.assertTrue(
                    any("A E I O U / mbp FV L S r" in f for f in filas), out
                )

    def test_grupo_lista_generar(self):
        for columns in ("40", "80"):
            with self.subTest(columns=columns):
                code, out, err = con_columnas(columns, ["personaje", "--help"])
                self.assertEqual((code, err), (0, ""))
                self.assertIn("<comando>", out)
                self.assertIn("generar Genera con Recraft", " ".join(out.split()))
                self.assert_spanish(out)
                # The command list must not push any line past the width.
                for line in out.splitlines():
                    self.assertLessEqual(len(line), int(columns), line)

    def test_errores_de_uso(self):
        casos = (
            (["personaje", "generar"], self.PROG,
             f"falta bocas o manos. {self.EJEMPLO}"),
            (["personaje", "generar", "bocas"], self.PROG,
             f"falta la carpeta del personaje. {self.EJEMPLO}"),
            (["personaje", "generar", "pies", "luna"], self.PROG,
             f"tipo de hoja no válido: pies; usa bocas o manos. {self.EJEMPLO}"),
            # An unknown option is named, not its value read as the type.
            (["personaje", "generar", "--bogus", "valor", "bocas", "luna"],
             self.PROG,
             f"opción no reconocida: --bogus. {self.EJEMPLO}"),
            (["personaje", "generar", "--bogus=valor", "pies", "luna"],
             self.PROG,
             f"opción no reconocida: --bogus. {self.EJEMPLO}"),
            # A negative number is a positional for argparse, not an option.
            (["personaje", "generar", "boca", "-1"], self.PROG,
             f"tipo de hoja no válido: boca; usa bocas o manos. {self.EJEMPLO}"),
            # Control characters in an unknown option are not printed raw.
            (["personaje", "generar", "--bo\x1bgus", "pies", "luna"],
             self.PROG,
             f"opción no reconocida: '--bo\\x1bgus'. {self.EJEMPLO}"),
            # Leftover words are reported by the top-level parser.
            (["personaje", "generar", "bocas", "luna", "extra"], "atta-video",
             "argumentos no reconocidos: extra. Usa --help para ver la ayuda."),
            (["personaje", "generar", "bocas", "luna", "--bogus", "valor"],
             "atta-video",
             "argumentos no reconocidos: --bogus valor. Usa --help para ver"
             " la ayuda."),
        )
        for columns in ("40", "80"):
            for argv, prog, mensaje in casos:
                with self.subTest(argv=argv, columns=columns):
                    code, out, err = con_columnas(columns, argv)
                    self.assertEqual((code, out), (2, ""))
                    self.assertNotIn("Comando desconocido", err)
                    self.assertTrue(err.startswith("uso: "), err)
                    self.assertTrue(
                        err.endswith(f"{prog}: error: {mensaje}\n"), err
                    )
                    self.assert_spanish(err)
                    for line in err.splitlines()[:-1]:
                        self.assertLessEqual(len(line), int(columns), line)

    def test_no_es_comando_desconocido(self):
        with mock.patch.dict(os.environ, {"RECRAFT_API_KEY": ""}):
            code, out, err = run(["personaje", "generar", "bocas", "/no/existe"])
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(
            err, "La carpeta /no/existe no existe: revisa la ruta y vuelve a"
            " ejecutar\n"
        )


if __name__ == "__main__":
    unittest.main()
