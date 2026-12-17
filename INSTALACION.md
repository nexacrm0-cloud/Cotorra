# Instalar Cotorra para un cliente

Cada cliente tiene su propia instalación privada: su servidor, su dominio, sus datos y su equipo.
Tiempo estimado: 30-45 minutos la primera vez (sin contar la revisión de las apps por Meta y TikTok).

## 0. Lo que necesitás

- Un servidor Linux con Docker (un VPS de 2 vCPU y 4 GB de RAM alcanza para empezar: DigitalOcean, Hetzner, Contabo...).
  Renderizar videos usa CPU: con más negocios, más núcleos.
- Un dominio o subdominio apuntando al servidor (registro DNS tipo A), por ejemplo `cotorra.cliente.com`.
- Una clave de IA: de Ollama Cloud ([ollama.com/settings/keys](https://ollama.com/settings/keys), con crédito
  cargado) o de Claude ([platform.claude.com](https://platform.claude.com)). Decidí con el cliente quién la paga:
  la del cliente o la tuya incluida en el mantenimiento. Conviene una clave por cliente, para ver y cortar el
  consumo de cada uno por separado.
- (Recomendado) Una cuenta SMTP para emails: Brevo, Resend, Mailgun o Gmail con contraseña de aplicación.

## 1. Instalar

```bash
git clone <tu-repositorio> cotorra && cd cotorra      # o copiá la carpeta al servidor
cp .env.example .env
nano .env                                             # completá al menos lo de abajo
mkdir -p negocios datos respaldos && sudo chown -R 1000:1000 negocios datos respaldos
docker compose up -d --build
```

Mínimo en `.env`: `COTORRA_PROVEEDOR` y su clave (`OLLAMA_API_KEY` o `ANTHROPIC_API_KEY`), `COTORRA_DOMINIO`, `COTORRA_URL_PUBLICA`, `COTORRA_EMAIL_SOPORTE` (tu email)
y `COTORRA_TOKEN_ESTADO` (cualquier texto largo al azar).

Abrí `https://cotorra.cliente.com`: la primera vez pide **crear el administrador**. Creá la cuenta del cliente
(o la tuya y después lo invitás desde **Equipo**). El formulario pide un **código de configuración**: aparece en
el registro del servidor al arrancar (`docker compose logs cotorra`, o los logs del servicio en Coolify). Si
preferís elegirlo vos, ponelo en `COTORRA_CODIGO_CONFIGURACION`. Así nadie más puede quedarse con la
instalación en el rato entre que la publicás y creás el administrador.

### Con Coolify (servidor detrás de un túnel de Cloudflare)

Sin Caddy ni puertos abiertos: el HTTPS lo pone Cloudflare y Traefik (el proxy de Coolify) reparte por dominio.

1. En el túnel de Cloudflare, agregá el nombre público (por ejemplo `cotorra.tudominio.com`) apuntando a
   `http://localhost:80`.
2. En Coolify: **New Resource → Public/Private Repository → Docker Compose**, con el archivo
   `docker-compose.coolify.yml`.
3. En el servicio `cotorra`, el dominio va como `http://cotorra.tudominio.com:8000` (`http`, porque el HTTPS
   termina en Cloudflare; `:8000` es el puerto interno de la app).
4. Completá las variables que aparecen (las mismas de `.env.example`). `COTORRA_URL_PUBLICA` va con `https://`
   y `COTORRA_HTTPS=true`. `COTORRA_SECRETO` y `COTORRA_CLAVE_CIFRADO` pueden quedar vacías: se generan solas y
   quedan en el volumen `datos`. **No borres ese volumen**: sin la clave no se pueden leer los tokens guardados.
5. **Deploy.** La imagen trae Node y Chrome para el estilo Cine (HyperFrames); si algo de eso falla, los videos
   de ese estilo salen igual, con el motor propio.

## 2. Apps de Instagram y TikTok (para los botones "Conectar")

Podés usar **una sola app de Meta y una de TikTok a tu nombre para todos tus clientes**: agregás las URLs de
retorno de cada instalación nueva.

### Instagram y Facebook (Meta)
Meta ya no habilita *API setup with Instagram login* en apps nuevas: Instagram se conecta **a través de
Facebook** (el negocio entra con Facebook y Cotorra toma la cuenta profesional de Instagram vinculada a su página).
Una sola app de Meta sirve para las dos redes.

1. [developers.facebook.com](https://developers.facebook.com) → Crear app → casos de uso **Manage messaging &
   content on Instagram** y **Manage everything on your Page**, conectada a tu portafolio comercial.
2. En cada caso de uso, agregá los permisos: `instagram_basic`, `instagram_content_publish`,
   `instagram_manage_insights`, `pages_show_list`, `pages_manage_posts`, `pages_read_engagement`, `read_insights`
   y `business_management`.
3. *App settings → Basic*: dominio, URLs de privacidad (`/privacidad`), términos (`/terminos`) y eliminación de
   datos (`/eliminar-datos`) de la instalación.
4. *Facebook Login for Business → Settings*, URIs de redirección válidas:
   `https://cotorra.cliente.com/oauth/facebook/vuelta` y `https://cotorra.cliente.com/oauth/instagram/vuelta`.
5. *Facebook Login for Business → Configurations* → crear una con **User access token** y los 8 permisos de arriba.
6. Al `.env`: `OAUTH_FACEBOOK_APP_ID` / `OAUTH_FACEBOOK_APP_SECRET` (App ID y App secret de *Basic*) y el ID de la
   configuración en `OAUTH_FACEBOOK_CONFIG_ID` y `OAUTH_INSTAGRAM_CONFIG_ID`. Dejá vacíos `OAUTH_INSTAGRAM_APP_*`.
7. La cuenta de Instagram del cliente tiene que ser **profesional** (Empresa o Creador) y estar **vinculada a la
   página de Facebook** del negocio (Meta Business Suite → Configuración → Cuentas).
8. Mientras la app no pase la **revisión de Meta** (App Review, con el portafolio verificado), solo pueden conectar
   las personas con rol en la app (App roles → Roles). Pedí la revisión con acceso avanzado a esos permisos:
   tarda días o semanas.

### TikTok
1. [developers.tiktok.com](https://developers.tiktok.com) → Manage apps → crear app.
2. Productos: **Login Kit** y **Content Posting API** (con *Direct Post* activado).
3. Scopes: `user.info.basic`, `user.info.stats`, `video.publish`, `video.upload`, `video.list`.
4. Redirect URI: `https://cotorra.cliente.com/oauth/tiktok/vuelta`.
5. Copiá *Client key* y *Client secret* a `OAUTH_TIKTOK_CLIENT_KEY` / `OAUTH_TIKTOK_CLIENT_SECRET`.
6. Hasta que TikTok **audite la app**, los videos se publican como privados (solo el dueño los ve).
   Pedí la auditoría desde el panel de TikTok.

Después de editar `.env`: `docker compose up -d` (reinicia con la configuración nueva).

En la web: **Negocio → Ajustes → Conectar con Instagram / Conectar con TikTok**. Los tokens se guardan cifrados
y se renuevan solos (TikTok cada 24 h, Instagram cada 60 días).

## 3. Primer negocio

1. **Agregar negocio**: el cliente cuenta su rubro y su problema (no es viral / no vende / ambos).
2. Revisar la **Estrategia** que arma Cotorra.
3. **Crear contenido** → aprobar los videos en **Contenido**.
4. En **Ajustes**: activar **Publicar de verdad** cuando esté conforme, y el **Piloto automático**.

## 4. Mantenimiento

| Tarea | Cómo |
|---|---|
| Monitoreo | `https://cotorra.cliente.com/estado?token=TU_TOKEN` → errores recientes, disco, trabajos pendientes. Conectalo a UptimeRobot o similar. |
| Avisos de error | Llegan solos a `COTORRA_EMAIL_SOPORTE` (máximo uno cada 30 min por problema). |
| Respaldo diario | `crontab -e` → `0 4 * * * cd /ruta/cotorra && docker compose exec -T cotorra python -m cotorra respaldo --sin-medios` |
| Respaldo completo | `docker compose exec cotorra python -m cotorra respaldo` (incluye videos). Copialo fuera del servidor. |
| Restaurar | `docker compose stop cotorra && docker compose run --rm cotorra python -m cotorra respaldo --restaurar respaldos/ARCHIVO.zip && docker compose up -d` |
| Actualizar Cotorra | `git pull && docker compose up -d --build` |
| Contraseña perdida del admin | `docker compose exec cotorra python -m cotorra admin email@cliente.com` |
| Ver registros | `docker compose logs -f cotorra` |

**Importante:** el respaldo incluye `datos/clave_cifrado.key`. Sin esa clave, los tokens guardados no se pueden
leer (habría que reconectar las cuentas). Guardá los respaldos en un lugar seguro: tienen credenciales.
