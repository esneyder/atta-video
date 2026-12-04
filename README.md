# atta-video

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

- Con `ELEVENLABS_API_KEY` en el entorno usa ElevenLabs (modelo multilingüe)
  e imprime `Voz: ElevenLabs (<id>) — 3 escenas`. `motor` vale `elevenlabs`.
- Sin `ELEVENLABS_API_KEY` (o vacía) usa la voz local de macOS (`say`, voz
  Paulina o Mónica) convertida a mp3 e imprime
  `Voz: respaldo local (sin ELEVENLABS_API_KEY)`. `motor` vale `local`.

La voz es un id de voz de ElevenLabs (letras, números, `-` o `_`, máximo 64),
no un archivo. Se define en `personajes/<nombre>/personaje.json` como `"voz"`;
si `config.json` del video tiene `"voz"`, se usa esa. La clave solo se lee del
entorno: nunca se escribe en archivos ni se muestra en la salida o los errores.

Los tiempos por palabra salen de whisper.cpp. Si en una escena se reconoce
menos del 90 % del guion, avisa (`Escena 2: la voz dice 82% del guion`) y
sigue. Herramientas externas (el comando no las instala):

- `whisper-cli`: `brew install whisper-cpp`.
- Modelo small de whisper: `modelos/ggml-small.bin`, o la ruta en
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
