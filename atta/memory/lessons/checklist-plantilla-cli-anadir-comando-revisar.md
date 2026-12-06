## checklist-plantilla-cli-anadir-comando-revisar
Regla: checklist de la plantilla de CLI: «al añadir un comando, revisar también la línea de uso del grupo padre (metavar) y, si un test la fija, dejar el cambio como deuda explícita en el PR». Regla mecánica: un test que compare la línea `uso:` de `<grupo> --help` con la lista de subcomandos registrados.
Casos:
- 22-recortar-una-hoja-de: tests/test_cli.py
Veces: 1
Actualizada: 2026-12-04
