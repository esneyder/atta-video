import builtins
import contextlib
import io
import os
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib
from unittest import mock

from atta_video.vectorizar import asignar_capas, interior_cerrado, vectorizar

try:
    import PIL  # noqa: F401

    HAS_PIL = True
except ImportError:
    HAS_PIL = False

INK = (0x1A, 0x19, 0x18)
CORAL = (0xFF, 0x6B, 0x4A)
OPAQUE = 255

FAKE_SVG = (
    '<?xml version="1.0" standalone="no"?>\n'
    '<svg version="1.0" xmlns="http://www.w3.org/2000/svg" width="8.000000pt"'
    ' height="8.000000pt" viewBox="0 0 8.000000 8.000000">\n'
    '<g transform="translate(0.000000,8.000000) scale(0.100000,-0.100000)"'
    ' fill="#000000" stroke="none">\n'
    '<path d="M10 10 L70 10 L70 70 Z"/>\n</g>\n</svg>\n'
)


def write_png(path, width, height, pixels):
    """Write an RGBA PNG without Pillow. pixels: flat list of (r,g,b,a)."""
    raw = b""
    for y in range(height):
        raw += b"\x00" + b"".join(
            bytes(p) for p in pixels[y * width:(y + 1) * width]
        )

    def chunk(kind, data):
        body = kind + data
        return (
            struct.pack(">I", len(data))
            + body
            + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
        )

    with open(path, "wb") as handle:
        handle.write(b"\x89PNG\r\n\x1a\n")
        handle.write(chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)))
        handle.write(chunk(b"IDAT", zlib.compress(raw)))
        handle.write(chunk(b"IEND", b""))


def ring_pixels(size=7, color=INK):
    """size x size transparent canvas with a closed 1px ring of color."""
    pixels = []
    for y in range(size):
        for x in range(size):
            edge = x in (1, size - 2) or y in (1, size - 2)
            inside = 1 <= x <= size - 2 and 1 <= y <= size - 2
            pixels.append(color + (OPAQUE,) if edge and inside else (0, 0, 0, 0))
    return pixels


class Fake:
    def __init__(self, svg=FAKE_SVG, error=None):
        self.svg = svg
        self.error = error
        self.calls = []
        self.pbms = []

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        with open(cmd[-1], encoding="ascii") as handle:
            self.pbms.append(handle.read())
        if self.error:
            raise self.error
        return subprocess.CompletedProcess(cmd, 0, stdout=self.svg, stderr="")


def call(*args, **kwargs):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = vectorizar(*args, **kwargs)
    return code, out.getvalue(), err.getvalue()


def has_potrace(_name):
    return "/usr/bin/potrace"


class PureTest(unittest.TestCase):
    def test_nearest_color_and_background(self):
        paleta = ["#1a1918", "#ff6b4a"]
        pixels = [
            INK + (255,),
            CORAL + (255,),
            (250, 250, 250, 255),  # nearer to white
            (0, 0, 0, 255),  # nearer to ink
            (255, 100, 70, 255),  # nearer to coral
            CORAL + (127,),  # alpha < 128
            CORAL + (128,),  # alpha == 128 counts
        ]
        self.assertEqual(
            asignar_capas(pixels, paleta), [0, 1, None, 0, 1, None, 1]
        )

    def test_tie_goes_to_first_color(self):
        paleta = ["#000000", "#020000"]
        self.assertEqual(asignar_capas([(1, 0, 0, 255)], paleta), [0])

    def test_white_tie_is_not_background(self):
        # equidistant from white and the only color: stays in the layer
        paleta = ["#fffffd"]
        self.assertEqual(asignar_capas([(255, 255, 254, 255)], paleta), [0])
        self.assertEqual(asignar_capas([(255, 255, 255, 255)], paleta), [None])

    def test_interior_cerrado_flood_fill(self):
        pixels = ring_pixels(7)
        fondo = [a < 128 for (_, _, _, a) in pixels]
        interior = interior_cerrado(fondo, 7, 7)
        expected = {y * 7 + x for y in range(2, 5) for x in range(2, 5)}
        self.assertEqual({i for i, v in enumerate(interior) if v}, expected)

    def test_open_contour_has_no_interior(self):
        pixels = ring_pixels(7)
        pixels[1 * 7 + 3] = (0, 0, 0, 0)  # gap in the top edge
        fondo = [a < 128 for (_, _, _, a) in pixels]
        self.assertFalse(any(interior_cerrado(fondo, 7, 7)))

    def test_flood_uses_four_neighbours_only(self):
        # the centre only touches the outside diagonally: still enclosed
        w = 5
        wall = {(1, 2), (2, 1), (2, 3), (3, 2)}
        fondo = [(x, y) not in wall for y in range(w) for x in range(w)]
        interior = interior_cerrado(fondo, w, w)
        self.assertTrue(interior[2 * w + 2])
        self.assertEqual(sum(interior), 1)


class ValidationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.salida = os.path.join(self.tmp, "out", "x.svg")

    def assert_fails(self, args, expected, **kwargs):
        kwargs.setdefault("which", has_potrace)
        kwargs.setdefault("run", Fake())
        code, out, err = call(*args, **kwargs)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, expected + "\n")
        self.assertFalse(os.path.exists(self.salida))
        self.assertFalse(os.path.exists(os.path.dirname(self.salida)))

    def test_extension_errors(self):
        for name, shown in (
            ("dibujo.gif", "dibujo.gif"),
            ("dibujo", "dibujo"),
            ("dir/dibujo.gif", "dibujo.gif"),
        ):
            with self.subTest(name=name):
                self.assert_fails(
                    (name, "#1a1918", self.salida),
                    f"El dibujo debe ser PNG o JPG: {shown}",
                    which=lambda n: None,
                )

    def test_extension_checked_before_potrace_and_uppercase_ok(self):
        # uppercase extension passes the first check and reaches potrace
        self.assert_fails(
            ("dibujo.PNG", "#1a1918", self.salida),
            "Falta potrace. Instálalo con: brew install potrace",
            which=lambda n: None,
        )

    def test_potrace_missing(self):
        self.assert_fails(
            ("dibujo.png", "#1a1918", self.salida),
            "Falta potrace. Instálalo con: brew install potrace",
            which=lambda n: None,
        )

    def test_invalid_colors(self):
        for valor in ("rojo", "#fff", "#gggggg", "", "a,,b", "#1a1918,", "#1a1918\n"):
            with self.subTest(valor=valor):
                bad = [p for p in valor.split(",") if not re.fullmatch("#[0-9a-fA-F]{6}", p)][0]
                self.assert_fails(
                    ("d.png", valor, self.salida),
                    f"Color no válido: {bad}. Usa el formato #rrggbb,"
                    " por ejemplo #1a1918.",
                )

    def test_nul_color_uses_repr(self):
        self.assert_fails(
            ("d.png", "#1a19\x0018", self.salida),
            "Color no válido: '#1a19\\x0018'. Usa el formato #rrggbb,"
            " por ejemplo #1a1918.",
        )

    def test_invalid_relleno(self):
        self.assert_fails(
            ("d.png", "#1a1918", self.salida, "blanco"),
            "Color no válido: blanco. Usa el formato #rrggbb,"
            " por ejemplo #1a1918.",
        )

    def test_repeated_color(self):
        self.assert_fails(
            ("d.png", "#1a1918,#1A1918", self.salida),
            "Color repetido: #1a1918. Cada color va una sola vez.",
        )

    def test_bad_salida(self):
        for valor, shown in (
            ("x.png", "x.png"),
            ("", ""),
            ("a\x00.svg", "'a\\x00.svg'"),
            ("x.svg.txt", "x.svg.txt"),
        ):
            with self.subTest(valor=valor):
                code, out, err = call(
                    "d.png", "#1a1918", valor, which=has_potrace, run=Fake()
                )
                self.assertEqual((code, out), (1, ""))
                self.assertEqual(
                    err, f"La salida debe ser un archivo .svg: {shown}.\n"
                )

    @unittest.skipUnless(HAS_PIL, "Pillow no instalado")
    def test_unreadable_drawing(self):
        basura = os.path.join(self.tmp, "basura.png")
        with open(basura, "wb") as handle:
            handle.write(b"no soy un png")
        for ruta in (os.path.join(self.tmp, "no-existe.png"), basura, "a\x00.png"):
            with self.subTest(ruta=ruta):
                shown = repr(ruta) if "\x00" in ruta else ruta
                self.assert_fails(
                    (ruta, "#1a1918", self.salida),
                    f"No se pudo leer el dibujo: {shown}."
                    " Comprueba que existe y que es un PNG o JPG válido.",
                )

    def test_pillow_missing(self):
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "PIL" or name.startswith("PIL."):
                raise ImportError("no PIL")
            return real_import(name, *args, **kwargs)

        with mock.patch("builtins.__import__", fake_import):
            self.assert_fails(
                ("d.png", "#1a1918", self.salida),
                "Falta Pillow. Instálalo con: pip install Pillow",
            )


@unittest.skipUnless(HAS_PIL, "Pillow no instalado")
class VectorizarTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.png = os.path.join(self.tmp, "dibujo.png")
        write_png(self.png, 7, 7, ring_pixels())
        self.salida = os.path.join(self.tmp, "personajes/luna/poses/saluda.svg")

    def read(self):
        with open(self.salida, encoding="utf-8") as handle:
            return handle.read()

    def test_two_layers_exact_fills_and_message(self):
        pixels = ring_pixels()
        pixels[3 * 7 + 3] = CORAL + (OPAQUE,)
        write_png(self.png, 7, 7, pixels)
        fake = Fake()
        code, out, err = call(
            self.png, "#1A1918,#ff6b4a", self.salida, which=has_potrace, run=fake
        )
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"Vectorizado: {self.salida} (2 colores)\n")
        svg = self.read()
        self.assertEqual(re.findall(r'<g[^>]* fill="(#[0-9a-f]{6})"', svg),
                         ["#1a1918", "#ff6b4a"])
        self.assertEqual(svg.count("<g"), 2)
        self.assertNotIn("#000000", svg)
        self.assertEqual(len(re.findall(r"<path", svg)), 2)
        self.assertNotRegex(svg, r"<path[^>]*fill=")
        cmd, kwargs = fake.calls[0]
        self.assertEqual(cmd[:2], ["potrace", "--svg"])
        self.assertFalse(kwargs.get("shell"))
        self.assertIn("timeout", kwargs)
        self.assertFalse(os.path.exists(cmd[-1]))  # temp dir removed

    def test_singular_color(self):
        code, out, err = call(
            self.png, "#1a1918", self.salida, which=has_potrace, run=Fake()
        )
        self.assertEqual(out, f"Vectorizado: {self.salida} (1 color)\n")

    def test_relleno_adds_bottom_layer(self):
        fake = Fake()
        code, out, err = call(
            self.png, "#1a1918", self.salida, "#FFFFFF", which=has_potrace, run=fake
        )
        self.assertEqual((code, err), (0, ""))
        self.assertIn("(1 color)", out)
        svg = self.read()
        self.assertEqual(re.findall(r'<g[^>]* fill="(#[0-9a-f]{6})"', svg),
                         ["#ffffff", "#1a1918"])
        # first traced mask is the interior: only the 3x3 enclosed pixels
        rows = fake.pbms[0].split("\n")[2:9]
        interior = [(x, y) for y, r in enumerate(rows) for x, c in enumerate(r) if c == "1"]
        self.assertEqual(
            sorted(interior), sorted((x, y) for y in range(2, 5) for x in range(2, 5))
        )

    def test_without_relleno_no_extra_layer_or_rect(self):
        code, out, err = call(
            self.png, "#1a1918", self.salida, which=has_potrace, run=Fake()
        )
        svg = self.read()
        self.assertNotIn("#ffffff", svg)
        self.assertNotIn("<rect", svg)
        self.assertEqual(svg.count("<g"), 1)

    def test_empty_layer_emits_group_without_path(self):
        fake = Fake()
        code, out, err = call(
            self.png, "#1a1918,#00ff00", self.salida, which=has_potrace, run=fake
        )
        self.assertEqual(code, 0)
        self.assertEqual(len(fake.calls), 1)
        svg = self.read()
        self.assertRegex(svg, r'<g fill="#00ff00"></g>')
        self.assertIn("(2 colores)", out)

    def test_potrace_failure_leaves_no_svg(self):
        for error in (
            subprocess.CalledProcessError(1, "potrace"),
            subprocess.TimeoutExpired("potrace", 60),
        ):
            with self.subTest(error=type(error).__name__):
                code, out, err = call(
                    self.png, "#1a1918", self.salida,
                    which=has_potrace, run=Fake(error=error),
                )
                self.assertEqual((code, out), (1, ""))
                self.assertEqual(
                    err,
                    "potrace falló al trazar el color #1a1918."
                    " Revisa el dibujo y vuelve a ejecutar.\n",
                )
                self.assertFalse(os.path.exists(self.salida))

    def test_potrace_output_without_group_fails(self):
        code, out, err = call(
            self.png, "#1a1918", self.salida,
            which=has_potrace, run=Fake(svg="<svg/>"),
        )
        self.assertEqual(code, 1)
        self.assertIn("potrace falló al trazar el color #1a1918.", err)

    def test_overwrites_and_leaves_no_temp_files(self):
        os.makedirs(os.path.dirname(self.salida))
        with open(self.salida, "w") as handle:
            handle.write("viejo")
        call(self.png, "#1a1918", self.salida, which=has_potrace, run=Fake())
        self.assertIn("<svg", self.read())
        self.assertEqual(os.listdir(os.path.dirname(self.salida)), ["saluda.svg"])

    def test_unwritable_output(self):
        bloqueo = os.path.join(self.tmp, "archivo")
        with open(bloqueo, "w") as handle:
            handle.write("x")
        salida = os.path.join(bloqueo, "x.svg")
        code, out, err = call(
            self.png, "#1a1918", salida, which=has_potrace, run=Fake()
        )
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.startswith(f"No se pudo escribir {salida}: "))
        self.assertTrue(
            err.endswith(". Revisa los permisos y vuelve a ejecutar.\n")
        )
        self.assertNotIn("Traceback", err)

    def test_jpeg_input_is_accepted(self):
        from PIL import Image

        jpg = os.path.join(self.tmp, "d.JPG")
        Image.new("RGB", (6, 6), (0x1A, 0x19, 0x18)).save(jpg)
        fake = Fake()
        code, out, err = call(jpg, "#1a1918", self.salida, which=has_potrace, run=fake)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(len(fake.calls), 1)

    def test_renamed_non_png_is_unreadable(self):
        from PIL import Image

        gif = os.path.join(self.tmp, "falso.png")
        Image.new("RGB", (4, 4), (0, 0, 0)).save(gif, format="GIF")
        code, out, err = call(gif, "#1a1918", self.salida, which=has_potrace, run=Fake())
        self.assertEqual(code, 1)
        self.assertIn("No se pudo leer el dibujo:", err)


@unittest.skipUnless(HAS_PIL and shutil.which("potrace"), "falta Pillow o potrace")
class IntegrationTest(unittest.TestCase):
    def test_real_potrace(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        png = os.path.join(tmp, "d.png")
        write_png(png, 7, 7, ring_pixels(7, CORAL))
        salida = os.path.join(tmp, "o", "s.svg")
        code, out, err = call(png, "#1a1918,#ff6b4a", salida, "#ffffff")
        self.assertEqual((code, err), (0, ""))
        with open(salida, encoding="utf-8") as handle:
            svg = handle.read()
        self.assertEqual(
            re.findall(r'<g[^>]* fill="(#[0-9a-f]{6})"', svg),
            ["#ffffff", "#1a1918", "#ff6b4a"],
        )
        self.assertIn("<path", svg)


if __name__ == "__main__":
    unittest.main()
