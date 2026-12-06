# 94-no-duplicar-la-puntuacion
Issue: #94 «No duplicar la puntuación en las correcciones de subtítulos»
Enlace: https://github.com/esneyder/atta-video/issues/94
PR: https://github.com/esneyder/atta-video/pull/99
Estado: approve · Riesgo: medium · Rondas: 1 · Costo: USD 2.93
Modelos: haiku, sonnet, opus

## Issue
> ## Contexto Las correcciones de subtítulos conservan la puntuación de la palabra reconocida. Si la corrección ya incluye esa puntuación, se duplica: con `{"Eres": "¿Eres"}` y la palabra reconocida «¿Eres», el subtítulo muestra «¿¿Eres». Como la transcripción cambia de una vez a otra, la misma corre…

## Enfoque
Hacer que una corrección de subtítulos no duplique los signos de puntuación que la palabra reconocida ya trae en el mismo borde. La corrección `"Eres": "¿Eres"` debe dar «¿Eres» con cualquier transcripción de «Eres» o «¿Eres».

## Archivos
- atta_video/video_armar.py
- tests/test_video_armar.py
- README.md

## Hallazgos confirmados
- [minor] README.md:213 — el criterio 7 pedía reemplazar la frase «conserva su puntuación» por la regla, pero sigue ahí (y `build.md` afirma que ya no está); la …
- [minor] atta_video/video_armar.py:386-396 — el tramo derecho de una coincidencia puede solaparse con el inicio de la siguiente (ambas pegadas a signos) si el v…
- [minor] README.md:211 — el punto 7 pedía reemplazar la frase «conserva su puntuación» y sigue ahí («y conserva su puntuación: «Yata.» pasa a «Atta.»»); queda r…
- [minor] atta_video/video_armar.py:388-395 — la comparación usa el tramo completo de signos pegado a la coincidencia: con la palabra «(¿Eres» o «Eres?!» y los v…
- [minor] atta_video/video_armar.py:392-400 — el spec (punto 5) habla del tramo completo, pero la implementación descarta solo la parte más larga que la correcci…
- +2 más

## Hallazgos refutados
—

## Decisión
APPROVE: La Reina aprueba: el filtro pasó, las revisiones pasaron y el cambio se queda en su alcance.

## Escalado
Desde: approve
Respuesta: si acepto, haz el cambio
