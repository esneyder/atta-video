## regla-mecanica-toda-llamada-subprocess-run
Regla: regla mecánica «toda llamada a `subprocess.run` y a `urlopen` fija `timeout` explícito y captura `TimeoutExpired`», comprobada por un test que recorre el módulo con `ast` o por una regla de lint (p. ej. ruff S113 y análogo para subprocess).
Variantes:
- regla mecánica «toda llamada a `subprocess.run` y a `urlopen` fija `timeout` explícito y captura `TimeoutExpired`», comprobada por un test que recorre el módulo con `ast`.
Casos:
- 6-generar-voz-y-tiempos: atta_video/video_voz.py
Veces: 1
Actualizada: 2026-12-04
