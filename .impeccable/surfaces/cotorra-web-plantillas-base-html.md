---
version: 1
slug: "cotorra-web-plantillas-base-html"
primary_target: "cotorra/web/plantillas/base.html"
related_targets: ["cotorra/web/static/estilo.css"]
---

# Surface brief: Cotorra (app completa)

Scope: rediseño completo (landing, acceso, panel, alta, secciones del negocio, equipo, legales). Mode: operate (landing: persuade dentro del mismo mundo).
Audience: dueños de pymes (celular, entre ventas) y equipo/community manager (escritorio, varias horas).
Job: aprobar piezas, ver el foco y el progreso, ajustar estrategia y conexiones.
Constraints: Jinja2 + un CSS, sin build; conservar rutas, campos, CSRF; nombre Cotorra y el loro.

## Direction contract

- **THESIS:** Cotorra se ve como el lugar donde viven las piezas: una superficie de video oscura donde la pieza manda y la interfaz es una capa de íconos blancos. Rechaza el panel SaaS blanco con tarjetas y acento verde.
- **OWN-WORLD:** Fondo casi negro verdoso (#0b0d0a), capas pizarra (#14170f, #1c2018, #272c22), texto hueso frío, verde loro (#34c472) solo en lo que se puede accionar, amarillo pico (#f5c518) para lo que espera aprobación, rojo para errores. Display condensado alto (Antonio) en mayúsculas, cuerpo Geist. Botones píldora: primario blanco sólido, secundario contorno; íconos SVG de trazo 1.75.
- **STORY:** El dueño entra, ve el foco de la semana en grande, ve cuántas piezas esperan, las pasa una por una a pantalla completa y aprueba con el botón del costado. El equipo opera estrategia, resultados y ajustes con los mismos componentes oscuros.
- **FIRST VIEWPORT:** Inicio del negocio: barra lateral oscura con el loro y las secciones; arriba el foco como titular condensado gigante con el diagnóstico; números de la semana grandes; a la derecha la pila de piezas para aprobar como miniaturas 9:16 con el botón "Revisar". Contenido: feed vertical 9:16 con snap y riel de acciones (Aprobar, Editar, Revisar, Descartar) a la derecha, texto anclado abajo.
- **FORM:** challenger competitivo "pop-culture-shelf-vertical-video-feed-surface", elegido por el usuario sobre la tirada asignada (talonario, candidato 4). seed:19846d08aa8df1ca
- **FINISH:** "unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance"
