## tocar-texto-ayuda-comprobar-columns-40
Regla: al tocar un texto de ayuda, comprobar con `COLUMNS=40` que ninguna ruta ni nombre de archivo se parte; fijarlo con un test que busque la ruta completa en la salida, no solo la longitud de línea.
Variantes:
- al tocar un texto de ayuda, comprobar con `COLUMNS=40` y `COLUMNS=80` que ninguna ruta se parte y fijarlo con un test que busque la ruta completa (ya aplicado en `test_help_mentions_rhubarb`).
Casos:
- 93-calcular-las-bocas-desde: tests/test_doctor.py:~139, atta_video/doctor.py
Veces: 1
Actualizada: 2026-12-06
