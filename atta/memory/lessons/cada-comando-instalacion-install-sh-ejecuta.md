## cada-comando-instalacion-install-sh-ejecuta
Regla: cada comando de instalación que `install.sh` ejecuta se prueba de extremo a extremo desde un entorno vacío; el test de `install.sh` cubre la combinación de dependencias parciales (binario y datos ausentes) y exige que la segunda ejecución de `doctor` salga en verde
Casos:
- 11-verificar-el-entorno-e: atta_video/doctor.py, install.sh
Veces: 1
Actualizada: 2026-12-04
