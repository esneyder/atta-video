## checklist-codigo-plataforma-cada-llamada-api
Regla: checklist de código de plataforma: cada llamada a una API solo de Unix (`os.fchmod`, `os.getuid`, `os.geteuid`, `os.killpg`) va tras `hasattr` o se sustituye por la equivalente portable, y el test de CLI corre en la matriz de sistemas que declara `checks.json`; mecánico: un test que quite del módul…
Casos:
- 4-ver-el-personaje-completo: atta_video/hoja.py
Veces: 1
Actualizada: 2026-12-04
