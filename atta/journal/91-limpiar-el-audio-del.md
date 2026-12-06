# 91-limpiar-el-audio-del
Issue: #91 «Limpiar el audio del mp4 y reducir el ruido de la voz»
Enlace: https://github.com/esneyder/atta-video/issues/91
PR: https://github.com/esneyder/atta-video/pull/98
Estado: approve · Riesgo: medium · Rondas: 0 · Costo: USD 2.82
Modelos: haiku, sonnet

## Issue
> ## Contexto El audio del mp4 que exporta `video render` sale a 96 kHz y unos 123 kbps, y la normalización de volumen en una sola pasada sube también el ruido de fondo de la voz. Algunas voces de ElevenLabs traen un ruido de fondo audible en las pausas. Queremos un audio más limpio y, cuando haga fa…

## Enfoque
`video render` exporta el audio en AAC a 48 kHz y 192 kbps, con el volumen normalizado en dos pasadas. Además acepta `"reducir_ruido": true` en `config.json` para limpiar el ruido de fondo (apagado por defecto).

## Archivos
- atta_video/video_render.py
- tests/test_video_render.py
- README.md
- GUIA.md

## Hallazgos confirmados
- [minor] tests/test_video_render.py:425 — `test_audio_aac_48k_192k` ejecuta ffmpeg con sus propios argumentos, no los que arma `_exportar`, así que no fija el c…
- [minor] atta_video/video_render.py:119 — `float(datos[clave])` acepta `true`/`false` JSON (`float(True)` = 1.0) como medición válida — rechaza los `bool` antes…
- [minor] atta_video/video_render.py:127 — `config.json` ilegible o que no es objeto se trata como sin `reducir_ruido` en silencio (criterio 10, decisión de prod…

## Hallazgos refutados
—

## Decisión
APPROVE: La Reina aprueba: el filtro pasó, las revisiones pasaron y el cambio se queda en su alcance. El merge con origin/develop quedó limpio y conserva los dos cambios.

## Escalado
—
