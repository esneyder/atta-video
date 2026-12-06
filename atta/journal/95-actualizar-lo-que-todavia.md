# 95-actualizar-lo-que-todavia
Issue: #95 «Actualizar «Lo que todavía no hace» de la guía»
Enlace: https://github.com/esneyder/atta-video/issues/95
PR: https://github.com/esneyder/atta-video/pull/100
Estado: approve · Riesgo: medium · Rondas: 0 · Costo: USD 1.15
Modelos: haiku, sonnet

## Issue
> ## Contexto La sección «Lo que todavía no hace» de `GUIA.md` dice que no hay imágenes de apoyo por escena y que el personaje no cambia de postura a mitad de una escena, pero las dos cosas ya existen (`"imagen"` por escena y alternar poses dentro de una escena). Quien lee la guía cree que faltan fun…

## Enfoque
Corregir la sección «Lo que todavía no hace» de `GUIA.md`, que hoy niega dos funciones que sí existen, y documentar `"gesto"` junto a `"pose"` e `"imagen"` en la explicación de escenas. Solo cambia texto de la guía; no hay cambios de código.

## Archivos
- GUIA.md

## Hallazgos confirmados
- [minor] GUIA.md:274 — el párrafo dice "sí con `"imagen"`" y el ejemplo no lo muestra; es correcto según README.md:198-200 y no bloquea — opcional, ninguna acci…
- [minor] GUIA.md:281 — el bloque de código del ejemplo `gesto` ocupa una sola línea de unos 95 caracteres, más larga que los ejemplos vecinos (GUIA.md:259, 271)…
- [minor] GUIA.md:274 — "Una escena usa `pose` o `gesto`" y "sí con `imagen`" son correctos, pero la guía no dice qué mensaje ve la persona si pone ambos (README…

## Hallazgos refutados
—

## Decisión
APPROVE: La Reina aprueba: el filtro pasó, las revisiones pasaron y el cambio se queda en su alcance.

## Escalado
—
