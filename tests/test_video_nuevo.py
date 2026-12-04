import contextlib
import errno
import io
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

from atta_video import video_nuevo
from atta_video.cli import main

EJEMPLO = "atta-video video nuevo demo --personaje luna"


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def walk(base):
    found = []
    for root, dirs, files in os.walk(base):
        for name in dirs + files:
            found.append(os.path.join(root, name))
    return sorted(found)


class VideoNuevoTest(unittest.TestCase):
    def setUp(self):
        self._old = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)
        os.makedirs(os.path.join("personajes", "luna"))

    def tearDown(self):
        os.chdir(self._old)
        self._tmp.cleanup()

    def test_crea_carpeta_y_mensaje(self):
        code, out, err = run(["video", "nuevo", "demo", "--personaje", "luna"])
        self.assertEqual((code, out, err), (0, "Video creado en videos/demo\n", ""))
        self.assertEqual(
            sorted(os.listdir("videos/demo")), ["config.json", "guion.md"]
        )

    def test_guion_tres_escenas(self):
        run(["video", "nuevo", "demo", "--personaje", "luna"])
        with open("videos/demo/guion.md", encoding="utf-8") as f:
            texto = f.read()
        self.assertEqual(
            re.findall(r"^## .*$", texto, re.M),
            ["## Escena 1", "## Escena 2", "## Escena 3"],
        )
        for bloque in re.split(r"^## .*$", texto, flags=re.M)[1:]:
            self.assertTrue(bloque.strip())

    def test_config_nombra_personaje(self):
        run(["video", "nuevo", "demo", "--personaje", "luna"])
        with open("videos/demo/config.json", encoding="utf-8") as f:
            data = json.load(f)
        self.assertIsInstance(data, dict)
        self.assertEqual(data["personaje"], "luna")

    def test_contenido_neutro(self):
        run(["video", "nuevo", "demo", "--personaje", "luna"])
        for ruta in walk("videos"):
            if os.path.isfile(ruta):
                with open(ruta, encoding="utf-8") as f:
                    texto = f.read()
                self.assertNotIn("clonai", texto.lower())
                self.assertNotIn("documents", texto.lower())
                self.assertNotIn(self._tmp.name, texto)
                self.assertNotIn(os.path.expanduser("~"), texto)
                self.assertNotIn(os.sep + "Users", texto)

    def test_personaje_inexistente(self):
        code, out, err = run(["video", "nuevo", "demo", "--personaje", "sol"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertEqual(
            err, "No existe el personaje sol. Personajes disponibles: luna\n"
        )
        self.assertFalse(os.path.exists("videos"))

    def test_personaje_vacio(self):
        code, out, err = run(["video", "nuevo", "demo", "--personaje", ""])
        self.assertEqual(code, 1)
        self.assertEqual(
            err, 'No existe el personaje "". Personajes disponibles: luna\n'
        )
        self.assertFalse(os.path.exists("videos"))

    def test_personaje_sensible_a_mayusculas(self):
        code, out, err = run(["video", "nuevo", "demo", "--personaje", "Luna"])
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists("videos"))

    def test_personaje_largo_sin_traceback(self):
        largo = "x" * 65
        code, out, err = run(["video", "nuevo", "demo", "--personaje", largo])
        self.assertEqual(code, 1)
        self.assertIn(largo, err)
        self.assertNotIn("Traceback", err)

    def test_sin_personajes(self):
        os.rmdir("personajes/luna")
        code, out, err = run(["video", "nuevo", "demo", "--personaje", "sol"])
        self.assertEqual(code, 1)
        self.assertEqual(
            err, "No existe el personaje sol. No hay personajes disponibles.\n"
        )
        self.assertFalse(os.path.exists("videos"))

    def test_personajes_no_existe(self):
        os.rmdir("personajes/luna")
        os.rmdir("personajes")
        code, out, err = run(["video", "nuevo", "demo", "--personaje", "luna"])
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "No existe la carpeta personajes/."
            " Crea un personaje con: atta-video personaje crear <nombre>\n",
        )
        self.assertFalse(os.path.exists("videos"))

    @unittest.skipIf(
        sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
        "no se pueden quitar permisos",
    )
    def test_personajes_sin_permiso(self):
        ruta = os.path.abspath("personajes")
        os.chmod(ruta, 0)
        try:
            code, out, err = run(["video", "nuevo", "demo", "--personaje", "luna"])
        finally:
            os.chmod(ruta, 0o755)
        self.assertEqual(code, 1)
        self.assertTrue(
            err.startswith("No se pudo leer la carpeta personajes/: "), err
        )
        self.assertTrue(
            err.endswith(
                " Revisa los permisos de personajes/ y vuelve a ejecutar.\n"
            ),
            err,
        )
        self.assertNotIn("Crea un personaje", err)
        self.assertNotIn("Traceback", err)
        self.assertFalse(os.path.exists("videos"))

    def test_nombres_invalidos(self):
        for nombre in ["", "demo\x00", "../x", "a" * 65, "Demo", "_x", "a b"]:
            with self.subTest(nombre=nombre):
                code, out, err = run(
                    ["video", "nuevo", nombre, "--personaje", "luna"]
                )
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertIn("nombre", err)
                self.assertIn(EJEMPLO, err)
                self.assertNotIn("Traceback", err)
                self.assertFalse(os.path.exists("videos"))

    def test_nombre_vacio_se_muestra_entre_comillas(self):
        code, out, err = run(["video", "nuevo", "", "--personaje", "luna"])
        self.assertEqual(code, 1)
        self.assertIn('argumento nombre: "".', err)

    def test_nombre_invalido_explica_reglas(self):
        code, out, err = run(["video", "nuevo", "_x", "--personaje", "luna"])
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "Nombre de video no válido en el argumento nombre: _x.\n"
            "Usa de 1 a 64 caracteres: minúsculas, números, - o _.\n"
            "El primer carácter debe ser una minúscula o un número.\n"
            f"Ejemplo: {EJEMPLO}\n",
        )
        self.assertFalse(os.path.exists("videos"))

    def test_nombre_con_guion_inicial(self):
        code, out, err = run(["video", "nuevo", "--personaje", "luna", "--", "-x"])
        self.assertEqual(code, 1)
        self.assertIn("argumento nombre: -x.", err)
        self.assertIn("El primer carácter debe ser una minúscula o un número.", err)
        self.assertFalse(os.path.exists("videos"))

    def test_nombre_con_guion_inicial_sin_separador(self):
        code, out, err = run(["video", "nuevo", "-x", "--personaje", "luna"])
        self.assertEqual(code, 2)
        self.assertIn(f"falta el nombre del video. Escribe: {EJEMPLO}", err)
        self.assertNotIn("Traceback", err)
        self.assertFalse(os.path.exists("videos"))

    def test_nombre_largo_cabe_en_80_columnas(self):
        for nombre in ["a" * 65, "x y" * 40, "\x00" * 65]:
            with self.subTest(nombre=nombre[:5]):
                code, out, err = run(
                    ["video", "nuevo", nombre, "--personaje", "luna"]
                )
                self.assertEqual(code, 1)
                self.assertIn("…", err)
                for linea in err.splitlines():
                    self.assertLessEqual(len(linea), 80, linea)

    def test_nombre_64_valido(self):
        code, out, err = run(["video", "nuevo", "a" * 64, "--personaje", "luna"])
        self.assertEqual(code, 0)

    def test_carpeta_existente(self):
        os.makedirs("videos/demo")
        with open("videos/demo/previo.txt", "w", encoding="utf-8") as f:
            f.write("intacto")
        code, out, err = run(["video", "nuevo", "demo", "--personaje", "luna"])
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "Ya existe videos/demo. Elige otro nombre o borra la carpeta.\n",
        )
        self.assertEqual(os.listdir("videos/demo"), ["previo.txt"])
        with open("videos/demo/previo.txt", encoding="utf-8") as f:
            self.assertEqual(f.read(), "intacto")

    def test_deshacer_si_falla_escritura(self):
        real = video_nuevo._escribir

        def falla(ruta, texto):
            if ruta.endswith("config.json"):
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(ruta, texto)

        with mock.patch.object(video_nuevo, "_escribir", side_effect=falla):
            code, out, err = run(["video", "nuevo", "demo", "--personaje", "luna"])
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "No se pudo escribir config.json: No space left on device."
            " No se creó videos/demo; revisa el espacio en disco"
            " y vuelve a ejecutar.\n",
        )
        self.assertFalse(os.path.exists("videos"))

    def test_deshacer_permisos_nombra_permisos(self):
        with mock.patch.object(
            video_nuevo, "_escribir", side_effect=OSError(errno.EACCES, "denegado")
        ):
            code, out, err = run(["video", "nuevo", "demo", "--personaje", "luna"])
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "No se pudo escribir guion.md: denegado."
            " No se creó videos/demo; revisa los permisos"
            " y vuelve a ejecutar.\n",
        )

    def test_deshacer_conserva_otros_videos(self):
        os.makedirs("videos/otro")
        with mock.patch.object(
            video_nuevo, "_escribir", side_effect=OSError(errno.EACCES, "denegado")
        ):
            code, out, err = run(["video", "nuevo", "demo", "--personaje", "luna"])
        self.assertEqual(code, 1)
        self.assertTrue(os.path.isdir("videos/otro"))
        self.assertFalse(os.path.exists("videos/demo"))

    def test_deshacer_que_falla_lo_dice(self):
        with mock.patch.object(
            video_nuevo, "_escribir", side_effect=OSError(errno.EACCES, "denegado")
        ), mock.patch.object(
            video_nuevo.shutil, "rmtree", side_effect=OSError(errno.EBUSY, "ocupado")
        ):
            code, out, err = run(["video", "nuevo", "demo", "--personaje", "luna"])
        self.assertEqual(code, 1)
        self.assertNotIn("No se creó", err)
        self.assertEqual(
            err,
            "No se pudo escribir guion.md: denegado."
            " Quedó una carpeta incompleta en videos/demo (no se pudo borrar:"
            " ocupado); bórrala a mano y vuelve a ejecutar.\n",
        )
        self.assertTrue(os.path.isdir("videos/demo"))

    def test_falta_personaje(self):
        code, out, err = run(["video", "nuevo", "demo"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertTrue(
            err.endswith(
                "atta-video video nuevo: error: falta --personaje NOMBRE."
                f" Escribe: {EJEMPLO}\n"
            ),
            err,
        )

    def test_personaje_sin_valor(self):
        code, out, err = run(["video", "nuevo", "demo", "--personaje"])
        self.assertEqual(code, 2)
        self.assertIn("falta el valor de --personaje NOMBRE", err)
        self.assertIn(EJEMPLO, err)

    def test_falta_nombre(self):
        code, out, err = run(["video", "nuevo", "--personaje", "luna"])
        self.assertEqual(code, 2)
        self.assertIn("falta el nombre del video", err)
        self.assertIn(EJEMPLO, err)

    def test_ayuda_en_espanol(self):
        for cols in ("40", "80"):
            with self.subTest(cols=cols):
                with mock.patch.dict(os.environ, {"COLUMNS": cols}):
                    code, out, err = run(["video", "nuevo", "--help"])
                self.assertEqual(code, 0)
                self.assertEqual(err, "")
                self.assertIn("nombre", out)
                self.assertIn("--personaje", out)
                plano = " ".join(out.split())
                self.assertIn("empieza por letra o número", plano)
                self.assertIn(
                    "Nombre de la carpeta del personaje en personajes/"
                    " (distingue mayúsculas).",
                    plano,
                )
                self.assertIn("uso:", out)
                for ingles in ("usage", "positional", "options:", "show this"):
                    self.assertNotIn(ingles, out)
                for linea in out.splitlines():
                    self.assertLessEqual(len(linea), int(cols))


if __name__ == "__main__":
    unittest.main()
