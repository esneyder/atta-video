import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from unittest import mock

from atta_video.cli import main
from tests.test_personaje import crear, datos, pose

BOCAS = ["r", "A", "E", "I", "O", "U", "mbp", "FV", "L", "S"]


def run(argv, columns=None):
    out, err = io.StringIO(), io.StringIO()
    env = {"COLUMNS": str(columns)} if columns else {}
    with mock.patch.dict(os.environ, env):
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(argv)
            except SystemExit as exc:
                code = exc.code
    return code, out.getvalue(), err.getvalue()


def leer(base):
    with open(os.path.join(base, "hoja.html"), encoding="utf-8") as f:
        return f.read()


def captions(html):
    return re.findall(r"<figcaption>(.*?)</figcaption>", html, re.S)


class HojaTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = self._tmp.name
        crear(self.base, datos())

    def hoja(self, *extra):
        return run(["personaje", "hoja", self.base, *extra])

    def test_two_poses_22_cells_labelled(self):
        code, out, err = self.hoja()
        self.assertEqual((code, err), (0, ""))
        path = os.path.join(self.base, "hoja.html")
        self.assertEqual(out, f"Hoja escrita: {path} (22 celdas)\n")
        html = leer(self.base)
        self.assertEqual(html.count('<figure class="celda">'), 22)
        esperado = []
        for p in ("saluda", "camina"):
            esperado += [f"{p} · {b}" for b in BOCAS]
            esperado.append(f"{p} · ojos cerrados")
        self.assertEqual(captions(html), esperado)
        self.assertIn('<meta charset="utf-8">', html)

    def test_silencio_has_no_cell(self):
        self.hoja()
        self.assertNotIn("silencio", leer(self.base))

    def test_pose_filter_11_cells(self):
        code, out, err = self.hoja("--pose", "saluda")
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("(11 celdas)\n"))
        caps = captions(leer(self.base))
        self.assertEqual(len(caps), 11)
        self.assertTrue(all(c.startswith("saluda · ") for c in caps))

    def test_composition_positions_and_sources(self):
        self.hoja("--pose", "saluda")
        html = leer(self.base)
        self.assertIn('src="poses/saluda.svg"', html)
        self.assertIn('src="bocas/A.svg"', html)
        self.assertIn('src="partes/ojos_cerrados.svg"', html)
        self.assertIn("left:1px;top:2px", html)  # boca
        self.assertIn("left:3px;top:4px", html)  # ojos
        self.assertNotIn("bocas/silencio.svg", html)

    def test_html_escaped(self):
        data = datos([pose("<b>x</b>", "poses/a.svg")])
        data["nombre"] = "Lu&na"
        crear(self.base, data)
        code, out, err = self.hoja()
        self.assertEqual(code, 0, err)
        html = leer(self.base)
        self.assertIn("&lt;b&gt;x&lt;/b&gt; · A", html)
        self.assertNotIn("<b>x</b>", html)
        self.assertIn("Lu&amp;na", html)

    def test_pose_exact_case_sensitive(self):
        code, out, err = self.hoja("--pose", "Saluda")
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            f"No hay una pose llamada «Saluda» en {self.base}."
            " Poses: saluda, camina\n",
        )
        self.assertFalse(os.path.exists(os.path.join(self.base, "hoja.html")))

    def test_pose_empty_string_is_unknown(self):
        code, out, err = self.hoja("--pose", "")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("No hay una pose llamada «» en", err)
        self.assertFalse(os.path.exists(os.path.join(self.base, "hoja.html")))

    def test_invalid_same_errors_as_validar_and_file_untouched(self):
        data = datos()
        del data["bocas"]["FV"]
        crear(self.base, data, omitir=("bocas/A.svg",))
        previo = os.path.join(self.base, "hoja.html")
        with open(previo, "wb") as f:
            f.write(b"previo\xff")
        cv, ov, ev = run(["personaje", "validar", self.base])
        ch, oh, eh = self.hoja()
        self.assertEqual(cv, 1)
        self.assertEqual((ch, oh, eh), (1, "", ev))
        self.assertTrue(ev)
        with open(previo, "rb") as f:
            self.assertEqual(f.read(), b"previo\xff")

    def test_missing_folder_and_file_as_folder(self):
        falsa = os.path.join(self.base, "nada")
        cv, _, ev = run(["personaje", "validar", falsa])
        ch, oh, eh = run(["personaje", "hoja", falsa])
        self.assertEqual((ch, oh, eh), (cv, "", ev))
        self.assertEqual(eh, f"La carpeta {falsa} no existe\n")
        archivo = os.path.join(self.base, "personaje.json")
        cv, _, ev = run(["personaje", "validar", archivo])
        self.assertEqual(run(["personaje", "hoja", archivo]), (cv, "", ev))

    def test_nul_in_path_no_traceback(self):
        data = datos()
        data["bocas"]["A"] = "bocas/\x00A.svg"
        crear(self.base, data, omitir=("bocas/\x00A.svg",))
        cv, _, ev = run(["personaje", "validar", self.base])
        ch, oh, eh = self.hoja()
        self.assertEqual((ch, oh, eh), (1, "", ev))
        self.assertNotIn("Traceback", eh)

    def test_nul_in_ruta_argument_no_traceback(self):
        code, out, err = run(["personaje", "hoja", "a\x00b"])
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)

    def test_write_error_directory_named_hoja(self):
        os.mkdir(os.path.join(self.base, "hoja.html"))
        code, out, err = self.hoja()
        self.assertEqual((code, out), (1, ""))
        destino = os.path.join(self.base, "hoja.html")
        self.assertTrue(err.startswith(f"No se pudo escribir {destino}: "))
        self.assertEqual(err.count("\n"), 1)
        self.assertNotIn("Traceback", err)
        self.assertEqual(os.listdir(destino), [])
        self.assertNotIn(
            True, [n.endswith(".tmp") or n.startswith(".hoja")
                   for n in os.listdir(self.base)]
        )

    def test_overwrites_previous_sheet(self):
        self.hoja()
        code, out, err = self.hoja("--pose", "camina")
        self.assertEqual(code, 0)
        self.assertEqual(len(captions(leer(self.base))), 11)

    def test_pose_without_value_and_missing_ruta(self):
        code, out, err = run(["personaje", "hoja", self.base, "--pose"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("error:", err)
        self.assertNotIn("expected", err)
        code, out, err = run(["personaje", "hoja"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("falta la ruta", err)

    def test_help_spanish_40_and_80_columns(self):
        for cols in (40, 80):
            code, out, err = run(["personaje", "hoja", "--help"], cols)
            self.assertEqual((code, err), (0, ""))
            self.assertIn("--pose", out)
            self.assertIn("uso:", out)
            for ingles in ("usage:", "options:", "positional arguments:",
                           "error:", "the following arguments are required"):
                self.assertNotIn(ingles, out)
            for line in out.splitlines():
                self.assertLessEqual(len(line), cols)
            code, out, err = run(["personaje", "hoja"], cols)
            for ingles in ("usage:", "options:", "positional arguments:",
                           "the following arguments are required"):
                self.assertNotIn(ingles, err + out)

    def test_personaje_help_lists_hoja(self):
        code, out, err = run(["personaje", "--help"])
        self.assertEqual(code, 0)
        self.assertIn("hoja", out)
        self.assertIn("validar", out)

    def test_pose_without_value_names_option(self):
        code, out, err = run(["personaje", "hoja", self.base, "--pose"])
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.endswith(
            "atta-video personaje hoja: error: falta el valor de --pose"
            " NOMBRE. Escribe: atta-video personaje hoja <ruta>"
            " --pose NOMBRE\n"
        ), err)

    def assert_clean_failure(self, code, out, err):
        self.assertEqual((code, out), (1, ""))
        self.assertNotIn("Traceback", err)
        self.assertEqual(err.count("\n"), 1, err)
        self.assertEqual(
            [n for n in os.listdir(self.base)
             if n == "hoja.html" or n.startswith(".hoja")],
            [],
        )

    def test_lone_surrogate_in_pose_name_no_traceback(self):
        crear(self.base, datos([pose("\ud800", "poses/a.svg")]))
        code, out, err = self.hoja()
        self.assert_clean_failure(code, out, err)
        destino = os.path.join(self.base, "hoja.html")
        self.assertEqual(
            err,
            f"No se pudo escribir {destino}: personaje.json tiene texto que"
            " no se puede guardar en UTF-8. Corrige los nombres y rutas"
            " de personaje.json\n",
        )

    def test_lone_surrogate_in_character_name_no_traceback(self):
        data = datos()
        data["nombre"] = "Lu\ud800na"
        crear(self.base, data)
        code, out, err = self.hoja()
        self.assert_clean_failure(code, out, err)
        self.assertIn("UTF-8", err)

    def test_non_finite_coordinate_is_error(self):
        for valor, texto in ((float("inf"), "inf"), (float("nan"), "nan")):
            data = datos()
            data["poses"][0]["boca"]["x"] = valor
            crear(self.base, data)
            code, out, err = self.hoja()
            self.assert_clean_failure(code, out, err)
            self.assertEqual(
                err,
                f"La pose saluda tiene una coordenada no válida en boca.x:"
                f" {texto}. Usa un número finito\n",
            )

    def test_huge_integer_coordinate_no_traceback(self):
        data = datos()
        data["poses"][0]["boca"]["x"] = 10 ** 400
        crear(self.base, data)
        code, out, err = self.hoja()
        self.assertEqual((code, err), (0, ""))
        self.assertIn(f"left:{10 ** 400}px", leer(self.base))

    def test_non_finite_coordinate_in_other_pose_with_filter_is_ignored(self):
        data = datos()
        data["poses"][1]["ojos"]["y"] = float("inf")
        crear(self.base, data)
        code, out, err = self.hoja("--pose", "saluda")
        self.assertEqual((code, err), (0, ""))

    def test_reread_failure_is_error_not_traceback(self):
        real_open = open
        archivo = os.path.join(self.base, "personaje.json")
        llamadas = []

        def falla_segunda(path, *args, **kwargs):
            if path == archivo:
                llamadas.append(path)
                if len(llamadas) == 2:
                    raise PermissionError(13, "Permission denied")
            return real_open(path, *args, **kwargs)

        with mock.patch("builtins.open", falla_segunda):
            code, out, err = self.hoja()
        self.assert_clean_failure(code, out, err)
        self.assertEqual(
            err, f"No se pudo leer {archivo}: Permission denied\n"
        )

    def test_reread_invalid_json_is_error_not_traceback(self):
        archivo = os.path.join(self.base, "personaje.json")
        with mock.patch("atta_video.hoja.json") as fake:
            fake.loads.side_effect = ValueError("roto")
            code, out, err = self.hoja()
        self.assert_clean_failure(code, out, err)
        self.assertTrue(err.startswith(f"No se pudo leer {archivo}: "), err)

    def test_sheet_mode_follows_umask(self):
        previo = os.umask(0o022)
        try:
            self.hoja()
        finally:
            os.umask(previo)
        modo = os.stat(os.path.join(self.base, "hoja.html")).st_mode & 0o777
        self.assertEqual(modo, 0o644)

    def test_long_caption_wraps_and_mouth_has_alt(self):
        self.hoja("--pose", "saluda")
        html = leer(self.base)
        self.assertIn("figcaption{overflow-wrap:anywhere}", html)
        self.assertIn('alt="saluda · A"', html)


if __name__ == "__main__":
    unittest.main()
