"""Cut a sheet of 10 mouths (SVG) into individual, normalized mouth files."""

import html
import json
import math
import os
import re
import statistics
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from atta_video.personaje import _load

NOMBRES = ("A", "E", "I", "O", "U", "mbp", "FV", "L", "S", "r")
ESPERADAS = len(NOMBRES)
POR_FILA = 5
MARGEN = 4
MAX_BYTES = 10 * 1024 * 1024
SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("xlink", XLINK_NS)

SHAPES = ("path", "rect", "circle", "ellipse", "line", "polyline", "polygon")
CONTAINERS = ("g", "svg")
DEF_TAGS = (
    "linearGradient", "radialGradient", "pattern", "clipPath", "mask",
    "filter", "marker",
)
# Elements that are never copied, not even inside copied definitions.
SKIP_TAGS = ("script", "image", "foreignObject", "style")
# Attributes of the sheet's own <svg> elements that must not leak into a mouth.
ROOT_ATTRS = (
    "width", "height", "viewBox", "x", "y", "preserveAspectRatio", "version",
    "xmlns", "id",
)
COLOR_RE = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")
_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
NUM_RE = re.compile(_NUM)
SEP_RE = re.compile(r"[\s,]*")
TRANSFORM_RE = re.compile(r"\s*([A-Za-z]+)\s*\(([^()]*)\)[\s,]*")
STROKE_STYLE_RE = re.compile(r"(^|;)(\s*stroke\s*:\s*)([^;]*)", re.IGNORECASE)
URL_RE = re.compile(r"url\(\s*['\"]?#([^)'\"\s]+)")
# A url(...) whose target does not start with "#" (external or odd).
# Review pages also drop CSS escapes (u\72l(...)) and image-set(...), which can
# hide a fetch from the literal url( check; the page's CSP is the second layer.
URL_EXTERNA_RE = re.compile(
    r"url\(\s*(?:['\"]\s*)?(?!#)|\\|image-set\(", re.IGNORECASE
)


class BocasError(Exception):
    """A user-facing failure; the message is the stderr line."""


class _Unsupported(Exception):
    pass


@dataclass
class Forma:
    elemento: ET.Element
    caja: tuple  # (x0, y0, x1, y1) in sheet coordinates


def _mostrar(valor):
    return valor if valor.isprintable() else repr(valor)


def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


# --- geometry -------------------------------------------------------------


def _numero(texto, donde):
    """Parse a plain or `px` length; anything else is unsupported."""
    t = texto.strip()
    if t.endswith("px"):
        t = t[:-2]
    if not NUM_RE.fullmatch(t):
        raise _Unsupported(donde)
    valor = float(t)
    if not math.isfinite(valor):
        raise _Unsupported(donde)
    return valor


def _atributo(el, nombre, defecto=0.0):
    crudo = el.get(nombre)
    if crudo is None:
        return defecto
    return _numero(crudo, f"{nombre} en <{_local(el.tag)}>")


def _numeros(texto, donde):
    resto = NUM_RE.sub("", texto)
    if SEP_RE.sub("", resto):
        raise _Unsupported(donde)
    valores = [float(m) for m in NUM_RE.findall(texto)]
    if not all(math.isfinite(v) for v in valores):
        raise _Unsupported(donde)
    return valores


IDENTIDAD = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _componer(p, c):
    """Matrix product parent * child."""
    a1, b1, c1, d1, e1, f1 = p
    a2, b2, c2, d2, e2, f2 = c
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def _transform(texto, tag="g"):
    if texto is None or not texto.strip():
        return IDENTIDAD
    resultado = IDENTIDAD
    pos = 0
    while pos < len(texto):
        m = TRANSFORM_RE.match(texto, pos)
        if not m:
            if not texto[pos:].strip():
                break
            raise _Unsupported(f"transform en <{tag}>")
        pos = m.end()
        nombre = m.group(1)
        donde = f"{nombre} en transform"
        if nombre not in ("translate", "scale", "matrix"):
            raise _Unsupported(donde)
        args = _numeros(m.group(2), donde)
        if nombre == "translate" and len(args) in (1, 2):
            tx, ty = args[0], (args[1] if len(args) == 2 else 0.0)
            matriz = (1.0, 0.0, 0.0, 1.0, tx, ty)
        elif nombre == "scale" and len(args) in (1, 2):
            sx, sy = args[0], (args[1] if len(args) == 2 else args[0])
            matriz = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif nombre == "matrix" and len(args) == 6:
            matriz = tuple(args)
        else:
            raise _Unsupported(donde)
        resultado = _componer(resultado, matriz)
    return resultado


def _puntos_path(d):
    """Points of a path: endpoints plus control points (a bounding hull).

    The box of the curve is approximated by the box of all its points and
    control points, which contains the curve. An arc contributes its
    endpoints and the extremes of its ellipse centred on the chord midpoint
    (a safe over-estimate). Supports M L H V C S Q T A Z, absolute and
    relative.
    """
    donde = "d en <path>"
    n = len(d)
    arity = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7}
    pts = []
    cx = cy = sx = sy = 0.0
    cmd = None
    ultimo_cmd = None
    ctrl = None  # last control point, for S and T

    def salta(i):
        return SEP_RE.match(d, i).end()

    def numero(i):
        m = NUM_RE.match(d, i)
        if not m:
            raise _Unsupported(donde)
        return float(m.group()), salta(m.end())

    def bandera(i):
        if i < n and d[i] in "01":
            return float(d[i]), salta(i + 1)
        raise _Unsupported(donde)

    i = salta(0)
    while i < n:
        ch = d[i]
        if ch.isalpha():
            if ch.upper() not in arity and ch not in "Zz":
                raise _Unsupported(donde)
            cmd = ch
            i = salta(i + 1)
            if cmd in "Zz":
                cx, cy = sx, sy
                ultimo_cmd = cmd
                ctrl = None
                continue
            if ultimo_cmd is None and cmd not in "Mm":
                raise _Unsupported(donde)
        else:
            if cmd is None or cmd in "Zz":
                raise _Unsupported(donde)
            if cmd == "M":
                cmd = "L"
            elif cmd == "m":
                cmd = "l"
        up = cmd.upper()
        rel = cmd.islower()
        ox, oy = (cx, cy) if rel else (0.0, 0.0)
        args = []
        if up == "A":
            for k in range(7):
                if k in (3, 4):
                    v, i = bandera(i)
                else:
                    v, i = numero(i)
                args.append(v)
        else:
            for _ in range(arity[up]):
                v, i = numero(i)
                args.append(v)
        prev = ultimo_cmd
        if up == "M":
            cx, cy = ox + args[0], oy + args[1]
            sx, sy = cx, cy
            pts.append((cx, cy))
            ctrl = None
        elif up == "L" or up == "T" or up == "H" or up == "V":
            if up == "L":
                nx, ny = ox + args[0], oy + args[1]
            elif up == "H":
                nx, ny = (cx if rel else 0.0) + args[0], cy
            elif up == "V":
                nx, ny = cx, (cy if rel else 0.0) + args[0]
            else:
                if prev is not None and prev.upper() in "QT" and ctrl:
                    qx, qy = 2 * cx - ctrl[0], 2 * cy - ctrl[1]
                else:
                    qx, qy = cx, cy
                pts.append((qx, qy))
                ctrl = (qx, qy)
                nx, ny = ox + args[0], oy + args[1]
            if up != "T":
                ctrl = None
            pts.append((nx, ny))
            cx, cy = nx, ny
        elif up == "C":
            pts.append((ox + args[0], oy + args[1]))
            pts.append((ox + args[2], oy + args[3]))
            ctrl = (ox + args[2], oy + args[3])
            cx, cy = ox + args[4], oy + args[5]
            pts.append((cx, cy))
        elif up == "S":
            if prev is not None and prev.upper() in "CS" and ctrl:
                pts.append((2 * cx - ctrl[0], 2 * cy - ctrl[1]))
            else:
                pts.append((cx, cy))
            pts.append((ox + args[0], oy + args[1]))
            ctrl = (ox + args[0], oy + args[1])
            cx, cy = ox + args[2], oy + args[3]
            pts.append((cx, cy))
        elif up == "Q":
            pts.append((ox + args[0], oy + args[1]))
            ctrl = (ox + args[0], oy + args[1])
            cx, cy = ox + args[2], oy + args[3]
            pts.append((cx, cy))
        else:  # A
            rx, ry, rot = abs(args[0]), abs(args[1]), math.radians(args[2])
            nx, ny = ox + args[5], oy + args[6]
            mx, my = (cx + nx) / 2, (cy + ny) / 2
            pts.append((nx, ny))
            if rx and ry:
                hx = math.hypot(rx * math.cos(rot), ry * math.sin(rot))
                hy = math.hypot(rx * math.sin(rot), ry * math.cos(rot))
                pts.append((mx - hx, my - hy))
                pts.append((mx + hx, my + hy))
            cx, cy = nx, ny
            ctrl = None
        ultimo_cmd = cmd
    if not pts:
        return []
    if not all(math.isfinite(v) for p in pts for v in p):
        raise _Unsupported(donde)
    return pts


def _puntos_forma(el):
    """Local points of a shape; empty when the shape has no geometry."""
    tag = _local(el.tag)
    if tag == "path":
        d = el.get("d")
        return _puntos_path(d) if d and d.strip() else []
    if tag == "rect":
        x, y = _atributo(el, "x"), _atributo(el, "y")
        w, h = _atributo(el, "width"), _atributo(el, "height")
        if w <= 0 or h <= 0:
            return []
        return [(x, y), (x + w, y + h)]
    if tag == "circle":
        cx, cy, r = _atributo(el, "cx"), _atributo(el, "cy"), _atributo(el, "r")
        return [(cx - r, cy - r), (cx + r, cy + r)] if r > 0 else []
    if tag == "ellipse":
        cx, cy = _atributo(el, "cx"), _atributo(el, "cy")
        rx, ry = _atributo(el, "rx"), _atributo(el, "ry")
        if rx <= 0 or ry <= 0:
            return []
        return [(cx - rx, cy - ry), (cx + rx, cy + ry)]
    if tag == "line":
        return [
            (_atributo(el, "x1"), _atributo(el, "y1")),
            (_atributo(el, "x2"), _atributo(el, "y2")),
        ]
    texto = el.get("points")
    if texto is None or not texto.strip():
        return []
    donde = f"points en <{tag}>"
    valores = _numeros(texto, donde)
    if len(valores) % 2:
        raise _Unsupported(donde)
    return list(zip(valores[0::2], valores[1::2]))


def _caja(puntos, m):
    a, b, c, d, e, f = m
    xs = [a * x + c * y + e for x, y in puntos]
    ys = [b * x + d * y + f for x, y in puntos]
    return (min(xs), min(ys), max(xs), max(ys))


# --- parsing --------------------------------------------------------------


def parsear_hoja(datos):
    """Parse sheet bytes into an ElementTree root; raise BocasError(motivo)."""
    if len(datos) > MAX_BYTES:
        raise BocasError("pesa más de 10 MB")
    # NULs are dropped so UTF-16/32 encoded declarations are also caught.
    bajo = datos.replace(b"\x00", b"").lower()
    if b"<!doctype" in bajo or b"<!entity" in bajo:
        raise BocasError("contiene DOCTYPE o ENTITY, que no se admiten")
    try:
        raiz = ET.fromstring(datos)
    except (ET.ParseError, RecursionError, ValueError) as exc:
        raise BocasError(f"no es XML válido ({exc})")
    if _local(raiz.tag) != "svg":
        raise BocasError("la raíz no es <svg>")
    return raiz


def listar_formas(raiz):
    """Drawable shapes in document order with their sheet-space boxes."""
    formas = []
    pila = [(raiz, IDENTIDAD)]
    # Iterative depth-first walk keeping document order.
    while pila:
        el, padre = pila.pop()
        tag = _local(el.tag)
        if tag not in SHAPES and tag not in CONTAINERS:
            # Ignored elements (defs, title, text...) never affect geometry,
            # so their transform is not evaluated.
            continue
        m = _componer(padre, _transform(el.get("transform"), tag))
        if tag in SHAPES:
            puntos = _puntos_forma(el)
            if puntos:
                formas.append(Forma(el, _caja(puntos, m)))
        elif tag in CONTAINERS:
            for hijo in reversed(list(el)):
                pila.append((hijo, m))
    return formas


def agrupar(formas):
    """Connected components of shapes whose boxes overlap or touch."""
    n = len(formas)
    padre = list(range(n))

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    orden = sorted(range(n), key=lambda i: formas[i].caja[0])
    for k, i in enumerate(orden):
        xi0, yi0, xi1, yi1 = formas[i].caja
        for j in orden[k + 1:]:
            xj0, yj0, xj1, yj1 = formas[j].caja
            if xj0 > xi1:
                break
            if yj0 <= yi1 and yi0 <= yj1:
                padre[raiz(i)] = raiz(j)
    grupos = {}
    for i in range(n):
        grupos.setdefault(raiz(i), []).append(formas[i])
    resultado = []
    for miembros in grupos.values():
        cajas = [f.caja for f in miembros]
        caja = (
            min(c[0] for c in cajas), min(c[1] for c in cajas),
            max(c[2] for c in cajas), max(c[3] for c in cajas),
        )
        resultado.append((caja, miembros))
    return resultado


def _area(caja):
    return (caja[2] - caja[0]) * (caja[3] - caja[1])


def _distancia(a, b):
    dx = max(a[0] - b[2], b[0] - a[2], 0)
    dy = max(a[1] - b[3], b[1] - a[3], 0)
    return math.hypot(dx, dy)


def unir_trazos_pequenos(grupos):
    """Merge groups under 25 % of the median area into the nearest figure.

    Distance is measured to each figure's original box, so a small stroke
    always joins the nearest non-small figure, never another small stroke,
    and earlier merges do not pull later strokes toward the same figure.
    """
    if not grupos:
        return grupos
    umbral = statistics.median(_area(c) for c, _ in grupos) * 0.25
    if umbral <= 0:
        return grupos
    pequenos = [i for i, (c, _) in enumerate(grupos) if _area(c) < umbral]
    if not pequenos or len(pequenos) == len(grupos):
        return grupos
    grandes = [i for i in range(len(grupos)) if i not in pequenos]
    cajas = {i: grupos[i][0] for i in grandes}
    miembros = {i: list(grupos[i][1]) for i in grandes}
    for i in pequenos:
        caja, forms = grupos[i]
        destino = min(grandes, key=lambda k: _distancia(caja, grupos[k][0]))
        d = cajas[destino]
        cajas[destino] = (
            min(d[0], caja[0]), min(d[1], caja[1]),
            max(d[2], caja[2]), max(d[3], caja[3]),
        )
        miembros[destino].extend(forms)
    return [(cajas[i], miembros[i]) for i in grandes]


def agrupar_filas(grupos):
    """Rows by vertical position, top to bottom."""
    filas = []
    for g in sorted(grupos, key=lambda g: (g[0][1] + g[0][3]) / 2):
        cy = (g[0][1] + g[0][3]) / 2
        if filas and cy <= filas[-1]["y1"]:
            fila = filas[-1]
            fila["y0"] = min(fila["y0"], g[0][1])
            fila["y1"] = max(fila["y1"], g[0][3])
            fila["grupos"].append(g)
        else:
            filas.append({"y0": g[0][1], "y1": g[0][3], "grupos": [g]})
    return [f["grupos"] for f in filas]


def _filas_ordenadas(grupos):
    """Rows (top to bottom) of merged figures, each sorted left to right."""
    filas = agrupar_filas(unir_trazos_pequenos(grupos))
    return [sorted(f, key=lambda g: (g[0][0] + g[0][2]) / 2) for f in filas]


def ordenar_figuras(grupos):
    """Figures in reading order: rows top to bottom, left to right."""
    return [g for fila in _filas_ordenadas(grupos) for g in fila]


def asignar_nombres(grupos):
    """Map the 10 groups to mouth names: two rows of 5, left to right."""
    filas = _filas_ordenadas(grupos)
    tamanos = [len(f) for f in filas]
    total = sum(tamanos)
    if filas and len(set(tamanos)) == 1:
        if (len(filas), tamanos[0]) != (2, POR_FILA):
            raise BocasError(
                "La hoja no tiene 2 filas de 5 bocas: se detectaron "
                f"{len(filas)} filas de {tamanos[0]}"
            )
    elif total != ESPERADAS:
        raise BocasError(f"La hoja tiene {total} bocas; se esperan {ESPERADAS}")
    else:
        raise BocasError(
            "La hoja no tiene 2 filas de 5 bocas: se detectaron "
            f"{len(filas)} filas de " + ", ".join(str(t) for t in tamanos)
        )
    ordenados = [g for fila in filas for g in fila]
    return dict(zip(NOMBRES, ordenados))


# --- building -------------------------------------------------------------


def _fmt(valor):
    texto = f"{valor:.3f}".rstrip("0").rstrip(".")
    return "0" if texto in ("", "-0") else texto


def _atributos_limpios(el, quitar=(), revision=False):
    limpios = {}
    for clave, valor in el.attrib.items():
        if revision and URL_EXTERNA_RE.search(valor):
            continue
        if clave.startswith("{"):
            if clave == f"{{{XLINK_NS}}}href" and valor.startswith("#"):
                limpios[clave] = valor
            continue
        if clave.lower().startswith("on") or clave in quitar:
            continue
        if clave == "href" and not valor.startswith("#"):
            continue
        if clave.startswith("xmlns"):
            continue
        limpios[clave] = valor
    return limpios


def _copiar_profundo(el, revision=False):
    """Sanitized deep copy (used for referenced definitions)."""
    tag = _local(el.tag)
    if tag in SKIP_TAGS:
        return None
    nuevo = ET.Element(tag, _atributos_limpios(el, revision=revision))
    for hijo in el:
        c = _copiar_profundo(hijo, revision)
        if c is not None:
            nuevo.append(c)
    return nuevo


def _copiar_boca(el, conservar, revision=False):
    tag = _local(el.tag)
    if tag in SHAPES:
        if id(el) in conservar:
            return ET.Element(tag, _atributos_limpios(el, revision=revision))
        return None
    if tag in CONTAINERS:
        hijos = [
            c for c in (_copiar_boca(h, conservar, revision) for h in el)
            if c is not None
        ]
        if not hijos:
            return None
        g = ET.Element(
            "g",
            _atributos_limpios(el, ROOT_ATTRS if tag == "svg" else (), revision),
        )
        for h in hijos:
            g.append(h)
        return g
    return None


def _definiciones(raiz):
    """id -> element for everything that can be referenced from a shape."""
    indice = {}
    pila = [(raiz, False)]
    while pila:
        el, en_defs = pila.pop()
        tag = _local(el.tag)
        marca = en_defs or tag == "defs"
        ident = el.get("id")
        if ident and (marca or tag in DEF_TAGS) and tag != "defs":
            indice.setdefault(ident, el)
        for hijo in reversed(list(el)):
            pila.append((hijo, marca))
    return indice


def _referencias(el):
    refs = []
    for sub in el.iter():
        for clave, valor in sub.attrib.items():
            refs.extend(URL_RE.findall(valor))
            if _local(clave) == "href" and valor.startswith("#"):
                refs.append(valor[1:])
    return refs


def _defs_necesarias(contenido, indice):
    pendientes = _referencias(contenido)
    vistos = []
    while pendientes:
        ident = pendientes.pop()
        if ident in vistos or ident not in indice:
            continue
        vistos.append(ident)
        pendientes.extend(_referencias(indice[ident]))
    orden = list(indice)
    return [indice[i] for i in sorted(vistos, key=orden.index)]


def colorear(el, color):
    """Replace every stroke colour (attribute and inline style) under `el`."""
    for sub in el.iter():
        trazo = sub.get("stroke")
        if trazo is not None and trazo.strip().lower() != "none":
            sub.set("stroke", color)
        estilo = sub.get("style")
        if estilo is not None:
            def cambia(m):
                if m.group(3).strip().lower() == "none":
                    return m.group(0)
                return f"{m.group(1)}{m.group(2)}{color}"

            sub.set("style", STROKE_STYLE_RE.sub(cambia, estilo))


def construir_svgs(raiz, asignadas, color=None):
    """Return {name: svg text} with identical canvas for all 10 mouths.

    Each value is (box, members) taken from `raiz`, or (box, members, root)
    when that mouth comes from another sheet.
    """
    cajas = [g[0] for g in asignadas.values()]
    W = max(c[2] - c[0] for c in cajas)
    H = max(c[3] - c[1] for c in cajas)
    ancho, alto = _fmt(W + 2 * MARGEN), _fmt(H + 2 * MARGEN)
    indices = {}
    salida = {}
    for nombre, valor in asignadas.items():
        caja, miembros = valor[0], valor[1]
        origen = valor[2] if len(valor) > 2 else raiz
        if id(origen) not in indices:
            indices[id(origen)] = _definiciones(origen)
        indice = indices[id(origen)]
        conservar = {id(f.elemento) for f in miembros}
        contenido = _copiar_boca(origen, conservar)
        if color is not None:
            colorear(contenido, color)
        dx = MARGEN + (W - (caja[2] - caja[0])) / 2 - caja[0]
        dy = MARGEN - caja[1]
        svg = ET.Element(
            "svg",
            {
                "xmlns": SVG_NS,
                "width": ancho,
                "height": alto,
                "viewBox": f"0 0 {ancho} {alto}",
            },
        )
        defs = [_copiar_profundo(d) for d in _defs_necesarias(contenido, indice)]
        defs = [d for d in defs if d is not None]
        if defs:
            nodo = ET.SubElement(svg, "defs")
            for d in defs:
                nodo.append(d)
        g = ET.SubElement(
            svg, "g", {"transform": f"translate({_fmt(dx)} {_fmt(dy)})"}
        )
        g.append(contenido)
        salida[nombre] = ET.tostring(svg, encoding="unicode") + "\n"
    return salida


def validar_color(color):
    if not COLOR_RE.fullmatch(color):
        raise BocasError(
            f"El color {_mostrar(color)} no es válido:"
            " usa #RGB o #RRGGBB, por ejemplo #1a1918"
        )


# --- personaje.json and writing -------------------------------------------


def actualizar_personaje(data):
    """Copy of `data` with the 10 mouths set; other keys and order kept."""
    nuevo = dict(data)
    bocas = nuevo.get("bocas")
    bocas = dict(bocas) if isinstance(bocas, dict) else {}
    for nombre in NOMBRES:
        bocas[nombre] = f"bocas/{nombre}.svg"
    nuevo["bocas"] = bocas
    return (json.dumps(nuevo, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def escribir_atomico(carpeta, svgs, personaje_json):
    """Write the 10 SVGs and personaje.json through temp files + os.replace.

    personaje.json is replaced last. If an os.replace fails midway, the SVGs
    already renamed stay in place; temporaries are always removed, even on
    KeyboardInterrupt.
    """
    destino = os.path.join(carpeta, "bocas")
    if os.path.islink(destino):
        raise BocasError(
            f"No se pudo escribir {_mostrar(destino)}: es un enlace simbólico;"
            " usa una carpeta real"
        )
    creada = False
    temporales = []
    try:
        if not os.path.isdir(destino):
            os.mkdir(destino)
            creada = True
        pares = [
            (os.path.join(destino, f"{nombre}.svg"), texto.encode("utf-8"))
            for nombre, texto in svgs.items()
        ]
        pares.append((os.path.join(carpeta, "personaje.json"), personaje_json))
        preparados = []
        for final, datos in pares:
            fd, tmp = tempfile.mkstemp(dir=carpeta, prefix=".atta-", suffix=".tmp")
            temporales.append(tmp)
            with os.fdopen(fd, "wb") as f:
                f.write(datos)
            preparados.append((tmp, final))
        for tmp, final in preparados:
            os.replace(tmp, final)
            temporales.remove(tmp)
    except BaseException as exc:
        for tmp in temporales:
            try:
                os.remove(tmp)
            except OSError:
                pass
        if creada:
            try:
                if not os.listdir(destino):
                    os.rmdir(destino)
            except OSError:
                pass
        if not isinstance(exc, OSError):
            raise
        ruta = exc.filename if isinstance(exc.filename, str) else destino
        raise BocasError(
            f"No se pudo escribir {_mostrar(ruta)}: {exc.strerror or exc}"
        )


def _leer_hoja(hoja):
    if not os.path.isfile(hoja):
        raise BocasError(
            f"No se encontró la hoja {_mostrar(hoja)}: revisa la ruta"
        )
    try:
        with open(hoja, "rb") as f:
            return f.read(MAX_BYTES + 1)
    except OSError as exc:
        raise BocasError(
            f"No se pudo leer la hoja {_mostrar(hoja)}: {exc.strerror or exc}"
        )


def recortar_bocas(personaje, hoja, color_linea=None):
    """Cut `hoja` into the 10 mouths of `personaje`; raise BocasError."""
    if color_linea is not None:
        validar_color(color_linea)
    data, error = _load(personaje)
    if error:
        raise BocasError(error)
    datos = _leer_hoja(hoja)
    try:
        try:
            raiz = parsear_hoja(datos)
        except BocasError as exc:
            raise BocasError(
                f"La hoja {_mostrar(hoja)} no es un SVG válido: {exc}"
            )
        try:
            formas = listar_formas(raiz)
        except _Unsupported as exc:
            raise BocasError(f"La hoja usa {exc} no soportado")
        asignadas = asignar_nombres(agrupar(formas))
        svgs = construir_svgs(raiz, asignadas, color_linea)
    except RecursionError:
        raise BocasError(
            f"La hoja {_mostrar(hoja)} no es un SVG válido: demasiado anidada"
        )
    escribir_atomico(personaje, svgs, actualizar_personaje(data))


# --- reviewing sheets and choosing mouths ---------------------------------

FORMA_ASIGNAR = "NOMBRE=hoja:figura, por ejemplo A=bocas-1:3"
HOJA_ILEGAL = ("", ".", "..")
CARACTERES_ILEGALES = "/\\\x00"
CSS_REVISION = (
    "body{font-family:sans-serif;margin:16px;overflow-wrap:anywhere}"
    ".fig{display:inline-block;margin:8px;text-align:center}"
    ".fig svg{width:160px;height:120px;background:#fff;border:1px solid #888}"
    ".fig b{display:block;font-size:20px}"
)


def _analizar(datos, ruta):
    """Parse sheet bytes into (root, figures in reading order)."""
    try:
        try:
            raiz = parsear_hoja(datos)
        except BocasError as exc:
            raise BocasError(
                f"La hoja {_mostrar(ruta)} no es un SVG válido: {exc}"
            )
        try:
            formas = listar_formas(raiz)
        except _Unsupported as exc:
            raise BocasError(f"La hoja usa {exc} no soportado")
        return raiz, ordenar_figuras(agrupar(formas))
    except RecursionError:
        raise BocasError(
            f"La hoja {_mostrar(ruta)} no es un SVG válido: demasiado anidada"
        )


def _ruta_html(hoja):
    base = hoja[:-4] if hoja.endswith(".svg") else hoja
    return base + ".ver.html"


def _pagina_revision(hoja, raiz, figuras):
    indice = _definiciones(raiz)
    celdas = []
    for n, (caja, miembros) in enumerate(figuras, 1):
        conservar = {id(f.elemento) for f in miembros}
        contenido = _copiar_boca(raiz, conservar, revision=True)
        vista = (
            caja[0] - MARGEN, caja[1] - MARGEN,
            caja[2] - caja[0] + 2 * MARGEN, caja[3] - caja[1] + 2 * MARGEN,
        )
        svg = ET.Element(
            "svg",
            {
                "viewBox": " ".join(_fmt(v) for v in vista),
                "role": "img",
                "aria-label": f"Figura {n}",
            },
        )
        defs = [
            _copiar_profundo(d, revision=True)
            for d in _defs_necesarias(contenido, indice)
        ]
        defs = [d for d in defs if d is not None]
        if defs:
            nodo = ET.SubElement(svg, "defs")
            for d in defs:
                nodo.append(d)
        svg.append(contenido)
        celdas.append(
            f'<div class="fig"><b>{n}</b>'
            + ET.tostring(svg, encoding="unicode")
            + "</div>"
        )
    titulo = html.escape(os.path.basename(hoja))
    return (
        '<!DOCTYPE html>\n<html lang="es"><head><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy"'
        " content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        f"<title>{titulo}</title><style>{CSS_REVISION}</style></head>"
        f"<body><h1>{titulo}</h1>\n" + "\n".join(celdas) + "\n</body></html>\n"
    )


def _escribir_html(ruta, texto):
    carpeta = os.path.dirname(ruta) or "."
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=carpeta, prefix=".atta-", suffix=".tmp")
        with os.fdopen(fd, "wb") as f:
            f.write(texto.encode("utf-8"))
        os.replace(tmp, ruta)
        tmp = None
    except OSError as exc:
        raise BocasError(
            f"No se pudo escribir {_mostrar(ruta)}: {exc.strerror or exc}"
        )
    finally:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass


def ver_hoja(hoja):
    """Write the numbered review page next to `hoja`; return (path, count)."""
    raiz, figuras = _analizar(_leer_hoja(hoja), hoja)
    if not figuras:
        raise BocasError(
            f"La hoja {_mostrar(hoja)} no tiene figuras: revisa que dibuje formas"
        )
    ruta = _ruta_html(hoja)
    _escribir_html(ruta, _pagina_revision(hoja, raiz, figuras))
    return ruta, len(figuras)


def _parsear_asignar(lista):
    """List of (name, sheet, figure number) from NAME=sheet:figure,..."""
    pares = []
    for elemento in lista.split(","):
        nombre, igual, resto = elemento.partition("=")
        hoja, dos_puntos, figura = resto.rpartition(":")
        ok = (
            igual and dos_puntos and nombre
            and hoja not in HOJA_ILEGAL
            and not any(c in hoja for c in CARACTERES_ILEGALES)
            and re.fullmatch(r"[0-9]{1,9}", figura)
            and int(figura) >= 1
        )
        if not ok:
            raise BocasError(
                f"Elemento no válido en --asignar: '{_mostrar(elemento)}'."
                f" Usa {FORMA_ASIGNAR}"
            )
        pares.append((nombre, hoja, int(figura)))
    return pares


def _validar_asignar(pares):
    vistos = set()
    for nombre, _hoja, _figura in pares:
        if nombre not in NOMBRES:
            raise BocasError(
                f"La boca {_mostrar(nombre)} no existe en --asignar:"
                f" usa {', '.join(NOMBRES)}"
            )
        if nombre in vistos:
            raise BocasError(f"La boca {nombre} aparece más de una vez en --asignar")
        vistos.add(nombre)
    faltan = [n for n in NOMBRES if n not in vistos]
    if faltan:
        raise BocasError(f"Faltan bocas en --asignar: {', '.join(faltan)}")


def asignar_bocas(personaje, lista, color_linea=None):
    """Build the 10 mouths from NAME=sheet:figure pairs; raise BocasError."""
    if color_linea is not None:
        validar_color(color_linea)
    pares = _parsear_asignar(lista)
    _validar_asignar(pares)
    data, error = _load(personaje)
    if error:
        raise BocasError(error)
    carpeta = personaje.rstrip("/") or personaje
    hojas = {}
    for _nombre, hoja, _figura in pares:
        if hoja in hojas:
            continue
        ruta = os.path.join(personaje, "generado", f"{hoja}.svg")
        if not os.path.isfile(ruta):
            raise BocasError(
                f"No se encontró la hoja {_mostrar(hoja)} en {_mostrar(carpeta)}"
                "/generado: revisa el nombre"
            )
        hojas[hoja] = _analizar(_leer_hoja(ruta), ruta)
    elegidas = {}
    for nombre, hoja, figura in pares:
        raiz, figuras = hojas[hoja]
        if figura > len(figuras):
            raise BocasError(
                f"La hoja {_mostrar(hoja)} no tiene la figura {figura}"
                f" (tiene {len(figuras)})"
            )
        caja, miembros = figuras[figura - 1]
        elegidas[nombre] = (caja, miembros, raiz)
    asignadas = {n: elegidas[n] for n in NOMBRES}
    try:
        svgs = construir_svgs(None, asignadas, color_linea)
    except RecursionError:
        raise BocasError("Una hoja no es un SVG válido: demasiado anidada")
    escribir_atomico(personaje, svgs, actualizar_personaje(data))
