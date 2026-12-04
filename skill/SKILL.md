---
name: atta-video
description: Usa esta skill cuando el usuario pida crear un personaje, cambiar una boca o una mano de un personaje, o hacer un video con un personaje (por ejemplo «crea un personaje», «cambia su boca A», «hazme un video con luna»). Resuelve todo ejecutando comandos atta-video.
---

# atta-video

Esta skill guía el flujo completo de atta-video: crear un personaje, ajustar
sus bocas y manos, y producir un video con voz. Todo el trabajo se hace
usando solo comandos `atta-video`, ejecutados desde la carpeta del proyecto.
No escribas
código de dibujo ni scripts propios: si falta algo, busca el comando que lo
cubre (`atta-video --help`, `atta-video personaje --help`,
`atta-video video --help`) o dile al usuario qué falta.

Habla con el usuario en español neutro (tú). Antes de empezar, si algo falla
sin explicación, ejecuta `atta-video doctor`: indica qué dependencia falta y
cómo instalarla.

## Comandos que cuestan créditos

`atta-video personaje estilo` y `atta-video personaje generar` llaman a
Recraft, necesitan la variable `RECRAFT_API_KEY` y cuestan créditos. Antes de
ejecutar cualquiera de los dos, avisa al usuario de que va a gastar créditos
y espera su confirmación. Nunca los repitas por tu cuenta.

## Flujo del personaje

Primero crea la carpeta del personaje si no existe:
`atta-video personaje crear <nombre>`. Consulta los que hay con
`atta-video personaje listar`.

1. **Estilo.** Crea el estilo con imágenes de referencia:
   `atta-video personaje estilo <personaje> <imagen>... [--reemplazar]`.
   Cuesta créditos: avisa al usuario antes de ejecutarlo.
2. **Generar.** Genera dibujos de bocas o de manos con ese estilo:
   `atta-video personaje generar bocas <personaje> [--cantidad N]` o
   `atta-video personaje generar manos <personaje> [--cantidad N]`.
   Cuesta créditos: avisa al usuario antes de ejecutarlo.
3. **Bocas.** Carga las bocas desde una hoja SVG con
   `atta-video personaje bocas <personaje> <hoja.svg>`. Para mirar una hoja
   usa `--ver HOJA`; para elegir qué figura es cada boca usa
   `--asignar NOMBRE=hoja:figura,...`; para cambiar el color del trazo usa
   `--color-linea`. Así se resuelve «cambia su boca A».
4. **Vectorizar.** Convierte un dibujo en SVG con
   `atta-video personaje vectorizar <dibujo> --colores HEX,HEX --salida SVG [--relleno HEX]`.
5. **Validar.** Comprueba que el personaje está completo y bien formado:
   `atta-video personaje validar <ruta>`. Corrige lo que indique y vuelve a
   validar.
6. **Hoja.** Genera la hoja para revisar el resultado a simple vista:
   `atta-video personaje hoja <ruta> [--pose NOMBRE] [--marcas]`.

## Flujo del video

7. **Video nuevo.** Crea la carpeta del video con el personaje elegido:
   `atta-video video nuevo <nombre> --personaje <NOMBRE>`. Edita el guion
   (`guion.md`) con lo que pida el usuario.
8. **Voz.** Genera la voz y los tiempos de cada escena:
   `atta-video video voz <carpeta>`.
9. **Bocas.** Calcula las bocas de cada escena a partir de la voz:
   `atta-video video bocas <carpeta>`.
10. **Armar.** Arma la composición del video:
    `atta-video video armar <carpeta>`.
11. **Render.** Produce el video final:
    `atta-video video render <carpeta>`.

Ejecuta los pasos en ese orden y revisa la salida de cada comando antes de
pasar al siguiente. Si un comando falla, lee el mensaje: dice qué corregir y
da el comando de ejemplo. Al terminar, dile al usuario dónde quedó el
resultado.
