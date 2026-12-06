import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from atta_video import __version__
from atta_video.cli import main

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class CliTest(unittest.TestCase):
    def test_help_lists_groups(self):
        code, out, err = run(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("personaje", out)
        self.assertIn("video", out)

    def test_version_exact(self):
        code, out, err = run(["--version"])
        self.assertEqual(code, 0)
        self.assertEqual(out, "atta-video 0.1.0\n")
        self.assertEqual(err, "")

    def test_version_declared_in_pyproject(self):
        with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
            self.assertIn(f'version = "{__version__}"', f.read())

    def test_unknown_command(self):
        code, out, err = run(["foo"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertEqual(err, "Comando desconocido: foo\n")

    def test_module_version(self):
        proc = subprocess.run(
            [sys.executable, "-m", "atta_video", "--version"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, f"atta-video {__version__}\n")
        self.assertEqual(proc.stderr, "")

    def test_no_args_prints_help(self):
        code, out, err = run([])
        self.assertEqual(code, 0)
        self.assertIn("personaje", out)
        self.assertIn("video", out)

    def test_group_alone_prints_group_help(self):
        for group in ("personaje", "video"):
            code, out, err = run([group])
            self.assertEqual(code, 0)
            self.assertIn(group, out)
            self.assertEqual(err, "")

    def test_unknown_after_group(self):
        for group in ("personaje", "video"):
            code, out, err = run([group, "foo"])
            self.assertEqual(code, 2)
            self.assertEqual(out, "")
            self.assertEqual(err, "Comando desconocido: foo\n")

    def test_unknown_option(self):
        code, out, err = run(["--bogus"])
        self.assertEqual(code, 2)
        self.assertNotEqual(err, "")

    def test_version_with_unknown_command(self):
        code, out, err = run(["--version", "foo"])
        self.assertEqual(code, 2)
        self.assertEqual(err, "Comando desconocido: foo\n")


class PersonajeCliTest(unittest.TestCase):
    def test_validar_passes_interception(self):
        code, out, err = run(["personaje", "validar", "a/b/c"])
        self.assertEqual(code, 1)
        self.assertNotIn("Comando desconocido", err)
        self.assertEqual(err, "La carpeta a/b/c no existe\n")

    def test_validar_help(self):
        code, out, err = run(["personaje", "validar", "--help"])
        self.assertEqual(code, 0)
        self.assertIn("ruta", out)
        self.assertEqual(err, "")

    def test_group_help_lists_validar(self):
        code, out, err = run(["personaje", "--help"])
        self.assertEqual(code, 0)
        self.assertIn("validar", out)

    def test_group_alone_prints_help(self):
        code, out, err = run(["personaje"])
        self.assertEqual(code, 0)
        self.assertIn("validar", out)
        self.assertEqual(err, "")

    def test_other_second_words_still_unknown(self):
        for argv, word in (
            (["personaje", "foo"], "foo"),
            (["video", "validar"], "validar"),
            (["video", "foo"], "foo"),
            (["video", "crear"], "crear"),
            (["video", "listar"], "listar"),
        ):
            with self.subTest(argv=argv):
                code, out, err = run(argv)
                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                self.assertEqual(err, f"Comando desconocido: {word}\n")

    def test_validar_without_ruta(self):
        code, out, err = run(["personaje", "validar"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertNotIn("Comando desconocido", err)

    def test_validar_without_ruta_in_spanish(self):
        code, out, err = run(["personaje", "validar"])
        self.assertEqual(code, 2)
        self.assertEqual(
            err,
            "uso: atta-video personaje validar [-h] ruta\n"
            "atta-video personaje validar: error: falta la ruta de la carpeta"
            " del personaje. Escribe: atta-video personaje validar <ruta>\n",
        )

    def test_crear_without_nombre_in_spanish(self):
        code, out, err = run(["personaje", "crear"])
        self.assertEqual(code, 2)
        self.assertEqual(
            err.splitlines()[-1],
            "atta-video personaje crear: error: falta el nombre del personaje."
            " Escribe: atta-video personaje crear <nombre>",
        )

    def test_new_commands_not_unknown_with_options(self):
        for argv in (
            ["personaje", "crear", "luna", "--bogus"],
            ["personaje", "listar", "--bogus"],
        ):
            code, out, err = run(argv)
            self.assertEqual(code, 2)
            self.assertNotIn("Comando desconocido", err)

    def test_listar_extra_in_spanish(self):
        code, out, err = run(["personaje", "listar", "extra"])
        self.assertEqual(code, 2)
        self.assertIn("argumentos no reconocidos: extra.", err)

    def test_group_help_lists_new_commands(self):
        code, out, err = run(["personaje", "--help"])
        self.assertIn("<comando>", out)
        flat = " ".join(out.split())
        for nombre in ("crear", "listar", "validar", "hoja", "bocas",
                       "vectorizar", "estilo", "generar", "desde-svg"):
            self.assertRegex(flat, rf"<comando> .*\b{nombre} [A-Z]")

    def test_variante_is_known_and_listed(self):
        code, out, err = run(["personaje", "variante", "--help"])
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("Comando desconocido", out)
        code, out, err = run(["personaje", "variante"])
        self.assertEqual(code, 2)
        self.assertIn("faltan la carpeta del personaje", err)
        self.assertNotIn("the following", err)

    def test_group_help_keeps_existing_commands_with_variante(self):
        code, out, err = run(["personaje", "--help"])
        flat = " ".join(out.split())
        for nombre in ("crear", "listar", "validar", "hoja", "bocas",
                       "vectorizar", "estilo", "generar", "variante"):
            self.assertRegex(flat, rf"<comando> .*\b{nombre} [A-Z]")

    def test_unknown_personaje_subcommand_still_unknown(self):
        code, out, err = run(["personaje", "girar"])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "Comando desconocido: girar\n")

    def test_desde_svg_help_in_spanish(self):
        code, out, err = run(["personaje", "desde-svg", "--help"])
        self.assertEqual((code, err), (0, ""))
        flat = " ".join(out.split())
        self.assertIn("atta-video personaje desde-svg", flat)
        for texto in ("--boca X,Y,ANCHO,ALTO", "--nombre NOMBRE", "viewBox",
                      "ojos", "10 bocas"):
            self.assertIn(texto, flat)

    def test_validar_extra_argument_in_spanish(self):
        code, out, err = run(["personaje", "validar", "a", "b"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("error: argumentos no reconocidos: b.", err)
        self.assertIn("Usa --help para ver la ayuda.", err)
        self.assertNotIn("unrecognized", err)


ENGLISH_ARGPARSE = (
    "usage:",
    "positional arguments",
    "options:",
    "show this help message",
    "show program's version",
    "the following arguments are required",
    "unrecognized arguments",
    "invalid choice",
    "expected one argument",
)


class SpanishOutputTest(unittest.TestCase):
    """Criterion 15: help and usage errors never mix in argparse English."""

    def assert_spanish(self, text):
        for phrase in ENGLISH_ARGPARSE:
            self.assertNotIn(phrase, text)

    def test_help_outputs_are_spanish(self):
        for columns in ("40", "80"):
            for argv in (
                ["--help"],
                [],
                ["personaje"],
                ["personaje", "--help"],
                ["personaje", "validar", "--help"],
                ["personaje", "crear", "--help"],
                ["personaje", "listar", "--help"],
                ["video", "--help"],
                ["video", "voz", "--help"],
                ["video", "bocas", "--help"],
                ["video", "armar", "--help"],
            ):
                with self.subTest(argv=argv, columns=columns):
                    old = os.environ.get("COLUMNS")
                    os.environ["COLUMNS"] = columns
                    try:
                        code, out, err = run(argv)
                    finally:
                        if old is None:
                            del os.environ["COLUMNS"]
                        else:
                            os.environ["COLUMNS"] = old
                    self.assertEqual(code, 0)
                    self.assertEqual(err, "")
                    self.assertIn("uso:", out)
                    self.assert_spanish(out)

    def test_ayuda_de_formato_en_armar_y_render(self):
        rutas = ("out/<nombre>.mp4", "out/<nombre>-horizontal.mp4",
                 "out/<nombre>-cuadrado.mp4")
        for columns in ("40", "80"):
            for sub in ("armar", "render"):
                with self.subTest(sub=sub, columns=columns):
                    old = os.environ.get("COLUMNS")
                    os.environ["COLUMNS"] = columns
                    try:
                        code, out, err = run(["video", sub, "--help"])
                    finally:
                        if old is None:
                            del os.environ["COLUMNS"]
                        else:
                            os.environ["COLUMNS"] = old
                    self.assertEqual((code, err), (0, ""))
                    self.assertIn("formato", out)
                    self.assert_spanish(out)
                    if sub == "render":
                        for ruta in rutas:
                            self.assertIn(ruta, out)

    def test_validar_help_sections(self):
        code, out, err = run(["personaje", "validar", "--help"])
        self.assertIn("argumentos:", out)
        self.assertIn("opciones:", out)
        self.assertIn("-h, --help  Muestra esta ayuda y sale.", out)

    def test_usage_errors_are_spanish(self):
        for argv in (
            ["--bogus"],
            ["personaje", "validar"],
            ["personaje", "validar", "a", "b"],
            ["personaje", "validar", "a", "--bogus"],
            ["personaje", "crear"],
            ["personaje", "crear", "luna", "--bogus"],
            ["personaje", "listar", "--bogus"],
            ["personaje", "listar", "extra"],
            ["--version=x"],
            ["video", "voz"],
            ["video", "voz", "videos/demo", "--bogus"],
            ["video", "bocas"],
            ["video", "bocas", "videos/demo", "--bogus"],
            ["video", "bocas", "videos/demo", "extra"],
        ):
            with self.subTest(argv=argv):
                code, out, err = run(argv)
                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                self.assertIn("uso: ", err)
                self.assertIn("error: ", err)
                self.assert_spanish(err)

    def test_other_usage_error_falls_back_to_spanish(self):
        code, out, err = run(["--version=x"])
        self.assertEqual(code, 2)
        self.assertEqual(
            err.splitlines()[-1],
            "atta-video: error: argumentos no válidos. Usa --help para ver la ayuda.",
        )


class HojaInterceptTest(unittest.TestCase):
    def test_other_commands_still_unknown(self):
        for argv, word in (
            (["video", "hoja"], "hoja"),
            (["personaje", "foo"], "foo"),
            (["foo"], "foo"),
        ):
            code, out, err = run(argv)
            self.assertEqual((code, out), (2, ""))
            self.assertEqual(err, f"Comando desconocido: {word}\n")

    def test_video_voz_passes_interception(self):
        code, out, err = run(["video", "voz", "/no/existe"])
        self.assertEqual((code, out), (1, ""))
        self.assertNotIn("Comando desconocido", err)
        self.assertIn("No existe la carpeta de video", err)

    def test_video_voz_escena_se_pasa_como_lista(self):
        for argv, esperado in (
            (["video", "voz", "videos/demo"], None),
            (["video", "voz", "videos/demo", "--escena", "2"], [2]),
            (["video", "voz", "videos/demo", "--escena", "2", "--escena", "5"], [2, 5]),
        ):
            with self.subTest(argv=argv):
                with mock.patch("atta_video.cli.video_voz", return_value=0) as m:
                    code, out, err = run(argv)
                self.assertEqual(code, 0)
                m.assert_called_once_with("videos/demo", esperado)

    def test_video_voz_escena_no_entera(self):
        code, out, err = run(["video", "voz", "videos/demo", "--escena", "abc"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("uso: ", err)
        self.assertIn("error: ", err)

    def test_video_voz_help_lista_escena(self):
        for columns in ("40", "80"):
            with self.subTest(columns=columns):
                old = os.environ.get("COLUMNS")
                os.environ["COLUMNS"] = columns
                try:
                    code, out, err = run(["video", "voz", "--help"])
                finally:
                    if old is None:
                        del os.environ["COLUMNS"]
                    else:
                        os.environ["COLUMNS"] = old
                self.assertEqual(code, 0)
                self.assertIn("--escena N", out)
                for linea in out.splitlines():
                    self.assertLessEqual(len(linea), int(columns))

    def test_video_bocas_passes_interception(self):
        code, out, err = run(["video", "bocas", "/no/existe"])
        self.assertEqual((code, out), (1, ""))
        self.assertNotIn("Comando desconocido", err)
        self.assertIn("No existe la carpeta de video", err)

    def test_video_help_lists_bocas(self):
        code, out, err = run(["video", "--help"])
        self.assertIn("{nuevo,voz,bocas,armar,render}", out)

    def test_video_bocas_help_and_usage(self):
        code, out, err = run(["video", "bocas", "--help"])
        self.assertEqual(code, 0)
        self.assertIn("Genera la línea de tiempo de bocas de cada escena.", out)
        self.assertIn("carpeta", out)
        code, out, err = run(["video", "bocas"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn(
            "falta la carpeta del video."
            " Escribe: atta-video video bocas videos/<nombre>",
            err,
        )
        code, out, err = run(["video", "bocas", "videos/demo", "extra"])
        self.assertEqual(code, 2)
        self.assertIn("argumentos no reconocidos", err)

    def test_hoja_passes_interception_with_valued_option(self):
        code, out, err = run(["personaje", "hoja", "/no/existe", "--pose", "x"])
        self.assertEqual(code, 1)
        self.assertEqual(err, "La carpeta /no/existe no existe\n")


class VectorizarCliTest(unittest.TestCase):
    def test_routed_not_unknown_with_option_before_positional(self):
        code, out, err = run(
            ["personaje", "vectorizar", "--colores", "#1a1918", "dibujo.gif",
             "--salida", "x.svg"]
        )
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "El dibujo debe ser PNG o JPG: dibujo.gif\n")

    def test_help_in_spanish_at_40_and_80_columns(self):
        for columns in ("40", "80"):
            old = os.environ.get("COLUMNS")
            os.environ["COLUMNS"] = columns
            try:
                code, out, err = run(["personaje", "vectorizar", "--help"])
            finally:
                if old is None:
                    del os.environ["COLUMNS"]
                else:
                    os.environ["COLUMNS"] = old
            self.assertEqual((code, err), (0, ""))
            for word in ("dibujo", "--colores", "--salida", "--relleno"):
                self.assertIn(word, out)
            self.assertIn("uso:", out)
            for phrase in ENGLISH_ARGPARSE:
                self.assertNotIn(phrase, out)

    def test_usage_errors_in_spanish(self):
        base = "atta-video personaje vectorizar"
        ejemplo = (
            f'{base} <dibujo> --colores "#1a1918,#ff6b4a" --salida <archivo.svg>'
        )
        cases = [
            (["d.png", "--salida", "x.svg"],
             f'falta --colores "#rrggbb,#rrggbb". Escribe: {ejemplo}'),
            (["d.png", "--colores", "#1a1918"],
             f"falta --salida <archivo.svg>. Escribe: {ejemplo}"),
            (["--colores", "#1a1918", "--salida", "x.svg"],
             f"falta el dibujo. Escribe: {ejemplo}"),
            (["d.png", "--colores"],
             f'falta el valor de --colores "#rrggbb,#rrggbb". Escribe: {ejemplo}'),
            (["d.png", "--colores", "#1a1918", "--salida"],
             f"falta el valor de --salida <archivo.svg>. Escribe: {ejemplo}"),
            (["d.png", "--colores", "#1a1918", "--salida", "x.svg", "--relleno"],
             f'falta el valor de --relleno "#rrggbb". Escribe: {ejemplo}'),
        ]
        for tail, expected in cases:
            with self.subTest(tail=tail):
                code, out, err = run(["personaje", "vectorizar"] + tail)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(f"error: {expected}", err)
                for phrase in ENGLISH_ARGPARSE:
                    self.assertNotIn(phrase, err)


class PersonajeBocasCliTest(unittest.TestCase):
    ENGLISH = (
        "usage:", "options:", "positional arguments:", "error:",
        "the following arguments are required",
    )

    def test_passes_interception(self):
        for argv in (
            ["personaje", "bocas", "/no/existe", "hoja.svg"],
            ["personaje", "bocas", "/no/existe", "hoja.svg", "--color-linea", "#1a1918"],
            ["personaje", "bocas", "--color-linea", "#1a1918", "/no/existe", "hoja.svg"],
        ):
            with self.subTest(argv=argv):
                code, out, err = run(argv)
                self.assertEqual((code, out), (1, ""))
                self.assertEqual(err, "La carpeta /no/existe no existe\n")

    def test_unknown_words_still_unknown(self):
        for argv, word in (
            (["personaje", "foo"], "foo"),
            (["video", "foo"], "foo"),
            (["foo"], "foo"),
        ):
            with self.subTest(argv=argv):
                self.assertEqual(
                    run(argv), (2, "", f"Comando desconocido: {word}\n")
                )

    def test_video_bocas_still_dispatches_to_video_bocas(self):
        code, out, err = run(["video", "bocas", "/no/existe"])
        self.assertNotIn("10 bocas", out)
        self.assertNotIn("hoja", err)
        self.assertIn("/no/existe", err)

    def test_group_help_lists_bocas(self):
        code, out, err = run(["personaje", "--help"])
        self.assertEqual(code, 0)
        self.assertIn("bocas", out)
        self.assertIn("Recorta una hoja SVG", out)

    def test_help_is_spanish_at_both_widths(self):
        for columns in ("40", "80"):
            old = os.environ.get("COLUMNS")
            os.environ["COLUMNS"] = columns
            try:
                code, out, err = run(["personaje", "bocas", "--help"])
            finally:
                if old is None:
                    del os.environ["COLUMNS"]
                else:
                    os.environ["COLUMNS"] = old
            with self.subTest(columns=columns):
                self.assertEqual((code, err), (0, ""))
                flat = " ".join(out.split())
                for texto in ("uso:", "argumentos:", "opciones:", "--color-linea COLOR",
                              "A E I O U", "mbp FV L S r", "personaje", "hoja"):
                    self.assertIn(texto, flat)
                for phrase in self.ENGLISH:
                    self.assertNotIn(phrase, out)

    def test_usage_errors_in_spanish(self):
        for argv in (
            ["personaje", "bocas"],
            ["personaje", "bocas", "luna"],
            ["personaje", "bocas", "luna", "hoja.svg", "--color-linea"],
            ["personaje", "bocas", "luna", "hoja.svg", "--bogus"],
            ["personaje", "bocas", "luna", "hoja.svg", "extra"],
        ):
            with self.subTest(argv=argv):
                code, out, err = run(argv)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("uso: ", err)
                for phrase in self.ENGLISH[:3] + self.ENGLISH[4:]:
                    self.assertNotIn(phrase, err)
                self.assertNotIn("expected one argument", err)
                self.assertEqual(err.count("error:"), 1)

    def test_group_help_keeps_bocas_words_whole_at_both_widths(self):
        for columns in ("40", "80"):
            old = os.environ.get("COLUMNS")
            os.environ["COLUMNS"] = columns
            try:
                code, out, err = run(["personaje", "--help"])
            finally:
                if old is None:
                    del os.environ["COLUMNS"]
                else:
                    os.environ["COLUMNS"] = old
            with self.subTest(columns=columns):
                self.assertEqual((code, err), (0, ""))
                flat = " ".join(out.split())
                self.assertIn("bocas Recorta una hoja SVG de 10 bocas.", flat)
                self.assertNotIn("perso najes", flat)
                for phrase in self.ENGLISH:
                    self.assertNotIn(phrase, out)

    def test_missing_arguments_name_what_is_missing(self):
        prog = "atta-video personaje bocas"
        for argv, expected in (
            (["personaje", "bocas"],
             f"{prog}: error: faltan la carpeta del personaje y la hoja."
             f" Escribe: {prog} <personaje> <hoja.svg>\n"),
            (["personaje", "bocas", "luna"],
             f"{prog}: error: falta la hoja SVG."
             f" Escribe: {prog} <personaje> <hoja.svg>\n"),
        ):
            with self.subTest(argv=argv):
                code, out, err = run(argv)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err.startswith("uso: "))
                self.assertTrue(err.endswith(expected), err)

    def test_missing_color_value_message(self):
        code, out, err = run(["personaje", "bocas", "luna", "hoja.svg", "--color-linea"])
        self.assertIn("falta el valor de --color-linea COLOR", err)

    def test_missing_ver_and_asignar_values(self):
        prog = "atta-video personaje bocas"
        for opcion, esperado in (
            ("--ver",
             f"{prog}: error: falta el valor de --ver HOJA."
             f" Escribe: {prog} <personaje> --ver <hoja.svg>\n"),
            ("--asignar",
             f"{prog}: error: falta el valor de --asignar LISTA."
             f" Escribe: {prog} <personaje> --asignar A=bocas-1:3,...\n"),
        ):
            with self.subTest(opcion=opcion):
                code, out, err = run(["personaje", "bocas", "luna", opcion])
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err.startswith("uso: "))
                self.assertTrue(err.endswith(esperado), err)

    def test_ver_and_asignar_values_are_not_unknown_commands(self):
        for opcion, valor in (("--ver", "x/hoja.svg"), ("--asignar", "A=h:1")):
            with self.subTest(opcion=opcion):
                code, out, err = run(["personaje", "bocas", "luna", opcion, valor])
                self.assertNotIn("Comando desconocido", err)
                self.assertNotIn("Comando desconocido", out)
                self.assertEqual(code, 1)
                self.assertNotIn("Traceback", err)

    def test_forms_are_mutually_exclusive(self):
        for argv in (
            ["personaje", "bocas", "luna", "h.svg", "--ver", "h.svg"],
            ["personaje", "bocas", "luna", "h.svg", "--asignar", "A=h:1"],
            ["personaje", "bocas", "luna", "--ver", "h.svg", "--asignar", "A=h:1"],
        ):
            with self.subTest(argv=argv):
                code, out, err = run(argv)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err.startswith("uso: "))
                self.assertIn(
                    "usa solo una forma: <hoja>, --ver o --asignar", err
                )

    def test_color_linea_is_rejected_with_ver(self):
        code, out, err = run(
            ["personaje", "bocas", "luna", "--ver", "h.svg", "--color-linea", "#fff"]
        )
        self.assertEqual((code, out), (2, ""))
        self.assertIn(
            "--color-linea solo aplica a --asignar o a la hoja completa", err
        )

    def test_bocas_help_describes_ver_and_asignar_at_both_widths(self):
        for columns in ("40", "80"):
            code, out, err = con_columnas(columns, ["personaje", "bocas", "--help"])
            with self.subTest(columns=columns):
                self.assertEqual((code, err), (0, ""))
                flat = " ".join(out.split())
                for texto in ("--ver HOJA", "--asignar LISTA", "NOMBRE=hoja:figura,..."):
                    self.assertIn(texto, flat)
                for phrase in self.ENGLISH:
                    self.assertNotIn(phrase, out)
                for linea in out.splitlines():
                    self.assertLessEqual(len(linea), int(columns))


def con_columnas(columns, argv):
    old = os.environ.get("COLUMNS")
    os.environ["COLUMNS"] = columns
    try:
        return run(argv)
    finally:
        if old is None:
            del os.environ["COLUMNS"]
        else:
            os.environ["COLUMNS"] = old


class PersonajeEstiloCliTest(unittest.TestCase):
    PROG = "atta-video personaje estilo"

    def assert_spanish(self, text):
        for phrase in ENGLISH_ARGPARSE + ("options:", "positional arguments:"):
            self.assertNotIn(phrase, text)

    def test_passes_interception(self):
        with mock.patch.dict(os.environ, {"RECRAFT_API_KEY": ""}):
            for argv in (
                ["personaje", "estilo", "/no/existe", "a.png"],
                ["personaje", "estilo", "/no/existe"],
            ):
                with self.subTest(argv=argv):
                    code, out, err = run(argv)
                    self.assertEqual((code, out), (1, ""))
                    self.assertNotIn("Comando desconocido", err)

    def test_group_help_lists_estilo_and_bocas(self):
        for columns in ("40", "80"):
            with self.subTest(columns=columns):
                code, out, err = con_columnas(columns, ["personaje", "--help"])
                self.assertEqual((code, err), (0, ""))
                self.assertIn("<comando>", out)
                flat = " ".join(out.split())
                self.assertIn("estilo Crea un estilo de Recraft", flat)
                self.assert_spanish(out)
                for line in out.splitlines():
                    self.assertLessEqual(len(line), int(columns), line)

    def test_help_is_spanish_at_both_widths(self):
        for columns in ("40", "80"):
            with self.subTest(columns=columns):
                code, out, err = con_columnas(
                    columns, ["personaje", "estilo", "--help"]
                )
                self.assertEqual((code, err), (0, ""))
                flat = " ".join(out.split())
                for texto in ("uso:", "argumentos:", "opciones:", "personaje",
                              "imagen", "créditos de Recraft", "RECRAFT_API_KEY",
                              "estilo_recraft", "Muestra esta ayuda y sale.",
                              "[--reemplazar]",
                              "--reemplazar Crea un estilo nuevo aunque"
                              " personaje.json ya tenga estilo_recraft"):
                    self.assertIn(texto, flat)
                self.assert_spanish(out)
                width = int(columns)
                for line in out.splitlines():
                    self.assertLessEqual(len(line), width, line)

    def test_missing_folder_names_problem_and_next_step(self):
        code, out, err = run(["personaje", "estilo"])
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("uso: "), err)
        self.assertTrue(err.endswith(
            f"{self.PROG}: error: falta la carpeta del personaje."
            f" Escribe: {self.PROG} <personaje> <imagen>...\n"
        ), err)
        self.assert_spanish(err)

    def test_usage_errors_in_spanish(self):
        for argv in (
            ["personaje", "estilo"],
            ["personaje", "estilo", "luna", "a.png", "--bogus"],
            ["personaje", "estilo", "--bogus"],
        ):
            with self.subTest(argv=argv):
                code, out, err = run(argv)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("uso: ", err)
                self.assertEqual(err.count("error:"), 1)
                self.assert_spanish(err)

    def test_other_personaje_commands_still_work(self):
        tmp = tempfile.mkdtemp(prefix="atta-cli-")
        self.addCleanup(shutil.rmtree, tmp, True)
        old = os.getcwd()
        os.chdir(tmp)
        self.addCleanup(os.chdir, old)
        code, out, err = run(["personaje", "crear", "luna"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "Personaje creado en personajes/luna\n")
        code, out, err = run(["personaje", "validar", "personajes/luna"])
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.startswith("Personaje válido:"), out)
        code, out, err = run(["personaje", "bocas", "personajes/luna", "falta.svg"])
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(
            err, "No se encontró la hoja falta.svg: revisa la ruta\n"
        )
        code, out, err = run(["personaje", "listar"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "luna — 2 poses — válido\n")


if __name__ == "__main__":
    unittest.main()
