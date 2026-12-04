# atta-video

## Crear un video nuevo

```
atta-video video nuevo demo --personaje luna
```

Crea `videos/demo/` con `guion.md` (guion de ejemplo de 3 escenas) y
`config.json` (nombra al personaje elegido). El personaje debe existir en
`personajes/`; si no, el comando lo indica y no crea nada. El nombre del video
usa minúsculas, números, `-` y `_` (máximo 64 caracteres) y empieza por una
minúscula o un número. `--personaje` es el nombre exacto de la carpeta en
`personajes/` (distingue mayúsculas). Si `videos/demo/` ya existe, el comando
no la toca. Si una escritura falla, el comando borra lo que creó; si no puede
borrarlo, te dice qué carpeta quedó para que la borres a mano.
