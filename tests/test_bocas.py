import json
import os
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET

from atta_video import bocas
from tests.test_cli import run

NOMBRES = ["A", "E", "I", "O", "U", "mbp", "FV", "L", "S", "r"]
M = bocas.MARGEN


def rect(x, y, w, h, **attrs):
    extra = "".join(f' {k.replace("_", "-")}="{v}"' for k, v in attrs.items())
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}"{extra}/>'


def boca(i, fila, col):
    """Mouth i: two overlapping rects; fill identifies it, size differs."""
    x = col * 100 + 10 + (i * 7) % 11
    y = fila * 100 + 20 + col * 3
    w, h = 20 + i * 3, 10 + i * 2
    return rect(x, y, w, h, fill=f"#{i:02x}0000", stroke="#ff0000") + rect(
        x + 2, y + 2, w // 2, h // 2, fill="none", stroke="#00ff00"
    )


def hoja(n=10, extra=""):
    partes = []
    for i in range(n):
        partes.append(boca(i, i // 5, i % 5))
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 300">'
        + "".join(partes)
        + extra
        + "</svg>"
    )


def hoja_filas(filas, extra=""):
    """Sheet with `filas[r]` mouths in row r (mouth sizes cycle)."""
    partes = []
    i = 0
    for fila, n in enumerate(filas):
        for col in range(n):
            partes.append(boca(i % 10, fila, col))
            i += 1
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 600">'
        + "".join(partes)
        + extra
        + "</svg>"
    )


def snapshot(raiz):
    estado = {}
    for base, dirs, files in os.walk(raiz):
        for d in dirs:
            estado[os.path.relpath(os.path.join(base, d), raiz) + "/"] = None
        for f in files:
            ruta = os.path.join(base, f)
            try:
                with open(ruta, "rb") as fh:
                    estado[os.path.relpath(ruta, raiz)] = fh.read()
            except OSError:
                estado[os.path.relpath(ruta, raiz)] = None
    return estado


class BocasBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name
        self.personaje = os.path.join(self.dir, "luna")
        os.mkdir(self.personaje)
        self.json = {
            "nombre": "luna",
            "voz": "abc",
            "bocas": {"silencio": "silencio.svg", "A": "viejo.svg"},
            "poses": [],
        }
        self.escribe_json(self.json)
        self.hoja = os.path.join(self.dir, "hoja.svg")

    def escribe_json(self, data):
        with open(os.path.join(self.personaje, "personaje.json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

    def escribe_hoja(self, texto, modo="w"):
        with open(self.hoja, modo, **({} if "b" in modo else {"encoding": "utf-8"})) as f:
            f.write(texto)

    def corre(self, *extra, hoja=None, personaje=None):
        return run(
            [
                "personaje", "bocas",
                self.personaje if personaje is None else personaje,
                self.hoja if hoja is None else hoja,
                *extra,
            ]
        )

    def lee(self, nombre):
        with open(os.path.join(self.personaje, "bocas", f"{nombre}.svg"), encoding="utf-8") as f:
            return f.read()

    def assert_falla(self, code_out_err, mensaje):
        code, out, err = code_out_err
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.endswith("\n") and err.count("\n") == 1, err)
        self.assertTrue(err.startswith(mensaje), err)

    def assert_sin_cambios(self, antes):
        self.assertEqual(snapshot(self.dir), antes)


class ExitoTest(BocasBase):
    def test_valid_sheet_still_prints_10_bocas(self):
        self.escribe_hoja(hoja())
        code, out, err = self.corre()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"10 bocas guardadas en {self.personaje}/bocas\n")

    def test_small_stroke_inside_figure_is_merged(self):
        # The dot sits inside mouth 4 ("U").
        self.escribe_hoja(hoja(10, rect(425, 36, 2, 2, fill="#123456")))
        code, out, err = self.corre()
        self.assertEqual((code, err), (0, ""))
        self.assertIn("#123456", self.lee("U"))
        for nombre in NOMBRES:
            if nombre != "U":
                self.assertNotIn("#123456", self.lee(nombre))

    def test_small_stroke_outside_joins_nearest(self):
        # Free dot right of the first row, closest to mouth 4 ("U").
        self.escribe_hoja(hoja(10, rect(500, 30, 4, 4, fill="#123456")))
        code, out, err = self.corre()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"10 bocas guardadas en {self.personaje}/bocas\n")
        self.assertIn("#123456", self.lee("U"))
        for nombre in NOMBRES:
            if nombre != "U":
                self.assertNotIn("#123456", self.lee(nombre))
        # The canvas of the joined mouth grows to contain the stroke: mouth
        # "U" spans x 416..448, the stroke reaches x 504.
        ancho_con = float(ET.fromstring(self.lee("U")).get("viewBox").split()[2])
        self.escribe_hoja(hoja())
        self.corre()
        ancho_sin = float(ET.fromstring(self.lee("U")).get("viewBox").split()[2])
        self.assertGreater(ancho_con, ancho_sin)
        self.assertGreaterEqual(ancho_con, 504 - 416)

    def test_writes_ten_mouths_in_reading_order(self):
        self.escribe_hoja(hoja())
        code, out, err = self.corre()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"10 bocas guardadas en {self.personaje}/bocas\n")
        for i, nombre in enumerate(NOMBRES):
            self.assertIn(f"#{i:02x}0000", self.lee(nombre), nombre)

    def test_rotate_on_ignored_elements_is_not_an_error(self):
        extra = (
            '<defs transform="rotate(45)"><linearGradient id="g"/></defs>'
            '<text transform="rotate(30)">hola</text>'
            '<title transform="skewX(10)">hoja</title>'
        )
        self.escribe_hoja(hoja(extra=extra))
        code, out, err = self.corre()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"10 bocas guardadas en {self.personaje}/bocas\n")

    def test_output_path_as_typed_without_trailing_slash(self):
        self.escribe_hoja(hoja())
        code, out, err = self.corre(personaje=self.personaje + "/")
        self.assertEqual(code, 0)
        self.assertEqual(out, f"10 bocas guardadas en {self.personaje}/bocas\n")

    def test_same_canvas_centered_and_same_top(self):
        self.escribe_hoja(hoja())
        self.corre()
        lienzos = set()
        W = H = 0
        cajas = {}
        for nombre in NOMBRES:
            raiz = ET.fromstring(self.lee(nombre))
            lienzos.add((raiz.get("width"), raiz.get("height"), raiz.get("viewBox")))
            grupos = bocas.agrupar(bocas.listar_formas(raiz))
            self.assertEqual(len(grupos), 1, nombre)
            cajas[nombre] = grupos[0][0]
        self.assertEqual(len(lienzos), 1)
        ancho, alto, vb = lienzos.pop()
        # W and H are the biggest box among the sheet mouths (last mouth).
        W, H = 20 + 9 * 3, 10 + 9 * 2
        self.assertEqual(float(ancho), W + 2 * M)
        self.assertEqual(float(alto), H + 2 * M)
        self.assertEqual(vb, f"0 0 {ancho} {alto}")
        for nombre, (x0, y0, x1, y1) in cajas.items():
            self.assertAlmostEqual(y0, M, places=3, msg=nombre)
            self.assertAlmostEqual((x0 + x1) / 2, (W + 2 * M) / 2, places=3, msg=nombre)

    def test_stroke_group_counts_as_one(self):
        raiz = bocas.parsear_hoja(hoja().encode())
        self.assertEqual(len(bocas.agrupar(bocas.listar_formas(raiz))), 10)

    def test_nested_groups_and_translate_scale(self):
        partes = []
        for i in range(10):
            x, y = (i % 5) * 100 + 10, (i // 5) * 100 + 10
            partes.append(
                f'<g transform="translate({x} {y})"><g transform="scale(2)">'
                f'{rect(0, 0, 5 + i, 5, fill="#%02x0000" % i)}</g></g>'
            )
        self.escribe_hoja(
            '<svg xmlns="http://www.w3.org/2000/svg">' + "".join(partes) + "</svg>"
        )
        code, out, err = self.corre()
        self.assertEqual((code, err), (0, ""))
        self.assertIn("#090000", self.lee("r"))

    def test_path_curves_group_by_control_points(self):
        partes = []
        for i in range(10):
            x, y = (i % 5) * 100 + 10, (i // 5) * 100 + 10
            partes.append(
                f'<path d="M{x} {y} c 5 -5 10 -5 15 0 s 5 5 10 0 q 5 5 10 0 t 5 0'
                f' h 3 v 4 a 4 4 0 0 1 -8 0 z" fill="#{i:02x}0000"/>'
            )
        self.escribe_hoja(
            '<svg xmlns="http://www.w3.org/2000/svg">' + "".join(partes) + "</svg>"
        )
        code, out, err = self.corre()
        self.assertEqual((code, err), (0, ""))

    def test_personaje_json_keeps_keys_and_silencio(self):
        self.escribe_hoja(hoja())
        self.corre()
        ruta = os.path.join(self.personaje, "personaje.json")
        with open(ruta, "rb") as f:
            crudo = f.read()
        data = json.loads(crudo)
        self.assertEqual(list(data), ["nombre", "voz", "bocas", "poses"])
        self.assertEqual(data["bocas"]["silencio"], "silencio.svg")
        for nombre in NOMBRES:
            self.assertEqual(data["bocas"][nombre], f"bocas/{nombre}.svg")
        self.assertTrue(crudo.endswith(b"}\n"))
        self.assertIn(b'\n  "nombre"', crudo)

    def test_bocas_created_when_not_an_object(self):
        self.json["bocas"] = "x"
        self.escribe_json(self.json)
        self.escribe_hoja(hoja())
        self.assertEqual(self.corre()[0], 0)
        with open(os.path.join(self.personaje, "personaje.json"), encoding="utf-8") as f:
            self.assertEqual(sorted(json.load(f)["bocas"]), sorted(NOMBRES))

    def test_idempotent_bytes_and_no_temporaries(self):
        self.escribe_hoja(hoja())
        self.corre()
        primero = snapshot(self.dir)
        self.corre()
        self.assertEqual(snapshot(self.dir), primero)
        self.assertEqual(
            sorted(os.listdir(self.personaje)), ["bocas", "personaje.json"]
        )


class ColorTest(BocasBase):
    def test_color_replaces_attribute_style_and_inherited(self):
        partes = []
        for i in range(10):
            x, y = (i % 5) * 100 + 10, (i // 5) * 100 + 10
            partes.append(
                f'<g stroke="#111111" style="stroke : #222222; fill:#333333">'
                f'{rect(x, y, 20, 10, stroke="red", style="stroke:#444;fill:#555")}'
                f'{rect(x, y + 5, 5, 5, stroke="none", fill="#666666")}'
                f'{rect(x, y + 5, 5, 5, fill="#777777")}</g>'
            )
        self.escribe_hoja(
            '<svg xmlns="http://www.w3.org/2000/svg">' + "".join(partes) + "</svg>"
        )
        code, out, err = self.corre("--color-linea", "#1A1918")
        self.assertEqual((code, err), (0, ""))
        for nombre in NOMBRES:
            texto = self.lee(nombre)
            raiz = ET.fromstring(texto)
            for el in raiz.iter():
                trazo = el.get("stroke")
                if trazo is not None and "fill" not in (el.get("fill") or ""):
                    self.assertIn(trazo, ("#1A1918", "none"))
                estilo = el.get("style") or ""
                for valor in re.findall(r"stroke\s*:\s*([^;]*)", estilo):
                    self.assertEqual(valor.strip(), "#1A1918")
            self.assertNotIn("red", texto)
            self.assertIn("#333333", texto)
            self.assertIn("fill:#555", texto)
            self.assertIn("#666666", texto)
            self.assertIn("#777777", texto)
            self.assertEqual(texto.count("stroke="), 3)

    def test_option_before_positionals(self):
        self.escribe_hoja(hoja())
        code, out, err = run(
            ["personaje", "bocas", "--color-linea", "#abc", self.personaje, self.hoja]
        )
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("#ff0000", self.lee("A"))
        self.assertIn("#abc", self.lee("A"))

    def test_without_option_keeps_colors(self):
        self.escribe_hoja(hoja())
        self.corre()
        self.assertIn("#ff0000", self.lee("A"))

    def test_invalid_colors_before_reading_sheet(self):
        # The sheet does not exist: the colour must be reported first.
        antes = snapshot(self.dir)
        for valor in ("rojo", "#12", "#gggggg", "", "#abc\x00", "#abc\n", "#12345"):
            with self.subTest(valor=valor):
                resultado = run(
                    ["personaje", "bocas", self.personaje, self.hoja, "--color-linea", valor]
                )
                shown = valor if valor.isprintable() else repr(valor)
                self.assert_falla(
                    resultado,
                    f"El color {shown} no es válido: usa #RGB o #RRGGBB,"
                    " por ejemplo #1a1918",
                )
                self.assert_sin_cambios(antes)


class FalloTest(BocasBase):
    def prueba(self, mensaje):
        antes = snapshot(self.dir)
        self.assert_falla(self.corre(), mensaje)
        self.assert_sin_cambios(antes)

    def test_wrong_group_counts(self):
        for n in (8, 0, 11):
            with self.subTest(n=n):
                if n == 11:
                    texto = hoja(10, rect(550, 250, 30, 30))
                else:
                    texto = hoja(n)
                self.escribe_hoja(texto)
                antes = snapshot(self.dir)
                code, out, err = self.corre()
                self.assertEqual(
                    (code, out, err),
                    (1, "", f"La hoja tiene {n} bocas; se esperan 10\n"),
                )
                self.assert_sin_cambios(antes)

    def test_two_rows_of_three_rejected(self):
        self.escribe_hoja(hoja_filas([3, 3]))
        antes = snapshot(self.dir)
        self.assertEqual(
            self.corre(),
            (1, "", "La hoja no tiene 2 filas de 5 bocas: se detectaron 2 filas de 3\n"),
        )
        self.assert_sin_cambios(antes)

    def test_two_rows_of_three_with_loose_strokes_rejected(self):
        extra = rect(520, 30, 3, 3) + rect(530, 140, 3, 3) + rect(540, 150, 3, 3)
        self.escribe_hoja(hoja_filas([3, 3], extra))
        self.prueba("La hoja no tiene 2 filas de 5 bocas: se detectaron 2 filas de 3")

    def test_regular_but_wrong_rows_rejected(self):
        casos = (
            ([10], "1 filas de 10"),
            ([2, 2, 2, 2, 2], "5 filas de 2"),
            ([4, 4], "2 filas de 4"),
        )
        for filas, resto in casos:
            with self.subTest(filas=filas):
                self.escribe_hoja(hoja_filas(filas))
                self.prueba(
                    f"La hoja no tiene 2 filas de 5 bocas: se detectaron {resto}"
                )

    def test_irregular_rows_with_ten_groups_rejected(self):
        self.escribe_hoja(hoja_filas([4, 6]))
        self.prueba(
            "La hoja no tiene 2 filas de 5 bocas: se detectaron 2 filas de 4, 6"
        )

    def test_folder_missing_or_file(self):
        self.escribe_hoja(hoja())
        antes = snapshot(self.dir)
        falsa = os.path.join(self.dir, "nada")
        self.assert_falla(self.corre(personaje=falsa), f"La carpeta {falsa} no existe")
        archivo = os.path.join(self.dir, "hoja.svg")
        self.assert_falla(self.corre(personaje=archivo), f"La carpeta {archivo} no existe")
        self.assert_sin_cambios(antes)

    def test_personaje_json_cases(self):
        self.escribe_hoja(hoja())
        ruta = os.path.join(self.personaje, "personaje.json")
        os.remove(ruta)
        self.prueba(f"Falta personaje.json en {self.personaje}")
        for contenido, esperado in (
            (b"{no", "personaje.json no es JSON válido: corrige el archivo y vuelve a ejecutar"),
            (b"\xff\xfe\x00", "personaje.json no es JSON válido: corrige el archivo y vuelve a ejecutar"),
            (b"[1]", "personaje.json debe ser un objeto JSON: corrige el archivo y vuelve a ejecutar"),
        ):
            with self.subTest(contenido=contenido):
                with open(ruta, "wb") as f:
                    f.write(contenido)
                self.prueba(esperado)

    def test_sheet_missing_or_directory(self):
        antes = snapshot(self.dir)
        for ruta in (os.path.join(self.dir, "no.svg"), self.dir):
            with self.subTest(ruta=ruta):
                self.assert_falla(
                    self.corre(hoja=ruta),
                    f"No se encontró la hoja {ruta}: revisa la ruta",
                )
        self.assert_sin_cambios(antes)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root lee todo")
    def test_sheet_unreadable(self):
        self.escribe_hoja(hoja())
        os.chmod(self.hoja, 0)
        self.addCleanup(os.chmod, self.hoja, 0o600)
        self.prueba(f"No se pudo leer la hoja {self.hoja}: ")

    def test_invalid_svgs(self):
        casos = {
            "no xml": "esto no es xml",
            "raiz": "<html></html>",
            "doctype": '<!DOCTYPE svg><svg xmlns="http://www.w3.org/2000/svg"/>',
            "entity": '<!DOCTYPE svg [<!ENTITY a "x">]><svg xmlns="http://www.w3.org/2000/svg">&a;</svg>',
            "externa": '<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
            '<svg xmlns="http://www.w3.org/2000/svg">&x;</svg>',
            "laughs": '<!DOCTYPE l [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]>'
            '<svg xmlns="http://www.w3.org/2000/svg">&b;</svg>',
        }
        for nombre, texto in casos.items():
            with self.subTest(caso=nombre):
                self.escribe_hoja(texto)
                self.prueba(f"La hoja {self.hoja} no es un SVG válido: ")

    def test_oversized_sheet(self):
        self.escribe_hoja(hoja(10, "<!--" + "x" * (10 * 1024 * 1024) + "-->"))
        self.prueba(f"La hoja {self.hoja} no es un SVG válido: pesa más de 10 MB")

    def test_unsupported_transform_and_geometry(self):
        casos = {
            "rotate": (
                hoja(10, '<g transform="rotate(10)">' + rect(1, 1, 5, 5) + "</g>"),
                "rotate en transform",
            ),
            "skew": (
                hoja(10, '<rect width="5" height="5" transform="skewX(5)"/>'),
                "skewX en transform",
            ),
            "transform ilegible": (
                hoja(10, '<rect width="5" height="5" transform="girar"/>'),
                "transform en <rect>",
            ),
            "translate mal formado": (
                hoja(10, '<rect width="5" height="5" transform="translate(1 x)"/>'),
                "translate en transform",
            ),
            "d": (hoja(10, '<path d="M 0 0 L 1 x"/>'), "d en <path>"),
            "d comando": (hoja(10, '<path d="L 1 1"/>'), "d en <path>"),
            "numero": (hoja(10, '<rect width="abc" height="5"/>'), "width en <rect>"),
            "points": (hoja(10, '<polygon points="0 0 1 x"/>'), "points en <polygon>"),
            "points impar": (hoja(10, '<polyline points="0 0 1"/>'), "points en <polyline>"),
        }
        for nombre, (texto, sujeto) in casos.items():
            with self.subTest(caso=nombre):
                self.escribe_hoja(texto)
                antes = snapshot(self.dir)
                code, out, err = self.corre()
                self.assertEqual(
                    (code, out, err), (1, "", f"La hoja usa {sujeto} no soportado\n")
                )
                for frase in ("ilegible", "no numérico"):
                    self.assertNotIn(frase, err)
                self.assertNotIn("Traceback", err)
                self.assert_sin_cambios(antes)

    def test_bocas_is_a_file(self):
        self.escribe_hoja(hoja())
        with open(os.path.join(self.personaje, "bocas"), "w") as f:
            f.write("x")
        antes = snapshot(self.dir)
        code, out, err = self.corre()
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.startswith("No se pudo escribir "), err)
        self.assert_sin_cambios(antes)

    def test_bocas_symlink_is_rejected(self):
        self.escribe_hoja(hoja())
        fuera = os.path.join(self.dir, "fuera")
        os.mkdir(fuera)
        os.symlink(fuera, os.path.join(self.personaje, "bocas"))
        antes = snapshot(self.dir)
        code, out, err = self.corre()
        self.assertEqual((code, out), (1, ""))
        destino = os.path.join(self.personaje, "bocas")
        self.assertEqual(
            err,
            f"No se pudo escribir {destino}: es un enlace simbólico;"
            " usa una carpeta real\n",
        )
        self.assertEqual(os.listdir(fuera), [])
        self.assert_sin_cambios(antes)

    def test_interrupt_during_replace_leaves_no_temporaries(self):
        self.escribe_hoja(hoja())
        real = os.replace

        def interrumpe(src, dst):
            if dst.endswith("E.svg"):
                raise KeyboardInterrupt
            real(src, dst)

        os.replace = interrumpe
        try:
            with self.assertRaises(KeyboardInterrupt):
                self.corre()
        finally:
            os.replace = real
        sobrantes = [f for f in os.listdir(self.personaje) if f.endswith(".tmp")]
        self.assertEqual(sobrantes, [])

    def test_empty_and_nul_paths(self):
        self.escribe_hoja(hoja())
        antes = snapshot(self.dir)
        for valor in ("", "a\x00b"):
            with self.subTest(valor=valor):
                shown = valor if valor.isprintable() else repr(valor)
                code, out, err = self.corre(personaje=valor)
                self.assertEqual((code, out), (1, ""))
                self.assertTrue(err.startswith("La carpeta "), err)
                self.assertTrue(err.endswith(" no existe\n"), err)
                code, out, err = self.corre(hoja=valor)
                self.assertEqual((code, out), (1, ""))
                self.assertEqual(
                    err, f"No se encontró la hoja {shown}: revisa la ruta\n"
                )
        self.assert_sin_cambios(antes)


class PurasTest(unittest.TestCase):
    def test_number_format_is_stable(self):
        self.assertEqual(bocas._fmt(1e-9), "0")
        self.assertEqual(bocas._fmt(-1e-9), "0")
        self.assertEqual(bocas._fmt(12.0), "12")
        self.assertEqual(bocas._fmt(1.23456), "1.235")
        self.assertEqual(bocas._fmt(1e20).count("e"), 0)

    @staticmethod
    def _figuras(area_pequena):
        """Ten 20x20 figures (median area 400, threshold 100) + one small."""
        grupos = [
            ((k * 100, 0, k * 100 + 20, 20), [f"f{k}"]) for k in range(10)
        ]
        # 1 unit wide, `area_pequena` tall, 5 units right of figure 2.
        grupos.append(((225, 0, 226, area_pequena), ["trazo"]))
        return grupos

    def test_small_stroke_threshold_boundary(self):
        # Median of [400]*10 + [a] is 400, threshold 100: strictly below joins.
        for area, unido in ((99, True), (100, False), (101, False)):
            with self.subTest(area=area):
                resultado = bocas.unir_trazos_pequenos(self._figuras(area))
                if unido:
                    self.assertEqual(len(resultado), 10)
                    caja, miembros = resultado[2]
                    self.assertEqual(miembros, ["f2", "trazo"])
                    self.assertEqual(caja, (200, 0, 226, 99))
                else:
                    self.assertEqual(len(resultado), 11)
                    self.assertEqual(resultado, self._figuras(area))

    def test_small_stroke_at_threshold_counts_as_extra_mouth(self):
        # Through the public path: a stroke of exactly 25 % is an 11th group.
        grupos = self._figuras(100)
        with self.assertRaises(bocas.BocasError) as ctx:
            bocas.asignar_nombres(grupos)
        self.assertEqual(
            str(ctx.exception), "La hoja tiene 11 bocas; se esperan 10"
        )

    def test_zero_median_merges_nothing(self):
        # Five zero-area strokes out of nine groups: median 0, no merging.
        lineas = [((k * 10, 50, k * 10 + 5, 50), [f"l{k}"]) for k in range(5)]
        figuras = [((k * 100, 0, k * 100 + 20, 20), [f"f{k}"]) for k in range(4)]
        grupos = lineas + figuras
        self.assertEqual(bocas.unir_trazos_pequenos(grupos), grupos)

    def test_no_small_groups_merges_nothing(self):
        # All areas equal: none is under 25 % of the median.
        grupos = [((k * 100, 0, k * 100 + 20, 20), [f"f{k}"]) for k in range(3)]
        self.assertEqual(bocas.unir_trazos_pequenos(grupos), grupos)
        self.assertEqual(bocas.unir_trazos_pequenos([]), [])

    def test_small_stroke_joins_original_nearest_figure(self):
        # Two strokes: the second is closer to the first stroke than to any
        # figure, but still joins the nearest figure, never another stroke.
        grupos = [
            ((0, 0, 20, 20), ["a"]),
            ((200, 0, 220, 20), ["b"]),
            ((30, 0, 32, 2), ["s1"]),
            ((35, 0, 37, 2), ["s2"]),
        ]
        resultado = bocas.unir_trazos_pequenos(grupos)
        self.assertEqual(
            resultado,
            [((0, 0, 37, 20), ["a", "s1", "s2"]), ((200, 0, 220, 20), ["b"])],
        )

    def test_validation_path_used_by_generar_rejects_two_rows_of_three(self):
        # generar._validar runs asignar_nombres(agrupar(listar_formas(...))).
        raiz = bocas.parsear_hoja(hoja_filas([3, 3]).encode())
        with self.assertRaises(bocas.BocasError) as ctx:
            bocas.asignar_nombres(bocas.agrupar(bocas.listar_formas(raiz)))
        self.assertEqual(
            str(ctx.exception),
            "La hoja no tiene 2 filas de 5 bocas: se detectaron 2 filas de 3",
        )


if __name__ == "__main__":
    unittest.main()
