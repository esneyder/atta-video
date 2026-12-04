import argparse
import sys

from atta_video import __version__
from atta_video.personaje import validar_personaje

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
    commands = group_parsers["personaje"].add_subparsers(
        dest="command", metavar="{validar}"
    )
    validar_help = "Valida la carpeta de un personaje e informa lo que falta."
    validar = commands.add_parser(
        "validar",
        help=validar_help,
        description=validar_help,
        prog="atta-video personaje validar",
    )
    validar.add_argument("ruta", help="Carpeta del personaje.")
    return parser, group_parsers


def _validar(ruta):
    result = validar_personaje(ruta)
    if result.errores:
        sys.stderr.write("".join(f"{line}\n" for line in result.errores))
        return 1
    plural = "poses" if result.poses != 1 else "pose"
    sys.stdout.write(
        f"Personaje válido: {result.nombre} ({result.poses} {plural}, 10 bocas)\n"
    )
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser, group_parsers = _build_parser()

    # Intercept unknown commands before argparse reports "invalid choice".
    words = [a for a in argv if not a.startswith("-")]
    if words:
        if words[0] not in GROUPS:
            return _unknown(words[0])
        is_validar = words[0] == "personaje" and words[1:2] == ["validar"]
        if len(words) > 1 and not is_validar:
            return _unknown(words[1])

    args = parser.parse_args(argv)
    if args.group is None:
        parser.print_help()
    elif getattr(args, "command", None) == "validar":
        return _validar(args.ruta)
    else:
        group_parsers[args.group].print_help()
    return 0
