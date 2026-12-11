# 🦜 Cotorra

Agente de IA (Claude) para negocios: le decís **qué negocio es, en qué nicho está y cuál es tu problema**
(no sos viral, no vendés, o las dos cosas) y Cotorra diagnostica, arma una estrategia para ese problema,
**crea los videos**, los publica en **Instagram** y **TikTok**, mide el avance con las métricas que importan
para tu objetivo, ajusta la estrategia cada semana y promociona lo mejor, siempre dentro de los topes de gasto.

Hay un video de muestra en [muestras/demo.mp4](muestras/demo.mp4) y su versión carrusel en [muestras/carrusel/](muestras/carrusel/).

## Aplicación web

```powershell
.venv\Scripts\python -m cotorra web          # http://127.0.0.1:8000
.venv\Scripts\python scripts\sembrar_demo.py  # (opcional) cuenta y negocio de demostración
```

La demo crea la cuenta `demo@cotorra.test` (contraseña en [scripts/sembrar_demo.py](scripts/sembrar_demo.py))
con un negocio de ejemplo, videos, métricas y una promoción propuesta: sirve para probar y para mostrar el producto.

| Sección | Qué hace |
|---|---|
| Inicio pública | Presentación del producto y registro |
| Alta de negocio | Formulario guiado: problema (no soy viral / no vendo / ambos), rubro, qué vende, cuentas |
| Inicio del negocio | Diagnóstico y foco, KPIs de la semana según el objetivo, pendientes de aprobar, crear contenido, ejecutar ciclo |
| Estrategia | Mezcla del embudo, metas, plan de 4 semanas, pilares, marca, revisar o cambiar de objetivo, historial |
| Contenido | Videos y carruseles con reproductor: aprobar, editar textos y horario, descartar |
| Resultados | Cargar ventas y consultas, KPIs completos, ranking de publicaciones |
| Promociones | Propuestas con el motivo y los números; aprobar o rechazar dentro de los topes |
| Ajustes | Piloto automático, aprobación manual, publicar de verdad, cuentas y límites de gasto |

**Cómo está hecha:** FastAPI + plantillas Jinja2, sin compilar nada. Las tareas largas (estrategia, videos, ciclos)
van a una cola de trabajos en segundo plano y la página muestra el progreso en vivo. El piloto automático corre
los ciclos de cada negocio que lo tenga activado.

**Seguridad:** contraseñas con scrypt, sesiones firmadas, token CSRF en todos los formularios, cada solicitud
verifica que el negocio sea del usuario, los archivos solo se sirven a su dueño y la configuración de cada
negocio vive aislada por solicitud (dos usuarios simultáneos nunca comparten credenciales). Lo que la IA crea
espera aprobación antes de publicarse, salvo que el dueño lo desactive.

### Instalación por cliente

Cotorra se vende como **instalación privada por cliente** más mantenimiento. Ver **[INSTALACION.md](INSTALACION.md)**:
servidor con Docker, dominio con HTTPS automático (Caddy), apps de Meta y TikTok, primer negocio y mantenimiento.

- **Primer arranque:** se crea el administrador; el registro público queda cerrado (`COTORRA_REGISTRO_ABIERTO=false`).
- **Equipo:** el admin invita por enlace (o email), cambia roles y genera enlaces para restablecer contraseñas.
  Todo el equipo gestiona todos los negocios de la instalación.
- **Conectar con Instagram / TikTok / YouTube / Facebook:** botones OAuth en Ajustes. Los tokens se guardan
  **cifrados** y se renuevan solos (TikTok dura 24 h, Instagram 60 días, Google 1 h con renovación permanente; el de
  una página de Facebook no vence). En Instagram y TikTok también se pueden cargar tokens a mano.
- **Dónde sale cada pieza:** en todas las redes conectadas que la admiten. Reels → Instagram, TikTok, YouTube Shorts
  y Facebook Reels; carruseles → Instagram, TikTok (fotos) y Facebook (posteo con varias fotos); historias →
  Instagram. Facebook usa el texto de Instagram y YouTube el de TikTok (su primera línea es el título, con #Shorts).
  Las métricas de YouTube (vistas, likes, comentarios, suscriptores) y de Facebook (reproducciones, alcance,
  reacciones, comentarios, compartidos, seguidores) entran al mismo ranking. Las promociones pagas siguen siendo
  solo de Instagram y TikTok.
- **Archivos públicos:** la instalación les sirve los videos a Instagram y TikTok con **enlaces firmados** que vencen
  en 48 h; no hace falta S3.
- **Mantenimiento:** avisos de error por email al soporte (`COTORRA_EMAIL_SOPORTE`), `/estado?token=...` para
  monitoreo, `python -m cotorra respaldo` (y `--restaurar`), `python -m cotorra admin email` si el admin pierde
  el acceso.

## Proveedor de IA

Cada instalación elige su proveedor en el `.env` (`COTORRA_PROVEEDOR`: `groq`, `ollama` o `anthropic`):

| | Groq | Ollama Cloud | Claude (Anthropic) |
|---|---|---|---|
| Modelos por defecto | `openai/gpt-oss-120b` (textos y agente), `qwen/qwen3.8-27b` (fotos) | `deepseek-v4.1-flash`, `gemma4:31b` | `claude-opus-5-5` (o Sonnet / Haiku 5.5) |
| Precio aprox. (USD por millón de tokens) | 0,15 / 0,60 y 0,80 / 4,00 | 0,30 / 1,20 y 0,14 / 0,40 | 4 / 20 · 2 / 10 · 0,10 / 0,50 |
| Formato fijo (JSON) | nativo, modo estricto | se pide en el texto, se valida y se reintenta | nativo |
| Plan gratis | sí, con límites (8.000 tokens/minuto): solo para probar | no | no |
| Clave | `GROQ_API_KEY` | `OLLAMA_API_KEY` | `ANTHROPIC_API_KEY` |

El resto de Cotorra no cambia: estrategia, guiones, agente con herramientas y descripción de fotos funcionan igual
con los dos. Cada llamada registra tokens y costo estimado: se ve en **Ajustes → Inteligencia artificial y
consumo** y en `/estado?token=…` (total del mes por negocio).

Para comparar modelos con las tareas reales de Cotorra: `python scripts/comparar_modelos.py --proveedor groq`
(o `ollama`). Genera un informe en `pruebas_modelos/` con calidad, intentos, tiempo, tokens y costo de cada modelo.

Notas: Ollama Cloud no tiene modelos gratis por API (todo es pago por token con crédito cargado) y sus términos no
aclaran si se puede revender dentro de un producto. El plan gratis de Groq sirve para probar; para clientes,
usá su plan Developer (pago por uso, con tarjeta), cuyo contrato permite ofrecerlo a usuarios finales.

## Cómo funciona

```
python -m cotorra negocio nuevo
   "Cafetería de especialidad en Palermo, Buenos Aires"
        │
        ▼
 Estrategia (Claude): público, propuesta de valor, tono, 4-5 pilares de contenido,
 hashtags, llamados a la acción, paleta de colores, horarios y videos por semana
        │
        ▼
 Ciclo autónomo (cada pocas horas, por cada negocio)
   1. actualiza métricas de IG y TikTok y rankea los posts
   2. si la cola tiene pocas piezas, CREA contenido nuevo:
        guiones según el nicho + lo que mejor funcionó → video vertical animado
        (texto, colores de la marca, voz en off, música) → programado en la cola
   3. publica lo que llegó a su horario
   4. propone (o lanza) promociones para los posts que superan la media
```

## Estrategia según el problema

| | Alcance ("no soy viral") | Ventas ("me ven pero no me compran") |
|---|---|---|
| Contenido | Descubrimiento: temas amplios del nicho, formatos compartibles, ganchos fuertes, 15-25 s | Confianza y conversión: proceso, objeciones, preguntas frecuentes, producto en uso, oferta clara |
| Llamado a la acción | Seguir, compartir, etiquetar | DM con palabra clave, link en la bio, reservar |
| Cómo se mide | Vistas promedio, compartidos, seguidores nuevos | Guardados, comentarios, visitas al perfil, ventas reportadas |

Con las dos cosas, Cotorra arma un embudo **descubrimiento → confianza → conversión** y prioriza el cuello de
botella real. Por ejemplo, si pedís ventas pero casi nadie ve tus videos, te lo dice y empieza por el alcance.

- **Diagnóstico:** cruza lo que cuenta el dueño con los datos (vistas en relación a los seguidores, tasas de
  compartidos y guardados, visitas al perfil, seguidores nuevos, semana contra semana).
- **Mezcla del embudo:** cada guion trabaja una etapa, y Cotorra va completando la que falta según la mezcla
  de la estrategia (ej. 60% descubrimiento, 25% confianza, 15% conversión).
- **Ranking según el objetivo:** el mismo video puede ser "el mejor" para alcance y uno más del montón para ventas.
  Lo que se promociona sale de ese ranking.
- **Revisión semanal:** compara los KPIs con las metas y los resultados que reportó el dueño, y ajusta el foco, la
  mezcla, los pilares y el plan de 4 semanas. Cada versión queda guardada en `historial_estrategia/`.
- **Ventas reales:** las redes no saben cuánto vendiste. Contáselo a Cotorra
  (`python -m cotorra resultado "12 ventas, 4 por Instagram" --ventas 4`, o en el chat) y lo usa para decidir.

## Los videos

Se generan en código, sin servicios de video externos: 1080×1920, 30 fps, de 20 a 45 segundos.

- **Guion** (Claude): gancho fuerte en la primera escena, una idea por escena, cierre con llamado a la acción.
  Formatos: errores comunes, tips, mitos, pasos, listas, preguntas, datos. Se basa en la estrategia y en
  qué temas, formatos y ganchos rindieron mejor en las métricas del negocio.
- **Revisión de calidad** antes de renderizar: otra lectura del modelo, como editor, que marca datos del negocio que
  no salen del perfil ni del catálogo (inventados), datos del rubro incorrectos, ganchos que prometen algo que el
  contenido no cumple y contradicciones entre pantalla, voz y texto del posteo. Lo corrige solo (hasta dos rondas).
  Si algo queda sin resolver, la pieza muestra un aviso amarillo en *Contenido* y **no se publica sola** hasta que
  el dueño la apruebe, aunque el piloto automático esté prendido. Suma unos 15-25 mil tokens por lote de 3 piezas
  (en el plan gratis de Groq, 200 mil por día, alcanza para unos 7 lotes diarios). Se apaga con
  `COTORRA_REVISAR_CALIDAD=false`. Es una red de seguridad, no una garantía: conviene que el dueño lea lo que aprueba.
- **Animación**: texto palabra por palabra, palabras clave resaltadas con el color de acento, fondo animado
  con la paleta de la marca, barra de progreso, numeración en las listas y el @usuario al pie.
- **Voz en off** con voces neuronales en español del país del negocio (Argentina, México, España, Colombia, Chile...),
  vía `edge-tts`. El texto se manda al servicio de voz de Microsoft; para no usarlo: `COTORRA_VOZ=ninguna`.
  **Voz natural (opcional): ElevenLabs.** Con `ELEVENLABS_API_KEY` en el `.env`, cada negocio puede elegir en
  Ajustes → *Voz en off* la opción *Natural* y una voz de la cuenta (por ejemplo con acento argentino, agregada
  desde la biblioteca de voces de ElevenLabs). Cuesta unos US$ 0,03-0,05 por video (US$ 0,08 cada 1.000
  caracteres con `eleven_v4`, la mitad con `eleven_v4_turbo`), se registra en el consumo del mes
  y mantiene los subtítulos sincronizados (ElevenLabs devuelve el tiempo de cada letra). Si ElevenLabs falla
  (sin saldo, sin internet), ese video sale con la voz gratis.
- **Música** de fondo sintetizada en código (sin derechos de terceros), que baja de volumen cuando habla la voz.
  **14 géneros**: lo-fi, pop, house, trap, reggaetón, funk/disco, synthwave, inspirador/corporativo, acústico,
  bossa/jazz, piano emotivo, cinemático, chiptune y tropical house, cada uno con su tempo, batería, bajo, acordes
  y arpegio ([cotorra/musica.py](cotorra/musica.py); se escuchan en [muestras/musica-generos.mp3](muestras/musica-generos.mp3)).
  En Ajustes se elige uno fijo, *sin música* o **Automática**: el guionista elige el género de cada video según el
  rubro, el estilo visual y la etapa, sin repetir dentro de un lote; también se cambia por pieza en *Editar guion*.
  La tonalidad varía con cada video, así dos del mismo género no suenan iguales.
- **22 estilos visuales** (17 en 2D y 5 en 3D), cada uno con su tipografía, efecto de texto, fondo y animación
  (muestra en [muestras/estilos.png](muestras/estilos.png) y en movimiento en
  [muestras/estilos-nuevos.mp4](muestras/estilos-nuevos.mp4) y [muestras/estilos-nuevos-2.mp4](muestras/estilos-nuevos-2.mp4); los 3D en [muestras/estilos-3d.mp4](muestras/estilos-3d.mp4)):

  | Estilo | Look | Animación |
  |---|---|---|
  | Oscuro | degradé de la marca con luces | suben |
  | Claro | fondo luminoso, palabras clave con resaltador | suben |
  | Bloques | texto en cajas de color | suben |
  | Foto | texto centrado abajo, para fotos del negocio | suben |
  | Neón | tubos luminosos sobre grilla oscura | se encienden titilando |
  | Editorial | papel, serif, subrayados | máquina de escribir |
  | Pop | color saturado, semitono, letras con contorno | rebote |
  | Pizarra | tiza sobre pizarrón | se escriben con trazo |
  | Retro | rayos de sol, sombra dura | rebote |
  | Vidrio | luces de colores y tarjeta translúcida | suben |
  | Kinético | una palabra gigante por vez, golpe de color en las palabras clave | golpe por palabra |
  | Chat | burbujas de mensaje sobre fondo de chat | «escribiendo…» y aparece el mensaje |
  | Noticia | barras de titular, volanta y cinta que corre | las líneas entran deslizando |
  | Polaroid | tarjeta de papel con cinta sobre un escritorio | cae y rebota |
  | Terminal | consola con letra monoespaciada | se tipea letra por letra con cursor |
  | Lujo | fondo profundo, marco dorado, serif espaciada | fundido lento |
  | Glitch | colores desfasados e interferencias | entra con sacudón digital |
  | **Texto 3D** | letras con volumen sobre un piso en perspectiva que avanza | entran girando en el espacio |
  | **Cartas 3D** | tarjeta con el texto y tarjetas translúcidas flotando | se da vuelta en 3D |
  | **Cubo 3D** | cada escena es una cara de un cubo, en un estudio con sombra | el cubo gira a la cara siguiente |
  | **Profundidad** | viaje entre partículas que vienen hacia la cámara | el texto llega desde el fondo |
  | **Isométrico** | cartel con volumen y cubos isométricos flotando | sube como un podio y flota |

  Los estilos 3D usan un motor 3D propio en Python ([cotorra/tresd.py](cotorra/tresd.py): rotación, perspectiva,
  luz y extrusión), así que funcionan en el servidor sin placa de video ni programas extra.

  Cada negocio elige uno por defecto en Ajustes, o **Automático**: Cotorra elige el estilo de cada video según el
  contenido y la etapa del embudo, mide cuál rinde más en esa cuenta y lo usa más (sin dejar de probar otros).
  Para agregar un estilo nuevo alcanza con sumar una línea en `DEFINICIONES` (cotorra/video.py) combinando las
  piezas existentes, o una pieza nueva (efecto, fondo o animación).
- **Fotos y clips reales del negocio:** se suben en **Biblioteca** (Claude les escribe una descripción mirando la
  imagen) y el guionista los usa de fondo en las escenas donde corresponden. Las fotos llevan un zoom lento; los clips
  corren detrás del texto. Mientras el negocio tenga menos de 8 fotos propias, **Inicio** le pide que suba 10-15
  (con ideas de qué fotografiar).
- **Fotos libres** para las escenas sin foto propia: el guionista sugiere qué buscar (`buscar_foto`, en inglés) en 1
  a 3 escenas por pieza; Cotorra la busca en **Pexels** (si hay `PEXELS_API_KEY`, gratis en pexels.com/api: la mejor
  calidad y variedad) o en **Openverse** (sin clave, solo dominio público CC0/PDM, menos variedad y resolución media),
  la descarga a la Biblioteca marcada como *Foto libre* y el modelo de visión confirma que muestra lo pedido y no tiene
  marcas de agua ni es un dibujo. Si ninguna sirve, la escena queda con el fondo de la marca. Son ilustrativas: el
  guionista nunca dice que muestran el local o los productos. Se apaga con `COTORRA_FOTOS_LIBRES=false`.
- **Portada de los reels:** cada reel guarda `portada.jpg` con el gancho ya completo (el primer cuadro del video está
  vacío porque el texto todavía no apareció) y se manda a Instagram como portada; a TikTok se le indica el momento
  exacto. Los reels viejos sin portada usan un cuadro del segundo 3; los que sube el dueño quedan como él los armó.
- **Hashtags:** 1-2 de la estrategia (marca o barrio) + 3-5 específicos del tema de cada pieza; se sacan los
  repetidos y los genéricos (#reels, #viral, #fyp…) y quedan juntos al final, como mucho 8 en Instagram y 5 en TikTok.
- **Catálogo de productos y vitrina** (sección **Productos**): para negocios que venden productos (calzado, ropa,
  accesorios, comida envasada…). Cada producto tiene nombre, precio, precio anterior, talles o variantes, colores,
  link, etiqueta (NUEVO, OFERTA, ÚLTIMAS UNIDADES, MÁS VENDIDO, AGOTADO) y fotos. Cotorra **recorta el fondo**
  de las fotos sola (rembg, modelo `isnet-general-use`: ~170 MB que se descargan la primera vez; si no está, un
  recorte simple para fotos de fondo liso) y arma **escenas de vitrina**: el producto grande girando suave en 3D
  con reflejo y sombra, el precio con el anterior tachado y el descuento, los talles y la etiqueta. Funciona con
  cualquier estilo. El guionista usa solo datos reales del catálogo (nunca inventa precios) y desde Productos se
  pueden pedir videos o un **carrusel de catálogo** (una diapositiva por producto) de los productos elegidos.
- **Subtítulos sincronizados** con la voz en off, resaltando la palabra que se está diciendo (se pueden apagar).
- **Editar y regenerar:** en Contenido → *Editar guion y video* se cambia el texto, la voz, el fondo o el estilo de
  cada escena y la pieza se vuelve a generar (y vuelve a pedir aprobación).
- **Subir piezas terminadas:** un video o fotos hechos aparte (por ejemplo, un video premium) entran a la cola
  ya aprobados y Cotorra los publica y los mide como cualquier otro.
- También puede salir como **carrusel** de imágenes 1080×1350 (`--formato carrusel`).

Cada video tarda alrededor de 1 a 2 minutos en generarse.

## Instalación

```powershell
cd C:\Users\mateo\Documents\Cotorra
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

En `.env` poné tu `ANTHROPIC_API_KEY`. Arranca en **modo prueba**: genera los videos de verdad,
pero simula las publicaciones y las promociones.

## Uso

```powershell
python -m cotorra negocio nuevo                      # cargar un negocio (preguntas guiadas)
python -m cotorra negocio lista
python -m cotorra negocio ver -n cafe-palermo        # perfil + estrategia
python -m cotorra negocio diagnostico -n cafe-palermo # KPIs de esta semana vs. la anterior
python -m cotorra negocio objetivo -n cafe-palermo   # contar un problema nuevo y rearmar la estrategia
python -m cotorra negocio revisar -n cafe-palermo    # revisar la estrategia con los resultados
python -m cotorra resultado -n cafe-palermo "8 ventas, 3 por IG" --ventas 3 --consultas 10
python -m cotorra crear -n cafe-palermo --cantidad 3 # idear y renderizar 3 videos
python -m cotorra crear -n cafe-palermo --tema "cómo elegir granos" --formato carrusel
python -m cotorra estado -n cafe-palermo             # cola y configuración
python -m cotorra ciclo                              # un ciclo de TODOS los negocios
python -m cotorra servir --cada 180                  # dejarlo corriendo
python -m cotorra chat -n cafe-palermo               # "hacé 2 videos sobre lo que más funcionó"
python -m cotorra metricas -n cafe-palermo
python -m cotorra promociones -n cafe-palermo [aprobar|rechazar <id>]
```

Con un solo negocio cargado, `-n` se puede omitir. Para que corra solo, programá `python -m cotorra ciclo`
en el **Programador de tareas de Windows**.

## Cada negocio por separado

```
negocios/cafe-palermo/
  perfil.json         lo que cargó el dueño
  estrategia.json     diagnóstico, objetivo, mezcla del embudo, pilares, KPIs y plan (editable)
  historial_estrategia/  cada versión de la estrategia y por qué cambió
  marca.md            guía de marca que el agente lee antes de escribir
  negocio.env         cuentas de IG/TikTok, anuncios y topes de gasto de ESTE negocio
  contenido/          pendiente/ · publicado/ · error/
  cotorra.db          historial, métricas y promociones
```

Las credenciales de las redes y los topes de gasto se leen **solo** del `negocio.env` de cada negocio
(nunca del `.env` global), así un negocio no puede publicar ni gastar con las cuentas de otro.

También se puede cargar contenido propio: una carpeta en `contenido/pendiente/` con imágenes o video
y un `brief.md` (ver [cotorra/contenido.py](cotorra/contenido.py)).

## Qué se puede publicar

| Formato | Instagram | TikTok |
|---|---|---|
| Reel / video | ✅ | ✅ |
| Carrusel | ✅ hasta 10 | ✅ hasta 35 fotos |
| Imagen | ✅ | ✅ (post de fotos) |
| Historia | ✅ | ❌ sin API → queda para subir a mano |
| Nota | ❌ sin API → queda para subir a mano | ❌ |

## Promoción y control de gasto

- `PROMO_MODO=proponer` (por defecto): el agente deja propuestas con el motivo y los números; el dueño aprueba.
- `PROMO_MODO=automatico`: se lanzan solas, **siempre** dentro de `PROMO_PRESUPUESTO_DIARIO_MAX`,
  `PROMO_DIAS_MAX` y `PROMO_GASTO_MENSUAL_MAX`. Los topes se validan en el código, no en el prompt.
- Instagram: campaña de interacción con el post existente en Meta Ads (se crea en pausa y se activa al final).
- TikTok: Spark Ads vía TikTok Business API. **Experimental**: probalo primero con una promoción chica.

## Credenciales que vas a necesitar (por negocio)

1. **Instagram**: cuenta profesional + app en [developers.facebook.com](https://developers.facebook.com) con permisos
   de publicación e insights (`instagram_business_content_publish`, `instagram_business_manage_insights`).
2. **Hosting público de archivos**: Instagram descarga los videos desde una URL. Lo más simple es un bucket de
   Cloudflare R2 o S3 compartido (`COTORRA_HOSTING=s3` en el `.env` global).
3. **TikTok**: app en [developers.tiktok.com](https://developers.tiktok.com) con Content Posting API y Display API (scopes `video.publish`, `video.upload`, `video.list` y `user.info.stats` para contar seguidores).
   Hasta que TikTok audite la app, los posts quedan privados.
4. **YouTube Shorts**: proyecto en [console.cloud.google.com](https://console.cloud.google.com) con *YouTube Data
   API v3* habilitada, pantalla de consentimiento OAuth y credenciales "Aplicación web" con la URL de retorno.
   Scopes: `youtube.upload` y `youtube.readonly`. Hasta que Google verifique la app y YouTube apruebe la auditoría
   (*API Services audit*), **los videos subidos por API quedan privados** y solo pueden conectar los usuarios de
   prueba que cargues. Cuota: 10.000 unidades por día por proyecto (cada subida usa una buena parte: pocos videos
   por día hasta pedir más).
5. **Facebook**: la misma app de Meta de Instagram (o otra) con *Facebook Login* y los permisos
   `pages_show_list`, `pages_manage_posts`, `pages_read_engagement` y `read_insights`. Para clientes reales hace
   falta la revisión de Meta (App Review) y la verificación de empresa. Se publica en una **página**, no en un
   perfil personal; si la cuenta administra varias, se elige cuál en Ajustes.
6. **Anuncios** (opcional): cuenta publicitaria de Meta y/o TikTok Ads Manager.

## Estructura del código

```
cotorra/
  negocios.py      perfil del negocio (objetivos y problema) + estrategia generada por Claude
  estratega.py     revisión semanal y cambio de objetivo
  creativo.py      guiones (Claude) → render → cola programada
  tresd.py         motor 3D en software (perspectiva, luz, extrusión)
  video.py         motor de video y carrusel (Pillow + ffmpeg): estilos, fotos/clips de fondo, subtítulos
  biblioteca.py    fotos y clips reales de cada negocio
  fotos_libres.py  fotos libres (Pexels / Openverse) para escenas sin foto propia
  revisor.py       revisión de calidad de los guiones antes de renderizar
  plataformas/     instagram.py, tiktok.py, youtube.py, facebook.py: publicar y medir en cada red
  productos.py     catálogo de productos y recorte del fondo de sus fotos
  audio.py         voz en off (Microsoft gratis o ElevenLabs) y mezcla con ducking
  musica.py        sintetizador de música por géneros (batería, bajo, acordes, arpegios)
  ia.py            capa de IA: Groq, Ollama Cloud o Claude, JSON validado y registro de consumo
  agente.py        agente autónomo: modelo + herramientas
  publicador.py    publica una pieza (respeta modo prueba)
  analitica.py     métricas, ranking ponderado por objetivo y diagnóstico semanal
  promocion.py     anuncios pagos con topes de gasto
  config.py        configuración global y por negocio (aislada por solicitud)
  oauth.py         conectar Instagram/TikTok y renovar tokens
  secretos.py      cifrado de tokens y claves de la instalación
  correo.py        emails (invitaciones, contraseñas, avisos al soporte)
  respaldo.py      respaldar y restaurar la instalación
  web/             aplicación web: app.py (rutas), datos.py (usuarios, trabajos),
                   trabajador.py (cola y piloto automático), plantillas/, static/
scripts/
  sembrar_demo.py  cuenta y negocio de demostración
Dockerfile, docker-compose.yml, Caddyfile   instalación en un servidor con HTTPS
INSTALACION.md   guía de instalación y mantenimiento por cliente
```
