## checklist-cli-nuevo-cada-error-uso
Regla: checklist de CLI nuevo: cada error de uso que venga de argparse (valor faltante, argumento obligatorio, opción desconocida) nombra la opción o el argumento concreto y da el comando de ejemplo, y tiene un test que fija ese texto exacto, no solo el prefijo `error:`.
Casos:
- 4-ver-el-personaje-completo: atta_video/cli.py, atta_video/hoja.py, tests/test_hoja.py
Veces: 1
Actualizada: 2026-12-04
