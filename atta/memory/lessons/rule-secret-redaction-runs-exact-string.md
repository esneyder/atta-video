## rule-secret-redaction-runs-exact-string
Regla: rule "secret redaction runs on the exact string that is printed, after every normalization and truncation", using one `redactar(texto, clave)` helper as the last step and a test that puts the secret at the truncation boundary.
Casos:
- 25-generar-hojas-de-partes: atta_video/generar.py
Veces: 1
Actualizada: 2026-12-04
