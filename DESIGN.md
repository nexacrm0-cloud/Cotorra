# Design

Cotorra se ve como el lugar donde viven las piezas: una superficie oscura de video donde la pieza manda y la interfaz es una capa de íconos blancos. Mundo elegido por el usuario: "Como en el celu" (feed vertical a pantalla completa).

## Tokens (cotorra/web/static/estilo.css, `:root`)

| Rol | Token | Valor |
|---|---|---|
| Fondo | `--vacio` | `#0a0c09` |
| Superficies | `--capa-1` / `--capa-2` / `--capa-3` | `#121510` / `#1a1e17` / `#252a21` |
| Líneas | `--linea` | `#2a3026` |
| Texto | `--texto` / `--texto-2` / `--texto-3` | `#eef1ea` / `#aab3a3` / `#848d7c` |
| Acción (solo lo accionable) | `--loro` | `#3ccf7e`, texto encima `--loro-tinta` `#04170b` |
| Espera aprobación | `--pico` | `#f5c518` |
| Error | `--error` | `#ff6b5e` |
| Etapas del embudo | `--descubrimiento` / `--confianza` / `--conversion` | `#7cc4ff` / `#c9a7ff` / `#ffb35c` |

Radios: 18px bloques, 12px campos, píldora en botones y etiquetas. Curva de salida `--salida: cubic-bezier(.16,1,.3,1)`.

## Tipografía

- **Antonio** (display, condensada, mayúsculas): títulos `h1`, foco, números grandes, fechas del estante. Autoalojada en `static/fuentes/`.
- **Onest** (cuerpo e interfaz), con números tabulares.

## Componentes

- **Botones:** `.boton` (verde loro), `.secundario` (contorno), `.peligro`, `.claro`; tamaños `.chico` / `.grande`.
- **Bloques:** `.bloque` (alias `.tarjeta`) como superficie de trabajo; nunca anidados.
- **Etiquetas:** `.etiqueta` + `verde` / `amarilla` / `roja`; las etapas llevan un punto de color.
- **Íconos:** sprite SVG en `base.html`, macro `ic(nombre)` en `macros.html`. Trazo 1.75, sin emoji.
- **Números:** `.numeros` + `.kpi` separados por líneas finas, no tarjetas.
- **Interruptores:** `.interruptor` con switch a la derecha.

## Gesto propio

**El feed para aprobar** (`negocio/contenido.html`): cada pieza ocupa la pantalla en 9:16 con snap vertical, el riel de acciones a la derecha (Aprobar, Editar, Revisar, Sonido, Descartar) y el texto anclado abajo. Se reproduce solo la pieza visible; flechas ↑ ↓ o J/K para pasar. En celular, el video ocupa toda la pantalla y el riel y el texto flotan encima. La misma figura (teléfono con el riel) abre la landing y la "pila" de miniaturas en Inicio.

## Movimiento

Una sola entrada: el foco y el hero suben al cargar. Ondas amarillas para trabajos en curso. Todo se apaga con `prefers-reduced-motion`.
