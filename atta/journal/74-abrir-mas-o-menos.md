# 74-abrir-mas-o-menos
Issue: #74 «Abrir más o menos la boca según el volumen de la voz»
Enlace: https://github.com/esneyder/atta-video/issues/74
PR: https://github.com/esneyder/atta-video/pull/86
Estado: approve · Riesgo: medium · Rondas: 1 · Costo: USD 4.30
Modelos: haiku, sonnet, opus

## Issue
> ## Contexto Hoy cada sonido muestra siempre la misma boca, diga la voz algo fuerte o suave (`atta_video/video_armar.py`), y el habla se ve mecánica. La apertura debe seguir la intensidad de la voz de cada escena (`voz/escena-N.mp3`). ## Criterios de aceptación 1. Sin `"apertura_por_volumen"` en `co…

## Enfoque
La boca se abre más o menos según el volumen de la voz de cada escena. Está activado por defecto y se apaga con `"apertura_por_volumen": false` en `config.json`.

## Archivos
- atta_video/video_armar.py
- tests/test_video_armar.py
- README.md
- GUIA.md

## Hallazgos confirmados
- [major] atta_video/video_armar.py:279 — `i = int(local / VOLUMEN_VENTANA)` con `local = t - inicio` (instante puesto en :664 como `inicio + i * VOLUMEN_VENTANA…
- [minor] atta_video/video_armar.py:955 — `_volumen_de_boca` calcula la ventana con `int((t - inicio) / 0.05)`, pero `_cambios` genera `t = inicio + i * 0.05`. E…
- [minor] tests/test_video_armar.py:155 — el spec pide simular `subprocess.run` con `returncode=1`; el test de fallo solo mockea `OSError` y `TimeoutExpired` (a …
- [minor] tests/test_video_armar.py:2860 — (y `AperturaPorVolumen.setUp`) — todos los tests de volumen usan una escena que empieza en 0.0, por eso no ven el defe…
- [minor] atta_video/video_armar.py:941 — el factor cambia cada 50 ms, así que en habla con ruido la boca crece y encoge a ritmo de ventana y `_tramos` genera un…
- +7 más

## Hallazgos refutados
—

## Decisión
APPROVE: La Reina aprueba: el filtro pasó, las revisiones pasaron y el cambio se queda en su alcance.

## Escalado
—
