import contextlib
import io
import json
import math
import os
import re
import stat
import subprocess
import tempfile
import unittest
from unittest import mock

from atta_video import video_bocas
from atta_video.animacion import _validar_linea
from atta_video.cli import main
from atta_video.personaje import BOCAS, SILENCIO


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def bytes_de(ruta):
    with open(ruta, "rb") as f:
        return f.read()


def palabra(texto, inicio, fin):
    return {"palabra": texto, "inicio": inicio, "fin": fin}


def linea(palabras):
    return video_bocas.linea_de_bocas(palabras)


def en_tramo(entradas, inicio, fin):
    return [e for e in entradas if inicio <= e[0] <= fin]


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.carpeta = os.path.join(self._tmp.name, "demo")
        self.voz = os.path.join(self.carpeta, "voz")
        os.makedirs(self.voz)

    def escena(self, n, palabras, nombre=None):
        ruta = os.path.join(self.voz, nombre or f"escena-{n}.json")
        with open(ruta, "w", encoding="utf-8") as f:
            json.dump({"texto": "x", "motor": "local", "palabras": palabras}, f)
        return ruta

    def crudo(self, n, texto):
        ruta = os.path.join(self.voz, f"escena-{n}.json")
        with open(ruta, "w", encoding="utf-8") as f:
            f.write(texto)

    def bocas(self):
        return sorted(f for f in os.listdir(self.voz) if f.endswith(".bocas.json"))

    def leer(self, n):
        with open(os.path.join(self.voz, f"escena-{n}.bocas.json"), encoding="utf-8") as f:
            return json.load(f)


class MapaTest(unittest.TestCase):
    def test_map_is_fixed(self):
        esperado = {}
        esperado.update({"a": "A", "e": "E", "i": "I", "o": "O", "u": "U"})
        esperado.update({"y": "I", "w": "U"})
        esperado.update({c: "mbp" for c in "mbp"})
        esperado.update({c: "FV" for c in "fv"})
        esperado.update({c: "L" for c in "lñdtn"})
        esperado.update({c: "S" for c in "szx"})
        esperado.update({"r": "r"})
        esperado.update({c: "E" for c in "gjkq"})
        self.assertEqual(video_bocas.MAPA, esperado)
        self.assertTrue(set(video_bocas.MAPA.values()) <= set(BOCAS))

    def test_secuencias(self):
        casos = {
            "hola": ["O", "L", "A"],
            "chico": ["S", "I", "E", "O"],
            "cine": ["S", "I", "L", "E"],
            "casa": ["E", "A", "S", "A"],
            "perro": ["mbp", "E", "r", "O"],
            "ñandú": ["L", "A", "L", "U"],
            "ÁRBOL": ["A", "r", "mbp", "O", "L"],
            "pingüino": ["mbp", "I", "L", "E", "U", "I", "L", "O"],
            "yo": ["I", "O"],
            "web": ["U", "E", "mbp"],
            "zorro": ["S", "O", "r", "O"],
            "vivo": ["FV", "I", "FV", "O"],
            "¡Hola!": ["O", "L", "A"],
            "123": [],
            "h": [],
            "": [],
            "actor": ["A", "E", "L", "O", "r"],
            "ac": ["A", "E"],
        }
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(
                    [b for b, _ in video_bocas.secuencia(texto)], esperado
                )

    def test_combining_n_tilde(self):
        self.assertEqual(
            [b for b, _ in video_bocas.secuencia("ña")], ["L", "A"]
        )


class LineaTest(unittest.TestCase):
    def test_hola(self):
        r = linea([palabra("hola", 0.0, 0.4)])
        self.assertEqual(r[0], [0.0, "O"])
        self.assertEqual([e[1] for e in r], ["O", "L", "A", SILENCIO])
        self.assertEqual(r[-1], [0.4, SILENCIO])
        for t, b in r:
            self.assertIn(b, BOCAS + (SILENCIO,))
            self.assertTrue(0.0 <= t <= 0.4)
        self.assertEqual([e[0] for e in r], sorted(set(e[0] for e in r)))

    def test_empty_scene(self):
        self.assertEqual(linea([]), [[0.0, SILENCIO]])

    def test_gap_starts_with_silence(self):
        r = linea([palabra("a", 0.5, 1.0)])
        self.assertEqual(r[0], [0.0, SILENCIO])
        self.assertEqual(r[1][1], "A")
        self.assertEqual(r[-1], [1.0, SILENCIO])

    def test_word_without_mouths_is_silence(self):
        self.assertEqual(linea([palabra("123", 0.0, 1.0)]), [[0.0, SILENCIO]])

    def test_short_words_have_no_mouths(self):
        for d in (0.0, 0.1, 0.16, 1 / 6 - 1e-9):
            with self.subTest(d=d):
                self.assertEqual(
                    linea([palabra("hola", 1.0, 1.0 + d)]), [[0.0, SILENCIO]]
                )

    def test_two_tenths_still_silent(self):
        # floor(12 * 0.2) = 2 -> one mouth + closing silence.
        r = linea([palabra("hola", 0.0, 0.2)])
        self.assertLessEqual(len(en_tramo(r, 0.0, 0.2)), 2)

    def test_adjacent_words_share_instant(self):
        r = linea([palabra("a", 0.0, 0.5), palabra("e", 0.5, 1.0)])
        self.assertEqual([e[1] for e in r], ["A", "E", SILENCIO])
        self.assertEqual(r[1][0], 0.5)

    def test_adjacent_same_mouth_no_duplicates(self):
        r = linea([palabra("a", 0.0, 0.5), palabra("a", 0.5, 1.0)])
        self.assertEqual([e[1] for e in r], ["A", SILENCIO])

    def test_never_consecutive_duplicates_and_increasing(self):
        r = linea(
            [
                palabra("Hola,", 0.0, 0.4),
                palabra("mundo", 0.4, 0.9),
                palabra("123", 0.9, 1.5),
                palabra("sí", 2.0, 2.5),
            ]
        )
        for a, b in zip(r, r[1:]):
            self.assertNotEqual(a[1], b[1])
            self.assertLess(a[0], b[0])

    def test_rate_limit_property(self):
        palabras = ["electroencefalografista", "hola", "a", "pneumonoultramicroscopico"]
        duraciones = [0.0, 0.05, 0.1, 1 / 6, 0.2, 0.3, 0.45, 0.5, 1.0, 2.0, 3.7]
        for texto in palabras:
            for d in duraciones:
                for inicio in (0.0, 0.7):
                    fin = inicio + d
                    with self.subTest(texto=texto, d=d, inicio=inicio):
                        r = linea([palabra(texto, inicio, fin)])
                        tope = math.floor(12 * (fin - inicio))
                        dentro = [e for e in r if inicio <= e[0] <= fin]
                        if r[0] == [0.0, SILENCIO]:
                            # Leading silence of the scene, not part of the word.
                            dentro = [e for e in dentro if e is not r[0]]
                        self.assertLessEqual(len(dentro), tope)
                        for t, b in r:
                            self.assertIn(b, BOCAS + (SILENCIO,))
                        # Changes per second over any one-second window.
                        for t0, _ in r:
                            ventana = [e for e in r if t0 <= e[0] < t0 + 1]
                            self.assertLessEqual(len(ventana), 12)

    def test_overflow_drops_consonants_first(self):
        r = linea([palabra("electroencefalografista", 0.0, 0.5)])
        bocas = [b for _, b in r][:-1]
        self.assertLessEqual(len(bocas), 5)
        self.assertTrue(set(bocas) & set("AEIOU"))
        vocales = [b for b in bocas if b in "AEIOU"]
        self.assertGreaterEqual(len(vocales), len(bocas) - 1)

    def test_valid_for_player(self):
        r = linea([palabra("hola", 0.0, 0.4), palabra("mundo", 0.6, 1.2)])
        personaje_bocas = {b: "x.png" for b in BOCAS + (SILENCIO,)}
        _validar_linea(r, personaje_bocas)

    def test_normalization(self):
        a = linea([palabra("¡HÓLÁ!", 0.0, 0.4)])
        b = linea([palabra("hola", 0.0, 0.4)])
        self.assertEqual(a, b)


class ComandoTest(Base):
    def test_writes_and_summary(self):
        self.escena(1, [palabra("hola", 0.0, 0.4)])
        code, out, err = run(["video", "bocas", self.carpeta])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "Bocas: 1 escena\n")
        data = self.leer(1)
        self.assertEqual(list(data), ["bocas"])
        self.assertEqual(data["bocas"][0], [0.0, "O"])
        self.assertEqual(data["bocas"][-1], [0.4, "silencio"])
        ruta = os.path.join(self.voz, "escena-1.bocas.json")
        self.assertEqual(stat.S_IMODE(os.stat(ruta).st_mode), 0o644)
        with open(ruta, encoding="utf-8") as f:
            texto = f.read()
        self.assertTrue(texto.endswith("\n"))
        self.assertEqual(
            texto, json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        )
        self.assertEqual(
            [f for f in os.listdir(self.voz) if f.endswith(".tmp")], []
        )

    def test_rerun_is_byte_identical(self):
        self.escena(1, [palabra("hola", 0.0, 0.4)])
        run(["video", "bocas", self.carpeta])
        ruta = os.path.join(self.voz, "escena-1.bocas.json")
        with open(ruta, "rb") as f:
            antes = f.read()
        code, out, err = run(["video", "bocas", self.carpeta + "/"])
        self.assertEqual(code, 0)
        with open(ruta, "rb") as f:
            self.assertEqual(f.read(), antes)

    def test_empty_words(self):
        self.escena(1, [])
        self.escena(2, [palabra("a", 0.0, 0.5)])
        code, out, err = run(["video", "bocas", self.carpeta])
        self.assertEqual((code, out), (0, "Bocas: 2 escenas\n"))
        self.assertEqual(self.leer(1), {"bocas": [[0.0, "silencio"]]})

    def test_twelve_scenes(self):
        for n in range(1, 13):
            self.escena(n, [palabra("hola", 0.0, 0.4)])
        # Noise that must be ignored.
        open(os.path.join(self.voz, "escena-3.mp3"), "wb").close()
        open(os.path.join(self.voz, ".escena-3.json.tmp"), "wb").close()
        code, out, err = run(["video", "bocas", self.carpeta])
        self.assertEqual((code, out), (0, "Bocas: 12 escenas\n"))
        self.assertEqual(
            self.bocas(), sorted(f"escena-{n}.bocas.json" for n in range(1, 13))
        )
        for n in (10, 11, 12):
            self.assertEqual(self.leer(n)["bocas"][0], [0.0, "O"])
        # Rerun: the .bocas.json files are not read as scenes.
        code, out, err = run(["video", "bocas", self.carpeta])
        self.assertEqual(out, "Bocas: 12 escenas\n")

    def test_scenes_sorted_numerically(self):
        self.assertEqual(
            [n for n, _ in video_bocas.descubrir(self.voz)], [])
        for n in (10, 2, 1, 9):
            self.escena(n, [])
        self.assertEqual(
            [int(n) for n, _ in video_bocas.descubrir(self.voz)], [1, 2, 9, 10]
        )

    def test_missing_folder(self):
        for ruta in ("/no/existe", "", "a\0b", __file__):
            with self.subTest(ruta=ruta):
                code, out, err = run(["video", "bocas", ruta])
                self.assertEqual((code, out), (1, ""))
                self.assertIn("No existe la carpeta de video", err)
                self.assertIn(
                    "Créala con: atta-video video nuevo <nombre>"
                    " --personaje <personaje>",
                    err,
                )
                self.assertNotIn("Traceback", err)

    def test_missing_voice(self):
        falta = f"Falta la voz. Ejecuta: atta-video video voz {self.carpeta}\n"
        vacia = os.path.join(self._tmp.name, "vacia")
        os.makedirs(vacia)
        sin_palabras = os.path.join(self._tmp.name, "sinp")
        os.makedirs(os.path.join(sin_palabras, "voz"))
        with open(os.path.join(sin_palabras, "voz", "escena-1.json"), "w") as f:
            json.dump({"texto": "x"}, f)
        casos = [
            (self.carpeta, falta),
            (vacia, f"Falta la voz. Ejecuta: atta-video video voz {vacia}\n"),
            (
                sin_palabras,
                f"Falta la voz. Ejecuta: atta-video video voz {sin_palabras}\n",
            ),
        ]
        for carpeta, esperado in casos:
            with self.subTest(carpeta=carpeta):
                code, out, err = run(["video", "bocas", carpeta])
                self.assertEqual((code, out, err), (1, "", esperado))
        self.assertEqual(self.bocas(), [])

    def test_literal_message_for_videos_demo(self):
        base = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "videos", "demo"))
            os.chdir(tmp)
            try:
                code, out, err = run(["video", "bocas", "videos/demo"])
            finally:
                os.chdir(base)
        self.assertEqual(
            (code, out, err),
            (1, "", "Falta la voz. Ejecuta: atta-video video voz videos/demo\n"),
        )

    def test_invalid_scene_writes_nothing(self):
        buenas = [palabra("hola", 0.0, 0.4)]
        malas = {
            "json": "{no json",
            "lista": "[]",
            "null": "null",
            "palabras_no_lista": '{"palabras": 3}',
            "palabras_null": '{"palabras": null}',
            "item_no_objeto": '{"palabras": [1]}',
            "falta_palabra": '{"palabras": [{"inicio": 0, "fin": 1}]}',
            "falta_inicio": '{"palabras": [{"palabra": "a", "fin": 1}]}',
            "falta_fin": '{"palabras": [{"palabra": "a", "inicio": 0}]}',
            "palabra_nul": json.dumps({"palabras": [palabra("a\0b", 0, 1)]}),
            "palabra_vacia_tipo": json.dumps({"palabras": [palabra(None, 0, 1)]}),
            "palabra_num": json.dumps({"palabras": [palabra(3, 0, 1)]}),
            "palabra_lista": json.dumps({"palabras": [palabra([], 0, 1)]}),
            "palabra_bool": json.dumps({"palabras": [palabra(True, 0, 1)]}),
            "inicio_str": json.dumps({"palabras": [palabra("a", "0", 1)]}),
            "inicio_bool": json.dumps({"palabras": [palabra("a", True, 1)]}),
            "inicio_null": json.dumps({"palabras": [palabra("a", None, 1)]}),
            "inicio_lista": json.dumps({"palabras": [palabra("a", [], 1)]}),
            "fin_str": json.dumps({"palabras": [palabra("a", 0, "1")]}),
            "fin_bool": json.dumps({"palabras": [palabra("a", 0, False)]}),
            "fin_null": json.dumps({"palabras": [palabra("a", 0, None)]}),
            "nan": '{"palabras": [{"palabra": "a", "inicio": NaN, "fin": 1}]}',
            "inf": '{"palabras": [{"palabra": "a", "inicio": 0, "fin": Infinity}]}',
            "enorme": '{"palabras": [{"palabra": "a", "inicio": 0, "fin": 1e999}]}',
            "fin_menor": json.dumps({"palabras": [palabra("a", 1, 0.5)]}),
            "inicio_negativo": json.dumps({"palabras": [palabra("a", -1, 0.5)]}),
            "solapadas": json.dumps(
                {"palabras": [palabra("a", 0, 1), palabra("b", 0.5, 2)]}
            ),
            "desordenadas": json.dumps(
                {"palabras": [palabra("a", 2, 3), palabra("b", 0, 1)]}
            ),
        }
        for nombre, texto in malas.items():
            with self.subTest(caso=nombre):
                for f in os.listdir(self.voz):
                    os.unlink(os.path.join(self.voz, f))
                self.escena(1, buenas)
                self.crudo(3, texto)
                code, out, err = run(["video", "bocas", self.carpeta])
                self.assertEqual((code, out), (1, ""))
                self.assertEqual(
                    err,
                    f"{self.carpeta}/voz/escena-3.json no tiene tiempos por"
                    " palabra válidos: ejecuta atta-video video voz"
                    f" {self.carpeta}\n",
                )
                self.assertEqual(self.bocas(), [])

    def test_write_failure_cleans_up(self):
        self.escena(1, [palabra("hola", 0.0, 0.4)])
        self.escena(2, [palabra("hola", 0.0, 0.4)])
        previo = os.path.join(self.voz, "escena-2.bocas.json")
        with open(previo, "w") as f:
            f.write("previo")
        real = os.replace
        llamadas = []

        def falla(origen, destino):
            llamadas.append(destino)
            if destino.endswith("escena-2.bocas.json") and len(llamadas) == 2:
                raise OSError(13, "Permission denied")
            return real(origen, destino)

        with mock.patch("os.replace", falla):
            code, out, err = run(["video", "bocas", self.carpeta])
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(
            err,
            f"No se pudo escribir {self.carpeta}/voz/escena-2.bocas.json:"
            " Permission denied; revisa los permisos y vuelve a ejecutar\n",
        )
        self.assertEqual(
            [f for f in os.listdir(self.voz) if f.endswith(".tmp")], []
        )
        with open(previo) as f:
            self.assertEqual(f.read(), "previo")
        self.assertFalse(
            os.path.exists(os.path.join(self.voz, "escena-1.bocas.json"))
        )

    def test_open_failure_cleans_up(self):
        self.escena(1, [palabra("hola", 0.0, 0.4)])
        with mock.patch(
            "atta_video.video_bocas.tempfile.mkstemp",
            side_effect=OSError(28, "No space left on device"),
        ):
            code, out, err = run(["video", "bocas", self.carpeta])
        self.assertEqual((code, out), (1, ""))
        self.assertIn("No se pudo escribir", err)
        self.assertIn("revisa el espacio en disco", err)
        self.assertEqual(self.bocas(), [])

    def test_existing_commands_still_work(self):
        code, out, err = run(["video", "voz", "/no/existe"])
        self.assertEqual((code, out), (1, ""))
        self.assertIn("No existe la carpeta de video", err)
        code, out, err = run(["video", "nuevo", "--personaje", "luna"])
        self.assertEqual(code, 2)
        self.assertIn("falta el nombre del video", err)

    def test_all_error_output_has_no_traceback(self):
        self.crudo(1, "\0")
        code, out, err = run(["video", "bocas", self.carpeta])
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)
        self.assertTrue(re.search(r"escena-1\.json", err))


FALTA_RHUBARB = (
    "Falta rhubarb: instálalo desde"
    " https://github.com/DanielSWolf/rhubarb-lip-sync/releases"
    " (versión 1.14.0) o define ATTA_RHUBARB"
)
BOCAS_ERROR = 'bocas de config.json debe ser "texto" o "audio"'
EQUIVALENCIA = {
    "A": "mbp", "B": "S", "C": "E", "D": "A", "E": "O", "F": "U",
    "G": "FV", "H": "L", "X": "silencio",
}


def cue(start, value):
    return {"start": start, "end": start + 0.1, "value": value}


def completado(code=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], code, stdout=stdout, stderr=stderr)


class FalsoRhubarb:
    """Replace subprocess.run: ffmpeg and rhubarb fakes, calls recorded."""

    def __init__(self, cues=None, rhubarb=None, ffmpeg=None):
        self.cues = cues if cues is not None else [cue(0.0, "X"), cue(0.5, "D")]
        self.rhubarb = rhubarb
        self.ffmpeg = ffmpeg
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append((list(argv), kwargs))
        if os.path.basename(argv[0]) == "ffmpeg":
            if self.ffmpeg is not None:
                return self._dar(self.ffmpeg, argv)
            return completado()
        if self.rhubarb is not None:
            return self._dar(self.rhubarb, argv)
        return completado(stdout=json.dumps({"mouthCues": self.cues}))

    def _dar(self, valor, argv):
        if isinstance(valor, BaseException):
            raise valor
        if callable(valor):
            return valor(argv)
        return valor

    def rhubarb_calls(self):
        return [c for c in self.calls if os.path.basename(c[0][0]) != "ffmpeg"]

    def ffmpeg_calls(self):
        return [c for c in self.calls if os.path.basename(c[0][0]) == "ffmpeg"]


class ConfigBocas(Base):
    def config(self, contenido):
        with open(os.path.join(self.carpeta, "config.json"), "w", encoding="utf-8") as f:
            f.write(contenido)

    def mp3(self, n):
        with open(os.path.join(self.voz, f"escena-{n}.mp3"), "wb") as f:
            f.write(b"mp3")

    def audio(self, n=1, **kw):
        self.escena(n, [palabra("hola", 0.0, 1.0)])
        self.mp3(n)

    def ejecutar(self, falso=None, which=None, env=None):
        falso = falso or FalsoRhubarb()
        if which is None:
            which = lambda nombre: f"/bin/{nombre}"
        entorno = {} if env is None else env
        with mock.patch("atta_video.video_bocas.subprocess.run", falso), \
                mock.patch("atta_video.video_bocas.shutil.which", which), \
                mock.patch.dict(os.environ, entorno), \
                mock.patch("atta_video.video_bocas.os.access", return_value=True):
            res = run(["video", "bocas", self.carpeta])
        return res, falso

    def sin_archivos_nuevos(self, antes):
        self.assertEqual(sorted(os.listdir(self.voz)), antes)


class ModoTest(ConfigBocas):
    def test_text_modes_are_identical(self):
        self.escena(1, [palabra("hola", 0.0, 1.0)])
        run(["video", "bocas", self.carpeta])
        base = bytes_de(os.path.join(self.voz, "escena-1.bocas.json"))
        for contenido in (None, "{}", '{"bocas": "texto"}', "no json", "[1]"):
            with self.subTest(contenido=contenido):
                for f in self.bocas():
                    os.unlink(os.path.join(self.voz, f))
                if contenido is not None:
                    self.config(contenido)
                falso = FalsoRhubarb()
                (code, out, err), falso = self.ejecutar(falso)
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(out, "Bocas: 1 escena\n")
                self.assertEqual(falso.calls, [])
                self.assertEqual(
                    bytes_de(os.path.join(self.voz, "escena-1.bocas.json")),
                    base,
                )

    def test_invalid_values(self):
        self.audio()
        antes = sorted(os.listdir(self.voz))
        for valor in ('"Audio"', "null", "1", '""', "true", '["audio"]'):
            with self.subTest(valor=valor):
                self.config('{"bocas": %s}' % valor)
                (code, out, err), falso = self.ejecutar()
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertEqual(err, BOCAS_ERROR + "\n")
                self.sin_archivos_nuevos(antes)
                self.assertEqual(falso.calls, [])

    def test_audio_mode_is_used(self):
        self.audio()
        self.config('{"bocas": "audio"}')
        (code, out, err), falso = self.ejecutar()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(len(falso.rhubarb_calls()), 1)


class BuscarRhubarbTest(unittest.TestCase):
    def test_env_valid(self):
        with mock.patch("atta_video.video_bocas.os.access", return_value=True):
            ruta = video_bocas.buscar_rhubarb(
                which=lambda n: "/path/rhubarb",
                env={"ATTA_RHUBARB": "/x/rh"},
                isfile=lambda p: p == "/x/rh",
            )
        self.assertEqual(ruta, "/x/rh")

    def test_env_missing_file_does_not_fall_back(self):
        ruta = video_bocas.buscar_rhubarb(
            which=lambda n: "/path/rhubarb",
            env={"ATTA_RHUBARB": "/x/rh"},
            isfile=lambda p: False,
        )
        self.assertIsNone(ruta)

    def test_env_not_executable(self):
        with mock.patch("atta_video.video_bocas.os.access", return_value=False):
            ruta = video_bocas.buscar_rhubarb(
                which=lambda n: "/path/rhubarb",
                env={"ATTA_RHUBARB": "/x/rh"},
                isfile=lambda p: True,
            )
        self.assertIsNone(ruta)

    def test_env_real_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "rhubarb")
            open(ruta, "w").close()
            os.chmod(ruta, 0o644)
            self.assertIsNone(video_bocas.buscar_rhubarb(
                which=lambda n: None, env={"ATTA_RHUBARB": ruta}))
            os.chmod(ruta, 0o755)
            self.assertEqual(video_bocas.buscar_rhubarb(
                which=lambda n: None, env={"ATTA_RHUBARB": ruta}), ruta)

    def test_path_used_when_env_unset_or_empty(self):
        for env in ({}, {"ATTA_RHUBARB": ""}):
            with self.subTest(env=env):
                seen = []

                def which(nombre):
                    seen.append(nombre)
                    return "/usr/bin/rhubarb"

                self.assertEqual(
                    video_bocas.buscar_rhubarb(which=which, env=env),
                    "/usr/bin/rhubarb",
                )
                self.assertEqual(seen, ["rhubarb"])

    def test_nothing_found(self):
        self.assertIsNone(video_bocas.buscar_rhubarb(which=lambda n: None, env={}))


class LineaRhubarbTest(unittest.TestCase):
    def test_full_equivalence(self):
        for letra, boca in EQUIVALENCIA.items():
            with self.subTest(letra=letra):
                self.assertEqual(video_bocas.MAPA_RHUBARB[letra], boca)
        self.assertEqual(set(video_bocas.MAPA_RHUBARB), set(EQUIVALENCIA))
        cues = [cue(float(i), v) for i, v in enumerate("XABCDEFGH")]
        res = video_bocas.linea_desde_rhubarb(cues)
        self.assertEqual(
            res,
            [[float(i), EQUIVALENCIA[v]] for i, v in enumerate("XABCDEFGH")],
        )
        self.assertTrue(all(b in BOCAS or b == SILENCIO for _, b in res))
        _validar_linea(res, set(BOCAS) | {SILENCIO})

    def test_merge_repeats_keeps_first(self):
        res = video_bocas.linea_desde_rhubarb(
            [cue(0, "X"), cue(0.2, "X"), cue(0.4, "A"), cue(0.6, "A"), cue(0.8, "X")]
        )
        self.assertEqual(res, [[0.0, "silencio"], [0.4, "mbp"], [0.8, "silencio"]])

    def test_prepends_silence(self):
        res = video_bocas.linea_desde_rhubarb([cue(0.3, "D")])
        self.assertEqual(res, [[0.0, "silencio"], [0.3, "A"]])
        self.assertIsInstance(res[0][0], float)

    def test_empty(self):
        self.assertEqual(video_bocas.linea_desde_rhubarb([]), [[0.0, "silencio"]])

    def test_invalid_cues(self):
        malas = [
            ["x"], [None], [{"start": 0.0, "value": "Z"}],
            [{"start": 0.0, "value": "a"}], [{"start": 0.0}],
            [{"start": "0", "value": "A"}], [{"start": True, "value": "A"}],
            [{"start": float("nan"), "value": "A"}],
            [{"start": float("inf"), "value": "A"}],
            [{"start": -0.1, "value": "A"}],
            [cue(1.0, "A"), cue(0.5, "B")],
            [{"value": "A"}],
        ]
        for cues in malas:
            with self.subTest(cues=cues):
                with self.assertRaises(video_bocas.CueInvalida):
                    video_bocas.linea_desde_rhubarb(cues)

    def test_equal_starts_allowed(self):
        res = video_bocas.linea_desde_rhubarb([cue(0, "A"), cue(0, "B")])
        self.assertEqual(res, [[0.0, "mbp"], [0.0, "S"]])


class ModoAudioTest(ConfigBocas):
    def setUp(self):
        super().setUp()
        self.config('{"bocas": "audio"}')

    def test_exact_output(self):
        self.audio(1)
        falso = FalsoRhubarb(cues=[cue(0.0, "X"), cue(0.5, "D"), cue(0.9, "X")])
        (code, out, err), falso = self.ejecutar(falso)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "Bocas: 1 escena\n")
        self.assertEqual(
            self.leer(1),
            {"bocas": [[0.0, "silencio"], [0.5, "A"], [0.9, "silencio"]]},
        )
        crudo = bytes_de(os.path.join(self.voz, "escena-1.bocas.json")).decode("utf-8")
        self.assertEqual(
            crudo,
            json.dumps(self.leer(1), ensure_ascii=False, indent=2) + "\n",
        )
        for _, boca in self.leer(1)["bocas"]:
            self.assertTrue(boca in BOCAS or boca == SILENCIO)

    def test_commands(self):
        self.audio(1)
        (code, out, err), falso = self.ejecutar(env={"ATTA_RHUBARB": ""})
        self.assertEqual(code, 0)
        (ff, kw1), = falso.ffmpeg_calls()
        (rh, kw2), = falso.rhubarb_calls()
        mp3 = os.path.join(self.voz, "escena-1.mp3")
        wav = ff[-1]
        self.assertEqual(
            ff,
            ["/bin/ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", mp3,
             "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", wav],
        )
        self.assertTrue(wav.endswith(".wav"))
        self.assertEqual(
            rh, ["/bin/rhubarb", "-f", "json", "--recognizer", "phonetic", wav]
        )
        for kw in (kw1, kw2):
            self.assertEqual(kw["timeout"], 300)
            self.assertIs(kw["stdin"], subprocess.DEVNULL)
            self.assertTrue(kw["capture_output"])
        self.assertFalse(os.path.exists(os.path.dirname(wav)))

    def test_atta_rhubarb_used(self):
        self.audio(1)
        ruta = os.path.join(self._tmp.name, "mi-rhubarb")
        with open(ruta, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(ruta, 0o755)
        (code, out, err), falso = self.ejecutar(
            env={"ATTA_RHUBARB": ruta},
            which=lambda n: None if n == "rhubarb" else f"/bin/{n}",
        )
        self.assertEqual(code, 0)
        self.assertEqual(falso.rhubarb_calls()[0][0][0], ruta)

    def test_missing_rhubarb(self):
        self.audio(1)
        antes = sorted(os.listdir(self.voz))
        (code, out, err), falso = self.ejecutar(
            which=lambda n: None if n == "rhubarb" else f"/bin/{n}"
        )
        self.assertEqual((code, out, err), (1, "", FALTA_RHUBARB + "\n"))
        self.sin_archivos_nuevos(antes)
        self.assertEqual(falso.calls, [])
        self.assertEqual(self.bocas(), [])

    def test_env_nonexistent_does_not_fall_back(self):
        self.audio(1)
        with mock.patch("atta_video.video_bocas.os.access", return_value=True):
            pass
        falso = FalsoRhubarb()
        with mock.patch("atta_video.video_bocas.subprocess.run", falso), \
                mock.patch("atta_video.video_bocas.shutil.which",
                           lambda n: f"/bin/{n}"), \
                mock.patch.dict(os.environ, {"ATTA_RHUBARB": "/no/existe/rhubarb"}):
            code, out, err = run(["video", "bocas", self.carpeta])
        self.assertEqual((code, out, err), (1, "", FALTA_RHUBARB + "\n"))
        self.assertEqual(falso.calls, [])
        self.assertEqual(self.bocas(), [])
        self.assertFalse([f for f in os.listdir(self.voz) if f.endswith(".tmp")])

    def test_missing_ffmpeg(self):
        self.audio(1)
        (code, out, err), falso = self.ejecutar(
            which=lambda n: None if n == "ffmpeg" else f"/bin/{n}"
        )
        self.assertEqual(code, 1)
        self.assertEqual(
            err, "Falta ffmpeg: instálalo (brew install ffmpeg) y vuelve a ejecutar\n"
        )
        self.assertEqual(falso.calls, [])
        self.assertEqual(self.bocas(), [])

    def test_missing_mp3(self):
        self.escena(1, [palabra("hola", 0.0, 1.0)])
        antes = sorted(os.listdir(self.voz))
        (code, out, err), falso = self.ejecutar()
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            f"Falta {self.carpeta}/voz/escena-1.mp3. Ejecuta:"
            f" atta-video video voz {self.carpeta}\n",
        )
        self.sin_archivos_nuevos(antes)

    def test_missing_voice(self):
        (code, out, err), _ = self.ejecutar()
        self.assertEqual(code, 1)
        self.assertEqual(
            err, f"Falta la voz. Ejecuta: atta-video video voz {self.carpeta}\n"
        )

    def test_failure_in_scene_2_leaves_previous_files(self):
        for n in (1, 2, 3):
            self.audio(n)
        previos = {}
        for n in (1, 2, 3):
            ruta = os.path.join(self.voz, f"escena-{n}.bocas.json")
            with open(ruta, "w") as f:
                f.write(f'{{"bocas": [[0.0, "silencio"]], "x": {n}}}')
            previos[ruta] = bytes_de(ruta)
        llamadas = []

        def rhubarb(argv):
            llamadas.append(argv)
            if len(llamadas) == 2:
                return completado(code=1)
            return completado(stdout=json.dumps({"mouthCues": [cue(0, "A")]}))

        (code, out, err), falso = self.ejecutar(FalsoRhubarb(rhubarb=rhubarb))
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "rhubarb no devolvió bocas válidas para"
            f" {self.carpeta}/voz/escena-2.mp3:"
            " revisa la instalación y vuelve a ejecutar\n",
        )
        for ruta, contenido in previos.items():
            self.assertEqual(bytes_de(ruta), contenido)
        self.assertFalse([f for f in os.listdir(self.voz) if f.endswith(".tmp")])

    def test_invalid_rhubarb_outputs(self):
        self.audio(1)
        salidas = [
            completado(stdout="no json"),
            completado(stdout="{}"),
            completado(stdout='{"mouthCues": 3}'),
            completado(stdout='{"mouthCues": [{"start": 0, "value": "Z"}]}'),
            completado(stdout="[]"),
        ]
        for salida in salidas:
            with self.subTest(salida=salida.stdout):
                (code, out, err), _ = self.ejecutar(FalsoRhubarb(rhubarb=salida))
                self.assertEqual(code, 1)
                self.assertIn("rhubarb no devolvió bocas válidas para", err)
                self.assertEqual(self.bocas(), [])

    def test_ffmpeg_failure(self):
        self.audio(1)
        (code, out, err), _ = self.ejecutar(FalsoRhubarb(ffmpeg=completado(code=3)))
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "ffmpeg falló (código 3); revisa la instalación y vuelve a ejecutar\n",
        )
        self.assertEqual(self.bocas(), [])

    def test_timeout(self):
        self.audio(1)
        exc = subprocess.TimeoutExpired(["rhubarb"], 300)
        (code, out, err), _ = self.ejecutar(FalsoRhubarb(rhubarb=exc))
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "rhubarb no terminó en 300 s; revisa la instalación y vuelve a ejecutar\n",
        )
        self.assertEqual(self.bocas(), [])

    def test_oserror(self):
        self.audio(1)
        exc = OSError(8, "Exec format error")
        (code, out, err), _ = self.ejecutar(FalsoRhubarb(rhubarb=exc))
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "no se pudo ejecutar rhubarb: Exec format error;"
            " revisa la instalación y vuelve a ejecutar\n",
        )
        self.assertEqual(self.bocas(), [])

    def test_temp_dir_removed_on_error(self):
        self.audio(1)
        vistos = []

        def rhubarb(argv):
            vistos.append(os.path.dirname(argv[-1]))
            return completado(code=1)

        (code, out, err), _ = self.ejecutar(FalsoRhubarb(rhubarb=rhubarb))
        self.assertEqual(code, 1)
        self.assertTrue(vistos)
        for d in vistos:
            self.assertFalse(os.path.exists(d))


if __name__ == "__main__":
    unittest.main()
