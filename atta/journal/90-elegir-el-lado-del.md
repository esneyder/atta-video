# 90-elegir-el-lado-del
Issue: #90 «Elegir el lado del personaje en formato horizontal»
Enlace: https://github.com/esneyder/atta-video/issues/90
PR: https://github.com/esneyder/atta-video/pull/103
Estado: approve · Riesgo: medium · Rondas: 0 · Costo: USD 2.99
Modelos: haiku, sonnet

## Issue
> ## Contexto En el formato horizontal el personaje va siempre a la izquierda. Algunos videos se ven mejor con el personaje a la derecha (por ejemplo, si la imagen de apoyo tiene el contenido importante a la izquierda). Se elige por video en `config.json`. ## Criterios de aceptación 1. Con `"formato"…

## Enfoque
Elige en `config.json` el lado del personaje en formato horizontal: `"lado_personaje": "izquierda"` (por defecto) o `"derecha"`. Cualquier otro valor hace fallar `video armar` con un mensaje claro.

## Archivos
- atta_video/video_armar.py
- tests/test_video_armar.py
- README.md
- GUIA.md

## Hallazgos confirmados
- [minor] atta_video/video_armar.py:1623 — el `if fmt.lado and validar_lado(...) == "derecha"` mezcla validación y condición en una sola expresión, y el helper d…
- [minor] atta_video/video_armar.py:236 — `_centro_x` y `_centro_apoyo` repiten la condición `fmt.lado and fmt.derecha` — aceptable por ser dos líneas; sin acció…
- [minor] atta_video/cli.py:590-595 — el texto de ayuda de `video armar` describe el campo `formato` pero no menciona `lado_personaje`, que es un cambio de compo…
- [minor] atta_video/video_armar.py:911 — el docstring de `_apoyo` dice «in the right half for the horizontal format», que ya no es cierto con `fmt.derecha` — ca…
- [minor] tests/test_video_armar.py:3321 — la combinación «horizontal + derecha + sin imagen de apoyo + movimiento» solo se comprueba sin movimiento; los extremo…
- +2 más

## Hallazgos refutados
—

## Decisión
APPROVE: La Reina aprueba: el filtro pasó, las revisiones pasaron y el cambio se queda en su alcance. El conflicto de README.md con develop quedó resuelto conservando ambos cambios.

## Escalado
—
