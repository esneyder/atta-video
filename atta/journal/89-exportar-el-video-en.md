# 89-exportar-el-video-en
Issue: #89 «Exportar el video en formato horizontal y cuadrado»
Enlace: https://github.com/esneyder/atta-video/issues/89
PR: https://github.com/esneyder/atta-video/pull/96
Estado: approve · Riesgo: medium · Rondas: 4 · Costo: USD 13.94
Modelos: haiku, sonnet, opus

## Issue
> ## Contexto Hoy `video armar` y `video render` solo producen videos verticales de 1080×1920. Para YouTube, presentaciones o LinkedIn hace falta el mismo video en horizontal (1920×1080) y en cuadrado …

## Enfoque
Elige el formato del video (vertical, horizontal o cuadrado) con `"formato"` en `config.json`. `video armar` y `video render` producen el tamaño y el nombre de mp4 que corresponden.

## Archivos
- atta_video/video_armar.py
- atta_video/video_render.py
- atta_video/cli.py
- +5 más

## Hallazgos confirmados
- [major] atta_video/video_armar.py:881 — el cuerpo gira ±1,5° (`BALANCEO = 1.5`, línea 123) alrededor de su base central (`_zona_de_pose` devuelve `_centro_x(fm…
- [major] /Users/esneyder/Documents/AI — Generator/atta-video/atta/jobs/89-exportar-el-video-en/round-2/build.md:21 — la ronda 1 pidió adjuntar al round las capt…
- +34 más

## Hallazgos refutados
—

## Decisión
APPROVE: La Reina aprueba: el filtro pasó, las revisiones pasaron y el cambio se queda en su alcance. El merge con develop quedó resuelto sin perder cambios.

## Escalado
Desde: review
Respuesta: # Conflicto al sincronizar con origin/develop Atta no pudo integrar origin/develop en atta/89-exportar-el-video-en: hay conflicto en - GUIA.md Qué hacer: en el worktree de la rama, corre `…
