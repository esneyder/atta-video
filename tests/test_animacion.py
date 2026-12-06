import copy
import unittest

from atta_video.animacion import cuadro

CLAVES = ["r", "A", "E", "I", "O", "U", "mbp", "FV", "L", "S", "silencio"]


def personaje(nombre="clo"):
    return {
        "nombre": nombre,
        "poses": [
            {"nombre": "frente", "archivo": "poses/frente.svg",
             "boca": {"x": 1, "y": 2}, "ojos": {"x": 3, "y": 4}},
            {"nombre": "lado", "archivo": "poses/lado.svg",
             "boca": {"x": 5, "y": 6}, "ojos": {"x": 7, "y": 8}},
        ],
        "bocas": {k: f"bocas/{k}.svg" for k in CLAVES},
        "ojos_cerrados": "ojos/cerrados.svg",
    }


def escena(**cambios):
    base = {"pose": "lado", "voz_inicio": 0, "voz_duracion": 5,
            "duracion": 20, "bocas": [[0.0, "A"], [0.2, "r"]]}
    base.update(cambios)
    return base


class CriteriosTest(unittest.TestCase):
    def test_boca_a_y_r_sobre_la_pose_de_la_escena(self):
        p = personaje()
        c1 = cuadro(p, escena(), 0.1)
        self.assertEqual(c1["boca"], "bocas/A.svg")
        self.assertEqual(c1["pose"], {"archivo": "poses/lado.svg",
                                      "boca": {"x": 5, "y": 6},
                                      "ojos": {"x": 7, "y": 8}})
        c2 = cuadro(p, escena(), 0.3)
        self.assertEqual(c2["boca"], "bocas/r.svg")
        self.assertEqual(c2["pose"]["archivo"], "poses/lado.svg")

    def test_limite_exacto_0_2_ya_es_r(self):
        self.assertEqual(cuadro(personaje(), escena(), 0.2)["boca"], "bocas/r.svg")

    def test_voz_inicio_desplaza_la_linea(self):
        e = escena(voz_inicio=1.0)
        self.assertEqual(cuadro(personaje(), e, 1.1)["boca"], "bocas/A.svg")
        self.assertEqual(cuadro(personaje(), e, 1.3)["boca"], "bocas/r.svg")

    def test_nombre_no_influye(self):
        a, b = personaje("clo"), personaje("sol")
        e = escena()
        for i in range(401):
            t = i * 0.05
            self.assertEqual(cuadro(a, e, t), cuadro(b, e, t))

    def test_ojos_cerrados_cada_6s_maximo_0_2_y_abiertos_al_final(self):
        p, e = personaje(), escena()
        n = 2000
        cerrado = [cuadro(p, e, i * 0.01)["ojos"] is not None for i in range(n + 1)]
        racha = maximo = 0
        for c in cerrado:
            racha = racha + 1 if c else 0
            maximo = max(maximo, racha)
        self.assertGreater(maximo, 0)
        self.assertLessEqual(maximo * 0.01, 0.2)
        for ini in range(200, 1400 + 1, 10):
            self.assertTrue(any(cerrado[ini:ini + 601]), ini)
        self.assertEqual(cuadro(p, e, 20)["ojos"], None)
        self.assertEqual(cuadro(p, e, 2.0)["ojos"], "ojos/cerrados.svg")
        self.assertIsNone(cuadro(p, e, 2.15)["ojos"])
        self.assertIsNone(cuadro(p, e, 1.99)["ojos"])

    def test_parpadeo_que_no_cabe_se_omite(self):
        e = escena(duracion=6.1)
        self.assertIsNone(cuadro(personaje(), e, 6.0)["ojos"])
        self.assertIsNone(cuadro(personaje(), e, 6.05)["ojos"])

    def test_escena_corta_sin_parpadeo(self):
        e = escena(duracion=2.1)
        for i in range(211):
            self.assertIsNone(cuadro(personaje(), e, i * 0.01)["ojos"])

    def test_silencio_fuera_de_la_voz(self):
        p = personaje()
        e = escena(voz_inicio=1.0, voz_duracion=0.5)
        self.assertEqual(cuadro(p, e, 0.5)["boca"], "bocas/silencio.svg")
        self.assertEqual(cuadro(p, e, -1)["boca"], "bocas/silencio.svg")
        self.assertEqual(cuadro(p, e, 1.5)["boca"], "bocas/silencio.svg")
        self.assertEqual(cuadro(p, e, 1.49)["boca"], "bocas/r.svg")

    def test_linea_vacia_o_aun_no_empezada(self):
        p = personaje()
        self.assertEqual(cuadro(p, escena(bocas=[]), 1)["boca"], "bocas/silencio.svg")
        e = escena(bocas=[[0.5, "E"]])
        self.assertEqual(cuadro(p, e, 0.2)["boca"], "bocas/silencio.svg")
        self.assertEqual(cuadro(p, e, 0.5)["boca"], "bocas/E.svg")
        self.assertEqual(cuadro(p, e, 4)["boca"], "bocas/E.svg")

    def test_no_muta_entradas(self):
        p, e = personaje(), escena()
        p0, e0 = copy.deepcopy(p), copy.deepcopy(e)
        c = cuadro(p, e, 0.1)
        c["pose"]["boca"]["x"] = 99
        self.assertEqual((p, e), (p0, e0))


class ErroresTest(unittest.TestCase):
    def falla(self, p, e, t, texto=None):
        with self.assertRaises(ValueError) as ctx:
            cuadro(p, e, t)
        if texto:
            self.assertIn(texto, str(ctx.exception))
        return str(ctx.exception)

    def test_pose_inexistente(self):
        self.falla(personaje(), escena(pose="atras"),
                   0.1, "La pose atras no existe en el personaje")

    def test_poses_mal_formadas(self):
        for poses in ({"a": 1}, None, "x", [{"archivo": "a"}], ["x"]):
            p = personaje()
            p["poses"] = poses
            self.falla(p, escena(), 0.1)

    def test_pose_con_datos_invalidos(self):
        for malo in ("", "a\0b", 5, None):
            p = personaje()
            p["poses"][1]["archivo"] = malo
            self.falla(p, escena(), 0.1)
        p = personaje()
        del p["poses"][1]["boca"]
        self.falla(p, escena(), 0.1)
        for punto in ("boca", "ojos"):
            for malo in ({"y": 1}, {"x": "a", "y": 1}, {"x": 1, "y": None},
                         {"x": True, "y": 1}):
                p = personaje()
                p["poses"][1][punto] = malo
                self.falla(p, escena(), 0.1)

    def test_escena_muy_larga_no_se_cuelga(self):
        e = escena(duracion=1e12, voz_duracion=1e12)
        self.assertEqual(cuadro(personaje(), e, 2.05)["ojos"], "ojos/cerrados.svg")
        self.assertIsNone(cuadro(personaje(), e, 4.0 * 1e9 + 3.0)["ojos"])
        self.assertEqual(
            cuadro(personaje(), e, 4.0 * 1e9 + 2.05)["ojos"], "ojos/cerrados.svg"
        )

    def test_nombres_de_pose_raros(self):
        for malo in ("", "a\0b", 5, None, ["lado"]):
            self.falla(personaje(), escena(pose=malo), 0.1)

    def test_boca_inexistente(self):
        self.falla(personaje(), escena(bocas=[[0, "Z"]]), 0.1,
                   "La boca Z no existe en el personaje")

    def test_claves_de_boca_raras(self):
        for malo in ("", "a\0b", 5, None, ["A"]):
            self.falla(personaje(), escena(bocas=[[0, malo]]), 0.1)

    def test_falta_silencio_u_ojos(self):
        p = personaje()
        del p["bocas"]["silencio"]
        self.falla(p, escena(), 0.1, "Falta la boca silencio")
        p = personaje()
        del p["ojos_cerrados"]
        self.falla(p, escena(), 0.1, "Falta la imagen de ojos cerrados")

    def test_rutas_invalidas(self):
        for malo in ("", "a\0b", 5, None):
            p = personaje()
            p["bocas"]["A"] = malo
            self.falla(p, escena(), 0.1)
            p = personaje()
            p["ojos_cerrados"] = malo
            self.falla(p, escena(), 0.1)
            p = personaje()
            p["bocas"]["silencio"] = malo
            self.falla(p, escena(), 0.1)

    def test_bocas_no_es_dict(self):
        p = personaje()
        p["bocas"] = []
        self.falla(p, escena(), 0.1)

    def test_personaje_o_escena_no_es_dict(self):
        self.falla([], escena(), 0.1)
        self.falla(personaje(), [], 0.1)

    def test_linea_desordenada_o_no_numerica(self):
        self.falla(personaje(), escena(bocas=[[0.5, "A"], [0.2, "r"]]), 0.1,
                   "ordenada")
        for malo in ("0", None, True, float("nan"), float("inf")):
            self.falla(personaje(), escena(bocas=[[malo, "A"]]), 0.1)
        for malo in (5, [0.1], [0.1, "A", 3], None, "AB"):
            self.falla(personaje(), escena(bocas=[malo]), 0.1)
        self.falla(personaje(), escena(bocas="x"), 0.1)

    def test_t_invalido(self):
        for malo in ("1", None, True, False, float("nan"), float("inf"), [1]):
            self.falla(personaje(), escena(), malo)

    def test_campos_de_escena_faltantes_o_invalidos(self):
        for campo in ("pose", "voz_inicio", "voz_duracion", "duracion", "bocas"):
            e = escena()
            del e[campo]
            self.falla(personaje(), e, 0.1, f"La escena no indica {campo}")
        for campo in ("voz_inicio", "voz_duracion", "duracion"):
            for malo in ("1", None, True, float("nan")):
                self.falla(personaje(), escena(**{campo: malo}), 0.1, campo)
        self.falla(personaje(), escena(duracion=-1), 0.1, "duracion")
        self.falla(personaje(), escena(voz_duracion=-1), 0.1, "voz_duracion")

    def test_mensajes_en_espanol_con_siguiente_paso(self):
        msg = self.falla(personaje(), escena(), "x")
        self.assertIn("número", msg)


class CamposNuevosTest(unittest.TestCase):
    def con(self, **campos):
        p = personaje()
        p["poses"][1].update(campos)
        return p

    def test_escala_por_defecto_1_y_pose_sin_escala(self):
        c = cuadro(personaje(), escena(), 0.1)
        self.assertEqual(c["escala"], 1)
        self.assertEqual(c["pose"]["boca"], {"x": 5, "y": 6})

    def test_escala_085(self):
        p = self.con(boca={"x": 5, "y": 6, "escala": 0.85})
        c = cuadro(p, escena(), 0.1)
        self.assertEqual(c["escala"], 0.85)
        self.assertEqual(c["pose"]["boca"], {"x": 5, "y": 6})

    def test_escala_invalida(self):
        for malo in (0, -1, "0.85", True, None, float("nan"), float("inf")):
            with self.subTest(malo=malo):
                p = self.con(boca={"x": 5, "y": 6, "escala": malo})
                with self.assertRaises(ValueError) as cm:
                    cuadro(p, escena(), 0.1)
                self.assertEqual(
                    str(cm.exception),
                    "La escala de la boca de la pose lado debe ser un número "
                    "mayor que 0; corrige personaje.json",
                )

    def test_rotacion_y_escala_x_por_defecto(self):
        c = cuadro(personaje(), escena(), 0.1)
        self.assertEqual(
            (c["rotacion"], c["escala_x"], c["ojos_rotacion"]), (0, 1, 0)
        )

    def test_rotacion_y_escala_x_de_la_pose(self):
        p = self.con(
            boca={"x": 5, "y": 6, "rotacion": -8, "escala_x": 0.9},
            ojos={"x": 7, "y": 8, "rotacion": -8},
        )
        c = cuadro(p, escena(), 0.1)
        self.assertEqual(
            (c["rotacion"], c["escala_x"], c["ojos_rotacion"]), (-8, 0.9, -8)
        )
        self.assertEqual(c["escala"], 1)

    def test_rotacion_limites_validos(self):
        for rot in (-45, 45, 0, 44.9999):
            with self.subTest(rot=rot):
                p = self.con(
                    boca={"x": 5, "y": 6, "rotacion": rot},
                    ojos={"x": 7, "y": 8, "rotacion": rot},
                )
                c = cuadro(p, escena(), 0.1)
                self.assertEqual((c["rotacion"], c["ojos_rotacion"]), (rot, rot))

    def test_rotacion_y_escala_x_invalidas(self):
        casos = [
            ("boca", "rotacion", "La rotación de la boca"),
            ("boca", "escala_x", "La escala_x de la boca"),
            ("ojos", "rotacion", "La rotación de los ojos"),
        ]
        malos = {
            "rotacion": (46, -45.0001, 45.0001, "8", True, None,
                         float("nan"), float("inf"), 10 ** 5000),
            "escala_x": (0, -1, "0.9", True, None, float("nan"),
                         float("inf"), -(10 ** 5000), 10 ** 5000, 10 ** 309),
        }
        for parte, campo, texto in casos:
            for i, malo in enumerate(malos[campo]):
                with self.subTest(parte=parte, campo=campo, i=i):
                    p = self.con(**{parte: {"x": 5, "y": 6, campo: malo}})
                    with self.assertRaises(ValueError) as cm:
                        cuadro(p, escena(), 0.1)
                    msg = str(cm.exception)
                    self.assertIn(texto + " de la pose lado", msg)
                    self.assertIn("corrige personaje.json", msg)

    def test_escala_por_escala_x_debe_caber_en_float(self):
        p = self.con(boca={"x": 5, "y": 6, "escala": 1.7, "escala_x": 1e308})
        c = cuadro(p, escena(), 0.1)
        self.assertEqual((c["escala"], c["escala_x"]), (1.7, 1e308))
        for escala, escala_x in ((1.8, 1e308), (2, 10 ** 308), (1e308, 2)):
            with self.subTest(escala=escala, escala_x=escala_x):
                p = self.con(boca={"x": 5, "y": 6, "escala": escala,
                                   "escala_x": escala_x})
                with self.assertRaises(ValueError) as cm:
                    cuadro(p, escena(), 0.1)
                self.assertEqual(
                    str(cm.exception),
                    "La escala_x de la boca de la pose lado debe ser un número"
                    " mayor que 0; corrige personaje.json",
                )

    def test_reposo_reemplaza_silencio_y_r(self):
        p = self.con(reposo="bocas/triste-quieta.svg")
        self.assertEqual(cuadro(p, escena(), 0.1)["boca"], "bocas/A.svg")
        self.assertEqual(cuadro(p, escena(), 0.3)["boca"], "bocas/triste-quieta.svg")
        self.assertEqual(cuadro(p, escena(), 9)["boca"], "bocas/triste-quieta.svg")

    def test_otra_pose_sin_reposo_sigue_igual(self):
        p = self.con(reposo="bocas/q.svg")
        e = escena(pose="frente")
        self.assertEqual(cuadro(p, e, 0.3)["boca"], "bocas/r.svg")
        self.assertEqual(cuadro(p, e, 9)["boca"], "bocas/silencio.svg")

    def test_reposo_evita_exigir_silencio_solo_en_esa_pose(self):
        p = self.con(reposo="bocas/q.svg")
        del p["bocas"]["silencio"]
        self.assertEqual(cuadro(p, escena(), 9)["boca"], "bocas/q.svg")
        with self.assertRaisesRegex(ValueError, "Falta la boca silencio"):
            cuadro(p, escena(pose="frente"), 9)

    def test_reposo_invalido(self):
        for malo in (5, None, "", "a\0b"):
            with self.subTest(malo=malo):
                with self.assertRaises(ValueError) as cm:
                    cuadro(self.con(reposo=malo), escena(), 0.1)
                self.assertIn("La boca de reposo de la pose lado", str(cm.exception))
                self.assertIn("corrige personaje.json", str(cm.exception))

    def test_parpadea_false_nunca_cierra_ojos(self):
        p = self.con(parpadea=False)
        for t in (2.0, 2.05, 6.05):
            self.assertIsNone(cuadro(p, escena(), t)["ojos"])

    def test_parpadea_true_o_ausente_igual_que_antes(self):
        for p in (personaje(), self.con(parpadea=True)):
            self.assertEqual(cuadro(p, escena(), 2.05)["ojos"], "ojos/cerrados.svg")
            self.assertIsNone(cuadro(p, escena(), 3)["ojos"])

    def test_parpadea_no_booleano(self):
        for malo in ("no", 0, None):
            with self.subTest(malo=malo):
                with self.assertRaises(ValueError) as cm:
                    cuadro(self.con(parpadea=malo), escena(), 0.1)
                self.assertIn("true o false", str(cm.exception))


if __name__ == "__main__":
    unittest.main()


class PorPoseTest(unittest.TestCase):
    def con(self, **campos):
        p = personaje()
        p["poses"][1].update(campos)
        return p

    def test_bocas_de_la_pose_sobrescriben_solo_esa_pose(self):
        p = self.con(bocas={"A": "bocas/perfil/A.svg", "O": "bocas/perfil/O.svg"})
        e = escena(bocas=[[0.0, "A"], [1.0, "O"], [2.0, "E"]])
        self.assertEqual(cuadro(p, e, 0.5)["boca"], "bocas/perfil/A.svg")
        self.assertEqual(cuadro(p, e, 1.5)["boca"], "bocas/perfil/O.svg")
        self.assertEqual(cuadro(p, e, 2.5)["boca"], "bocas/E.svg")
        otra = escena(pose="frente", bocas=[[0.0, "A"]])
        self.assertEqual(cuadro(p, otra, 0.5)["boca"], "bocas/A.svg")

    def test_silencio_de_la_pose_sin_reposo(self):
        p = self.con(bocas={"silencio": "bocas/perfil/s.svg"})
        self.assertEqual(cuadro(p, escena(), 9)["boca"], "bocas/perfil/s.svg")

    def test_reposo_tiene_prioridad_sobre_bocas_de_la_pose(self):
        p = self.con(
            reposo="bocas/rep.svg",
            bocas={"silencio": "bocas/perfil/s.svg", "r": "bocas/perfil/r.svg"},
        )
        self.assertEqual(cuadro(p, escena(), 0.3)["boca"], "bocas/rep.svg")
        self.assertEqual(cuadro(p, escena(), 9)["boca"], "bocas/rep.svg")

    def test_ojos_cerrados_de_la_pose(self):
        p = self.con(ojos_cerrados="ojos/perfil-cerrados.svg")
        self.assertEqual(cuadro(p, escena(), 2.05)["ojos"], "ojos/perfil-cerrados.svg")
        otra = escena(pose="frente")
        self.assertEqual(cuadro(p, otra, 2.05)["ojos"], "ojos/cerrados.svg")

    def test_sin_parpadeo_no_hay_ojos_cerrados(self):
        p = self.con(ojos_cerrados="ojos/x.svg", parpadea=False)
        self.assertIsNone(cuadro(p, escena(), 2.05)["ojos"])

    def test_personaje_sigue_exigiendo_silencio_y_ojos(self):
        p = self.con(bocas={"silencio": "b/s.svg"}, ojos_cerrados="o/x.svg")
        del p["bocas"]["silencio"]
        with self.assertRaises(ValueError) as cm:
            cuadro(p, escena(), 0.1)
        self.assertEqual(str(cm.exception), "Falta la boca silencio")
        p = self.con(ojos_cerrados="o/x.svg")
        del p["ojos_cerrados"]
        with self.assertRaises(ValueError) as cm:
            cuadro(p, escena(), 0.1)
        self.assertEqual(str(cm.exception), "Falta la imagen de ojos cerrados")

    def test_clave_invalida_de_la_pose_se_ignora(self):
        p = self.con(bocas={"Z": "bocas/z.svg"})
        self.assertEqual(cuadro(p, escena(), 0.1)["boca"], "bocas/A.svg")

    def test_bocas_mal_formadas(self):
        casos = [
            ("x", "Las bocas de la pose lado deben ser un objeto; corrige personaje.json"),
            ({"A": 3}, "La boca A de la pose lado debe ser un texto no vacío y sin caracteres nulos; corrige personaje.json"),
            ({"A": ""}, "La boca A de la pose lado debe ser un texto no vacío y sin caracteres nulos; corrige personaje.json"),
            ({"A": "a\0b"}, "La boca A de la pose lado debe ser un texto no vacío y sin caracteres nulos; corrige personaje.json"),
        ]
        for valor, mensaje in casos:
            with self.subTest(valor=valor):
                with self.assertRaises(ValueError) as cm:
                    cuadro(self.con(bocas=valor), escena(), 0.1)
                self.assertEqual(str(cm.exception), mensaje)

    def test_ojos_cerrados_mal_formados(self):
        for valor in (3, "", "a\0"):
            with self.subTest(valor=valor):
                with self.assertRaises(ValueError) as cm:
                    cuadro(self.con(ojos_cerrados=valor), escena(), 0.1)
                self.assertEqual(
                    str(cm.exception),
                    "Los ojos cerrados de la pose lado debe ser un texto no vacío "
                    "y sin caracteres nulos; corrige personaje.json",
                )
