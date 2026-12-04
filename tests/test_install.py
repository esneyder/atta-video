import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "install.sh")
SYSTEM_PATH = "/usr/bin:/bin"

RED = (
    "✗ ffmpeg\n"
    "  Instalar: brew install ffmpeg\n"
    "✓ node\n"
    "✗ ELEVENLABS_API_KEY\n"
    "  Instalar: export ELEVENLABS_API_KEY=<tu clave>\n"
)
GREEN = (
    "✓ node\n✓ ffmpeg\n✓ whisper\n✓ hyperframes\n✓ voz local\n"
    "✗ ELEVENLABS_API_KEY\n"
    "  Instalar: export ELEVENLABS_API_KEY=<tu clave>\n"
    "Todo listo.\n"
)
VOZ = (
    "✓ node\n"
    "✗ voz local\n"
    "  Instalar: Ajustes del Sistema > Accesibilidad > Contenido hablado"
    " > Voz del sistema\n"
    "Faltan dependencias obligatorias: 1.\n"
)


class InstallShTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="atta-install-")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.bin = os.path.join(self.tmp, "bin")
        self.home = os.path.join(self.tmp, "home")
        self.cwd = os.path.join(self.tmp, "cwd")
        for d in (self.bin, self.home, self.cwd):
            os.mkdir(d)

    def stub(self, name, body):
        path = os.path.join(self.bin, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n" + body)
        os.chmod(path, 0o755)

    def data(self, name):
        return os.path.join(self.tmp, name)

    def read(self, name):
        try:
            with open(self.data(name), encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def setup_mac(self, first=RED, first_code=1, second=GREEN, second_code=0,
                  brew_code=0, brew=True, atta=True):
        self.stub("uname", "echo Darwin\n")
        with open(self.data("first.txt"), "w", encoding="utf-8") as f:
            f.write(first)
        with open(self.data("second.txt"), "w", encoding="utf-8") as f:
            f.write(second)
        if atta:
            self.stub("atta-video", (
                f'd="{self.tmp}"\n'
                'printf "%s\\n" "$*" >> "$d/atta.log"\n'
                'n=$(cat "$d/count" 2>/dev/null || echo 0)\n'
                'n=$((n + 1))\n'
                'echo "$n" > "$d/count"\n'
                'if [ "$n" -eq 1 ]; then\n'
                f'  cat "$d/first.txt"; exit {first_code}\n'
                'fi\n'
                f'cat "$d/second.txt"; exit {second_code}\n'
            ))
        if brew:
            self.stub("brew", (
                f'printf "%s\\n" "$*" >> "{self.tmp}/brew.log"\n'
                f"exit {brew_code}\n"
            ))

    def install(self, *args, stdin=""):
        env = {
            "PATH": f"{self.bin}:{SYSTEM_PATH}",
            "HOME": self.home,
            "LANG": "en_US.UTF-8",
            "LC_ALL": "en_US.UTF-8",
        }
        proc = subprocess.run(
            [SCRIPT, *args], input=stdin, capture_output=True, text=True,
            env=env, cwd=self.cwd, timeout=30,
        )
        return proc.returncode, proc.stdout, proc.stderr

    def test_script_shape(self):
        mode = os.stat(SCRIPT).st_mode
        self.assertTrue(mode & stat.S_IXUSR)
        with open(SCRIPT, encoding="utf-8") as f:
            text = f.read()
        self.assertTrue(text.startswith("#!/bin/sh\n"))
        self.assertIn("set -eu", text)
        self.assertNotIn("sudo", text)

    def test_not_macos(self):
        self.setup_mac()
        self.stub("uname", "echo Linux\n")
        code, out, err = self.install(stdin="s\n")
        self.assertEqual(code, 1)
        self.assertEqual(err, "Por ahora solo se soporta macOS\n")
        self.assertEqual(self.read("brew.log"), "")
        self.assertEqual(self.read("atta.log"), "")

    def test_installs_after_confirmation_and_rechecks(self):
        self.setup_mac()
        code, out, err = self.install(stdin="s\n")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.read("brew.log"), "install ffmpeg\n")
        self.assertEqual(self.read("atta.log"), "doctor\ndoctor\n")
        self.assertIn("brew install ffmpeg", out)
        self.assertIn("¿Instalar? [s/N]", out)
        self.assertTrue(out.endswith(GREEN))
        self.assertNotIn("ELEVENLABS", self.read("brew.log"))
        self.assertEqual(os.listdir(self.home), [])

    def test_uppercase_confirmation(self):
        self.setup_mac()
        code, out, err = self.install(stdin="S\n")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.read("brew.log"), "install ffmpeg\n")

    def test_key_not_in_install_list(self):
        self.setup_mac()
        code, out, err = self.install(stdin="n\n")
        self.assertEqual(code, 1)
        section = out[out.index("Se instalará:"):out.index("¿Instalar?")]
        self.assertIn("brew install ffmpeg", section)
        self.assertNotIn("export", section)

    def test_no_confirmation_installs_nothing(self):
        for stdin in ("n\n", "", "\n", "si\n", "N\n"):
            with self.subTest(stdin=stdin):
                for name in ("brew.log", "atta.log", "count"):
                    if os.path.exists(self.data(name)):
                        os.remove(self.data(name))
                self.setup_mac()
                code, out, err = self.install(stdin=stdin)
                self.assertEqual(code, 1)
                self.assertEqual(self.read("brew.log"), "")
                self.assertIn("No se instaló nada", out + err)
                self.assertEqual(self.read("atta.log"), "doctor\n")

    def test_atta_video_not_in_path(self):
        self.setup_mac(atta=False)
        code, out, err = self.install(stdin="s\n")
        self.assertEqual(code, 1)
        self.assertEqual(
            err,
            "No se encontró atta-video en el PATH: instálalo con"
            " «python3 -m pip install -e .» y vuelve a ejecutar install.sh\n",
        )
        self.assertEqual(self.read("brew.log"), "")

    def test_homebrew_missing(self):
        if shutil.which("brew", path=SYSTEM_PATH):
            self.skipTest("brew is installed in the system path")
        self.setup_mac(brew=False)
        code, out, err = self.install(stdin="s\n")
        self.assertEqual(code, 1)
        self.assertIn(
            "Falta Homebrew: instálalo desde https://brew.sh y vuelve a"
            " ejecutar install.sh\n",
            err,
        )
        self.assertEqual(self.read("atta.log"), "doctor\n")

    def test_failed_install_stops(self):
        first = (
            "✗ ffmpeg\n  Instalar: brew install ffmpeg\n"
            "✗ whisper\n  Instalar: brew install whisper-cpp\n"
            "Faltan dependencias obligatorias: 2.\n"
        )
        self.setup_mac(first=first, brew_code=1)
        code, out, err = self.install(stdin="s\n")
        self.assertEqual(code, 1)
        self.assertIn("Falló: brew install ffmpeg\n", err)
        self.assertEqual(self.read("brew.log"), "install ffmpeg\n")
        self.assertEqual(self.read("atta.log"), "doctor\n")

    def test_runs_every_command_in_order(self):
        first = (
            "✗ ffmpeg\n  Instalar: brew install ffmpeg\n"
            "✗ whisper\n  Instalar: brew install whisper-cpp\n"
            "Faltan dependencias obligatorias: 2.\n"
        )
        self.setup_mac(first=first)
        code, out, err = self.install(stdin="s\n")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.read("brew.log"),
                         "install ffmpeg\ninstall whisper-cpp\n")

    def test_voice_is_manual_step(self):
        self.setup_mac(first=VOZ)
        code, out, err = self.install(stdin="s\n")
        self.assertEqual(code, 1)
        self.assertIn("Ajustes del Sistema > Accesibilidad", out)
        self.assertIn("manual", out)
        self.assertNotIn("¿Instalar?", out)
        self.assertEqual(self.read("brew.log"), "")
        # Running it through sh -c would have created this redirect target.
        self.assertEqual(os.listdir(self.cwd), [])
        self.assertEqual(self.read("atta.log"), "doctor\n")

    def test_nothing_to_install_exits_with_doctor_code(self):
        self.setup_mac(first=GREEN, first_code=0)
        code, out, err = self.install(stdin="")
        self.assertEqual(code, 0)
        self.assertNotIn("¿Instalar?", out)
        self.assertEqual(self.read("brew.log"), "")

    def test_still_red_after_install(self):
        self.setup_mac(second=RED, second_code=1)
        code, out, err = self.install(stdin="s\n")
        self.assertEqual(code, 1)
        self.assertTrue(out.endswith(RED))
        self.assertEqual(self.read("atta.log"), "doctor\ndoctor\n")

    def real_doctor(self):
        # atta-video runs the real doctor; every tool it looks for is a stub
        # in self.bin, and the model path is relative to self.cwd.
        self.stub("uname", "echo Darwin\n")
        path = os.path.join(self.bin, "atta-video")
        with open(path, "w", encoding="utf-8") as f:
            f.write(
                f"#!{sys.executable}\n"
                "import sys\n"
                f"sys.path.insert(0, {ROOT!r})\n"
                "from atta_video.cli import main\n"
                "sys.exit(main(sys.argv[1:]))\n"
            )
        os.chmod(path, 0o755)
        self.stub("node", "echo v22.3.0\n")
        self.stub("ffmpeg", "exit 0\n")
        self.stub("hyperframes", "exit 0\n")
        self.stub("say", "echo 'Paulina             es_MX    # Hola'\n")
        whisper = os.path.join(self.bin, "whisper-cli")
        self.stub("brew", (
            f'printf "%s\\n" "$*" >> "{self.tmp}/brew.log"\n'
            f'printf "#!/bin/sh\\n" > "{whisper}"\n'
            f'chmod 755 "{whisper}"\n'
        ))
        self.stub("curl", (
            f'printf "%s\\n" "$*" >> "{self.tmp}/curl.log"\n'
            'while [ "$#" -gt 0 ]; do\n'
            '  if [ "$1" = "-o" ]; then : > "$2"; fi\n'
            '  shift\n'
            'done\n'
        ))

    def test_clean_whisper_install_ends_green(self):
        self.real_doctor()
        code, out, err = self.install(stdin="s\n")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.read("brew.log"), "install whisper-cpp\n")
        self.assertIn("-fL -o modelos/ggml-small.bin.part", self.read("curl.log"))
        modelos = os.path.join(self.cwd, "modelos")
        self.assertEqual(os.listdir(modelos), ["ggml-small.bin"])
        self.assertTrue(out.endswith("✓ whisper\n✓ hyperframes\n✓ voz local\n"
                                     "✗ ELEVENLABS_API_KEY\n"
                                     "  Instalar: export ELEVENLABS_API_KEY="
                                     "<tu clave>\nTodo listo.\n"), out)

    def test_failed_model_download_leaves_no_model(self):
        # curl writes part of the file and fails (as with -f on a 404 or a
        # dropped connection): the model must not appear under its final name.
        self.real_doctor()
        self.stub("whisper-cli", "exit 0\n")
        self.stub("curl", (
            'while [ "$#" -gt 0 ]; do\n'
            '  if [ "$1" = "-o" ]; then echo partial > "$2"; fi\n'
            '  shift\n'
            'done\n'
            'exit 22\n'
        ))
        code, out, err = self.install(stdin="s\n")
        self.assertEqual(code, 1)
        self.assertIn("Falló: mkdir -p modelos && curl -fL", err)
        modelo = os.path.join(self.cwd, "modelos", "ggml-small.bin")
        self.assertFalse(os.path.exists(modelo))
        code, out, err = self.install(stdin="n\n")
        self.assertIn("✗ whisper\n", out)

    def test_npm_missing(self):
        if shutil.which("npm", path=SYSTEM_PATH):
            self.skipTest("npm is installed in the system path")
        first = (
            "✗ hyperframes\n  Instalar: npm install -g hyperframes@0.10.11\n"
            "Faltan dependencias obligatorias: 1.\n"
        )
        self.setup_mac(first=first)
        code, out, err = self.install(stdin="s\n")
        self.assertEqual(code, 1)
        self.assertIn(
            "Falta npm: instala node con «brew install node» y vuelve a"
            " ejecutar install.sh\n",
            err,
        )
        self.assertNotIn("Falló:", err)
        self.assertEqual(self.read("atta.log"), "doctor\n")

    def test_help_outside_macos(self):
        self.setup_mac()
        self.stub("uname", "echo Linux\n")
        for flag in ("-h", "--help"):
            with self.subTest(flag=flag):
                code, out, err = self.install(flag)
                self.assertEqual(code, 0)
                self.assertEqual(err, "")
                self.assertIn("uso: install.sh", out)
                self.assertIn("macOS", out)
                self.assertIn("confirmación", out)
                self.assertNotIn("usage", out.lower())
        self.assertEqual(self.read("atta.log"), "")
        self.assertEqual(self.read("brew.log"), "")

    def test_unknown_argument(self):
        self.setup_mac()
        code, out, err = self.install("--sin-confirmar", stdin="s\n")
        self.assertEqual(code, 2)
        self.assertIn("Argumento no reconocido: --sin-confirmar", err)
        self.assertIn("Usa --help para ver la ayuda.", err)
        self.assertEqual(self.read("atta.log"), "")
        self.assertEqual(self.read("brew.log"), "")


if __name__ == "__main__":
    unittest.main()
