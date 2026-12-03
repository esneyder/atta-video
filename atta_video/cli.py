import argparse
import sys

from atta_video import __version__

GROUPS = {
    "personaje": "Comandos de personaje.",
    "video": "Comandos de video.",
}


def _unknown(word):
    sys.stderr.write(f"Comando desconocido: {word}\n")
    return 2


def _build_parser():
    parser = argparse.ArgumentParser(prog="atta-video")
    parser.add_argument(
        "--version", action="version", version=f"atta-video {__version__}"
    )
    sub = parser.add_subparsers(dest="group", metavar="{personaje,video}")
    group_parsers = {}
    for name, help_text in GROUPS.items():
        group_parsers[name] = sub.add_parser(
            name, help=help_text, description=help_text, prog=f"atta-video {name}"
        )
    return parser, group_parsers


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser, group_parsers = _build_parser()

    # Intercept unknown commands before argparse reports "invalid choice".
    words = [a for a in argv if not a.startswith("-")]
    if words:
        if words[0] not in GROUPS:
            return _unknown(words[0])
        if len(words) > 1:
            return _unknown(words[1])

    args = parser.parse_args(argv)
    if args.group is None:
        parser.print_help()
    else:
        group_parsers[args.group].print_help()
    return 0
