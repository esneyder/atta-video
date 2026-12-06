# 90-elegir-el-lado-del
Issue: #90 «Elegir el lado del personaje en formato horizontal»
Enlace: https://github.com/esneyder/atta-video/issues/90
PR: https://github.com/esneyder/atta-video/pull/103
Estado: approve · Riesgo: medium · Rondas: 0 · Costo: USD 3.97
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
- [minor] atta_video/video_armar.py:1623 — el `if fmt.lado and validar_lado(...) == "derecha":` mezcla la condición y la validación en una sola expresión, y es f…
- [minor] atta/journal/90-elegir-el-lado-del.md — el diff incluye la bitácora y un archivo de lección fuera de `FILES:`; son artefactos del job en `atta/**`, no …
- [minor] atta_video/cli.py:590-594 — el texto de ayuda de `video armar` dice que `formato` elige el tamaño, pero no menciona `lado_personaje`, que cambia la dis…
- +4 más

## Hallazgos refutados
—

## Decisión
APPROVE: La Reina aprueba: el filtro pasó, las revisiones pasaron y el cambio se queda en su alcance. El conflicto de GUIA.md con develop quedó resuelto conservando ambos cambios.
Handoff: El PR #103 quedó listo para tu revisión (riesgo medio): revísalo y mergéalo en develop. https://github.com/esneyder/atta-video/pull/103

## Escalado
—
