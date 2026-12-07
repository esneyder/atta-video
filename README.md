# atta-video

CLI que convierte un personaje 2D y un guion en un video con voz, sincronía
labial y subtítulos palabra por palabra. Salida: mp4 vertical (1080×1920),
horizontal (1920×1080) o cuadrado (1080×1080).

| Documento | Para qué |
| --- | --- |
| [GUIA.md](GUIA.md) | Recorrido paso a paso para quien no programa. |
| [docs/REFERENCIA.md](docs/REFERENCIA.md) | Comportamiento exacto de cada comando: salidas, errores y casos límite. |
| [skill/SKILL.md](skill/SKILL.md) | Skill para agentes (Claude Code). |

## Instalación (macOS)

Requisitos: macOS, Python 3.8+, [Homebrew](https://brew.sh).

```bash
python3 -m pip install -e .   # instala el comando atta-video
./install.sh                  # instala dependencias faltantes y la skill
atta-video doctor             # verifica: debe terminar en «Todo listo.» (código 0)
```

`install.sh` muestra lo que falta, pide confirmación (`s`) y no usa `sudo`.
También copia la skill a `~/.claude/skills/atta-video/`.

| Dependencia | Obligatoria | Instalación |
| --- | --- | --- |
| node ≥ 22 | Sí | `brew install node` |
| ffmpeg | Sí | `brew install ffmpeg` |
| whisper-cli + modelo small | Sí | `brew install whisper-cpp`; modelo en `~/.cache/atta-video/ggml-small.bin` (o `ATTA_WHISPER_MODEL`) |
| hyperframes | Sí | `npm install -g hyperframes@0.10.11` |
| Voz local (Paulina o Mónica) | Sí | Ajustes del Sistema > Accesibilidad > Contenido hablado |
| rhubarb 1.14.0 | No | Solo para `"bocas": "audio"`; en el PATH o en `ATTA_RHUBARB` |
| potrace | No | Solo para `personaje vectorizar`: `brew install potrace` |

### Variables de entorno

| Variable | Uso |
| --- | --- |
| `ELEVENLABS_API_KEY` | Voz con ElevenLabs. Sin ella se usa la voz local de macOS. |
| `RECRAFT_API_KEY` | `personaje estilo` y `personaje generar` (cuestan créditos). |
| `ATTA_WHISPER_MODEL` | Ruta alternativa del modelo de whisper. |
| `ATTA_RHUBARB` | Ruta del ejecutable de rhubarb. |

Las claves solo se leen del entorno; nunca se escriben ni se muestran.

## Uso rápido

Desde la raíz del proyecto:

```bash
atta-video personaje crear luna                  # personaje de ejemplo válido
atta-video video nuevo demo --personaje luna     # crea videos/demo/
# edita videos/demo/guion.md y videos/demo/config.json
atta-video video voz    videos/demo              # voz + tiempos por palabra
atta-video video bocas  videos/demo              # sincronía labial
atta-video video armar  videos/demo              # composición index.html
atta-video video render videos/demo              # mp4 en videos/demo/out/
```

Cada paso exige el anterior; si falta, el error indica el comando a ejecutar.

## Estructura de archivos

```
personajes/<nombre>/
  personaje.json     # nombre, poses, bocas (11 sonidos), ojos_cerrados, voz
  poses/ bocas/ ojos/
videos/<nombre>/
  guion.md           # una sección "## Escena N" por escena (1, 2, 3…)
  config.json        # personaje y opciones del video
  musica.*           # opcional: música de fondo
  voz/               # generado por "video voz" y "video bocas"
  index.html         # generado por "video armar"
  out/<nombre>.mp4   # generado por "video render"
```

Bocas del personaje: `r A E I O U mbp FV L S silencio`.

## Comandos

| Comando | Qué hace |
| --- | --- |
| `doctor` | Verifica dependencias sin instalar nada. |
| `personaje crear <nombre>` | Crea un personaje de ejemplo válido. |
| `personaje listar` | Lista personajes, poses y estado. |
| `personaje desde-svg <svg> --boca X,Y,ANCHO,ALTO --nombre N` | Crea un personaje desde un SVG con boca. |
| `personaje vectorizar <png> --colores HEX,HEX --salida <svg>` | Traza un PNG/JPG a SVG por colores. |
| `personaje validar <ruta>` | Valida el personaje e informa lo que falta. |
| `personaje hoja <ruta> [--pose N] [--marcas]` | Genera `hoja.html` para revisar poses y bocas. |
| `personaje bocas <ruta> <hoja.svg>` | Recorta una hoja de 10 bocas (`--ver`, `--asignar` para elegir entre varias). |
| `personaje espejo <ruta> <origen> <nueva>` | Crea una pose espejada. |
| `personaje variante <ruta> <base> <nueva> --zona … --pivote X,Y --grados N` | Crea una pose girando una zona. |
| `personaje estilo <ruta> <img…> [--reemplazar]` | Crea un estilo de Recraft. **Cuesta créditos.** |
| `personaje generar {bocas,manos} <ruta>` | Genera una hoja SVG con Recraft. **Cuesta créditos.** |
| `video nuevo <nombre> --personaje P` | Crea `videos/<nombre>/` con guion de ejemplo. |
| `video voz <carpeta> [--escena N]…` | Genera voz y tiempos (ElevenLabs gasta cuota por escena). |
| `video bocas <carpeta>` | Genera la línea de tiempo de bocas. |
| `video armar <carpeta>` | Genera `index.html` (personaje, subtítulos, música). |
| `video render <carpeta>` | Exporta el mp4 con audio normalizado. |

Ayuda de cualquier comando: `atta-video <grupo> <comando> --help`.

## Opciones de `config.json`

| Clave | Valores | Por defecto |
| --- | --- | --- |
| `personaje` | carpeta en `personajes/` | — |
| `formato` | `"vertical"`, `"horizontal"`, `"cuadrado"` | `"vertical"` |
| `lado_personaje` | `"izquierda"`, `"derecha"` (solo horizontal) | `"izquierda"` |
| `apoyo_ancho` | entero 880–1200 (solo horizontal) | 880 |
| `voz` | id de voz de ElevenLabs | el de `personaje.json` |
| `velocidad` | 0.7–1.2 | 1 |
| `pronunciacion` | `{"Atta": "Áta"}`: texto enviado a la voz | — |
| `correcciones` | `{"Yata": "Atta"}`: corrige subtítulos | — |
| `bocas` | `"texto"`, `"audio"` (requiere rhubarb) | `"texto"` |
| `color_acento` / `color_subtitulos` / `fondo` | `#RGB` o `#RRGGBB` | `#FFD400` / blanco / `#1a1a1a` |
| `movimiento` / `apertura_por_volumen` | `true`, `false` | `true` |
| `reducir_ruido` | `true`, `false` | `false` |
| `escenas` | `{"1": {"pose": …, "imagen": …, "gesto": […], "cada": 0.5}}` | — |

Un valor inválido detiene el comando con código 1 y un mensaje concreto, por
ejemplo: `lado_personaje de config.json debe ser "izquierda" o "derecha"`.
Subtítulos: hasta 28 caracteres por trozo. En vertical, una corrección más
larga puede salir cortada; en horizontal y cuadrado `video armar` falla con un
error, que se resuelve acortando la corrección o el guion, o usando
`"formato": "vertical"`.

Detalle de cada clave y del formato de poses (`boca`, `ojos`, `caja`,
`reposo`…): [docs/REFERENCIA.md](docs/REFERENCIA.md).

## Instrucciones para agentes LLM

1. Trabaja desde la raíz del repositorio y usa solo comandos `atta-video`; no
   escribas scripts ni código de dibujo propios.
2. Antes de empezar, o ante un fallo inexplicable, ejecuta `atta-video doctor`.
3. Sigue el orden: personaje (`crear` → `validar` → `hoja`) y video (`nuevo` →
   `voz` → `bocas` → `armar` → `render`).
4. Pide confirmación al usuario antes de `personaje estilo`, `personaje
   generar` (créditos de Recraft) o de repetir `video voz` con ElevenLabs
   (cuota). Para regenerar una escena usa `video voz --escena N`.
5. Tras editar `config.json`: si cambias `voz`, `velocidad` o `pronunciacion`,
   repite desde `video voz`; para lo demás basta `video armar` y `video render`.
6. Código de salida distinto de 0 = error; el mensaje dice qué corregir o qué
   comando ejecutar. No ignores avisos de cobertura de la voz.
7. Nunca imprimas ni guardes `ELEVENLABS_API_KEY` ni `RECRAFT_API_KEY`.
8. Ante dudas de comportamiento, consulta `--help` o
   [docs/REFERENCIA.md](docs/REFERENCIA.md).

## Desarrollo

```bash
python3 -m unittest discover tests
```
