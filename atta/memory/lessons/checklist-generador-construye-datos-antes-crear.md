## checklist-generador-construye-datos-antes-crear
Regla: checklist «un generador que construye datos antes de crear archivos no deja carpetas a medias: todo lo que puede fallar por datos se calcula antes del primer `mkdir`»; regla mecánica: test que parche el generador para lanzar una excepción no-OSError y compruebe que no queda ningún residuo.
Casos:
- 34-dibujar-el-personaje-de: atta_video/ejemplo.py
Veces: 1
Actualizada: 2026-12-04
