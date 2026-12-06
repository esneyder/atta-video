## write-must-leave-partial-file-covers
Regla: a write that must leave no partial file covers every step up to and including close/flush, not only write(); test each step failing (open, write, flush/close, chmod)", and "after a paid external call, a post-publish step (chmod, remove of a temp) never turns success into an error
Casos:
- 25-generar-hojas-de-partes: atta_video/generar.py, atta_video/cli.py:78-82, 153
Veces: 1
Actualizada: 2026-12-04
