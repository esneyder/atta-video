import shutil
import subprocess
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
HAY_GIT = shutil.which("git") is not None and (RAIZ / ".git").exists()
MOTIVO = "requiere git en el PATH y un checkout con .git en la raíz"


def git(*args):
    return subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, text=True)


@unittest.skipUnless(HAY_GIT, MOTIVO)
class GitignoreTest(unittest.TestCase):
    def test_rutas_generadas_en_raiz_se_ignoran(self):
        for ruta in [
            "atta_video.egg-info/SOURCES.txt",
            "personajes/luna/personaje.json",
            "videos/demo/salida.mp4",
            "modelos/ggml-small.bin",
        ]:
            with self.subTest(ruta=ruta):
                r = git("check-ignore", "-q", ruta)
                self.assertEqual(r.returncode, 0, f"{ruta} no está ignorada")

    def test_rutas_anidadas_no_se_ignoran(self):
        for ruta in [
            "docs/personajes/notas.md",
            "docs/videos/notas.md",
            "docs/modelos/notas.md",
        ]:
            with self.subTest(ruta=ruta):
                r = git("check-ignore", "-q", ruta)
                self.assertEqual(r.returncode, 1, f"{ruta} está ignorada")

    def test_ningun_archivo_rastreado_queda_oculto(self):
        r = git("ls-files", "-ci", "--exclude-standard", "--",
                "personajes", "videos", "modelos", "atta_video.egg-info")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "",
                         f"archivos rastreados ocultos:\n{r.stdout}")


if __name__ == "__main__":
    unittest.main()
