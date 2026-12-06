import contextlib
import copy
import io
import json
import os
import re
import struct
import tempfile
import unittest
from unittest import mock

from atta_video.cli import main
from atta_video.personaje import BOCAS
from tests.test_personaje import crear, datos, pose, touch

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


def png(ancho, alto):
    return (
        b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR"
        + struct.pack(">II", ancho, alto) + b"\x08\x02\x00\x00\x00"
        + b"\x00\x00\x00\x00"
    )


def captions(html):
    return re.findall(r"<figcaption>(.*?)</figcaption>", html, re.S)


def _celda_fija(parte, etiqueta, estilo):
    return (
        '<td><figure class="celda"><div class="caja"><div class="lienzo libre">'
        '<img src="poses/saluda.svg" alt="">'
        f'<img src="{parte}" alt="saluda · {etiqueta}" class="encima"'
        f' style="{estilo}"></div></div><p class="aviso">Tamaño de la pose'
        " desconocido: la boca y las marcas pueden no estar alineadas.</p>"
        f"<figcaption>saluda · {etiqueta}</figcaption></figure></td>"
    )


# Full sheet of one pose without rotacion/escala_x, as the code before those
# fields wrote it.
HOJA_SIN_CAMPOS_NUEVOS = (
    '<!DOCTYPE html>\n<html lang="es"><head><meta charset="utf-8">'
    "<title>Hoja de Luna</title><style>"
    "body{font-family:sans-serif}"
    "table.hoja{border-collapse:separate;border-spacing:12px}"
    "th{font-weight:bold;text-align:center;vertical-align:top;min-width:6em;"
    "overflow-wrap:anywhere}"
    "th[scope=row]{text-align:left;position:sticky;left:0;z-index:1;"
    "background:#fff}"
    "thead th{position:sticky;top:0;z-index:1;background:#fff}"
    "thead td{position:sticky;top:0;left:0;z-index:2;background:#fff}"
    ".desplaza{overflow:auto;max-height:100vh}"
    ".aviso{margin:4px 0 0;color:#a00;font-size:small;overflow-wrap:anywhere}"
    ".celda{margin:0}"
    ".caja{box-sizing:content-box;position:relative;overflow:hidden;"
    "border:1px solid #666;background:conic-gradient(#ccc 25%,#fff 0 50%,"
    "#ccc 0 75%,#fff 0) 0 0/16px 16px}"
    ".lienzo{position:relative;display:inline-block}"
    ".caja .lienzo{position:absolute}"
    ".caja .lienzo.libre{position:static;display:block;height:100%}"
    ".lienzo img{display:block}"
    ".lienzo img.encima{position:absolute}"
    ".lienzo.libre img{max-width:100%;max-height:100%;object-fit:contain}"
    ".marca{position:absolute;width:0;height:0;pointer-events:none}"
    ".marca::before,.marca::after{content:'';position:absolute;"
    "background:#f0f;box-shadow:0 0 0 1px #fff}"
    ".borde-caja{position:absolute;box-sizing:border-box;"
    "outline:2px dashed #0a0;pointer-events:none}"
    ".marca::before{left:-10px;top:-1px;width:21px;height:3px}"
    ".marca::after{left:-1px;top:-10px;width:3px;height:21px}"
    "figcaption{overflow-wrap:anywhere}"
    ".caja{width:240px;height:240px}"
    "</style></head><body><h1>Luna</h1>"
    '<div class="desplaza"><table class="hoja"><thead><tr><td></td>'
    + "".join(f'<th scope="col">{b}</th>' for b in BOCAS)
    + '<th scope="col">ojos cerrados</th></tr></thead><tbody><tr>'
    '<th scope="row">saluda</th>'
    + "".join(
        _celda_fija(
            f"bocas/{b}.svg", b,
            "left:1px;top:2px;transform:translate(-50%,-50%) scale(1)",
        )
        for b in BOCAS
    )
    + _celda_fija("partes/ojos_cerrados.svg", "ojos cerrados", "left:3px;top:4px")
    + "</tr></tbody></table></div></body></html>\n"
)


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
                f" {texto}. Usa un número finito en personaje.json\n",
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
        with mock.patch("atta_video.hoja.json") as fake:
            fake.loads.side_effect = ValueError("roto")
            code, out, err = self.hoja()
        self.assert_clean_failure(code, out, err)
        self.assertEqual(
            err,
            "personaje.json no es JSON válido:"
            " corrige el archivo y vuelve a ejecutar\n",
        )

    def test_sheet_mode_follows_umask(self):
        previo = os.umask(0o022)
        try:
            self.hoja()
        finally:
            os.umask(previo)
        modo = os.stat(os.path.join(self.base, "hoja.html")).st_mode & 0o777
        self.assertEqual(modo, 0o644)

    def test_works_without_fchmod(self):
        """os.fchmod is Unix-only; the command must not depend on it."""
        guardado = getattr(os, "fchmod", None)
        if guardado is not None:
            del os.fchmod
        previo = os.umask(0o022)
        try:
            code, out, err = self.hoja()
        finally:
            os.umask(previo)
            if guardado is not None:
                os.fchmod = guardado
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("Traceback", out + err)
        modo = os.stat(os.path.join(self.base, "hoja.html")).st_mode & 0o777
        self.assertEqual(modo, 0o644)

    def escribir(self, rel, contenido):
        with open(os.path.join(self.base, rel), "wb") as f:
            f.write(contenido)

    def test_every_image_has_natural_size(self):
        data = datos([pose("saluda", "poses/saluda.png")])
        data["bocas"]["A"] = "bocas/A.svg"
        crear(self.base, data)
        self.escribir("poses/saluda.png", png(200, 300))
        for boca in BOCAS:
            self.escribir(
                f"bocas/{boca}.svg",
                b'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg"'
                b' stroke-width="9" width="40px" height="20">'
                b"<rect/></svg>",
            )
        self.escribir(
            "partes/ojos_cerrados.svg",
            b'<svg xmlns="http://www.w3.org/2000/svg" width="50%"'
            b' viewBox="0 0 64.5 32"></svg>',
        )
        code, out, err = self.hoja()
        self.assertEqual((code, err), (0, ""))
        html = leer(self.base)
        figuras = re.findall(r'<figure class="celda">(.*?)</figure>', html)
        self.assertEqual(len(figuras), 11)
        for figura in figuras[:10]:
            imgs = re.findall(r"<img [^>]*>", figura)
            self.assertEqual(len(imgs), 2, figura)
            self.assertIn('width="200" height="300"', imgs[0])
            self.assertIn('width="40" height="20"', imgs[1])
        ojos = re.findall(r"<img [^>]*>", figuras[10])
        self.assertIn('width="200" height="300"', ojos[0])
        self.assertIn('width="64.5" height="32"', ojos[1])

    def test_unknown_image_size_no_traceback(self):
        """Images whose size cannot be read are shown at their own size."""
        self.escribir("poses/saluda.svg", b"<svg><!-- sin tamano --></svg>")
        self.escribir("bocas/A.svg", b"\x89PNG roto")
        code, out, err = self.hoja()
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("width=", leer(self.base))

    def test_reread_changed_shape_is_error_not_traceback(self):
        for cambiado in ([], {}, {"nombre": "x", "poses": [{}]}):
            with mock.patch("atta_video.hoja.json") as fake:
                fake.loads.return_value = cambiado
                code, out, err = self.hoja()
            self.assert_clean_failure(code, out, err)
            self.assertEqual(
                err,
                "personaje.json cambió mientras se generaba la hoja:"
                " vuelve a ejecutar el comando\n",
            )

    def test_reread_invalid_json_message_matches_validar(self):
        with open(os.path.join(self.base, "personaje.json"), "rb") as f:
            texto = f.read().decode("utf-8")
        with mock.patch("atta_video.hoja.json") as fake:
            fake.loads.side_effect = json.JSONDecodeError(
                "Expecting value", texto, 0
            )
            code, out, err = self.hoja()
        self.assert_clean_failure(code, out, err)
        self.assertEqual(
            err,
            "personaje.json no es JSON válido:"
            " corrige el archivo y vuelve a ejecutar\n",
        )
        self.assertNotIn("Expecting", err)

    def test_long_caption_wraps_and_mouth_has_alt(self):
        self.hoja("--pose", "saluda")
        html = leer(self.base)
        self.assertIn("figcaption{overflow-wrap:anywhere}", html)
        self.assertIn('alt="saluda · A"', html)

    def _pose(self, **campos):
        data = datos([pose("saluda")])
        data["poses"][0].update(campos)
        crear(self.base, data)
        return data

    def test_sin_parpadeo_no_hay_celda_de_ojos_cerrados(self):
        self._pose(parpadea=False)
        code, out, err = self.hoja()
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("(10 celdas)\n"))
        self.assertEqual(captions(leer(self.base)), [f"saluda · {b}" for b in BOCAS])
        self.assertNotIn("ojos_cerrados.svg", leer(self.base))

    def test_con_reposo_agrega_celda_reposo(self):
        self._pose(reposo="bocas/quieta.svg", parpadea=False)
        touch(self.base, "bocas/quieta.svg")
        code, out, err = self.hoja()
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("(11 celdas)\n"))
        caps = captions(leer(self.base))
        self.assertEqual(len(caps), 11)
        self.assertEqual(caps[-1], "saluda · reposo")
        self.assertIn('src="bocas/quieta.svg"', leer(self.base))

    def test_reposo_y_parpadeo_12_celdas(self):
        self._pose(reposo="bocas/quieta.svg")
        touch(self.base, "bocas/quieta.svg")
        self.assertTrue(self.hoja()[1].endswith("(12 celdas)\n"))

    def test_boca_centrada_con_escala_y_tamano_conocido(self):
        self._pose(boca={"x": 100, "y": 200, "escala": 0.5})
        with open(os.path.join(self.base, "bocas/A.svg"), "wb") as f:
            f.write(png(40, 20))
        self.hoja()
        self.assertIn(
            'style="left:90.0px;top:195.0px" width="20.0" height="10.0"',
            leer(self.base),
        )

    def test_boca_centrada_sin_tamano_usa_translate_y_scale(self):
        self._pose(boca={"x": 100, "y": 200, "escala": 0.85})
        self.hoja()
        self.assertIn(
            "left:100px;top:200px;transform:translate(-50%,-50%) scale(0.85)",
            leer(self.base),
        )

    def test_ojos_cerrados_no_usan_escala(self):
        self._pose(boca={"x": 100, "y": 200, "escala": 0.5})
        self.hoja()
        self.assertIn('style="left:3px;top:4px"', leer(self.base))

    def test_boca_con_rotacion_y_escala_x_en_todas_las_celdas(self):
        self._pose(
            boca={"x": 100, "y": 200, "rotacion": -8, "escala_x": 0.9},
            reposo="bocas/quieta.svg", parpadea=False,
        )
        touch(self.base, "bocas/quieta.svg")
        with open(os.path.join(self.base, "bocas/A.svg"), "wb") as f:
            f.write(png(40, 20))
        self.hoja()
        html = leer(self.base)
        estilo = (
            "left:80.0px;top:190.0px;transform:rotate(-8deg) scale(0.9, 1);"
            "transform-origin:center"
        )
        self.assertIn(f'style="{estilo}" width="40" height="20"', html)
        # every mouth cell, the reposo column included, is turned
        self.assertEqual(html.count("rotate(-8deg) scale(0.9, 1)"), 11)

    def test_boca_con_rotacion_sin_tamano_conocido(self):
        self._pose(boca={"x": 100, "y": 200, "rotacion": -8, "escala_x": 0.9})
        self.hoja()
        self.assertIn(
            "left:100px;top:200px;transform:translate(-50%,-50%)"
            " rotate(-8deg) scale(0.9, 1)",
            leer(self.base),
        )

    def test_boca_con_escala_y_rotacion_combina_ambas(self):
        self._pose(boca={"x": 100, "y": 200, "escala": 0.5, "rotacion": 10})
        self.hoja()
        self.assertIn(
            "left:100px;top:200px;transform:translate(-50%,-50%)"
            " rotate(10deg) scale(0.5)",
            leer(self.base),
        )

    def test_ojos_cerrados_giran_con_la_rotacion_de_los_ojos(self):
        self._pose(ojos={"x": 3, "y": 4, "rotacion": -8})
        self.hoja()
        self.assertIn(
            "left:3px;top:4px;transform:translate(-50%,-50%) rotate(-8deg)",
            leer(self.base),
        )

    def test_sin_campos_nuevos_la_hoja_no_cambia(self):
        # HOJA_SIN_CAMPOS_NUEVOS was generated once with the code before
        # rotacion/escala_x existed.
        self._pose()
        path = os.path.join(self.base, "hoja.html")
        self.assertEqual(self.hoja(), (0, f"Hoja escrita: {path} (11 celdas)\n", ""))
        self.assertEqual(leer(self.base), HOJA_SIN_CAMPOS_NUEVOS)

    def test_escala_por_escala_x_en_el_limite_no_escribe_inf(self):
        self._pose(boca={"x": 100, "y": 200, "escala": 1.7, "escala_x": 1e308})
        self.assertEqual(self.hoja()[0], 0)
        html = leer(self.base)
        self.assertIn("scale(1.7e+308, 1.7)", html)
        self.assertNotIn("inf", html)
        self.assertNotIn("nan", html)

    def test_escala_por_escala_x_que_desborda_falla_sin_traceback(self):
        self._pose(boca={"x": 100, "y": 200, "escala": 1.8, "escala_x": 1e308})
        code, out, err = self.hoja()
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err.splitlines(), [
            "La escala_x de la boca de la pose saluda debe ser un número"
            " mayor que 0"
        ])
        self.assertFalse(os.path.exists(os.path.join(self.base, "hoja.html")))

    def test_forma_valida_rechaza_escala_por_escala_x_que_desborda(self):
        from atta_video.hoja import _forma_valida
        data = self._pose(boca={"x": 1, "y": 2, "escala": 1.7, "escala_x": 1e308})
        self.assertTrue(_forma_valida(data))
        for escala, escala_x in ((1.8, 1e308), (2, 10 ** 308), (1e308, 2)):
            with self.subTest(escala=escala, escala_x=escala_x):
                d = copy.deepcopy(data)
                d["poses"][0]["boca"].update(escala=escala, escala_x=escala_x)
                self.assertFalse(_forma_valida(d))

    def test_escala_x_entera_enorme_falla_sin_traceback(self):
        self._pose(boca={"x": 100, "y": 200, "escala_x": 10 ** 400})
        code, out, err = self.hoja()
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err.splitlines(), [
            "La escala_x de la boca de la pose saluda debe ser un número"
            " mayor que 0"
        ])
        self.assertFalse(os.path.exists(os.path.join(self.base, "hoja.html")))

    def test_forma_valida_rechaza_rotacion_y_escala_x(self):
        from atta_video.hoja import _forma_valida
        data = self._pose()
        casos = (
            ("boca", "rotacion", (46, -45.0001, "8", True, None,
                                  float("nan"), float("inf"), 10 ** 5000)),
            ("boca", "escala_x", (0, -1, "0.9", True, None, float("nan"),
                                  float("inf"), -(10 ** 5000), 10 ** 5000,
                                  10 ** 309)),
            ("ojos", "rotacion", (46, -45.0001, "8", True, None,
                                  float("nan"), float("inf"), 10 ** 5000)),
        )
        for parte, campo, malos in casos:
            for i, malo in enumerate(malos):
                with self.subTest(parte=parte, campo=campo, i=i):
                    d = copy.deepcopy(data)
                    d["poses"][0][parte][campo] = malo
                    self.assertFalse(_forma_valida(d))
        for rot in (-45, 45, 0, -8.5):
            d = copy.deepcopy(data)
            d["poses"][0]["boca"].update(rotacion=rot, escala_x=0.9)
            d["poses"][0]["ojos"]["rotacion"] = rot
            self.assertTrue(_forma_valida(d))

    def test_forma_valida_rechaza_campos_nuevos_mal_tipados(self):
        from atta_video.hoja import _forma_valida
        data = self._pose()
        self.assertTrue(_forma_valida(data))
        for campo, malo in (("parpadea", "no"), ("reposo", 5)):
            d = json.loads(json.dumps(data))
            d["poses"][0][campo] = malo
            self.assertFalse(_forma_valida(d))
        d = json.loads(json.dumps(data))
        d["poses"][0]["boca"]["escala"] = "x"
        self.assertFalse(_forma_valida(d))


def cabeceras_col(html):
    return re.findall(r'<th scope="col">(.*?)</th>', html)


def cabeceras_fila(html):
    return re.findall(r'<th scope="row">(.*?)</th>', html)


def celdas_html(html):
    return re.findall(r'<figure class="celda">.*?</figure>', html)


class CuadriculaTest(unittest.TestCase):
    # Reuse HojaTest's fixtures without inheriting (and re-running) its tests.
    setUp = HojaTest.setUp
    hoja = HojaTest.hoja
    escribir = HojaTest.escribir
    _pose = HojaTest._pose

    def test_cuadricula_una_fila_por_pose_y_columnas_de_bocas(self):
        self.hoja()
        html = leer(self.base)
        self.assertEqual(html.count("<tr><th scope=\"row\">"), 2)
        self.assertEqual(cabeceras_col(html), BOCAS + ["ojos cerrados"])
        self.assertEqual(cabeceras_fila(html), ["saluda", "camina"])
        self.assertEqual(len(cabeceras_col(html)), 11)
        self.assertNotIn("<figcaption>ojos cerrados", html)

    def test_encabezados_escapados(self):
        data = datos([pose("<b>x</b>&", "poses/a.svg")])
        crear(self.base, data)
        self.hoja()
        html = leer(self.base)
        self.assertEqual(cabeceras_fila(html), ["&lt;b&gt;x&lt;/b&gt;&amp;"])
        self.assertNotIn("<b>x</b>", html)

    def test_celda_vacia_si_no_parpadea(self):
        self._pose(parpadea=False)
        code, out, err = self.hoja()
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("(10 celdas)\n"))
        html = leer(self.base)
        celdas = celdas_html(html)
        self.assertEqual(len(celdas), 11)
        vacia = celdas[-1]
        self.assertNotIn("<figcaption>", vacia)
        self.assertNotIn("<img", vacia)
        self.assertIn('class="caja"', vacia)
        self.assertEqual(cabeceras_col(html)[-1], "ojos cerrados")

    def test_columna_reposo_solo_si_hay_reposo(self):
        self._pose()
        self.hoja()
        self.assertNotIn("reposo", cabeceras_col(leer(self.base)))
        data = datos([pose("saluda"), pose("camina")])
        data["poses"][0]["reposo"] = "bocas/quieta.svg"
        crear(self.base, data)
        touch(self.base, "bocas/quieta.svg")
        code, out, err = self.hoja()
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("(23 celdas)\n"), out)
        html = leer(self.base)
        self.assertEqual(cabeceras_col(html)[-1], "reposo")
        celdas = celdas_html(html)
        self.assertEqual(len(celdas), 24)
        self.assertEqual(captions(html)[10], "saluda · ojos cerrados")
        self.assertEqual(captions(html)[11], "saluda · reposo")
        ultima = celdas[-1]
        self.assertNotIn("<figcaption>", ultima)
        self.assertNotIn("<img", ultima)

    def test_celdas_240px_y_mismo_tamano(self):
        self.hoja()
        html = leer(self.base)
        self.assertEqual(ALTO, 240)
        self.assertIn("height:240px", html)
        anchos = set(re.findall(r"\.caja\{width:([\d.]+)px", html))
        self.assertEqual(len(anchos), 1)
        for celda in celdas_html(html):
            self.assertIn('class="caja"', celda)

    def test_escala_mantiene_proporcion(self):
        data = datos([pose("a", "poses/a.png"), pose("b", "poses/b.png")])
        crear(self.base, data)
        self.escribir("poses/a.png", png(200, 300))
        self.escribir("poses/b.png", png(600, 300))
        self.hoja()
        html = leer(self.base)
        self.assertEqual(html.count("transform:scale(0.8)"), 22)
        self.assertIn("width:480", html)
        self.assertIn('width="200" height="300"', html)
        self.assertIn('width="600" height="300"', html)

    def _anchos(self, *tamanos):
        poses = [pose(f"p{i}", f"poses/p{i}.png") for i in range(len(tamanos))]
        crear(self.base, datos(poses))
        for i, (ancho, alto) in enumerate(tamanos):
            self.escribir(f"poses/p{i}.png", png(ancho, alto))
        code, out, err = self.hoja()
        self.assertEqual((code, err), (0, ""))
        html = leer(self.base)
        return html, re.findall(r"\.caja\{width:([\d.]+)px", html)

    def test_ancho_de_caja_en_el_limite_4_a_1(self):
        html, anchos = self._anchos((1200, 300))
        self.assertEqual(anchos, ["960"])
        self.assertEqual(
            html.count("left:0.0px;top:0;transform:scale(0.8);"), 11
        )
        self.assertNotIn('class="aviso"', html)

    def test_ancho_de_caja_acotado_por_encima_del_limite(self):
        html, anchos = self._anchos((3000, 300), (200, 300))
        self.assertEqual(anchos, ["960"])
        # Too wide: fits the 960 px box, centered vertically, same factor
        # for the whole canvas so the mouth stays in place.
        self.assertEqual(
            html.count("left:0.0px;top:72.0px;transform:scale(0.32);"), 11
        )
        # A normal pose keeps 240 px of height, centered horizontally.
        self.assertEqual(
            html.count("left:400.0px;top:0;transform:scale(0.8);"), 11
        )
        self.assertNotIn('class="aviso"', html)

    def test_proporcion_extrema_no_agranda_la_tabla(self):
        html, anchos = self._anchos((1000000, 1))
        self.assertEqual(anchos, ["960"])
        self.assertEqual(
            html.count("left:0.0px;top:119.99952px;transform:scale(0.00096);"),
            11,
        )
        self.assertNotIn("240000000", html)

    def test_tamano_ilegible_mantiene_caja_sin_traceback(self):
        self.escribir("poses/saluda.svg", b"<svg><!-- sin tamano --></svg>")
        code, out, err = self.hoja("--pose", "saluda")
        self.assertEqual((code, err), (0, ""))
        html = leer(self.base)
        self.assertIn("height:240px", html)
        self.assertNotIn("transform:scale", html)
        self.assertIn("object-fit:contain", html)

    def test_fondo_de_cuadros_y_borde_en_css(self):
        self.hoja()
        html = leer(self.base)
        css = re.search(r"<style>(.*?)</style>", html).group(1)
        regla = re.search(r"\.caja\{([^}]*)\}", css).group(1)
        self.assertIn("border:1px solid", regla)
        self.assertIn("conic-gradient", regla)

    def test_marcas_dos_por_celda_en_boca_y_ojos(self):
        self._pose(boca={"x": 7, "y": 8}, ojos={"x": 9, "y": 10},
                   parpadea=False)
        code, out, err = self.hoja("--marcas")
        self.assertEqual((code, err), (0, ""))
        html = leer(self.base)
        self.assertEqual(html.count('class="marca boca"'), 10)
        self.assertEqual(html.count('class="marca ojos"'), 10)
        self.assertIn(
            '<span class="marca boca" style="left:7px;top:8px"></span>', html
        )
        self.assertIn(
            '<span class="marca ojos" style="left:9px;top:10px"></span>', html
        )
        for celda in celdas_html(html):
            self.assertEqual(celda.count('class="marca'), 2 if "<img" in celda else 0)
        self.assertIn("pointer-events:none", html)

    def test_con_pose_solo_marcas_de_esa_pose(self):
        self.hoja("--pose", "saluda", "--marcas")
        self.assertEqual(leer(self.base).count('class="marca boca"'), 11)

    def test_sin_marcas_no_hay_cruces(self):
        self.hoja()
        self.assertNotIn('class="marca', leer(self.base))

    def test_marcas_dibujan_borde_de_caja_solo_con_caja(self):
        caja = {"x": 3, "y": 4, "ancho": 50, "alto": 60}
        self._pose(caja=caja, parpadea=False)
        self.hoja("--marcas")
        html = leer(self.base)
        self.assertEqual(html.count('class="borde-caja"'), 10)
        self.assertIn(
            '<span class="borde-caja"'
            ' style="left:3px;top:4px;width:50px;height:60px"></span>', html)
        self.assertRegex(html, r"\.borde-caja\{[^}]*pointer-events:none")
        for celda in celdas_html(html):
            self.assertEqual(
                celda.count('class="borde-caja"'), 1 if "<img" in celda else 0)

    def test_borde_de_caja_no_aparece_sin_marcas_ni_sin_caja(self):
        self._pose(caja={"x": 3, "y": 4, "ancho": 50, "alto": 60})
        self.hoja()
        self.assertNotIn('class="borde-caja"', leer(self.base))
        self._pose()
        self.hoja("--marcas")
        self.assertNotIn('class="borde-caja"', leer(self.base))

    def test_forma_valida_rechaza_caja_mal_formada(self):
        from atta_video import hoja as modulo
        data = datos([pose("saluda")])
        data["bocas"] = {b: f"bocas/{b}.svg" for b in BOCAS}
        data["poses"][0]["caja"] = {"x": -1, "y": 0, "ancho": 1, "alto": 1}
        self.assertFalse(modulo._forma_valida(data))
        data["poses"][0]["caja"] = {"x": 0, "y": 0, "ancho": 1, "alto": 1}
        self.assertTrue(modulo._forma_valida(data))

    def test_marcas_enteros_enormes_y_pose_ajena_no_finita(self):
        data = datos()
        data["poses"][0]["boca"]["x"] = 10 ** 400
        crear(self.base, data)
        code, out, err = self.hoja("--marcas")
        self.assertEqual((code, err), (0, ""))
        # Known limit (spec): the value is written as is; this only proves
        # there is no traceback, not where a browser draws the mark.
        self.assertIn(f"left:{10 ** 400}px", leer(self.base))
        data = datos()
        data["poses"][1]["ojos"]["y"] = float("inf")
        crear(self.base, data)
        code, out, err = self.hoja("--pose", "saluda", "--marcas")
        self.assertEqual((code, err), (0, ""))

    def test_marcas_con_valor_extra_es_error_en_espanol(self):
        code, out, err = self.hoja("--marcas", "x")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("argumentos no reconocidos", err)
        self.assertNotIn("usage:", err)
        self.assertFalse(os.path.exists(os.path.join(self.base, "hoja.html")))

    def test_etiquetas_sin_recorte_en_css(self):
        self.hoja()
        css = re.search(r"<style>(.*?)</style>", leer(self.base)).group(1)
        for regla in re.findall(r"([^{}]+)\{([^}]*)\}", css):
            selector, cuerpo = regla
            if "figcaption" in selector or selector.strip().startswith("th"):
                for malo in ("overflow:hidden", "text-overflow", "nowrap",
                             "height:"):
                    self.assertNotIn(malo, cuerpo, selector)
        self.assertIn("figcaption{overflow-wrap:anywhere}", css)
        self.assertIn("min-width", css)

    def test_tamano_ilegible_avisa_en_la_celda_fuera_de_la_caja(self):
        data = datos([pose("a", "poses/a.png"), pose("b")])
        crear(self.base, data)
        self.escribir("poses/a.png", png(200, 300))
        code, out, err = self.hoja("--marcas")
        self.assertEqual((code, err), (0, ""))
        celdas = celdas_html(leer(self.base))
        self.assertEqual(len(celdas), 22)
        aviso = (
            '<p class="aviso">Tamaño de la pose desconocido:'
            " la boca y las marcas pueden no estar alineadas.</p>"
        )
        for celda in celdas[:11]:
            self.assertNotIn('class="aviso"', celda)
        for celda in celdas[11:]:
            self.assertEqual(celda.count(aviso), 1, celda)
            # Outside the clipping box, right before the caption.
            self.assertIn(f"</div></div>{aviso}<figcaption>", celda)

    def test_tamano_ilegible_celda_vacia_sin_aviso(self):
        self._pose(parpadea=False)
        self.hoja()
        vacia = celdas_html(leer(self.base))[-1]
        self.assertNotIn('class="aviso"', vacia)

    def test_aviso_sin_recorte_en_css(self):
        self.hoja()
        css = re.search(r"<style>(.*?)</style>", leer(self.base)).group(1)
        regla = re.search(r"\.aviso\{([^}]*)\}", css).group(1)
        self.assertIn("overflow-wrap:anywhere", regla)
        for malo in ("overflow:hidden", "text-overflow", "nowrap", "height:"):
            self.assertNotIn(malo, regla)

    def test_tabla_dentro_de_contenedor_con_desplazamiento(self):
        self.hoja()
        html = leer(self.base)
        self.assertIn('<div class="desplaza"><table class="hoja">', html)
        self.assertIn("</table></div>", html)
        css = re.search(r"<style>(.*?)</style>", html).group(1)
        # Scrolls both ways inside the window, so both header kinds can stick.
        desplaza = re.search(r"\.desplaza\{([^}]*)\}", css).group(1)
        self.assertIn("overflow:auto", desplaza)
        self.assertIn("max-height:", desplaza)
        fila = re.search(r"th\[scope=row\]\{([^}]*)\}", css).group(1)
        self.assertIn("position:sticky", fila)
        self.assertIn("left:0", fila)
        self.assertIn("background:", fila)
        columna = re.search(r"thead th\{([^}]*)\}", css).group(1)
        self.assertIn("position:sticky", columna)
        self.assertIn("top:0", columna)
        self.assertIn("background:", columna)
        esquina = re.search(r"thead td\{([^}]*)\}", css).group(1)
        for regla in ("position:sticky", "top:0", "left:0", "background:"):
            self.assertIn(regla, esquina)

    def test_esquina_sin_encabezado_vacio(self):
        self.hoja()
        html = leer(self.base)
        self.assertNotIn("<th></th>", html)
        self.assertIn('<thead><tr><td></td><th scope="col">r</th>', html)

    def test_ayuda_incluye_marcas(self):
        for cols in (40, 80):
            code, out, err = run(["personaje", "hoja", "--help"], cols)
            self.assertIn("--marcas", out)
            self.assertNotIn("combinaciones", out)
            for line in out.splitlines():
                self.assertLessEqual(len(line), cols)
            for ingles in ("usage:", "options:", "error:"):
                self.assertNotIn(ingles, out)


ALTO = 240


if __name__ == "__main__":
    unittest.main()


class HojaPorPoseTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = self._tmp.name
        data = datos()
        data["poses"][1]["bocas"] = {"A": "bocas/perfil/A.svg"}
        data["poses"][1]["ojos_cerrados"] = "ojos/perfil.svg"
        crear(self.base, data)
        touch(self.base, "bocas/perfil/A.svg")
        touch(self.base, "ojos/perfil.svg")

    def celdas(self):
        html = leer(self.base)
        figuras = re.findall(r'<figure class="celda">(.*?)</figure>', html)
        return {
            re.search(r"<figcaption>(.*?)</figcaption>", f).group(1): f
            for f in figuras
            if "<figcaption>" in f
        }

    def test_cada_pose_usa_su_boca_y_sus_ojos(self):
        code, out, err = run(["personaje", "hoja", self.base])
        self.assertEqual((code, err), (0, ""))
        c = self.celdas()
        self.assertIn('src="bocas/perfil/A.svg"', c["camina · A"])
        self.assertIn('src="bocas/A.svg"', c["saluda · A"])
        self.assertIn('src="bocas/E.svg"', c["camina · E"])
        self.assertIn('src="ojos/perfil.svg"', c["camina · ojos cerrados"])
        self.assertIn(
            'src="partes/ojos_cerrados.svg"', c["saluda · ojos cerrados"]
        )

    def test_sin_parpadeo_la_celda_de_ojos_sigue_vacia(self):
        with open(os.path.join(self.base, "personaje.json"), encoding="utf-8") as f:
            data = json.load(f)
        data["poses"][1]["parpadea"] = False
        with open(os.path.join(self.base, "personaje.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)
        run(["personaje", "hoja", self.base])
        self.assertNotIn("camina · ojos cerrados", self.celdas())

    def test_forma_cambiada_en_los_campos_nuevos(self):
        from atta_video.hoja import _forma_valida

        with open(os.path.join(self.base, "personaje.json"), encoding="utf-8") as f:
            data = json.load(f)
        self.assertTrue(_forma_valida(data))
        for campo, valor in (("bocas", "x"), ("bocas", {"A": 3}),
                             ("ojos_cerrados", 3), ("ojos_cerrados", "")):
            with self.subTest(campo=campo, valor=valor):
                malo = json.loads(json.dumps(data))
                malo["poses"][1][campo] = valor
                self.assertFalse(_forma_valida(malo))
