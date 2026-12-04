import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from unittest import mock

from atta_video import ejemplo
from atta_video.cli import main
from atta_video.personaje import BOCAS, SILENCIO, validar_personaje


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def tree(root):
    found = {}
    for base, dirs, files in os.walk(root):
        for name in dirs + files:
            path = os.path.join(base, name)
            rel = os.path.relpath(path, root)
            if os.path.isfile(path) and not os.path.islink(path):
                with open(path, "rb") as f:
                    found[rel] = f.read()
            else:
                found[rel] = None
    return found


class InTempDir(unittest.TestCase):
    def setUp(self):
        self._old = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)

    def tearDown(self):
        os.chdir(self._old)
        self._tmp.cleanup()


def failing_open(real):
    def _open(path, *args, **kwargs):
        if str(path).endswith("ojos_cerrados.svg"):
            raise OSError(13, "Permission denied")
        return real(path, *args, **kwargs)

    return _open


class CrearTest(InTempDir):
    def test_crear_happy_path(self):
        code, out, err = run(["personaje", "crear", "luna"])
        self.assertEqual(code, 0)
        self.assertEqual(out, "Personaje creado en personajes/luna\n")
        self.assertEqual(err, "")
        res = validar_personaje("personajes/luna")
        self.assertEqual(res.errores, [])
        self.assertEqual(res.nombre, "luna")
        self.assertEqual(res.poses, 2)
        code, out, err = run(["personaje", "validar", "personajes/luna"])
        self.assertEqual(code, 0)

    def test_example_has_no_voz(self):
        run(["personaje", "crear", "luna"])
        with open("personajes/luna/personaje.json", encoding="utf-8") as f:
            self.assertNotIn("voz", json.load(f))

    def test_crear_existing_folder_untouched(self):
        run(["personaje", "crear", "luna"])
        before = tree("personajes")
        code, out, err = run(["personaje", "crear", "luna"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertEqual(err, "Ya existe el personaje luna\n")
        self.assertEqual(tree("personajes"), before)

    def test_crear_existing_file_empty_dir_and_link(self):
        os.makedirs("personajes/vacio")
        with open("personajes/archivo", "w") as f:
            f.write("x")
        os.symlink("nada", "personajes/enlace")
        before = tree("personajes")
        for name in ("vacio", "archivo", "enlace"):
            with self.subTest(name=name):
                code, out, err = run(["personaje", "crear", name])
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertEqual(err, f"Ya existe el personaje {name}\n")
                self.assertEqual(tree("personajes"), before)

    def test_invalid_names(self):
        for name in ("", "..", ".", "a/b", "a\\b", "a\x00b"):
            with self.subTest(name=name):
                code, out, err = run(["personaje", "crear", name])
                shown = repr(name) if "\x00" in name else name
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertEqual(
                    err,
                    f"Nombre de personaje no válido: {shown}. "
                    "Usa letras, números, guiones o guiones bajos.\n",
                )
                self.assertFalse(os.path.lexists("personajes"))

    def test_personajes_is_a_file(self):
        with open("personajes", "w") as f:
            f.write("x")
        code, out, err = run(["personaje", "crear", "luna"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertTrue(
            err.startswith("No se pudo crear el personaje luna: "), err
        )
        self.assertTrue(
            err.endswith(
                ". Revisa los permisos de personajes/ y vuelve a ejecutar.\n"
            ),
            err,
        )
        self.assertNotIn("Traceback", err)
        with open("personajes") as f:
            self.assertEqual(f.read(), "x")

    def test_write_failure_removes_partial_folder(self):
        with mock.patch(
            "atta_video.ejemplo.open", failing_open(open), create=True
        ):
            code, out, err = run(["personaje", "crear", "luna"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("Permission denied", err)
        self.assertFalse(os.path.lexists("personajes"))

    def test_write_failure_keeps_preexisting_personajes(self):
        os.makedirs("personajes/otro")
        with mock.patch(
            "atta_video.ejemplo.open", failing_open(open), create=True
        ):
            code, out, err = run(["personaje", "crear", "luna"])
        self.assertEqual(code, 1)
        self.assertEqual(os.listdir("personajes"), ["otro"])


def leer(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class DibujoTest(InTempDir):
    def setUp(self):
        super().setUp()
        code, out, err = run(["personaje", "crear", "luna"])
        self.assertEqual(code, 0, err)
        self.dir = "personajes/luna"
        self.claves = BOCAS + (SILENCIO,)

    def svgs(self):
        return sorted(n for n in os.listdir(self.dir) if n.endswith(".svg"))

    def test_ejemplo_svg_sin_texto(self):
        esperados = sorted(
            ["pose_frente.svg", "pose_perfil.svg", "ojos_cerrados.svg"]
            + [f"boca_{c}.svg" for c in self.claves]
        )
        self.assertEqual(self.svgs(), esperados)
        for nombre in esperados:
            with self.subTest(nombre=nombre):
                texto = leer(os.path.join(self.dir, nombre))
                self.assertTrue(texto.startswith("<svg"), texto)
                self.assertIsNone(re.search(r"<(text|tspan)", texto, re.I))

    def test_bocas_distintas_y_silencio(self):
        self.assertEqual(len(self.claves), 11)
        contenidos = [
            leer(os.path.join(self.dir, f"boca_{c}.svg")) for c in self.claves
        ]
        self.assertEqual(len(set(contenidos)), 11)

    def test_bocas_mismo_lienzo_y_poses_64(self):
        for c in self.claves:
            with self.subTest(boca=c):
                texto = leer(os.path.join(self.dir, f"boca_{c}.svg"))
                self.assertIn('width="16" height="16"', texto)
                self.assertIn('viewBox="0 0 16 16"', texto)
        for pose in ("frente", "perfil"):
            with self.subTest(pose=pose):
                texto = leer(os.path.join(self.dir, f"pose_{pose}.svg"))
                self.assertIn('width="64" height="64"', texto)

    def test_geometria_fija(self):
        self.assertEqual(ejemplo.BOCA_FRENTE, {"x": 32, "y": 44})
        self.assertEqual(ejemplo.BOCA_PERFIL, {"x": 38, "y": 44})
        self.assertEqual(ejemplo.OJOS_FRENTE, {"x": 24, "y": 24})
        self.assertEqual(ejemplo.OJOS_PERFIL, {"x": 30, "y": 24})
        with open(os.path.join(self.dir, "personaje.json"), encoding="utf-8") as f:
            poses = {p["nombre"]: p for p in json.load(f)["poses"]}
        self.assertEqual(poses["frente"]["boca"], ejemplo.BOCA_FRENTE)
        self.assertEqual(poses["perfil"]["boca"], ejemplo.BOCA_PERFIL)
        self.assertEqual(poses["frente"]["ojos"], ejemplo.OJOS_FRENTE)
        self.assertEqual(poses["perfil"]["ojos"], ejemplo.OJOS_PERFIL)

    def test_hoja_bocas_dentro_de_la_cara(self):
        code, out, err = run(["personaje", "hoja", "personajes/luna"])
        self.assertEqual(code, 0)
        self.assertRegex(out, r"Hoja escrita: .* \(22 celdas\)")
        self.assertEqual(err, "")
        html = leer("personajes/luna/hoja.html")
        caras = {"frente": ejemplo.CARA_FRENTE, "perfil": ejemplo.CARA_PERFIL}
        bocas = {"frente": ejemplo.BOCA_FRENTE, "perfil": ejemplo.BOCA_PERFIL}
        patron = r'<img src="boca_[^"]*" alt="(\w+) · ([^"]*)"([^>]*)>'
        vistas = 0
        for m in re.finditer(patron, html):
            pose, clave, attrs = m.groups()
            if clave not in BOCAS:
                continue
            est = re.search(r"left:([\d.]+)px;top:([\d.]+)px", attrs)
            self.assertIsNotNone(est, attrs)
            self.assertNotIn("translate", attrs)
            dim = re.search(r'width="([\d.]+)" height="([\d.]+)"', attrs)
            self.assertIsNotNone(dim, attrs)
            left, top = float(est.group(1)), float(est.group(2))
            ancho, alto = float(dim.group(1)), float(dim.group(2))
            right, bottom = left + ancho, top + alto
            x0, y0, x1, y1 = caras[pose]
            self.assertTrue(
                x0 <= left and y0 <= top and right <= x1 and bottom <= y1,
                (pose, clave, left, top, right, bottom),
            )
            punto = bocas[pose]
            self.assertEqual(left + ancho / 2, punto["x"], (pose, clave))
            self.assertEqual(top + alto / 2, punto["y"], (pose, clave))
            vistas += 1
        self.assertEqual(vistas, 20)

    def test_poses_ojos_abiertos_sin_boca(self):
        ojos = {"frente": ejemplo.OJOS_FRENTE, "perfil": ejemplo.OJOS_PERFIL}
        for pose, punto in ojos.items():
            with self.subTest(pose=pose):
                texto = leer(os.path.join(self.dir, f"pose_{pose}.svg"))
                etiquetas = set(re.findall(r"<(\w+)", texto))
                # Only the body (rect) and the open eyes (circle): no mouth
                # shape (path, ellipse, line, polygon...) is drawn.
                self.assertEqual(etiquetas, {"svg", "rect", "circle"}, texto)
                centros = re.findall(
                    r'<circle cx="([\d.]+)" cy="([\d.]+)"', texto
                )
                esperados = {
                    (punto["x"] + 4, punto["y"] + 4),
                    (punto["x"] + 12, punto["y"] + 4),
                }
                self.assertEqual(
                    {(float(x), float(y)) for x, y in centros}, esperados
                )

    def test_dibujos_de_boca_cubren_bocas(self):
        self.assertEqual(set(ejemplo._BOCAS), set(BOCAS))
        self.assertNotIn(SILENCIO, ejemplo._BOCAS)

    def test_validar_ejemplo_dibujado(self):
        code, out, err = run(["personaje", "validar", "personajes/luna"])
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(out, "Personaje válido: luna (2 poses, 10 bocas)\n")


class ListarTest(InTempDir):
    def test_listar_empty(self):
        for create in (False, True):
            if create:
                os.makedirs("personajes")
            code, out, err = run(["personaje", "listar"])
            self.assertEqual(code, 0)
            self.assertEqual(
                out,
                "No hay personajes. Crea uno con: "
                "atta-video personaje crear <nombre>\n",
            )
            self.assertEqual(err, "")

    def test_listar_valid_and_invalid_sorted(self):
        run(["personaje", "crear", "sol"])
        run(["personaje", "crear", "luna"])
        with open("personajes/suelto.txt", "w") as f:
            f.write("x")
        os.remove("personajes/sol/ojos_cerrados.svg")
        code, out, err = run(["personaje", "listar"])
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(
            out,
            "luna — 2 poses — válido\nsol — 2 poses — inválido (1 error)\n",
        )
        code, out, err = run(["personaje", "validar", "personajes/sol"])
        self.assertEqual(code, 1)
        self.assertEqual(len(err.splitlines()), 1)

    def test_listar_corrupt_json_and_empty_folder(self):
        os.makedirs("personajes/roto")
        with open("personajes/roto/personaje.json", "w") as f:
            f.write("{")
        os.makedirs("personajes/vacio")
        code, out, err = run(["personaje", "listar"])
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(
            out,
            "roto — 0 poses — inválido (1 error)\n"
            "vacio — 0 poses — inválido (1 error)\n",
        )

    def test_listar_one_pose_many_errors(self):
        os.makedirs("personajes/sol")
        pose = {
            "nombre": "a",
            "archivo": "a.svg",
            "boca": {"x": 1, "y": 1},
            "ojos": {"x": 1, "y": 1},
        }
        with open("personajes/sol/personaje.json", "w") as f:
            json.dump({"nombre": "x", "poses": [pose]}, f)
        code, out, err = run(["personaje", "listar"])
        self.assertTrue(out.startswith("sol — 1 pose — inválido ("), out)
        self.assertTrue(out.endswith(" errores)\n"), out)


if __name__ == "__main__":
    unittest.main()
