## checklist-escritura-atomica-todo-camino-lee
Regla: checklist de escritura atómica: todo camino que lee datos después de validarlos debe revalidarlos o usar la misma lectura, y toda operación de metadatos (`chmod`, `utime`) que no cambia el contenido no debe poder abortar la escritura; mecánico: un test que hace fallar cada llamada de `os` del camin…
Casos:
- 4-ver-el-personaje-completo: atta_video/hoja.py
Veces: 1
Actualizada: 2026-12-04
