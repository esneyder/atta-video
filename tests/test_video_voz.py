import contextlib
import http.server
import io
import json
import os
import subprocess
import tempfile
import threading
import unittest
from unittest import mock
from urllib.error import HTTPError, URLError

from atta_video import video_voz
from atta_video.cli import main
from atta_video.video_nuevo import GUION

SECRET = "sk-TEST-SECRET"
VOCES = (
    "Albert              en_US    # Hello\n"
    "Paulina             es_MX    # Hola, me llamo Paulina.\n"
)
VOCES_MONICA = "Mónica              es_ES    # Hola, me llamo Mónica.\n"


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def escribir(ruta, texto):
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(texto)


def leer_json(ruta):
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


class Fakes:
    """Stand-ins for the network, `which`, `say`, `ffmpeg` and whisper."""

    def __init__(self, drops=(), voces=VOCES):
        self.requests = []
        self.calls = []
        self.drops = list(drops)
        self.voces = voces
        self.faltan = set()
        self.whisper = 0
        self.http_error = None
        self.whisper_salida = None
        self.whisper_codigo = 0
        self.kwargs = []
        self.colgado = None
        self.dichos = []

    def which(self, nombre):
        return None if nombre in self.faltan else "/opt/bin/" + nombre

    def urlopen(self, req, timeout=None):
        self.requests.append((req, timeout))
        if self.http_error is not None:
            raise self.http_error
        body = json.loads(req.data.decode("utf-8"))
        return io.BytesIO(("MP3:" + body["text"]).encode("utf-8"))

    def run(self, argv, **kwargs):
        self.calls.append(list(argv))
        self.kwargs.append(kwargs)
        tool = os.path.basename(argv[0])
        if self.colgado is not None and self.colgado(argv):
            raise subprocess.TimeoutExpired(argv, kwargs.get("timeout"))
        if tool == "say":
            if argv[1:] == ["-v", "?"]:
                return subprocess.CompletedProcess(argv, 0, self.voces, "")
            with open(argv[argv.index("-f") + 1], encoding="utf-8") as f:
                texto = f.read()
            self.dichos.append(texto)
            with open(argv[argv.index("-o") + 1], "wb") as f:
                f.write(("AIFF:" + texto).encode("utf-8"))
        elif tool == "ffmpeg":
            with open(argv[argv.index("-i") + 1], "rb") as f:
                data = f.read()
            with open(argv[-1], "wb") as f:
                f.write(data)
        elif tool == "whisper-cli":
            with open(argv[argv.index("-f") + 1], "rb") as f:
                texto = f.read().decode("utf-8").split(":", 1)[1]
            palabras = texto.split()
            drop = self.drops[self.whisper] if self.whisper < len(self.drops) else 0
            self.whisper += 1
            if drop:
                palabras = palabras[:-drop]
            if self.whisper_codigo:
                return subprocess.CompletedProcess(argv, self.whisper_codigo, "", "")
            items = [
                {"offsets": {"from": i * 500, "to": i * 500 + 400}, "text": " " + p}
                for i, p in enumerate(palabras)
            ]
            salida = self.whisper_salida
            if salida is None:
                salida = json.dumps({"transcription": items})
            with open(argv[argv.index("-of") + 1] + ".json", "w") as f:
                f.write(salida)
        return subprocess.CompletedProcess(argv, 0, "", "")


class VideoVozBase(unittest.TestCase):
    clave = SECRET

    def setUp(self):
        self._old = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(os.chdir, self._old)
        escribir("personajes/luna/personaje.json", json.dumps({"nombre": "Luna", "voz": "abc123"}))
        escribir("videos/demo/guion.md", GUION)
        escribir("videos/demo/config.json", json.dumps({"personaje": "luna"}))
        self.home = os.path.join(self._tmp.name, "home")
        self.modelo = os.path.join(self.home, ".cache", "atta-video", "ggml-small.bin")
        escribir(self.modelo, "modelo")
        self.fakes = Fakes()
        env = {k: v for k, v in os.environ.items() if k not in (video_voz.CLAVE, video_voz.MODELO_ENV)}
        env["HOME"] = self.home
        if self.clave is not None:
            env[video_voz.CLAVE] = self.clave
        for patcher in (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(video_voz, "urlopen", self.fakes.urlopen),
            mock.patch.object(video_voz.subprocess, "run", self.fakes.run),
            mock.patch.object(video_voz.shutil, "which", self.fakes.which),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def config(self, data):
        escribir("videos/demo/config.json", json.dumps(data))

    def personaje(self, data):
        escribir("personajes/luna/personaje.json", json.dumps(data))

    def voz(self):
        return sorted(os.listdir("videos/demo/voz"))

    def todo_el_texto(self):
        partes = []
        for root, _, files in os.walk("."):
            for name in files:
                if root.startswith("./videos/demo/voz"):
                    with open(os.path.join(root, name), "rb") as f:
                        partes.append(f.read().decode("utf-8", "replace"))
        return "\n".join(partes)

    def assert_nada_escrito(self):
        self.assertFalse(os.path.exists("videos/demo/voz"))
        self.assertEqual(self.fakes.requests, [])


class ElevenLabsTest(VideoVozBase):
    def test_criterio_1_tres_escenas(self):
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, out, err), (0, "Voz: ElevenLabs (abc123) — 3 escenas\n", ""))
        self.assertEqual(
            self.voz(),
            ["escena-1.json", "escena-1.mp3", "escena-2.json", "escena-2.mp3",
             "escena-3.json", "escena-3.mp3"],
        )
        datos = leer_json("videos/demo/voz/escena-2.json")
        self.assertEqual(datos["motor"], "elevenlabs")
        self.assertEqual(
            datos["texto"],
            "Desarrollo: el personaje explica la idea principal con un ejemplo sencillo.",
        )
        self.assertEqual(datos["palabras"][0], {"palabra": "Desarrollo:", "inicio": 0.0, "fin": 0.4})
        self.assertEqual(datos["palabras"][1], {"palabra": "el", "inicio": 0.5, "fin": 0.9})
        self.assertEqual(len(datos["palabras"]), 11)
        with open("videos/demo/voz/escena-1.mp3", "rb") as f:
            self.assertTrue(f.read().startswith(b"MP3:Presentaci"))
        self.assertEqual(len(self.fakes.requests), 3)
        for req, timeout in self.fakes.requests:
            self.assertEqual(
                req.full_url,
                "https://api.elevenlabs.io/v1/text-to-speech/abc123"
                "?output_format=mp3_44100_128",
            )
            self.assertEqual(req.get_method(), "POST")
            self.assertEqual(req.get_header("Xi-api-key"), SECRET)
            self.assertEqual(json.loads(req.data)["model_id"], "eleven_multilingual_v2")
            self.assertTrue(timeout)

    def test_whisper_invocado_en_espanol_con_modelo_small(self):
        run(["video", "voz", "videos/demo"])
        whisper = [c for c in self.fakes.calls if c[0].endswith("whisper-cli")]
        self.assertEqual(len(whisper), 3)
        for call in whisper:
            self.assertEqual(call[call.index("-l") + 1], "es")
            self.assertEqual(call[call.index("-m") + 1], self.modelo)
        self.assertFalse([c for c in self.fakes.calls if c[0].endswith("say")])

    def test_criterio_2_voz_del_video_prevalece(self):
        self.config({"personaje": "luna", "voz": "videoVoz_9"})
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, out, err), (0, "Voz: ElevenLabs (videoVoz_9) — 3 escenas\n", ""))
        for req, _ in self.fakes.requests:
            self.assertIn("/text-to-speech/videoVoz_9?", req.full_url)
            self.assertNotIn("abc123", req.full_url)

    def test_voz_solo_en_video(self):
        self.personaje({"nombre": "Luna"})
        self.config({"personaje": "luna", "voz": "xyz"})
        code, out, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, out), (0, "Voz: ElevenLabs (xyz) — 3 escenas\n"))

    def test_una_escena_en_singular(self):
        escribir("videos/demo/guion.md", "# T\n\n## Escena 1\n\nHola a todos.\n")
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, out, err), (0, "Voz: ElevenLabs (abc123) — 1 escena\n", ""))
        self.assertEqual(self.voz(), ["escena-1.json", "escena-1.mp3"])

    def test_numero_de_escena_del_encabezado_y_texto_multilinea(self):
        escribir(
            "videos/demo/guion.md",
            "## Escena 1\nUna línea\ny otra.\n\n## Escena 2\nFin.\n",
        )
        code, _, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)
        self.assertEqual(leer_json("videos/demo/voz/escena-1.json")["texto"], "Una línea y otra.")

    def test_falta_voz_con_clave(self):
        self.personaje({"nombre": "Luna"})
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(
            err,
            'Falta la voz: define "voz" en personaje.json o en config.json'
            " de videos/demo\n",
        )
        self.assert_nada_escrito()

    def test_falta_voz_sin_personaje_json(self):
        os.remove("personajes/luna/personaje.json")
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertIn("Falta la voz", err)
        self.assert_nada_escrito()

    def test_personaje_json_roto(self):
        escribir("personajes/luna/personaje.json", "{")
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertIn("personaje.json no es JSON válido", err)
        self.assert_nada_escrito()

    def test_voz_invalida_en_video(self):
        for voz in ("", "a\x00b", 5, None, ["x"], "../x", "a/b", "a b", "a?x=1", "x" * 65):
            with self.subTest(voz=voz):
                self.config({"personaje": "luna", "voz": voz})
                code, out, err = run(["video", "voz", "videos/demo"])
                self.assertEqual((code, out), (1, ""))
                self.assertIn("La voz de config.json no es válida", err)
                self.assertIn("id de ElevenLabs", err)
                self.assertNotIn("Traceback", err)
                self.assert_nada_escrito()

    def test_voz_invalida_en_personaje(self):
        for voz in ("", "a\x00b", 5, "a/b"):
            with self.subTest(voz=voz):
                self.personaje({"nombre": "Luna", "voz": voz})
                code, out, err = run(["video", "voz", "videos/demo"])
                self.assertEqual((code, out), (1, ""))
                self.assertIn("La voz de personaje.json no es válida", err)
                self.assert_nada_escrito()

    def test_voz_64_caracteres_valida(self):
        self.config({"personaje": "luna", "voz": "A" * 64})
        code, _, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)

    def test_criterio_4_aviso_82(self):
        escribir(
            "videos/demo/guion.md",
            "## Escena 1\nuno dos tres.\n\n"
            "## Escena 2\n" + " ".join(f"p{i}" for i in range(17)) + "\n\n"
            "## Escena 3\ncuatro cinco.\n",
        )
        self.fakes.drops = [0, 3, 0]
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)
        self.assertEqual(out, "Voz: ElevenLabs (abc123) — 3 escenas\n")
        self.assertEqual(err, "Escena 2: la voz dice 82% del guion\n")
        self.assertEqual(len(self.voz()), 6)

    def test_90_exacto_no_avisa(self):
        escribir(
            "videos/demo/guion.md",
            "## Escena 1\n" + " ".join(f"w{i}" for i in range(10)) + "\n",
        )
        self.fakes.drops = [1]
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, err), (0, ""))

    def test_89_avisa_redondeo_hacia_abajo(self):
        escribir(
            "videos/demo/guion.md",
            "## Escena 1\n" + " ".join(f"w{i}" for i in range(19)) + "\n",
        )
        self.fakes.drops = [2]  # 17/19 = 89.47 %
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, err), (0, "Escena 1: la voz dice 89% del guion\n"))

    def test_porcentaje_normaliza_acentos_y_puntuacion(self):
        self.assertEqual(
            video_voz.porcentaje("¡Él está aquí, señor!", ["el", "ESTA", "aqui...", "Señor"]),
            100,
        )
        self.assertEqual(video_voz.porcentaje("a a b", ["a"]), 33)
        self.assertEqual(video_voz.porcentaje("", []), 100)

    def test_criterio_8_clave_no_aparece(self):
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)
        self.assertNotIn(SECRET, out + err)
        self.assertNotIn(SECRET, self.todo_el_texto())
        for req, _ in self.fakes.requests:
            self.assertNotIn(SECRET, req.full_url)
            self.assertNotIn(SECRET.encode(), req.data)

    def test_criterio_8_error_401_con_cuerpo_que_contiene_la_clave(self):
        for codigo in (401, 429, 500, 503):
            with self.subTest(codigo=codigo):
                self.fakes.http_error = HTTPError(
                    "https://api.elevenlabs.io/x", codigo, "err",
                    {"xi-api-key": SECRET}, io.BytesIO(f"bad key {SECRET}".encode()),
                )
                code, out, err = run(["video", "voz", "videos/demo"])
                self.assertEqual(code, 1)
                self.assertEqual(
                    err,
                    f"Escena 1: ElevenLabs respondió {codigo}:"
                    " revisa ELEVENLABS_API_KEY y la voz abc123\n",
                )
                self.assertNotIn(SECRET, out + err)
                self.assertNotIn(SECRET, self.todo_el_texto())
                self.assertEqual(
                    [n for n in self.voz() if n.startswith("escena")], []
                )

    def test_red_caida_y_timeout(self):
        for exc in (
            URLError(f"fallo {SECRET}"),
            TimeoutError(f"timed out {SECRET}"),
            ConnectionResetError(f"reset {SECRET}"),
        ):
            with self.subTest(exc=type(exc).__name__):
                self.fakes.http_error = exc
                code, out, err = run(["video", "voz", "videos/demo"])
                self.assertEqual(code, 1)
                self.assertEqual(
                    err,
                    "Escena 1: No se pudo conectar con ElevenLabs:"
                    " revisa la red y vuelve a ejecutar\n",
                )
                self.assertNotIn(SECRET, out + err)

    def test_fallo_en_escena_2_conserva_escena_1(self):
        original = self.fakes.urlopen
        llamadas = []

        def urlopen(req, timeout=None):
            llamadas.append(req)
            if len(llamadas) == 2:
                raise URLError("down")
            return original(req, timeout)

        with mock.patch.object(video_voz, "urlopen", urlopen):
            code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertIn("Escena 2: No se pudo conectar con ElevenLabs", err)
        self.assertEqual(self.voz(), ["escena-1.json", "escena-1.mp3"])
        self.assertEqual(len(llamadas), 2)

    def test_whisper_salida_no_valida(self):
        for salida in ("no json", "[]", '{"transcription": 5}',
                       '{"transcription": [{"text": " a"}]}',
                       '{"transcription": [{"offsets": {"from": "0", "to": 1}, "text": "a"}]}'):
            with self.subTest(salida=salida):
                self.fakes.whisper_salida = salida
                code, out, err = run(["video", "voz", "videos/demo"])
                self.assertEqual(code, 1)
                self.assertEqual(
                    err,
                    "Escena 1: whisper-cli no devolvió tiempos por palabra válidos;"
                    " revisa el modelo small y vuelve a ejecutar\n",
                )
                self.assertEqual(self.voz(), [])

    def test_whisper_falla_en_escena(self):
        self.fakes.whisper_codigo = 3
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "Escena 1: whisper-cli falló (código 3);"
            " revisa la instalación y vuelve a ejecutar\n",
        )

    def test_herramienta_desaparece_al_ejecutar(self):
        def run_falla(argv, **kwargs):
            raise FileNotFoundError(2, "No such file or directory")

        with mock.patch.object(video_voz.subprocess, "run", run_falla):
            code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertIn("Escena 1: no se pudo ejecutar ffmpeg", err)
        self.assertNotIn("Traceback", err)

    def test_whisper_ignora_marcas_y_vacios(self):
        self.fakes.whisper_salida = json.dumps({"transcription": [
            {"offsets": {"from": 0, "to": 10}, "text": "[_BEG_]"},
            {"offsets": {"from": 0, "to": 10}, "text": "  "},
            {"offsets": {"from": 10, "to": 1250}, "text": " Hola"},
        ]})
        escribir("videos/demo/guion.md", "## Escena 1\nHola\n")
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(
            leer_json("videos/demo/voz/escena-1.json")["palabras"],
            [{"palabra": "Hola", "inicio": 0.01, "fin": 1.25}],
        )

    def test_escritura_falla_sin_parciales(self):
        real = os.replace

        def replace(src, dst):
            if dst.endswith("escena-2.json"):
                raise OSError(28, "No space left on device")
            return real(src, dst)

        with mock.patch.object(video_voz.os, "replace", replace):
            code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "Escena 2: no se pudo escribir videos/demo/voz/escena-2:"
            " No space left on device; revisa el espacio en disco"
            " y vuelve a ejecutar\n",
        )
        self.assertEqual(self.voz(), ["escena-1.json", "escena-1.mp3"])

    def test_reejecutar_reemplaza(self):
        run(["video", "voz", "videos/demo"])
        code, _, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)
        self.assertEqual(len(self.voz()), 6)

    def test_carpeta_voz_es_archivo(self):
        escribir("videos/demo/voz", "x")
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertIn("No se pudo crear videos/demo/voz", err)
        self.assertNotIn("Traceback", err)

    def test_toda_herramienta_lleva_timeout(self):
        code, _, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)
        self.assertTrue(self.fakes.kwargs)
        for argv, kwargs in zip(self.fakes.calls, self.fakes.kwargs):
            with self.subTest(argv=argv[0]):
                self.assertIsInstance(kwargs.get("timeout"), (int, float))
                self.assertGreater(kwargs["timeout"], 0)

    def test_herramienta_colgada_en_escena_2_conserva_escena_1(self):
        cuenta = []

        def colgado(argv):
            if argv[0].endswith("whisper-cli"):
                cuenta.append(argv)
                return len(cuenta) == 2
            return False

        self.fakes.colgado = colgado
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            f"Escena 2: whisper-cli no terminó en {video_voz.TIMEOUT_WHISPER} s;"
            " revisa la instalación y vuelve a ejecutar\n",
        )
        self.assertNotIn("Traceback", err)
        self.assertEqual(self.voz(), ["escena-1.json", "escena-1.mp3"])

    def test_ffmpeg_colgado(self):
        self.fakes.colgado = lambda argv: argv[0].endswith("ffmpeg")
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            f"Escena 1: ffmpeg no terminó en {video_voz.TIMEOUT_HERRAMIENTA} s;"
            " revisa la instalación y vuelve a ejecutar\n",
        )
        self.assertEqual(self.voz(), [])

    def test_audio_demasiado_grande(self):
        def urlopen(req, timeout=None):
            return io.BytesIO(b"x" * 11)

        with mock.patch.object(video_voz, "MAX_AUDIO", 10), \
                mock.patch.object(video_voz, "urlopen", urlopen):
            code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "Escena 1: ElevenLabs devolvió un audio de más de 10 bytes:"
            " acorta la escena y vuelve a ejecutar\n",
        )
        self.assertEqual(self.voz(), [])

    def test_audio_en_el_tope_se_acepta(self):
        def urlopen(req, timeout=None):
            return io.BytesIO(b"MP3:abcdef")

        with mock.patch.object(video_voz, "MAX_AUDIO", 10), \
                mock.patch.object(video_voz, "urlopen", urlopen):
            code, _, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)
        with open("videos/demo/voz/escena-1.mp3", "rb") as f:
            self.assertEqual(f.read(), b"MP3:abcdef")

    def test_reejecutar_con_fallo_en_json_conserva_el_par_anterior(self):
        self.assertEqual(run(["video", "voz", "videos/demo"])[0], 0)
        antes = {}
        for nombre in self.voz():
            with open(os.path.join("videos/demo/voz", nombre), "rb") as f:
                antes[nombre] = f.read()
        escribir("videos/demo/guion.md", GUION.replace("Presentación", "Saludo"))
        real = os.replace

        def replace(src, dst):
            if dst.endswith("escena-2.json") and src.endswith(".json.tmp"):
                raise OSError(28, "No space left on device")
            return real(src, dst)

        with mock.patch.object(video_voz.os, "replace", replace):
            code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertIn("Escena 2: no se pudo escribir", err)
        self.assertEqual(self.voz(), sorted(antes))
        for nombre in ("escena-2.json", "escena-2.mp3", "escena-3.json", "escena-3.mp3"):
            with open(os.path.join("videos/demo/voz", nombre), "rb") as f:
                self.assertEqual(f.read(), antes[nombre], nombre)
        with open("videos/demo/voz/escena-1.json", "rb") as f:
            self.assertNotEqual(f.read(), antes["escena-1.json"])

    def test_temporales_con_nombre_unico(self):
        origenes = []
        real = os.replace

        def replace(src, dst):
            origenes.append(os.path.basename(src))
            return real(src, dst)

        with mock.patch.object(video_voz.os, "replace", replace):
            run(["video", "voz", "videos/demo"])
            run(["video", "voz", "videos/demo"])
        temporales = [o for o in origenes if o.endswith(".tmp")]
        self.assertEqual(len(temporales), 12)
        self.assertEqual(len(temporales), len(set(temporales)))
        self.assertEqual(len(self.voz()), 6)
        for nombre in self.voz():
            modo = os.stat(os.path.join("videos/demo/voz", nombre)).st_mode & 0o777
            self.assertEqual(modo, 0o644, nombre)

    def test_redireccion_no_lleva_la_clave(self):
        vistos = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                vistos.append((self.path, self.headers.get("xi-api-key")))
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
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
        url = f"http://127.0.0.1:{server.server_port}/v1/{{}}"
        with mock.patch.object(video_voz, "URL", url), \
                mock.patch.object(video_voz, "urlopen", video_voz._abrir):
            code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "Escena 1: ElevenLabs respondió 302: revisa ELEVENLABS_API_KEY"
            " y la voz abc123\n",
        )
        self.assertEqual(vistos, [("/v1/abc123", SECRET)])
        self.assertNotIn(SECRET, out + err)

    def test_clave_no_se_copia_en_redirecciones(self):
        req = video_voz._peticion("hola", "abc123", SECRET)
        self.assertEqual(req.get_header("Xi-api-key"), SECRET)
        self.assertNotIn("Xi-api-key", req.headers)

    def test_clave_solo_desde_el_entorno(self):
        escribir("videos/demo/.env", f"ELEVENLABS_API_KEY={SECRET}")
        with mock.patch.dict(os.environ, {video_voz.CLAVE: "otra"}):
            run(["video", "voz", "videos/demo"])
        self.assertEqual(self.fakes.requests[0][0].get_header("Xi-api-key"), "otra")


class HerramientasTest(VideoVozBase):
    def test_falta_cada_herramienta(self):
        for tool, texto in (
            ("ffmpeg", "Falta ffmpeg: instálalo (brew install ffmpeg)"),
            ("whisper-cli", "Falta whisper-cli: instálalo (brew install whisper-cpp)"),
        ):
            with self.subTest(tool=tool):
                self.fakes.faltan = {tool}
                code, out, err = run(["video", "voz", "videos/demo"])
                self.assertEqual((code, out), (1, ""))
                self.assertIn(texto, err)
                self.assertIn("vuelve a ejecutar", err)
                self.assert_nada_escrito()

    def test_falta_modelo(self):
        os.remove(self.modelo)
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(
            err,
            f"Falta el modelo small de whisper en {self.modelo}:"
            " descarga ggml-small.bin ahí o define ATTA_WHISPER_MODEL"
            " y vuelve a ejecutar\n",
        )
        self.assert_nada_escrito()

    def test_modelo_desde_variable(self):
        escribir("otro/m.bin", "m")
        with mock.patch.dict(os.environ, {video_voz.MODELO_ENV: "otro/m.bin"}):
            code, _, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)
        whisper = [c for c in self.fakes.calls if c[0].endswith("whisper-cli")][0]
        self.assertEqual(whisper[whisper.index("-m") + 1], "otro/m.bin")

    def test_modelo_variable_vacia_usa_el_predeterminado(self):
        # The environment cannot hold NUL; an empty value falls back.
        with mock.patch.dict(os.environ, {video_voz.MODELO_ENV: ""}):
            code, _, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)
        whisper = [c for c in self.fakes.calls if c[0].endswith("whisper-cli")][0]
        self.assertEqual(whisper[whisper.index("-m") + 1], self.modelo)

    def test_modelo_no_depende_de_la_carpeta_actual(self):
        otra = os.path.join(self._tmp.name, "otra")
        os.makedirs(otra)
        os.chdir(otra)
        escribir("personajes/luna/personaje.json", json.dumps({"nombre": "Luna", "voz": "abc123"}))
        escribir("videos/demo/guion.md", GUION)
        escribir("videos/demo/config.json", json.dumps({"personaje": "luna"}))
        self.assertFalse(os.path.exists("modelos"))
        code, _, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)
        whisper = [c for c in self.fakes.calls if c[0].endswith("whisper-cli")][0]
        self.assertEqual(whisper[whisper.index("-m") + 1], self.modelo)

    def test_modelo_antiguo_en_modelos_no_se_usa(self):
        os.remove(self.modelo)
        escribir("modelos/ggml-small.bin", "viejo")
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertIn("Falta el modelo small", err)

    def test_modelo_predeterminado_sigue_a_home_y_es_absoluto(self):
        self.assertEqual(video_voz.modelo_predeterminado(), self.modelo)
        self.assertTrue(os.path.isabs(video_voz.modelo_predeterminado()))
        with mock.patch.dict(os.environ, {"HOME": "/otro/home"}):
            self.assertEqual(
                video_voz.modelo_predeterminado(),
                "/otro/home/.cache/atta-video/ggml-small.bin",
            )

    def test_modelo_es_carpeta(self):
        os.remove(self.modelo)
        os.makedirs(self.modelo)
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertIn("Falta el modelo small", err)


class EntradasTest(VideoVozBase):
    def test_carpeta_inexistente(self):
        for carpeta in ("videos/nada", "", "a\x00b"):
            with self.subTest(carpeta=carpeta):
                code, out, err = run(["video", "voz", carpeta])
                self.assertEqual((code, out), (1, ""))
                self.assertIn("No existe la carpeta de video", err)
                self.assertIn("atta-video video nuevo", err)
                self.assertNotIn("Traceback", err)

    def test_sin_guion(self):
        os.remove("videos/demo/guion.md")
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertIn("Falta guion.md en videos/demo", err)
        self.assert_nada_escrito()

    def test_guion_sin_escenas_o_mal_numerado(self):
        for guion in (
            "# Solo título\n",
            "## Escena 2\nHola\n",
            "## Escena 1\nHola\n## Escena 3\nAdiós\n",
            "## Escena 1\nHola\n## Escena 1\nOtra\n",
            "## Escena uno\nHola\n",
            "## Intro\nHola\n",
            "## Escena 1\n\n## Escena 2\nHola\n",
        ):
            with self.subTest(guion=guion):
                escribir("videos/demo/guion.md", guion)
                code, out, err = run(["video", "voz", "videos/demo"])
                self.assertEqual((code, out), (1, ""))
                self.assertIn("guion.md", err)
                self.assertIn("## Escena", err)
                self.assert_nada_escrito()

    def test_guion_no_utf8(self):
        with open("videos/demo/guion.md", "wb") as f:
            f.write(b"\xff\xfe## Escena 1")
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertIn("No se pudo leer videos/demo/guion.md", err)

    def test_config_ausente_ilegible_o_no_objeto(self):
        for contenido in (None, "{", "[1]", '"x"'):
            with self.subTest(contenido=contenido):
                if contenido is None:
                    os.remove("videos/demo/config.json")
                else:
                    escribir("videos/demo/config.json", contenido)
                code, out, err = run(["video", "voz", "videos/demo"])
                self.assertEqual((code, out), (1, ""))
                self.assertIn("config.json", err)
                self.assertIn("videos/demo", err)
                self.assert_nada_escrito()
                escribir("videos/demo/config.json", json.dumps({"personaje": "luna"}))

    def test_personaje_invalido(self):
        for personaje in ("", "a\x00b", 5, None, "../luna", "a/b", "."):
            with self.subTest(personaje=personaje):
                self.config({"personaje": personaje})
                code, out, err = run(["video", "voz", "videos/demo"])
                self.assertEqual((code, out), (1, ""))
                self.assertIn("El personaje de config.json no es válido", err)
                self.assertNotIn("Traceback", err)
                self.assert_nada_escrito()

    def test_falta_personaje_en_config(self):
        self.config({})
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertIn('Falta "personaje" en videos/demo/config.json', err)

    def test_personaje_inexistente(self):
        self.config({"personaje": "sol"})
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(
            err,
            "No existe el personaje sol en personajes/."
            " Créalo con: atta-video personaje crear sol\n",
        )


class RespaldoLocalTest(VideoVozBase):
    clave = None

    def test_criterio_3_sin_clave(self):
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(
            (code, out, err), (0, "Voz: respaldo local (sin ELEVENLABS_API_KEY)\n", "")
        )
        self.assertEqual(self.fakes.requests, [])
        self.assertEqual(len(self.voz()), 6)
        for n in (1, 2, 3):
            datos = leer_json(f"videos/demo/voz/escena-{n}.json")
            self.assertEqual(datos["motor"], "local")
            self.assertTrue(datos["palabras"])
        say = [c for c in self.fakes.calls if c[0].endswith("say") and c[1:] != ["-v", "?"]]
        self.assertEqual(len(say), 3)
        self.assertEqual(say[0][say[0].index("-v") + 1], "Paulina")
        mp3 = [c for c in self.fakes.calls if c[0].endswith("ffmpeg") and c[-1].endswith(".mp3")]
        self.assertEqual(len(mp3), 3)

    def test_clave_vacia_es_respaldo(self):
        with mock.patch.dict(os.environ, {video_voz.CLAVE: ""}):
            code, out, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, out), (0, "Voz: respaldo local (sin ELEVENLABS_API_KEY)\n"))
        self.assertEqual(self.fakes.requests, [])

    def test_sin_voz_no_hace_falta(self):
        self.personaje({"nombre": "Luna"})
        code, _, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)

    def test_monica_si_no_hay_paulina(self):
        self.fakes.voces = VOCES_MONICA
        code, _, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)
        say = [c for c in self.fakes.calls if c[0].endswith("say") and c[1:] != ["-v", "?"]]
        self.assertEqual(say[0][say[0].index("-v") + 1], "Mónica")

    def test_sin_voz_espanola(self):
        self.fakes.voces = "Albert  en_US  # Hello\n"
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, out), (1, ""))
        self.assertIn("Falta la voz Paulina o Mónica de macOS", err)
        self.assert_nada_escrito()

    def test_falta_say(self):
        self.fakes.faltan = {"say"}
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, out), (1, ""))
        self.assertIn("Falta say", err)
        self.assertIn(video_voz.CLAVE, err)
        self.assert_nada_escrito()

    def test_toda_herramienta_local_lleva_timeout(self):
        code, _, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)
        herramientas = {os.path.basename(c[0]) for c in self.fakes.calls}
        self.assertEqual(herramientas, {"say", "ffmpeg", "whisper-cli"})
        for argv, kwargs in zip(self.fakes.calls, self.fakes.kwargs):
            with self.subTest(argv=argv):
                self.assertIsInstance(kwargs.get("timeout"), (int, float))
                self.assertGreater(kwargs["timeout"], 0)

    def test_lista_de_voces_colgada(self):
        self.fakes.colgado = lambda argv: argv[1:] == ["-v", "?"]
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(
            err,
            f"say no terminó en {video_voz.TIMEOUT_VOCES} s;"
            " revisa la instalación y vuelve a ejecutar\n",
        )
        self.assert_nada_escrito()

    def test_say_colgado(self):
        self.fakes.colgado = lambda argv: argv[0].endswith("say") and "-o" in argv
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            f"Escena 1: say no terminó en {video_voz.TIMEOUT_HERRAMIENTA} s;"
            " revisa la instalación y vuelve a ejecutar\n",
        )
        self.assertEqual(self.voz(), [])

    def test_texto_con_guion_inicial_va_por_archivo(self):
        escribir("videos/demo/guion.md", "## Escena 1\n-v Alex hola\n")
        code, _, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)
        say = [c for c in self.fakes.calls if c[0].endswith("say") and c[1:] != ["-v", "?"]]
        self.assertNotIn("-v Alex hola", say[0])
        self.assertIn("-f", say[0])


class PronunciacionMixin:
    GUION_P = "# Guion\n\n## Escena 1\n\nAtta es genial. atta, ATTA y Attalea y Atták.\n"

    def preparar(self, pron):
        escribir("videos/demo/guion.md", self.GUION_P)
        self.config({"personaje": "luna", "pronunciacion": pron})

    def textos_enviados(self):
        if self.clave:
            return [json.loads(req.data)["text"] for req, _ in self.fakes.requests]
        return list(self.fakes.dichos)

    def test_reemplaza_palabra_completa_sin_mayusculas(self):
        self.preparar({"Atta": "Áta"})
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, err), (0, ""))
        esperado = "Áta es genial. Áta, Áta y Attalea y Atták."
        self.assertEqual(self.textos_enviados(), [esperado])
        self.assertEqual(leer_json("videos/demo/voz/escena-1.json")["texto"], esperado)

    def test_guion_no_cambia(self):
        self.preparar({"Atta": "Áta"})
        with open("videos/demo/guion.md", "rb") as f:
            antes = f.read()
        run(["video", "voz", "videos/demo"])
        with open("videos/demo/guion.md", "rb") as f:
            self.assertEqual(f.read(), antes)

    def test_sin_falso_positivo_de_fidelidad(self):
        self.preparar({"Atta": "Áta"})
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, err), (0, ""))

    def test_aviso_compara_con_texto_reemplazado(self):
        self.preparar({"Atta": "Áta"})
        self.fakes.drops = [6]
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)
        self.assertRegex(err, r"^Escena 1: la voz dice \d+% del guion\n$")

    def test_valor_no_texto(self):
        for valor in (5, None, True, [], {}, 1.5):
            with self.subTest(valor=valor):
                self.preparar({"Atta": valor})
                code, out, err = run(["video", "voz", "videos/demo"])
                self.assertEqual((code, out), (1, ""))
                self.assertIn(
                    "Cada pronunciación de config.json debe ser un texto: Atta", err
                )
                self.assertNotIn("Traceback", err)
                self.assert_nada_escrito()
                self.assertEqual(self.fakes.calls, [])

    def test_primer_valor_no_texto_en_orden(self):
        self.preparar({"ok": "x", "Zeta": 1, "Beta": 2})
        _, _, err = run(["video", "voz", "videos/demo"])
        self.assertIn("texto: Zeta", err)

    def test_no_objeto(self):
        for valor in ([], "x", 3, None):
            with self.subTest(valor=valor):
                self.preparar(valor)
                code, out, err = run(["video", "voz", "videos/demo"])
                self.assertEqual((code, out), (1, ""))
                self.assertIn("pronunciacion de config.json debe ser un objeto", err)
                self.assertNotIn("Traceback", err)
                self.assert_nada_escrito()

    def test_claves_con_caracteres_de_regex(self):
        escribir("videos/demo/guion.md", "# G\n\n## Escena 1\n\nUsa C++ y a.b y ( ahora axb.\n")
        self.config({"personaje": "luna", "pronunciacion": {"C++": "ce más más", "a.b": "a punto b", "(": "paréntesis"}})
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.textos_enviados(), ["Usa ce más más y a punto b y paréntesis ahora axb."])

    def test_valor_se_inserta_literal(self):
        for valor in (r"\1", r"\g<0>", "\\"):
            with self.subTest(valor=valor):
                self.preparar({"Atta": valor})
                run(["video", "voz", "videos/demo"])
                self.assertTrue(self.textos_enviados()[-1].startswith(valor + " es genial"))

    def test_clave_vacia_o_espacios_se_ignora(self):
        self.preparar({"": "X", "   ": "Y", "Atta": "Áta"})
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(
            self.textos_enviados(), ["Áta es genial. Áta, Áta y Attalea y Atták."]
        )

    def test_valor_vacio_elimina_la_palabra(self):
        escribir("videos/demo/guion.md", "# G\n\n## Escena 1\n\nHola Atta mundo.\n")
        self.config({"personaje": "luna", "pronunciacion": {"Atta": ""}})
        run(["video", "voz", "videos/demo"])
        self.assertEqual(self.textos_enviados(), ["Hola  mundo."])

    def test_una_sola_pasada(self):
        escribir("videos/demo/guion.md", "# G\n\n## Escena 1\n\na b\n")
        self.config({"personaje": "luna", "pronunciacion": {"a": "b", "b": "c"}})
        run(["video", "voz", "videos/demo"])
        self.assertEqual(self.textos_enviados(), ["b c"])

    def test_nul_sin_traceback(self):
        self.preparar({"At\x00ta": "x\x00y", "Atta": "Á\x00ta"})
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertNotIn("Traceback", err)
        self.assertIn(code, (0, 1))

    def test_sin_pronunciacion_o_vacia_no_cambia(self):
        run(["video", "voz", "videos/demo"])
        base = self.textos_enviados()
        self.config({"personaje": "luna", "pronunciacion": {}})
        self.fakes.requests.clear()
        self.fakes.calls.clear()
        self.fakes.dichos.clear()
        run(["video", "voz", "videos/demo"])
        self.assertEqual(self.textos_enviados(), base)


class PronunciacionElevenLabsTest(PronunciacionMixin, VideoVozBase):
    pass


class PronunciacionLocalTest(PronunciacionMixin, VideoVozBase):
    clave = None


class PronunciacionRegresionTest(VideoVozBase):
    def test_leer_config_no_valida_pronunciacion(self):
        self.config({"personaje": "luna", "pronunciacion": [1]})
        self.assertEqual(
            video_voz._leer_config("videos/demo")["pronunciacion"], [1]
        )


class CliVozTest(unittest.TestCase):
    def test_ayuda(self):
        for cols in ("40", "80"):
            with mock.patch.dict(os.environ, {"COLUMNS": cols}):
                code, out, err = run(["video", "voz", "--help"])
            self.assertEqual((code, err), (0, ""))
            self.assertIn("uso: atta-video video voz", out)
            self.assertIn("carpeta", out)
            self.assertIn(
                "Genera la voz y los tiempos por palabra de cada escena.",
                " ".join(out.split()),
            )
            for linea in out.splitlines():
                self.assertLessEqual(len(linea), int(cols))

    def test_grupo_lista_voz(self):
        code, out, _ = run(["video", "--help"])
        self.assertEqual(code, 0)
        self.assertIn("{nuevo,voz,bocas,armar,render}", out)

    def test_sin_carpeta(self):
        code, out, err = run(["video", "voz"])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(
            err.splitlines()[-1],
            "atta-video video voz: error: falta la carpeta del video."
            " Escribe: atta-video video voz videos/<nombre>",
        )


GUION6 = "# Guion\n\n" + "".join(
    f"## Escena {i}\n\nTexto de la escena número {i}.\n\n" for i in range(1, 7)
)


def sellar(ruta, tiempo):
    os.utime(ruta, (tiempo, tiempo))


class EscenaSeleccionadaMixin:
    def poblar(self):
        code, _, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual(code, 0)
        antes = {}
        for nombre in self.voz():
            ruta = os.path.join("videos/demo/voz", nombre)
            sellar(ruta, 1000000000)
            with open(ruta, "rb") as f:
                antes[nombre] = (f.read(), os.stat(ruta).st_mtime)
        self.fakes.requests.clear()
        self.fakes.calls.clear()
        self.fakes.dichos.clear()
        return antes

    def cambiar_guion(self):
        escribir(
            "videos/demo/guion.md",
            GUION.replace("Desarrollo:", "Desarrollo nuevo:"),
        )

    def estado(self, nombre):
        ruta = os.path.join("videos/demo/voz", nombre)
        with open(ruta, "rb") as f:
            return (f.read(), os.stat(ruta).st_mtime)

    def test_una_escena_deja_intactas_las_demas(self):
        antes = self.poblar()
        self.cambiar_guion()
        code, out, err = run(["video", "voz", "videos/demo", "--escena", "2"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("1 escena" if self.clave else "respaldo local", out)
        self.assertNotIn("1 escenas", out)
        for nombre in ("escena-1.mp3", "escena-1.json", "escena-3.mp3", "escena-3.json"):
            self.assertEqual(self.estado(nombre), antes[nombre], nombre)
        for nombre in ("escena-2.mp3", "escena-2.json"):
            self.assertNotEqual(self.estado(nombre)[0], antes[nombre][0], nombre)
        self.assertIn("Desarrollo nuevo", leer_json("videos/demo/voz/escena-2.json")["texto"])
        self.assertEqual(self.voz(), sorted(antes))

    def test_dos_escenas_repetidas_y_desordenadas(self):
        escribir("videos/demo/guion.md", GUION6)
        antes = self.poblar()
        escribir("videos/demo/guion.md", GUION6.replace("número", "nuevo"))
        code, out, err = run(
            ["video", "voz", "videos/demo", "--escena", "5", "--escena", "2", "--escena", "2"]
        )
        self.assertEqual((code, err), (0, ""))
        if self.clave:
            self.assertEqual(out, "Voz: ElevenLabs (abc123) — 2 escenas\n")
            textos = [json.loads(r.data)["text"] for r, _ in self.fakes.requests]
            self.assertEqual(
                textos,
                ["Texto de la escena nuevo 2.", "Texto de la escena nuevo 5."],
            )
        else:
            self.assertEqual(len(self.fakes.dichos), 2)
            self.assertIn("nuevo 2", self.fakes.dichos[0])
            self.assertIn("nuevo 5", self.fakes.dichos[1])
        cambiadas = {
            n for n in antes if self.estado(n) != antes[n]
        }
        self.assertEqual(
            cambiadas,
            {"escena-2.mp3", "escena-2.json", "escena-5.mp3", "escena-5.json"},
        )

    def test_escena_inexistente_no_genera_nada(self):
        escribir("videos/demo/guion.md", GUION6)
        code, out, err = run(["video", "voz", "videos/demo", "--escena", "9"])
        self.assertEqual(
            (code, out, err),
            (1, "", "La escena 9 no existe en guion.md: usa un número entre 1 y 6\n"),
        )
        self.assert_nada_escrito()
        self.assertEqual(self.fakes.calls, [])

    def test_mezcla_valida_e_invalida(self):
        code, out, err = run(
            ["video", "voz", "videos/demo", "--escena", "2", "--escena", "9"]
        )
        self.assertEqual(
            (code, out, err),
            (1, "", "La escena 9 no existe en guion.md: usa un número entre 1 y 3\n"),
        )
        self.assert_nada_escrito()
        self.assertEqual(self.fakes.calls, [])

    def test_cero_y_negativo(self):
        for valor, n in (("0", "0"), ("-1", "-1")):
            with self.subTest(valor=valor):
                code, out, err = run(
                    ["video", "voz", "videos/demo", f"--escena={valor}"]
                )
                self.assertEqual(
                    (code, out, err),
                    (1, "", f"La escena {n} no existe en guion.md: usa un número entre 1 y 3\n"),
                )
                self.assert_nada_escrito()

    def test_se_informa_el_menor_invalido(self):
        code, _, err = run(
            ["video", "voz", "videos/demo", "--escena", "9", "--escena", "7"]
        )
        self.assertEqual(code, 1)
        self.assertEqual(
            err, "La escena 7 no existe en guion.md: usa un número entre 1 y 3\n"
        )

    def test_guion_de_una_escena(self):
        escribir("videos/demo/guion.md", "## Escena 1\n\nHola.\n")
        code, _, err = run(["video", "voz", "videos/demo", "--escena", "2"])
        self.assertEqual(
            (code, err),
            (1, "La escena 2 no existe en guion.md: usa un número entre 1 y 1\n"),
        )

    def test_guion_invalido_no_lo_enmascara_la_escena(self):
        escribir("videos/demo/guion.md", "nada\n")
        code, out, err = run(["video", "voz", "videos/demo", "--escena", "9"])
        code2, out2, err2 = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, out, err), (code2, out2, err2))
        self.assertNotIn("La escena 9", err)

    def test_herramientas_faltantes_no_las_enmascara_la_escena(self):
        self.fakes.faltan.add("ffmpeg")
        code, _, err = run(["video", "voz", "videos/demo", "--escena", "2"])
        code2, _, err2 = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, err), (code2, err2))
        self.assertIn("Falta ffmpeg", err)

    def test_sin_escena_regenera_todas(self):
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(len(self.voz()), 6)
        self.assertEqual(
            video_voz.video_voz("videos/demo", escenas=None), 0
        )
        self.assertEqual(video_voz.video_voz("videos/demo", []), 0)


class EscenaElevenLabsTest(EscenaSeleccionadaMixin, VideoVozBase):
    def test_fallo_de_red_en_escena_seleccionada(self):
        antes = self.poblar()
        self.fakes.http_error = URLError("caído")
        code, _, err = run(["video", "voz", "videos/demo", "--escena", "2"])
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("Escena 2: No se pudo conectar"))
        for nombre in antes:
            self.assertEqual(self.estado(nombre), antes[nombre], nombre)

    def test_salida_con_regresion_de_todas(self):
        code, out, _ = run(["video", "voz", "videos/demo"])
        self.assertEqual(out, "Voz: ElevenLabs (abc123) — 3 escenas\n")

    def test_pronunciacion_y_velocidad_en_seleccionadas(self):
        self.config(
            {"personaje": "luna", "velocidad": 1.1, "pronunciacion": {"Cierre": "Cierrre"}}
        )
        run(["video", "voz", "videos/demo", "--escena", "3"])
        self.assertEqual(len(self.fakes.requests), 1)
        cuerpo = json.loads(self.fakes.requests[0][0].data)
        self.assertTrue(cuerpo["text"].startswith("Cierrre:"))
        self.assertEqual(cuerpo["voice_settings"], {"speed": 1.1})


class EscenaLocalTest(EscenaSeleccionadaMixin, VideoVozBase):
    clave = None


if __name__ == "__main__":
    unittest.main()


class VelocidadTest(VideoVozBase):
    def cuerpos(self):
        return [json.loads(req.data) for req, _ in self.fakes.requests]

    def test_velocidad_se_envia_a_elevenlabs(self):
        self.config({"personaje": "luna", "velocidad": 1.15})
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, out, err), (0, "Voz: ElevenLabs (abc123) — 3 escenas\n", ""))
        self.assertEqual(len(self.fakes.requests), 3)
        for cuerpo in self.cuerpos():
            self.assertEqual(cuerpo["voice_settings"], {"speed": 1.15})
            self.assertEqual(cuerpo["model_id"], "eleven_multilingual_v2")

    def test_limites_validos(self):
        for valor in (0.7, 1, 1.2):
            with self.subTest(valor=valor):
                self.fakes.requests.clear()
                self.config({"personaje": "luna", "velocidad": valor})
                code, _, err = run(["video", "voz", "videos/demo"])
                self.assertEqual((code, err), (0, ""))
                for cuerpo in self.cuerpos():
                    self.assertEqual(cuerpo["voice_settings"], {"speed": valor})

    def test_sin_velocidad_no_cambia_la_peticion(self):
        self.config({"personaje": "luna"})
        code, _, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, err), (0, ""))
        for cuerpo in self.cuerpos():
            self.assertNotIn("voice_settings", cuerpo)

    def test_velocidad_no_valida(self):
        for valor in (0.69, 1.21, 0, -1, True, "1.1", None, [], {}, float("nan")):
            with self.subTest(valor=valor):
                self.config({"personaje": "luna", "velocidad": valor})
                code, out, err = run(["video", "voz", "videos/demo"])
                self.assertEqual((code, out), (1, ""))
                self.assertEqual(
                    err,
                    "velocidad de config.json debe ser un número entre 0.7 y 1.2"
                    " (1 es la normal)\n",
                )
                self.assert_nada_escrito()
                self.assertEqual(self.fakes.calls, [])


class VelocidadLocalTest(VideoVozBase):
    clave = None

    def test_velocidad_valida_no_afecta_voz_local(self):
        self.config({"personaje": "luna", "velocidad": 1.1})
        code, out, err = run(["video", "voz", "videos/demo"])
        self.assertEqual((code, out, err), (0, "Voz: respaldo local (sin ELEVENLABS_API_KEY)\n", ""))
