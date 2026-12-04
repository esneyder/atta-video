import contextlib
import io
import json
import math
import os
import re
import stat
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


if __name__ == "__main__":
    unittest.main()
