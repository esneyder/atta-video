import base64
import contextlib
import io
import json
import os
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zlib
from unittest import mock

from atta_video.cli import main
from atta_video.ejemplo import crear_personaje

ZONA = "10,10 40,10 40,40 10,40"
PIVOTE = "10,10"


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def png(ancho, alto):
    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    fila = b"\x00" + b"\x00\x00\x00\xff" * ancho
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", ancho, alto, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(fila * alto))
        + chunk(b"IEND", b"")
    )


def arbol(carpeta):
    found = {}
    for raiz, _dirs, files in os.walk(carpeta):
        found[os.path.relpath(raiz, carpeta)] = None
        for nombre in files:
            ruta = os.path.join(raiz, nombre)
            with open(ruta, "rb") as f:
                found[os.path.relpath(ruta, carpeta)] = f.read()
    return found


class VarianteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cwd = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, self.cwd)
        crear_personaje("ana")
        self.ruta = "personajes/ana"

    def variante(self, nuevo="frente-2", base="frente", zona=ZONA,
                 pivote=PIVOTE, grados="-10", personaje=None):
        return run([
            "personaje", "variante", personaje or self.ruta, base, nuevo,
            "--zona", zona, "--pivote", pivote, "--grados", grados,
        ])

    def datos(self):
        with open(os.path.join(self.ruta, "personaje.json"), encoding="utf-8") as f:
            return json.load(f)

    def assert_error(self, resultado, mensaje):
        code, out, err = resultado
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertEqual(err, mensaje + "\n")

    def assert_sin_cambios(self, argv_kwargs, mensaje):
        antes = arbol(self.ruta)
        self.assert_error(self.variante(**argv_kwargs), mensaje)
        self.assertEqual(arbol(self.ruta), antes)

    # --- success -------------------------------------------------------

    def test_exito_svg(self):
        antes = self.datos()
        code, out, err = self.variante()
        self.assertEqual(code, 0)
        self.assertEqual(
            out, "Pose frente-2 creada desde frente (zona girada -10°)\n"
        )
        self.assertEqual(err, "")
        datos = self.datos()
        nueva = datos["poses"][-1]
        esperada = dict(antes["poses"][0])
        esperada.update(nombre="frente-2", archivo="poses/frente-2.svg")
        self.assertEqual(nueva, esperada)
        self.assertEqual(datos["poses"][:-1], antes["poses"])
        antes["poses"] = datos["poses"]
        self.assertEqual(datos, antes)
        self.assertEqual(run(["personaje", "validar", self.ruta])[0], 0)

    def test_estructura_svg(self):
        self.variante()
        ruta = os.path.join(self.ruta, "poses", "frente-2.svg")
        with open(ruta, encoding="utf-8") as f:
            texto = f.read()
        raiz = ET.fromstring(texto)
        self.assertEqual(raiz.get("width"), "64")
        self.assertEqual(raiz.get("height"), "64")
        self.assertEqual(raiz.get("viewBox"), "0 0 64 64")
        self.assertIn('rotate(-10 10 10)', texto)
        self.assertEqual(texto.count("<clipPath"), 2)
        self.assertIn("evenodd", texto)
        self.assertEqual(texto.count("<polygon"), 1)
        # The base drawing (its face rect) appears once, inside <defs>.
        self.assertEqual(texto.count('rx="10"'), 1)
        self.assertEqual(texto.count("<use"), 2)
        ns = "{http://www.w3.org/2000/svg}"
        defs = raiz.find(ns + "defs")
        self.assertIsNotNone(defs)
        self.assertEqual(len(list(raiz.iter(ns + "rect"))), 1)
        self.assertEqual(
            len([e for e in defs.iter(ns + "rect")]), 1
        )

    def test_grados_aceptan_igual_y_decimales(self):
        code, out, _ = run([
            "personaje", "variante", self.ruta, "frente", "a",
            "--zona", ZONA, "--pivote", PIVOTE, "--grados=-10",
        ])
        self.assertEqual((code, out), (0, "Pose a creada desde frente (zona girada -10°)\n"))
        code, out, _ = self.variante(nuevo="b", grados="-7.5")
        self.assertEqual((code, out), (0, "Pose b creada desde frente (zona girada -7.5°)\n"))
        code, out, _ = self.variante(nuevo="c", grados="10.0")
        self.assertEqual(out, "Pose c creada desde frente (zona girada 10°)\n")

    def test_limites_de_grados_validos(self):
        self.assertEqual(self.variante(nuevo="a", grados="-90")[0], 0)
        self.assertEqual(self.variante(nuevo="b", grados="90")[0], 0)

    def test_exito_png(self):
        with open(os.path.join(self.ruta, "dibujo.png"), "wb") as f:
            f.write(png(30, 20))
        datos = self.datos()
        datos["poses"][0]["archivo"] = "dibujo.png"
        with open(os.path.join(self.ruta, "personaje.json"), "w") as f:
            json.dump(datos, f)
        code, out, err = self.variante(zona="2,2 20,2 20,10")
        self.assertEqual((code, err), (0, ""))
        ruta = os.path.join(self.ruta, "poses", "frente-2.svg")
        with open(ruta, encoding="utf-8") as f:
            texto = f.read()
        raiz = ET.fromstring(texto)
        self.assertEqual(raiz.get("viewBox"), "0 0 30 20")
        # The PNG is embedded: an SVG shown as <img> (hoja, video) loads no
        # external file, so a relative href would leave the pose empty.
        ns = "{http://www.w3.org/2000/svg}"
        imagenes = list(raiz.iter(ns + "image"))
        self.assertEqual(len(imagenes), 1)
        href = imagenes[0].get("href")
        prefijo = "data:image/png;base64,"
        self.assertTrue(href.startswith(prefijo), href[:40])
        self.assertEqual(base64.b64decode(href[len(prefijo):]), png(30, 20))
        self.assertNotIn("dibujo.png", texto)
        self.assertEqual(
            [e.get("href") for e in raiz.iter() if e.get("href")
             and not e.get("href").startswith(("#", "data:"))],
            [],
        )
        self.assertEqual(
            sorted(os.listdir(os.path.join(self.ruta, "poses"))), ["frente-2.svg"]
        )
        self.assertFalse(os.path.exists(os.path.join(self.ruta, "poses", "dibujo.png")))
        self.assertEqual(run(["personaje", "validar", self.ruta])[0], 0)

    def test_ids_de_la_base_no_chocan(self):
        ruta = os.path.join(self.ruta, "pose_frente.svg")
        with open(ruta, encoding="utf-8") as f:
            texto = f.read()
        texto = texto.replace("<rect", '<rect id="atta-variante-base"')
        with open(ruta, "w", encoding="utf-8") as f:
            f.write(texto)
        self.assertEqual(self.variante()[0], 0)
        with open(os.path.join(self.ruta, "poses", "frente-2.svg"), encoding="utf-8") as f:
            raiz = ET.fromstring(f.read())
        ids = [e.get("id") for e in raiz.iter() if e.get("id")]
        self.assertEqual(len(ids), len(set(ids)))

    def test_ruta_con_barra_final(self):
        code, out, _ = self.variante(personaje=self.ruta + "/")
        self.assertEqual(code, 0)

    # --- errors (AC 3) -------------------------------------------------

    def test_pose_base_inexistente(self):
        self.assert_sin_cambios(dict(base="zzz"), "No existe la pose zzz en ana")

    def test_nombre_repetido(self):
        self.assert_sin_cambios(
            dict(nuevo="perfil"), "Ya existe la pose perfil en ana"
        )

    def test_menos_de_tres_puntos(self):
        self.assert_sin_cambios(
            dict(zona="1,1 2,2"), "La zona necesita al menos 3 puntos"
        )
        self.assert_sin_cambios(
            dict(zona=""), "La zona necesita al menos 3 puntos"
        )

    def test_grados_fuera_de_rango(self):
        for g in ("91", "-91", "90.0001", "-90.0001", "1e3"):
            self.assert_sin_cambios(
                dict(grados=g), "Los grados deben estar entre -90 y 90"
            )

    # --- more failure paths -------------------------------------------

    def test_carpeta_inexistente(self):
        self.assert_error(
            self.variante(personaje="personajes/zz"),
            "La carpeta personajes/zz no existe",
        )

    def test_nombre_nuevo_no_valido(self):
        for nombre in ("../x", "a\x01b", "a/b"):
            antes = arbol(self.ruta)
            code, out, err = self.variante(nuevo=nombre)
            self.assertEqual((code, out), (1, ""))
            self.assertTrue(err.startswith("Nombre de pose no válido: "), err)
            self.assertTrue(err.endswith(
                ". Usa letras, números, guiones o guiones bajos.\n"), err)
            self.assertNotIn("\x01", err)
            self.assertEqual(arbol(self.ruta), antes)

    def test_svg_existente_no_se_sobrescribe(self):
        os.makedirs(os.path.join(self.ruta, "poses"))
        with open(os.path.join(self.ruta, "poses", "frente-2.svg"), "w") as f:
            f.write("mio")
        self.assert_sin_cambios(
            dict(),
            "Ya existe poses/frente-2.svg; usa otro nombre o bórralo",
        )

    def test_zona_mal_formada(self):
        msg = (
            'Cada punto de la zona debe ser x,y con números.'
            ' Ejemplo: --zona "0,0 10,0 10,10"'
        )
        for zona in ("1,1 2,2 x,3", "1,1 2,2 3", "1,1 2,2 3,4,5",
                     "1,1 2,2 nan,3", "1,1 2,2 inf,3", "1,1 2,2 1e999,3",
                     "1,1 2,2 3,\x01"):
            self.assert_sin_cambios(dict(zona=zona), msg)

    def test_zona_limites(self):
        punto = " ".join(["1,1"] * 101)
        self.assert_sin_cambios(
            dict(zona=punto), "La zona admite como máximo 100 puntos"
        )
        largo = "1" * 5000
        self.assert_sin_cambios(
            dict(zona=f"1,1 2,2 {largo},3"),
            "Cada número admite como máximo 20 caracteres",
        )
        self.assertEqual(self.variante(nuevo="ok", zona=" ".join(["1,1"] * 100))[0], 0)

    def test_pivote_mal_formado(self):
        msg = "El pivote debe ser x,y con números. Ejemplo: --pivote 100,100"
        for pivote in ("1", "1,2,3", "a,b", "nan,1", "1,\x01", ""):
            self.assert_sin_cambios(dict(pivote=pivote), msg)
        self.assert_sin_cambios(
            dict(pivote="1," + "9" * 5000),
            "Cada número del pivote admite como máximo 20 caracteres",
        )

    def test_grados_no_numericos(self):
        msg = "Los grados deben ser un número entre -90 y 90"
        for g in ("abc", "nan", "inf", "\x01", "1" * 5000, "-" + "9" * 5000, ""):
            self.assert_sin_cambios(dict(grados=g), msg)

    def test_texto_largo_acotado_en_errores(self):
        largo = "z" * 5000
        code, out, err = self.variante(base=largo)
        self.assertEqual((code, out), (1, ""))
        self.assertLess(len(err), 120)
        self.assertNotIn("Traceback", err)
        code, out, err = self.variante(personaje="p\x01" + largo)
        self.assertEqual((code, out), (1, ""))
        self.assertLess(len(err), 120)
        self.assertNotIn("\x01", err)

    def test_no_se_puede_leer_el_tamano(self):
        with open(os.path.join(self.ruta, "pose_frente.svg"), "w") as f:
            f.write("<svg xmlns='http://www.w3.org/2000/svg'></svg>")
        self.assert_sin_cambios(
            dict(),
            "No se pudo leer el tamaño de la pose frente."
            " Revisa pose_frente.svg y vuelve a ejecutar.",
        )

    def test_archivo_base_fuera_de_la_carpeta(self):
        datos = self.datos()
        datos["poses"][0]["archivo"] = "../ana2.svg"
        with open(os.path.join(self.ruta, "personaje.json"), "w") as f:
            json.dump(datos, f)
        antes = arbol(self.ruta)
        code, out, err = self.variante()
        self.assertEqual((code, out), (1, ""))
        self.assertIn("../ana2.svg", err)
        self.assertIn("fuera de la carpeta", err)
        self.assertEqual(arbol(self.ruta), antes)

    def test_archivo_base_no_es_imagen_o_falta(self):
        for archivo in ("notas.txt", "no-esta.svg"):
            datos = self.datos()
            datos["poses"][0]["archivo"] = archivo
            with open(os.path.join(self.ruta, "personaje.json"), "w") as f:
                json.dump(datos, f)
            antes = arbol(self.ruta)
            code, out, err = self.variante()
            self.assertEqual((code, out), (1, ""))
            self.assertIn(archivo, err)
            self.assertEqual(arbol(self.ruta), antes)

    # --- write failures ------------------------------------------------

    def test_fallo_al_escribir_json_no_deja_nada(self):
        antes = arbol(self.ruta)
        real = os.replace
        llamadas = []

        def falla_segunda(origen, destino):
            llamadas.append(destino)
            if len(llamadas) == 2:
                raise OSError(13, "Permission denied")
            return real(origen, destino)

        with mock.patch("atta_video.variante.os.replace", falla_segunda):
            code, out, err = self.variante()
        self.assertEqual((code, out), (1, ""))
        self.assertIn("Revisa los permisos de", err)
        self.assertEqual(len(llamadas), 2)
        self.assertEqual(arbol(self.ruta), antes)

    def test_fallo_al_escribir_svg_no_deja_nada(self):
        antes = arbol(self.ruta)
        with mock.patch(
            "atta_video.variante.os.replace",
            side_effect=OSError(13, "Permission denied"),
        ):
            code, out, err = self.variante()
        self.assertEqual((code, out), (1, ""))
        self.assertIn("Revisa los permisos de", err)
        self.assertEqual(arbol(self.ruta), antes)

    def test_fallan_ambas_escrituras(self):
        antes = arbol(self.ruta)
        with mock.patch(
            "atta_video.variante.os.replace",
            side_effect=OSError(13, "Permission denied"),
        ), mock.patch(
            "atta_video.variante.os.remove",
            side_effect=OSError(13, "Permission denied"),
        ):
            code, out, err = self.variante()
        self.assertEqual((code, out), (1, ""))
        self.assertIn("Revisa los permisos de", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(
            [n for n in os.listdir(self.ruta) if n.endswith(".tmp")], []
        )
        del antes

    # --- usage ---------------------------------------------------------

    def test_faltan_opciones_obligatorias(self):
        base = ["personaje", "variante", self.ruta, "frente", "n"]
        opciones = {"--zona": ZONA, "--pivote": PIVOTE, "--grados": "5"}
        for faltante in opciones:
            argv = list(base)
            for k, v in opciones.items():
                if k != faltante:
                    argv += [k, v]
            code, out, err = run(argv)
            self.assertEqual(code, 2)
            self.assertEqual(out, "")
            self.assertIn(faltante, err)
            self.assertNotIn("the following", err)
            self.assertIn("faltan argumentos obligatorios", err)
        code, out, err = run(["personaje", "variante", self.ruta])
        self.assertEqual(code, 2)
        self.assertNotIn("the following", err)

    def test_ayuda_en_espanol(self):
        code, out, err = run(["personaje", "variante", "--help"])
        self.assertEqual(code, 0)
        for palabra in ("--zona", "--pivote", "--grados", "uso:"):
            self.assertIn(palabra, out)
        self.assertNotIn("usage:", out)
        self.assertIn("--grados=-10", " ".join(out.split()))
        code, out, err = run(["personaje", "--help"])
        self.assertRegex(" ".join(out.split()), r"<comando> .*\bvariante [A-Z]")


if __name__ == "__main__":
    unittest.main()
