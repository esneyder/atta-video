## checklist-cli-nuevo-cada-help-grupo
Regla: checklist de CLI nuevo: cada `--help` de grupo y de subcomando (no solo el del subcomando nuevo) se mide a 40 y 80 columnas con un test que falle si alguna línea supera el ancho; las listas de comandos en `metavar` se revisan con esa medida; y cualquier ruta o valor que se imprima como pista de cop…
Casos:
- 25-generar-hojas-de-partes: atta_video/cli.py, atta_video/generar.py
Veces: 1
Actualizada: 2026-12-04
