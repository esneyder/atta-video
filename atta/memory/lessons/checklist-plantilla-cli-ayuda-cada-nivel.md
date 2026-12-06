## checklist-plantilla-cli-ayuda-cada-nivel
Regla: checklist de la plantilla de CLI: "la ayuda de cada nivel (grupo y subcomando) se revisa a 40 y 80 columnas, sin palabras partidas y con el mismo texto de uso que el metavar"; regla mecánica: un test que ejecuta `--help` de cada grupo y subcomando nuevo a `COLUMNS=40` y comprueba que ningún token d…
Casos:
- 22-recortar-una-hoja-de: atta_video/cli.py, tests/test_cli.py
Veces: 1
Actualizada: 2026-12-04
