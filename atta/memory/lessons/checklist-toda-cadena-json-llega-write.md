## checklist-toda-cadena-json-llega-write
Regla: checklist «toda cadena de JSON que llega a un write se prueba con NUL, surrogate suelto (`\ud800`), vacía, tipo equivocado y números no finitos; cada entrada pasa por el test de "sin traceback" y de código de salida». Mecánico: un test parametrizado sobre todos los campos de texto y numéricos del J…
Casos:
- 4-ver-el-personaje-completo: atta_video/hoja.py
Veces: 1
Actualizada: 2026-12-04
