import contextlib
import io
import os
import subprocess
import sys
import unittest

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


if __name__ == "__main__":
    unittest.main()
