import argparse
import os
import sys

from atta_video import __version__
from atta_video.bocas import BocasError, asignar_bocas, recortar_bocas, ver_hoja
from atta_video.doctor import AYUDA as DOCTOR_AYUDA
from atta_video.doctor import doctor
from atta_video.ejemplo import (
    YaExiste,
    crear_personaje,
    listar_personajes,
    nombre_valido,
)
from atta_video.estilo import EstiloError, crear_estilo, mostrar_id
from atta_video.generar import GenerarError, generar_parte, mensaje_exito
from atta_video.hoja import generar_hoja
from atta_video.personaje import (
    DesdeSvgError,
    EspejoError,
    crear_desde_svg,
    espejar_pose,
    validar_personaje,
)
from atta_video.variante import VarianteError, crear_variante
from atta_video.vectorizar import vectorizar
from atta_video.video_nuevo import EJEMPLO as VIDEO_EJEMPLO
from atta_video.video_nuevo import _corto, _mostrar, video_nuevo
from atta_video.video_armar import video_armar
from atta_video.video_bocas import video_bocas
from atta_video.video_render import video_render
from atta_video.video_voz import video_voz

GROUPS = {
    "personaje": "Comandos de personaje.",
    "video": "Comandos de video.",
}

# Top-level command without subcommands; extra words reach argparse, which
# rejects them in Spanish.
DOCTOR = "doctor"


def _unknown(word):
    sys.stderr.write(f"Comando desconocido: {word}\n")
    return 2


HELP_HINT = "Usa --help para ver la ayuda."
REQUIRED = "the following arguments are required: "
UNRECOGNIZED = "unrecognized arguments: "


class _SpanishFormatter(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        if prefix is None:
            prefix = "uso: "
        return super().add_usage(usage, actions, groups, prefix)


class _SpanishParser(argparse.ArgumentParser):
    """ArgumentParser whose help and usage errors are in Spanish."""

    def __init__(self, *args, **kwargs):
        add_help = kwargs.pop("add_help", True)
        kwargs.setdefault("formatter_class", _SpanishFormatter)
        super().__init__(*args, add_help=False, **kwargs)
        self._positionals.title = "argumentos"
        self._optionals.title = "opciones"
        if add_help:
            self.add_argument(
                "-h", "--help", action="help", help="Muestra esta ayuda y sale."
            )

    def parse_known_args(self, args=None, namespace=None):
        # Kept so a usage error can name an unknown option instead of
        # blaming the value argparse took for a positional.
        self._vistos = list(sys.argv[1:] if args is None else args)
        return super().parse_known_args(args, namespace)

    def _opcion_desconocida(self):
        conocidas = set(self._option_string_actions)
        for palabra in getattr(self, "_vistos", []):
            if palabra == "--":
                break
            nombre = palabra.split("=", 1)[0]
            # argparse takes "-1" as a positional when no option looks like
            # a negative number: it is not an unknown option then.
            numero = self._negative_number_matcher.match(palabra) \
                and not self._has_negative_number_optionals
            if palabra.startswith("-") and len(palabra) > 1 \
                    and nombre not in conocidas and not numero:
                return _mostrar(nombre)
        return None

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: {self._translate(message)}\n")

    def error_uso(self, texto):
        """Usage error with an already translated message."""
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: {texto}\n")

    def _translate(self, message):
        if self.prog.endswith("personaje vectorizar"):
            translated = self._translate_vectorizar(message)
            if translated:
                return translated
        if message == REQUIRED + "ruta":
            return (
                "falta la ruta de la carpeta del personaje."
                f" Escribe: {self.prog} <ruta>"
            )
        if message == "argument --pose: expected one argument":
            return (
                "falta el valor de --pose NOMBRE."
                f" Escribe: {self.prog} <ruta> --pose NOMBRE"
            )
        if self.prog.endswith("personaje bocas"):
            if message.startswith(REQUIRED):
                missing = message[len(REQUIRED):].split(", ")
                usage = f" Escribe: {self.prog} <personaje> <hoja.svg>"
                if missing == ["hoja"]:
                    return "falta la hoja SVG." + usage
                return "faltan la carpeta del personaje y la hoja." + usage
            if message == "argument --color-linea: expected one argument":
                return (
                    "falta el valor de --color-linea COLOR."
                    f" Escribe: {self.prog} <personaje> <hoja.svg>"
                    " --color-linea #1a1918"
                )
            if message == "argument --ver: expected one argument":
                return (
                    "falta el valor de --ver HOJA."
                    f" Escribe: {self.prog} <personaje> --ver <hoja.svg>"
                )
            if message == "argument --asignar: expected one argument":
                return (
                    "falta el valor de --asignar LISTA."
                    f" Escribe: {self.prog} <personaje>"
                    " --asignar A=bocas-1:3,..."
                )
        if self.prog.endswith("personaje variante") and message.startswith(REQUIRED):
            faltan = message[len(REQUIRED):].split(", ")
            if any(not f.startswith("--") for f in faltan):
                return (
                    "faltan la carpeta del personaje, la pose base y el nombre"
                    f" nuevo. Escribe: {self.prog} <personaje> <pose-base>"
                    " <nombre-nuevo> --zona \"x,y x,y x,y\" --pivote x,y"
                    " --grados N"
                )
        if self.prog.endswith("personaje generar"):
            translated = self._translate_generar(message)
            if translated:
                return translated
        if self.prog.endswith("personaje espejo") and message.startswith(REQUIRED):
            return (
                "faltan datos de la pose."
                " Escribe: atta-video personaje espejo <personaje>"
                " <pose-origen> <pose-nueva>"
            )
        if self.prog.endswith("personaje estilo") and message == REQUIRED + "personaje":
            return (
                "falta la carpeta del personaje."
                f" Escribe: {self.prog} <personaje> <imagen>..."
            )
        if message == REQUIRED + "--personaje":
            return f"falta --personaje NOMBRE. Escribe: {VIDEO_EJEMPLO}"
        if message == "argument --personaje: expected one argument":
            return f"falta el valor de --personaje NOMBRE. Escribe: {VIDEO_EJEMPLO}"
        if message == REQUIRED + "nombre" and self.prog.endswith("video nuevo"):
            return f"falta el nombre del video. Escribe: {VIDEO_EJEMPLO}"
        if message == REQUIRED + "carpeta":
            return (
                "falta la carpeta del video."
                f" Escribe: {self.prog} videos/<nombre>"
            )
        if message == REQUIRED + "nombre":
            return (
                "falta el nombre del personaje."
                f" Escribe: {self.prog} <nombre>"
            )
        if message.startswith(REQUIRED):
            rest = message[len(REQUIRED):]
            return f"faltan argumentos obligatorios: {rest}. {HELP_HINT}"
        if message.startswith(UNRECOGNIZED):
            rest = message[len(UNRECOGNIZED):]
            return f"argumentos no reconocidos: {rest}. {HELP_HINT}"
        return f"argumentos no válidos. {HELP_HINT}"

    def _translate_generar(self, message):
        ejemplo = "Escribe: atta-video personaje generar bocas <personaje>"
        opcion = self._opcion_desconocida()
        if opcion is not None:
            return f"opción no reconocida: {opcion}. {ejemplo}"
        if message.startswith(REQUIRED):
            first = message[len(REQUIRED):].split(", ")[0]
            if first == "tipo":
                return f"falta bocas o manos. {ejemplo}"
            if first == "personaje":
                return f"falta la carpeta del personaje. {ejemplo}"
        ejemplo_cantidad = f"{ejemplo} --cantidad 3"
        if message == "argument --cantidad: expected one argument":
            return f"falta el valor de --cantidad N. {ejemplo_cantidad}"
        invalido = "argument --cantidad: invalid int value: "
        if message.startswith(invalido):
            valor = _mostrar(message[len(invalido):])
            return (
                f"--cantidad debe ser un número entero, no {valor}."
                f" {ejemplo_cantidad}"
            )
        invalida = "argument tipo: invalid choice: "
        if message.startswith(invalida):
            valor = message[len(invalida):].split(" (choose from", 1)[0]
            return (
                f"tipo de hoja no válido: {valor.strip(chr(39))};"
                f" usa bocas o manos. {ejemplo}"
            )
        return None

    def _translate_vectorizar(self, message):
        ejemplo = (
            "atta-video personaje vectorizar <dibujo>"
            ' --colores "#1a1918,#ff6b4a" --salida <archivo.svg>'
        )
        if message.startswith(REQUIRED):
            first = message[len(REQUIRED):].split(", ")[0]
            if first == "dibujo":
                return f"falta el dibujo. Escribe: {ejemplo}"
            if first == "--colores":
                return f'falta --colores "#rrggbb,#rrggbb". Escribe: {ejemplo}'
            if first == "--salida":
                return f"falta --salida <archivo.svg>. Escribe: {ejemplo}"
        for opcion, forma in (
            ("--colores", '--colores "#rrggbb,#rrggbb"'),
            ("--salida", "--salida <archivo.svg>"),
            ("--relleno", '--relleno "#rrggbb"'),
        ):
            if message == f"argument {opcion}: expected one argument":
                return f"falta el valor de {forma}. Escribe: {ejemplo}"
        return None


def _build_parser():
    parser = _SpanishParser(prog="atta-video")
    parser.add_argument(
        "--version",
        action="version",
        version=f"atta-video {__version__}",
        help="Muestra la versión y sale.",
    )
    sub = parser.add_subparsers(
        dest="group", metavar="{personaje,video,doctor}"
    )
    group_parsers = {}
    for name, help_text in GROUPS.items():
        group_parsers[name] = sub.add_parser(
            name, help=help_text, description=help_text, prog=f"atta-video {name}"
        )
    sub.add_parser(
        DOCTOR,
        help="Comprueba las dependencias e indica cómo instalar las que faltan.",
        description=DOCTOR_AYUDA,
        prog=f"atta-video {DOCTOR}",
    )
    commands = group_parsers["personaje"].add_subparsers(
        dest="command",
        # The commands are listed one per line below; a {a,b,...} list here
        # would print as one line wider than 80 columns.
        metavar="<comando>",
    )
    crear_help = "Crea un personaje de ejemplo ya válido en personajes/<nombre>."
    crear = commands.add_parser(
        "crear",
        help=crear_help,
        description=crear_help,
        prog="atta-video personaje crear",
    )
    crear.add_argument("nombre", help="Nombre del personaje.")
    listar_help = "Lista los personajes de personajes/ con sus poses y estado."
    commands.add_parser(
        "listar",
        help=listar_help,
        description=listar_help,
        prog="atta-video personaje listar",
    )
    desde_svg_help = (
        "Crea un personaje a partir de un SVG con boca: quita la boca del"
        " dibujo y la usa para las 11 bocas."
    )
    desde_svg = commands.add_parser(
        "desde-svg",
        help=desde_svg_help,
        description=(
            desde_svg_help
            + " --boca X,Y,ANCHO,ALTO es el rectángulo de la boca en las"
            " unidades del SVG (las mismas que su viewBox, origen incluido):"
            " se quitan las piezas que quedan completamente dentro. Las 10"
            " bocas se derivan de la boca original, así que coinciden con el"
            " estilo del dibujo. El dibujo se centra en un lienzo transparente"
            " de 1080×1920. Los ojos se agregan después: el punto ojos queda"
            " en el centro del lienzo como marcador y ojos_cerrados.svg queda"
            " vacío. Crea personajes/<nombre>."
        ),
        prog="atta-video personaje desde-svg",
    )
    desde_svg.add_argument("dibujo", help="Dibujo SVG con la boca.")
    desde_svg.add_argument(
        "--boca",
        required=True,
        metavar="X,Y,ANCHO,ALTO",
        help="Rectángulo de la boca, en las unidades del SVG.",
    )
    desde_svg.add_argument(
        "--nombre",
        required=True,
        metavar="NOMBRE",
        help="Nombre del personaje nuevo.",
    )
    validar_help = "Valida la carpeta de un personaje e informa lo que falta."
    validar = commands.add_parser(
        "validar",
        help=validar_help,
        description=validar_help,
        prog="atta-video personaje validar",
    )
    validar.add_argument("ruta", help="Carpeta del personaje.")
    hoja_help = (
        "Genera hoja.html: una cuadrícula con una fila por pose y una"
        " columna por boca."
    )
    hoja = commands.add_parser(
        "hoja",
        help=hoja_help,
        description=hoja_help,
        prog="atta-video personaje hoja",
    )
    hoja.add_argument("ruta", help="Carpeta del personaje.")
    hoja.add_argument(
        "--pose",
        metavar="NOMBRE",
        help="Incluye solo la pose con ese nombre exacto.",
    )
    hoja.add_argument(
        "--marcas",
        action="store_true",
        help=(
            "Dibuja una cruz en el punto de la boca y otra en el de los"
            " ojos de cada celda."
        ),
    )
    espejo_help = (
        "Crea una pose nueva como espejo horizontal de otra, con boca, ojos y"
        " caja recalculados."
    )
    espejo = commands.add_parser(
        "espejo",
        help=espejo_help,
        description=espejo_help,
        prog="atta-video personaje espejo",
    )
    espejo.add_argument("personaje", help="Carpeta del personaje.")
    espejo.add_argument("origen", help="Nombre de la pose que se invierte.")
    espejo.add_argument("nueva", help="Nombre de la pose nueva.")


    variante_help = (
        "Crea una pose nueva a partir de otra girando una zona poligonal"
        " alrededor de un pivote."
    )
    variante = commands.add_parser(
        "variante",
        help=variante_help,
        description=(
            variante_help + " Escribe poses/<nombre-nuevo>.svg, con el"
            " contorno de la zona girada dibujado como marca, y la agrega a"
            " personaje.json con los mismos campos que la pose base."
        ),
        prog="atta-video personaje variante",
    )
    variante.add_argument("personaje", help="Carpeta del personaje.")
    variante.add_argument(
        "pose_base", metavar="pose-base", help="Pose de la que se parte."
    )
    variante.add_argument(
        "nombre_nuevo", metavar="nombre-nuevo", help="Nombre de la pose nueva."
    )
    variante.add_argument(
        "--zona",
        required=True,
        metavar="PUNTOS",
        help='Polígono "x,y x,y x,y ..." (de 3 a 100 puntos) que se gira.',
    )
    variante.add_argument(
        "--pivote",
        required=True,
        metavar="X,Y",
        help="Punto alrededor del que se gira la zona.",
    )
    variante.add_argument(
        "--grados",
        required=True,
        metavar="N",
        help=(
            "Giro de -90 a 90; negativo gira en sentido antihorario."
            " Ejemplo: --grados -10 o --grados=-10."
        ),
    )
    vectorizar_help = (
        "Traza un dibujo PNG o JPG con potrace en un SVG con una capa por color."
    )
    vec = commands.add_parser(
        "vectorizar",
        help=vectorizar_help,
        description=vectorizar_help,
        prog="atta-video personaje vectorizar",
    )
    vec.add_argument("dibujo", help="Dibujo PNG o JPG que se traza.")
    vec.add_argument(
        "--colores",
        required=True,
        metavar="HEX,HEX",
        help="Colores de la marca en #rrggbb separados por comas;"
        " una capa por color.",
    )
    vec.add_argument(
        "--salida",
        required=True,
        metavar="SVG",
        help="Archivo .svg que se escribe.",
    )
    vec.add_argument(
        "--relleno",
        metavar="HEX",
        help="Color #rrggbb del interior cerrado por el contorno;"
        " sin él queda transparente.",
    )
    recorte_help = "Recorta una hoja SVG de 10 bocas."
    recorte = commands.add_parser(
        "bocas",
        help=recorte_help,
        description=(
            "Recorta una hoja SVG con 10 bocas en 2 filas de 5, las normaliza"
            " (mismo lienzo, centradas, borde superior a la misma altura) y"
            " actualiza bocas en personaje.json. Orden de lectura: fila 1 A E"
            " I O U; fila 2 mbp FV L S r. Escribe bocas/A.svg ... bocas/r.svg"
            " dentro de la carpeta del personaje. Con --ver HOJA numera las"
            " figuras de una hoja en un HTML de revisión. Con --asignar"
            " NOMBRE=hoja:figura,... elige cada boca entre las hojas de"
            " generado/."
        ),
        prog="atta-video personaje bocas",
    )
    recorte.add_argument("personaje", help="Carpeta del personaje.")
    recorte.add_argument(
        "hoja", nargs="?", help="Ruta de la hoja SVG con las 10 bocas."
    )
    recorte.add_argument(
        "--ver",
        metavar="HOJA",
        help="Escribe HOJA.ver.html junto a la hoja SVG, con cada figura"
        " numerada desde 1; no cambia el personaje.",
    )
    recorte.add_argument(
        "--asignar",
        metavar="LISTA",
        help="Elige las 10 bocas entre varias hojas de generado/, una"
        " hoja y figura por boca.",
    )
    recorte.add_argument(
        "--color-linea",
        metavar="COLOR",
        help="Pinta todos los trazos con este color: #RGB o #RRGGBB.",
    )
    recorte.set_defaults(_parser=recorte)
    estilo = commands.add_parser(
        "estilo",
        help="Crea un estilo de Recraft con imágenes de referencia.",
        description=(
            "Crea un estilo de Recraft con 1 a 5 imágenes de referencia"
            " (PNG o JPG, máximo 5 MB cada una) y guarda su id en"
            " personaje.json como estilo_recraft. Cuesta créditos de Recraft"
            " y necesita RECRAFT_API_KEY en el entorno. Si el personaje ya"
            " tiene estilo_recraft, se detiene sin llamar a Recraft salvo"
            " con --reemplazar."
        ),
        prog="atta-video personaje estilo",
    )
    estilo.add_argument("personaje", help="Carpeta del personaje.")
    estilo.add_argument(
        "imagenes",
        nargs="*",
        metavar="imagen",
        help="De 1 a 5 imágenes de referencia: .png, .jpg o .jpeg.",
    )
    estilo.add_argument(
        "--reemplazar",
        action="store_true",
        help=(
            "Crea un estilo nuevo aunque personaje.json ya tenga"
            " estilo_recraft y lo reemplaza."
        ),
    )
    generar = commands.add_parser(
        "generar",
        help="Genera con Recraft una hoja SVG de bocas o de manos.",
        description=(
            "Genera con Recraft una hoja SVG de bocas (10 bocas en 2 filas"
            " de 5: "
            # No-break spaces keep the layout together when the help wraps;
            # argparse only collapses ASCII whitespace.
            + "A E I O U / mbp FV L S r".replace(" ", " ")
            + ") o de manos, con el estilo"
            " guardado en estilo_recraft de personaje.json, y la guarda en"
            " generado/ dentro de la carpeta del personaje sin sobrescribir"
            " hojas anteriores. Cuesta créditos de Recraft y necesita"
            " RECRAFT_API_KEY en el entorno."
        ),
        prog="atta-video personaje generar",
    )
    generar.add_argument(
        "tipo",
        choices=("bocas", "manos"),
        help="Hoja que se genera: bocas o manos.",
    )
    generar.add_argument("personaje", help="Carpeta del personaje.")
    generar.add_argument(
        "--cantidad",
        type=int,
        default=1,
        metavar="N",
        help=(
            "Cantidad de hojas de bocas que se generan, de 1 a 5 (por"
            " defecto 1). Cada hoja cuesta créditos de Recraft."
        ),
    )
    video_cmds = group_parsers["video"].add_subparsers(
        dest="command", metavar="{nuevo,voz,bocas,armar,render}"
    )
    nuevo_help = "Crea videos/<nombre> con un guion de ejemplo de 3 escenas."
    nuevo = video_cmds.add_parser(
        "nuevo",
        help=nuevo_help,
        description=nuevo_help,
        prog="atta-video video nuevo",
    )
    nuevo.add_argument(
        "nombre",
        help="Nombre del video: de 1 a 64 caracteres a-z, 0-9, - y _;"
        " empieza por letra o número.",
    )
    nuevo.add_argument(
        "--personaje",
        required=True,
        metavar="NOMBRE",
        help="Nombre de la carpeta del personaje en personajes/"
        " (distingue mayúsculas).",
    )
    voz_help = "Genera la voz y los tiempos por palabra de cada escena."
    voz = video_cmds.add_parser(
        "voz",
        help=voz_help,
        description=voz_help,
        prog="atta-video video voz",
    )
    voz.add_argument(
        "carpeta", help="Carpeta del video, por ejemplo videos/demo."
    )
    voz.add_argument(
        "--escena",
        type=int,
        action="append",
        metavar="N",
        dest="escena",
        default=None,
        help="Genera solo la escena N (se puede repetir); cada escena"
        " cuesta voz. Las demás no se tocan.",
    )
    bocas_help = "Genera la línea de tiempo de bocas de cada escena."
    bocas = video_cmds.add_parser(
        "bocas",
        help=bocas_help,
        description=bocas_help,
        prog="atta-video video bocas",
    )
    bocas.add_argument(
        "carpeta", help="Carpeta del video, por ejemplo videos/demo."
    )
    armar_help = (
        "Arma index.html con el personaje, los subtítulos y la música. El"
        ' campo "formato" de config.json elige vertical (por defecto),'
        " horizontal o cuadrado."
    )
    armar = video_cmds.add_parser(
        "armar",
        help=armar_help,
        description=armar_help,
        prog="atta-video video armar",
    )
    armar.add_argument(
        "carpeta", help="Carpeta del video, por ejemplo videos/demo."
    )
    render_help = (
        "Exporta el mp4 con audio normalizado según el campo \"formato\" de"
        " config.json: out/<nombre>.mp4 en 1080×1920 (vertical, por defecto),"
        " out/<nombre>-horizontal.mp4 en 1920×1080 u"
        " out/<nombre>-cuadrado.mp4 en 1080×1080."
    )
    render = video_cmds.add_parser(
        "render",
        help=render_help,
        description=render_help,
        prog="atta-video video render",
    )
    render.add_argument(
        "carpeta", help="Carpeta del video, por ejemplo videos/demo."
    )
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


def _bocas(args):
    parser = args._parser
    formas = [v is not None for v in (args.hoja, args.ver, args.asignar)]
    if sum(formas) > 1:
        parser.error_uso("usa solo una forma: <hoja>, --ver o --asignar")
    if not any(formas):
        parser.error_uso(
            f"falta la hoja SVG. Escribe: {parser.prog} <personaje> <hoja.svg>"
        )
    if args.ver is not None and args.color_linea is not None:
        parser.error_uso(
            "--color-linea solo aplica a --asignar o a la hoja completa"
        )
    personaje, color_linea = args.personaje, args.color_linea
    try:
        if args.ver is not None:
            ruta, n = ver_hoja(args.ver)
            palabra = "figura numerada" if n == 1 else "figuras numeradas"
            sys.stdout.write(f"{n} {palabra} en {ruta}\n")
            return 0
        if args.asignar is not None:
            asignar_bocas(personaje, args.asignar, color_linea)
        else:
            recortar_bocas(personaje, args.hoja, color_linea)
    except BocasError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    carpeta = personaje.rstrip("/") or personaje
    sys.stdout.write(f"10 bocas guardadas en {carpeta}/bocas\n")
    return 0


def _espejo(personaje, origen, nueva):
    try:
        espejar_pose(personaje, origen, nueva)
    except EspejoError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    sys.stdout.write(f"Pose {nueva} creada como espejo de {origen}\n")
    return 0


def _estilo(personaje, imagenes, reemplazar):
    try:
        ident, anterior = crear_estilo(personaje, imagenes, reemplazar)
    except EstiloError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    aviso = "" if anterior is None else f" (reemplaza a {mostrar_id(anterior)})"
    sys.stdout.write(f"Estilo de Recraft creado: {ident}{aviso}\n")
    return 0


def _generar(tipo, personaje, cantidad=1):
    if tipo == "manos" and cantidad != 1:
        sys.stderr.write(
            "--cantidad solo aplica a bocas: omítelo o usa bocas\n"
        )
        return 1
    if not 1 <= cantidad <= 5:
        sys.stderr.write("--cantidad debe estar entre 1 y 5\n")
        return 1
    # Each sheet is published before the next is requested, so a failure
    # keeps the sheets already generated.
    for _ in range(cantidad):
        try:
            ruta = generar_parte(tipo, personaje)
        except GenerarError as exc:
            sys.stderr.write(f"{exc}\n")
            return 1
        sys.stdout.write(mensaje_exito(personaje, ruta) + "\n")
        sys.stdout.flush()
    return 0


def _variante(args):
    try:
        mensaje = crear_variante(
            args.personaje, args.pose_base, args.nombre_nuevo,
            args.zona, args.pivote, args.grados,
        )
    except VarianteError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    sys.stdout.write(mensaje + "\n")
    return 0


def _hoja(ruta, pose, marcas=False):
    result = generar_hoja(ruta, pose, marcas)
    if result.errores:
        sys.stderr.write("".join(f"{line}\n" for line in result.errores))
        return 1
    sys.stdout.write(f"Hoja escrita: {result.ruta} ({result.celdas} celdas)\n")
    return 0


def _crear(nombre):
    if not nombre_valido(nombre):
        shown = repr(nombre) if "\x00" in nombre else nombre
        sys.stderr.write(
            f"Nombre de personaje no válido: {shown}."
            " Usa letras, números, guiones o guiones bajos.\n"
        )
        return 1
    try:
        destino = crear_personaje(nombre)
    except YaExiste:
        sys.stderr.write(f"Ya existe el personaje {nombre}\n")
        return 1
    except OSError as exc:
        motivo = exc.strerror or str(exc)
        sys.stderr.write(
            f"No se pudo crear el personaje {nombre}: {motivo}."
            " Revisa los permisos de personajes/ y vuelve a ejecutar.\n"
        )
        return 1
    sys.stdout.write(f"Personaje creado en {destino.replace(os.sep, '/')}\n")
    return 0


def _desde_svg(args):
    try:
        _, quitadas = crear_desde_svg(args.dibujo, args.boca, args.nombre)
    except DesdeSvgError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    if quitadas == 1:
        piezas = "1 pieza de boca quitada"
    else:
        piezas = f"{quitadas} piezas de boca quitadas"
    sys.stdout.write(
        f"Personaje {args.nombre} creado desde {_corto(args.dibujo)}: {piezas}\n"
    )
    return 0


def _listar():
    found = listar_personajes()
    if not found:
        sys.stdout.write(
            "No hay personajes. Crea uno con: atta-video personaje crear <nombre>\n"
        )
        return 0
    for carpeta, res in found:
        poses = f"{res.poses} {'pose' if res.poses == 1 else 'poses'}"
        n = len(res.errores)
        if n:
            estado = f"inválido ({n} {'error' if n == 1 else 'errores'})"
        else:
            estado = "válido"
        sys.stdout.write(f"{carpeta} — {poses} — {estado}\n")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser, group_parsers = _build_parser()

    # Intercept unknown commands before argparse reports "invalid choice".
    words = [a for a in argv if not a.startswith("-")]
    if words and words[0] != DOCTOR:
        if words[0] not in GROUPS:
            return _unknown(words[0])
        known = (
            words[0] == "personaje"
            and words[1:2] in (
                ["validar"], ["hoja"], ["crear"], ["listar"], ["bocas"],
                ["vectorizar"], ["estilo"], ["generar"], ["variante"], ["desde-svg"],
                ["espejo"],
            )
        ) or (words[0] == "video" and words[1:2] in (["nuevo"], ["voz"], ["bocas"], ["armar"], ["render"]))
        if len(words) > 1 and not known:
            return _unknown(words[1])

    args = parser.parse_args(argv)
    if args.group is None:
        parser.print_help()
    elif args.group == DOCTOR:
        return doctor()
    elif args.group == "video" and getattr(args, "command", None) == "nuevo":
        return video_nuevo(args.nombre, args.personaje)
    elif args.group == "video" and getattr(args, "command", None) == "voz":
        return video_voz(args.carpeta, args.escena)
    elif args.group == "video" and getattr(args, "command", None) == "bocas":
        return video_bocas(args.carpeta)
    elif args.group == "video" and getattr(args, "command", None) == "armar":
        return video_armar(args.carpeta)
    elif args.group == "video" and getattr(args, "command", None) == "render":
        return video_render(args.carpeta)
    elif args.group == "personaje" and getattr(args, "command", None) == "bocas":
        return _bocas(args)
    elif args.group == "personaje" and getattr(args, "command", None) == "espejo":
        return _espejo(args.personaje, args.origen, args.nueva)
    elif args.group == "personaje" and getattr(args, "command", None) == "estilo":
        return _estilo(args.personaje, args.imagenes, args.reemplazar)
    elif args.group == "personaje" and getattr(args, "command", None) == "generar":
        return _generar(args.tipo, args.personaje, args.cantidad)
    elif args.group == "personaje" and getattr(args, "command", None) == "variante":
        return _variante(args)
    elif args.group == "personaje" and getattr(args, "command", None) == "desde-svg":
        return _desde_svg(args)
    elif getattr(args, "command", None) == "validar":
        return _validar(args.ruta)
    elif getattr(args, "command", None) == "hoja":
        return _hoja(args.ruta, args.pose, args.marcas)
    elif getattr(args, "command", None) == "vectorizar":
        return vectorizar(args.dibujo, args.colores, args.salida, args.relleno)
    elif getattr(args, "command", None) == "crear":
        return _crear(args.nombre)
    elif getattr(args, "command", None) == "listar":
        return _listar()
    else:
        group_parsers[args.group].print_help()
    return 0
