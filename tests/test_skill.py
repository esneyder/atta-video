import os
import re
import unittest

from atta_video.cli import _build_parser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_DIR = os.path.join(ROOT, "skill")
SKILL = os.path.join(SKILL_DIR, "SKILL.md")

FLOW = [
    "personaje estilo",
    "personaje generar",
    "personaje bocas",
    "personaje vectorizar",
    "personaje validar",
    "personaje hoja",
    "video nuevo",
    "video voz",
    "video bocas",
    "video armar",
    "video render",
]
PAID = ["personaje estilo", "personaje generar"]
FORBIDDEN = ["clonai", "clo", "kerni", "documents", "/users", "/home", "~/"]


def read_skill():
    with open(SKILL, encoding="utf-8") as f:
        return f.read()


def subcommands(parser):
    for action in parser._actions:
        choices = getattr(action, "choices", None)
        if isinstance(choices, dict):
            return choices
    return {}


class SkillTest(unittest.TestCase):
    def test_exists_with_frontmatter(self):
        self.assertTrue(os.path.isfile(SKILL))
        lines = read_skill().split("\n")
        self.assertEqual(lines[0], "---")
        self.assertEqual(lines[1], "name: atta-video")
        self.assertTrue(lines[2].startswith("description: "))
        self.assertGreater(len(lines[2]), len("description: ") + 20)
        self.assertEqual(lines[3], "---")

    def test_flow_commands_in_order(self):
        text = read_skill()
        positions = []
        for sub in FLOW:
            command = f"atta-video {sub}"
            self.assertIn(command, text)
            positions.append(text.index(command))
        self.assertEqual(positions, sorted(positions))

    def test_support_commands_and_options(self):
        text = read_skill()
        for fragment in ("atta-video personaje crear", "atta-video personaje listar",
                         "atta-video doctor", "--cantidad", "--ver",
                         "--asignar", "--colores", "--salida", "--personaje"):
            self.assertIn(fragment, text)

    def test_paid_commands_warn_user(self):
        text = read_skill()
        self.assertIn("RECRAFT_API_KEY", text)
        for sub in PAID:
            idx = text.index(f"atta-video {sub}")
            window = text[max(0, idx - 400):idx + 400].lower()
            self.assertIn("créditos", window, sub)
            self.assertIn("avis", window, sub)

    def test_says_commands_only(self):
        text = read_skill().lower()
        self.assertIn("solo comandos", text)
        self.assertIn("código de dibujo", text)

    def test_no_forbidden_strings(self):
        found = 0
        for base, _dirs, files in os.walk(SKILL_DIR):
            for name in files:
                found += 1
                with open(os.path.join(base, name), encoding="utf-8") as f:
                    text = f.read().lower()
                for word in FORBIDDEN:
                    self.assertNotIn(word, text, f"{name}: {word}")
        self.assertGreaterEqual(found, 1)

    def test_commands_exist_in_parser(self):
        _parser, groups = _build_parser()
        text = read_skill()
        for match in re.finditer(r"atta-video (\w+) (\w+)", text):
            group, sub = match.groups()
            if group not in groups:
                continue
            nested = subcommands(groups[group])
            self.assertIn(sub, nested, match.group(0))


if __name__ == "__main__":
    unittest.main()
