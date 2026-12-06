# Guía paso a paso: tu video con un personaje que habla

Con `atta-video` haces un video en el que un personaje tuyo habla con voz,
mueve la boca al ritmo de lo que dice y lleva subtítulos por trozos de frase,
con la palabra que se dice resaltada. Por defecto es vertical (1080×1920,
formato de redes); con `formato` en `config.json` también puede ser
horizontal o cuadrado. Esta guía es para quien no programa: cada paso dice qué
escribir en la Terminal y qué deberías ver.

> **Cómo leer los comandos:** copia cada línea en la Terminal tal cual y pulsa
> Enter. Donde veas `luna` (el personaje) o `demo` (el video), puedes poner tus
> propios nombres en minúsculas, sin espacios ni tildes.

## El camino completo

| Paso | Qué haces | Cuánto tarda |
| --- | --- | --- |
| 0. Preparar | Instalar y comprobar el equipo (una sola vez) | 10–20 min |
| 1. Personaje | Crear el personaje a partir de lo que tengas | 15 min – 1 h |
| 2. Guion | Escribir lo que dirá, escena por escena | 10 min |
| 3. Voz | Generar la voz y el movimiento de la boca | 2 min |
| 4. Video | Armar y exportar el mp4 | 1 min |

## Paso 0. Preparar el equipo (una sola vez)

Necesitas una Mac con chip Apple. Si no te sientes cómodo con la Terminal,
pide ayuda solo para este paso.

1. Instala lo necesario desde la carpeta del proyecto:
   ```bash
   ./install.sh
   ```
2. Comprueba que todo está listo:
   ```bash
   atta-video doctor
   ```
   Debes ver `✓` en todas las líneas. Si alguna dice `✗`, debajo aparece el
   comando para instalarla: cópialo, ejecútalo y vuelve a correr `doctor`.
3. Guarda tus claves (se piden en tu cuenta de cada servicio). Pégalas solo en
   tu Terminal, nunca en un documento ni en un chat:
   ```bash
   export ELEVENLABS_API_KEY=tu-clave     # la voz del personaje
   export RECRAFT_API_KEY=tu-clave        # opcional: generar bocas con IA
   ```
4. Crea una carpeta de trabajo y entra en ella. Todo lo que hagas quedará ahí:
   ```bash
   mkdir -p ~/mis-videos && cd ~/mis-videos
   ```
   Dentro aparecerán dos carpetas: `personajes/` (tus personajes) y `videos/`
   (tus videos).

## Paso 1. El personaje

### Qué es un personaje para atta-video

Un personaje no es una sola imagen: son **piezas** que se superponen.

| Pieza | Qué es | Cuántas |
| --- | --- | --- |
| Pose | El cuerpo completo en una postura (de frente, saludando…) | 1 o más |
| Bocas | Una boca para cada sonido: `A E I O U`, `mbp` (labios cerrados), `FV`, `L`, `S`, `r` (reposo) y `silencio` | 11 |
| Ojos cerrados | Lo que se pone encima de los ojos al parpadear | 1 |
| Puntos | Dónde va la boca y dónde van los ojos en cada pose | 2 por pose |

Mientras el personaje habla, el video cambia la boca muchas veces por segundo
según el sonido. Por eso la pose se dibuja **sin boca**: la boca se pone encima.

### Empieza siempre con la base

```bash
atta-video personaje crear luna
```

Esto crea `personajes/luna/` con un personaje de ejemplo completo. Lo vas a ir
reemplazando pieza por pieza con las tuyas. En cualquier momento puedes verlo así:

```bash
atta-video personaje hoja personajes/luna --marcas
open personajes/luna/hoja.html
```

La hoja muestra cada pose con cada boca. Las cruces marcan dónde se colocan la
boca y los ojos.

### Elige tu camino según lo que tengas

| Tengo… | Camino |
| --- | --- |
| Un **vector** (SVG): logo, ilustración de diseñador | [A. Usar un vector](#a-usar-un-vector-svg) |
| Una **imagen** (PNG o JPG): dibujo escaneado, ilustración plana | [B. Convertir una imagen en vector](#b-convertir-una-imagen-en-vector) |
| Solo **imágenes de referencia** del estilo y quiero que una IA haga las bocas | [C. Bocas con Recraft](#c-bocas-con-recraft) |
| Las bocas ya dibujadas en una hoja | [D. Recortar una hoja de bocas](#d-recortar-una-hoja-de-bocas) |

Lo normal es combinar: la pose sale de A o B, y las bocas de C o D.

#### A. Usar un vector (SVG)

1. Pide o exporta la pose **sin boca**, en SVG. Si el video es vertical, lo
   ideal es un lienzo de 1080×1920 con el personaje ya ubicado y su fondo.
   Mejor aún: deja la pose con fondo transparente y pon el color en `"fondo"`
   de `config.json`; así, al moverse el personaje, no se ven esquinas.
2. Cópiala a `personajes/luna/poses/` (por ejemplo `frente.svg`).
3. Abre `personajes/luna/personaje.json` con un editor de texto y, en la pose,
   cambia `"archivo"` por la ruta de tu imagen (`"poses/frente.svg"`).
4. Sigue con [Ajustar los puntos](#ajustar-los-puntos-de-boca-y-ojos).

#### B. Convertir una imagen en vector

Las imágenes planas, de pocos colores, dan el mejor resultado. Indica los
colores exactos de tu dibujo (en formato `#rrggbb`):

```bash
atta-video personaje vectorizar dibujo.png --colores "#1a1918,#ff6b4a" --relleno "#ffffff" --salida personajes/luna/poses/frente.svg
```

- `--colores`: los colores de las líneas y rellenos del dibujo.
- `--relleno`: el color con que se pinta el interior del personaje (si no lo
  pones, queda transparente).

Debes ver `Vectorizado: personajes/luna/poses/frente.svg (2 colores)`. Abre el
SVG para revisarlo y sigue con el paso 3 del camino A.

#### C. Bocas con Recraft

Recraft aprende el estilo de tu personaje con 1 a 5 imágenes de referencia y
genera hojas de bocas en ese estilo. **Gasta créditos de Recraft:** unos 5 por
estilo y unos 50 por hoja.

1. Crea el estilo con tus referencias (PNG o JPG):
   ```bash
   atta-video personaje estilo personajes/luna ref1.png ref2.png ref3.png
   ```
2. Genera varias hojas: una sola rara vez trae las 10 bocas bien.
   ```bash
   atta-video personaje generar bocas personajes/luna --cantidad 3
   ```
3. Mira las figuras de cada hoja, numeradas:
   ```bash
   atta-video personaje bocas personajes/luna --ver personajes/luna/generado/bocas-1.svg
   open personajes/luna/generado/bocas-1.ver.html
   ```
   Repite con `bocas-2.svg` y `bocas-3.svg`.
4. Elige la mejor figura para cada sonido, con el formato `sonido=hoja:número`:
   ```bash
   atta-video personaje bocas personajes/luna --asignar A=bocas-1:3,E=bocas-1:2,I=bocas-2:1,O=bocas-2:5,U=bocas-3:5,mbp=bocas-1:6,FV=bocas-2:7,L=bocas-3:8,S=bocas-1:9,r=bocas-1:10
   ```
   Debes ver `10 bocas guardadas en personajes/luna/bocas`.

Si el personaje ya tenía un estilo y quieres otro, añade `--reemplazar` al
paso 1.

#### D. Recortar una hoja de bocas

Si un diseñador te entrega las bocas en un solo SVG, deben venir en **2 filas
de 5**, en este orden:

```
A    E    I    O    U
mbp  FV   L    S    r
```

```bash
atta-video personaje bocas personajes/luna hoja-bocas.svg
```

Si la hoja no tiene ese orden verás `La hoja no tiene 2 filas de 5 bocas` y no
se cambia nada. Con `--color-linea "#1a1918"` todas las bocas quedan con el
mismo color de línea.

### Ajustar los puntos de boca y ojos

En `personaje.json`, cada pose tiene dos puntos en píxeles de su imagen:
`"boca": {"x": …, "y": …}` y `"ojos": {"x": …, "y": …}`. El **centro** de la
imagen de la boca se coloca en el punto `boca`.

1. Abre la hoja con las cruces: `atta-video personaje hoja personajes/luna --marcas`.
2. Si la boca queda corrida, cambia `x` (izquierda/derecha) o `y`
   (arriba/abajo) y vuelve a generar la hoja.
3. Si la boca se ve grande o pequeña en una pose, añade `"escala": 0.85` (o el
   número que necesites) dentro de `"boca"`.

Opciones útiles por pose:

| Quieres… | Añade en la pose |
| --- | --- |
| Que no parpadee (personaje sin ojos, o con los ojos ya cerrados) | `"parpadea": false` |
| Una boca quieta propia de esa pose | `"reposo": "bocas/mi-boca-quieta.svg"` |

> **Personaje sin cara:** la "boca" no tiene que ser una boca. Puede ser
> cualquier pieza que se mueva al hablar: antenas, orejas, un brillo. Así se hizo
> la hormiga de Atta, que habla con las antenas.

### Crear la pose espejada

¿Necesitas que el personaje mire o señale al otro lado? No la dibujes de nuevo:

```bash
atta-video personaje espejo personajes/luna frente frente-izq
```

Debes ver `Pose frente-izq creada como espejo de frente`. Se crea
`poses/frente-izq.svg` y la pose se añade a `personaje.json` con la boca, los
ojos y la caja ya colocados al otro lado. Si el nombre ya existe, o la pose de
origen no existe, el comando lo dice y no cambia nada.

### Revisa antes de seguir

```bash
atta-video personaje validar personajes/luna
```

Debes ver `Personaje válido: luna (… poses, 10 bocas)`. Si falta algo, el
mensaje dice exactamente qué pieza y en qué archivo.

## Paso 2. El video y el guion

```bash
atta-video video nuevo demo --personaje luna
```

Se crea `videos/demo/` con dos archivos que vas a editar:

**`guion.md`**: lo que dice el personaje, separado en escenas. Respeta los
títulos `## Escena 1`, `## Escena 2`… en orden:

```markdown
## Escena 1

Hola, soy Luna. Hoy te cuento cómo funciona nuestra tienda.

## Escena 2

Eliges el producto, pagas en línea y te llega a casa.
```

Consejos: frases cortas, 3 a 6 escenas, unos 10 segundos por escena.

**`config.json`**: los ajustes del video.

```json
{
  "personaje": "luna",
  "voz": "id-de-la-voz-de-elevenlabs",
  "color_acento": "#7CC283"
}
```

| Campo | Qué es |
| --- | --- |
| `personaje` | La carpeta del personaje en `personajes/` |
| `voz` | El id de la voz en ElevenLabs (en ElevenLabs: tu voz → *Copy voice ID*). Si no lo pones, se usa la voz del personaje |
| `color_acento` | El color con que se resalta la palabra que se está diciendo |
| `velocidad` | Opcional. El ritmo de la voz de ElevenLabs en este video: un número entre `0.7` (más lenta) y `1.2` (más rápida); `1` es la normal. La voz local la ignora. Si la cambias, repite `voz`, `bocas`, `armar` y `render` |
| `formato` | Opcional. El tamaño del video: `"vertical"` (por defecto, 1080×1920, sale como `out/<nombre>.mp4`), `"horizontal"` (1920×1080, el personaje a la izquierda, la imagen de apoyo a la derecha y los subtítulos abajo, sale como `out/<nombre>-horizontal.mp4`) o `"cuadrado"` (1080×1080, sale como `out/<nombre>-cuadrado.mp4`). Cualquier otro valor es un error: `formato de config.json debe ser "vertical", "horizontal" o "cuadrado"`. En horizontal y cuadrado cada trozo de subtítulo admite como mucho 28 caracteres: una corrección más larga hace fallar `armar` con un error que nombra la escena. Después de cambiarlo, repite `armar` y `render` |
| `fondo` | Opcional. El color del cuadro detrás del personaje (`#RGB` o `#RRGGBB`); si falta, `#1a1a1a`. Úsalo con una pose transparente. Un valor no válido es un error |
| `color_subtitulos` | Opcional. El color del texto de los subtítulos (`#RGB` o `#RRGGBB`); si falta, blanco. Con un color oscuro el contorno pasa a blanco; con uno claro sigue oscuro. Úsalo con un `fondo` claro. Un valor no válido es un error |
| `apoyo_ancho` | Opcional. El ancho máximo, en píxeles, de la imagen de apoyo (`"imagen"` de una escena): un número entero entre 880 y 1200, solo con `"formato": "horizontal"`. Sirve para que las capturas se vean más grandes: el personaje se dibuja más pequeño en el espacio que queda a la izquierda. La imagen no se deforma y su alto nunca pasa de los subtítulos (una captura 16:10 deja de crecer hacia los 1184 px). Si falta, 880. Otro valor o otro formato es un error: `apoyo_ancho de config.json debe ser un número entero entre 880 y 1200 (solo con "formato": "horizontal")` |
| `movimiento` | Opcional. `true` (por defecto) hace que el personaje respire, se balancee y rebote al empezar cada trozo de subtítulo; `false` lo deja quieto, como antes. Cualquier otro valor es un error: usa `true` o `false`, o quita la clave |
| `bocas` | Opcional. `"texto"` (por defecto) deduce las bocas del texto; `"audio"` las calcula del audio con Rhubarb (`rhubarb` opcional: en el PATH o en `ATTA_RHUBARB`, versión 1.14.0 desde https://github.com/DanielSWolf/rhubarb-lip-sync/releases; necesita también `ffmpeg`). Sin `rhubarb` verás `Falta rhubarb: …`; cualquier otro valor da `bocas de config.json debe ser "texto" o "audio"`. Si la cambias, repite `bocas`, `armar` y `render` |
| `apertura_por_volumen` | Opcional. `true` (por defecto) abre la boca más o menos según el volumen de la voz de cada escena (entre el 85 % y el 115 % de alto; no afecta a `mbp`, `silencio`, `r` ni al reposo de la pose); `false` deja las bocas como antes. Cualquier otro valor es un error: usa `true` o `false`, o quita la clave |
| `lado_personaje` | Opcional. Solo afecta al formato `"horizontal"`: `"izquierda"` (por defecto) pone el personaje en la mitad izquierda y la imagen de apoyo en la derecha; `"derecha"` los invierte. En vertical y cuadrado se ignora. Cualquier otro valor es un error: `lado_personaje de config.json debe ser "izquierda" o "derecha"`. Después de cambiarlo, repite `armar` y `render` |
| `reducir_ruido` | Opcional. `true` limpia el ruido de fondo del audio al ejecutar `video render` (útil si la voz de ElevenLabs trae ruido en las pausas); `false` o sin la clave (por defecto) no lo toca. No cambia los mp3 de `voz/`. Cualquier otro valor es un error: usa `true` o `false`, o quita la clave |
| `correcciones` | Opcional. Las palabras que la voz escribe mal, con la palabra mal escrita como clave (una sola palabra, sin espacios) y la corrección como texto, por ejemplo `{"Yata": "Atta"}`. Una clave con espacios no cambia nada. Se aplican al armar el video y no cambian los archivos de `voz/`. Si dos claves coinciden con la misma palabra, gana la más larga. Un valor vacío (`""`) borra la palabra del subtítulo sin mover los tiempos de las demás. En vertical, una corrección de más de 28 caracteres ocupa sola un trozo y puede salir cortada; en horizontal y cuadrado `armar` falla con un error, que se resuelve acortando la corrección o el guion, o usando `"formato": "vertical"` |
| `escenas` | Opcional. La pose (`"pose"`), el gesto (`"gesto"`, poses que alternan) y la imagen de apoyo (`"imagen"`) de cada escena, por número de escena. Una escena usa `"pose"` o `"gesto"`, no ambos. Las escenas sin entrada usan la primera pose del personaje y no muestran imagen |

Por ejemplo, para que la escena 3 use la pose `saluda`:

```json
{ "personaje": "luna", "escenas": { "3": { "pose": "saluda" } } }
```

Para enseñar una imagen en una escena, añade `imagen`. La ruta es relativa a la
carpeta del video y el formato puede ser PNG, JPG o SVG. `video armar` la copia
al video y la dibuja grande, centrada y completa desde 60 px del borde superior
(hasta 972×1056 px). El personaje se reduce para caber entre la imagen y los
subtítulos. Si la pose tiene una `caja` en `personaje.json` (la zona de la pose
donde está el personaje), solo se ajusta esa zona. Se puede combinar con `pose`
en la misma escena:

```json
{ "personaje": "luna", "escenas": { "2": { "imagen": "apoyo/bandeja.png" } } }
```

Para que el personaje alterne poses dentro de una escena, usa `gesto` en lugar
de `pose`. `"gesto"` es una lista de al menos 2 poses que alternan en orden (la
última vuelve a la primera). `"cada"` son los segundos que dura cada pose, de
`0.1` a `2` (`0.5` si lo omites). No se combina con `"pose"` en la misma
escena; sí con `"imagen"`:

```json
{ "personaje": "luna", "escenas": { "1": { "gesto": ["saluda", "saluda-2"], "cada": 0.4 } } }
```

## Paso 3. La voz y el movimiento de la boca

```bash
atta-video video voz videos/demo
atta-video video bocas videos/demo
```

Debes ver `Voz: ElevenLabs (…) — 3 escenas` y `Bocas: 3 escenas`. Sin clave de
ElevenLabs se usa la voz del Mac.

Para que la boca siga el audio y no el texto, pon `"bocas": "audio"` en
`config.json` e instala `rhubarb` (opcional, versión 1.14.0 desde
https://github.com/DanielSWolf/rhubarb-lip-sync/releases; déjalo en el PATH o
define `ATTA_RHUBARB`). Este modo también necesita `ffmpeg`. Si falta
`rhubarb` verás `Falta rhubarb: …` y no se escribe nada; si `bocas` no es
`"texto"` ni `"audio"`, verás `bocas de config.json debe ser "texto" o "audio"`.

- Si un nombre se pronuncia mal, escríbelo como se dice en `guion.md` (por
  ejemplo `Áta`) y repite este paso.
- Si aparece `Escena 2: la voz dice 82% del guion`, escucha esa escena: la voz
  se saltó o cambió palabras.
- Cada vez que cambies el guion o la voz, repite este paso y el siguiente.
- Si solo cambiaste algunas escenas, regenera solo esas y no pagues la voz de
  todas: `atta-video video voz videos/demo --escena 2` o
  `atta-video video voz videos/demo --escena 2 --escena 5`. Debes ver
  `Voz: ElevenLabs (…) — 1 escena` (o `2 escenas`). Si la escena no existe
  (`La escena 9 no existe en guion.md: usa un número entre 1 y 6`), el comando
  termina sin generar nada.

## Paso 4. Armar y exportar

```bash
atta-video video armar videos/demo
atta-video video render videos/demo
open videos/demo/out/demo.mp4
```

Debes ver `Video listo: videos/demo/out/demo.mp4 (… s)`.

## Si algo sale mal

Cada mensaje de error dice qué hacer. Los más comunes:

| Ves… | Haz esto |
| --- | --- |
| `✗` en `atta-video doctor` | Ejecuta el comando que aparece debajo y repite `doctor` |
| `command not found: atta-video` | Falta instalarlo: vuelve al paso 0 |
| `Falta la voz. Ejecuta: …` | Corre el paso 3 (`video voz`) |
| `Falta la sincronía labial. Ejecuta: …` | Corre `atta-video video bocas videos/demo` |
| `Falta armar el video. Ejecuta: …` | Corre `atta-video video armar videos/demo` |
| `La hoja no tiene 2 filas de 5 bocas…` | La hoja no sirve tal cual: usa `--ver` y `--asignar` (camino C) |
| `El personaje luna no tiene estilo de Recraft…` | Crea el estilo (camino C, paso 1) |
| La boca aparece fuera de la cara | Ajusta los puntos (paso 1) y repite los pasos 3 y 4 |
| Un subtítulo sale mal escrito | Es lo que entendió el reconocimiento de voz: escribe la palabra más clara en el guion y repite el paso 3 |

## Costos

| Servicio | Qué cobra | Aproximado |
| --- | --- | --- |
| ElevenLabs | Cada vez que generas la voz (paso 3) | Según los caracteres del guion |
| Recraft | Crear un estilo | ~5 créditos |
| Recraft | Cada hoja de bocas o manos | ~50 créditos |

Armar y exportar el video (paso 4) no cuesta nada: puedes repetirlo cuantas
veces quieras.

## Lo que todavía no hace

- Solo español y solo Mac.

Para el detalle técnico de cada comando, mira el [README](README.md).
