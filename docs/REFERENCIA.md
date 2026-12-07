# Referencia de comandos

Comportamiento detallado de cada comando: salidas, mensajes de error y casos
límite. Para empezar, lee el [README](../README.md); para un recorrido paso a
paso, la [guía](../GUIA.md).

## Requisitos y verificación del entorno

```
atta-video doctor
```

Comprueba, sin instalar ni cambiar nada, lo que necesita el pipeline e
imprime una línea por dependencia, en este orden: `✓ <nombre>` si está o
`✗ <nombre>` si falta, seguida en ese caso de `  Instalar: <comando>`.

| Nombre | Qué comprueba | Cómo instalarlo |
| --- | --- | --- |
| `node` | `node` en el PATH y `node --version` 22 o superior | `brew install node` |
| `ffmpeg` | `ffmpeg` en el PATH | `brew install ffmpeg` |
| `whisper` | `whisper-cli` en el PATH y el modelo small (`ATTA_WHISPER_MODEL` o `~/.cache/atta-video/ggml-small.bin`) | `brew install whisper-cpp`; el modelo se descarga con `curl -fL` a `~/.cache/atta-video/ggml-small.bin.part` y solo se renombra a `ggml-small.bin` si la descarga termina bien; si faltan los dos, una sola línea `Instalar:` los une con `&&` |
| `hyperframes` | `hyperframes` en el PATH | `npm install -g hyperframes@0.10.11` (paquete oficial, versión fijada) |
| `voz local` | `say` y la voz Paulina o Mónica en `say -v ?` | Ajustes del Sistema > Accesibilidad > Contenido hablado > Voz del sistema |
| `ELEVENLABS_API_KEY` | que la variable exista y no esté vacía (opcional) | `export ELEVENLABS_API_KEY=<tu clave>` |
| `rhubarb` | `rhubarb` en el PATH o el archivo ejecutable de `ATTA_RHUBARB` (opcional; solo para `"bocas": "audio"`) | descarga la versión 1.14.0 desde https://github.com/DanielSWolf/rhubarb-lip-sync/releases y deja `rhubarb` en el PATH o define `ATTA_RHUBARB` |

La última línea es `Todo listo.` y el código de salida 0 cuando están las
cinco obligatorias; si falta alguna, `Faltan dependencias obligatorias: <n>.`
y código 1. `ELEVENLABS_API_KEY` es opcional (sin ella se usa la voz local) y
su valor nunca se muestra: `doctor` solo mira si existe. `rhubarb` también es
opcional: su ausencia no cambia el código de salida.

### Instalar lo que falta (macOS)

```
./install.sh
```

Ejecuta `atta-video doctor` (debe estar en el PATH: `python3 -m pip install
-e .`), muestra los comandos de instalación de lo que falta y pide
confirmación (`¿Instalar? [s/N]`; solo `s` o `S` instala). Luego ejecuta cada
comando, se detiene en el primero que falle y vuelve a ejecutar `doctor`; sale
con su código. Los comandos `brew` necesitan Homebrew (https://brew.sh) y
`npm install -g hyperframes@0.10.11` necesita `npm` (viene con node, que
`brew install node` deja en el PATH); si falta, `install.sh` lo dice y sale
con 1. El modelo de
whisper se busca y se descarga en `~/.cache/atta-video/ggml-small.bin`, sin
importar la carpeta actual. Si ya tienes el modelo en otro sitio, muévelo ahí o
define `ATTA_WHISPER_MODEL`. Si lo interrumpes, vuelve a
ejecutarlo: `doctor` retoma lo que siga faltando. La
voz local y `ELEVENLABS_API_KEY` se muestran como pasos manuales. No usa
permisos de administrador ni toca la configuración del shell. Fuera de macOS
termina con «Por ahora solo se soporta macOS». `./install.sh --help` muestra
la ayuda. También copia `skill/SKILL.md` a `~/.claude/skills/atta-video/`
antes de ejecutar `doctor` (sobrescribe el archivo si ya existe), de modo que
la skill queda instalada aunque rechaces la instalación de dependencias.

## Crear un video nuevo

```
atta-video video nuevo demo --personaje luna
```

Crea `videos/demo/` con `guion.md` (guion de ejemplo de 3 escenas) y
`config.json` (nombra al personaje elegido). El personaje debe existir en
`personajes/`; si no, el comando lo indica y no crea nada. El nombre del video
usa minúsculas, números, `-` y `_` (máximo 64 caracteres) y empieza por una
minúscula o un número. `--personaje` es el nombre exacto de la carpeta en
`personajes/` (distingue mayúsculas). Si `videos/demo/` ya existe, el comando
no la toca. Si una escritura falla, el comando borra lo que creó; si no puede
borrarlo, te dice qué carpeta quedó para que la borres a mano.

## Generar la voz y los tiempos de un video

```
atta-video video voz videos/demo
```

Genera, para cada `## Escena N` de `guion.md`, `videos/demo/voz/escena-N.mp3`
y `videos/demo/voz/escena-N.json` con
`{"texto", "motor", "palabras": [{"palabra", "inicio", "fin"}]}` (tiempos en
segundos). Volver a ejecutarlo reemplaza los archivos.

Para regenerar solo algunas escenas (cada una cuesta voz), usa `--escena N`;
se puede repetir y los demás archivos de `voz/` no se tocan:

```
atta-video video voz videos/demo --escena 2
atta-video video voz videos/demo --escena 2 --escena 5
```

Imprime `Voz: ElevenLabs (<id>) — 1 escena` (cuenta solo las escenas pedidas).
Si la escena no existe, termina con código 1 sin generar nada ni llamar a
ElevenLabs: `La escena 9 no existe en guion.md: usa un número entre 1 y 6`.

- Con `ELEVENLABS_API_KEY` en el entorno usa ElevenLabs (modelo multilingüe)
  e imprime `Voz: ElevenLabs (<id>) — 3 escenas`. `motor` vale `elevenlabs`.
- Sin `ELEVENLABS_API_KEY` (o vacía) usa la voz local de macOS (`say`, voz
  Paulina o Mónica) convertida a mp3 e imprime
  `Voz: respaldo local (sin ELEVENLABS_API_KEY)`. `motor` vale `local`.

La voz es un id de voz de ElevenLabs (letras, números, `-` o `_`, máximo 64),
no un archivo. Se define en `personajes/<nombre>/personaje.json` como `"voz"`;
si `config.json` del video tiene `"voz"`, se usa esa. La clave solo se lee del
entorno: nunca se escribe en archivos ni se muestra en la salida o los errores.

Para corregir cómo la voz dice una palabra, añade en `config.json`
`"pronunciacion": {"Atta": "Áta"}`. `video voz` reemplaza solo palabras
completas, sin distinguir mayúsculas, antes de enviar el texto a la voz;
`guion.md` no cambia. Cada valor debe ser un texto.

Para cambiar el ritmo de la voz en un video, añade en `config.json`
`"velocidad": 1.1`: un número entre 0.7 (más lenta) y 1.2 (más rápida); 1 es
la normal. Se envía a ElevenLabs como `voice_settings.speed`; la voz local la
ignora. Sin la clave, la petición no cambia. Otro valor es un error:
`velocidad de config.json debe ser un número entre 0.7 y 1.2 (1 es la normal)`.
Después de cambiarla, vuelve a ejecutar `video voz`, `video bocas`,
`video armar` y `video render`.

Los tiempos por palabra salen de whisper.cpp. Si en una escena se reconoce
menos del 90 % del guion, avisa (`Escena 2: la voz dice 82% del guion`) y
sigue. Herramientas externas (el comando no las instala):

- `whisper-cli`: `brew install whisper-cpp`.
- Modelo small de whisper: `~/.cache/atta-video/ggml-small.bin`, o la ruta en
  `ATTA_WHISPER_MODEL`.
- `ffmpeg`: `brew install ffmpeg`.
- `say`: incluido en macOS; solo hace falta sin `ELEVENLABS_API_KEY`.

Cada herramienta tiene un tiempo máximo (5 minutos para `say` y `ffmpeg`,
30 minutos para `whisper-cli`); si no termina, el comando falla con el nombre
de la herramienta. Volver a ejecutar reemplaza `escena-N.mp3` y
`escena-N.json` (con ElevenLabs vuelve a gastar cuota); si una escena falla,
se conserva su par anterior.

## Generar las bocas de un video

```
atta-video video bocas videos/demo
```

Lee los tiempos por palabra de `videos/demo/voz/escena-N.json` (hay que
ejecutar antes `atta-video video voz videos/demo`) y escribe, para cada
escena, `videos/demo/voz/escena-N.bocas.json` con
`{"bocas": [[t, "boca"], ...]}`: `t` son segundos desde el inicio de la voz de
la escena y `boca` es una de `r`, `A`, `E`, `I`, `O`, `U`, `mbp`, `FV`, `L`,
`S` o `silencio`. Imprime `Bocas: 12 escenas`.

- Solo usa el texto y los tiempos de cada palabra, en español; no depende del
  personaje. El mapa de letras a bocas está documentado en
  `atta_video/video_bocas.py`.
- Cada palabra tiene como máximo `floor(12 · duración)` cambios de boca,
  contando el `silencio` con que termina. Una palabra de menos de 1/6 s no
  produce bocas y queda en `silencio`.
- Si falta la voz muestra `Falta la voz. Ejecuta: atta-video video voz
  videos/demo` y termina con código 1. Si algún `escena-N.json` no se puede
  usar, no escribe ningún archivo.
- Volver a ejecutarlo reemplaza los `.bocas.json` con el mismo resultado.
- `"bocas": "texto"` en `config.json` (o sin la clave) deduce las bocas del
  texto, como se describe arriba. Con `"bocas": "audio"` analiza el audio de
  cada escena (`voz/escena-N.mp3`) con
  [Rhubarb Lip Sync](https://github.com/DanielSWolf/rhubarb-lip-sync/releases)
  1.14.0 (`--recognizer phonetic`, sin depender del idioma). `rhubarb` es
  opcional: se busca en el PATH o en la ruta de `ATTA_RHUBARB` (si está
  definida, solo vale esa ruta). El modo audio también necesita `ffmpeg`.
  El archivo tiene el mismo formato y solo las 11 bocas de siempre: A→`mbp`,
  B→`S`, C→`E`, D→`A`, E→`O`, F→`U`, G→`FV`, H→`L`, X→`silencio`.
- Errores, todos con código 1 y sin escribir nada: sin `rhubarb`,
  `Falta rhubarb: instálalo desde
  https://github.com/DanielSWolf/rhubarb-lip-sync/releases (versión 1.14.0) o
  define ATTA_RHUBARB`; con otro valor, `bocas de config.json debe ser "texto"
  o "audio"`.

## Armar el video

```
atta-video video armar videos/demo
```

Genera `videos/demo/index.html` (composición de HyperFrames) con tres capas:
el personaje (la primera pose de `personaje.json`, con las bocas y los ojos
cerrados que calcula `animacion.cuadro`), los subtítulos por trozos de frase
(hasta 28 caracteres, que terminan antes en `.`, `?`, `!` o `:`) y la música.
Cada palabra se resalta mientras se dice, hasta que empieza la siguiente.
Antes de armar los subtítulos se ajustan los tiempos de cada escena: cada
palabra empieza al menos 0,04 s después de la anterior y se resalta al menos
0,04 s. Si en la escena no caben, los tiempos se reparten de forma
proporcional desde la primera palabra hasta el fin de la escena, así que
pueden quedar por debajo de 0,04 s. Los subtítulos nunca pasan del fin de su
escena, y los archivos de `voz/` no cambian. Hay que ejecutar antes
`video voz` y `video bocas`. Las escenas van una tras otra y cada una dura
hasta el fin de su última palabra más 0,5 s.

- Imágenes: copia las imágenes del personaje que usa el video (pose, bocas,
  ojos cerrados y reposo) en `videos/demo/personaje/`, y `index.html` las
  usa con rutas `personaje/...`. HyperFrames no acepta rutas fuera de la
  carpeta del video. Volver a armar reemplaza esa copia.
- Color de acento: la palabra en curso dentro del trozo usa `"color_acento"`
  de `config.json` (`#RGB` o `#RRGGBB`); si falta, `#FFD400`. Un valor no
  válido es un error.
- Formato: `"formato"` en `config.json` elige el tamaño del video:
  `"vertical"` (por defecto, 1080×1920, `out/<nombre>.mp4`), `"horizontal"`
  (1920×1080, por defecto el personaje a la izquierda, la imagen de apoyo a
  la derecha y los subtítulos abajo, `out/<nombre>-horizontal.mp4`) o `"cuadrado"`
  (1080×1080, `out/<nombre>-cuadrado.mp4`). Otro valor es un error:
  `formato de config.json debe ser "vertical", "horizontal" o "cuadrado"`.
  En horizontal y cuadrado la banda de subtítulos guarda sitio para tres
  líneas y cada trozo admite como mucho 28 caracteres: una corrección o una
  palabra más larga hace fallar `video armar` con un error que nombra la
  escena, para que el texto no tape al personaje.
- Lado del personaje: `"lado_personaje"` en `config.json` elige en formato
  `"horizontal"` en qué mitad va el personaje: `"izquierda"` (por defecto) o
  `"derecha"`, que pone la imagen de apoyo en la mitad izquierda. Solo afecta
  a `horizontal`; en vertical y cuadrado se ignora. Otro valor es un error:
  `lado_personaje de config.json debe ser "izquierda" o "derecha"`.
- Imagen de apoyo más grande: `"apoyo_ancho"` en `config.json` (opcional) es
  el ancho en píxeles, un entero entre 880 y 1200, que sustituye al ancho
  máximo de la imagen de apoyo (880) en las escenas con `"imagen"`. Solo vale
  con `"formato": "horizontal"`, donde la imagen va junto al personaje: la
  imagen pegada al margen derecho crece sin deformarse (su alto sigue sin
  pasar de 740 px, para no tocar los subtítulos, así que una captura 16:10
  deja de crecer hacia los 1184 px) y el personaje se dibuja más pequeño en lo
  que queda a la izquierda. Sin la clave todo sale igual. Fuera de rango, no
  entero o con otro formato es un error:
  `apoyo_ancho de config.json debe ser un número entero entre 880 y 1200 (solo con "formato": "horizontal")`.
- Color de los subtítulos: el texto base de los subtítulos (blanco por
  defecto) usa `"color_subtitulos"` de `config.json` (`#RGB` o `#RRGGBB`). Con
  un color oscuro (luminancia relativa menor que 0,5) el contorno pasa a
  blanco para que se lea sobre un fondo claro; con uno claro se queda oscuro.
  Si falta, el video sale igual que antes. Un valor no válido es un error.
- Fondo: el color del cuadro detrás del personaje es `"fondo"` de
  `config.json` (`#RGB` o `#RRGGBB`); si falta, `#1a1a1a`. Un valor no válido
  es un error. Con el movimiento activo la pose debe ser transparente (sin
  fondo propio) y el fondo va en `"fondo"`; si la pose trae su propio fondo,
  al moverse se ven esquinas del color por defecto.
- Movimiento: el personaje respira (su alto varía hasta un 1,5 % cada 3 s),
  se balancea (±1,5° cada 4 s) y rebota 12 px hacia arriba al empezar cada
  trozo de subtítulo. La pose, la boca y los ojos se mueven juntos. Está
  activo por defecto; `"movimiento": false` en `config.json` lo apaga y deja
  el video como antes. Cualquier otro valor es un error.
- Apertura por volumen: la altura de las bocas de habla varía entre el 85 % y
  el 115 % según el volumen de la voz de cada escena (medido con `ffmpeg`;
  el 10 % más suave es 85 % y el 10 % más fuerte, 115 %). No afecta a `mbp`,
  `silencio`, `r` ni al `reposo` de la pose. Está activo por defecto;
  `"apertura_por_volumen": false` en `config.json` lo apaga. Cualquier otro
  valor es un error. Si `ffmpeg` falla, las bocas se ven como siempre.
- Gestos: en `"escenas"` de `config.json`, `"gesto"` es una lista de al menos
  2 poses que alternan en orden durante la escena (la última vuelve a la
  primera), por ejemplo `{"1": {"gesto": ["saluda", "saluda-2"], "cada": 0.4}}`.
  `"cada"` son los segundos que dura cada pose, de 0,1 a 2 (0,5 si falta);
  el primer cambio llega a los `cada` segundos del inicio de la escena. No se
  combina con `"pose"` en la misma escena, y sí con `"imagen"` y con el
  movimiento. La boca y los ojos siguen la pose visible en cada instante (su
  punto, su escala y su `caja`); el punto de giro del movimiento sale de la
  primera pose del gesto. Errores (código 1, sin escribir `index.html`):
  - `El gesto de la escena 1 usa la pose baila, que no existe en el personaje hormiga. Poses: saluda, saluda-2`
  - `El gesto de la escena 1 necesita al menos 2 poses`
  - `"cada" del gesto de la escena 1 debe estar entre 0,1 y 2 segundos`
  - `La escena 1 tiene "pose" y "gesto": usa solo uno`
  - `El gesto de la escena 1 debe ser una lista de nombres de pose; corrígelo en config.json`
- Correcciones: `"correcciones"` de `config.json` es un objeto con la palabra
  mal escrita como clave (una sola palabra, sin espacios; una clave con
  espacios no cambia nada) y la corrección como texto, por ejemplo
  `{"Yata": "Atta"}`. Al armar, cada palabra que reconoció la voz y coincide
  con una clave (sin distinguir mayúsculas, palabra completa) se escribe con
  la corrección: «Yata.» pasa a «Atta.», pero «Yatagán» no cambia. Los
  signos que la palabra tiene pegados a la coincidencia por un borde se
  conservan, salvo los que la corrección ya trae en ese mismo borde, que no
  se repiten: con `{"Eres": "¿Eres"}`, tanto «Eres» como «¿Eres» dan
  «¿Eres»; con `{"desarrollador": "desarrollador?"}`, «desarrollador?» se
  queda en «desarrollador?». Los archivos de `voz/` no se modifican; quita la
  clave y vuelve a armar para recuperar el texto original. Un valor que no
  es texto es un error. Si dos claves coinciden con la misma palabra, gana
  la más larga (con `{"a": "X", "a-b": "Y"}`, «a-b» pasa a «Y»); entre
  claves iguales sin distinguir mayúsculas, la primera de `config.json`. Un
  valor vacío (`""`) borra la palabra del subtítulo; las demás palabras
  conservan sus tiempos. En vertical, una corrección de más de 28
  caracteres ocupa sola un trozo del subtítulo y puede salir cortada en el
  video; en horizontal y cuadrado `video armar` falla con un error, que se
  resuelve acortando la corrección o el guion, o usando
  `"formato": "vertical"`.
- Música: si hay `videos/demo/musica.*` (varios: el primero por orden
  alfabético), suena con volumen 1.0 y baja a 0.15 mientras habla la voz. Sin
  ese archivo el video se arma sin música.
- Si falta la voz muestra `Falta la voz. Ejecuta: atta-video video voz
  videos/demo` y termina con código 1.
- Si falta la sincronía labial muestra `Falta la sincronía labial. Ejecuta:
  atta-video video bocas videos/demo` y termina con código 1.
- Si algo falla, un `index.html` y una carpeta `personaje/` anteriores no se
  tocan.
- Éxito: `Video armado en videos/demo/index.html`. Exportar el mp4 no forma
  parte de este comando. Código en `atta_video/video_armar.py`.

## Exportar el mp4 final

```
atta-video video render videos/demo
```

Deja `videos/demo/out/demo.mp4` con el audio en AAC a 48 kHz y unos 192 kbps,
con el volumen normalizado en dos pasadas (`loudnorm`: primero se mide y
luego se aplica lo medido), en 1080×1920
(o `demo-horizontal.mp4` en 1920×1080 o `demo-cuadrado.mp4` en 1080×1080
según el campo `formato` de `config.json`; los mp4 de otros formatos no se
tocan)
(el video se copia sin recodificar). Hay que ejecutar antes
`video armar`. Pasos, en este orden, y se detiene en el primero que falle:

1. `hyperframes check`.
2. `hyperframes snapshot`.
3. `hyperframes render` a un archivo temporal en `out/`; la resolución
   la fija la composición que arma `video armar` según el formato.
4. `ffmpeg` mide el volumen y después lo normaliza y exporta el audio en AAC.
5. `ffprobe` comprueba que mide lo que pide el formato (1080×1920,
   1920×1080 o 1080×1080) y lee la duración. Si no coincide, el error nombra
   el formato de `config.json` y pide repetir `video armar` y `video render`.
6. El resultado reemplaza `out/demo.mp4` (`out/demo-horizontal.mp4` o
   `out/demo-cuadrado.mp4` con otro formato). Si `formato` no es válido,
   termina con código 1 antes de ejecutar nada.

- Éxito: `Video listo: videos/demo/out/demo.mp4 (12.4 s)`.
- `reducir_ruido` (opcional en `config.json`, apagado por defecto): con
  `true` limpia el ruido de fondo antes de medir y normalizar; con `false` o
  sin la clave no se aplica. Cualquier otro valor es un error: `video render`
  muestra `reducir_ruido de config.json debe ser true o false`, termina con
  código 1 y no escribe el mp4. No modifica los mp3 de `voz/`.
- Si el video no está armado (no hay `index.html`) muestra `Falta armar el
  video. Ejecuta: atta-video video armar videos/demo` y termina con código 1.
- Si falta `hyperframes`, `ffmpeg` o `ffprobe`, indica cómo instalarlo.
- Si una etapa falla, muestra la salida de la herramienta debajo del error,
  una línea por renglón (hasta 20 líneas de 500 caracteres).
- Si algo falla, un `demo.mp4` anterior no se toca y no quedan temporales.
  Código en `atta_video/video_render.py`.

## Recortar una hoja de bocas

```
atta-video personaje bocas personajes/luna hoja.svg [--color-linea "#1a1918"]
```

Recorta una hoja SVG con 10 bocas en 2 filas de 5 (`A E I O U` / `mbp FV L S r`)
en `personajes/luna/bocas/A.svg` … `r.svg`, con el mismo lienzo, centradas en
horizontal y con el borde superior a la misma altura, y actualiza `bocas` en
`personaje.json` (la boca `silencio` no se toca). Cada boca son las formas de la
hoja cuyas cajas se solapan; un trazo con caja menor del 25 % del área mediana
se une a la figura más cercana. Si la hoja no tiene 2 filas de 5 bocas, no
escribe nada.
`--color-linea` (`#RGB` o `#RRGGBB`) pinta todos los trazos. Funciona sin red y
no admite `rotate`/`skew`, `<use>`, imágenes ni `DOCTYPE`.

### Elegir cada boca entre varias hojas

Una sola hoja rara vez trae las 10 bocas bien. Genera varias hojas, revisa cada
una y elige la mejor figura para cada sonido:

```
atta-video personaje bocas personajes/luna --ver personajes/luna/generado/bocas-1.svg
atta-video personaje bocas personajes/luna --asignar A=bocas-1:3,E=bocas-1:2,I=bocas-2:1,O=bocas-2:5,U=bocas-1:5,mbp=bocas-1:6,FV=bocas-2:7,L=bocas-2:8,S=bocas-1:9,r=bocas-1:10
```

- `--ver HOJA` escribe `bocas-1.ver.html` junto a la hoja (cambia `.svg` por
  `.ver.html`) con cada figura numerada desde 1, en orden de lectura (filas de
  arriba abajo, de izquierda a derecha). Imprime
  `7 figuras numeradas en personajes/luna/generado/bocas-1.ver.html`. No toca el
  personaje ni sus bocas; el HTML no lleva scripts ni enlaces externos.
- `--asignar NOMBRE=hoja:figura,...` necesita las 10 bocas (`A,E,I,O,U,mbp,FV,L,S,r`);
  `hoja` es el nombre del SVG en `personajes/luna/generado/` sin `.svg`. La misma
  figura puede servir a varias bocas. Guarda las bocas normalizadas como la forma
  anterior e imprime `10 bocas guardadas en personajes/luna/bocas`. `--color-linea`
  también funciona aquí.
- Si falta una boca, la hoja no existe o la figura no existe, termina con código 1
  y no cambia ningún archivo. Las tres formas (`<hoja>`, `--ver`, `--asignar`) son
  excluyentes.

## Crear un estilo de Recraft

```
atta-video personaje estilo personajes/luna ref1.png ref2.png ref3.png [--reemplazar]
```

Crea un estilo de Recraft con 1 a 5 imágenes de referencia (`.png`, `.jpg` o
`.jpeg`, máximo 5 MB cada una), guarda su id en `personaje.json` como
`estilo_recraft` e imprime `Estilo de Recraft creado: <id>`. Cuesta créditos de
Recraft y necesita `RECRAFT_API_KEY` en el entorno; la clave nunca se muestra ni
se guarda. El estilo se crea con el modelo vectorial `recraftv4_styles_vector`,
el mismo que usa `personaje generar`.

- Si el personaje ya tiene `estilo_recraft`, se detiene antes de llamar a
  Recraft (sin gastar créditos), muestra `El personaje luna ya tiene estilo de
  Recraft (<id actual>). Usa --reemplazar para crear uno nuevo`, termina con
  código 1 y no cambia `personaje.json`.
- Con `--reemplazar` crea el estilo nuevo, guarda su id e imprime
  `Estilo de Recraft creado: <id nuevo> (reemplaza a <id anterior>)`. El estilo
  anterior sigue en tu cuenta de Recraft.

## Generar hojas de bocas y manos con Recraft

```
atta-video personaje generar bocas personajes/luna
atta-video personaje generar manos personajes/luna
```

Genera con Recraft una hoja SVG con el estilo guardado en `estilo_recraft`:
`bocas` pide 10 bocas en 2 filas de 5 (`A E I O U` / `mbp FV L S r`) y `manos`
una hoja de manos. La guarda en `personajes/luna/generado/bocas-1.svg` (o
`manos-1.svg`) e imprime:

```
Hoja generada: personajes/luna/generado/bocas-1.svg. Recórtala con: atta-video personaje bocas personajes/luna personajes/luna/generado/bocas-1.svg
```

Cada generación usa el primer número libre (`bocas-2.svg`, `manos-2.svg`…) y
nunca sobrescribe una hoja anterior. Si la carpeta tiene espacios, las rutas de
la pista «Recórtala con» salen entre comillas para copiarlas tal cual. Cuesta créditos de Recraft y necesita
`RECRAFT_API_KEY` en el entorno; la clave nunca se muestra ni se guarda.
`personaje.json` no cambia. Antes de guardarla comprueba que la hoja es un SVG
que `personaje bocas` acepta; si algo falla no deja ningún archivo a medias.
Errores (código 1):

- `El personaje luna no tiene estilo de Recraft. Créalo con: atta-video
  personaje estilo personajes/luna <imágenes>` (no llama a Recraft).
- `Recraft rechazó la solicitud: <mensaje de Recraft>. Si el estilo se creó con
  una versión anterior, recréalo con: atta-video personaje estilo
  personajes/luna <imágenes> --reemplazar` (un estilo creado antes de usar el
  modelo vectorial puede no servir para generar). La pista de `--reemplazar`
  solo aparece con los códigos 400, 404 y 422; con otros (clave, créditos,
  límites) el mensaje termina en `<mensaje de Recraft>`.
- `Recraft respondió <código>: es un fallo de Recraft; la hoja pudo costar
  créditos; revísalo en tu cuenta de Recraft antes de volver a ejecutar` (5xx).
- `Recraft no devolvió una hoja SVG válida: <motivo>; la hoja pudo costar
  créditos; revísalo en tu cuenta de Recraft antes de volver a ejecutar`.
- `No se pudo descargar la hoja de Recraft: la hoja se generó y pudo costar
  créditos; revísalo en tu cuenta de Recraft antes de volver a ejecutar` (la
  descarga falla, redirige o tarda más de 2 minutos en total).

## Formato de personaje

Cada pose de `personaje.json` puede traer estos campos opcionales:

```json
{
  "nombre": "triste",
  "archivo": "poses/triste.svg",
  "boca": {"x": 700, "y": 900, "escala": 0.85},
  "ojos": {"x": 640, "y": 520},
  "reposo": "bocas/triste-quieta.svg",
  "parpadea": false
}
```

```json
{
  "nombre": "inclinada",
  "archivo": "poses/inclinada.svg",
  "boca": {"x": 430, "y": 780, "rotacion": -8, "escala_x": 0.9},
  "ojos": {"x": 420, "y": 620, "rotacion": -8}
}
```

- `escala` (dentro de `boca`, por defecto `1`): número mayor que 0 que
  multiplica el tamaño de la boca. `cuadro` lo devuelve como `escala`.
- `rotacion` (dentro de `boca`, por defecto `0`): grados entre -45 y 45 que
  giran cada boca de la pose alrededor de su centro, para poses con la cabeza
  inclinada o de tres cuartos.
- `escala_x` (dentro de `boca`, por defecto `1`): número mayor que 0 que
  estrecha (o ensancha) solo el ancho de la boca, antes de girarla. Se combina
  con `escala`: `{"escala": 0.5, "escala_x": 0.9}` deja la boca al 45 % de
  ancho y al 50 % de alto.
- `rotacion` (dentro de `ojos`, por defecto `0`): grados entre -45 y 45 que
  giran la imagen de ojos cerrados de la pose alrededor de su centro.
- `reposo`: imagen SVG o PNG que se muestra en lugar de las bocas `silencio` y
  `r` de esa pose. Las demás bocas no cambian.
- `parpadea` (por defecto `true`): con `false` la pose nunca muestra ojos
  cerrados y `personaje hoja` deja vacía su celda de ojos cerrados.
- `bocas` y `ojos_cerrados`: imágenes propias de la pose (por ejemplo, un
  perfil necesita otras bocas que el frente). Son opcionales y parciales: lo
  que la pose no define se toma del personaje, y solo sobrescriben esa pose.
  `reposo` mantiene la prioridad sobre `silencio` y `r`.

```json
{
  "nombre": "perfil",
  "archivo": "poses/perfil.svg",
  "boca": {"x": 700, "y": 900},
  "ojos": {"x": 640, "y": 520},
  "bocas": {"A": "bocas/perfil/A.svg", "O": "bocas/perfil/O.svg"},
  "ojos_cerrados": "ojos/perfil-cerrados.svg"
}
```

Sin `rotacion` ni `escala_x` la boca y los ojos se dibujan rectos, igual que
antes.

**Anclaje de la boca:** el centro de la imagen de la boca se dibuja en el punto
`boca` de la pose, multiplicada por su `escala` y girada y estrechada según
`rotacion` y `escala_x`. Los ojos cerrados siguen usando el punto `ojos` sin
escala; solo los gira su `rotacion`.

Los puntos `boca` y `ojos` son píxeles de la imagen de la pose. `video armar`
dibuja la pose entera y centrada en el cuadro vertical de 1080×1920, y aplica
la misma escala y el mismo desplazamiento a esos puntos y a las imágenes de
boca y ojos, así que no hay que recalibrarlos al cambiar de formato. Si no
puede leer el tamaño de la pose (PNG o SVG con `width`/`height` o `viewBox`),
usa los puntos tal cual, como píxeles del cuadro.

`personaje validar` sigue exigiendo `bocas.silencio`, `bocas.r` y
`ojos_cerrados` aunque todas las poses usen estos campos. Errores (código 1):

- `La escala de la boca de la pose triste debe ser un número mayor que 0`
- `La rotación de la boca de la pose inclinada debe estar entre -45 y 45 grados`
- `La escala_x de la boca de la pose inclinada debe ser un número mayor que 0`
  (también si ella, o ella multiplicada por `escala`, es un número tan grande
  que no se puede dibujar)
- `La boca de reposo de la pose triste apunta a bocas/triste-quieta.svg, que no existe`
- `La boca de reposo de la pose triste debe ser la ruta de una imagen`
- `El parpadeo de la pose triste debe ser true o false`
- `Las bocas de la pose perfil deben ser un objeto con una imagen por sonido`
- `La pose perfil define la boca Z, que no es un sonido válido (r, A, E, I, O, U, mbp, FV, L, S, silencio)`
- `La boca A de la pose perfil debe ser la ruta de una imagen`
- `La boca A de la pose perfil apunta a bocas/perfil/A.svg, que no existe`
- `Los ojos cerrados de la pose perfil deben ser la ruta de una imagen`
- `Los ojos cerrados de la pose perfil apuntan a ojos/perfil-cerrados.svg, que no existe`
- `La caja de la pose triste debe tener x, y, ancho y alto numéricos, con ancho y alto mayores que 0 y x e y no negativos`
- `La caja de la pose triste se sale de la imagen (1080×1920)`

**`caja` (opcional):** `{"x": 300, "y": 400, "ancho": 520, "alto": 860}`, en
píxeles de la imagen de la pose, marca la zona donde está el personaje. Solo la
usa `video armar` en las escenas con `imagen`: la imagen de apoyo se dibuja
centrada desde 60 px del borde superior, hasta 972×1056 px, completa y sin
deformar, y la caja se escala para caber entre 40 px por debajo de la imagen y
los subtítulos, centrada en horizontal. Sin `caja` se usa el lienzo completo de
la pose. El personaje puede salirse de su caja: la pose se dibuja entera. Las
escenas sin `imagen` no cambian. Si la forma de la `caja` no es válida,
`video armar` falla y pide ejecutar `atta-video personaje validar`. La comprobación
de límites solo se hace si se puede leer el tamaño de la pose.

`personaje hoja` añade, si alguna pose tiene `reposo`, una columna `reposo`
con la celda `triste · reposo`; las poses sin `reposo` la dejan vacía.

## Crear la pose espejada

```
atta-video personaje espejo personajes/luna frente frente-izq
```

Crea `poses/frente-izq.svg`, la pose `frente` invertida en horizontal, la añade
al final de `poses` en `personaje.json` e imprime `Pose frente-izq creada como
espejo de frente`. En la pose nueva, `boca.x`, `ojos.x` y `caja.x` se
recalculan como espejo sobre el ancho de la imagen (en una imagen de 1080 px,
`boca.x` 400 pasa a 680) y los demás campos se copian; el resultado pasa
`personaje validar`. El SVG nuevo incrusta la imagen de origen (SVG o PNG) como
`data:`, sin convertirla, así que no depende de ningún archivo externo y se ve
en `personaje hoja` y `video armar`. Las bocas y los ojos cerrados se copian sin invertir. Si la pose
origen no existe (`No existe la pose frente en ana`) o la nueva ya existe
(`Ya existe la pose frente-izq en ana`), termina con código 1 y no cambia nada.

## Crear una variante de una pose

```
atta-video personaje variante personajes/ana frente frente-2 \
  --zona "2385,1720 2600,1720 3180,1130 3180,690" --pivote 2452,1650 --grados -10
```

Crea `poses/frente-2.svg`: la pose `frente` con lo que está dentro del polígono
`--zona` girado `--grados` (de -90 a 90; negativo es antihorario) alrededor de
`--pivote`, y el resto sin cambios. Después agrega la pose a `personaje.json`
con los mismos campos que la base (`boca`, `ojos`, `caja`…), así que
`personaje validar` la acepta. Imprime
`Pose frente-2 creada desde frente (zona girada -10°)`.

- Sirve con poses SVG y PNG. La base queda dentro del SVG nuevo: una base SVG
  se incluye tal cual y una base PNG se incrusta como datos (`data:`), sin
  copiar el archivo a `poses/`. Así la pose se ve en la hoja y en el video,
  que muestran las poses como imagen y no cargan archivos externos. El SVG
  nuevo pesa un poco más que el PNG.
- La zona lleva de 3 a 100 puntos `x,y` (decimales permitidos). Solo gira: no
  mueve ni escala, y no suaviza la unión.
- El contorno de la zona girada queda dibujado con un trazo verde discontinuo,
  como las marcas de la hoja (marca visible en el borde).
- `personaje.json` se reescribe con sangría de 2 espacios: los datos no
  cambian, pero el formato del archivo puede cambiar.
- Si algo falla (pose inexistente, nombre repetido, menos de 3 puntos, grados
  fuera de rango…) sale con código 1 y no escribe nada.

## Ordenar la hoja

```
atta-video personaje hoja personajes/luna [--pose NOMBRE] [--marcas]
```

Escribe `hoja.html` en la carpeta del personaje: una cuadrícula con una fila
por pose y una columna por boca (`r A E I O U mbp FV L S`), más «ojos
cerrados» y, si alguna pose tiene `reposo`, «reposo». Los encabezados nombran
la pose y la boca. Todas las celdas miden 240 px de alto, escalan la pose sin
deformarla y tienen borde y fondo de cuadros para ver la transparencia. Una
celda sin imagen (pose con `"parpadea": false` o sin `reposo`) queda vacía.
Cada celda de boca y de ojos cerrados usa la imagen de la pose si la define
(`bocas`, `ojos_cerrados`) y la del personaje si no.
Las celdas miden como máximo 960 px de ancho: una pose más ancha que 4:1 se
reduce entera (pose, boca y marcas) hasta caber, y queda centrada en la celda.
Los encabezados de pose y de boca se quedan visibles al desplazarse.

- `--pose NOMBRE`: incluye solo la pose con ese nombre exacto.
- `--marcas`: dibuja una cruz en el punto `boca` y otra en el punto `ojos` de
  cada celda, para ver si una boca quedó desalineada o fuera de la cara. En las
  poses con `caja` dibuja también el borde de esa caja.

Si no se puede leer el tamaño de la imagen de una pose (SVG sin `width`,
`height` ni `viewBox`, o PNG roto), sus celdas lo avisan: «Tamaño de la pose
desconocido: la boca y las marcas pueden no estar alineadas.» Lo que quede
fuera del recuadro de la pose no se ve en la celda: una boca o una marca que
falta en la celda está fuera de la imagen de la pose.
