## invertir-lado-layout-anadir-checklist-render
Regla: al invertir un lado en un layout, añadir a la checklist de render animado un test simétrico de cada caja (pose, apoyo, cuerpo con movimiento) en cada combinación de lado y presencia de apoyo, y revisar los docstrings que citan la mitad concreta.
Variantes:
- al invertir un lado en un layout, la checklist de render animado exige un test de cada caja (pose, apoyo, cuerpo con movimiento) para cada combinación de lado y presencia de apoyo, y una revisión de los docstrings y textos de ayuda que citan la mitad concreta (`grep -rn "a la izquierda\|right half\…
Casos:
- 90-elegir-el-lado-del: atta_video/cli.py, atta_video/video_armar.py, tests/test_video_armar.py, GUIA.md
Veces: 1
Actualizada: 2026-12-06
