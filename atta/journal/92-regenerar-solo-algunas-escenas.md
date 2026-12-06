# 92-regenerar-solo-algunas-escenas
Issue: #92 «Regenerar solo algunas escenas con video voz --escena»
Enlace: https://github.com/esneyder/atta-video/issues/92
PR: https://github.com/esneyder/atta-video/pull/97
Estado: approve · Riesgo: medium · Rondas: 0 · Costo: USD 1.72
Modelos: haiku, sonnet

## Issue
> ## Contexto `atta-video video voz` regenera siempre todas las escenas. Si falla una (por ejemplo, un corte de red con ElevenLabs) o solo hay que corregir una frase, hay que pagar de nuevo la voz de todas. Queremos regenerar solo las escenas indicadas. ## Criterios de aceptación 1. `atta-video video…

## Enfoque
Añade `--escena N` (repetible) a `video voz` para regenerar solo las escenas indicadas y no pagar de nuevo la voz de todas.

## Archivos
- atta_video/cli.py
- atta_video/video_voz.py
- tests/test_video_voz.py
- tests/test_cli.py
- README.md
- GUIA.md

## Hallazgos confirmados
- [minor] atta_video/video_voz.py:553 — el parámetro `escenas` se copia a `escenas_pedidas` y luego `escenas` se reasigna con las escenas del guion, lo que oblig…
- [minor] atta_video/cli.py:575 — la ayuda de `--escena` no dice que un número inexistente se rechaza antes de generar nada; ya está en README.md y GUIA.md, por …

## Hallazgos refutados
—

## Decisión
APPROVE: La Reina aprueba: el filtro pasó, las revisiones pasaron y el cambio se queda en su alcance.

## Escalado
—
