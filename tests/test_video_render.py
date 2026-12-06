import contextlib
import errno
import io
import json
import os
import shutil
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


def medicion_json(**cambios):
    datos = {
        "input_i": "-23.54", "input_tp": "-4.10", "input_lra": "7.30",
        "input_thresh": "-34.20", "output_i": "-16.10", "output_tp": "-1.50",
        "output_lra": "6.00", "output_thresh": "-26.60",
        "normalization_type": "dynamic", "target_offset": "0.10",
    }
    datos.update(cambios)
    return "[Parsed_loudnorm_0 @ 0x1]\n" + json.dumps(datos, indent=4) + "\n"


class Simulado:
    """Stand-in for subprocess.run: records calls, writes output files."""

    def __init__(
        self, falla=None, probe=None, excepcion=None, detalle=None, medicion=None
    ):
        self.medicion = medicion_json() if medicion is None else medicion
        self.llamadas = []
        self.falla = falla
        self.detalle = ("salida rota", "") if detalle is None else detalle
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
            return subprocess.CompletedProcess(argv, 3, *self.detalle)
        if etapa == "render":
            destino = argv[argv.index(video_render.OPCION_SALIDA) + 1]
            with open(destino, "wb") as f:
                f.write(b"bruto")
        elif etapa == "ffmpeg" and argv[-1] == "-":
            assert "-vn" in argv
            assert any("print_format=json" in a for a in argv)
            return subprocess.CompletedProcess(argv, 0, "", self.medicion)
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
            ["check", "snapshot", "render", "ffmpeg", "ffmpeg", "ffprobe"],
        )
        with open("videos/demo/out/demo.mp4", "rb") as f:
            self.assertEqual(f.read(), b"final")
        self.assertEqual(self.residuos(), [])
        ffmpeg = sim.llamadas[4]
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


class DosPasadas(Base):
    def config(self, texto):
        with open("videos/demo/config.json", "w") as f:
            f.write(texto)

    def hay_afftdn(self, sim):
        return any("afftdn" in a for argv in sim.llamadas for a in argv)

    def test_primera_pasada(self):
        self.armar()
        sim = Simulado()
        self.assertEqual(self.correr(sim)[0], 0)
        medir = sim.llamadas[3]
        self.assertEqual(
            medir,
            [
                "ffmpeg", "-y", "-i", medir[3], "-vn", "-af",
                "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json",
                "-f", "null", "-",
            ],
        )
        self.assertFalse(os.path.exists("-"))

    def test_segunda_pasada_usa_lo_medido(self):
        self.armar()
        sim = Simulado()
        self.assertEqual(self.correr(sim)[0], 0)
        aplicar = sim.llamadas[4]
        for clave, esperado in (
            ("-c:v", "copy"), ("-c:a", "aac"), ("-ar", "48000"), ("-b:a", "192k"),
        ):
            self.assertEqual(aplicar[aplicar.index(clave) + 1], esperado)
        self.assertEqual(
            aplicar[aplicar.index("-af") + 1],
            "loudnorm=I=-16:TP=-1.5:LRA=11:measured_I=-23.54:measured_TP=-4.1"
            ":measured_LRA=7.3:measured_thresh=-34.2",
        )

    def test_false_ausente_o_ilegible_no_reduce(self):
        self.armar()
        for texto in ('{"reducir_ruido": false}', "{}", "no es json", "[1]", None):
            with self.subTest(texto=texto):
                if texto is not None:
                    self.config(texto)
                sim = Simulado()
                code, out, err = self.correr(sim)
                self.assertEqual((code, err), (0, ""))
                self.assertFalse(self.hay_afftdn(sim))

    def test_true_reduce_en_ambas_pasadas_antes_de_loudnorm(self):
        self.armar()
        self.config('{"reducir_ruido": true}')
        sim = Simulado()
        self.assertEqual(self.correr(sim)[0], 0)
        for argv in sim.llamadas[3:5]:
            filtro = argv[argv.index("-af") + 1]
            self.assertTrue(filtro.startswith(video_render.FILTRO_RUIDO + ","))
            self.assertLess(filtro.index("afftdn"), filtro.index("loudnorm"))
        for argv in sim.llamadas[:3] + sim.llamadas[5:]:
            self.assertFalse(any("afftdn" in a for a in argv))

    def test_valor_invalido(self):
        self.armar()
        os.makedirs("videos/demo/out")
        with open("videos/demo/out/demo.mp4", "wb") as f:
            f.write(b"viejo")
        for valor in ('"si"', "1", "0", "null", "[]", '"true"'):
            with self.subTest(valor=valor):
                self.config('{"reducir_ruido": %s}' % valor)
                sim = Simulado()
                code, out, err = self.correr(sim)
                self.assertEqual(
                    (code, out, err),
                    (1, "", "reducir_ruido de config.json debe ser true o false\n"),
                )
                self.assertEqual(sim.llamadas, [])
                with open("videos/demo/out/demo.mp4", "rb") as f:
                    self.assertEqual(f.read(), b"viejo")
                self.assertEqual(self.residuos(), [])

    def test_valor_invalido_sin_mp4_previo(self):
        self.armar()
        self.config('{"reducir_ruido": "si"}')
        self.assertEqual(self.correr(Simulado())[0], 1)
        self.assertFalse(os.path.exists("videos/demo/out/demo.mp4"))

    def test_validacion_despues_de_carpeta_index_y_herramientas(self):
        self.config('{"reducir_ruido": "si"}')
        code, out, err = self.correr(Simulado())
        self.assertEqual(err, FALTA)
        self.armar()
        code, out, err = self.correr(Simulado(), which=lambda n: None)
        self.assertNotIn("reducir_ruido", err)

    def test_medicion_ilegible(self):
        self.armar()
        base = json.loads(medicion_json().split("\n", 1)[1])
        casos = [
            "",
            "sin json",
            "{no es json}",
            "[1]",
            json.dumps({k.replace("input_", "measured_"): v for k, v in base.items()}),
            medicion_json(input_i="-inf"),
            medicion_json(input_tp="nan"),
            medicion_json(input_lra="abc"),
            medicion_json(input_thresh=None),
            medicion_json(input_i=["1"]),
        ]
        for medicion in casos:
            with self.subTest(medicion=medicion):
                os.makedirs("videos/demo/out", exist_ok=True)
                with open("videos/demo/out/demo.mp4", "wb") as f:
                    f.write(b"viejo")
                sim = Simulado(medicion=medicion)
                code, out, err = self.correr(sim)
                self.assertEqual((code, out), (1, ""))
                self.assertIn("ffmpeg no devolvió la medición del volumen", err)
                self.assertNotIn("Traceback", err)
                self.assertEqual(sim.etapas().count("ffmpeg"), 1)
                self.assertNotIn("ffprobe", sim.etapas())
                with open("videos/demo/out/demo.mp4", "rb") as f:
                    self.assertEqual(f.read(), b"viejo")
                self.assertEqual(self.residuos(), [])

    def test_falla_la_segunda_pasada(self):
        self.armar()
        os.makedirs("videos/demo/out")
        with open("videos/demo/out/demo.mp4", "wb") as f:
            f.write(b"viejo")

        class Segunda(Simulado):
            def __call__(self, argv, **kw):
                if argv[0] == "ffmpeg" and argv[-1] != "-":
                    self.llamadas.append(list(argv))
                    return subprocess.CompletedProcess(argv, 3, "", "roto")
                return super().__call__(argv, **kw)

        sim = Segunda()
        code, out, err = self.correr(sim)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("código 3", err)
        self.assertNotIn("ffprobe", sim.etapas())
        with open("videos/demo/out/demo.mp4", "rb") as f:
            self.assertEqual(f.read(), b"viejo")
        self.assertEqual(self.residuos(), [])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "sin ffmpeg")
class ConFfmpegReal(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def ejecutar(self, *argv):
        return subprocess.run(
            ["ffmpeg", "-hide_banner", "-nostats", "-y", *argv],
            capture_output=True, text=True, check=True,
        )

    def sintetico(self):
        """Tone ("voice") in 0-2 s and 4-6 s, low white noise all along."""
        ruta = os.path.join(self.tmp.name, "voz.wav")
        self.ejecutar(
            "-f", "lavfi", "-i", "sine=f=440:d=6:r=48000",
            "-f", "lavfi", "-i", "anoisesrc=d=6:c=white:a=0.02:r=48000",
            "-filter_complex",
            "[0]volume=0:enable='between(t,2,4)'[v];"
            "[v][1]amix=inputs=2:duration=first:normalize=0",
            ruta,
        )
        return ruta

    def nivel_en_pausa(self, entrada, filtro=None):
        cadena = "atrim=2.5:3.5,volumedetect"
        if filtro:
            cadena = f"{filtro},{cadena}"
        res = self.ejecutar("-i", entrada, "-af", cadena, "-f", "null", "-")
        for linea in res.stderr.splitlines():
            if "mean_volume:" in linea:
                return float(linea.split("mean_volume:")[1].split("dB")[0])
        self.fail(res.stderr)

    def test_reduccion_de_al_menos_6_db_en_las_pausas(self):
        ruta = self.sintetico()
        sin = self.nivel_en_pausa(ruta)
        con = self.nivel_en_pausa(ruta, video_render.FILTRO_RUIDO)
        self.assertGreaterEqual(sin - con, 6.0, (sin, con))

    def test_audio_aac_48k_192k(self):
        ruta = self.sintetico()
        salida = os.path.join(self.tmp.name, "a.mp4")
        self.ejecutar("-i", ruta, "-c:a", "aac", "-ar", "48000", "-b:a", "192k", salida)
        res = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
             "stream=codec_name,sample_rate,bit_rate", "-of", "json", salida],
            capture_output=True, text=True, check=True,
        )
        flujo = json.loads(res.stdout)["streams"][0]
        self.assertEqual(flujo["codec_name"], "aac")
        self.assertEqual(flujo["sample_rate"], "48000")
        self.assertAlmostEqual(int(flujo["bit_rate"]), 192000, delta=20000)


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

    def test_check_muestra_salida_multilinea_larga_completa(self):
        self.armar()
        error = "Error: clip-7 " + "x" * 280 + " en index.html:42"
        salida = "".join(f"Revisando clip-{i}: bien\n" for i in range(12))
        salida += error + "\n"
        code, out, err = self.correr(
            Simulado(falla="check", detalle=(salida, "Aviso: 1 error\n"))
        )
        self.assertEqual((code, out), (1, ""))
        self.assertGreater(len(salida), 300)
        self.assertIn(f"\n  {error}\n", err)
        self.assertIn("\n  Revisando clip-0: bien\n", err)
        self.assertIn("\n  Aviso: 1 error\n", err)
        self.assertNotIn("\\n", err)

    def test_detalle_recortado_por_lineas(self):
        self.armar()
        salida = "".join(f"linea {i}\n" for i in range(50))
        salida += "y" * 900 + "\n"
        code, _, err = self.correr(Simulado(falla="check", detalle=(salida, "")))
        self.assertEqual(code, 1)
        self.assertIn("\n  linea 0\n", err)
        self.assertIn("\n  linea 19\n", err)
        self.assertNotIn("linea 20\n", err)
        self.assertIn("31 líneas más", err)
        self.assertLess(len(err), 1500)

    def test_linea_de_detalle_recortada_a_500(self):
        self.armar()
        code, _, err = self.correr(
            Simulado(falla="check", detalle=("z" * 500 + "\n" + "w" * 501, ""))
        )
        self.assertEqual(code, 1)
        self.assertIn("\n  " + "z" * 500 + "\n", err)
        self.assertIn("\n  " + "w" * 500 + "…\n", err)
        self.assertNotIn("w" * 501, err)

    def test_detalle_con_caracteres_de_control(self):
        self.armar()
        code, _, err = self.correr(
            Simulado(falla="check", detalle=("mal\x1b[31m rojo\n", ""))
        )
        self.assertEqual(code, 1)
        self.assertNotIn("\x1b", err)
        self.assertIn("mal", err)

    def test_otras_etapas_muestran_su_salida(self):
        self.armar()
        for etapa in ("snapshot", "render", "ffmpeg"):
            with self.subTest(etapa=etapa):
                code, _, err = self.correr(
                    Simulado(falla=etapa, detalle=("", f"fallo de {etapa}\n"))
                )
                self.assertEqual(code, 1)
                self.assertIn(f"\n  fallo de {etapa}\n", err)

    def test_sin_salida_no_agrega_detalle(self):
        self.armar()
        code, _, err = self.correr(Simulado(falla="check", detalle=("", "  \n")))
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "hyperframes check falló (código 3);"
            " revisa la instalación y vuelve a ejecutar\n",
        )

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
        self.assertIn("permiso denegado", err)
        self.assertNotIn("Permission denied", err)
        self.assertIn("revisa los permisos", err)
        self.sin_cambios()

    def test_motivos_de_error_en_espanol(self):
        casos = {
            errno.EPERM: "operación no permitida",
            errno.ENOENT: "no existe",
            errno.EACCES: "permiso denegado",
            errno.ENOSPC: "no queda espacio en el disco",
            errno.EROFS: "sistema de archivos de solo lectura",
        }
        self.armar()
        for numero, texto in casos.items():
            with self.subTest(texto=texto):
                self.viejo()
                exc = OSError(numero, "English text")
                with mock.patch.object(video_render.os, "replace", side_effect=exc):
                    code, out, err = self.correr(Simulado())
                self.assertEqual((code, out), (1, ""))
                self.assertIn(texto, err)
                self.assertNotIn("English text", err)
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


MENSAJE_FORMATO = (
    'formato de config.json debe ser "vertical", "horizontal" o "cuadrado"\n'
)


class Formato(Base):
    def config(self, texto):
        with open("videos/demo/config.json", "w", encoding="utf-8") as f:
            f.write(texto if isinstance(texto, str) else json.dumps(texto))

    def salidas(self):
        salida = "videos/demo/out"
        return sorted(os.listdir(salida)) if os.path.isdir(salida) else []

    def test_horizontal_y_cuadrado_cambian_el_nombre_y_la_medida(self):
        casos = (
            ("horizontal", 1920, 1080, "-horizontal"),
            ("cuadrado", 1080, 1080, "-cuadrado"),
        )
        for formato, ancho, alto, sufijo in casos:
            with self.subTest(formato=formato):
                self.armar()
                self.config({"personaje": "luna", "formato": formato})
                code, out, err = self.correr(
                    Simulado(probe=probe_json(ancho, alto))
                )
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(
                    out,
                    f"Video listo: videos/demo/out/demo{sufijo}.mp4"
                    " (12.4 s)\n",
                )
                self.assertEqual(self.salidas(), [f"demo{sufijo}.mp4"])
                os.remove(f"videos/demo/out/demo{sufijo}.mp4")

    def test_medida_de_otro_formato_no_publica(self):
        self.armar()
        self.config({"personaje": "luna", "formato": "horizontal"})
        code, out, err = self.correr(Simulado(probe=probe_json(1080, 1920)))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("1080×1920", err)
        self.assertIn("se esperaba 1920×1080", err)
        self.assertIn(
            "se esperaba 1920×1080 por el formato horizontal de config.json;"
            " no se publicó el mp4. Ejecuta de nuevo atta-video video armar"
            " y luego atta-video video render", err)
        self.assertEqual(self.salidas(), [])

    def test_vertical_rechaza_un_video_horizontal(self):
        self.armar()
        self.config({"personaje": "luna", "formato": "vertical"})
        code, out, err = self.correr(Simulado(probe=probe_json(1920, 1080)))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("se esperaba 1080×1920", err)
        self.assertEqual(self.salidas(), [])

    def test_no_toca_el_mp4_de_otro_formato_y_sobrescribe_el_propio(self):
        self.armar()
        self.config({"personaje": "luna", "formato": "horizontal"})
        os.makedirs("videos/demo/out")
        for nombre in ("demo.mp4", "demo-horizontal.mp4"):
            with open(f"videos/demo/out/{nombre}", "wb") as f:
                f.write(b"viejo")
        code, _, _ = self.correr(Simulado(probe=probe_json(1920, 1080)))
        self.assertEqual(code, 0)
        with open("videos/demo/out/demo.mp4", "rb") as f:
            self.assertEqual(f.read(), b"viejo")
        with open("videos/demo/out/demo-horizontal.mp4", "rb") as f:
            self.assertEqual(f.read(), b"final")
        self.assertEqual(self.salidas(), ["demo-horizontal.mp4", "demo.mp4"])

    def test_config_ausente_ilegible_o_sin_formato_es_vertical(self):
        casos = (None, "{", "[]", "null", '"x"', '{"personaje": "luna"}')
        for texto in casos:
            with self.subTest(config=texto):
                self.armar()
                if os.path.exists("videos/demo/config.json"):
                    os.remove("videos/demo/config.json")
                if texto is not None:
                    self.config(texto)
                code, out, err = self.correr(Simulado())
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(
                    out, "Video listo: videos/demo/out/demo.mp4 (12.4 s)\n"
                )
                os.remove("videos/demo/out/demo.mp4")

    def test_config_binaria_o_directorio_es_vertical(self):
        self.armar()
        with open("videos/demo/config.json", "wb") as f:
            f.write(b"\xff\xfe\x00")
        code, _, err = self.correr(Simulado())
        self.assertEqual((code, err), (0, ""))
        os.remove("videos/demo/config.json")
        os.mkdir("videos/demo/config.json")
        code, _, err = self.correr(Simulado())
        self.assertEqual((code, err), (0, ""))

    def test_formato_invalido_no_ejecuta_nada(self):
        for valor in ("panorámico", None, 5, "Horizontal", "", []):
            with self.subTest(valor=valor):
                self.armar()
                self.config({"personaje": "luna", "formato": valor})
                sim = Simulado()
                code, out, err = self.correr(sim)
                self.assertEqual((code, out, err), (1, "", MENSAJE_FORMATO))
                self.assertEqual(sim.llamadas, [])
                self.assertEqual(self.salidas(), [])


if __name__ == "__main__":
    unittest.main()
