## toda-ruta-leida-json-une-directorio
Regla: toda ruta leída de un JSON que se une a un directorio base pasa por un único helper `safe_join` que resuelve y rechaza `..`, absolutas y NUL; los mensajes de error de captura genérica no interpolan la excepción.
Variantes:
- toda ruta leída de un JSON que se une a un directorio base pasa por un único helper `safe_join` (resuelve, rechaza `..`, absolutas, NUL y salidas por enlaces), y los mensajes de captura genérica no interpolan la excepción.
Casos:
- 9-armar-el-video-con: atta_video/video_armar.py
Veces: 1
Actualizada: 2026-12-04
