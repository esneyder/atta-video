# atta-video

## Requisitos y verificación del entorno

```
atta-video doctor
```

Comprueba, sin instalar ni cambiar nada, lo que necesita el pipeline e
imprime una línea por dependencia, en este orden: `✓ <nombre>` si está o
`✗ <nombre>` si falta, seguida en ese caso de `  Instalar: <comando>`.

| Nombre | Qué comprueba | Cómo instalarlo |
| --- | --- | --- |
| `node` | `node` en el PATH y `node --version` 22 o superior | `brew install node@22` |
| `ffmpeg` | `ffmpeg` en el PATH | `brew install ffmpeg` |
| `whisper` | `whisper-cli` en el PATH y el modelo small (`ATTA_WHISPER_MODEL` o `modelos/ggml-small.bin`) | `brew install whisper-cpp`; el modelo se descarga con `curl` en `modelos/`; si faltan los dos, una sola línea `Instalar:` los une con `&&` |
| `hyperframes` | `hyperframes` en el PATH | `npm install -g hyperframes` (supuesto: comando aún por confirmar) |
| `voz local` | `say` y la voz Paulina o Mónica en `say -v ?` | Ajustes del Sistema > Accesibilidad > Contenido hablado > Voz del sistema |
| `ELEVENLABS_API_KEY` | que la variable exista y no esté vacía (opcional) | `export ELEVENLABS_API_KEY=<tu clave>` |

La última línea es `Todo listo.` y el código de salida 0 cuando están las
cinco obligatorias; si falta alguna, `Faltan dependencias obligatorias: <n>.`
y código 1. `ELEVENLABS_API_KEY` es opcional (sin ella se usa la voz local) y
su valor nunca se muestra: `doctor` solo mira si existe.

### Instalar lo que falta (macOS)

```
./install.sh
```

Ejecuta `atta-video doctor` (debe estar en el PATH: `python3 -m pip install
-e .`), muestra los comandos de instalación de lo que falta y pide
confirmación (`¿Instalar? [s/N]`; solo `s` o `S` instala). Luego ejecuta cada
comando, se detiene en el primero que falle y vuelve a ejecutar `doctor`; sale
con su código. Los comandos `brew` necesitan Homebrew (https://brew.sh) y
`npm install -g hyperframes` necesita `npm` (viene con node); si falta,
`install.sh` lo dice y sale con 1. `brew install node@22` no siempre deja
`node` en el PATH: si `doctor` sigue marcando `✗ node`, ejecuta `brew link
--overwrite --force node@22` o añade su carpeta `bin` al PATH. Ejecútalo
desde la raíz del repositorio: el modelo de whisper se busca y se descarga en
`modelos/` relativo a la carpeta actual. Si lo interrumpes, vuelve a
ejecutarlo: `doctor` retoma lo que siga faltando. La
voz local y `ELEVENLABS_API_KEY` se muestran como pasos manuales. No usa
permisos de administrador ni toca la configuración del shell. Fuera de macOS
termina con «Por ahora solo se soporta macOS». `./install.sh --help` muestra
la ayuda.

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
