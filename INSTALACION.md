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
(o la tuya y después lo invitás desde **Equipo**).

## 2. Apps de Instagram y TikTok (para los botones "Conectar")

Podés usar **una sola app de Meta y una de TikTok a tu nombre para todos tus clientes**: agregás las URLs de
retorno de cada instalación nueva.

### Instagram (Meta)
1. [developers.facebook.com](https://developers.facebook.com) → Crear app → tipo *Empresa* → producto
   **Instagram** → *API setup with Instagram login*.
2. Permisos: `instagram_business_basic`, `instagram_business_content_publish`, `instagram_business_manage_insights`.
3. URL de redirección OAuth válida: `https://cotorra.cliente.com/oauth/instagram/vuelta`.
4. Copiá el *Instagram App ID* y *App Secret* a `OAUTH_INSTAGRAM_APP_ID` / `OAUTH_INSTAGRAM_APP_SECRET`.
5. Mientras la app esté en modo desarrollo, agregá la cuenta de Instagram del cliente como **tester**
   (Roles → Instagram testers) y que la acepte desde Instagram. Para no depender de eso, pedí la
   **revisión de la app** (App Review) con acceso avanzado a esos permisos: tarda días o semanas.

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
