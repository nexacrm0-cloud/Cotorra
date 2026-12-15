# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Dos públicos por igual (confirmado):
- **Dueños de negocios chicos** (cafés, zapaterías, marroquinerías, emprendimientos) en Argentina y Latinoamérica. Entran a aprobar los videos que creó la IA, mirar si el negocio crece en redes y cargar ventas. Muchas veces desde el celular, entre una venta y otra.
- **Equipo / community manager** de la instalación, que gestiona varios negocios desde el mismo panel y pasa más tiempo adentro: ajustes, conexiones, promociones, estrategia.

## Product Purpose

Cotorra es un agente de IA que hace de community manager: el dueño cuenta qué negocio es, en qué nicho está y cuál es su problema (no es viral, no vende, o ambas). Cotorra diagnostica, arma una estrategia para ese problema, crea videos y carruseles, los publica en Instagram, TikTok, YouTube Shorts y Facebook, mide con las métricas que importan para ese objetivo, ajusta cada semana y propone promociones dentro de los topes de gasto. Éxito = el dueño ve progreso real en su objetivo sin tener que hacer el trabajo de redes.

## Positioning

La estrategia nace del problema del negocio (alcance vs. ventas) y todo lo demás (mezcla del embudo, métricas, piezas) se deriva de ese foco. Nada se publica sin aprobación del dueño, salvo que lo desactive. Se vende como instalación privada por cliente más mantenimiento.

## Operating Context

FastAPI + plantillas Jinja2 + un único CSS, sin build. Tareas largas en cola con progreso en vivo. Secciones: landing pública, acceso/registro, panel de negocios, alta de negocio, y por negocio: Inicio, Estrategia, Contenido, Guion, Biblioteca, Productos, Resultados, Promociones, Ajustes; además Equipo y páginas legales.

## Capabilities and Constraints

- Contenido en español rioplatense (voseo).
- Piezas: reels 9:16, carruseles 4:5, historias.
- Etapas del embudo: descubrimiento, confianza, conversión.
- Modo prueba vs. publicar de verdad; piloto automático; aprobación manual.
- Seguridad: CSRF en todos los formularios; no romper rutas ni nombres de campos.

## Brand Commitments

- Nombre **Cotorra** y el **loro** (mascota/ícono, `cotorra/web/static/icono-*.png`) se conservan. El resto de la identidad visual es libre (confirmado).
- Voz: cercana, directa, argentina ("vos atendés tu negocio").

## Evidence on Hand

- Videos y carruseles de muestra reales en `muestras/` (café, zapatería, cuero).
- Cuenta demo vía `scripts/sembrar_demo.py`.
- No hay testimonios, clientes, precios ni métricas de clientes reales: no inventarlos.

## Product Principles

1. El problema del negocio manda: cada pantalla muestra primero el foco (alcance o ventas).
2. El dueño aprueba: lo pendiente de aprobar siempre está a mano.
3. Mostrar el trabajo, no prometerlo: piezas reales y números reales antes que adjetivos.
4. Hablarle al dueño como un socio, no como un software.
