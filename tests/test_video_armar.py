import contextlib
import io
import json
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from decimal import Decimal
from unittest import mock

from atta_video import video_armar
from atta_video.cli import main
from tests.test_cli import ENGLISH_ARGPARSE

CLAVES = ["r", "A", "E", "I", "O", "U", "mbp", "FV", "L", "S", "silencio"]


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def escribir(ruta, texto="x"):
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(texto)


def escribir_bytes(ruta, datos):
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    with open(ruta, "wb") as f:
        f.write(datos)


def png(ancho, alto):
    """A PNG header (signature + IHDR) with the given size."""
    return (
        b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR"
        + struct.pack(">II", ancho, alto) + b"\x08\x02\x00\x00\x00"
        + b"\x00\x00\x00\x00"
    )


PALABRAS = [
    {"palabra": "Hola", "inicio": 0.1, "fin": 0.6},
    {"palabra": "mundo", "inicio": 0.7, "fin": 2.4},
]


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._old = os.getcwd()
        os.chdir(self._tmp.name)
        self.addCleanup(os.chdir, self._old)
        pj = {
            "nombre": "Luna",
            "poses": [
                {"nombre": "frente", "archivo": "poses/frente.svg",
                 "boca": {"x": 10, "y": 20}, "ojos": {"x": 30, "y": 40}},
                {"nombre": "lado", "archivo": "poses/lado.svg",
                 "boca": {"x": 1, "y": 2}, "ojos": {"x": 3, "y": 4}},
            ],
            "bocas": {k: f"bocas/{k}.svg" for k in CLAVES},
            "ojos_cerrados": "ojos/cerrados.svg",
        }
        self.pj = pj
        self.guardar_personaje()
        escribir("personajes/luna/poses/frente.svg")
        escribir("personajes/luna/ojos/cerrados.svg")
        for k in CLAVES:
            escribir(f"personajes/luna/bocas/{k}.svg")
        self.carpeta = "videos/demo"
        escribir("videos/demo/config.json", json.dumps(self.base_config()))

    # The layout tests read the static output: they run with the movement off.
    # `Movimiento` turns it back on.
    MOVIMIENTO = False

    def base_config(self):
        base = {"personaje": "luna"}
        if not self.MOVIMIENTO:
            base["movimiento"] = False
        return base

    def guardar_personaje(self):
        escribir("personajes/luna/personaje.json", json.dumps(self.pj))

    def config(self, **extra):
        escribir("videos/demo/config.json",
                 json.dumps({**self.base_config(), **extra}))

    def escena(self, n, palabras=PALABRAS, bocas=True, mp3=True):
        escribir(f"videos/demo/voz/escena-{n}.json",
                 json.dumps({"texto": "x", "motor": "local", "palabras": palabras}))
        if bocas:
            escribir(f"videos/demo/voz/escena-{n}.bocas.json",
                     json.dumps({"bocas": [[0.0, "silencio"], [0.1, "A"],
                                           [0.5, "silencio"], [0.7, "U"],
                                           [1.2, "silencio"]]}))
        if mp3:
            escribir(f"videos/demo/voz/escena-{n}.mp3")

    def html(self):
        with open("videos/demo/index.html", encoding="utf-8") as f:
            return f.read()

    def armar(self):
        return run(["video", "armar", self.carpeta])

    def assertFalla(self, texto=None):
        code, out, err = self.armar()
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertNotIn("Traceback", err)
        if texto:
            self.assertIn(texto, err)
        self.assertFalse(os.path.exists("videos/demo/index.html"))
        return err


class Orden(Base):
    def test_sin_bocas_mensaje_exacto(self):
        self.escena(1, bocas=False)
        code, out, err = self.armar()
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertEqual(
            err,
            "Falta la sincronía labial. Ejecuta: atta-video video bocas"
            " videos/demo\n",
        )
        self.assertFalse(os.path.exists("videos/demo/index.html"))

    def test_sin_bocas_en_la_segunda_escena_y_barra_final(self):
        self.escena(1)
        self.escena(2, bocas=False)
        code, out, err = run(["video", "armar", "videos/demo/"])
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "Falta la sincronía labial. Ejecuta: atta-video video bocas"
            " videos/demo\n",
        )

    def test_carpeta_inexistente_y_nul(self):
        for ruta in ("videos/nada", "videos/\0x"):
            code, out, err = run(["video", "armar", ruta])
            self.assertEqual(code, 1)
            self.assertIn("No existe la carpeta de video", err)
            self.assertIn("atta-video video nuevo <nombre> --personaje", err)
            self.assertNotIn("Traceback", err)

    def test_config_ausente_o_invalida(self):
        os.remove("videos/demo/config.json")
        self.assertFalla("Falta config.json")
        escribir("videos/demo/config.json", "{")
        self.assertFalla("config.json")

    def test_sin_voz(self):
        self.assertFalla("Falta la voz. Ejecuta: atta-video video voz videos/demo")

    def test_falta_mp3(self):
        self.escena(1, mp3=False)
        err = self.assertFalla("atta-video video voz videos/demo")
        self.assertIn("escena-1.mp3", err)

    def test_personaje_json_invalido(self):
        self.escena(1)
        escribir("personajes/luna/personaje.json", "{")
        self.assertFalla("personaje.json")

    def test_personaje_sin_ojos_cerrados(self):
        self.escena(1)
        del self.pj["ojos_cerrados"]
        self.guardar_personaje()
        self.assertFalla("ojos cerrados")

    def test_personaje_sin_poses(self):
        self.escena(1)
        self.pj["poses"] = []
        self.guardar_personaje()
        self.assertFalla("pose")

    def test_imagen_inexistente(self):
        self.escena(1)
        os.remove("personajes/luna/poses/frente.svg")
        self.assertFalla("frente.svg")

    def test_error_de_personaje_sin_texto_crudo_y_con_siguiente_paso(self):
        self.escena(1)
        del self.pj["ojos_cerrados"]
        self.guardar_personaje()
        err = self.assertFalla("personajes/luna/personaje.json")
        self.assertIn("atta-video personaje validar personajes/luna", err)
        self.assertNotIn("Falta la imagen de ojos cerrados", err)

    def test_imagen_fuera_de_la_carpeta_del_personaje(self):
        self.escena(1)
        escribir("personajes/otro/x.svg")
        escribir("personajes/luna/poses/x.svg")
        for ruta in ("../otro/x.svg", "poses/../../otro/x.svg", "poses/..",
                     "poses/../poses/x.svg"):
            with self.subTest(ruta=ruta):
                self.pj["poses"][0]["archivo"] = ruta
                self.guardar_personaje()
                err = self.assertFalla("personaje.json")
                self.assertIn("no se encuentra la imagen".lower(), err.lower())

    def test_imagen_enlazada_fuera_del_personaje(self):
        self.escena(1)
        escribir("secreto/clave.txt", "no copiar")
        os.remove("personajes/luna/poses/frente.svg")
        os.symlink(os.path.abspath("secreto/clave.txt"),
                   "personajes/luna/poses/frente.svg")
        err = self.assertFalla("frente.svg")
        self.assertIn("personajes/luna/personaje.json", err)
        self.assertFalse(os.path.exists("videos/demo/personaje"))

    def test_acento_invalido_se_reporta_antes_que_la_voz(self):
        self.config(color_acento="red")
        err = self.assertFalla("color_acento")
        self.assertNotIn("Falta la voz", err)

    def test_no_toca_index_existente_si_falla(self):
        escribir("videos/demo/index.html", "viejo")
        self.escena(1, bocas=False)
        self.armar()
        self.assertEqual(self.html(), "viejo")


class Feliz(Base):
    def setUp(self):
        super().setUp()
        self.escena(1)
        self.escena(2, palabras=[{"palabra": "adiós", "inicio": 0.2, "fin": 0.9}])

    def test_genera_y_copia_las_imagenes_dentro_del_video(self):
        code, out, err = self.armar()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "Video armado en videos/demo/index.html\n")
        html = self.html()
        self.assertNotIn("../", html)
        srcs = re.findall(r'<img[^>]* src="([^"]*)"', html)
        self.assertTrue(srcs)
        for s in srcs:
            self.assertTrue(s.startswith("personaje/"), s)
            copia = os.path.join("videos/demo", s)
            self.assertTrue(os.path.isfile(copia), s)
            origen = os.path.join("personajes/luna", s[len("personaje/"):])
            with open(copia, "rb") as a, open(origen, "rb") as b:
                self.assertEqual(a.read(), b.read(), s)
        for ruta in ("poses/frente.svg", "bocas/A.svg", "bocas/U.svg",
                     "ojos/cerrados.svg"):
            self.assertIn(f'src="personaje/{ruta}"', html)
        self.assertNotIn("poses/lado.svg", html)
        self.assertNotIn("ClonAI", html)
        # Only the images the video uses are copied.
        self.assertFalse(os.path.exists("videos/demo/personaje/bocas/E.svg"))
        self.assertFalse(os.path.exists("videos/demo/personaje/personaje.json"))
        self.assertEqual(
            [n for n in os.listdir("videos/demo") if n.startswith(".")], [])

    def test_rearmar_reemplaza_la_copia_anterior(self):
        escribir("videos/demo/personaje/viejo.svg")
        self.armar()
        escribir("personajes/luna/bocas/A.svg", "nueva")
        code, _, _ = self.armar()
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists("videos/demo/personaje/viejo.svg"))
        with open("videos/demo/personaje/bocas/A.svg", encoding="utf-8") as f:
            self.assertEqual(f.read(), "nueva")
        self.assertEqual(
            [n for n in os.listdir("videos/demo") if n.startswith(".")], [])

    def test_copia_fallida_conserva_index_y_copia_anteriores(self):
        escribir("videos/demo/index.html", "viejo")
        escribir("videos/demo/personaje/viejo.svg", "v")
        with mock.patch("shutil.copyfile",
                        side_effect=PermissionError(13, "Permission denied")):
            code, out, err = self.armar()
        self.assertEqual((code, out), (1, ""))
        self.assertIn("videos/demo/personaje", err)
        self.assertIn("Permission denied", err)
        self.assertIn("revisa los permisos", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(self.html(), "viejo")
        self.assertEqual(os.listdir("videos/demo/personaje"), ["viejo.svg"])
        self.assertEqual(sorted(os.listdir("videos/demo")),
                         ["config.json", "index.html", "personaje", "voz"])

    def test_escritura_fallida_restaura_la_copia_anterior(self):
        escribir("videos/demo/index.html", "viejo")
        escribir("videos/demo/personaje/viejo.svg", "v")
        with mock.patch("os.replace",
                        side_effect=PermissionError(13, "Permission denied")):
            code, _, err = self.armar()
        self.assertEqual(code, 1)
        self.assertIn("index.html", err)
        self.assertEqual(self.html(), "viejo")
        self.assertEqual(os.listdir("videos/demo/personaje"), ["viejo.svg"])
        self.assertEqual(sorted(os.listdir("videos/demo")),
                         ["config.json", "index.html", "personaje", "voz"])

    def test_copia_anterior_que_es_un_enlace(self):
        escribir("fuera/conservar.svg", "c")
        os.symlink(os.path.abspath("fuera"), "videos/demo/personaje")
        code, _, _ = self.armar()
        self.assertEqual(code, 0)
        self.assertFalse(os.path.islink("videos/demo/personaje"))
        self.assertTrue(os.path.isfile("videos/demo/personaje/poses/frente.svg"))
        self.assertEqual(os.listdir("fuera"), ["conservar.svg"])

    def test_contrato_de_hyperframes(self):
        # `hyperframes check` fails on a root without a timeline registration
        # or `data-no-timeline`, and on a timed element without an id.
        escribir("videos/demo/musica.mp3")
        self.armar()
        html = self.html()
        raiz = re.search(r'<div id="root"[^>]*>', html).group(0)
        self.assertRegex(raiz, r"\sdata-no-timeline[\s>]")
        cronometrados = re.findall(r"<(?:img|div|audio)\b[^>]*data-start=[^>]*>", html)
        cronometrados = [t for t in cronometrados if 'id="root"' not in t]
        self.assertTrue(cronometrados)
        ids = []
        for etiqueta in cronometrados:
            m = re.search(r'\sid="([A-Za-z][\w-]*)"', etiqueta)
            self.assertIsNotNone(m, etiqueta)
            ids.append(m.group(1))
        self.assertEqual(len(ids), len(set(ids)))

    def test_composicion_vertical_1080x1920(self):
        code, _, _ = self.armar()
        self.assertEqual(code, 0)
        html = self.html()
        raiz = re.search(r'<div id="root"[^>]*>', html).group(0)
        self.assertIn('data-width="1080"', raiz)
        self.assertIn('data-height="1920"', raiz)
        self.assertRegex(html, r"#root \{[^}]*width: 1080px; height: 1920px;")

    def test_subtitulo_cabe_en_el_cuadro_vertical(self):
        self.armar()
        estilo = re.search(r"\.subtitulo \{[^}]*\}", self.html()).group(0)
        tamano = int(re.search(r"font: 700 (\d+)px", estilo).group(1))
        lado = int(re.search(r"padding: 0 (\d+)px", estilo).group(1))
        inferior = int(re.search(r"bottom: (\d+)px", estilo).group(1))
        # in a 1080 px wide frame keep side margins and a bottom safe zone
        self.assertLessEqual(tamano, 88)
        self.assertGreaterEqual(lado, 60)
        self.assertGreaterEqual(inferior, 160)

    def estilos(self, clase):
        return re.findall(
            rf'class="clip {clase}"[^>]* style="([^"]*)"', self.html()
        )

    def test_anclas_siguen_a_la_pose_escalada_en_el_cuadro_vertical(self):
        # A 540x960 PNG pose is drawn at 2x by object-fit: contain in the
        # 1080x1920 frame, so its anchors and mouth/eye images double too.
        png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
            + (540).to_bytes(4, "big") + (960).to_bytes(4, "big")
            + b"\x08\x06\x00\x00\x00"
        )
        with open("personajes/luna/poses/frente.png", "wb") as f:
            f.write(png)
        self.pj["poses"][0].update(
            archivo="poses/frente.png",
            boca={"x": 100, "y": 200, "escala": 0.5},
            ojos={"x": 300, "y": 400},
        )
        self.guardar_personaje()
        code, _, err = self.armar()
        self.assertEqual((code, err), (0, ""))
        bocas, ojos = self.estilos("boca"), self.estilos("ojos")
        self.assertTrue(bocas and ojos)
        for estilo in bocas:
            self.assertEqual(
                estilo,
                "left:200.000px;top:400.000px;"
                "transform:translate(-50%,-50%) scale(1.000)",
            )
        for estilo in ojos:
            self.assertEqual(
                estilo,
                "left:600.000px;top:800.000px;"
                "transform:translate(-50%,-50%) scale(2.000)",
            )

    def _pose_vertical_con(self, **campos):
        png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
            + (540).to_bytes(4, "big") + (960).to_bytes(4, "big")
            + b"\x08\x06\x00\x00\x00"
        )
        with open("personajes/luna/poses/frente.png", "wb") as f:
            f.write(png)
        self.pj["poses"][0].update(archivo="poses/frente.png", **campos)
        self.guardar_personaje()
        code, _, err = self.armar()
        self.assertEqual((code, err), (0, ""))

    def test_boca_gira_y_estrecha_antes_de_girar(self):
        self._pose_vertical_con(
            boca={"x": 100, "y": 200, "escala": 0.5, "rotacion": -8,
                  "escala_x": 0.9},
            ojos={"x": 300, "y": 400},
        )
        bocas = self.estilos("boca")
        self.assertTrue(bocas)
        for estilo in bocas:
            self.assertEqual(
                estilo,
                "left:200.000px;top:400.000px;"
                "transform:translate(-50%,-50%) rotate(-8deg)"
                " scale(0.900, 1.000)",
            )

    def test_ojos_cerrados_giran_con_rotacion_de_la_pose(self):
        self._pose_vertical_con(
            boca={"x": 100, "y": 200}, ojos={"x": 300, "y": 400, "rotacion": -8},
        )
        ojos = self.estilos("ojos")
        self.assertTrue(ojos)
        for estilo in ojos:
            self.assertEqual(
                estilo,
                "left:600.000px;top:800.000px;"
                "transform:translate(-50%,-50%) rotate(-8deg) scale(2.000)",
            )

    def test_sin_campos_nuevos_el_estilo_no_cambia(self):
        self._pose_vertical_con(
            boca={"x": 100, "y": 200}, ojos={"x": 300, "y": 400},
        )
        for estilo in self.estilos("boca") + self.estilos("ojos"):
            self.assertNotIn("rotate", estilo)
        for estilo in self.estilos("boca"):
            self.assertEqual(
                estilo,
                "left:200.000px;top:400.000px;"
                "transform:translate(-50%,-50%) scale(2.000)",
            )

    def test_escala_x_entera_enorme_falla_con_siguiente_paso(self):
        self.pj["poses"][0]["boca"] = {"x": 100, "y": 200, "escala_x": 10 ** 400}
        self.guardar_personaje()
        err = self.assertFalla("personajes/luna/personaje.json")
        self.assertIn("atta-video personaje validar personajes/luna", err)

    def test_escala_por_escala_x_en_el_limite_no_escribe_inf(self):
        # Pose of unknown size: factor 1, so 1.7 * 1e308 is still finite.
        self.pj["poses"][0]["boca"] = {"x": 100, "y": 200, "escala": 1.7,
                                       "escala_x": 1e308}
        self.guardar_personaje()
        self.assertEqual(self.armar()[0], 0)
        bocas = self.estilos("boca")
        self.assertTrue(bocas)
        for estilo in bocas:
            self.assertRegex(estilo, r"scale\(\d{309}\.000, 1\.700\)$")
            self.assertNotIn("inf", estilo)
            self.assertNotIn("nan", estilo)

    def test_escala_por_escala_x_que_desborda_falla_con_siguiente_paso(self):
        self.pj["poses"][0]["boca"] = {"x": 100, "y": 200, "escala": 1.8,
                                       "escala_x": 1e308}
        self.guardar_personaje()
        err = self.assertFalla("personajes/luna/personaje.json")
        self.assertIn("atta-video personaje validar personajes/luna", err)

    def test_escala_x_que_desborda_con_el_encaje_falla_sin_inf(self):
        # Valid on its own (1.7e308), but the 2x fit of the pose overflows.
        png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
            + (540).to_bytes(4, "big") + (960).to_bytes(4, "big")
            + b"\x08\x06\x00\x00\x00"
        )
        with open("personajes/luna/poses/frente.png", "wb") as f:
            f.write(png)
        self.pj["poses"][0].update(
            archivo="poses/frente.png",
            boca={"x": 100, "y": 200, "escala": 1.7, "escala_x": 1e308},
        )
        self.guardar_personaje()
        err = self.assertFalla("personajes/luna/personaje.json")
        self.assertIn("atta-video personaje validar personajes/luna", err)

    def test_escala_x_pequena_no_se_redondea_a_cero(self):
        self._pose_vertical_con(
            boca={"x": 100, "y": 200, "escala_x": 0.0004},
            ojos={"x": 300, "y": 400},
        )
        bocas = self.estilos("boca")
        self.assertTrue(bocas)
        for estilo in bocas:
            self.assertEqual(
                estilo,
                "left:200.000px;top:400.000px;"
                "transform:translate(-50%,-50%) scale(0.0008, 2.000)",
            )

    def test_rotacion_cero_y_escala_x_uno_no_cambian_el_estilo(self):
        self._pose_vertical_con(
            boca={"x": 100, "y": 200, "rotacion": 0, "escala_x": 1},
            ojos={"x": 300, "y": 400, "rotacion": 0},
        )
        for estilo in self.estilos("boca") + self.estilos("ojos"):
            self.assertNotIn("rotate", estilo)
        for estilo in self.estilos("boca"):
            self.assertTrue(estilo.endswith("scale(2.000)"))

    def test_pose_horizontal_centrada_en_el_cuadro_vertical(self):
        # A 1920x1080 pose shrinks to 1080x607.5 and is centred vertically.
        escribir(
            "personajes/luna/poses/frente.svg",
            '<svg xmlns="http://www.w3.org/2000/svg" width="1920"'
            ' height="1080"></svg>',
        )
        self.pj["poses"][0].update(
            boca={"x": 960, "y": 540}, ojos={"x": 0, "y": 0}
        )
        self.guardar_personaje()
        code, _, err = self.armar()
        self.assertEqual((code, err), (0, ""))
        bocas, ojos = self.estilos("boca"), self.estilos("ojos")
        self.assertTrue(bocas and ojos)
        for estilo in bocas:
            self.assertEqual(
                estilo,
                "left:540.000px;top:960.000px;"
                "transform:translate(-50%,-50%) scale(0.562)",
            )
        for estilo in ojos:
            self.assertEqual(
                estilo,
                "left:0.000px;top:656.250px;"
                "transform:translate(-50%,-50%) scale(0.562)",
            )

    def test_pose_sin_tamano_legible_usa_las_coordenadas_tal_cual(self):
        code, _, err = self.armar()
        self.assertEqual((code, err), (0, ""))
        bocas, ojos = self.estilos("boca"), self.estilos("ojos")
        self.assertTrue(bocas and ojos)
        for estilo in bocas:
            self.assertEqual(
                estilo,
                "left:10.000px;top:20.000px;"
                "transform:translate(-50%,-50%) scale(1.000)",
            )
        for estilo in ojos:
            self.assertEqual(
                estilo, "left:30.000px;top:40.000px;transform:translate(-50%,-50%)"
            )

    def test_subtitulo_legible_con_palabra_larga_y_cualquier_acento(self):
        self.escena(1, palabras=[{"palabra": "a" * 40, "inicio": 0.1, "fin": 0.9}])
        self.config(color_acento="#1a1a1a")
        code, _, _ = self.armar()
        self.assertEqual(code, 0)
        html = self.html()
        self.assertIn("a" * 40, html)
        estilo = re.search(r"\.subtitulo \{[^}]*\}", html).group(0)
        self.assertIn("overflow-wrap: anywhere", estilo)
        self.assertIn("text-shadow:", estilo)

    def test_voz_en_linea_de_tiempo(self):
        self.armar()
        html = self.html()
        voces = re.findall(r'<audio[^>]*data-role="voz"[^>]*>', html)
        self.assertEqual(len(voces), 2)
        self.assertIn('src="voz/escena-1.mp3"', voces[0])
        self.assertIn('data-start="0.000"', voces[0])
        self.assertIn('data-start="2.900"', voces[1])

    def test_determinista(self):
        self.armar()
        a = self.html()
        self.armar()
        self.assertEqual(a, self.html())

    def test_acento_por_defecto_y_definido(self):
        self.armar()
        self.assertIn("#FFD400", self.html())
        self.config(color_acento="#0af")
        self.armar()
        html = self.html()
        self.assertIn("#0af", html)
        self.assertNotIn("#FFD400", html)

    def test_acento_invalido(self):
        for valor in ("", "red", "#12", "#GGGGGG", "#fff\n", "#ff\0", 5, None, ["#fff"]):
            self.config(color_acento=valor)
            err = self.assertFalla("color_acento")
            self.assertIn("#RRGGBB", err)

    def test_fondo_rrggbb_y_rgb(self):
        for valor in ("#223344", "#0af"):
            self.config(fondo=valor)
            code, _, _ = self.armar()
            self.assertEqual(code, 0)
            html = self.html()
            self.assertIn(f"overflow: hidden; background: {valor}; color", html)
            self.assertNotIn("#1a1a1a", html)

    def test_fondo_ausente_deja_1a1a1a(self):
        self.armar()
        self.assertIn("overflow: hidden; background: #1a1a1a; color", self.html())

    def test_fondo_invalido(self):
        for valor in ("", "red", "#12", "#GGGGGG", "#fff\n", 5, None, ["#fff"]):
            self.config(fondo=valor)
            err = self.assertFalla("fondo")
            self.assertIn(
                'El "fondo" de config.json no es válido. Usa un color'
                ' #RGB o #RRGGBB, por ejemplo "#1a1a1a", o quita la clave',
                err,
            )

    def estilo_subtitulo(self):
        return re.search(r"\.subtitulo \{[^}]*\}", self.html()).group(0)

    def test_color_subtitulos_aplicado(self):
        for valor in ("#223344", "#0af"):
            self.config(color_subtitulos=valor)
            code, _, _ = self.armar()
            self.assertEqual(code, 0)
            self.assertIn(f"color: {valor};", self.estilo_subtitulo())

    def test_color_subtitulos_oscuro_usa_halo_claro(self):
        for valor in ("#223344", "#000"):
            self.config(color_subtitulos=valor)
            self.armar()
            estilo = self.estilo_subtitulo()
            self.assertIn("text-shadow: 0 0 8px #fff, 0 0 3px #fff;", estilo)
            self.assertNotIn("#000,", estilo)

    def test_color_subtitulos_claro_conserva_halo_oscuro(self):
        for valor in ("#ffffff", "#f7f1e6", "#ff0"):
            self.config(color_subtitulos=valor)
            self.armar()
            self.assertIn(
                "text-shadow: 0 0 8px #000, 0 0 3px #000;", self.estilo_subtitulo()
            )

    def test_color_subtitulos_ausente_html_igual(self):
        self.armar()
        html = self.html()
        self.assertNotIn("color_subtitulos", html)
        self.assertNotIn("color: #", self.estilo_subtitulo())
        self.assertIn("text-shadow: 0 0 8px #000, 0 0 3px #000;", html)
        self.assertIn("overflow: hidden; background: #1a1a1a; color: #FFFFFF;", html)

    def test_color_subtitulos_invalido(self):
        for valor in ("", "red", "#12", "#GGGGGG", "#fff\n", 5, None, ["#fff"]):
            self.config(color_subtitulos=valor)
            err = self.assertFalla("color_subtitulos")
            self.assertIn(
                'El "color_subtitulos" de config.json no es válido. Usa un color'
                ' #RGB o #RRGGBB, por ejemplo "#1a1a1a", o quita la clave',
                err,
            )

    def subs(self):
        return [
            (float(i), float(d), c)
            for i, d, c in re.findall(
                r'<div[^>]*data-role="subtitulo"[^>]*data-start="([\d.]+)"'
                r'[^>]*data-duration="([\d.]+)"[^>]*>(.*?)</div>',
                self.html())
        ]

    def subs_crudos(self):
        return re.findall(
            r'<div[^>]*data-role="subtitulo"[^>]*data-start="([\d.]+)"'
            r'[^>]*data-duration="([\d.]+)"[^>]*>(.*?)</div>',
            self.html())

    def trozos(self):
        """Plain chunk texts in order; a chunk starts where its first word is active."""
        salida = []
        for _, _, c in self.subs():
            texto = re.sub(r"</?span[^>]*>", "", c)
            if not salida or c.startswith("<span"):
                salida.append(texto)
        return salida

    def escena_texto(self, textos, **extra):
        self.escena(1, palabras=[
            {"palabra": t, "inicio": 0.1 * i, "fin": 0.1 * i + 0.09}
            for i, t in enumerate(textos)
        ])
        if extra:
            self.config(**extra)
        code, _, _ = self.armar()
        self.assertEqual(code, 0)

    def test_subtitulos_por_trozos_de_frase(self):
        self.escena_texto("Hola, soy Atta. Soy una hormiga cortadora de hojas."
                          .split())
        self.assertEqual(
            self.trozos(),
            ["Hola, soy Atta.", "Soy una hormiga cortadora de", "hojas.", "adiós"])
        for t in self.trozos():
            self.assertLessEqual(len(t), 28)

    def test_subtitulos_resaltan_la_palabra_activa(self):
        palabras = "Hola, soy Atta. Soy una hormiga".split()
        self.escena_texto(palabras, color_acento="#0af")
        subs = self.subs()
        self.assertEqual(len(subs), len(palabras) + 1)
        for (_, _, c), palabra in zip(subs[:-1], palabras):
            spans = re.findall(r'<span style="color:#0af">(.*?)</span>', c)
            self.assertEqual(spans, [palabra])
            self.assertEqual(c.count("<span"), 1)
        etiqueta = re.search(
            r'<div[^>]*data-role="subtitulo"[^>]*>', self.html()).group(0)
        self.assertNotIn("color:", etiqueta)

    def test_subtitulos_el_trozo_cambia_con_la_primera_palabra(self):
        self.escena_texto("Hola, soy Atta. Soy una".split())
        subs = self.subs()[:-1]
        for (i, d, _), (j, _, _) in zip(subs, subs[1:]):
            self.assertAlmostEqual(i + d, j, places=6)

    def test_subtitulos_tiempos_redondeados_encajan_exactos(self):
        self.escena(1, palabras=[
            {"palabra": "Hola", "inicio": 0.1004, "fin": 0.2},
            {"palabra": "mundo", "inicio": 0.3016, "fin": 0.5},
        ])
        self.armar()
        (i1, d1, _), (i2, _, _) = self.subs_crudos()[:2]
        self.assertEqual(Decimal(i1) + Decimal(d1), Decimal(i2))

    def test_subtitulos_palabra_de_duracion_cero_se_ve(self):
        self.escena(1, palabras=[
            {"palabra": "Hola.", "inicio": 0.1, "fin": 0.1},
            {"palabra": "soy", "inicio": 0.1, "fin": 0.5},
        ])
        code, _, _ = self.armar()
        self.assertEqual(code, 0)
        self.assertEqual(self.trozos(), ["Hola.", "soy", "adiós"])
        subs = self.subs()
        self.assertEqual(len(subs), 3)
        for _, dur, _ in subs:
            self.assertGreaterEqual(dur, 0.04 - 1e-9)
        for (i, d, _), (j, _, _) in zip(subs, subs[1:]):
            self.assertLessEqual(i + d, j + 1e-9)

    def palabras_cortas(self, textos, dur):
        """Contiguous words of `dur` seconds; returns the end of the scene (fin + COLA)."""
        self.escena(1, palabras=[
            {"palabra": t, "inicio": dur * i, "fin": dur * (i + 1)}
            for i, t in enumerate(textos)
        ])
        code, _, _ = self.armar()
        self.assertEqual(code, 0)
        return dur * len(textos) + 0.5

    def assertSubtitulosEnLaEscena(self, textos, fin_escena):
        subs = self.subs()[:-1]  # the last one is scene 2 ("adiós")
        self.assertLessEqual(subs[-1][0] + subs[-1][1], fin_escena + 1e-9)
        self.assertGreaterEqual(self.subs()[-1][0], fin_escena - 1e-9)
        for (i, d, _), (j, _, _) in zip(subs, subs[1:]):
            self.assertGreater(d, 0)
            self.assertLessEqual(i + d, j + 1e-9)
        vistos = " ".join(re.sub(r"</?span[^>]*>", "", c) for _, _, c in subs)
        for t in textos:
            self.assertIn(t, vistos.split())

    def activas(self):
        """[(start, duration, active word)] of the first scene's elements."""
        return [
            (i, d, re.search(r'<span style="color:#FFD400">(.*?)</span>', c).group(1))
            for i, d, c in self.subs()[:-1]
        ]

    def assertCadaPalabraEnSuTurno(self, textos):
        """Each word is highlighted once, in order, in a visible element."""
        activas = self.activas()
        self.assertEqual([p for _, _, p in activas], textos)
        for (i, d, _), (j, _, _) in zip(activas, activas[1:]):
            self.assertGreater(d, 0)
            self.assertLessEqual(i + d, j + 1e-9)
            self.assertGreater(j, i)
        self.assertGreater(activas[-1][1], 0)

    def test_subtitulos_palabra_de_duracion_cero_se_resalta_0_04_s(self):
        # Feedback-2, test (1).
        self.escena(1, palabras=[
            {"palabra": "soy", "inicio": 0.10, "fin": 0.10},
            {"palabra": "yo", "inicio": 0.10, "fin": 0.50},
        ])
        code, _, _ = self.armar()
        self.assertEqual(code, 0)
        self.assertEqual(self.activas(), [(0.1, 0.04, "soy"), (0.14, 0.36, "yo")])

    def test_subtitulos_cien_palabras_en_el_mismo_instante(self):
        # Feedback-2, test (2): a 5 s scene (last word ends at 4.5 + COLA).
        textos = [f"p{i}" for i in range(100)]
        palabras = [{"palabra": t, "inicio": 0.0, "fin": 0.0} for t in textos]
        palabras[-1]["fin"] = 4.5
        self.escena(1, palabras=palabras)
        code, _, _ = self.armar()
        self.assertEqual(code, 0)
        self.assertCadaPalabraEnSuTurno(textos)
        i, d, _ = self.activas()[-1]
        self.assertLess(i + d, 5.0)
        self.assertGreaterEqual(self.subs()[-1][0], 5.0 - 1e-9)
        for (i, _, _), (j, _, _) in zip(self.activas(), self.activas()[1:]):
            self.assertGreaterEqual(j - i, 0.04 - 1e-9)

    def test_subtitulos_palabras_normalizadas_con_sitio_en_la_escena(self):
        # Words of 0.03 s: each one starts 0.04 s after the previous one and
        # lasts at least 0.04 s, because the scene has room (10 words, 0.8 s).
        textos = [f"p{i}" for i in range(10)]
        self.palabras_cortas(textos, 0.03)
        self.assertCadaPalabraEnSuTurno(textos)
        self.assertEqual([(i, d) for i, d, _ in self.activas()],
                         [(round(0.04 * k, 2), 0.04) for k in range(10)])

    def test_subtitulos_sin_sitio_se_reparten_en_la_escena(self):
        # 100 words of 0.03 s need 4 s at 0.04 s each, the scene lasts 3.5 s:
        # the times are spread proportionally up to the end of the scene.
        textos = [f"p{i}" for i in range(100)]
        fin_escena = self.palabras_cortas(textos, 0.03)
        self.assertAlmostEqual(fin_escena, 3.5, places=6)
        self.assertCadaPalabraEnSuTurno(textos)
        activas = self.activas()
        self.assertEqual(activas[0][0], 0.0)
        i, d, _ = activas[-1]
        self.assertAlmostEqual(i + d, fin_escena, places=6)
        self.assertEqual({d for _, d, _ in activas}, {0.035})

    def test_subtitulos_palabras_cortas_no_pasan_la_escena(self):
        for n in (1, 10, 100):
            with self.subTest(palabras=n):
                textos = [f"p{i}" for i in range(n)]
                fin_escena = self.palabras_cortas(textos, 0.03)
                self.assertSubtitulosEnLaEscena(textos, fin_escena)
                self.assertCadaPalabraEnSuTurno(textos)

    def test_subtitulos_trozos_cortos_no_pasan_la_escena(self):
        for n in (1, 10, 100):
            with self.subTest(trozos=n):
                textos = [f"p{i}." for i in range(n)]
                fin_escena = self.palabras_cortas(textos, 0.03)
                self.assertSubtitulosEnLaEscena(textos, fin_escena)
                self.assertEqual(self.trozos()[:-1], textos)
                self.assertCadaPalabraEnSuTurno(textos)

    def test_subtitulos_trozos_de_duracion_cero_no_pasan_la_escena(self):
        # Every word stays visible: the times are spread inside the scene, so
        # no chunk is joined with the next one.
        textos = [f"p{i}." for i in range(100)]
        fin_escena = self.palabras_cortas(textos, 0.0)
        self.assertSubtitulosEnLaEscena(textos, fin_escena)
        self.assertEqual(self.trozos()[:-1], textos)
        self.assertCadaPalabraEnSuTurno(textos)

    def test_subtitulos_trozos_en_el_mismo_instante_no_se_unen(self):
        self.escena(1, palabras=[
            {"palabra": t, "inicio": 0.1, "fin": 0.1} for t in ("a.", "b.", "c.")
        ])
        code, _, _ = self.armar()
        self.assertEqual(code, 0)
        self.assertEqual(self.trozos(), ["a.", "b.", "c.", "adiós"])
        subs = self.subs()[:-1]
        self.assertEqual([(i, d) for i, d, _ in subs],
                         [(0.1, 0.04), (0.14, 0.04), (0.18, 0.04)])

    def test_subtitulos_trozos_en_el_mismo_instante_no_pasan_de_28(self):
        textos = ["a" * 20 + ".", "b" * 20 + ".", "c" * 20 + "."]
        self.escena(1, palabras=[
            {"palabra": t, "inicio": 0.1, "fin": 0.1} for t in textos
        ])
        self.armar()
        self.assertEqual(self.trozos()[:-1], textos)
        for _, _, c in self.subs():
            self.assertLessEqual(len(re.sub(r"</?span[^>]*>", "", c)), 28)

    def test_subtitulos_palabras_de_trozo_retrasado_se_resaltan(self):
        self.escena(1, palabras=[
            {"palabra": "Hola.", "inicio": 0.1, "fin": 0.1},
            {"palabra": "soy", "inicio": 0.1, "fin": 0.1},
            {"palabra": "yo", "inicio": 0.1, "fin": 0.5},
        ])
        self.armar()
        self.assertEqual(self.trozos(), ["Hola.", "soy yo", "adiós"])
        self.assertEqual(self.activas(),
                         [(0.1, 0.04, "Hola."), (0.14, 0.04, "soy"), (0.18, 0.32, "yo")])

    def test_subtitulos_cierre_con_espacio_final(self):
        self.escena_texto(["Hola. ", "soy"])
        self.assertEqual(self.trozos(), ["Hola.", "soy", "adiós"])
        self.assertIn('<span style="color:#FFD400">Hola.</span></div>', self.html())

    def test_subtitulos_textos_iguales_son_trozos_distintos(self):
        self.escena_texto(["Sí.", "Sí."])
        self.assertEqual(self.trozos(), ["Sí.", "Sí.", "adiós"])

    def test_subtitulo_dura_hasta_el_inicio_de_la_siguiente(self):
        self.escena(1, palabras=[
            {"palabra": "Hola", "inicio": 0.1, "fin": 0.3},
            {"palabra": "mundo", "inicio": 0.7, "fin": 1.0},
        ])
        self.armar()
        (i1, d1, _), (i2, d2, _) = self.subs()[:2]
        self.assertAlmostEqual(i1, 0.1, places=3)
        self.assertAlmostEqual(d1, 0.6, places=3)
        self.assertAlmostEqual(i2 + d2, 1.0, places=3)

    def test_subtitulos_limite_de_28_caracteres(self):
        self.escena_texto(["a" * 28, "b"])
        self.assertEqual(self.trozos(), ["a" * 28, "b"] + ["adiós"])
        self.escena_texto(["a" * 28])
        self.assertEqual(self.trozos(), ["a" * 28] + ["adiós"])
        self.escena_texto(["a" * 13, "b" * 14, "c"])
        self.assertEqual(self.trozos(),
                         ["a" * 13 + " " + "b" * 14, "c", "adiós"])
        self.escena_texto(["a" * 13, "b" * 15])
        self.assertEqual(self.trozos(), ["a" * 13, "b" * 15, "adiós"])

    def test_subtitulos_palabra_larga_ocupa_su_trozo(self):
        self.escena_texto(["Hola", "a" * 40, "mundo"])
        self.assertEqual(self.trozos(), ["Hola", "a" * 40, "mundo"] + ["adiós"])
        self.assertIn("a" * 40, self.html())

    def test_subtitulos_los_dos_puntos_cierran_el_trozo(self):
        self.escena_texto(["Lista:", "uno"])
        self.assertEqual(self.trozos(), ["Lista:", "uno"] + ["adiós"])

    def test_subtitulos_no_cruzan_escenas(self):
        self.escena(1, palabras=[{"palabra": "Hola", "inicio": 0.1, "fin": 0.5}])
        self.escena(2, palabras=[{"palabra": "mundo", "inicio": 0.1, "fin": 0.5}])
        self.armar()
        self.assertEqual(self.trozos(), ["Hola", "mundo"])

    def test_subtitulos_palabras_vacias_no_cuentan(self):
        self.escena_texto(["Hola", "", "  ", "mundo"])
        self.assertEqual(len(self.subs()), 3)
        self.assertEqual(self.trozos(), ["Hola mundo"] + ["adiós"])

    def test_subtitulos_escena_sin_palabras(self):
        self.escena(1, palabras=[])
        code, _, _ = self.armar()
        self.assertEqual(code, 0)
        self.assertEqual(self.trozos(), ["adiós"])
        self.assertEqual(len(re.findall(r'data-role="voz"', self.html())), 2)

    def test_subtitulos_ids_unicos(self):
        self.escena_texto("Hola, soy Atta. Soy una hormiga".split())
        ids = re.findall(r'<(?:div|img|audio)[^>]*\bid="([^"]+)"[^>]*data-start',
                         self.html())
        self.assertGreater(len(ids), 5)
        self.assertEqual(len(ids), len(set(ids)))

    def test_subtitulos_una_palabra_a_la_vez(self):
        self.armar()
        subs = self.subs()
        activas = [c for _, _, c in subs
                   if '<span style="color:#FFD400">Hola</span>' in c]
        self.assertEqual(len(activas), 1)
        previo = 0.0
        for inicio, dur, _ in subs:
            self.assertGreaterEqual(inicio, previo - 1e-9)
            previo = inicio + dur

    def test_escape_de_subtitulos(self):
        peligrosas = ['<script>alert(1)</script>', '"&\'', "</script>", "a<b>c"]
        self.escena(1, palabras=[
            {"palabra": p, "inicio": 0.1 * i, "fin": 0.1 * i + 0.09}
            for i, p in enumerate(peligrosas)
        ])
        self.armar()
        html = self.html()
        self.assertNotIn("<script", html.lower())
        self.assertNotIn("alert(1)</", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertIn("&quot;&amp;&#x27;", html)

    def test_musica_baja_con_la_voz(self):
        escribir("videos/demo/musica.mp3")
        self.armar()
        html = self.html()
        tramos = re.findall(
            r'<audio[^>]*data-role="musica"[^>]*>', html)
        datos = []
        for t in tramos:
            self.assertIn('src="musica.mp3"', t)
            g = lambda k: float(re.search(rf'data-{k}="([\d.]+)"', t).group(1))
            datos.append((g("start"), g("duration"), g("volume")))
        # voz: [0, 2.4] y [2.9, 3.8]
        bajos = [(s, s + d) for s, d, v in datos if v == 0.15]
        altos = [(s, s + d) for s, d, v in datos if v == 1.0]
        self.assertEqual([(round(a, 3), round(b, 3)) for a, b in bajos],
                         [(0.0, 2.4), (2.9, 3.8)])
        self.assertEqual([(round(a, 3), round(b, 3)) for a, b in altos],
                         [(2.4, 2.9), (3.8, 4.3)])

    def test_sin_musica(self):
        code, _, err = self.armar()
        self.assertEqual(code, 0)
        self.assertNotIn('data-role="musica"', self.html())

    def test_musica_varios_archivos_primero_alfabetico(self):
        escribir("videos/demo/musica.wav")
        escribir("videos/demo/musica.mp3")
        self.armar()
        self.assertIn('src="musica.mp3"', self.html())

    def test_escritura_fallida_conserva_anterior(self):
        escribir("videos/demo/index.html", "viejo")
        with mock.patch("os.replace", side_effect=PermissionError(13, "Permission denied")):
            code, out, err = self.armar()
        self.assertEqual(code, 1)
        self.assertIn("Permission denied", err)
        self.assertIn("revisa los permisos", err)
        self.assertEqual(self.html(), "viejo")
        self.assertEqual(sorted(os.listdir("videos/demo")),
                         ["config.json", "index.html", "voz"])

    def test_ctrl_c_limpia_temporal(self):
        with mock.patch("os.replace", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                video_armar.video_armar("videos/demo")
        self.assertEqual(sorted(os.listdir("videos/demo")), ["config.json", "voz"])

    @unittest.skipUnless(shutil.which("npx") and shutil.which("ffmpeg"),
                         "npx o ffmpeg no instalados")
    def test_hyperframes_check(self):
        comprobar_hyperframes(self)


class Movimiento(Base):
    MOVIMIENTO = True
    # `video armar` of the fixture below with `"movimiento": false`, as it was
    # before the movement existed.
    FIJO = (
        '<!doctype html>\n<html lang="es">\n<head>\n  <meta charset="utf-8">\n'
        '  <title>Video</title>\n  <style>\n'
        '    html, body { margin: 0; background: #000; }\n'
        '    #root { position: relative; width: 1080px; height: 1920px;\n'
        '      overflow: hidden; background: #1a1a1a; color: #FFFFFF; }\n'
        '    .pose { position: absolute; left: 0; top: 0; width: 100%; height: 100%;\n'
        '      object-fit: contain; }\n'
        '    .boca, .ojos { position: absolute; }\n'
        '    .subtitulo { position: absolute; left: 0; right: 0; bottom: 200px;\n'
        '      text-align: center; font: 700 84px/1.2 sans-serif;\n'
        '      padding: 0 70px; overflow-wrap: anywhere;\n'
        '      text-shadow: 0 0 8px #000, 0 0 3px #000; }\n'
        '  </style>\n</head>\n<body>\n'
        '  <div id="root" data-composition-id="video" data-no-timeline'
        ' data-start="0" data-width="1080" data-height="1920"'
        ' data-duration="5.800">\n'
        '    <img id="clip-0" class="clip pose" src="personaje/poses/frente.svg"'
        ' alt="" data-start="0.000" data-duration="2.900" data-track-index="0">\n'
        '    <img id="clip-1" class="clip boca" src="personaje/bocas/silencio.svg"'
        ' alt="" style="left:10.000px;top:20.000px;transform:translate(-50%,-50%)'
        ' scale(1.000)" data-start="0.000" data-duration="0.100" data-track-index="1">\n'
        '    <img id="clip-2" class="clip boca" src="personaje/bocas/A.svg"'
        ' alt="" style="left:10.000px;top:20.000px;transform:translate(-50%,-50%)'
        ' scale(1.000)" data-start="0.100" data-duration="0.400" data-track-index="1">\n'
        '    <img id="clip-3" class="clip boca" src="personaje/bocas/silencio.svg"'
        ' alt="" style="left:10.000px;top:20.000px;transform:translate(-50%,-50%)'
        ' scale(1.000)" data-start="0.500" data-duration="0.200" data-track-index="1">\n'
        '    <img id="clip-4" class="clip boca" src="personaje/bocas/U.svg"'
        ' alt="" style="left:10.000px;top:20.000px;transform:translate(-50%,-50%)'
        ' scale(1.000)" data-start="0.700" data-duration="0.500" data-track-index="1">\n'
        '    <img id="clip-5" class="clip boca" src="personaje/bocas/silencio.svg"'
        ' alt="" style="left:10.000px;top:20.000px;transform:translate(-50%,-50%)'
        ' scale(1.000)" data-start="1.200" data-duration="1.700" data-track-index="1">\n'
        '    <img id="clip-6" class="clip ojos" src="personaje/ojos/cerrados.svg"'
        ' alt="" style="left:30.000px;top:40.000px;transform:translate(-50%,-50%)"'
        ' data-start="2.000" data-duration="0.150" data-track-index="2">\n'
        '    <img id="clip-7" class="clip pose" src="personaje/poses/frente.svg"'
        ' alt="" data-start="2.900" data-duration="2.900" data-track-index="0">\n'
        '    <img id="clip-8" class="clip boca" src="personaje/bocas/silencio.svg"'
        ' alt="" style="left:10.000px;top:20.000px;transform:translate(-50%,-50%)'
        ' scale(1.000)" data-start="2.900" data-duration="0.100" data-track-index="1">\n'
        '    <img id="clip-9" class="clip boca" src="personaje/bocas/A.svg"'
        ' alt="" style="left:10.000px;top:20.000px;transform:translate(-50%,-50%)'
        ' scale(1.000)" data-start="3.000" data-duration="0.400" data-track-index="1">\n'
        '    <img id="clip-10" class="clip boca" src="personaje/bocas/silencio.svg"'
        ' alt="" style="left:10.000px;top:20.000px;transform:translate(-50%,-50%)'
        ' scale(1.000)" data-start="3.400" data-duration="0.700" data-track-index="1">\n'
        '    <img id="clip-11" class="clip boca" src="personaje/bocas/U.svg"'
        ' alt="" style="left:10.000px;top:20.000px;transform:translate(-50%,-50%)'
        ' scale(1.000)" data-start="4.100" data-duration="1.700" data-track-index="1">\n'
        '    <div id="clip-12" class="clip subtitulo" data-role="subtitulo"'
        ' data-start="0.100" data-duration="0.600" data-track-index="3">'
        '<span style="color:#FFD400">Hola</span> mundo</div>\n'
        '    <div id="clip-13" class="clip subtitulo" data-role="subtitulo"'
        ' data-start="0.700" data-duration="1.700" data-track-index="3">'
        'Hola <span style="color:#FFD400">mundo</span></div>\n'
        '    <div id="clip-14" class="clip subtitulo" data-role="subtitulo"'
        ' data-start="3.000" data-duration="0.600" data-track-index="3">'
        '<span style="color:#FFD400">Hola</span> mundo</div>\n'
        '    <div id="clip-15" class="clip subtitulo" data-role="subtitulo"'
        ' data-start="3.600" data-duration="1.700" data-track-index="3">'
        'Hola <span style="color:#FFD400">mundo</span></div>\n'
        '    <audio id="clip-16" data-role="voz" src="voz/escena-1.mp3"'
        ' data-start="0.000" data-duration="2.900" data-track-index="4"'
        ' data-volume="1.000"></audio>\n'
        '    <audio id="clip-17" data-role="voz" src="voz/escena-2.mp3"'
        ' data-start="2.900" data-duration="2.900" data-track-index="4"'
        ' data-volume="1.000"></audio>\n'
        '  </div>\n</body>\n</html>\n'
    )
    MENSAJE = ('El "movimiento" de config.json no es válido: usa true o false,'
               ' o quita la clave\n')

    def ok(self, **extra):
        self.config(**extra)
        code, out, err = self.armar()
        self.assertEqual((code, err), (0, ""))
        return self.html()

    def cuerpos(self, doc):
        return re.findall(
            r'<div id="[^"]*" class="clip cuerpo" style="transform-origin:'
            r'([-\d.]+)px ([-\d.]+)px;animation:(cuerpo-\d+) ([\d.]+)s linear 1'
            r' both" data-start="([\d.]+)" data-duration="([\d.]+)"'
            r' data-track-index="7">', doc)

    def cuadros(self, doc, nombre):
        bloque = re.search(
            r"@keyframes " + nombre + r" \{(.*?)\n    \}", doc, re.S).group(1)
        return [
            tuple(float(v) for v in m) for m in re.findall(
                r"([\d.]+)% \{ transform: translateY\(([-\d.]+)px\)"
                r" rotate\(([-\d.]+)deg\) scale\(([\d.]+)\) \}", bloque)]

    def estilos(self, doc, clase):
        return re.findall(
            rf'class="clip {clase}" src="[^"]*" alt="" style="([^"]*)"', doc)

    # ---- the pure function
    def test_movimiento_en_los_instantes_clave(self):
        casos = [
            (0.0, 1.0, 0.0),
            (1.5, 1.015, 1.5 * math.sin(2 * math.pi * 1.5 / 4)),
            (3.0, 1.0, -1.5),
            (4.0, 1 + 0.015 * 0.75, 0.0),
        ]
        for t, escala, angulo in casos:
            with self.subTest(t=t):
                e, a, dy = video_armar._movimiento(t, [])
                self.assertAlmostEqual(e, escala, places=9)
                self.assertAlmostEqual(a, angulo, places=9)
                self.assertEqual(dy, 0)
        self.assertAlmostEqual(video_armar._movimiento(1.0, [])[1], 1.5, places=9)

    def test_rangos_en_una_rejilla_fina(self):
        for k in range(0, 24001):
            e, a, dy = video_armar._movimiento(k / 1000, [1.0, 7.3, 7.31])
            self.assertTrue(1.0 <= e <= 1.015 + 1e-12, (k, e))
            self.assertTrue(-1.5 - 1e-12 <= a <= 1.5 + 1e-12, (k, a))
            self.assertTrue(-12.0 <= dy <= 0.0, (k, dy))

    def test_rebote(self):
        inicios = [1.0]
        for t in (0.0, 0.5, 0.999):
            self.assertEqual(video_armar._movimiento(t, inicios)[2], 0)
        picos = [video_armar._movimiento(1.0 + k / 1000, inicios)[2]
                 for k in range(250)]
        self.assertAlmostEqual(min(picos), -12.0, delta=0.001)
        self.assertTrue(all(p <= 0 for p in picos))
        for t in (1.25, 1.3, 5.0):
            self.assertEqual(video_armar._movimiento(t, inicios)[2], 0)

    def test_dos_trozos_dos_rebotes(self):
        inicios = [1.0, 3.0]
        self.assertAlmostEqual(
            video_armar._movimiento(1.125, inicios)[2], -12.0, delta=0.001)
        self.assertEqual(video_armar._movimiento(2.0, inicios)[2], 0)
        self.assertAlmostEqual(
            video_armar._movimiento(3.125, inicios)[2], -12.0, delta=0.001)

    def test_rebotes_solapados_toman_el_mayor_y_nunca_pasan_de_12(self):
        solo = video_armar._movimiento(1.1, [1.0])[2]
        nuevo = video_armar._movimiento(1.1, [1.0, 1.05])[2]
        self.assertEqual(nuevo, min(solo, video_armar._movimiento(1.1, [1.05])[2]))
        for k in range(0, 600):
            dy = video_armar._movimiento(1.0 + k / 1000, [1.0, 1.04, 1.08, 1.12])[2]
            self.assertGreaterEqual(dy, -12.0)

    # ---- chunk starts
    def test_inicio_de_trozo_omite_palabras_sin_duracion(self):
        trozo = [{"a": 100, "b": 100}, {"a": 200, "b": 300}, {"a": 300, "b": 400}]
        self.assertEqual(video_armar._inicio_de_trozo(trozo), 200)
        self.assertEqual(
            video_armar._inicio_de_trozo([{"a": 5, "b": 5}, {"a": 9, "b": 8}]), None)

    def test_inicios_de_trozos_por_escena(self):
        esc = {"inicio": 2.9, "vd": 3.0, "palabras": [
            {"palabra": "Hola.", "inicio": 0.1, "fin": 0.5},
            {"palabra": "Adiós", "inicio": 0.8, "fin": 1.2}]}
        self.assertEqual(video_armar._inicios_de_trozos([esc]), [3.0, 3.7])
        vacia = dict(esc, palabras=[])
        self.assertEqual(video_armar._inicios_de_trozos([vacia]), [])

    # ---- the document
    def test_sin_la_clave_el_html_lleva_el_movimiento(self):
        self.escena(1)
        self.escena(2)
        doc = self.ok()
        self.assertEqual(len(self.cuerpos(doc)), 2)
        self.assertIn("@keyframes cuerpo-0", doc)
        self.assertIn("@keyframes cuerpo-1", doc)
        self.assertNotEqual(doc, self.FIJO)

    def test_movimiento_false_es_el_html_de_antes(self):
        self.escena(1)
        self.escena(2)
        self.assertEqual(self.ok(movimiento=False), self.FIJO)

    def test_movimiento_true_equivale_a_ausente(self):
        self.escena(1)
        self.assertEqual(self.ok(movimiento=True), self.ok())

    def test_dos_ejecuciones_dan_el_mismo_html(self):
        self.escena(1)
        self.escena(2)
        primero = self.ok()
        self.assertEqual(self.ok(), primero)
        self.assertNotIn("random", primero.lower())
        self.assertNotIn("<script", primero)

    def test_cuadros_siguen_la_funcion(self):
        self.escena(1)
        self.escena(2)
        doc = self.ok()
        inicios = video_armar._inicios_de_trozos([
            {"inicio": 0.0, "vd": 2.9, "palabras": PALABRAS},
            {"inicio": 2.9, "vd": 2.9, "palabras": PALABRAS}])
        for k, (_, _, nombre, dur, ini, d) in enumerate(self.cuerpos(doc)):
            self.assertEqual(nombre, f"cuerpo-{k}")
            cuadros = self.cuadros(doc, nombre)
            self.assertEqual(cuadros[0][0], 0.0)
            self.assertEqual(cuadros[-1][0], 100.0)
            self.assertGreater(len(cuadros), 60)
            hay_rebote = False
            for pct, ty, rot, esc in cuadros:
                e, a, dy = video_armar._movimiento(
                    float(ini) + pct / 100 * float(d), inicios)
                self.assertAlmostEqual(esc, e, delta=0.002)
                self.assertAlmostEqual(rot, a, delta=0.002)
                self.assertAlmostEqual(ty, dy, delta=0.01)
                hay_rebote = hay_rebote or ty < -11
            self.assertTrue(hay_rebote)

    def test_la_respiracion_no_salta_entre_cuadros(self):
        # Rounded to 0.001 the scale moves the top of the frame in jumps of
        # about 2 px every other frame; with five decimals it follows the
        # curve, whose fastest step is about 1 px per frame.
        self.escena(1)
        doc = self.ok()
        (cuerpo,) = self.cuerpos(doc)
        cuadros = self.cuadros(doc, cuerpo[2])
        d = float(cuerpo[5])
        for (pct, _, _, esc) in cuadros:
            e, _, _ = video_armar._movimiento(pct / 100 * d, [])
            self.assertAlmostEqual(esc, e, delta=0.00001)
        alto = video_armar.ALTO
        for (_, _, _, a), (_, _, _, b) in zip(cuadros, cuadros[1:]):
            self.assertLess(abs(b - a) * alto, 1.1)

    def test_boca_y_ojos_no_cambian_con_el_movimiento(self):
        self.escena(1)
        self.escena(2)
        con = self.ok()
        sin = self.ok(movimiento=False)
        for clase in ("boca", "ojos"):
            self.assertTrue(self.estilos(sin, clase))
            self.assertEqual(self.estilos(con, clase), self.estilos(sin, clase))

    def test_el_cuerpo_envuelve_pose_bocas_y_ojos(self):
        self.escena(1)
        doc = self.ok()
        m = re.search(r'<div id="[^"]*" class="clip cuerpo"[^>]*>\n(.*?)\n'
                      r'    </div>\n', doc, re.S)
        self.assertIsNotNone(m)
        clases = re.findall(r'class="clip (\w+)"', m.group(1))
        self.assertEqual(clases[0], "pose")
        self.assertEqual(set(clases), {"pose", "boca", "ojos"})
        self.assertNotIn("<div", m.group(1))

    def test_escena_sin_palabras_respira_sin_rebote(self):
        self.escena(1, palabras=[])
        doc = self.ok()
        (cuerpo,) = self.cuerpos(doc)
        cuadros = self.cuadros(doc, cuerpo[2])
        self.assertTrue(cuadros)
        self.assertTrue(all(ty == 0 for _, ty, _, _ in cuadros))
        self.assertTrue(any(rot != 0 for _, _, rot, _ in cuadros))

    def test_contrato_de_hyperframes_con_movimiento(self):
        self.escena(1)
        self.escena(2)
        escribir("videos/demo/musica.mp3")
        doc = self.ok()
        cronometrados = [
            t for t in re.findall(r"<(?:img|div|audio)\b[^>]*data-start=[^>]*>", doc)
            if 'id="root"' not in t]
        ids = []
        for etiqueta in cronometrados:
            m = re.search(r'\sid="([A-Za-z][\w-]*)"', etiqueta)
            self.assertIsNotNone(m, etiqueta)
            ids.append(m.group(1))
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(doc.count("<div"), doc.count("</div>"))

    @unittest.skipUnless(shutil.which("npx") and shutil.which("ffmpeg"),
                         "npx o ffmpeg no instalados")
    def test_hyperframes_check_con_movimiento(self):
        self.escena(1)
        self.escena(2)
        comprobar_hyperframes(self)

    # ---- the rendered movement
    # A full-frame pose with one red bar: its top edge, at the bar's centre
    # column, shows the body's transform in a real HyperFrames frame.
    BARRA = (440, 400, 640, 1600)

    def borde_esperado(self, origen, movimiento):
        """Top edge of the red bar at x = 540 under (scale, angle, offset)."""
        ox, oy = origen
        escala, angulo, salto = movimiento
        a = math.radians(angulo)
        x0, y0, x1, y1 = self.BARRA
        for y in range(video_armar.ALTO):
            # Undo translateY, then rotate and scale around the origin.
            dx, dy = 540 - ox, y - salto - oy
            rx = dx * math.cos(a) + dy * math.sin(a)
            ry = -dx * math.sin(a) + dy * math.cos(a)
            px, py = ox + rx / escala, oy + ry / escala
            if x0 <= px <= x1 and y0 <= py <= y1:
                return y
        return None

    def borde_medido(self, ruta):
        """Top red pixel at x = 540 in the snapshot PNG at `ruta`."""
        ancho, alto = video_armar.ANCHO, video_armar.ALTO
        crudo = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-i", ruta, "-f", "rawvideo",
             "-pix_fmt", "rgb24", "-"], check=True, capture_output=True,
            timeout=60).stdout
        self.assertEqual(len(crudo), ancho * alto * 3)
        for y in range(alto):
            i = (y * ancho + 540) * 3
            r, g, b = crudo[i:i + 3]
            if r > 200 and g < 80 and b < 80:
                return y
        return None

    @unittest.skipUnless(shutil.which("npx") and shutil.which("ffmpeg"),
                         "npx o ffmpeg no instalados")
    def test_render_sigue_el_movimiento_en_cada_escena(self):
        # A CSS animation runs from when its element renders: HyperFrames
        # must seek each scene's body from its own data-start, or scene 2
        # would show its last keyframe for the whole scene.
        self.escena(1)
        self.escena(2)
        x0, y0, x1, y1 = self.BARRA
        preparar_hyperframes(self, pose=(
            '<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1920">'
            f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}"'
            ' fill="#ff0000"/></svg>'))
        cuerpos = self.cuerpos(self.html())
        self.assertEqual(len(cuerpos), 2)
        origen = (float(cuerpos[1][0]), float(cuerpos[1][1]))
        inicio, vd = float(cuerpos[1][4]), float(cuerpos[1][5])
        self.assertGreater(inicio, 0)
        inicios = [inicio + PALABRAS[0]["inicio"]]
        # The bounce peak and a moment without bounce, both in scene 2.
        pico = round(inicios[0] + video_armar.REBOTE_DURACION / 2, 3)
        instantes = [pico, round(inicio + 1.0, 3)]
        salida = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, salida, True)
        r = subprocess.run(
            ["npx", "--no-install", "hyperframes", "snapshot", "videos/demo",
             "--at", ",".join(f"{t:g}" for t in instantes), "--no-end",
             "--keep", "--no-browser-gpu", "--output", salida],
            capture_output=True, timeout=600)
        self.assertEqual(r.returncode, 0,
                         (r.stdout + r.stderr).decode("utf-8", "replace")[-4000:])
        for t in instantes:
            with self.subTest(t=t):
                esperado = self.borde_esperado(
                    origen, video_armar._movimiento(t, inicios))
                medido = self.borde_medido(os.path.join(salida, f"at-{t:g}s.png"))
                self.assertIsNotNone(medido)
                self.assertLessEqual(abs(medido - esperado), 2, (medido, esperado))
        # The peak tells a seek from data-start apart from a finished
        # animation, which would hold the scene's last keyframe.
        ultimo = video_armar._movimiento(inicio + vd, inicios)
        self.assertGreater(
            abs(self.borde_esperado(origen, video_armar._movimiento(pico, inicios))
                - self.borde_esperado(origen, ultimo)), 6)

    # ---- the anchor
    def origen(self, doc, k=0):
        cuerpo = self.cuerpos(doc)[k]
        return float(cuerpo[0]), float(cuerpo[1])

    def pose_svg(self, ancho, alto, caja=None):
        escribir("personajes/luna/poses/frente.svg",
                 f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho}"'
                 f' height="{alto}"/>')
        if caja is not None:
            self.pj["poses"][0]["caja"] = caja
            self.guardar_personaje()

    def test_ancla_sin_tamano_es_el_cuadro_completo(self):
        self.escena(1)
        self.assertEqual(self.origen(self.ok()), (540.0, 1920.0))

    def test_ancla_de_la_imagen_de_la_pose_sin_caja(self):
        self.escena(1)
        self.pose_svg(1080, 960)  # contain: scale 1, 480 px above and below
        self.assertEqual(self.origen(self.ok()), (540.0, 1440.0))

    def test_ancla_de_la_caja_de_la_pose(self):
        self.escena(1)
        self.pose_svg(1080, 960, {"x": 100, "y": 200, "ancho": 300, "alto": 400})
        self.assertEqual(self.origen(self.ok()), (250.0, 1080.0))

    def test_ancla_con_imagen_de_apoyo(self):
        for n in (1, 2):
            self.escena(n)
        escribir("videos/demo/guion.md", "## Escena 1\nA\n\n## Escena 2\nB\n")
        escribir_bytes("videos/demo/apoyo/bandeja.png", png(780, 1688))
        sub = 1518.4
        for caja in (None, {"x": 300, "y": 400, "ancho": 520, "alto": 860}):
            with self.subTest(caja=caja):
                self.pj["poses"][0].pop("caja", None)
                self.pose_svg(1080, 1920, caja)
                doc = self.ok(escenas={"2": {"imagen": "apoyo/bandeja.png"}})
                # the first scene has no support image: the pose zone
                esperado = (540.0, 1920.0) if caja is None else (560.0, 1260.0)
                self.assertEqual(self.origen(doc, 0), esperado)
                # the placed zone ends where the subtitles begin
                x, y = self.origen(doc, 1)
                self.assertAlmostEqual(x, 540.0, delta=0.001)
                self.assertAlmostEqual(y, sub, delta=0.001)

    def test_caja_invalida_con_movimiento_falla_aunque_no_haya_apoyo(self):
        self.escena(1)
        self.pj["poses"][0]["caja"] = {"x": -1, "y": 0, "ancho": 5, "alto": 5}
        self.guardar_personaje()
        err = self.assertFalla()
        self.assertEqual(
            err,
            "La caja de la pose frente de personaje.json no es válida:"
            " ejecuta atta-video personaje validar\n")

    def test_caja_invalida_sin_movimiento_no_falla(self):
        self.escena(1)
        self.pj["poses"][0]["caja"] = {"x": -1, "y": 0, "ancho": 5, "alto": 5}
        self.guardar_personaje()
        self.ok(movimiento=False)

    # ---- the config key
    def test_valores_invalidos_de_movimiento(self):
        self.escena(1)
        for valor in (1, 0, "no", None, [], {}, 1.5):
            with self.subTest(valor=valor):
                self.config(movimiento=valor)
                err = self.assertFalla()
                self.assertEqual(err, self.MENSAJE)

    def test_valor_hostil_no_se_reproduce(self):
        self.escena(1)
        for valor in ("9" * 5000, "x" * 5000, "a\x1b[31m\nb" * 40, "x" * 200):
            with self.subTest(largo=len(valor)):
                self.config(movimiento=valor)
                err = self.assertFalla()
                self.assertEqual(err, self.MENSAJE)
                self.assertNotIn("\x1b", err)

    def test_valor_invalido_no_toca_el_index_previo(self):
        self.escena(1)
        escribir("videos/demo/index.html", "viejo")
        self.config(movimiento="no")
        code, out, err = self.armar()
        self.assertEqual((code, out, err), (1, "", self.MENSAJE))
        self.assertEqual(self.html(), "viejo")


def preparar_hyperframes(caso, pose=None):
    """Give the fixture of `caso` real assets and arm it for HyperFrames.

    `pose` is the SVG text of the `frente` pose (a blank 10x10 by default).
    """
    # Skip only when HyperFrames itself is unavailable: the check's own
    # findings may say "not found" and must not hide a failure.
    version = subprocess.run(["npx", "--no-install", "hyperframes", "--version"],
                             capture_output=True, timeout=120)
    if version.returncode != 0:
        caso.skipTest("hyperframes no instalado")
    # HyperFrames reads every asset: give it real SVGs and real audio.
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'
    for raiz, _, nombres in os.walk("personajes/luna"):
        for nombre in nombres:
            if nombre.endswith(".svg"):
                escribir(os.path.join(raiz, nombre), svg)
    for ruta, fuente in (("videos/demo/voz/escena-1.mp3", "sine=frequency=220:duration=2.9"),
                         ("videos/demo/voz/escena-2.mp3", "sine=frequency=220:duration=1.4"),
                         ("videos/demo/musica.mp3", "sine=frequency=440:duration=10")):
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi",
                        "-i", fuente, "-c:a", "libmp3lame", ruta],
                       check=True, capture_output=True, timeout=60)
    if pose is not None:
        escribir("personajes/luna/poses/frente.svg", pose)
    code, _, _ = caso.armar()
    caso.assertEqual(code, 0)


def comprobar_hyperframes(caso):
    """Arm the fixture of `caso` and run `hyperframes check` on it."""
    preparar_hyperframes(caso)
    r = subprocess.run(["npx", "--no-install", "hyperframes", "check", "videos/demo"],
                       capture_output=True, timeout=300)
    salida = (r.stdout + r.stderr).decode("utf-8", "replace")
    caso.assertEqual(r.returncode, 0, salida[-4000:])


class PosesPorEscena(Base):
    def setUp(self):
        super().setUp()
        self.pj["poses"][1]["nombre"] = "saluda"
        self.pj["poses"][1]["archivo"] = "poses/saluda.svg"
        self.guardar_personaje()
        escribir("personajes/luna/poses/saluda.svg")
        for n in range(1, 6):
            self.escena(n)
        self.guion(5)

    def guion(self, cuantas):
        escribir("videos/demo/guion.md", "".join(
            f"## Escena {n}\nTexto {n}\n\n" for n in range(1, cuantas + 1)))

    def poses_html(self):
        return re.findall(r'<img id="[^"]*" class="clip pose" src="([^"]*)"', self.html())

    def test_pose_elegida_solo_en_su_escena(self):
        self.config(escenas={"3": {"pose": "saluda"}})
        code, out, err = self.armar()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.poses_html(), [
            "personaje/poses/frente.svg", "personaje/poses/frente.svg",
            "personaje/poses/saluda.svg", "personaje/poses/frente.svg",
            "personaje/poses/frente.svg"])

    def test_pose_inexistente(self):
        self.config(escenas={"3": {"pose": "baila"}})
        err = self.assertFalla()
        self.assertEqual(
            err,
            "La escena 3 pide la pose baila, que no existe en el personaje"
            " luna. Poses: frente, saluda\n")
        for ingles in ENGLISH_ARGPARSE:
            self.assertNotIn(ingles, err)

    def test_escena_inexistente(self):
        self.config(escenas={"7": {"pose": "saluda"}})
        err = self.assertFalla()
        self.assertEqual(
            err, "config.json menciona la escena 7, pero guion.md tiene 5"
            " escenas\n")

    def test_vacio_equivale_a_sin_clave_y_no_lee_guion(self):
        os.remove("videos/demo/guion.md")
        self.assertEqual(self.armar()[0], 0)
        sin = self.html()
        self.config(escenas={})
        self.assertEqual(self.armar()[0], 0)
        self.assertEqual(self.html(), sin)

    def test_guion_ausente_con_escenas(self):
        os.remove("videos/demo/guion.md")
        self.config(escenas={"1": {"pose": "saluda"}})
        self.assertFalla("Falta guion.md")

    def test_orden_escena_antes_que_pose(self):
        self.config(escenas={"7": {"pose": "saluda"}, "3": {"pose": "baila"}})
        err = self.assertFalla()
        self.assertIn("menciona la escena 7", err)

    def test_orden_numerico(self):
        for n in range(6, 11):
            self.escena(n)
        self.guion(10)
        self.config(escenas={"12": {"pose": "saluda"},
                             "11": {"pose": "saluda"}})
        self.assertIn("menciona la escena 11", self.assertFalla())
        self.config(escenas={"10": {"pose": "baila"}, "9": {"pose": "baila"}})
        self.assertIn("La escena 9 pide", self.assertFalla())

    def test_formas_invalidas(self):
        obj = 'El "escenas" de config.json debe ser un objeto'
        casos = [([], obj), ("x", obj), (3, obj), (None, obj)]
        for clave in ("x", "", "0", "-1", "03", " 3", "3\u0000"):
            casos.append(({clave: {"pose": "saluda"}},
                          "no es un número de escena"))
        for entrada in ([], "saluda", {}, {"otra": 1}):
            casos.append(({"3": entrada},
                          'La escena 3 de config.json debe ser un objeto con'
                          ' "pose"; corrígelo'))
        for pose in (1, "", "a\u0000b", None):
            casos.append(({"3": {"pose": pose}},
                          "La pose de la escena 3 debe ser un texto no vacío;"
                          " corrígelo en config.json"))
        for escenas, texto in casos:
            with self.subTest(escenas=escenas):
                self.config(escenas=escenas)
                self.assertFalla(texto)

    def test_clave_larga_sin_traceback(self):
        for clave in ("9" * 5000, "1" * 7):
            with self.subTest(digitos=len(clave)):
                self.config(escenas={clave: {"pose": "saluda"}})
                err = self.assertFalla("no es un número de escena")
                self.assertNotIn("Traceback", err)
                self.assertLess(len(err), 200)

    def test_clave_en_el_limite_es_numero_de_escena(self):
        self.config(escenas={"999999": {"pose": "saluda"}})
        self.assertIn("menciona la escena 999999", self.assertFalla())

    def test_forma_antes_que_escena_inexistente(self):
        self.config(escenas={"7": {"pose": "saluda"}, "3": "x"})
        self.assertIn('La escena 3 de config.json debe ser un objeto',
                      self.assertFalla())
        self.config(escenas={"7": {"pose": "saluda"}, "3": {"pose": 1}})
        self.assertIn("La pose de la escena 3", self.assertFalla())

    def test_pose_con_control_se_muestra_escapada(self):
        self.config(escenas={"3": {"pose": "a\nb"}})
        err = self.assertFalla()
        self.assertEqual(
            err,
            "La escena 3 pide la pose 'a\\nb', que no existe en el personaje"
            " luna. Poses: frente, saluda\n")

    def test_claves_extra_se_ignoran(self):
        self.config(escenas={"3": {"pose": "saluda", "otra": 1}})
        self.assertEqual(self.armar()[0], 0)


class GestosPorEscena(Base):
    POSE = ('<svg xmlns="http://www.w3.org/2000/svg" width="{}"'
            ' height="{}"/>')
    CADA = ('"cada" del gesto de la escena 1 debe estar entre 0,1 y 2'
            " segundos\n")

    def setUp(self):
        super().setUp()
        self.pj["poses"][1]["nombre"] = "saluda"
        self.pj["poses"][1]["archivo"] = "poses/saluda.svg"
        self.pj["poses"].append(
            {"nombre": "saluda-2", "archivo": "poses/saluda-2.svg",
             "boca": {"x": 5, "y": 6, "escala": 1.5},
             "ojos": {"x": 7, "y": 8}})
        self.guardar_personaje()
        escribir("personajes/luna/poses/saluda.svg")
        escribir("personajes/luna/poses/saluda-2.svg")
        for n in range(1, 6):
            self.escena(n)
        escribir("videos/demo/guion.md", "".join(
            f"## Escena {n}\nTexto {n}\n\n" for n in range(1, 6)))
        escribir("videos/demo/apoyo/bandeja.png", "PNGDATA")

    def ok(self, gesto=None, **escena):
        if gesto is not None:
            escena["gesto"] = gesto
        self.config(escenas={"1": escena})
        code, out, err = self.armar()
        self.assertEqual((code, err), (0, ""))
        return self.html()

    def poses(self, doc):
        return re.findall(
            r'<img id="[^"]*" class="clip pose" src="([^"]*)" alt=""'
            r'(?: style="([^"]*)")? data-start="([^"]*)"'
            r' data-duration="([^"]*)" data-track-index="0">', doc)

    def fin_escena_1(self):
        self.config(escenas={})
        self.assertEqual(self.armar()[0], 0)
        return float(self.poses(self.html())[1][2])

    def de_escena_1(self, doc):
        fin = self.fin_escena_1()
        return [p for p in self.poses(doc) if float(p[2]) < fin - 0.0005]

    def test_alterna_cada_04(self):
        doc = self.ok(["saluda", "saluda-2"], cada=0.4)
        tramos = self.de_escena_1(doc)
        fin = self.fin_escena_1()
        self.assertGreaterEqual(len(tramos), 4)
        for k, (src, _, ini, dur) in enumerate(tramos):
            self.assertEqual(
                src, "personaje/poses/saluda.svg" if k % 2 == 0
                else "personaje/poses/saluda-2.svg")
            self.assertAlmostEqual(float(ini), 0.4 * k, delta=0.0011)
            self.assertAlmostEqual(
                float(dur), min(0.4, fin - 0.4 * k), delta=0.0011)

    def test_cada_por_defecto_es_medio_segundo(self):
        doc = self.ok(["saluda", "saluda-2"])
        tramos = self.de_escena_1(doc)
        for k, (_, _, ini, _) in enumerate(tramos):
            self.assertAlmostEqual(float(ini), 0.5 * k, delta=0.0011)
        self.assertEqual(tramos[0][3], "0.500")

    def test_ciclo_de_tres_poses(self):
        doc = self.ok(["saluda", "saluda-2", "frente"], cada=0.5)
        nombres = [t[0].rsplit("/", 1)[1] for t in self.de_escena_1(doc)]
        self.assertEqual(
            nombres[:5], ["saluda.svg", "saluda-2.svg", "frente.svg",
                          "saluda.svg", "saluda-2.svg"])

    def test_tramos_contiguos_sin_solape(self):
        doc = self.ok(["saluda", "saluda-2"], cada=0.4)
        tramos = self.de_escena_1(doc)
        fin = self.fin_escena_1()
        for (_, _, i1, d1), (_, _, i2, _) in zip(tramos, tramos[1:]):
            self.assertAlmostEqual(float(i1) + float(d1), float(i2),
                                   delta=0.0011)
        ultimo = tramos[-1]
        self.assertAlmostEqual(float(ultimo[2]) + float(ultimo[3]), fin,
                               delta=0.0011)

    def test_errores_del_issue(self):
        casos = [
            ({"gesto": ["saluda", "baila"]},
             "El gesto de la escena 1 usa la pose baila, que no existe en el"
             " personaje luna. Poses: frente, saluda, saluda-2\n"),
            ({"gesto": ["saluda"]},
             "El gesto de la escena 1 necesita al menos 2 poses\n"),
            ({"gesto": []},
             "El gesto de la escena 1 necesita al menos 2 poses\n"),
            ({"pose": "saluda", "gesto": ["saluda", "saluda-2"]},
             'La escena 1 tiene "pose" y "gesto": usa solo uno\n'),
            ({"pose": "saluda", "gesto": 5},
             'La escena 1 tiene "pose" y "gesto": usa solo uno\n'),
        ]
        for entrada, mensaje in casos:
            with self.subTest(entrada=entrada):
                self.config(escenas={"1": entrada})
                self.assertEqual(self.assertFalla(), mensaje)
        for cada in (0.0999, 2.001, 0, -1, "0.5", True, False, None, [0.5],
                     {}):
            with self.subTest(cada=cada):
                self.config(escenas={"1": {
                    "gesto": ["saluda", "saluda-2"], "cada": cada}})
                self.assertEqual(self.assertFalla(), self.CADA)

    def test_cada_no_finito(self):
        for texto in ("NaN", "Infinity", "-Infinity", "1e999"):
            with self.subTest(texto=texto):
                escribir("videos/demo/config.json",
                         '{"personaje": "luna", "movimiento": false,'
                         ' "escenas": {"1": {"gesto": ["saluda", "saluda-2"],'
                         f' "cada": {texto}}}}}}}')
                self.assertEqual(self.assertFalla(), self.CADA)

    def test_limites_de_cada(self):
        for cada in (0.1, 2, 2.0, 1):
            with self.subTest(cada=cada):
                self.ok(["saluda", "saluda-2"], cada=cada)

    def test_gesto_mal_formado(self):
        mensaje = ("El gesto de la escena 1 debe ser una lista de nombres de"
                   " pose; corrígelo en config.json\n")
        for gesto in ("saluda", 5, None, {}, ["saluda", 1], ["saluda", ""],
                      ["saluda", "a\0b"], ["saluda", None]):
            with self.subTest(gesto=gesto):
                self.config(escenas={"1": {"gesto": gesto}})
                self.assertEqual(self.assertFalla(), mensaje)

    def test_cada_sin_gesto_se_ignora(self):
        self.config(escenas={"1": {"pose": "saluda", "cada": "x"}})
        self.assertEqual(self.armar()[0], 0)

    def test_orden_de_las_comprobaciones(self):
        self.config(escenas={"1": {"gesto": "x", "cada": 9}})
        self.assertIn("lista de nombres de pose", self.assertFalla())
        self.config(escenas={"1": {"gesto": ["saluda"], "cada": 9}})
        self.assertIn("al menos 2 poses", self.assertFalla())
        self.config(escenas={"1": {"gesto": ["saluda", "baila"],
                                   "cada": 9}})
        self.assertEqual(self.assertFalla(), self.CADA)
        # shape errors of every scene come before existence errors
        self.config(escenas={"1": {"gesto": ["saluda", "baila"]},
                             "2": {"gesto": ["saluda"]}})
        self.assertEqual(
            self.assertFalla(),
            "El gesto de la escena 2 necesita al menos 2 poses\n")

    def test_escena_inexistente_antes_que_pose(self):
        self.config(escenas={"7": {"gesto": ["saluda", "saluda-2"]},
                             "1": {"gesto": ["saluda", "baila"]}})
        self.assertEqual(
            self.assertFalla(),
            "config.json menciona la escena 7, pero guion.md tiene 5"
            " escenas\n")

    def test_solo_gesto_y_gesto_con_imagen_son_validos(self):
        self.ok(["saluda", "saluda-2"])
        self.ok(["saluda", "saluda-2"], imagen="apoyo/bandeja.png")

    def test_entrada_sin_pose_imagen_ni_gesto(self):
        self.config(escenas={"1": {"otra": 1}})
        self.assertEqual(
            self.assertFalla(),
            'La escena 1 de config.json debe ser un objeto con "pose";'
            " corrígelo\n")

    def test_nombres_hostiles_en_el_mensaje(self):
        self.config(escenas={"1": {"gesto": ["saluda", "a\nb"]}})
        self.assertEqual(
            self.assertFalla(),
            "El gesto de la escena 1 usa la pose 'a\\nb', que no existe en el"
            " personaje luna. Poses: frente, saluda, saluda-2\n")
        self.config(escenas={"1": {"gesto": ["saluda", "x" * 5000]}})
        err = self.assertFalla()
        self.assertLess(len(err), 300)
        self.assertEqual(err.count("\n"), 1)

    def test_error_no_toca_el_index_previo(self):
        self.ok(["saluda", "saluda-2"])
        previo = self.html()
        self.config(escenas={"1": {"gesto": ["saluda", "baila"]}})
        code, out, err = self.armar()
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("El gesto de la escena 1 usa"))
        self.assertEqual(self.html(), previo)

    def test_ojos_rotos_en_la_segunda_pose(self):
        self.pj["poses"][2]["ojos"] = "roto"
        self.guardar_personaje()
        self.config(escenas={"1": {"gesto": ["saluda", "saluda-2"]}})
        self.assertFalla("no sirve para animar al personaje")

    def test_caja_invalida_en_cualquier_pose_del_gesto(self):
        self.pj["poses"][2]["caja"] = {"x": -1, "y": 0, "ancho": 5, "alto": 5}
        self.guardar_personaje()
        self.config(escenas={"1": {"gesto": ["saluda", "saluda-2"]}})
        self.assertEqual(self.armar()[0], 0)  # no movement, no image
        os.remove("videos/demo/index.html")
        self.config(escenas={"1": {"gesto": ["saluda", "saluda-2"],
                                   "imagen": "apoyo/bandeja.png"}})
        self.assertEqual(
            self.assertFalla(),
            "La caja de la pose saluda-2 de personaje.json no es válida:"
            " ejecuta atta-video personaje validar\n")

    def clips(self, doc, clase):
        return [(e, float(i), float(d)) for e, i, d in re.findall(
            rf'class="clip {clase}" src="[^"]*" alt="" style="([^"]*)"'
            r' data-start="([^"]*)" data-duration="([^"]*)"', doc)]

    def en(self, doc, clase, t):
        (estilo,) = [e for e, i, d in self.clips(doc, clase)
                     if i - 0.0006 <= t < i + d - 0.0006]
        return estilo

    def test_boca_y_ojos_siguen_la_pose_visible(self):
        escribir("personajes/luna/poses/saluda.svg", self.POSE.format(540, 960))
        escribir("personajes/luna/poses/saluda-2.svg",
                 self.POSE.format(2160, 1920))
        doc = self.ok(["saluda", "saluda-2"], cada=0.6)
        solas = {p: self.ok(pose=p) for p in ("saluda", "saluda-2")}
        # mouth: A at 0.1-0.5 (saluda), U at 0.7-1.2 (saluda-2 from 0.6)
        self.assertEqual(self.en(doc, "boca", 0.2),
                         self.en(solas["saluda"], "boca", 0.2))
        self.assertEqual(self.en(doc, "boca", 0.8),
                         self.en(solas["saluda-2"], "boca", 0.8))
        self.assertNotEqual(self.en(doc, "boca", 0.2),
                            self.en(doc, "boca", 0.8))
        # eyes: the blink at 2.0 s falls in the pose that starts at 1.8 s
        self.assertEqual(self.en(doc, "ojos", 2.05),
                         self.en(solas["saluda-2"], "ojos", 2.05))
        self.assertNotEqual(self.en(solas["saluda"], "ojos", 2.05),
                            self.en(solas["saluda-2"], "ojos", 2.05))

    def test_boca_se_parte_en_el_cambio_de_pose(self):
        # the mouth key is silencio on both sides of 0.5 s: only the pose
        # change (cada 0.5) may split the clip
        doc = self.ok(["saluda", "saluda-2"], cada=0.5)
        inicios = [i for _, i, _ in self.clips(doc, "boca")]
        self.assertIn(0.5, [round(i, 3) for i in inicios])

    def test_con_imagen_cada_pose_usa_su_caja(self):
        for pose in ("saluda", "saluda-2"):
            escribir(f"personajes/luna/poses/{pose}.svg",
                     self.POSE.format(1080, 1920))
        escribir_bytes("videos/demo/apoyo/bandeja.png", png(780, 1688))
        self.pj["poses"][1]["caja"] = {"x": 300, "y": 400, "ancho": 520,
                                       "alto": 860}
        self.pj["poses"][2]["caja"] = {"x": 100, "y": 200, "ancho": 800,
                                       "alto": 1400}
        self.guardar_personaje()
        doc = self.ok(["saluda", "saluda-2"], cada=0.5,
                      imagen="apoyo/bandeja.png")
        estilos = {}
        for pose in ("saluda", "saluda-2"):
            solo = self.ok(pose=pose, imagen="apoyo/bandeja.png")
            estilos[pose] = re.search(
                rf'class="clip pose" src="personaje/poses/{pose}.svg" alt=""'
                r' style="([^"]*)"', solo).group(1)
            self.assertIn(
                f'src="personaje/poses/{pose}.svg" alt=""'
                f' style="{estilos[pose]}"', doc)
            self.assertEqual(
                self.en(doc, "boca", 0.2 if pose == "saluda" else 0.8),
                self.en(solo, "boca", 0.2 if pose == "saluda" else 0.8))
        self.assertNotEqual(estilos["saluda"], estilos["saluda-2"])

    def cuerpos(self, doc):
        return re.findall(
            r'<div id="[^"]*" class="clip cuerpo" style="transform-origin:'
            r'([-\d.]+)px ([-\d.]+)px;animation:(cuerpo-\d+)', doc)

    def test_movimiento_un_cuerpo_con_origen_de_la_primera_pose(self):
        self.MOVIMIENTO = True
        escribir("personajes/luna/poses/saluda.svg", self.POSE.format(1080, 1920))
        escribir("personajes/luna/poses/saluda-2.svg",
                 self.POSE.format(1080, 960))
        doc = self.ok(["saluda", "saluda-2"])
        self.assertEqual(doc.count("@keyframes cuerpo-0 "), 1)
        solo = self.cuerpos(self.ok(pose="saluda"))
        doc = self.ok(["saluda", "saluda-2"])
        self.assertEqual(len(self.cuerpos(doc)), len(solo))
        self.assertGreaterEqual(len(self.de_escena_1(doc)), 4)
        origen = self.cuerpos(doc)[0]
        self.assertEqual(solo[0], origen)
        self.assertNotEqual(
            self.cuerpos(self.ok(pose="saluda-2"))[0], origen)
        self.MOVIMIENTO = False
        self.assertNotIn("cuerpo", self.ok(["saluda", "saluda-2"]))

    def test_escenas_sin_gesto_no_cambian(self):
        self.config(escenas={"2": {"pose": "saluda"}})
        self.assertEqual(self.armar()[0], 0)
        sin = self.html()
        fin = self.fin_escena_1()
        self.config(escenas={"2": {"pose": "saluda"},
                             "1": {"gesto": ["saluda", "saluda-2"]}})
        self.assertEqual(self.armar()[0], 0)
        con = self.html()

        def resto(texto):
            salida = []
            for linea in texto.splitlines():
                m = re.search(r'data-start="([\d.]+)"', linea)
                if m and float(m.group(1)) < fin - 0.0005:
                    continue
                salida.append(re.sub(r' id="clip-\d+"', "", linea))
            return salida

        self.assertEqual(resto(con), resto(sin))

    def test_gesto_con_pose_girada_gira_solo_sus_tramos(self):
        self.pj["poses"][2]["boca"].update({"rotacion": -8, "escala_x": 0.9})
        self.pj["poses"][2]["ojos"]["rotacion"] = 5
        self.guardar_personaje()
        doc = self.ok(["saluda", "saluda-2"], cada=0.4)
        fin = self.fin_escena_1()
        tramos = [(float(ini), float(ini) + float(dur), src)
                  for src, _, ini, dur in self.poses(doc)
                  if float(ini) < fin - 0.0005]

        def pose_en(t):
            for ini, fn, src in tramos:
                if ini - 0.0005 <= t < fn - 0.0005:
                    return src.rsplit("/", 1)[1]
            self.fail(f"sin pose en {t}")

        vistas = {"saluda.svg": set(), "saluda-2.svg": set()}
        for clase, girada, recta in (
            ("boca", "transform:translate(-50%,-50%) rotate(-8deg)"
                     " scale(1.350, 1.500)",
             "transform:translate(-50%,-50%) scale(1.000)"),
            ("ojos", "transform:translate(-50%,-50%) rotate(5deg)",
             "transform:translate(-50%,-50%)"),
        ):
            clips = re.findall(
                rf'class="clip {clase}" src="[^"]*" alt="" style="([^"]*)"'
                r' data-start="([^"]*)"', doc)
            for estilo, ini in clips:
                if float(ini) >= fin - 0.0005:
                    continue
                pose = pose_en(float(ini))
                vistas[pose].add(clase)
                transform = estilo.split(";")[-1]
                self.assertEqual(
                    transform,
                    girada if pose == "saluda-2.svg" else recta,
                    (clase, ini, pose))
        # Closed eyes only show while blinking, so only the turned pose is
        # required to have them in this scene.
        self.assertIn("boca", vistas["saluda.svg"])
        self.assertEqual(vistas["saluda-2.svg"], {"boca", "ojos"})

    def test_hyperframes_check_gesto_imagen_y_movimiento(self):
        self.MOVIMIENTO = True
        for n in (3, 4, 5):
            for sufijo in (".json", ".bocas.json", ".mp3"):
                os.remove(f"videos/demo/voz/escena-{n}{sufijo}")
        escribir("videos/demo/guion.md", "".join(
            f"## Escena {n}\nTexto {n}\n\n" for n in (1, 2)))
        escribir_bytes("videos/demo/apoyo/bandeja.png", png(780, 1688))
        self.config(escenas={"1": {"gesto": ["saluda", "saluda-2"],
                                   "cada": 0.4,
                                   "imagen": "apoyo/bandeja.png"}})
        comprobar_hyperframes(self)


class ImagenPorEscena(Base):
    # support image of unreadable size: 972x1056 box at left 54, top 60
    EST = ("position:absolute;left:54px;top:60px;width:972px;height:1056px;"
           "object-fit:contain")
    # PNG 780x1688: 487.962 x 1056 at left 296.019; free space 1156..SUB
    EST_PNG = ("position:absolute;left:296.019px;top:60.000px;"
               "width:487.962px;height:1056.000px;object-fit:contain")
    SUB = 1518.4

    def setUp(self):
        super().setUp()
        self.pj["poses"][1]["nombre"] = "saluda"
        self.pj["poses"][1]["archivo"] = "poses/saluda.svg"
        self.guardar_personaje()
        escribir("personajes/luna/poses/saluda.svg")
        for n in range(1, 4):
            self.escena(n)
        escribir("videos/demo/guion.md", "".join(
            f"## Escena {n}\nTexto {n}\n\n" for n in range(1, 4)))
        escribir("videos/demo/apoyo/bandeja.png", "PNGDATA")

    def ok(self, **escenas):
        self.config(escenas=escenas)
        code, out, err = self.armar()
        self.assertEqual((code, err), (0, ""))
        return self.html()

    def apoyos(self, doc):
        return re.findall(r'<img id="([^"]*)" class="clip apoyo" src="([^"]*)"'
                          r' alt="" style="([^"]*)" data-start="([^"]*)"'
                          r' data-duration="([^"]*)" data-track-index="6">', doc)

    def inicio2(self, sin):
        m = re.findall(r'class="clip pose"[^>]*data-start="([^"]*)"'
                       r' data-duration="([^"]*)"', sin)
        return m[1]

    def test_feliz(self):
        sin = self.ok()
        doc = self.ok(**{"2": {"imagen": "apoyo/bandeja.png"}})
        inicio, dur = self.inicio2(sin)
        apoyos = self.apoyos(doc)
        self.assertEqual(len(apoyos), 1)
        _, src, estilo, ini, d = apoyos[0]
        self.assertEqual(
            (src, estilo, ini, d),
            ("personaje/_apoyo/escena-2.png", self.EST, inicio, dur))
        # pose of unreadable size = 1080x1920; the image is assumed 1056 high
        y0 = 60 + 1056 + 40
        f = (self.SUB - y0) / 1920
        yc = (y0 + self.SUB) / 2
        self.assertPose(doc, inicio, dur,
                        (540 - 540 * f, yc - 960 * f, 1080 * f, 1920 * f))
        x, y, e = self.bocas(sin, inicio)[0]
        bx, by, be = self.bocas(doc, inicio)[0]
        self.assertAlmostEqual(bx, 540 + (x - 540) * f, delta=0.001)
        self.assertAlmostEqual(by, yc + (y - 960) * f, delta=0.001)
        self.assertAlmostEqual(be, e * f, delta=0.001)
        # the other scenes and the rest of the clips do not change
        def en_escena(l):
            m = re.search(r'<img .*data-start="([^"]*)"', l)
            return bool(m) and float(inicio) <= float(m.group(1)) < (
                float(inicio) + float(dur) - 0.0005)

        reducidas = lambda t: [
            re.sub(r' id="clip-\d+"', "", l) for l in t.splitlines()
            if not en_escena(l)]
        self.assertEqual(reducidas(doc), reducidas(sin))
        with open("videos/demo/personaje/_apoyo/escena-2.png") as f:
            self.assertEqual(f.read(), "PNGDATA")
        ids = re.findall(r' id="([^"]*)"', doc)
        self.assertEqual(len(ids), len(set(ids)))

    def test_ojos_reducidos(self):
        # a short scene 1 puts the first blink (t=2.0 s) inside scene 2
        self.escena(1, palabras=[{"palabra": "Hola", "inicio": 0.1,
                                  "fin": 0.5}])
        sin = self.ok()
        doc = self.ok(**{"2": {"imagen": "apoyo/bandeja.png"}})
        busca = lambda t: re.findall(
            r'class="clip ojos" src="[^"]*" alt="" style="([^"]*)"', t)
        normal = "left:30.000px;top:40.000px;transform:translate(-50%,-50%)"
        self.assertEqual(busca(sin), [normal])
        f = (self.SUB - 1156) / 1920
        yc = (1156 + self.SUB) / 2
        (estilo,) = busca(doc)
        m = re.fullmatch(
            r"left:([\d.]+)px;top:([\d.]+)px;"
            r"transform:translate\(-50%,-50%\) scale\(([\d.]+)\)", estilo)
        self.assertIsNotNone(m, estilo)
        esperado = (540 + (30 - 540) * f, yc + (40 - 960) * f, f)
        for obtenido, valor in zip(map(float, m.groups()), esperado):
            self.assertAlmostEqual(obtenido, valor, delta=0.001)

    # helpers for the layout tests below
    def bocas(self, doc, inicio):
        return [tuple(float(v) for v in m) for m in re.findall(
            r'class="clip boca" src="[^"]*" alt="" style="left:([-\d.]+)px;'
            r'top:([-\d.]+)px;transform:translate\(-50%,-50%\) scale\(([\d.]+)\)"'
            rf' data-start="{inicio}"', doc)]

    def assertPose(self, doc, inicio, dur, esperado):
        m = re.search(
            r'class="clip pose" src="personaje/poses/frente.svg" alt=""'
            r' style="left:([-\d.]+)px;top:([-\d.]+)px;width:([\d.]+)px;'
            r'height:([\d.]+)px;object-fit:contain"'
            rf' data-start="{inicio}" data-duration="{dur}"'
            r' data-track-index="0">', doc)
        self.assertIsNotNone(m)
        for obtenido, valor in zip(map(float, m.groups()), esperado):
            self.assertAlmostEqual(obtenido, valor, delta=0.001)

    def png_apoyo(self, ancho, alto, nombre="bandeja.png"):
        escribir_bytes(f"videos/demo/apoyo/{nombre}", png(ancho, alto))

    def pose_legible(self, caja=None):
        escribir("personajes/luna/poses/frente.svg",
                 '<svg xmlns="http://www.w3.org/2000/svg" width="1080"'
                 ' height="1920"/>')
        if caja is not None:
            self.pj["poses"][0]["caja"] = caja
            self.guardar_personaje()

    def test_imagen_vertical_se_dibuja_grande(self):
        self.png_apoyo(780, 1688)
        doc = self.ok(**{"2": {"imagen": "apoyo/bandeja.png"}})
        self.assertEqual(self.apoyos(doc)[0][2], self.EST_PNG)

    def test_imagen_ancha_queda_centrada(self):
        self.png_apoyo(2000, 500)
        doc = self.ok(**{"2": {"imagen": "apoyo/bandeja.png"}})
        self.assertEqual(
            self.apoyos(doc)[0][2],
            "position:absolute;left:54.000px;top:60.000px;width:972.000px;"
            "height:243.000px;object-fit:contain")
        # the character gets the larger free space: 60+243+40 .. SUB
        self.pose_legible()
        sin = self.ok()
        inicio, dur = self.inicio2(sin)
        doc = self.ok(**{"2": {"imagen": "apoyo/bandeja.png"}})
        y0 = 343
        f = min(1080 / 1080, (self.SUB - y0) / 1920)
        yc = (y0 + self.SUB) / 2
        self.assertPose(doc, inicio, dur,
                        (540 - 540 * f, yc - 960 * f, 1080 * f, 1920 * f))

    def test_sin_caja_usa_el_lienzo_completo(self):
        self.png_apoyo(780, 1688)
        self.pose_legible()
        sin = self.ok()
        inicio, dur = self.inicio2(sin)
        doc = self.ok(**{"2": {"imagen": "apoyo/bandeja.png"}})
        f = (self.SUB - 1156) / 1920
        yc = (1156 + self.SUB) / 2
        self.assertPose(doc, inicio, dur,
                        (540 - 540 * f, yc - 960 * f, 1080 * f, 1920 * f))

    def test_con_caja_se_escala_la_caja(self):
        self.png_apoyo(780, 1688)
        self.pose_legible({"x": 300, "y": 400, "ancho": 520, "alto": 860})
        sin = self.ok()
        inicio, dur = self.inicio2(sin)
        doc = self.ok(**{"2": {"imagen": "apoyo/bandeja.png"}})
        h = self.SUB - 1156
        f = min(1080 / 520, h / 860)
        self.assertAlmostEqual(f, 0.4214, delta=0.0001)
        cx, cy, yc = 560, 830, (1156 + self.SUB) / 2
        self.assertPose(doc, inicio, dur,
                        (540 - cx * f, yc - cy * f, 1080 * f, 1920 * f))
        x, y, e = self.bocas(sin, inicio)[0]
        bx, by, be = self.bocas(doc, inicio)[0]
        self.assertAlmostEqual(bx, 540 + (x - cx) * f, delta=0.001)
        self.assertAlmostEqual(by, yc + (y - cy) * f, delta=0.001)
        self.assertAlmostEqual(be, e * f, delta=0.001)
        # the box fills the free height: it sits 40 px under the image
        self.assertAlmostEqual(yc - 860 * f / 2, 1156, delta=0.001)

    def test_ojos_con_caja(self):
        self.escena(1, palabras=[{"palabra": "Hola", "inicio": 0.1,
                                  "fin": 0.5}])
        self.png_apoyo(780, 1688)
        self.pose_legible({"x": 300, "y": 400, "ancho": 520, "alto": 860})
        doc = self.ok(**{"2": {"imagen": "apoyo/bandeja.png"}})
        (estilo,) = re.findall(
            r'class="clip ojos" src="[^"]*" alt="" style="([^"]*)"', doc)
        f = (self.SUB - 1156) / 860
        yc = (1156 + self.SUB) / 2
        m = re.fullmatch(
            r"left:([-\d.]+)px;top:([-\d.]+)px;"
            r"transform:translate\(-50%,-50%\) scale\(([\d.]+)\)", estilo)
        self.assertIsNotNone(m, estilo)
        esperado = (540 + (30 - 560) * f, yc + (40 - 830) * f, f)
        for obtenido, valor in zip(map(float, m.groups()), esperado):
            self.assertAlmostEqual(obtenido, valor, delta=0.001)

    def test_caja_ancha_limita_por_el_ancho(self):
        self.png_apoyo(780, 1688)
        self.pose_legible({"x": 0, "y": 0, "ancho": 1080, "alto": 100})
        sin = self.ok()
        inicio, dur = self.inicio2(sin)
        doc = self.ok(**{"2": {"imagen": "apoyo/bandeja.png"}})
        f = min(1080 / 1080, (self.SUB - 1156) / 100)
        self.assertEqual(f, 1.0)
        yc = (1156 + self.SUB) / 2
        self.assertPose(doc, inicio, dur,
                        (0, yc - 50, 1080, 1920))

    def test_caja_mal_formada_falla_sin_escribir(self):
        self.pj["poses"][0]["caja"] = {"x": -1, "y": 0, "ancho": 5, "alto": 5}
        self.guardar_personaje()
        self.config(escenas={"2": {"imagen": "apoyo/bandeja.png"}})
        err = self.assertFalla()
        self.assertEqual(
            err,
            "La caja de la pose frente de personaje.json no es válida:"
            " ejecuta atta-video personaje validar\n")

    def test_caja_mal_formada_sin_imagen_se_ignora(self):
        self.pj["poses"][0]["caja"] = {"x": -1, "y": 0, "ancho": 5, "alto": 5}
        self.guardar_personaje()
        con_caja = self.ok()
        del self.pj["poses"][0]["caja"]
        self.guardar_personaje()
        self.assertEqual(con_caja, self.ok())

    def test_nombre_de_pose_con_control_se_muestra_escapado(self):
        self.pj["poses"][0]["nombre"] = "fr\nente"
        self.pj["poses"][0]["caja"] = {"x": -1, "y": 0, "ancho": 5, "alto": 5}
        self.guardar_personaje()
        self.config(escenas={"2": {"imagen": "apoyo/bandeja.png"}})
        err = self.assertFalla()
        self.assertEqual(
            err,
            "La caja de la pose 'fr\\nente' de personaje.json no es válida:"
            " ejecuta atta-video personaje validar\n")

    def test_imagen_sin_tamano_usa_la_caja_por_defecto(self):
        for nombre in ("a.jpg", "a.svg"):
            with self.subTest(nombre=nombre):
                escribir(f"videos/demo/apoyo/{nombre}", "x")
                doc = self.ok(**{"2": {"imagen": f"apoyo/{nombre}"}})
                self.assertEqual(self.apoyos(doc)[0][2], self.EST)

    def test_sin_imagen_no_deja_rastro(self):
        sin = self.ok()
        self.assertNotIn("apoyo", sin)
        self.assertNotIn("left:270px", sin)
        self.assertFalse(os.path.exists("videos/demo/personaje/_apoyo"))
        con = self.ok(**{"3": {"pose": "saluda"}})
        self.assertNotIn("apoyo", con)
        self.assertNotIn("left:270px", con)

    def test_pose_mas_imagen(self):
        doc = self.ok(**{"3": {"pose": "saluda", "imagen": "apoyo/bandeja.png"}})
        self.assertIn('src="personaje/poses/saluda.svg" alt=""'
                      ' style="left:', doc)
        self.assertEqual(len(self.apoyos(doc)), 1)
        self.assertIn("personaje/_apoyo/escena-3.png", doc)

    def test_solo_imagen_usa_la_primera_pose(self):
        doc = self.ok(**{"2": {"imagen": "apoyo/bandeja.png"}})
        self.assertNotIn("saluda", doc)

    def test_reemplaza_y_quita(self):
        self.ok(**{"2": {"imagen": "apoyo/bandeja.png"}})
        escribir("videos/demo/apoyo/otra.jpg", "JPGDATA")
        self.ok(**{"2": {"imagen": "apoyo/otra.jpg"}})
        self.assertEqual(os.listdir("videos/demo/personaje/_apoyo"),
                         ["escena-2.jpg"])
        self.ok()
        self.assertFalse(os.path.exists("videos/demo/personaje/_apoyo"))

    def test_extensiones_aceptadas(self):
        for nombre, ext in (("a.PNG", "png"), ("a.jpg", "jpg"),
                            ("a.jpeg", "jpeg"), ("a.svg", "svg")):
            with self.subTest(nombre=nombre):
                escribir(f"videos/demo/apoyo/{nombre}")
                doc = self.ok(**{"2": {"imagen": f"apoyo/{nombre}"}})
                self.assertIn(f"personaje/_apoyo/escena-2.{ext}", doc)
                self.assertTrue(os.path.isfile(
                    f"videos/demo/personaje/_apoyo/escena-2.{ext}"))

    def falla(self, escenas, texto):
        self.config(escenas=escenas)
        err = self.assertFalla()
        self.assertEqual(err, texto + "\n")
        return err

    def no_existe(self, ruta):
        return (f"La imagen de la escena 2 ({ruta}) no existe en"
                " videos/demo")

    def contencion(self, ruta):
        return (f"La imagen de la escena 2 ({ruta}) debe estar dentro de"
                " videos/demo: usa una ruta relativa a esa carpeta")

    def test_inexistente(self):
        self.falla({"2": {"imagen": "apoyo/falta.png"}},
                   self.no_existe("apoyo/falta.png"))

    def test_carpeta_en_lugar_de_archivo(self):
        os.makedirs("videos/demo/apoyo/dir.png")
        self.falla({"2": {"imagen": "apoyo/dir.png"}},
                   self.no_existe("apoyo/dir.png"))

    def test_formato(self):
        for nombre in ("a.gif", "sinext", "a.png.txt"):
            escribir(f"videos/demo/apoyo/{nombre}")
            with self.subTest(nombre=nombre):
                self.falla({"2": {"imagen": f"apoyo/{nombre}"}},
                           "La imagen de la escena 2 debe ser PNG, JPG o SVG")

    def test_contencion(self):
        escribir("fuera.png")
        escribir("videos/demo/b.png")
        os.symlink(os.path.abspath("fuera.png"), "videos/demo/enlace.png")
        for ruta in ("../fuera.png", "a/../b.png", "a\\..\\b.png",
                     "enlace.png"):
            with self.subTest(ruta=ruta):
                self.falla({"2": {"imagen": ruta}}, self.contencion(ruta))
        absoluta = os.path.abspath("fuera.png")
        self.falla({"2": {"imagen": absoluta}},
                   self.contencion(absoluta[:20] + "…"))
        self.assertTrue(os.path.exists("fuera.png"))

    def test_dentro_de_personaje(self):
        escribir("videos/demo/personaje/x.png")
        self.falla({"2": {"imagen": "personaje/x.png"}},
                   self.contencion("personaje/x.png"))

    def test_forma(self):
        texto = ("La imagen de la escena 2 debe ser un texto no vacío;"
                 " corrígela en config.json")
        for valor in ("", 1, None, [], "a\0b"):
            with self.subTest(valor=valor):
                self.falla({"2": {"imagen": valor}}, texto)

    def test_entrada_sin_pose_ni_imagen_sigue_igual(self):
        for entrada in ([], "saluda", {}, {"otra": 1}):
            self.falla({"2": entrada},
                       'La escena 2 de config.json debe ser un objeto con'
                       ' "pose"; corrígelo')

    def test_escena_fuera_del_guion(self):
        self.falla({"7": {"imagen": "apoyo/falta.png"}},
                   "config.json menciona la escena 7, pero guion.md tiene 3"
                   " escenas")

    def test_barra_final(self):
        self.config(escenas={"2": {"imagen": "../x.png"}})
        code, out, err = run(["video", "armar", "videos/demo/"])
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, self.contencion("../x.png") + "\n")
        self.config(escenas={"2": {"imagen": "apoyo/falta.png"}})
        code, out, err = run(["video", "armar", "videos/demo/"])
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, self.no_existe("apoyo/falta.png") + "\n")

    def test_orden(self):
        self.falla({"2": {"imagen": "../x.gif"}}, self.contencion("../x.gif"))
        self.falla({"2": {"imagen": "apoyo/falta.gif"}},
                   self.no_existe("apoyo/falta.gif"))
        self.falla({"7": {"imagen": "../x.png"}, "2": {"imagen": "../x.png"}},
                   "config.json menciona la escena 7, pero guion.md tiene 3"
                   " escenas")
        self.falla({"3": {"imagen": "../x.png"}, "2": {"imagen": "../x.png"}},
                   self.contencion("../x.png"))
        self.falla({"2": {"pose": "baila", "imagen": "../x.png"}},
                   self.contencion("../x.png"))
        self.falla({"2": {"pose": 1, "imagen": 1}},
                   "La imagen de la escena 2 debe ser un texto no vacío;"
                   " corrígela en config.json")

    def test_hostiles(self):
        self.falla({"2": {"imagen": "a\nb.png"}}, self.no_existe("'a\\nb.png'"))
        for largo in (19, 20, 21, 5000):
            ruta = "x" * (largo - 4) + ".png"
            esperado = ruta if largo <= 20 else ruta[:20] + "…"
            with self.subTest(largo=largo):
                self.falla({"2": {"imagen": ruta}}, self.no_existe(esperado))

    def test_nombre_largo_valido(self):
        nombre = "n" * 200 + ".png"
        escribir(f"videos/demo/{nombre}")
        self.ok(**{"2": {"imagen": nombre}})

    def test_ilegible(self):
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("root reads everything")
        os.chmod("videos/demo/apoyo/bandeja.png", 0)
        self.addCleanup(os.chmod, "videos/demo/apoyo/bandeja.png", 0o644)
        self.config(escenas={"2": {"imagen": "apoyo/bandeja.png"}})
        self.assertFalla("No se pudo copiar las imágenes del personaje en"
                         " videos/demo/personaje")

    def test_fallo_de_copia_conserva_lo_anterior(self):
        self.ok(**{"2": {"imagen": "apoyo/bandeja.png"}})
        antes = self.html()
        escribir("videos/demo/apoyo/otra.png", "OTRA")
        self.config(escenas={"2": {"imagen": "apoyo/otra.png"}})
        with mock.patch("atta_video.video_armar.shutil.copyfile",
                        side_effect=OSError(28, "No space left on device")):
            code, out, err = self.armar()
        self.assertEqual((code, out), (1, ""))
        self.assertIn("No se pudo copiar las imágenes del personaje en"
                      " videos/demo/personaje", err)
        self.assertEqual(self.html(), antes)
        with open("videos/demo/personaje/_apoyo/escena-2.png") as f:
            self.assertEqual(f.read(), "PNGDATA")


class Correcciones(Base):
    FORMA = (
        'El "correcciones" de config.json debe ser un objeto con la palabra'
        " mal escrita como clave y la corrección como texto; corrígelo o"
        " quita la clave"
    )

    def palabras(self, *textos):
        return [
            {"palabra": t, "inicio": 0.1 + 0.6 * k, "fin": 0.6 + 0.6 * k}
            for k, t in enumerate(textos)
        ]

    def textos(self):
        crudo = re.findall(r'class="clip subtitulo"[^>]*>(.*?)</div>', self.html())
        return {re.sub(r"<[^>]+>", "", t) for t in crudo}

    def armado(self, *textos, **extra):
        self.escena(1, self.palabras(*textos))
        self.config(**extra)
        code, out, err = self.armar()
        self.assertEqual((code, err), (0, ""))
        return self.textos()

    def bytes(self, ruta):
        with open(ruta, "rb") as f:
            return f.read()

    def test_corrige_con_mayusculas_y_puntuacion(self):
        textos = self.armado("yata.", correcciones={"Yata": "Atta"})
        self.assertIn("Atta.", textos)
        self.assertNotIn("yata.", textos)

    def test_no_duplica_el_signo_inicial(self):
        textos = self.armado("¿Eres", correcciones={"Eres": "¿Eres"})
        self.assertIn("¿Eres", textos)
        self.assertNotIn("¿¿Eres", textos)

    def test_anade_el_signo_inicial_de_la_correccion(self):
        textos = self.armado("Eres", correcciones={"Eres": "¿Eres"})
        self.assertIn("¿Eres", textos)

    def test_no_duplica_el_signo_final(self):
        textos = self.armado(
            "desarrollador?", correcciones={"desarrollador": "desarrollador?"}
        )
        self.assertIn("desarrollador?", textos)
        self.assertNotIn("desarrollador??", textos)

    def test_clave_con_punto_no_cambia_la_palabra_con_signo(self):
        textos = self.armado(
            "desarrollador?", correcciones={"desarrollador.": "desarrollador?"}
        )
        self.assertIn("desarrollador?", textos)

    def test_conserva_el_signo_final_de_la_palabra(self):
        textos = self.armado("¿Eres?", correcciones={"Eres": "¿Eres"})
        self.assertEqual(textos, {"¿Eres?"})

    def test_ambos_signos_ya_vienen_en_la_correccion(self):
        textos = self.armado("Eres?", correcciones={"Eres": "¿Eres?"})
        self.assertEqual(textos, {"¿Eres?"})

    def test_yata_con_punto_sigue_igual(self):
        textos = self.armado("Yata.", correcciones={"Yata": "Atta"})
        self.assertEqual(textos, {"Atta."})

    def test_dos_coincidencias_en_la_misma_palabra(self):
        textos = self.armado("Yata.Yata", correcciones={"Yata": "Atta"})
        self.assertEqual(textos, {"Atta.Atta"})

    def test_dos_coincidencias_con_signos_entre_ambas(self):
        textos = self.armado("Eres?¿Eres", correcciones={"Eres": "¿Eres?"})
        self.assertEqual(textos, {"¿Eres?¿Eres?"})

    def test_no_duplica_el_signo_inicial_tras_otro_signo(self):
        textos = self.armado("(¿Eres", correcciones={"Eres": "¿Eres"})
        self.assertEqual(textos, {"(¿Eres"})

    def test_no_duplica_el_signo_final_antes_de_otro_signo(self):
        textos = self.armado("Eres?!", correcciones={"Eres": "Eres?"})
        self.assertEqual(textos, {"Eres?!"})

    def test_solo_palabras_completas(self):
        textos = self.armado("Yatagán", "Yata", correcciones={"Yata": "Atta"})
        self.assertIn("Yatagán Atta", textos)

    def test_voz_no_cambia_y_quitar_la_correccion_restaura(self):
        self.escena(1, self.palabras("Yata."))
        rutas = ["videos/demo/voz/escena-1.json",
                 "videos/demo/voz/escena-1.bocas.json"]
        antes = [self.bytes(r) for r in rutas]
        self.config(correcciones={"Yata": "Atta"})
        self.assertEqual(self.armar()[0], 0)
        self.assertIn("Atta.", self.textos())
        self.assertEqual(antes, [self.bytes(r) for r in rutas])
        self.config()
        self.assertEqual(self.armar()[0], 0)
        self.assertIn("Yata.", self.textos())

    def test_valor_no_texto_mensaje_exacto(self):
        self.escena(1)
        for valor in (1, None, True, [], {}):
            self.config(correcciones={"Yata": valor})
            code, out, err = self.armar()
            self.assertEqual(
                (code, out, err),
                (1, "", "Cada corrección de config.json debe ser un texto: Yata\n"),
            )
            self.assertFalse(os.path.exists("videos/demo/index.html"))

    def test_una_pasada_y_gana_la_primera_clave(self):
        textos = self.armado("Yata", correcciones={"Yata": "Atta", "Atta": "Otra"})
        self.assertIn("Atta", textos)
        textos = self.armado("Yata", correcciones={"Yata": "Uno", "yata": "Dos"})
        self.assertIn("Uno", textos)

    def test_clave_vacia_se_ignora(self):
        textos = self.armado("Hola", correcciones={"": "x"})
        self.assertIn("Hola", textos)
        os.remove("videos/demo/index.html")
        self.config(correcciones={"": 3})
        err = self.assertFalla()
        self.assertEqual(
            err, 'Cada corrección de config.json debe ser un texto: ""\n'
        )

    def test_correcciones_que_no_es_objeto(self):
        self.escena(1)
        for valor in ([], "x", 3, None):
            self.config(correcciones=valor)
            code, out, err = self.armar()
            self.assertEqual((code, out, err), (1, "", self.FORMA + "\n"))
            self.assertFalse(os.path.exists("videos/demo/index.html"))

    def test_valor_con_nul_mismo_mensaje(self):
        self.escena(1)
        self.config(correcciones={"Yata": "A\u0000b"})
        code, out, err = self.armar()
        self.assertEqual(
            (code, err),
            (1, "Cada corrección de config.json debe ser un texto: Yata\n"),
        )

    def test_valor_con_surrogate_mismo_mensaje(self):
        self.escena(1)
        for valor in ("\ud800", "A\udfffb"):
            self.config(correcciones={"Yata": valor})
            err = self.assertFalla()
            self.assertEqual(
                err, "Cada corrección de config.json debe ser un texto: Yata\n"
            )

    def test_clave_con_caso_plegado(self):
        textos = self.armado("sata.", correcciones={"ſata": "Atta"})
        self.assertIn("Atta.", textos)
        textos = self.armado(
            "sata", correcciones={"ſata": "Uno", "sata": "Dos"}
        )
        self.assertIn("Uno", textos)

    def test_tiempos_no_cambian(self):
        self.escena(1, self.palabras("Hola", "Yata", "mundo"))
        self.config(correcciones={"Yata": "Atta"})
        self.assertEqual(self.armar()[0], 0)
        corregido = self.html()
        self.escena(1, self.palabras("Hola", "Atta", "mundo"))
        self.config()
        self.assertEqual(self.armar()[0], 0)
        self.assertEqual(corregido, self.html())

    def activas(self):
        """(highlighted word, data-start, data-duration) of each subtitle."""
        return re.findall(
            r'class="clip subtitulo"[^>]*data-start="([^"]*)"'
            r' data-duration="([^"]*)"[^>]*>.*?<span[^>]*>(.*?)</span>',
            self.html(),
        )

    def test_valor_vacio_conserva_los_tiempos_vecinos(self):
        self.escena(1, self.palabras("Hola", "Yata", "mundo"))
        self.config()
        self.assertEqual(self.armar()[0], 0)
        sin = {w: (s, d) for s, d, w in self.activas()}
        self.config(correcciones={"Yata": ""})
        self.assertEqual(self.armar()[0], 0)
        con = {w: (s, d) for s, d, w in self.activas()}
        self.assertEqual(set(con), {"Hola", "mundo"})
        self.assertEqual(con["Hola"], sin["Hola"])
        self.assertEqual(con["mundo"], sin["mundo"])
        self.assertIn("Hola mundo", self.textos())

    def test_clave_mas_larga_gana(self):
        textos = self.armado("a-b", "a.", correcciones={"a": "X", "a-b": "Y"})
        self.assertIn("Y X.", textos)

    def test_solo_el_primer_valor_invalido(self):
        self.escena(1)
        self.config(correcciones={"Yata": 1, "Atta": None})
        err = self.assertFalla()
        self.assertEqual(
            err, "Cada corrección de config.json debe ser un texto: Yata\n"
        )
        self.config(correcciones={"Atta": None, "Yata": 1})
        err = self.assertFalla()
        self.assertEqual(
            err, "Cada corrección de config.json debe ser un texto: Atta\n"
        )

    def test_clave_hostil_mensaje_acotado(self):
        self.escena(1)
        casos = [
            ("a" * 20, "a" * 20),
            ("a" * 21, "a" * 20 + "…"),
            ("a" * 5000, "a" * 20 + "…"),
            ("a\nb", "'a\\nb'"),
            ("\ud800", "'\\ud800'"),
            ("a\x00b", "'a\\x00b'"),
        ]
        for clave, mostrada in casos:
            self.config(correcciones={clave: 1})
            code, out, err = self.armar()
            self.assertEqual(code, 1)
            self.assertNotIn("Traceback", err)
            self.assertEqual(
                err,
                f"Cada corrección de config.json debe ser un texto: {mostrada}\n",
            )

    def test_correccion_antes_que_voz(self):
        self.config(correcciones=3)
        code, out, err = self.armar()
        self.assertEqual((code, err), (1, self.FORMA + "\n"))

    def test_sin_correcciones_html_igual(self):
        self.escena(1, self.palabras("Yata", "<b>"))
        self.config()
        self.assertEqual(self.armar()[0], 0)
        base = self.html()
        self.config(correcciones={})
        self.assertEqual(self.armar()[0], 0)
        self.assertEqual(self.html(), base)

    def test_valores_se_escapan(self):
        self.armado("Yata", correcciones={"Yata": "<b>&"})
        self.assertIn("&lt;b&gt;&amp;", self.html())

    def test_trozo_con_palabra_corregida(self):
        larga = "L" * 30
        textos = self.armado("Hola", "Yata", correcciones={"Yata": larga})
        self.assertIn("Hola", textos)
        self.assertIn(larga, textos)
        self.assertNotIn("Hola " + larga, textos)


class Hostiles(Base):
    def prueba(self, texto_json, nombre="escena-1.json"):
        self.escena(1)
        escribir(f"videos/demo/voz/{nombre}", texto_json)
        err = self.assertFalla(nombre)
        return err

    def test_escena_invalida(self):
        casos = [
            "{", "[]", "", '{"palabras": 5}', '{"texto": "x"}',
            '{"palabras": [{"palabra": "a\\u0000b", "inicio": 0, "fin": 1}]}',
            '{"palabras": [{"palabra": 7, "inicio": 0, "fin": 1}]}',
            '{"palabras": [{"palabra": "", "inicio": "0", "fin": 1}]}',
            '{"palabras": [{"palabra": "a", "inicio": NaN, "fin": 1}]}',
            '{"palabras": [{"palabra": "a", "inicio": 0, "fin": Infinity}]}',
            '{"palabras": [{"palabra": "a", "inicio": 2, "fin": 1}]}',
            '{"palabras": [{"palabra": "a", "inicio": 0, "fin": 1e300}]}',
            '{"palabras": [{"palabra": "a", "inicio": 0, "fin": 1},'
            '{"palabra": "b", "inicio": 0.5, "fin": 2}]}',
        ]
        for caso in casos:
            err = self.prueba(caso)
            self.assertIn("atta-video video voz videos/demo", err)

    def test_bocas_invalidas(self):
        casos = [
            "{", "[]", '{"bocas": 3}', '{"bocas": [[0]]}',
            '{"bocas": [["0", "A"]]}', '{"bocas": [[0, "A\\u0000"]]}',
            '{"bocas": [[0, ""]]}', '{"bocas": [[1, "A"], [0, "E"]]}',
            '{"bocas": [[NaN, "A"]]}',
        ]
        for caso in casos:
            err = self.prueba(caso, "escena-1.bocas.json")
            self.assertIn("atta-video video bocas videos/demo", err)

    def test_boca_inexistente_en_personaje(self):
        err = self.prueba('{"bocas": [[0, "Z"]]}', "escena-1.bocas.json")
        self.assertIn("Z", err)


class Cli(unittest.TestCase):
    def test_help_del_grupo(self):
        code, out, err = run(["video", "--help"])
        self.assertEqual(code, 0)
        self.assertIn("{nuevo,voz,bocas,armar,render}", out)

    def test_help_en_espanol_a_40_y_80(self):
        for cols in ("40", "80"):
            with mock.patch.dict(os.environ, {"COLUMNS": cols}):
                code, out, err = run(["video", "armar", "--help"])
            self.assertEqual(code, 0)
            texto = " ".join(out.split())
            self.assertIn("Arma index.html", texto)
            for frase in ENGLISH_ARGPARSE:
                self.assertNotIn(frase, out + err)
            self.assertIn("uso:", out)
            for linea in out.splitlines():
                self.assertLessEqual(len(linea), int(cols))

    def test_sin_carpeta(self):
        code, out, err = run(["video", "armar"])
        self.assertEqual(code, 2)
        self.assertIn(
            "falta la carpeta del video. Escribe: atta-video video armar videos/<nombre>",
            err)
        self.assertNotIn("Comando desconocido", err)

    def test_desconocido_sigue_igual(self):
        code, out, err = run(["video", "zzz"])
        self.assertIn("Comando desconocido", err)


if __name__ == "__main__":
    unittest.main()


class BocasPorPose(Base):
    def setUp(self):
        super().setUp()
        self.escena(1)

    def test_usa_las_imagenes_de_la_pose_y_las_copia(self):
        self.pj["poses"][0]["bocas"] = {"A": "bocas/frente/A.svg"}
        self.pj["poses"][0]["ojos_cerrados"] = "ojos/frente.svg"
        self.guardar_personaje()
        escribir("personajes/luna/bocas/frente/A.svg", "pose-A")
        escribir("personajes/luna/ojos/frente.svg", "pose-ojos")
        code, out, err = self.armar()
        self.assertEqual((code, err), (0, ""))
        html = self.html()
        self.assertIn('src="personaje/bocas/frente/A.svg"', html)
        self.assertNotIn('src="personaje/bocas/A.svg"', html)
        self.assertIn('src="personaje/bocas/U.svg"', html)
        self.assertIn('src="personaje/ojos/frente.svg"', html)
        self.assertNotIn('src="personaje/ojos/cerrados.svg"', html)
        with open("videos/demo/personaje/bocas/frente/A.svg") as f:
            self.assertEqual(f.read(), "pose-A")

    def test_bocas_mal_formadas_error_limpio(self):
        self.pj["poses"][0]["bocas"] = "A"
        self.guardar_personaje()
        err = self.assertFalla("personajes/luna/personaje.json")
        self.assertIn("atta-video personaje validar personajes/luna", err)


MENSAJE_APERTURA = (
    'El "apertura_por_volumen" de config.json no es válido: usa true o false,'
    " o quita la clave"
)


def audio(ruta, partes):
    """Write an mp3 made of (seconds, volume) parts of a 220 Hz sine."""
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    entradas, filtros = [], []
    for i, (segundos, volumen) in enumerate(partes):
        fuente = (
            f"sine=frequency=220:duration={segundos}" if volumen > 0
            else f"anullsrc=r=44100:cl=mono:d={segundos}"
        )
        entradas += ["-f", "lavfi", "-i", fuente]
        filtros.append(f"[{i}]volume={volumen}[a{i}]")
    union = "".join(f"[a{i}]" for i in range(len(partes)))
    filtros.append(f"{union}concat=n={len(partes)}:v=0:a=1[s]")
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", *entradas,
         "-filter_complex", ";".join(filtros), "-map", "[s]",
         "-c:a", "libmp3lame", ruta],
        check=True, capture_output=True, timeout=60,
    )


def bocas_dibujadas(html, clave):
    """[(start, x, y, rest)] of every clip of the mouth image `clave`."""
    patron = (
        rf'src="personaje/bocas/{clave}\.svg" alt="" style="([^"]*)"'
        r' data-start="([\d.]+)"'
    )
    salida = []
    for estilo, inicio in re.findall(patron, html):
        m = re.search(r"scale\(([\d.]+)(?:, ([\d.]+))?\)", estilo)
        x = float(m.group(1))
        y = float(m.group(2)) if m.group(2) else x
        salida.append((float(inicio), x, y, estilo.replace(m.group(0), "")))
    return salida


class VentanaDeVolumen(unittest.TestCase):
    PERSONAJE = {"poses": [{"nombre": "p"}]}

    def test_cada_ventana_se_lee_en_su_instante_con_inicios_no_alineados(self):
        factores = [round(0.85 + 0.01 * (i % 31), 2) for i in range(80)]
        vd = len(factores) * video_armar.VOLUMEN_VENTANA
        linea = [[0.0, "A"]]
        for inicio in (0.1, 0.3, 0.7, 1.23, 17.9):
            cambios = set(video_armar._cambios(inicio, vd, linea, None, factores))
            for i in range(1, len(factores)):
                t = inicio + i * video_armar.VOLUMEN_VENTANA
                with self.subTest(inicio=inicio, i=i):
                    self.assertIn(t, cambios)
                    self.assertEqual(
                        video_armar._volumen_de_boca(
                            self.PERSONAJE, "p", "bocas/A.svg", linea,
                            factores, inicio, t, vd),
                        factores[i])
                    self.assertEqual(
                        video_armar._volumen_de_boca(
                            self.PERSONAJE, "p", "bocas/A.svg", linea,
                            factores, inicio, t - 1e-6, vd),
                        factores[i - 1])


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg no instalado")
class AperturaPorVolumen(Base):
    LINEA = [[0.0, "silencio"], [0.2, "A"], [0.8, "silencio"],
             [1.7, "A"], [2.4, "silencio"]]

    def setUp(self):
        super().setUp()
        self.escena(1)
        self.bocas(self.LINEA)
        audio("videos/demo/voz/escena-1.mp3", [(1.5, 0.9), (1.5, 0.1)])

    def bocas(self, linea):
        escribir("videos/demo/voz/escena-1.bocas.json",
                 json.dumps({"bocas": linea}))

    def armado(self, **extra):
        self.config(**extra)
        code, _, err = self.armar()
        self.assertEqual((code, err), (0, ""))
        return self.html()

    def apagada(self):
        return self.armado(apertura_por_volumen=False)

    def test_la_altura_sigue_el_volumen_y_el_ancho_no(self):
        base = bocas_dibujadas(self.apagada(), "A")
        self.assertEqual(len(base), 2)
        _, x0, y0, _ = base[0]
        tramos = bocas_dibujadas(self.armado(), "A")
        fuertes = [t for t in tramos if t[0] < 1.5]
        suaves = [t for t in tramos if t[0] >= 1.5]
        self.assertTrue(fuertes and suaves)
        for _, x, y, _ in fuertes:
            self.assertAlmostEqual(y / y0, 1.15, delta=0.02)
            self.assertEqual(x, x0)
        for _, x, y, _ in suaves:
            self.assertAlmostEqual(y / y0, 0.85, delta=0.02)
            self.assertEqual(x, x0)

    def test_sin_la_clave_y_con_true_da_lo_mismo(self):
        sin = self.armado()
        self.assertEqual(self.armado(apertura_por_volumen=True), sin)
        self.assertNotEqual(sin, self.apagada())

    def test_mbp_r_y_silencio_no_se_escalan(self):
        self.bocas([[0.0, "mbp"], [0.3, "r"], [0.6, "silencio"], [1.0, "A"],
                    [1.7, "mbp"], [2.0, "r"], [2.3, "silencio"], [2.6, "A"]])
        apagada = self.apagada()
        activa = self.armado()
        for clave in ("mbp", "r", "silencio"):
            esperado = bocas_dibujadas(apagada, clave)
            self.assertTrue(esperado)
            real = bocas_dibujadas(activa, clave)
            self.assertEqual({t[1:] for t in real}, {t[1:] for t in esperado})
        self.assertNotEqual(bocas_dibujadas(activa, "A"),
                            bocas_dibujadas(apagada, "A"))

    def test_el_reposo_de_la_pose_no_se_escala(self):
        self.pj["poses"][0]["reposo"] = "bocas/reposo.svg"
        self.guardar_personaje()
        escribir("personajes/luna/bocas/reposo.svg")
        self.bocas([[0.0, "silencio"], [0.2, "A"], [0.8, "r"],
                    [1.7, "A"], [2.4, "silencio"]])
        apagada = self.apagada()
        activa = self.armado()
        esperado = bocas_dibujadas(apagada, "reposo")
        self.assertTrue(esperado)
        self.assertEqual({t[1:] for t in bocas_dibujadas(activa, "reposo")},
                         {t[1:] for t in esperado})
        self.assertNotEqual(bocas_dibujadas(activa, "A"),
                            bocas_dibujadas(apagada, "A"))

    def test_apagada_es_como_con_factor_uno_y_no_llama_a_ffmpeg(self):
        with mock.patch.object(video_armar.subprocess, "run") as run_:
            apagada = self.apagada()
        run_.assert_not_called()
        with mock.patch.object(video_armar.subprocess, "run",
                               side_effect=OSError("sin ffmpeg")):
            self.config()
            code, _, err = self.armar()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.html(), apagada)

    def test_se_combina_con_escala_x_y_rotacion_de_la_pose(self):
        self.pj["poses"][0]["boca"].update(
            {"escala": 2, "escala_x": 0.5, "rotacion": 10})
        self.guardar_personaje()
        _, x0, y0, resto0 = bocas_dibujadas(self.apagada(), "A")[0]
        self.assertAlmostEqual(x0, 1.0)
        self.assertAlmostEqual(y0, 2.0)
        for _, x, y, resto in bocas_dibujadas(self.armado(), "A"):
            self.assertEqual(x, x0)
            self.assertEqual(resto, resto0)
            self.assertIn(round(y, 3), (2.3, 1.7, *[2 * f / 100 for f in range(85, 116)]))

    def test_valor_invalido_error_exacto(self):
        for valor in ("si", 1, None, 0, [], "x" * 5000, "a\x1bb"):
            with self.subTest(valor=valor):
                self.config(apertura_por_volumen=valor)
                err = self.assertFalla(MENSAJE_APERTURA)
                self.assertEqual(err, MENSAJE_APERTURA + "\n")

    def test_ffmpeg_que_falla_deja_la_boca_como_hoy(self):
        apagada = self.apagada()
        fallos = [
            mock.Mock(side_effect=OSError("sin ffmpeg")),
            mock.Mock(side_effect=subprocess.TimeoutExpired("ffmpeg", 1)),
            mock.Mock(return_value=subprocess.CompletedProcess([], 1, b"", b"")),
            mock.Mock(return_value=subprocess.CompletedProcess([], 0, b"", b"")),
        ]
        for fallo in fallos:
            with self.subTest(fallo=fallo):
                with mock.patch.object(video_armar.subprocess, "run", fallo):
                    self.assertEqual(self.armado(), apagada)
                fallo.assert_called_once()

    def test_ffmpeg_se_lanza_sin_stdin_y_con_timeout(self):
        real = subprocess.run
        with mock.patch.object(video_armar.subprocess, "run",
                               wraps=real) as run_:
            self.armado()
        orden, kwargs = run_.call_args
        self.assertIn("-nostdin", orden[0])
        self.assertIsNotNone(kwargs.get("timeout"))

    def test_mp3_falso_deja_la_boca_como_hoy(self):
        escribir("videos/demo/voz/escena-1.mp3", "no es un mp3")
        apagada = self.apagada()
        self.assertEqual(self.armado(), apagada)

    def test_volumen_constante_o_silencio_no_cambian_nada(self):
        for partes in ([(3.0, 0.5)], [(3.0, 0)]):
            with self.subTest(partes=partes):
                audio("videos/demo/voz/escena-1.mp3", partes)
                apagada = self.apagada()
                self.assertEqual(self.armado(), apagada)


MENSAJE_FORMATO = (
    'formato de config.json debe ser "vertical", "horizontal" o "cuadrado"\n'
)


def _estilo(texto):
    return {
        k: float(v) for k, v in re.findall(
            r"(left|top|width|height):(-?[\d.]+)px", texto)
    }


def _cruzan(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


class Formato(Base):
    APOYO = "apoyo/bandeja.png"

    def setUp(self):
        super().setUp()
        for n in (1, 2):
            self.escena(n)
        escribir("videos/demo/guion.md", "".join(
            f"## Escena {n}\nTexto {n}\n\n" for n in (1, 2)))
        escribir_bytes("videos/demo/apoyo/bandeja.png", png(1200, 800))

    def armado(self, **extra):
        self.config(escenas={"2": {"imagen": self.APOYO}}, **extra)
        code, out, err = self.armar()
        self.assertEqual((code, err), (0, ""))
        return self.html()

    def escena_cajas(self, doc, inicio):
        poses = re.findall(
            r'class="clip pose" src="[^"]*" alt="" style="([^"]*)"'
            r' data-start="([^"]*)"', doc)
        apoyos = re.findall(
            r'class="clip apoyo" src="[^"]*" alt="" style="([^"]*)"'
            r' data-start="([^"]*)"', doc)
        pose = [_estilo(s) for s, t in poses if abs(float(t) - inicio) < 1e-6]
        apoyo = [_estilo(s) for s, t in apoyos if abs(float(t) - inicio) < 1e-6]
        return pose, apoyo

    # A chunk has at most LIMITE_TROZO characters in horizontal and square
    # (longer ones are rejected). Even with every glyph 1 em wide and one
    # line lost to word wrapping, it takes at most this many lines there.
    LINEAS_MAXIMAS = 3

    def banda(self, doc, alto, lineas=LINEAS_MAXIMAS):
        m = re.search(r"font: 700 (\d+)px/([\d.]+)", doc)
        abajo = float(re.search(r"bottom: (\d+)px", doc).group(1))
        altura = lineas * float(m.group(1)) * float(m.group(2))
        return alto - abajo - altura, altura

    def test_el_trozo_mas_largo_cabe_en_las_lineas_de_la_banda(self):
        for nombre in ("horizontal", "cuadrado"):
            with self.subTest(formato=nombre):
                fmt = video_armar.FORMATOS[nombre]
                util = fmt.ancho - 2 * 70
                lineas = math.ceil(
                    video_armar.LIMITE_TROZO * fmt.subtitulo_letra / util) + 1
                self.assertLessEqual(lineas, self.LINEAS_MAXIMAS)

    def larga(self, formato, correccion):
        self.escena(1, [{"palabra": "Yata", "inicio": 0.1, "fin": 0.6}])
        self.config(formato=formato, correcciones={"Yata": correccion})
        return self.armar()

    def test_trozo_demasiado_largo_falla_en_horizontal_y_cuadrado(self):
        correccion = "Atta" + "a" * 25
        for formato in ("horizontal", "cuadrado"):
            with self.subTest(formato=formato):
                code, out, err = self.larga(formato, correccion)
                self.assertEqual((code, out), (1, ""))
                self.assertEqual(
                    err,
                    f"La escena 1 tiene un subtítulo de 29 caracteres"
                    f" ({correccion}) y en formato {formato} caben como"
                    " mucho 28: acórtalo con las correcciones de"
                    ' config.json o usa "formato": "vertical"\n',
                )
                self.assertFalse(os.path.exists("videos/demo/index.html"))

    def test_trozo_de_28_caracteres_cabe_en_horizontal_y_cuadrado(self):
        for formato in ("horizontal", "cuadrado"):
            with self.subTest(formato=formato):
                code, out, err = self.larga(formato, "A" * 28)
                self.assertEqual((code, err), (0, ""))

    def test_trozo_largo_sigue_valiendo_en_vertical(self):
        code, out, err = self.larga("vertical", "A" * 60)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("A" * 60, self.html())

    def test_docs_distinguen_corte_en_vertical_y_error_en_otros(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for nombre in ("README.md", "GUIA.md"):
            with self.subTest(doc=nombre):
                with open(os.path.join(raiz, nombre), encoding="utf-8") as f:
                    texto = " ".join(f.read().split())
                posiciones = [
                    m.start() for m in re.finditer("puede salir cortada", texto)
                ]
                self.assertTrue(posiciones)
                for pos in posiciones:
                    antes = texto[max(0, texto.rfind(". ", 0, pos)):pos]
                    despues = texto[pos:pos + 220]
                    self.assertIn("En vertical", antes)
                    self.assertIn("en horizontal y cuadrado", despues)
                    self.assertIn("falla con un error", despues)
                    self.assertIn(
                        "acortando la corrección o el guion", despues)
                    self.assertIn('"formato": "vertical"', despues)

    def tiempos(self, doc):
        return sorted({
            float(t) for t in re.findall(
                r'class="clip pose"[^>]*data-start="([^"]*)"', doc)
        })

    def verificar(self, doc, ancho, alto, izquierda=False, derecha=False):
        self.assertIn(f'data-width="{ancho}" data-height="{alto}"', doc)
        self.assertIn(f"width: {ancho}px; height: {alto}px;", doc)
        sub_arriba, sub_alto = self.banda(doc, alto)
        sub = (0, sub_arriba, ancho, sub_alto)
        inicios = self.tiempos(doc)
        self.assertEqual(len(inicios), 2)
        for k, inicio in enumerate(inicios):
            poses, apoyos = self.escena_cajas(doc, inicio)
            self.assertEqual(len(poses), 1)
            p = poses[0]
            pc = (p["left"], p["top"], p["width"], p["height"])
            self.assertGreaterEqual(pc[0], -0.001)
            self.assertLessEqual(pc[0] + pc[2], ancho + 0.001)
            self.assertGreaterEqual(pc[1], -0.001)
            self.assertFalse(_cruzan(pc, sub), (k, pc, sub))
            if izquierda:
                self.assertLessEqual(pc[0] + pc[2], ancho / 2 + 0.001)
            if derecha:
                self.assertGreaterEqual(pc[0], ancho / 2 - 0.001)
            if apoyos:
                a = apoyos[0]
                ac = (a["left"], a["top"], a["width"], a["height"])
                self.assertFalse(_cruzan(pc, ac), (pc, ac))
                self.assertFalse(_cruzan(ac, sub), (ac, sub))
                self.assertGreaterEqual(ac[0], -0.001)
                self.assertLessEqual(ac[0] + ac[2], ancho + 0.001)
                if izquierda:
                    self.assertGreaterEqual(ac[0], ancho / 2 - 0.001)
                if derecha:
                    self.assertLessEqual(ac[0] + ac[2], ancho / 2 + 0.001)
            else:
                self.assertEqual(k, 0)

    def puntos_dentro(self, doc, ancho, alto):
        puntos = re.findall(
            r'class="clip (?:boca|ojos)"[^>]*style="left:(-?[\d.]+)px;'
            r'top:(-?[\d.]+)px', doc)
        self.assertTrue(puntos)
        for x, y in puntos:
            self.assertTrue(0 <= float(x) <= ancho and 0 <= float(y) <= alto)

    def test_ausente_y_vertical_dan_el_mismo_html(self):
        sin = self.armado()
        self.assertIn('data-width="1080" data-height="1920"', sin)
        self.assertEqual(self.armado(formato="vertical"), sin)

    def test_horizontal(self):
        doc = self.armado(formato="horizontal")
        self.verificar(doc, 1920, 1080, izquierda=True)
        self.puntos_dentro(doc, 1920, 1080)

    def test_horizontal_sin_apoyo_deja_al_personaje_a_la_izquierda(self):
        self.config(formato="horizontal")
        self.assertEqual(self.armar()[0], 0)
        doc = self.html()
        for inicio in self.tiempos(doc):
            poses, apoyos = self.escena_cajas(doc, inicio)
            self.assertEqual(apoyos, [])
            self.assertLessEqual(poses[0]["left"] + poses[0]["width"], 960.001)

    def test_horizontal_con_pose_legible_y_apoyo_ilegible(self):
        escribir("personajes/luna/poses/frente.svg",
                 '<svg xmlns="http://www.w3.org/2000/svg" width="1080"'
                 ' height="1920"/>')
        escribir("videos/demo/apoyo/bandeja.png", "PNGDATA")
        doc = self.armado(formato="horizontal")
        self.verificar(doc, 1920, 1080, izquierda=True)

    def test_cuadrado(self):
        doc = self.armado(formato="cuadrado")
        self.verificar(doc, 1080, 1080)
        self.puntos_dentro(doc, 1080, 1080)

    def test_cuadrado_con_pose_legible_y_apoyo_ilegible(self):
        escribir("personajes/luna/poses/frente.svg",
                 '<svg xmlns="http://www.w3.org/2000/svg" width="1080"'
                 ' height="1920"/>')
        escribir("videos/demo/apoyo/bandeja.png", "PNGDATA")
        doc = self.armado(formato="cuadrado")
        self.verificar(doc, 1080, 1080)

    def test_movimiento_usa_el_ancho_del_formato(self):
        self.config(formato="horizontal", movimiento=True)
        self.assertEqual(self.armar()[0], 0)
        origen = re.search(r"transform-origin:([\d.]+)px", self.html())
        self.assertLess(float(origen.group(1)), 960)

    def envolvente(self, doc, inicio, caja):
        """Bounding box of `caja` (x, y, w, h) over the extreme instants of
        the body movement of the scene that starts at `inicio`: sway at
        ±BALANCEO, breathing at its maximum scale and the full bounce."""
        cuerpo = re.search(
            r'class="clip cuerpo" style="transform-origin:([\d.]+)px'
            r' ([\d.]+)px;[^"]*" data-start="' + re.escape(f"{inicio:.3f}"),
            doc)
        self.assertIsNotNone(cuerpo)
        ox, oy = float(cuerpo.group(1)), float(cuerpo.group(2))
        x, y, w, h = caja
        esquinas = [(x, y), (x + w, y), (x, y + h), (x + w, y + h)]
        xs, ys = [], []
        for grados in (-video_armar.BALANCEO, 0, video_armar.BALANCEO):
            a = math.radians(grados)
            for escala in (1, 1 + video_armar.RESPIRACION):
                for salto in (0, -video_armar.REBOTE):
                    for px, py in esquinas:
                        dx, dy = (px - ox) * escala, (py - oy) * escala
                        xs.append(ox + dx * math.cos(a) - dy * math.sin(a))
                        ys.append(oy + salto + dx * math.sin(a)
                                  + dy * math.cos(a))
        return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)

    def verificar_movimiento(self, formato, ancho, alto, izquierda=False,
                             derecha=False, **extra):
        doc = self.armado(formato=formato, movimiento=True, **extra)
        sub_arriba, sub_alto = self.banda(doc, alto)
        sub = (0, sub_arriba, ancho, sub_alto)
        inicios = self.tiempos(doc)
        self.assertEqual(len(inicios), 2)
        for inicio in inicios:
            poses, apoyos = self.escena_cajas(doc, inicio)
            p = poses[0]
            e = self.envolvente(
                doc, inicio, (p["left"], p["top"], p["width"], p["height"]))
            self.assertGreaterEqual(e[0], 0, (inicio, e))
            self.assertGreaterEqual(e[1], 0, (inicio, e))
            self.assertLessEqual(e[0] + e[2], ancho, (inicio, e))
            self.assertFalse(_cruzan(e, sub), (inicio, e, sub))
            if izquierda:
                self.assertLessEqual(e[0] + e[2], ancho / 2, (inicio, e))
            if derecha:
                self.assertGreaterEqual(e[0], ancho / 2, (inicio, e))
            for a in apoyos:
                ac = (a["left"], a["top"], a["width"], a["height"])
                self.assertFalse(_cruzan(e, ac), (inicio, e, ac))

    def test_horizontal_el_movimiento_no_sale_del_cuadro(self):
        self.verificar_movimiento("horizontal", 1920, 1080, izquierda=True)

    def test_cuadrado_el_movimiento_no_sale_del_cuadro(self):
        self.verificar_movimiento("cuadrado", 1080, 1080)

    def test_valor_invalido_falla_sin_escribir(self):
        for valor in ("panorámico", None, 5, "Horizontal", "", [], True):
            with self.subTest(valor=valor):
                self.config(formato=valor)
                code, out, err = self.armar()
                self.assertEqual((code, out, err), (1, "", MENSAJE_FORMATO))
                self.assertFalse(os.path.exists("videos/demo/index.html"))

    def test_apoyo_ancho_agranda_la_imagen_y_encoge_al_personaje(self):
        base = self.armado(formato="horizontal")
        doc = self.armado(formato="horizontal", apoyo_ancho=1100)
        self.verificar(doc, 1920, 1080, izquierda=False)
        inicio = self.tiempos(doc)[1]
        poses0, apoyos0 = self.escena_cajas(base, inicio)
        poses, apoyos = self.escena_cajas(doc, inicio)
        # 1200x800 image: 1100 wide, 733.333 high (under the 740 cap),
        # against the right margin (40 px) and clear of the subtitles.
        self.assertAlmostEqual(apoyos[0]["width"], 1100, places=2)
        self.assertAlmostEqual(apoyos[0]["height"], 733.333, places=2)
        self.assertAlmostEqual(apoyos[0]["left"], 780, places=2)
        self.assertAlmostEqual(apoyos[0]["left"] + apoyos[0]["width"], 1880,
                               places=2)
        self.assertGreater(apoyos[0]["width"], apoyos0[0]["width"])
        # Character zone: 1920 - 1100 - 80 = 740 wide.
        self.assertLessEqual(poses[0]["left"] + poses[0]["width"], 740.001)
        self.assertLess(poses[0]["width"], poses0[0]["width"])
        self.puntos_dentro(doc, 1920, 1080)

    def test_apoyo_ancho_alto_no_pasa_de_la_banda_de_subtitulos(self):
        escribir_bytes("videos/demo/apoyo/bandeja.png", png(1600, 800))
        doc = self.armado(formato="horizontal", apoyo_ancho=1200)
        self.verificar(doc, 1920, 1080, izquierda=False)
        _, apoyos = self.escena_cajas(doc, self.tiempos(doc)[1])
        self.assertAlmostEqual(apoyos[0]["width"], 1200, places=2)
        self.assertAlmostEqual(apoyos[0]["height"], 600, places=2)

    def test_apoyo_ancho_minimo_equivale_a_no_ponerlo(self):
        sin = self.armado(formato="horizontal")
        self.assertEqual(self.armado(formato="horizontal", apoyo_ancho=880),
                         sin)

    def test_apoyo_ancho_ausente_no_cambia_vertical_ni_cuadrado(self):
        for formato in ("vertical", "cuadrado"):
            with self.subTest(formato=formato):
                doc = self.armado(formato=formato)
                self.assertNotIn("apoyo_ancho", doc)

    def test_apoyo_ancho_invalido_falla_sin_escribir(self):
        mensaje = (
            'apoyo_ancho de config.json debe ser un número entero entre'
            ' 880 y 1200 (solo con "formato": "horizontal")\n')
        casos = [("horizontal", v) for v in
                 (879, 1201, 900.5, "1000", None, True, [], 0)]
        casos += [("vertical", 1000), ("cuadrado", 1000)]
        for formato, valor in casos:
            with self.subTest(formato=formato, valor=valor):
                self.config(formato=formato, apoyo_ancho=valor)
                code, out, err = self.armar()
                self.assertEqual((code, out, err), (1, "", mensaje))
                self.assertFalse(os.path.exists("videos/demo/index.html"))

    def test_apoyo_ancho_sin_formato_falla(self):
        self.config(apoyo_ancho=1000)
        self.assertEqual(self.armar()[0], 1)
        self.assertFalse(os.path.exists("videos/demo/index.html"))

    def test_valor_invalido_no_toca_un_index_existente(self):
        self.config()
        self.assertEqual(self.armar()[0], 0)
        antes = self.html()
        self.config(formato="panorámico")
        self.assertEqual(self.armar()[0], 1)
        self.assertEqual(self.html(), antes)

    def test_validar_formato(self):
        f = video_armar.validar_formato
        self.assertEqual(f(), "vertical")
        for nombre in ("vertical", "horizontal", "cuadrado"):
            self.assertEqual(f(nombre), nombre)
        with self.assertRaises(video_armar._Error):
            f(None)
        self.assertEqual(
            [(v.ancho, v.alto, v.sufijo) for v in (
                video_armar.FORMATOS[k] for k in
                ("vertical", "horizontal", "cuadrado"))],
            [(1080, 1920, ""), (1920, 1080, "-horizontal"),
             (1080, 1080, "-cuadrado")])

    # lado_personaje

    MENSAJE_LADO = (
        'lado_personaje de config.json debe ser "izquierda" o "derecha"'
    )

    def test_horizontal_derecha_invierte_personaje_y_apoyo(self):
        doc = self.armado(formato="horizontal", lado_personaje="derecha")
        self.verificar(doc, 1920, 1080, derecha=True)
        self.puntos_dentro(doc, 1920, 1080)
        self.verificar_movimiento(
            "horizontal", 1920, 1080, derecha=True,
            lado_personaje="derecha")
        origen = re.search(r"transform-origin:([\d.]+)px", self.html())
        self.assertGreater(float(origen.group(1)), 960)

    def test_horizontal_derecha_sin_apoyo_deja_al_personaje_a_la_derecha(self):
        self.config(formato="horizontal", lado_personaje="derecha")
        self.assertEqual(self.armar()[0], 0)
        doc = self.html()
        for inicio in self.tiempos(doc):
            poses, apoyos = self.escena_cajas(doc, inicio)
            self.assertEqual(apoyos, [])
            self.assertGreaterEqual(poses[0]["left"], 960 - 0.001)
            self.assertLessEqual(
                poses[0]["left"] + poses[0]["width"], 1920.001)

    def test_horizontal_derecha_conserva_dimensiones_banda_y_tiempos(self):
        izq = self.armado(formato="horizontal")
        der = self.armado(formato="horizontal", lado_personaje="derecha")
        self.assertNotEqual(izq, der)
        self.assertIn('data-width="1920" data-height="1080"', der)
        self.assertIn("width: 1920px; height: 1080px;", der)
        self.assertEqual(self.banda(izq, 1080), self.banda(der, 1080))
        self.assertEqual(self.tiempos(izq), self.tiempos(der))
        self.assertEqual(
            re.findall(r'data-start="[^"]*" data-duration="[^"]*"', izq),
            re.findall(r'data-start="[^"]*" data-duration="[^"]*"', der))

    def test_horizontal_izquierda_o_ausente_da_el_mismo_html(self):
        sin = self.armado(formato="horizontal")
        self.assertEqual(
            self.armado(formato="horizontal", lado_personaje="izquierda"),
            sin)

    def test_lado_no_valido_falla_en_horizontal(self):
        for valor in ("arriba", "", "Derecha", None, 5, [], True):
            with self.subTest(valor=valor):
                self.config(formato="horizontal", lado_personaje=valor)
                code, out, err = self.armar()
                self.assertEqual(
                    (code, out, err), (1, "", self.MENSAJE_LADO + "\n"))
                self.assertFalse(os.path.exists("videos/demo/index.html"))

    def test_formato_no_valido_gana_al_lado(self):
        self.config(formato="panorámico", lado_personaje="arriba")
        self.assertEqual(self.armar(), (1, "", MENSAJE_FORMATO))

    def test_lado_se_ignora_en_vertical_y_cuadrado(self):
        for formato in ("vertical", "cuadrado"):
            sin = self.armado(formato=formato)
            for valor in ("derecha", "arriba"):
                with self.subTest(formato=formato, valor=valor):
                    self.assertEqual(
                        self.armado(formato=formato, lado_personaje=valor),
                        sin)
        sin = self.armado()
        self.assertEqual(self.armado(lado_personaje="arriba"), sin)

    def test_horizontal_derecha_con_pose_legible_y_apoyo_ilegible(self):
        escribir("personajes/luna/poses/frente.svg",
                 '<svg xmlns="http://www.w3.org/2000/svg" width="1080"'
                 ' height="1920"/>')
        escribir("videos/demo/apoyo/bandeja.png", "PNGDATA")
        doc = self.armado(formato="horizontal", lado_personaje="derecha")
        self.verificar(doc, 1920, 1080, derecha=True)

    def test_horizontal_derecha_trozo_de_28_cabe_con_movimiento(self):
        self.escena(1, [{"palabra": "Yata", "inicio": 0.1, "fin": 0.6}])
        self.verificar_movimiento(
            "horizontal", 1920, 1080, derecha=True,
            lado_personaje="derecha", correcciones={"Yata": "A" * 28})

    def test_horizontal_derecha_trozo_de_29_falla(self):
        self.escena(1, [{"palabra": "Yata", "inicio": 0.1, "fin": 0.6}])
        correccion = "Atta" + "a" * 25
        self.config(formato="horizontal", lado_personaje="derecha",
                    correcciones={"Yata": correccion})
        code, out, err = self.armar()
        self.assertEqual((code, out), (1, ""))
        self.assertIn("tiene un subtítulo de 29 caracteres", err)
        self.assertFalse(os.path.exists("videos/demo/index.html"))

    def test_validar_lado(self):
        f = video_armar.validar_lado
        self.assertEqual(f(), "izquierda")
        for nombre in ("izquierda", "derecha"):
            self.assertEqual(f(nombre), nombre)
        for malo in ("arriba", "", "Derecha", None, 5, [], True):
            with self.subTest(valor=malo):
                with self.assertRaises(video_armar._Error) as c:
                    f(malo)
                self.assertEqual(str(c.exception), self.MENSAJE_LADO)
        self.assertEqual(video_armar.MENSAJE_LADO, self.MENSAJE_LADO)

    def test_docs_documentan_lado_personaje(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for nombre in ("README.md", "GUIA.md"):
            with self.subTest(doc=nombre):
                with open(os.path.join(raiz, nombre), encoding="utf-8") as f:
                    texto = " ".join(f.read().split())
                self.assertIn("lado_personaje", texto)
                self.assertIn(self.MENSAJE_LADO, texto)
