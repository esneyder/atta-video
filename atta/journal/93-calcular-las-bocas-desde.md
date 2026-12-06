# 93-calcular-las-bocas-desde
Issue: #93 «Calcular las bocas desde el audio con Rhubarb»
Enlace: https://github.com/esneyder/atta-video/issues/93
PR: https://github.com/esneyder/atta-video/pull/101
Estado: approve · Riesgo: medium · Rondas: 1 · Costo: USD 4.95
Modelos: haiku, sonnet, opus

## Issue
> ## Contexto `video bocas` elige cada boca a partir del texto y los tiempos de las palabras, así que la boca no siempre coincide con el sonido real. Queremos la opción de calcular las bocas analizando el audio, con Rhubarb Lip Sync, que funciona en cualquier idioma. ## Criterios de aceptación 1. Con…

## Enfoque
`video bocas` puede calcular las bocas desde el audio con Rhubarb cuando `config.json` tiene `"bocas": "audio"`. Por defecto sigue usando el texto, y `doctor` lista `rhubarb` como dependencia opcional.

## Archivos
- atta_video/video_bocas.py
- atta_video/doctor.py
- tests/test_video_bocas.py
- tests/test_doctor.py
- README.md
- +1 más

## Hallazgos confirmados
- [minor] install.sh:83 — el archivo está fuera de `FILES:` del spec — el cambio es necesario (sin él `install.sh` ejecutaría la línea `Instalar:` de rhubarb com…
- [minor] atta_video/doctor.py:54-57 — con `COLUMNS=40` la ayuda de `doctor` parte el nombre de archivo `ggml-small.bin` entre «ggml-» y «small.bin» (en la base …
- [minor] atta_video/doctor.py:46 — la línea `Instalar:` de rhubarb es larga (unos 130 caracteres) y se parte en terminales estrechas; la URL va en una sola pala…
- +4 más

## Hallazgos refutados
—

## Decisión
APPROVE: La Reina aprueba: el filtro pasó, las revisiones pasaron y el cambio se queda en su alcance. El único archivo fuera de `FILES:` (`install.sh`) ya lo autorizaste.

## Escalado
Desde: approve
Respuesta: si dale, aprobado
