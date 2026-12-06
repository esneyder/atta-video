## rollback-cleanup-falla-silencia-mensaje-describe
Regla: un rollback o cleanup que falla no se silencia: el mensaje describe el estado real en disco y hay un test que fuerza el fallo del cleanup
Casos:
- 5-crear-un-video-sin: atta_video/video_nuevo.py, tests/test_video_nuevo.py, atta_video/cli.py
Veces: 1
Actualizada: 2026-12-04
