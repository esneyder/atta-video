import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from atta_video import video_render
from atta_video.cli import main

FALTA = "Falta armar el video. Ejecuta: atta-video video armar videos/demo\n"


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def probe_json(ancho=1080, alto=1920, duracion="12.43"):
    return json.dumps(
        {
            "streams": [{"width": ancho, "height": alto}],
            "format": {"duration": duracion},
        }
    )


class Simulado:
    """Stand-in for subprocess.run: records calls, writes output files."""

    def __init__(self, falla=None, probe=None, excepcion=None):
        self.llamadas = []
        self.falla = falla
        self.probe = probe if probe is not None else probe_json()
        self.excepcion = excepcion

    def etapas(self):
        return [self.etapa(a) for a in self.llamadas]

    @staticmethod
    def etapa(argv):
        if argv[0] == "hyperframes":
            return argv[1]
        return argv[0]

    def __call__(self, argv, **kwargs):
        self.llamadas.append(list(argv))
        assert kwargs.get("timeout"), "every subprocess needs a timeout"
        etapa = self.etapa(argv)
        if self.excepcion and etapa == self.excepcion[0]:
            raise self.excepcion[1]
        if etapa == self.falla:
            return subprocess.CompletedProcess(argv, 3, "salida rota", "")
        if etapa == "render":
            destino = argv[argv.index(video_render.OPCION_SALIDA) + 1]
            with open(destino, "wb") as f:
                f.write(b"bruto")
        elif etapa == "ffmpeg":
            with open(argv[-1], "wb") as f:
                f.write(b"final")
        elif etapa == "ffprobe":
            return subprocess.CompletedProcess(argv, 0, self.probe, "")
        return subprocess.CompletedProcess(argv, 0, "", "")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cwd = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, self.cwd)
        os.makedirs("videos/demo")

    def armar(self):
        with open("videos/demo/index.html", "w") as f:
            f.write("<html></html>")

    def correr(self, simulado, argv=("video", "render", "videos/demo"), which=None):
        which = which or (lambda nombre: f"/bin/{nombre}")
        with mock.patch.object(video_render.subprocess, "run", simulado), \
                mock.patch.object(video_render.shutil, "which", which):
            return run(list(argv))

    def residuos(self):
        salida = "videos/demo/out"
        if not os.path.isdir(salida):
            return []
        return [n for n in os.listdir(salida) if n != "demo.mp4"]


class NoArmado(Base):
    def test_sin_index_html(self):
        sim = Simulado()
        code, out, err = self.correr(sim)
        self.assertEqual((code, out, err), (1, "", FALTA))
        self.assertEqual(sim.llamadas, [])
        self.assertFalse(os.path.exists("videos/demo/out"))

    def test_index_html_es_directorio(self):
        os.mkdir("videos/demo/index.html")
        sim = Simulado()
        code, out, err = self.correr(sim)
        self.assertEqual((code, out, err), (1, "", FALTA))
        self.assertEqual(sim.llamadas, [])

    def test_barra_final(self):
        code, out, err = self.correr(
            Simulado(), ("video", "render", "videos/demo/")
        )
        self.assertEqual((code, out, err), (1, "", FALTA))

    def test_carpeta_inexistente_nul_y_vacia(self):
        for ruta in ("videos/nada", "videos/\0x", ""):
            with self.subTest(ruta=ruta):
                sim = Simulado()
                code, out, err = self.correr(sim, ("video", "render", ruta))
                self.assertEqual((code, out), (1, ""))
                self.assertIn("No existe la carpeta de video", err)
                self.assertIn("atta-video video nuevo <nombre>", err)
                self.assertNotIn("Traceback", err)
                self.assertEqual(sim.llamadas, [])


class Herramientas(Base):
    def test_falta_cada_herramienta(self):
        self.armar()
        esperado = {
            "hyperframes": "npm install -g hyperframes@0.10.11",
            "ffmpeg": "brew install ffmpeg",
            "ffprobe": "brew install ffmpeg",
        }
        for nombre, instalar in esperado.items():
            with self.subTest(nombre=nombre):
                sim = Simulado()
                which = lambda n, f=nombre: None if n == f else f"/bin/{n}"
                code, out, err = self.correr(sim, which=which)
                self.assertEqual((code, out), (1, ""))
                self.assertIn(nombre, err)
                self.assertIn(instalar, err)
                self.assertIn("vuelve a ejecutar", err)
                self.assertEqual(sim.llamadas, [])

    def test_faltan_todas_una_linea_por_herramienta(self):
        self.armar()
        code, out, err = self.correr(Simulado(), which=lambda n: None)
        self.assertEqual(code, 1)
        self.assertEqual(len(err.strip().splitlines()), 3)


class Exito(Base):
    def test_camino_feliz(self):
        self.armar()
        sim = Simulado()
        code, out, err = self.correr(sim)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(
            out, "Video listo: videos/demo/out/demo.mp4 (12.4 s)\n"
        )
        self.assertEqual(
            sim.etapas(),
            ["check", "snapshot", "render", "ffmpeg", "ffprobe"],
        )
        with open("videos/demo/out/demo.mp4", "rb") as f:
            self.assertEqual(f.read(), b"final")
        self.assertEqual(self.residuos(), [])
        ffmpeg = sim.llamadas[3]
        self.assertTrue(any("loudnorm" in a for a in ffmpeg))
        self.assertEqual(ffmpeg[ffmpeg.index("-c:v") + 1], "copy")

    def test_argumentos_exactos_de_hyperframes(self):
        self.armar()
        sim = Simulado()
        code, _, _ = self.correr(sim)
        self.assertEqual(code, 0)
        check, snapshot, render = sim.llamadas[:3]
        self.assertEqual(check, ["hyperframes", "check", "videos/demo"])
        self.assertEqual(snapshot, ["hyperframes", "snapshot", "videos/demo"])
        # the composition defines the resolution: no size flags at all
        self.assertEqual(len(render), 5)
        self.assertEqual(render[:4], ["hyperframes", "render", "videos/demo", "--output"])
        self.assertTrue(render[4].startswith("videos/demo/out/"))
        for argv in sim.llamadas[:3]:
            for flag in ("--width", "--height", "--resolution"):
                self.assertNotIn(flag, argv)

    def test_barra_final_misma_salida(self):
        self.armar()
        code, out, err = self.correr(
            Simulado(), ("video", "render", "videos/demo/")
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            out, "Video listo: videos/demo/out/demo.mp4 (12.4 s)\n"
        )

    def test_reemplaza_mp4_anterior(self):
        self.armar()
        os.makedirs("videos/demo/out")
        with open("videos/demo/out/demo.mp4", "wb") as f:
            f.write(b"viejo")
        code, _, _ = self.correr(Simulado())
        self.assertEqual(code, 0)
        with open("videos/demo/out/demo.mp4", "rb") as f:
            self.assertEqual(f.read(), b"final")


class Fallos(Base):
    def viejo(self):
        os.makedirs("videos/demo/out", exist_ok=True)
        with open("videos/demo/out/demo.mp4", "wb") as f:
            f.write(b"viejo")

    def sin_cambios(self):
        with open("videos/demo/out/demo.mp4", "rb") as f:
            self.assertEqual(f.read(), b"viejo")
        self.assertEqual(self.residuos(), [])

    def test_etapa_con_codigo_distinto_de_cero(self):
        self.armar()
        orden = ["check", "snapshot", "render", "ffmpeg"]
        for i, etapa in enumerate(orden):
            with self.subTest(etapa=etapa):
                self.viejo()
                sim = Simulado(falla=etapa)
                code, out, err = self.correr(sim)
                self.assertEqual((code, out), (1, ""))
                self.assertIn(etapa, err)
                self.assertIn("código 3", err)
                self.assertEqual(sim.etapas(), orden[: i + 1])
                self.sin_cambios()

    def test_check_muestra_la_salida_de_hyperframes(self):
        self.armar()
        code, out, err = self.correr(Simulado(falla="check"))
        self.assertIn("salida rota", err)

    def test_tiempo_agotado_y_oserror(self):
        self.armar()
        for exc in (
            subprocess.TimeoutExpired("x", 5),
            FileNotFoundError(2, "No such file"),
        ):
            with self.subTest(exc=type(exc).__name__):
                self.viejo()
                sim = Simulado(excepcion=("render", exc))
                code, out, err = self.correr(sim)
                self.assertEqual((code, out), (1, ""))
                self.assertIn("render", err)
                self.assertIn("vuelve a ejecutar", err)
                self.assertNotIn("Traceback", err)
                self.sin_cambios()

    def test_ffprobe_invalido(self):
        self.armar()
        casos = [
            probe_json(720, 1280),
            probe_json(1080, 1920, "abc"),
            probe_json(1080, 1920, "nan"),
            "",
            "no es json",
            "[]",
            json.dumps({"streams": [], "format": {}}),
        ]
        for probe in casos:
            with self.subTest(probe=probe):
                self.viejo()
                code, out, err = self.correr(Simulado(probe=probe))
                self.assertEqual((code, out), (1, ""))
                self.assertTrue("ffprobe" in err or "1080×1920" in err)
                self.assertNotIn("Traceback", err)
                self.sin_cambios()

    def test_os_replace_falla(self):
        self.armar()
        self.viejo()
        with mock.patch.object(
            video_render.os, "replace", side_effect=OSError(13, "Permission denied")
        ):
            code, out, err = self.correr(Simulado())
        self.assertEqual((code, out), (1, ""))
        self.assertIn("Permission denied", err)
        self.assertIn("revisa los permisos", err)
        self.sin_cambios()

    def test_out_no_se_puede_crear(self):
        self.armar()
        with open("videos/demo/out", "w") as f:
            f.write("archivo")
        sim = Simulado()
        code, out, err = self.correr(sim)
        self.assertEqual((code, out), (1, ""))
        self.assertNotIn("Traceback", err)
        self.assertEqual(sim.llamadas, [])

    def test_ctrl_c_borra_temporales(self):
        self.armar()
        self.viejo()
        sim = Simulado(excepcion=("ffmpeg", KeyboardInterrupt()))
        with self.assertRaises(KeyboardInterrupt):
            with mock.patch.object(video_render.subprocess, "run", sim), \
                    mock.patch.object(
                        video_render.shutil, "which", lambda n: "/bin/" + n
                    ):
                main(["video", "render", "videos/demo"])
        self.sin_cambios()


class Cli(Base):
    def test_help_del_grupo(self):
        code, out, err = run(["video", "--help"])
        self.assertEqual(code, 0)
        self.assertIn("{nuevo,voz,bocas,armar,render}", out)
        self.assertIn("render", out)

    def test_help_en_espanol_a_40_y_80(self):
        for cols in ("40", "80"):
            with mock.patch.dict(os.environ, {"COLUMNS": cols}):
                code, out, err = run(["video", "render", "--help"])
            self.assertEqual((code, err), (0, ""))
            self.assertIn("carpeta", out)
            self.assertIn("uso:", out.lower())
            for ingles in ("usage", "positional arguments", "options:", "show this"):
                self.assertNotIn(ingles, out.lower())
            for linea in out.splitlines():
                self.assertLessEqual(len(linea), int(cols))

    def test_sin_carpeta(self):
        code, out, err = run(["video", "render"])
        self.assertEqual(code, 2)
        self.assertIn(
            "falta la carpeta del video. Escribe: atta-video video render"
            " videos/<nombre>",
            err,
        )
        self.assertNotIn("usage", err.lower())

    def test_comando_desconocido_tras_video(self):
        code, out, err = run(["video", "exportar"])
        self.assertEqual(code, 2)
        self.assertIn("Comando desconocido", err)

    def test_regresion_otros_comandos(self):
        for sub in ("nuevo", "voz", "bocas", "armar"):
            code, out, err = run(["video", sub, "--help"])
            self.assertEqual(code, 0, sub)
        code, out, err = run(["video", "voz", "videos/nada"])
        self.assertEqual(code, 1)
        code, out, err = run(["video", "bocas", "videos/nada"])
        self.assertEqual(code, 1)
        self.assertIn("No existe la carpeta de video", err)


if __name__ == "__main__":
    unittest.main()
