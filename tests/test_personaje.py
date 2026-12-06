import base64
import contextlib
import io
import json
import os
import struct
import shutil
import tempfile
import unittest
from unittest import mock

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

    def _boca_con(self, campo, valor):
        data = datos([pose("inclinada")])
        data["poses"][0]["boca"] = {"x": 7, "y": 9, campo: valor}
        crear(self.base, data)

    def test_enteros_enormes_se_rechazan_sin_desbordar(self):
        # json.loads refuses 5000-digit ints, so this goes through the check.
        from atta_video.personaje import _check_pose
        casos = (
            ("rotacion", 1, "La rotación de la boca de la pose inclinada"
             " debe estar entre -45 y 45 grados"),
            ("rotacion", -1, "La rotación de la boca de la pose inclinada"
             " debe estar entre -45 y 45 grados"),
            ("escala_x", -1, "La escala_x de la boca de la pose inclinada"
             " debe ser un número mayor que 0"),
            ("escala_x", 1, "La escala_x de la boca de la pose inclinada"
             " debe ser un número mayor que 0"),
        )
        for campo, signo, mensaje in casos:
            errores = []
            boca = {"x": 7, "y": 9, campo: signo * 10 ** 5000}
            _check_pose(self.base, {"nombre": "inclinada", "boca": boca,
                                    "ojos": {"x": 1, "y": 1}}, errores)
            self.assertIn(mensaje, errores)

    def test_escala_x_entera_que_no_cabe_en_float_se_rechaza(self):
        # 10 ** 308 still converts to a finite float; 10 ** 309 overflows.
        self._boca_con("escala_x", 10 ** 308)
        code, out, err = self.validar()
        self.assertEqual((code, err), (0, ""))
        for enorme in (10 ** 309, 10 ** 400):
            with self.subTest(digitos=len(str(enorme))):
                self._boca_con("escala_x", enorme)
                self.assertEqual(self.errores(), [
                    "La escala_x de la boca de la pose inclinada debe ser un"
                    " número mayor que 0"
                ])

    def test_escala_por_escala_x_que_no_cabe_en_float_se_rechaza(self):
        # 1.7e308 is still a finite float; 1.8e308 overflows to inf.
        data = datos([pose("inclinada")])
        boca = data["poses"][0]["boca"] = {"x": 7, "y": 9, "escala": 1.7,
                                           "escala_x": 1e308}
        crear(self.base, data)
        self.assertEqual(
            self.validar(), (0, "Personaje válido: Luna (1 pose, 10 bocas)\n", "")
        )
        for escala, escala_x in ((1.8, 1e308), (2, 10 ** 308), (1e308, 2)):
            with self.subTest(escala=escala, escala_x=escala_x):
                boca.update(escala=escala, escala_x=escala_x)
                crear(self.base, data)
                self.assertEqual(self.errores(), [
                    "La escala_x de la boca de la pose inclinada debe ser un"
                    " número mayor que 0"
                ])

    def test_mensajes_nuevos_usan_el_nombre_como_el_error_de_escala(self):
        from atta_video.personaje import _check_pose
        for nombre in ("a\x1b[31m\n", "p" * 5000):
            with self.subTest(largo=len(nombre)):
                errores = []
                boca = {"x": 7, "y": 9, "escala": 0, "rotacion": 46,
                        "escala_x": 0}
                _check_pose(self.base, {"nombre": nombre, "boca": boca,
                                        "ojos": {"x": 1, "y": 1}}, errores)
                self.assertIn(
                    f"La escala de la boca de la pose {nombre} debe ser un"
                    " número mayor que 0", errores)
                self.assertIn(
                    f"La rotación de la boca de la pose {nombre} debe estar"
                    " entre -45 y 45 grados", errores)
                self.assertIn(
                    f"La escala_x de la boca de la pose {nombre} debe ser un"
                    " número mayor que 0", errores)

    def test_rotacion_y_escala_x_validas_pasan(self):
        for rot in (-45, 45, 0, -8, 44.9999):
            with self.subTest(rot=rot):
                self._con_pose(
                    boca={"x": 7, "y": 9, "rotacion": rot, "escala_x": 0.9}
                )
                code, out, err = self.validar()
                self.assertEqual((code, err), (0, ""))
        self._con_pose(boca={"x": 7, "y": 9, "rotacion": 0, "escala_x": 1})
        self.assertEqual(self.validar()[0], 0)

    def test_rotacion_invalida_mensaje_y_codigo_1(self):
        malos = (-45.0001, 45.0001, 46, "8", True, None,
                 float("nan"), float("inf"))
        for i, malo in enumerate(malos):
            with self.subTest(i=i):
                self._boca_con("rotacion", malo)
                self.assertEqual(self.errores(), [
                    "La rotación de la boca de la pose inclinada debe estar"
                    " entre -45 y 45 grados"
                ])
                self.assertEqual(self.validar()[0], 1)

    def test_escala_x_invalida_mensaje_y_codigo_1(self):
        malos = (0, -1, "0.9", True, None, float("nan"), float("inf"))
        for i, malo in enumerate(malos):
            with self.subTest(i=i):
                self._boca_con("escala_x", malo)
                self.assertEqual(self.errores(), [
                    "La escala_x de la boca de la pose inclinada debe ser un"
                    " número mayor que 0"
                ])
                self.assertEqual(self.validar()[0], 1)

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


# --- personaje desde-svg ---------------------------------------------------

ZONA = "1250,1360,820,420"
ZONA_CENTRO = (1250 + 410, 1360 + 210)
FACTORES = {
    "A": (1.00, 1.15), "E": (1.05, 0.80), "I": (1.08, 0.50),
    "O": (0.70, 1.00), "U": (0.50, 0.70), "FV": (0.95, 0.32),
    "L": (0.90, 0.85), "S": (1.00, 0.38), "r": (1.00, 0.55),
}


def dibujo_svg(extra="", fondo=True, cabecera='viewBox="0 0 2400 3200"'):
    fondo_svg = (
        '<rect width="2400" height="3200" fill="#FFF"/>' if fondo else ""
    )
    # 15 pieces inside ZONA: union box x 1260..1960, y 1370..1690.
    piezas = "".join(
        f'<rect x="{1260 + (i % 5) * 150}" y="{1370 + (i // 5) * 120}"'
        f' width="100" height="80" fill="#a33"/>'
        for i in range(15)
    )
    cara = '<ellipse cx="1200" cy="1000" rx="600" ry="700" fill="#fc9"/>'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" {cabecera}>'
        f"{fondo_svg}{cara}<g>{piezas}</g>{extra}</svg>"
    )


def cajas(texto):
    from atta_video import bocas

    raiz = bocas.parsear_hoja(texto.encode("utf-8"))
    return raiz, [f.caja for f in bocas.listar_formas(raiz)]


def union(cs):
    return (min(c[0] for c in cs), min(c[1] for c in cs),
            max(c[2] for c in cs), max(c[3] for c in cs))


class DesdeSvgBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="atta-desde-")
        self.old = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(os.chdir, self.old)

    def dibujo(self, texto=None, nombre="dibujo.svg"):
        with open(nombre, "w", encoding="utf-8") as f:
            f.write(dibujo_svg() if texto is None else texto)
        return nombre

    def leer(self, rel):
        with open(os.path.join("personajes", "ana", rel), encoding="utf-8") as f:
            return f.read()

    def crear(self, *extra, dibujo="dibujo.svg", zona=ZONA):
        return run(["personaje", "desde-svg", dibujo, "--boca", zona,
                    "--nombre", "ana", *extra])

    def estado(self):
        if not os.path.lexists("personajes"):
            return None
        return sorted(
            os.path.join(d, n) for d, ds, ns in os.walk("personajes")
            for n in ds + ns)


class DesdeSvgTest(DesdeSvgBase):
    def setUp(self):
        super().setUp()
        self.dibujo()
        self.code, self.out, self.err = self.crear()

    def test_mensaje_y_archivos(self):
        self.assertEqual(
            (self.code, self.out, self.err),
            (0, "Personaje ana creado desde dibujo.svg:"
                " 15 piezas de boca quitadas\n", ""))
        esperados = (["personaje.json", "pose_frente.svg", "ojos_cerrados.svg",
                      "boca_silencio.svg"] + [f"boca_{k}.svg" for k in BOCAS])
        self.assertEqual(
            sorted(os.listdir("personajes/ana")), sorted(esperados))

    def test_pasa_validar(self):
        self.assertEqual(validar_personaje("personajes/ana").errores, [])
        code, out, err = run(["personaje", "validar", "personajes/ana"])
        self.assertEqual((code, err), (0, ""))

    def test_json_numerico(self):
        data = json.loads(self.leer("personaje.json"))
        self.assertEqual(data["nombre"], "ana")
        self.assertEqual(data["ojos_cerrados"], "ojos_cerrados.svg")
        self.assertEqual(sorted(data["bocas"]), sorted(BOCAS + ("silencio",)))
        (p,) = data["poses"]
        self.assertEqual(p["nombre"], "frente")
        self.assertEqual(p["archivo"], "pose_frente.svg")
        self.assertIs(p["parpadea"], False)
        s = 0.45
        for punto in ("boca", "ojos"):
            for eje in "xy":
                v = p[punto][eje]
                self.assertIsInstance(v, (int, float))
                self.assertNotIsInstance(v, (str, bool))
        # drawing 2400x3200 -> s=0.45, centred: 1080 x 1440 at y offset 240.
        self.assertAlmostEqual(p["boca"]["x"], ZONA_CENTRO[0] * s, places=2)
        self.assertAlmostEqual(
            p["boca"]["y"], 240 + ZONA_CENTRO[1] * s, places=2)
        self.assertEqual(p["ojos"], {"x": 540, "y": 960})

    def test_pose(self):
        texto = self.leer("pose_frente.svg")
        self.assertIn('viewBox="0 0 1080 1920"', texto)
        raiz, cs = cajas(texto)
        self.assertEqual(raiz.get("width"), "1080")
        self.assertEqual(raiz.get("height"), "1920")
        # white background and the 15 pieces are gone; only the face remains.
        self.assertEqual(len(cs), 1)
        x0, y0, x1, y1 = cs[0]
        self.assertAlmostEqual(x0, 600 * 0.45, places=2)
        self.assertAlmostEqual(y0, 240 + 300 * 0.45, places=2)
        self.assertNotIn("<rect", texto)

    def test_silencio(self):
        _, cs = cajas(self.leer("boca_silencio.svg"))
        self.assertEqual(len(cs), 15)
        x0, y0, x1, y1 = union(cs)
        s = 0.45
        self.assertAlmostEqual(x0, 540 + (1260 - ZONA_CENTRO[0]) * s, places=2)
        self.assertAlmostEqual(y0, 960 + (1370 - ZONA_CENTRO[1]) * s, places=2)
        self.assertAlmostEqual(x1 - x0, 700 * s, places=2)
        self.assertAlmostEqual(y1 - y0, 320 * s, places=2)

    def test_bocas_escaladas(self):
        sx0, sy0, sx1, sy1 = union(cajas(self.leer("boca_silencio.svg"))[1])
        w, h = sx1 - sx0, sy1 - sy0
        for clave, (fx, fy) in FACTORES.items():
            with self.subTest(clave):
                raiz, cs = cajas(self.leer(f"boca_{clave}.svg"))
                self.assertEqual(raiz.get("viewBox"), "0 0 1080 1920")
                x0, y0, x1, y1 = union(cs)
                self.assertAlmostEqual(x1 - x0, w * fx, delta=0.01)
                self.assertAlmostEqual(y1 - y0, h * fy, delta=0.01)
                self.assertAlmostEqual(y0, sy0, delta=0.01)
                self.assertAlmostEqual(
                    (x0 + x1) / 2, (sx0 + sx1) / 2, delta=0.01)

    def test_mbp_linea(self):
        sx0, sy0, sx1, sy1 = union(cajas(self.leer("boca_silencio.svg"))[1])
        raiz, cs = cajas(self.leer("boca_mbp.svg"))
        self.assertEqual(len(cs), 1)
        formas = [e for e in raiz.iter() if e.tag.endswith(("line", "path"))]
        self.assertEqual(len(formas), 1)
        self.assertEqual(formas[0].get("stroke-linecap"), "round")
        self.assertEqual(formas[0].get("stroke"), "#5a1f1f")
        self.assertEqual(formas[0].get("fill", "none"), "none")
        x0, y0, x1, y1 = cs[0]
        self.assertAlmostEqual(x1 - x0, sx1 - sx0, delta=0.01)
        self.assertAlmostEqual(y1 - y0, 0, delta=0.01)
        self.assertAlmostEqual((x0 + x1) / 2, (sx0 + sx1) / 2, delta=0.01)
        self.assertAlmostEqual(y0, (sy0 + sy1) / 2, delta=0.01)

    def test_ojos_cerrados_vacio(self):
        _, cs = cajas(self.leer("ojos_cerrados.svg"))
        self.assertEqual(cs, [])


class DesdeSvgBordesTest(DesdeSvgBase):
    def test_pieza_en_el_borde_se_quita_y_la_que_sobrepasa_se_queda(self):
        extra = (
            '<rect x="1250" y="1360" width="820" height="10"/>'  # on the edge
            '<rect x="1250" y="1700" width="820.01" height="10"/>'  # sticks out
        )
        self.dibujo(dibujo_svg(extra))
        code, out, err = self.crear()
        self.assertEqual(code, 0, err)
        self.assertIn("16 piezas de boca quitadas", out)
        _, cs = cajas(self.leer("pose_frente.svg"))
        self.assertEqual(len(cs), 2)  # face + the one that crosses

    def test_una_pieza_singular(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
               '<rect x="10" y="10" width="5" height="5"/></svg>')
        self.dibujo(svg)
        code, out, err = self.crear(zona="0,0,50,50")
        self.assertEqual(
            (code, out, err),
            (0, "Personaje ana creado desde dibujo.svg:"
                " 1 pieza de boca quitada\n", ""))

    def test_rect_blanco_que_no_cubre_todo_se_conserva(self):
        extra = '<rect x="0" y="0" width="100" height="100" fill="white"/>'
        self.dibujo(dibujo_svg(extra, fondo=False))
        self.assertEqual(self.crear()[0], 0)
        _, cs = cajas(self.leer("pose_frente.svg"))
        self.assertEqual(len(cs), 2)

    def test_variantes_de_blanco(self):
        for fill in ('fill="white"', 'fill="#ffffff"',
                     'fill="rgb(255, 255, 255)"', 'style="fill:#FFF"'):
            with self.subTest(fill):
                shutil.rmtree("personajes", ignore_errors=True)
                fondo = f'<rect width="2400" height="3200" {fill}/>'
                self.dibujo(dibujo_svg(fondo, fondo=False))
                self.assertEqual(self.crear()[0], 0)
                _, cs = cajas(self.leer("pose_frente.svg"))
                self.assertEqual(len(cs), 1)

    def test_otro_fondo_se_conserva(self):
        extra = '<rect width="2400" height="3200" fill="#eee"/>'
        self.dibujo(dibujo_svg(extra, fondo=False))
        self.assertEqual(self.crear()[0], 0)
        _, cs = cajas(self.leer("pose_frente.svg"))
        self.assertEqual(len(cs), 2)

    def test_tamano_por_width_height_y_viewbox_con_origen(self):
        self.dibujo(dibujo_svg(cabecera='width="2400px" height="3200"'))
        self.assertEqual(self.crear()[0], 0)
        data = json.loads(self.leer("personaje.json"))
        self.assertAlmostEqual(data["poses"][0]["boca"]["x"], 1660 * 0.45, 2)
        shutil.rmtree("personajes")
        # viewBox origin 100,200: --boca keeps the viewBox units.
        svg = ('<svg xmlns="http://www.w3.org/2000/svg"'
               ' viewBox="100 200 200 200">'
               '<rect x="150" y="250" width="10" height="10"/></svg>')
        self.dibujo(svg)
        self.assertEqual(self.crear(zona="150,250,10,10")[0], 0)
        data = json.loads(self.leer("personaje.json"))
        # s = 5.4 -> 1080 wide, y offset (1920-1080)/2 = 420; centre (155,255).
        self.assertAlmostEqual(data["poses"][0]["boca"]["x"], 55 * 5.4, 2)
        self.assertAlmostEqual(data["poses"][0]["boca"]["y"], 420 + 55 * 5.4, 2)

    def test_sanitiza_script_eventos_e_imagen(self):
        extra = (
            '<script>alert(1)</script><image href="http://x/y.png"/>'
            '<circle cx="1" cy="1" r="5" onclick="x()"/>'
            '<rect x="1260" y="1370" width="5" height="5" onclick="x()"/>'
        )
        self.dibujo(dibujo_svg(extra))
        self.assertEqual(self.crear()[0], 0)
        for nombre in os.listdir("personajes/ana"):
            texto = self.leer(nombre).lower()
            for malo in ("<script", "onclick", "<image", "http://x"):
                self.assertNotIn(malo, texto, nombre)

    def test_defs_se_copian(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
               '<defs><linearGradient id="g"><stop offset="0"'
               ' stop-color="#f00"/></linearGradient></defs>'
               '<rect x="10" y="10" width="5" height="5" fill="url(#g)"/></svg>')
        self.dibujo(svg)
        self.assertEqual(self.crear(zona="0,0,50,50")[0], 0)
        self.assertIn('id="g"', self.leer("boca_A.svg"))

    def test_importa_en_interprete_limpio(self):
        import subprocess
        import sys

        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for modulo in ("atta_video.personaje", "atta_video.bocas",
                       "atta_video.ejemplo"):
            codigo = f"import sys; sys.path.insert(0, sys.argv[1]); import {modulo}"
            r = subprocess.run(
                [sys.executable, "-I", "-c", codigo, raiz],
                cwd=self.tmp, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stderr), (0, ""), modulo)


class DesdeSvgErroresTest(DesdeSvgBase):
    def fallo(self, mensaje, *, dibujo="dibujo.svg", zona=ZONA, antes=None):
        code, out, err = self.crear(dibujo=dibujo, zona=zona)
        self.assertEqual((code, out, err), (1, "", mensaje + "\n"))
        self.assertNotIn("Traceback", err)
        self.assertEqual(self.estado(), antes)

    def test_sin_piezas_en_la_zona(self):
        self.dibujo()
        self.fallo("No hay piezas dentro de la zona de la boca 0,0,100,100",
                   zona="0,0,100,100")

    def test_pieza_que_solo_cruza_el_borde(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
               '<rect x="10" y="10" width="41" height="5"/></svg>')
        self.dibujo(svg)
        self.fallo("No hay piezas dentro de la zona de la boca 0,0,50,50",
                   zona="0,0,50,50")

    def test_no_es_svg(self):
        self.fallo("El dibujo debe ser SVG: dibujo.png."
                   " Vectorízalo primero con atta-video personaje vectorizar",
                   dibujo="dibujo.png")

    def test_mayusculas_validas(self):
        self.dibujo(nombre="DIBUJO.SVG")
        code, out, err = self.crear(dibujo="DIBUJO.SVG")
        self.assertEqual((code, err), (0, ""))

    def test_ya_existe_antes_de_leer(self):
        os.makedirs("personajes/ana")
        self.fallo("Ya existe el personaje ana", dibujo="falta.svg",
                   antes=["personajes/ana"])

    def test_ya_existe_enlace_roto(self):
        os.makedirs("personajes")
        os.symlink("no-existe", "personajes/ana")
        self.fallo("Ya existe el personaje ana", dibujo="falta.svg",
                   antes=["personajes/ana"])

    def test_nombre_no_valido(self):
        self.dibujo()
        code, out, err = run(["personaje", "desde-svg", "dibujo.svg",
                              "--boca", ZONA, "--nombre", "../x"])
        self.assertEqual(
            (code, out, err),
            (1, "", "Nombre de personaje no válido: ../x."
                    " Usa letras, números, guiones o guiones bajos.\n"))
        self.assertIsNone(self.estado())

    def test_nombre_con_nul(self):
        self.dibujo()
        code, out, err = run(["personaje", "desde-svg", "dibujo.svg",
                              "--boca", ZONA, "--nombre", "a\x00b"])
        self.assertEqual((code, out), (1, ""))
        self.assertIn("Nombre de personaje no válido: 'a\\x00b'.", err)

    def test_svg_inexistente(self):
        self.fallo("No se encontró el dibujo falta.svg: revisa la ruta",
                   dibujo="falta.svg")

    def test_svg_ilegible(self):
        os.mkdir("carpeta.svg")
        code, out, err = self.crear(dibujo="carpeta.svg")
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.startswith("No se pudo leer el dibujo carpeta.svg: "))
        self.assertTrue(err.endswith(
            ". Revisa los permisos y vuelve a ejecutar\n"), err)
        self.assertIsNone(self.estado())

    def test_svg_no_admitido(self):
        casos = {
            "doctype": '<!DOCTYPE svg [<!ENTITY a "b">]>'
                       '<svg xmlns="http://www.w3.org/2000/svg"/>',
            "xml roto": "<svg",
            "rotate": dibujo_svg(
                '<g transform="rotate(10)"><rect width="1" height="1"/></g>'),
            "raiz": '<html xmlns="http://www.w3.org/1999/xhtml"/>',
        }
        for nombre, texto in casos.items():
            with self.subTest(nombre):
                self.dibujo(texto)
                code, out, err = self.crear()
                self.assertEqual((code, out), (1, ""))
                self.assertTrue(
                    err.startswith("No se pudo leer el dibujo dibujo.svg: "), err)
                self.assertTrue(err.endswith(
                    ". Corrige el SVG y vuelve a ejecutar\n"), err)
                self.assertEqual(err.count("\n"), 1)
                self.assertIsNone(self.estado())

    def test_motivo_de_rotate_y_doctype(self):
        self.dibujo(dibujo_svg(
            '<g transform="rotate(10)"><rect width="1" height="1"/></g>'))
        self.assertIn("rotate", self.crear()[2])
        self.dibujo('<!DOCTYPE svg><svg xmlns="http://www.w3.org/2000/svg"/>')
        self.assertIn("DOCTYPE", self.crear()[2])

    def test_sin_tamano(self):
        for cab in ("", 'width="0" height="10"', 'width="50%" height="10"',
                    'viewBox="0 0 0 10"'):
            with self.subTest(cab):
                self.dibujo(dibujo_svg(cabecera=cab))
                self.fallo(
                    "El dibujo dibujo.svg no indica su tamaño."
                    " Agrega viewBox a la etiqueta <svg> y vuelve a ejecutar")

    def test_boca_mal_formada(self):
        self.dibujo()
        casos = ["1,2,3", "1,2,3,4,5", "a,b,c,d", "nan,0,1,1", "0,0,inf,1",
                 "0,0,0,5", "0,0,5,-1", "", "1_0,0,5,5", "0,0,5,"]
        for zona in casos:
            with self.subTest(zona):
                code, out, err = self.crear(zona=zona)
                self.assertEqual(
                    (code, out, err),
                    (1, "", "La zona de la boca debe ser x,y,ancho,alto con"
                            " números y ancho y alto mayores que 0: "
                            f"{zona or chr(34) * 2}. Escribe --boca x,y,ancho,alto\n"))
                self.assertIsNone(self.estado())

    def test_boca_hostil(self):
        self.dibujo()
        for zona in ("9" * 5000 + ",0,1,1", "0,0,1," + "9" * 5000,
                     "1\x1b[31m,0,1,1\x00"):
            with self.subTest(zona[:10]):
                code, out, err = self.crear(zona=zona)
                self.assertEqual((code, out), (1, ""))
                self.assertTrue(err.startswith(
                    "La zona de la boca debe ser x,y,ancho,alto"), err)
                self.assertEqual(err.count("\n"), 1)
                self.assertLess(len(err), 400)
                self.assertNotIn("\x1b", err)
                self.assertNotIn("Traceback", err)
                self.assertIsNone(self.estado())

    def test_nombre_hostil_largo_en_mensaje_corto(self):
        self.dibujo()
        code, out, err = run(["personaje", "desde-svg", "dibujo.svg",
                              "--boca", ZONA, "--nombre", "x/" * 5000])
        self.assertEqual((code, out), (1, ""))
        self.assertLess(len(err), 400)

    def test_dibujo_hostil_largo_en_mensaje_corto(self):
        code, out, err = self.crear(dibujo="a" * 5000 + ".png")
        self.assertEqual((code, out), (1, ""))
        self.assertLess(len(err), 400)

    def test_fallo_de_escritura_limpia_todo(self):
        self.dibujo()
        import builtins

        real = builtins.open
        cuenta = []

        def falso(ruta, modo="r", *a, **k):
            if "w" in str(modo) and "personajes" in str(ruta):
                cuenta.append(ruta)
                if len(cuenta) == 3:
                    raise PermissionError(13, "Permission denied")
            return real(ruta, modo, *a, **k)

        with mock.patch("builtins.open", falso):
            code, out, err = self.crear()
        self.assertEqual(len(cuenta), 3)
        self.assertEqual(
            (code, out, err),
            (1, "", "No se pudo crear el personaje ana: Permission denied."
                    " Revisa los permisos de personajes/ y vuelve a ejecutar\n"))
        self.assertIsNone(self.estado())

    def test_fallo_de_escritura_conserva_personajes_previa(self):
        self.dibujo()
        os.makedirs("personajes/otro")
        import builtins

        real = builtins.open

        def falso(ruta, modo="r", *a, **k):
            if "w" in str(modo) and "personajes" in str(ruta):
                raise OSError(28, "No space left on device")
            return real(ruta, modo, *a, **k)

        with mock.patch("builtins.open", falso):
            code, out, err = self.crear()
        self.assertEqual(code, 1)
        self.assertEqual(self.estado(), ["personajes/otro"])

    def test_argumentos_faltantes_en_espanol(self):
        for argv in (["personaje", "desde-svg", "d.svg", "--nombre", "ana"],
                     ["personaje", "desde-svg", "d.svg", "--boca", ZONA],
                     ["personaje", "desde-svg"],
                     ["personaje", "desde-svg", "d.svg", "e.svg",
                      "--boca", ZONA, "--nombre", "ana"]):
            with self.subTest(argv):
                code, out, err = run(argv)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("error: ", err)
                self.assertNotIn("the following", err)
                self.assertNotIn("required", err)
                self.assertNotIn("unrecognized", err)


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
        with open(os.path.join(self.base, "poses/frente.svg"), "rb") as f:
            datos_base = f.read()
        self.assertIn(
            'href="data:image/svg+xml;base64,'
            + base64.b64encode(datos_base).decode("ascii") + '"',
            svg,
        )
        self.assertNotIn('href="frente.svg"', svg)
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
        self.assertIn(
            'href="data:image/png;base64,'
            + base64.b64encode(_png(1080, 1920)).decode("ascii") + '"',
            svg,
        )
        self.assertNotIn("../base.png", svg)
        self.assertEqual(self.cargar()["poses"][1]["boca"]["x"], 680)
        self.assertEqual(run(["personaje", "validar", self.base])[0], 0)

    def _hrefs(self):
        import xml.etree.ElementTree as ET

        arbol = ET.parse(os.path.join(self.base, "poses/frente-izq.svg"))
        res = []
        for el in arbol.iter():
            for clave, valor in el.attrib.items():
                if clave == "href" or clave.endswith("}href"):
                    res.append(valor)
        return res

    def test_sin_href_externo(self):
        for archivo in ("poses/frente.svg", "base.png"):
            with self.subTest(archivo=archivo):
                self._tmp.cleanup()
                self._tmp = tempfile.TemporaryDirectory()
                self.base = os.path.join(self._tmp.name, "ana")
                os.makedirs(os.path.join(self.base, "poses"))
                self.montar(archivo=archivo)
                self.assertEqual(self.espejo()[0], 0)
                hrefs = self._hrefs()
                self.assertTrue(hrefs)
                for h in hrefs:
                    self.assertTrue(h.startswith(("data:", "#")), h)

    def test_base_svg_incrustada_byte_a_byte(self):
        self.montar()
        self.assertEqual(self.espejo()[0], 0)
        (href,) = self._hrefs()
        prefijo = "data:image/svg+xml;base64,"
        self.assertTrue(href.startswith(prefijo))
        with open(os.path.join(self.base, "poses/frente.svg"), "rb") as f:
            self.assertEqual(base64.b64decode(href[len(prefijo):]), f.read())
        svg = open(os.path.join(self.base, "poses/frente-izq.svg")).read()
        self.assertIn('width="1080" height="1920"/>', svg)
        self.assertIn('transform="translate(1080 0) scale(-1 1)"', svg)

    def test_hoja_con_pose_espejada(self):
        self.montar()
        self.assertEqual(self.espejo()[0], 0)
        self.assertEqual(run(["personaje", "hoja", self.base])[0], 0)

    def test_lectura_fallida(self):
        self.montar()
        with mock.patch(
            "atta_video.personaje._leer_base", side_effect=OSError("boom")
        ):
            self.error(
                "No se pudo leer la imagen de la pose frente en ana: revisa el"
                " archivo y vuelve a ejecutar"
            )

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
