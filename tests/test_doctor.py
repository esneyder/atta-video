import contextlib
import io
import os
import subprocess
import unittest
from unittest import mock

from atta_video import doctor as doctor_mod
from atta_video.cli import main
from atta_video.doctor import doctor
from atta_video.video_voz import modelo_predeterminado

ENGLISH_ARGPARSE = (
    "usage:",
    "positional arguments",
    "options:",
    "show this help message",
    "show program's version",
    "the following arguments are required",
    "unrecognized arguments",
    "invalid choice",
    "expected one argument",
)

SAY_OK = (
    "Alex                en_US    # Most people recognize me by my voice.\n"
    "Paulina             es_MX    # Hola, me llamo Paulina.\n"
)
SAY_SIN_VOZ = "Alex                en_US    # Most people recognize me.\n"

TODOS = ("node", "ffmpeg", "whisper-cli", "hyperframes", "say", "rhubarb")
SECRETO = "sk-secreto-123"
CURL = (
    '  Instalar: mkdir -p "$HOME/.cache/atta-video" && curl -fL -o'
    ' "$HOME/.cache/atta-video/ggml-small.bin.part"'
    " https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin"
    ' && mv "$HOME/.cache/atta-video/ggml-small.bin.part"'
    ' "$HOME/.cache/atta-video/ggml-small.bin"'
)


def fake_which(present):
    def which(name):
        return f"/bin/{name}" if name in present else None
    return which


def fake_run(node="v22.3.0\n", say=SAY_OK):
    calls = []

    def run(argv):
        calls.append(list(argv))
        name = os.path.basename(argv[0])
        value = node if name == "node" else say if name == "say" else ""
        if isinstance(value, BaseException):
            raise value
        return value
    run.calls = calls
    return run


def fake_isfile(paths):
    return lambda path: path in paths


def check(present=TODOS, node="v22.3.0\n", say=SAY_OK, env=None,
          files=None):
    if files is None:
        files = (modelo_predeterminado(),)
    env = {"ELEVENLABS_API_KEY": SECRETO} if env is None else env
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = doctor(
            which=fake_which(present),
            run=fake_run(node, say),
            env=env,
            isfile=fake_isfile(files),
        )
    return code, out.getvalue(), err.getvalue()


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class DoctorOutputTest(unittest.TestCase):
    def test_all_present(self):
        code, out, err = check()
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(
            out,
            "✓ node\n✓ ffmpeg\n✓ whisper\n✓ hyperframes\n✓ voz local\n"
            "✓ ELEVENLABS_API_KEY\n✓ rhubarb\nTodo listo.\n",
        )
        self.assertNotIn("Instalar:", out)

    def test_all_missing(self):
        code, out, err = check(present=(), env={}, files=())
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        self.assertEqual(
            out,
            "✗ node\n  Instalar: brew install node\n"
            "✗ ffmpeg\n  Instalar: brew install ffmpeg\n"
            "✗ whisper\n  Instalar: brew install whisper-cpp && "
            + CURL[len("  Instalar: "):] + "\n"
            "✗ hyperframes\n  Instalar: npm install -g hyperframes@0.10.11\n"
            "✗ voz local\n  Instalar: Ajustes del Sistema > Accesibilidad"
            " > Contenido hablado > Voz del sistema\n"
            "✗ ELEVENLABS_API_KEY\n"
            "  Instalar: export ELEVENLABS_API_KEY=<tu clave>\n"
            "✗ rhubarb\n  Instalar: " + doctor_mod.INSTALAR_RHUBARB + "\n"
            "Faltan dependencias obligatorias: 5.\n",
        )

    def test_rhubarb_missing_is_optional(self):
        present = tuple(n for n in TODOS if n != "rhubarb")
        code, out, err = check(present=present)
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn(
            "✗ rhubarb\n  Instalar: " + doctor_mod.INSTALAR_RHUBARB + "\n", out
        )
        self.assertTrue(out.endswith("Todo listo.\n"))
        self.assertIn("https://github.com/DanielSWolf/rhubarb-lip-sync/releases", doctor_mod.INSTALAR_RHUBARB)
        self.assertIn("1.14.0", doctor_mod.INSTALAR_RHUBARB)
        self.assertIn("ATTA_RHUBARB", doctor_mod.INSTALAR_RHUBARB)
        self.assertNotIn("brew", doctor_mod.INSTALAR_RHUBARB)
        self.assertNotIn("\n", doctor_mod.INSTALAR_RHUBARB)

    def test_rhubarb_from_env_counts_as_present(self):
        present = tuple(n for n in TODOS if n != "rhubarb")
        with mock.patch("atta_video.video_bocas.os.access", return_value=True):
            code, out, err = check(
                present=present,
                env={"ELEVENLABS_API_KEY": SECRETO, "ATTA_RHUBARB": "/x/rhubarb"},
                files=(modelo_predeterminado(), "/x/rhubarb"),
            )
        self.assertEqual(code, 0)
        self.assertIn("✓ rhubarb\n", out)

    def test_help_mentions_rhubarb(self):
        for columns in ("40", "80"):
            with mock.patch.dict(os.environ, {"COLUMNS": columns}):
                code, out, err = run_cli(["doctor", "--help"])
            self.assertIn("rhubarb", out)
            # No path or file name may be split across lines.
            self.assertIn("~/.cache/atta-video/ggml-small.bin", out)
            self.assertIn("ATTA_WHISPER_MODEL", out)
            for line in out.splitlines():
                self.assertLessEqual(len(line), int(columns))

    def test_only_key_missing_is_ok(self):
        code, out, err = check(env={})
        self.assertEqual(code, 0)
        self.assertIn("✗ ELEVENLABS_API_KEY\n", out)
        self.assertTrue(out.endswith("Todo listo.\n"))

    def test_empty_key_is_missing(self):
        code, out, err = check(env={"ELEVENLABS_API_KEY": ""})
        self.assertEqual(code, 0)
        self.assertIn("✗ ELEVENLABS_API_KEY\n", out)

    def test_one_mandatory_missing_counts_one(self):
        present = tuple(n for n in TODOS if n != "ffmpeg")
        code, out, err = check(present=present)
        self.assertEqual(code, 1)
        self.assertIn("✗ ffmpeg\n  Instalar: brew install ffmpeg\n", out)
        self.assertTrue(out.endswith("Faltan dependencias obligatorias: 1.\n"))

    def test_install_commands_reuse_video_voz(self):
        from atta_video.video_voz import INSTALAR
        self.assertEqual(doctor_mod.INSTALAR_FFMPEG, INSTALAR["ffmpeg"])
        self.assertEqual(doctor_mod.INSTALAR_WHISPER, INSTALAR["whisper-cli"])
        self.assertEqual(doctor_mod.INSTALAR_HYPERFRAMES,
                         "npm install -g hyperframes@0.10.11")
        self.assertEqual(doctor_mod.INSTALAR_NODE, "brew install node")


class NodeTest(unittest.TestCase):
    def test_node_20_is_missing(self):
        code, out, err = check(node="v20.11.0\n")
        self.assertEqual(code, 1)
        self.assertIn("✗ node\n  Instalar: brew install node\n", out)

    def test_node_22_and_newer_ok(self):
        for version in ("v22.0.0\n", "v23.1.0", "v100.0.0\n"):
            with self.subTest(version=version):
                code, out, err = check(node=version)
                self.assertEqual(code, 0)
                self.assertIn("✓ node\n", out)

    def test_node_version_unreadable(self):
        for value in ("", "basura\n", "v\n", "22.3.0\n", "��",
                      None, subprocess.TimeoutExpired(["node"], 10),
                      OSError("boom"), UnicodeDecodeError("utf-8", b"\xff", 0,
                                                          1, "bad")):
            with self.subTest(value=value):
                code, out, err = check(node=value)
                self.assertEqual(code, 1)
                self.assertIn("✗ node\n", out)
                self.assertEqual(err, "")

    def test_node_not_in_path_not_run(self):
        run = fake_run()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor(which=fake_which(("say",)), run=run, env={},
                   isfile=fake_isfile(()))
        self.assertNotIn("node", [os.path.basename(c[0]) for c in run.calls])


class WhisperTest(unittest.TestCase):
    def test_only_model_missing(self):
        code, out, err = check(files=())
        self.assertEqual(code, 1)
        self.assertIn("✗ whisper\n" + CURL + "\n", out)

    def test_binary_missing_shows_brew(self):
        present = tuple(n for n in TODOS if n != "whisper-cli")
        code, out, err = check(present=present, files=(modelo_predeterminado(),))
        self.assertIn("✗ whisper\n  Instalar: brew install whisper-cpp\n", out)

    def test_binary_and_model_missing_one_command_for_both(self):
        present = tuple(n for n in TODOS if n != "whisper-cli")
        code, out, err = check(present=present, files=())
        self.assertEqual(code, 1)
        self.assertIn(
            "✗ whisper\n  Instalar: brew install whisper-cpp && "
            + CURL[len("  Instalar: "):] + "\n",
            out,
        )
        self.assertEqual(out.count("  Instalar:"), 1)

    def test_env_model_is_checked(self):
        env = {"ATTA_WHISPER_MODEL": "/otro/modelo.bin"}
        code, out, err = check(env=env, files=("/otro/modelo.bin",))
        self.assertIn("✓ whisper\n", out)
        code, out, err = check(env=env, files=(modelo_predeterminado(),))
        self.assertIn("✗ whisper\n", out)

    def test_default_model_is_fixed_path_not_cwd(self):
        fijo = os.path.join(os.path.expanduser("~"), ".cache", "atta-video",
                            "ggml-small.bin")
        code, out, err = check(files=(fijo,))
        self.assertIn("✓ whisper\n", out)
        code, out, err = check(files=(os.path.join("modelos", "ggml-small.bin"),))
        self.assertEqual(code, 1)
        self.assertIn("✗ whisper\n" + CURL + "\n", out)

    def test_env_model_wins_over_fixed_path(self):
        env = {"ATTA_WHISPER_MODEL": "/otro/modelo.bin"}
        code, out, err = check(env=env, files=(modelo_predeterminado(),))
        self.assertIn("✗ whisper\n" + CURL + "\n", out)

    def test_empty_env_model_uses_default(self):
        env = {"ATTA_WHISPER_MODEL": ""}
        code, out, err = check(env=env, files=(modelo_predeterminado(),))
        self.assertIn("✓ whisper\n", out)

    def test_model_path_with_nul_no_traceback(self):
        env = {"ATTA_WHISPER_MODEL": "a\x00b"}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = doctor(which=fake_which(TODOS), run=fake_run(), env=env,
                          isfile=os.path.isfile)
        self.assertEqual(code, 1)
        self.assertIn("✗ whisper\n", out.getvalue())

    def test_isfile_error_is_missing(self):
        def boom(path):
            raise ValueError("embedded null byte")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = doctor(which=fake_which(TODOS), run=fake_run(), env={},
                          isfile=boom)
        self.assertEqual(code, 1)
        self.assertIn("✗ whisper\n", out.getvalue())


class VozLocalTest(unittest.TestCase):
    MANUAL = ("✗ voz local\n  Instalar: Ajustes del Sistema > Accesibilidad"
              " > Contenido hablado > Voz del sistema\n")

    def test_monica_ok(self):
        say = "Mónica              es_ES    # Hola, me llamo Mónica.\n"
        code, out, err = check(say=say)
        self.assertIn("✓ voz local\n", out)
        # Decomposed accent (NFD) also counts.
        say = "Mónica              es_ES    # Hola.\n"
        code, out, err = check(say=say)
        self.assertIn("✓ voz local\n", out)

    def test_no_spanish_voice(self):
        code, out, err = check(say=SAY_SIN_VOZ)
        self.assertEqual(code, 1)
        self.assertIn(self.MANUAL, out)

    def test_say_missing(self):
        present = tuple(n for n in TODOS if n != "say")
        code, out, err = check(present=present)
        self.assertEqual(code, 1)
        self.assertIn(self.MANUAL, out)

    def test_say_timeout_or_error(self):
        for value in (subprocess.TimeoutExpired(["say"], 30), OSError("x"),
                      None, "��\n"):
            with self.subTest(value=value):
                code, out, err = check(say=value)
                self.assertEqual(code, 1)
                self.assertIn(self.MANUAL, out)
                self.assertEqual(err, "")


class DefaultRunnerTest(unittest.TestCase):
    def test_timeout_returns_none(self):
        with mock.patch.object(
            doctor_mod.subprocess, "run",
            side_effect=subprocess.TimeoutExpired(["x"], 1),
        ):
            self.assertIsNone(doctor_mod._run(["x"]))

    def test_oserror_returns_none(self):
        with mock.patch.object(doctor_mod.subprocess, "run",
                               side_effect=OSError("no")):
            self.assertIsNone(doctor_mod._run(["x"]))

    def test_uses_timeout_and_replace(self):
        with mock.patch.object(doctor_mod.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess(["x"], 0, "v22\n", "")
            self.assertEqual(doctor_mod._run(["x"]), "v22\n")
        kwargs = run.call_args.kwargs
        self.assertGreater(kwargs["timeout"], 0)
        self.assertEqual(kwargs["errors"], "replace")


class SecretTest(unittest.TestCase):
    def test_key_never_printed(self):
        for present, files in ((TODOS, (modelo_predeterminado(),)), ((), ())):
            with self.subTest(present=present):
                code, out, err = check(present=present, files=files,
                                       env={"ELEVENLABS_API_KEY": SECRETO})
                self.assertNotIn(SECRETO, out)
                self.assertNotIn(SECRETO, err)

    def test_odd_keys_no_traceback(self):
        for value in ("   ", "a\x00b", "�"):
            with self.subTest(value=value):
                code, out, err = check(env={"ELEVENLABS_API_KEY": value})
                self.assertEqual(code, 0)
                self.assertEqual(err, "")
                self.assertIn("✓ ELEVENLABS_API_KEY\n", out)
                if value.strip():
                    self.assertNotIn(value, out)

    def test_key_not_printed_through_cli(self):
        with mock.patch.dict(os.environ, {"ELEVENLABS_API_KEY": SECRETO}):
            code, out, err = run_cli(["doctor"])
        self.assertIn(code, (0, 1))
        self.assertNotIn(SECRETO, out)
        self.assertNotIn(SECRETO, err)


class DoctorCliTest(unittest.TestCase):
    def assert_spanish(self, text):
        for phrase in ENGLISH_ARGPARSE:
            self.assertNotIn(phrase, text)

    def test_doctor_is_known_command(self):
        with mock.patch("atta_video.cli.doctor", return_value=0) as fake:
            code, out, err = run_cli(["doctor"])
        self.assertEqual(code, 0)
        self.assertNotIn("Comando desconocido", err)
        fake.assert_called_once_with()

    def test_doctor_returns_doctor_code(self):
        with mock.patch("atta_video.cli.doctor", return_value=1):
            code, out, err = run_cli(["doctor"])
        self.assertEqual(code, 1)

    def test_real_doctor_runs(self):
        # Real wiring and which, but no external program is executed.
        done = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        with mock.patch("atta_video.doctor.subprocess.run",
                        return_value=done) as fake_run:
            code, out, err = run_cli(["doctor"])
        for call in fake_run.call_args_list:
            self.assertIn("timeout", call.kwargs)
        self.assertIn(code, (0, 1))
        self.assertEqual(err, "")
        self.assertEqual(len(out.splitlines()[0].split(" ", 1)), 2)
        self.assertRegex(out, r"(Todo listo\.|Faltan dependencias"
                              r" obligatorias: \d\.)\n$")

    def test_extra_arguments_rejected(self):
        for argv in (["doctor", "extra"], ["doctor", "--opcion-inexistente"],
                     ["doctor", "--opcion-inexistente", "valor"]):
            with self.subTest(argv=argv):
                with mock.patch("atta_video.cli.doctor") as fake:
                    code, out, err = run_cli(argv)
                fake.assert_not_called()
                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                self.assertIn("argumentos no reconocidos", err)
                self.assertIn("Usa --help para ver la ayuda.", err)
                self.assertNotIn("Traceback", err)
                self.assert_spanish(err)

    def test_main_help_lists_doctor(self):
        code, out, err = run_cli(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("doctor", out)
        self.assertIn("Comprueba", out)

    def test_doctor_help_spanish_40_80(self):
        for columns in ("40", "80"):
            for argv in (["doctor", "--help"], ["doctor", "-h"], ["--help"]):
                with self.subTest(argv=argv, columns=columns):
                    with mock.patch.dict(os.environ, {"COLUMNS": columns}):
                        code, out, err = run_cli(argv)
                    self.assertEqual(code, 0)
                    self.assertEqual(err, "")
                    self.assertIn("uso:", out)
                    self.assert_spanish(out)
                    if argv[0] == "doctor":
                        self.assertIn("atta-video doctor", out)
                        self.assertIn("ELEVENLABS_API_KEY", out)
                    for line in out.splitlines():
                        self.assertLessEqual(len(line), int(columns))

    def test_doctor_help_names_model_path(self):
        with mock.patch.dict(os.environ, {"COLUMNS": "200"}):
            code, out, err = run_cli(["doctor", "--help"])
        self.assertEqual(code, 0)
        self.assertIn("~/.cache/atta-video/ggml-small.bin", out)
        self.assertNotIn("modelos/", out)

    def test_readme_names_model_path(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(raiz, "README.md"), encoding="utf-8") as f:
            texto = f.read()
        self.assertIn("~/.cache/atta-video/ggml-small.bin", texto)
        self.assertNotIn("modelos/", texto)

    def test_other_commands_still_unknown(self):
        code, out, err = run_cli(["doctores"])
        self.assertEqual(code, 2)
        self.assertEqual(err, "Comando desconocido: doctores\n")


if __name__ == "__main__":
    unittest.main()
