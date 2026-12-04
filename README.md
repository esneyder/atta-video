# atta-video

## Crear un video nuevo

```
atta-video video nuevo demo --personaje luna
```

Crea `videos/demo/` con `guion.md` (guion de ejemplo de 3 escenas) y
`config.json` (nombra al personaje elegido). El personaje debe existir en
`personajes/`; si no, el comando lo indica y no crea nada. El nombre del video
usa minúsculas, números, `-` y `_` (máximo 64 caracteres). Si `videos/demo/`
ya existe, el comando no la toca.
