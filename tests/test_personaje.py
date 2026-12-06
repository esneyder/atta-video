import contextlib
import io
import json
import os
import struct
import tempfile
import unittest

from atta_video.cli import main
from atta_video.personaje import BOCAS, validar_personaje

VOCALES = ["r", "A", "E", "I", "O", "U", "mbp", "FV", "L", "S"]


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def touch(base, rel):
    path = os.path.join(base, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"x")


def pose(nombre, archivo=None):
    return {
        "nombre": nombre,
        "archivo": archivo or f"poses/{nombre}.svg",
        "boca": {"x": 1, "y": 2},
        "ojos": {"x": 3, "y": 4},
    }


def datos(poses=None):
    return {
        "nombre": "Luna",
        "poses": [pose("saluda"), pose("camina")] if poses is None else poses,
        "bocas": {k: f"bocas/{k}.svg" for k in VOCALES + ["silencio"]},
        "ojos_cerrados": "partes/ojos_cerrados.svg",
    }


def crear(base, data, omitir=()):
    """Write personaje.json and every referenced file except `omitir`."""
    with open(os.path.join(base, "personaje.json"), "w", encoding="utf-8") as f:
        json.dump(data, f)
    refs = []
    for p in data.get("poses", []) if isinstance(data.get("poses"), list) else []:
        if isinstance(p, dict) and isinstance(p.get("archivo"), str):
            refs.append(p["archivo"])
    if isinstance(data.get("bocas"), dict):
        refs += [v for v in data["bocas"].values() if isinstance(v, str)]
    if isinstance(data.get("ojos_cerrados"), str):
        refs.append(data["ojos_cerrados"])
    for r in refs:
        if r not in omitir and not os.path.isabs(r) and ".." not in r:
            touch(base, r)


class PersonajeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = os.path.join(self._tmp.name, "luna")
        os.makedirs(self.base)

    def validar(self):
        return run(["personaje", "validar", self.base])

    def errores(self, code_expected=1):
        code, out, err = self.validar()
        self.assertEqual(code, code_expected)
        self.assertEqual(out, "")
        return err.splitlines()

    def test_valid_two_poses(self):
        crear(self.base, datos())
        code, out, err = self.validar()
        self.assertEqual(code, 0)
        self.assertEqual(out, "Personaje válido: Luna (2 poses, 10 bocas)\n")
        self.assertEqual(err, "")

    def test_valid_one_pose_singular(self):
        crear(self.base, datos([pose("saluda")]))
        code, out, err = self.validar()
        self.assertEqual(code, 0)
        self.assertEqual(out, "Personaje válido: Luna (1 pose, 10 bocas)\n")

    def test_voz_optional_absent_and_present(self):
        crear(self.base, datos())
        self.assertEqual(self.validar()[0], 0)
        d = datos()
        d["voz"] = "abc123"
        crear(self.base, d)
        self.assertEqual(self.validar()[0], 0)

    def test_voz_is_an_id_not_a_path(self):
        for voz in ("voz/voz.wav", "../voz.wav", "/etc/passwd", "v\u0000oz"):
            with self.subTest(voz=voz):
                d = datos()
                d["voz"] = voz
                crear(self.base, d)
                code, out, err = self.validar()
                self.assertEqual((code, err), (0, ""))

    def test_voz_empty_or_wrong_type(self):
        for voz in ("", 5, None, ["abc"], {"id": "abc"}, True):
            with self.subTest(voz=voz):
                d = datos()
                d["voz"] = voz
                crear(self.base, d)
                self.assertEqual(
                    self.errores(),
                    ["La voz debe ser un id de ElevenLabs (texto no vacío)"],
                )

    def test_nul_in_paths_reported_without_traceback(self):
        d = datos([pose("saluda", "poses/sa\u0000luda.svg")])
        d["bocas"]["FV"] = "bocas/F\u0000V.svg"
        d["ojos_cerrados"] = "partes/oj\u0000os.svg"
        # The helper cannot create files whose names contain NUL.
        nul_paths = [d["poses"][0]["archivo"], d["bocas"]["FV"], d["ojos_cerrados"]]
        crear(self.base, d, omitir=nul_paths)
        self.assertEqual(
            self.errores(),
            [
                "La pose saluda apunta a poses/sa\u0000luda.svg, que no existe",
                "La boca FV apunta a bocas/F\u0000V.svg, que no existe",
                "Los ojos cerrados apuntan a partes/oj\u0000os.svg, que no existe",
            ],
        )

    def test_missing_mouth_FV(self):
        d = datos()
        del d["bocas"]["FV"]
        crear(self.base, d)
        self.assertEqual(self.errores(), ["Falta la boca FV"])

    def test_missing_silencio(self):
        d = datos()
        del d["bocas"]["silencio"]
        crear(self.base, d)
        self.assertEqual(self.errores(), ["Falta la boca silencio"])

    def test_mouth_file_missing(self):
        crear(self.base, datos(), omitir=("bocas/A.svg",))
        self.assertEqual(
            self.errores(), ["La boca A apunta a bocas/A.svg, que no existe"]
        )

    def test_issue_criterion_3_both_errors_together(self):
        crear(self.base, datos([
            {"nombre": "saluda", "archivo": "poses/saluda.svg",
             "ojos": {"x": 1, "y": 1}},
        ]), omitir=("poses/saluda.svg",))
        code, out, err = self.validar()
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertEqual(err, (
            "La pose saluda apunta a poses/saluda.svg, que no existe\n"
            "La pose saluda no indica dónde va la boca\n"
        ))

    def test_errors_order(self):
        d = datos([pose("saluda")])
        d["nombre"] = 5
        del d["bocas"]["FV"]
        del d["bocas"]["silencio"]
        del d["ojos_cerrados"]
        d["voz"] = ""
        crear(self.base, d, omitir=("poses/saluda.svg", "bocas/A.svg"))
        self.assertEqual(self.errores(), [
            "El personaje no tiene nombre",
            "La pose saluda apunta a poses/saluda.svg, que no existe",
            "La boca A apunta a bocas/A.svg, que no existe",
            "Falta la boca FV",
            "Falta la boca silencio",
            "Falta la imagen de ojos cerrados",
            "La voz debe ser un id de ElevenLabs (texto no vacío)",
        ])

    def test_pose_missing_ojos_and_boca_bad_types(self):
        p = pose("saluda")
        del p["ojos"]
        p["boca"] = "centro"
        crear(self.base, datos([p]))
        self.assertEqual(self.errores(), [
            "La pose saluda no indica dónde va la boca",
            "La pose saluda no indica dónde van los ojos",
        ])

    def test_boca_non_numeric_xy(self):
        p = pose("saluda")
        p["boca"] = {"x": "1", "y": 2}
        p["ojos"] = {"x": True, "y": 2}
        crear(self.base, datos([p]))
        self.assertEqual(self.errores(), [
            "La pose saluda no indica dónde va la boca",
            "La pose saluda no indica dónde van los ojos",
        ])

    def test_pose_without_archivo(self):
        p = pose("saluda")
        del p["archivo"]
        crear(self.base, datos([p]))
        self.assertEqual(
            self.errores(), ["La pose saluda no indica su archivo"]
        )

    def test_pose_without_name_skips_other_checks(self):
        p = {"archivo": "poses/x.svg"}
        crear(self.base, datos([p]), omitir=("poses/x.svg",))
        self.assertEqual(self.errores(), ["Una pose no tiene nombre"])

    def test_pose_empty_name_and_non_object(self):
        crear(self.base, datos([pose(""), 7]))
        self.assertEqual(
            self.errores(), ["Una pose no tiene nombre"] * 2
        )

    def test_poses_absent_empty_or_wrong_type(self):
        for value in ("absent", [], "x", {"a": 1}):
            with self.subTest(value=value):
                d = datos()
                if value == "absent":
                    del d["poses"]
                else:
                    d["poses"] = value
                crear(self.base, d)
                self.assertEqual(self.errores(), ["El personaje no tiene poses"])

    def test_bocas_not_object_is_all_missing(self):
        d = datos()
        d["bocas"] = ["r"]
        crear(self.base, d)
        self.assertEqual(
            self.errores(), [f"Falta la boca {k}" for k in VOCALES + ["silencio"]]
        )

    def test_nombre_absent(self):
        d = datos()
        del d["nombre"]
        crear(self.base, d)
        self.assertEqual(self.errores(), ["El personaje no tiene nombre"])

    def test_ojos_cerrados_missing_file(self):
        crear(self.base, datos(), omitir=("partes/ojos_cerrados.svg",))
        self.assertEqual(self.errores(), [
            "Los ojos cerrados apuntan a partes/ojos_cerrados.svg, que no existe"
        ])

    def test_extension_rules(self):
        d = datos([pose("saluda", "poses/saluda.jpg")])
        d["bocas"]["A"] = "bocas/A.gif"
        d["ojos_cerrados"] = "partes/ojos.txt"
        crear(self.base, d)
        self.assertEqual(self.errores(), [
            "La pose saluda usa poses/saluda.jpg, que no es SVG ni PNG",
            "La boca A usa bocas/A.gif, que no es SVG ni PNG",
            "Los ojos cerrados usa partes/ojos.txt, que no es SVG ni PNG",
        ])

    def test_extension_case_insensitive(self):
        d = datos([pose("saluda", "poses/SALUDA.PNG")])
        crear(self.base, d)
        self.assertEqual(self.validar()[0], 0)

    def test_path_outside_folder_not_touched(self):
        outside = os.path.join(self._tmp.name, "x.svg")
        touch(self._tmp.name, "x.svg")
        d = datos([pose("saluda", "../x.svg")])
        d["bocas"]["A"] = outside
        crear(self.base, d)
        self.assertEqual(self.errores(), [
            "La pose saluda apunta a ../x.svg, que está fuera de la carpeta del personaje",
            f"La boca A apunta a {outside}, que está fuera de la carpeta del personaje",
        ])

    def test_symlink_escaping_folder(self):
        touch(self._tmp.name, "ext/x.svg")
        os.symlink(os.path.join(self._tmp.name, "ext"),
                   os.path.join(self.base, "link"))
        d = datos([pose("saluda", "link/x.svg")])
        crear(self.base, d, omitir=("link/x.svg",))
        self.assertEqual(self.errores(), [
            "La pose saluda apunta a link/x.svg, que está fuera de la carpeta del personaje"
        ])

    def test_folder_missing(self):
        ruta = os.path.join(self._tmp.name, "nada")
        code, out, err = run(["personaje", "validar", ruta])
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, f"La carpeta {ruta} no existe\n")

    def test_path_is_a_file(self):
        ruta = os.path.join(self._tmp.name, "f.txt")
        touch(self._tmp.name, "f.txt")
        code, out, err = run(["personaje", "validar", ruta])
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, f"La carpeta {ruta} no existe\n")

    def test_missing_json(self):
        self.assertEqual(
            self.errores(), [f"Falta personaje.json en {self.base}"]
        )

    def _write_raw(self, raw):
        with open(os.path.join(self.base, "personaje.json"), "wb") as f:
            f.write(raw)

    def test_broken_json(self):
        self._write_raw(b"{no")
        self.assertEqual(self.errores(), [
            "personaje.json no es JSON válido: corrige el archivo y vuelve a ejecutar"
        ])

    def test_non_utf8_json(self):
        self._write_raw(b"\xff\xfe\x00{")
        self.assertEqual(self.errores(), [
            "personaje.json no es JSON válido: corrige el archivo y vuelve a ejecutar"
        ])

    def test_json_not_object(self):
        self._write_raw(b"[1]")
        self.assertEqual(self.errores(), [
            "personaje.json debe ser un objeto JSON: corrige el archivo y vuelve a ejecutar"
        ])

    def test_unreadable_json_directory(self):
        os.makedirs(os.path.join(self.base, "personaje.json"))
        self.assertEqual(self.errores(), [
            "personaje.json no es JSON válido: corrige el archivo y vuelve a ejecutar"
        ])

    def test_pure_function_result(self):
        crear(self.base, datos())
        res = validar_personaje(self.base)
        self.assertEqual(res.errores, [])
        self.assertEqual((res.nombre, res.poses), ("Luna", 2))
        self.assertEqual(len(BOCAS), 10)

    def _con_pose(self, **campos):
        data = datos([pose("piensa")])
        data["poses"][0].update(campos)
        crear(self.base, data)
        return data

    def test_escala_valida_pasa(self):
        self._con_pose(boca={"x": 700, "y": 900, "escala": 0.85})
        code, out, err = self.validar()
        self.assertEqual((code, err), (0, ""))

    def test_escala_invalida_mensaje_y_codigo_1(self):
        for malo in (0, -1, "0.85", True, None, float("nan"), float("inf")):
            with self.subTest(malo=malo):
                self._con_pose(boca={"x": 7, "y": 9, "escala": malo})
                self.assertEqual(self.errores(), [
                    "La escala de la boca de la pose piensa debe ser un número mayor que 0"
                ])

    def test_reposo_existente_pasa(self):
        self._con_pose(reposo="bocas/triste-quieta.svg")
        touch(self.base, "bocas/triste-quieta.svg")
        self.assertEqual(self.validar()[0], 0)

    def test_reposo_inexistente(self):
        self._con_pose(reposo="bocas/triste-quieta.svg")
        self.assertEqual(self.errores(), [
            "La boca de reposo de la pose piensa apunta a bocas/triste-quieta.svg,"
            " que no existe"
        ])

    def test_reposo_fuera_y_extension(self):
        self._con_pose(reposo="../x.svg")
        self.assertEqual(self.errores(), [
            "La boca de reposo de la pose piensa apunta a ../x.svg,"
            " que está fuera de la carpeta del personaje"
        ])
        self._con_pose(reposo="bocas/q.gif")
        self.assertEqual(self.errores(), [
            "La boca de reposo de la pose piensa usa bocas/q.gif, que no es SVG ni PNG"
        ])

    def test_reposo_tipo_equivocado_vacio_o_nul(self):
        for malo in (5, None, ""):
            with self.subTest(malo=malo):
                self._con_pose(reposo=malo)
                self.assertEqual(self.errores(), [
                    "La boca de reposo de la pose piensa debe ser la ruta de una imagen"
                ])
        self._con_pose(reposo="bocas/a\0.svg")
        self.assertEqual(self.errores(), [
            "La boca de reposo de la pose piensa apunta a bocas/a\0.svg,"
            " que no existe"
        ])

    def test_parpadea_booleano_pasa_y_otro_falla(self):
        for bueno in (True, False):
            self._con_pose(parpadea=bueno)
            self.assertEqual(self.validar()[0], 0)
        for malo in ("no", 0, None):
            with self.subTest(malo=malo):
                self._con_pose(parpadea=malo)
                self.assertEqual(self.errores(), [
                    "El parpadeo de la pose piensa debe ser true o false"
                ])

    def test_varios_errores_en_orden_estable(self):
        self._con_pose(
            boca={"x": 1, "y": 2, "escala": 0}, reposo=5, parpadea="no"
        )
        self.assertEqual(self.errores(), [
            "La escala de la boca de la pose piensa debe ser un número mayor que 0",
            "La boca de reposo de la pose piensa debe ser la ruta de una imagen",
            "El parpadeo de la pose piensa debe ser true o false",
        ])

    def test_se_sigue_exigiendo_silencio_y_ojos_cerrados(self):
        data = self._con_pose(parpadea=False, reposo="bocas/q.svg")
        touch(self.base, "bocas/q.svg")
        del data["bocas"]["silencio"]
        del data["ojos_cerrados"]
        crear(self.base, data)
        self.assertEqual(self.errores(), [
            "Falta la boca silencio", "Falta la imagen de ojos cerrados"
        ])


def png_bytes(ancho, alto):
    return (
        b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR"
        + struct.pack(">II", ancho, alto) + b"\x08\x02\x00\x00\x00"
        + b"\x00\x00\x00\x00"
    )


class CajaTest(unittest.TestCase):
    FORMA = (
        "La caja de la pose frente debe tener x, y, ancho y alto numéricos,"
        " con ancho y alto mayores que 0 y x e y no negativos"
    )
    FUERA = "La caja de la pose frente se sale de la imagen (1080×1920)"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = os.path.join(self._tmp.name, "luna")
        os.makedirs(self.base)

    def preparar(self, caja, contenido=None, con_caja=True):
        p = pose("frente", "poses/frente.png")
        if con_caja:
            p["caja"] = caja
        crear(self.base, datos([p]))
        with open(os.path.join(self.base, "poses/frente.png"), "wb") as f:
            f.write(contenido if contenido is not None else png_bytes(1080, 1920))
        return run(["personaje", "validar", self.base])

    def test_caja_valida_no_anade_errores(self):
        code, out, err = self.preparar(
            {"x": 300, "y": 400, "ancho": 520, "alto": 860})
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "Personaje válido: Luna (1 pose, 10 bocas)\n")

    def test_sin_caja_sigue_igual(self):
        code, out, err = self.preparar(None, con_caja=False)
        self.assertEqual((code, err), (0, ""))

    def test_justo_en_el_limite_es_valida_y_uno_mas_no(self):
        code, _, err = self.preparar({"x": 0, "y": 0, "ancho": 1080, "alto": 1920})
        self.assertEqual((code, err), (0, ""))
        for caja in (
            {"x": 0, "y": 0, "ancho": 1081, "alto": 1920},
            {"x": 0, "y": 0, "ancho": 1080, "alto": 1921},
            {"x": 1, "y": 0, "ancho": 1080, "alto": 1920},
            {"x": 0, "y": 1, "ancho": 1080, "alto": 1920},
        ):
            with self.subTest(caja=caja):
                code, out, err = self.preparar(caja)
                self.assertEqual((code, out, err), (1, "", self.FUERA + "\n"))

    def test_forma_invalida_un_caso_por_tipo(self):
        base = {"x": 1, "y": 2, "ancho": 3, "alto": 4}
        casos = [
            "texto", [1], 5, None, {},
            {"y": 2, "ancho": 3, "alto": 4},
            {"x": 1, "ancho": 3, "alto": 4},
            {"x": 1, "y": 2, "alto": 4},
            {"x": 1, "y": 2, "ancho": 3},
            {**base, "x": "1"}, {**base, "ancho": True}, {**base, "y": False},
            {**base, "x": float("nan")}, {**base, "ancho": float("inf")},
            {**base, "alto": float("-inf")},
            {**base, "x": -1}, {**base, "y": -0.5},
            {**base, "ancho": 0}, {**base, "alto": 0},
            {**base, "ancho": -3}, {**base, "alto": -4},
        ]
        for caja in casos:
            with self.subTest(caja=caja):
                code, out, err = self.preparar(caja)
                self.assertEqual((code, out, err), (1, "", self.FORMA + "\n"))

    def test_entero_de_400_digitos_sin_traceback(self):
        for campo in ("x", "ancho", "alto"):
            caja = {"x": 0, "y": 0, "ancho": 10, "alto": 10}
            caja[campo] = 10 ** 400
            with self.subTest(campo=campo):
                code, out, err = self.preparar(caja)
                self.assertEqual((code, out, err), (1, "", self.FUERA + "\n"))

    def test_entero_enorme_con_float_sin_traceback(self):
        code, out, err = self.preparar(
            {"x": 10 ** 400, "y": 0, "ancho": 0.5, "alto": 10})
        self.assertEqual((code, out, err), (1, "", self.FUERA + "\n"))

    def test_tamano_ilegible_no_comprueba_el_limite(self):
        code, out, err = self.preparar(
            {"x": 5000, "y": 5000, "ancho": 9999, "alto": 9999},
            contenido=b"x")
        self.assertEqual((code, err), (0, ""))

    def test_pose_con_svg_ilegible(self):
        p = pose("frente")
        p["caja"] = {"x": 5000, "y": 0, "ancho": 10, "alto": 10}
        crear(self.base, datos([p]))
        code, out, err = run(["personaje", "validar", self.base])
        self.assertEqual((code, err), (0, ""))

    def test_tamano_se_muestra_tal_cual(self):
        code, out, err = self.preparar(
            {"x": 0, "y": 0, "ancho": 11, "alto": 10},
            contenido=png_bytes(10, 10))
        self.assertEqual(
            err, "La caja de la pose frente se sale de la imagen (10×10)\n")


if __name__ == "__main__":
    unittest.main()


SONIDOS = "r, A, E, I, O, U, mbp, FV, L, S, silencio"


class BocasPorPoseTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = os.path.join(self._tmp.name, "luna")
        os.makedirs(self.base)

    def preparar(self, extra, archivos=(), data=None):
        data = data or datos()
        data["poses"][1].update(extra)
        crear(self.base, data)
        for rel in archivos:
            touch(self.base, rel)

    def errores(self):
        code, out, err = run(["personaje", "validar", self.base])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertNotIn("Traceback", err)
        return err.splitlines()

    def test_valid_pose_fields(self):
        self.preparar(
            {"bocas": {"A": "bocas/perfil/A.svg"},
             "ojos_cerrados": "ojos/perfil.svg"},
            ["bocas/perfil/A.svg", "ojos/perfil.svg"],
        )
        code, out, err = run(["personaje", "validar", self.base])
        self.assertEqual((code, err), (0, ""))

    def test_unknown_sound(self):
        self.preparar({"bocas": {"Z": "bocas/z.svg"}}, ["bocas/z.svg"])
        self.assertEqual(self.errores(), [
            f"La pose camina define la boca Z, que no es un sonido válido ({SONIDOS})"
        ])

    def test_missing_file(self):
        self.preparar({"bocas": {"A": "bocas/perfil/A.svg"}})
        self.assertEqual(self.errores(), [
            "La boca A de la pose camina apunta a bocas/perfil/A.svg, que no existe"
        ])

    def test_outside_and_extension(self):
        self.preparar({"bocas": {"A": "../A.svg", "E": "bocas/E.txt"}}, ["bocas/E.txt"])
        self.assertEqual(self.errores(), [
            "La boca A de la pose camina apunta a ../A.svg, que está fuera de la carpeta del personaje",
            "La boca E de la pose camina usa bocas/E.txt, que no es SVG ni PNG",
        ])

    def test_bocas_not_object(self):
        self.preparar({"bocas": ["A"]})
        self.assertEqual(self.errores(), [
            "Las bocas de la pose camina deben ser un objeto con una imagen por sonido"
        ])

    def test_value_not_text(self):
        self.preparar({"bocas": {"A": 3, "E": ""}})
        self.assertEqual(self.errores(), [
            "La boca A de la pose camina debe ser la ruta de una imagen",
            "La boca E de la pose camina debe ser la ruta de una imagen",
        ])

    def test_ojos_cerrados_errors(self):
        self.preparar({"ojos_cerrados": 3})
        self.assertEqual(self.errores(), [
            "Los ojos cerrados de la pose camina deben ser la ruta de una imagen"
        ])
        self.preparar({"ojos_cerrados": "ojos/x.svg"})
        self.assertEqual(self.errores(), [
            "Los ojos cerrados de la pose camina apuntan a ojos/x.svg, que no existe"
        ])

    def test_all_errors_reported_together(self):
        self.preparar({"bocas": {"Z": "a.svg", "A": "bocas/x.svg"},
                       "ojos_cerrados": ""}, ["a.svg"])
        self.assertEqual(len(self.errores()), 3)

    def test_character_level_requirements_stay(self):
        data = datos()
        del data["bocas"]["silencio"]
        del data["ojos_cerrados"]
        self.preparar(
            {"bocas": {"silencio": "s.svg"}, "ojos_cerrados": "o.svg"},
            ["s.svg", "o.svg"], data,
        )
        self.assertEqual(self.errores(), [
            "Falta la boca silencio", "Falta la imagen de ojos cerrados"
        ])

    def test_long_and_control_characters_no_traceback(self):
        clave = "Z" * 5000 + "\x1b[31m\0\n"
        ruta = "d/" * 3000 + "\x07\0.svg"
        self.preparar({"bocas": {clave: "a.svg", "A": ruta}})
        code, out, err = run(["personaje", "validar", self.base])
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)
        self.assertIn("La pose camina define la boca", err)
        self.assertIn("La boca A de la pose camina", err)


def _svg(ancho, alto):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho}"'
        f' height="{alto}" viewBox="0 0 {ancho} {alto}"></svg>'
    )


def _png(ancho, alto):
    return (
        b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR"
        + struct.pack(">II", ancho, alto) + b"\x08\x06\x00\x00\x00"
    )


class EspejoTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = os.path.join(self._tmp.name, "ana")
        os.makedirs(os.path.join(self.base, "poses"))

    def montar(self, archivo="poses/frente.svg", extra=None, ancho=1080):
        ruta = os.path.join(self.base, archivo)
        if archivo.endswith(".png"):
            with open(ruta, "wb") as f:
                f.write(_png(ancho, 1920))
        else:
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(_svg(ancho, 1920))
        p = {
            "nombre": "frente",
            "archivo": archivo,
            "boca": {"x": 400, "y": 900, "escala": 0.8},
            "ojos": {"x": 450, "y": 700},
            "caja": {"x": 100, "y": 200, "ancho": 300, "alto": 800},
            "parpadea": False,
        }
        p.update(extra or {})
        data = datos([p])
        data["nombre"] = "ana"
        for rel in list(data["bocas"].values()) + [data["ojos_cerrados"]]:
            touch(self.base, rel)
        with open(os.path.join(self.base, "personaje.json"), "w") as f:
            json.dump(data, f)

    def espejo(self, origen="frente", nueva="frente-izq"):
        return run(["personaje", "espejo", self.base, origen, nueva])

    def instantanea(self):
        res = {}
        for raiz, _, archivos in os.walk(self.base):
            for a in archivos:
                ruta = os.path.join(raiz, a)
                with open(ruta, "rb") as f:
                    res[os.path.relpath(ruta, self.base)] = f.read()
        return res

    def error(self, msg, **kw):
        antes = self.instantanea()
        code, out, err = self.espejo(**kw)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, msg + "\n")
        self.assertEqual(self.instantanea(), antes)

    def cargar(self):
        with open(os.path.join(self.base, "personaje.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_exito(self):
        self.montar()
        code, out, err = self.espejo()
        self.assertEqual(code, 0)
        self.assertEqual(out, "Pose frente-izq creada como espejo de frente\n")
        self.assertEqual(err, "")
        poses = self.cargar()["poses"]
        nueva = poses[1]
        self.assertEqual(poses[0]["nombre"], "frente")
        self.assertEqual(nueva["nombre"], "frente-izq")
        self.assertEqual(nueva["archivo"], "poses/frente-izq.svg")
        self.assertEqual(nueva["boca"], {"x": 680, "y": 900, "escala": 0.8})
        self.assertIsInstance(nueva["boca"]["x"], int)
        self.assertEqual(nueva["ojos"], {"x": 630, "y": 700})
        self.assertEqual(
            nueva["caja"], {"x": 680, "y": 200, "ancho": 300, "alto": 800}
        )
        self.assertIs(nueva["parpadea"], False)
        svg = open(os.path.join(self.base, "poses/frente-izq.svg")).read()
        self.assertIn('width="1080"', svg)
        self.assertIn('viewBox="0 0 1080 1920"', svg)
        self.assertIn('transform="translate(1080 0) scale(-1 1)"', svg)
        self.assertIn('href="frente.svg"', svg)
        self.assertEqual(validar_personaje(self.base).errores, [])
        self.assertEqual(run(["personaje", "validar", self.base])[0], 0)
        self.assertEqual(os.listdir(os.path.join(self.base, "poses")).count(".tmp"), 0)

    def test_sin_caja_no_se_crea(self):
        self.montar()
        data = self.cargar()
        del data["poses"][0]["caja"]
        with open(os.path.join(self.base, "personaje.json"), "w") as f:
            json.dump(data, f)
        self.assertEqual(self.espejo()[0], 0)
        self.assertNotIn("caja", self.cargar()["poses"][1])

    def test_x_float_da_float(self):
        self.montar(extra={"boca": {"x": 400.5, "y": 1}})
        self.assertEqual(self.espejo()[0], 0)
        self.assertEqual(self.cargar()["poses"][1]["boca"]["x"], 679.5)

    def test_base_png(self):
        self.montar(archivo="base.png")
        code, out, err = self.espejo()
        self.assertEqual((code, err), (0, ""))
        svg = open(os.path.join(self.base, "poses/frente-izq.svg")).read()
        self.assertIn('href="../base.png"', svg)
        self.assertEqual(self.cargar()["poses"][1]["boca"]["x"], 680)
        self.assertEqual(run(["personaje", "validar", self.base])[0], 0)

    def test_carpeta_inexistente(self):
        code, out, err = run(["personaje", "espejo", "/no/existe", "a", "b"])
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "La carpeta /no/existe no existe\n")

    def test_pose_inexistente(self):
        self.montar()
        self.error("No existe la pose lado en ana", origen="lado")

    def test_nombre_repetido(self):
        self.montar()
        self.error("Ya existe la pose frente en ana", nueva="frente")
        self.montar()
        self.espejo()
        self.error("Ya existe la pose frente-izq en ana")

    def test_svg_existente_sin_registrar(self):
        self.montar()
        with open(os.path.join(self.base, "poses/frente-izq.svg"), "w") as f:
            f.write("previo")
        self.error("Ya existe la pose frente-izq en ana")

    def test_nombre_no_valido(self):
        self.montar()
        for malo in ("../x", "a/b", "..", "", "a\x00b", "a\nb"):
            with self.subTest(malo=malo):
                code, out, err = self.espejo(nueva=malo)
                self.assertEqual((code, out), (1, ""))
                self.assertTrue(err.startswith("Nombre de pose no válido: "))
                self.assertTrue(err.endswith(
                    ". Usa letras, números, guiones o guiones bajos.\n"))
                self.assertNotIn("Traceback", err)
        self.assertEqual(os.listdir(os.path.join(self.base, "poses")), ["frente.svg"])

    def test_nombre_no_valido_se_trunca(self):
        self.montar()
        fin = ". Usa letras, números, guiones o guiones bajos."
        self.error("Nombre de pose no válido: " + "/" * 20 + fin, nueva="/" * 20)
        self.error(
            "Nombre de pose no válido: " + "/" * 20 + "…" + fin, nueva="/" * 21
        )
        largo = "a/" * 2500
        self.error(
            "Nombre de pose no válido: " + largo[:20] + "…" + fin, nueva=largo
        )

    def test_nombre_demasiado_largo(self):
        self.montar()
        antes = self.instantanea()
        code, out, err = self.espejo(nueva="a" * 5000)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("a" * 20 + "…", err)
        self.assertNotIn("a" * 21, err)
        self.assertIn("Revisa el espacio en disco o los permisos", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(self.instantanea(), antes)
        self.assertEqual(
            sorted(os.listdir(os.path.join(self.base, "poses"))), ["frente.svg"]
        )

    def test_imagen_sin_tamano(self):
        self.montar()
        with open(os.path.join(self.base, "poses/frente.svg"), "w") as f:
            f.write("<svg></svg>")
        self.error(
            "No se pudo medir la imagen de la pose frente en ana: revisa que su"
            " SVG tenga width/height o viewBox y vuelve a ejecutar"
        )

    def test_pose_mal_formada(self):
        for campo, valor in (("boca", {"y": 1}), ("ojos", "x"),
                             ("caja", {"x": "a"})):
            with self.subTest(campo=campo):
                self.montar(extra={campo: valor})
                code, out, err = self.espejo()
                self.assertEqual((code, out), (1, ""))
                self.assertIn("La pose frente", err)
                self.assertIn("personaje validar", err)
                self.assertNotIn("Traceback", err)
                self.assertEqual(len(self.cargar()["poses"]), 1)

    def test_fallo_de_escritura(self):
        from unittest import mock

        self.montar()
        antes = self.instantanea()
        for fallar_en in (1, 2):
            reales = os.replace
            llamadas = []

            def replace(a, b):
                llamadas.append(b)
                if len(llamadas) == fallar_en:
                    raise OSError(28, "No space left on device")
                return reales(a, b)

            with self.subTest(fallar_en=fallar_en):
                with mock.patch("os.replace", replace):
                    code, out, err = self.espejo()
                self.assertEqual((code, out), (1, ""))
                self.assertIn("No space left on device", err)
                self.assertIn("Revisa el espacio en disco y vuelve a ejecutar", err)
                self.assertNotIn("Traceback", err)
                self.assertEqual(self.instantanea(), antes)
                for carpeta in (self.base, os.path.join(self.base, "poses")):
                    self.assertEqual(
                        [n for n in os.listdir(carpeta) if n.endswith(".tmp")], []
                    )

    def test_argumentos_faltantes(self):
        for argv in (["personaje", "espejo"], ["personaje", "espejo", "ana", "frente"]):
            with self.subTest(argv=argv):
                code, out, err = run(argv)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(
                    "Escribe: atta-video personaje espejo <personaje>"
                    " <pose-origen> <pose-nueva>", err)
