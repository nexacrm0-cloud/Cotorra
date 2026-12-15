"""Conexión de cuentas con OAuth ("Conectar con Instagram / TikTok / YouTube / Facebook") y renovación automática
de tokens.

Credenciales de las apps (en el .env global; una app de cada red puede servir a todas las instalaciones):
    COTORRA_URL_PUBLICA            https://cotorra.tucliente.com   (las URLs de retorno se arman con esto)
    OAUTH_INSTAGRAM_APP_ID / OAUTH_INSTAGRAM_APP_SECRET     app de Meta con "Instagram API with Instagram Login"
    OAUTH_TIKTOK_CLIENT_KEY / OAUTH_TIKTOK_CLIENT_SECRET    app de TikTok con Login Kit + Content Posting API
    OAUTH_GOOGLE_CLIENT_ID / OAUTH_GOOGLE_CLIENT_SECRET     proyecto de Google Cloud con YouTube Data API v3
    OAUTH_FACEBOOK_APP_ID / OAUTH_FACEBOOK_APP_SECRET       app de Meta con Facebook Login (puede ser la misma app
                                                            de Instagram: el ID de la app, no el de Instagram)
    OAUTH_FACEBOOK_CONFIG_ID / OAUTH_INSTAGRAM_CONFIG_ID    (opcionales) configuraciones de "Facebook Login for
                                                            Business": si están, se piden en lugar de los scopes

Instagram se conecta de dos formas:
    - con "Instagram Login" (OAUTH_INSTAGRAM_APP_ID): solo apps de Meta viejas, Meta ya no lo habilita en apps nuevas;
    - a través de Facebook (si no hay app de Instagram Login pero sí de Facebook): el negocio entra con Facebook y
      Cotorra toma la cuenta profesional de Instagram vinculada a su página (publica por graph.facebook.com).

URLs de retorno a registrar en cada app:
    {COTORRA_URL_PUBLICA}/oauth/instagram/vuelta
    {COTORRA_URL_PUBLICA}/oauth/tiktok/vuelta
    {COTORRA_URL_PUBLICA}/oauth/youtube/vuelta
    {COTORRA_URL_PUBLICA}/oauth/facebook/vuelta
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import requests
from dotenv import dotenv_values

from .config import CONFIG, RAIZ
from .secretos import guardar_en_env

SCOPES_INSTAGRAM = "instagram_business_basic,instagram_business_content_publish,instagram_business_manage_insights"
SCOPES_TIKTOK = "user.info.basic,user.info.stats,video.publish,video.upload,video.list"
# subir videos + leer el canal y las estadísticas de los videos propios
SCOPES_YOUTUBE = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
# listar las páginas, publicar en ellas y leer sus métricas
SCOPES_FACEBOOK = "pages_show_list,pages_manage_posts,pages_read_engagement,read_insights"
# Instagram a través de Facebook: la cuenta profesional de Instagram vinculada a una página
SCOPES_INSTAGRAM_FB = ("instagram_basic,instagram_content_publish,instagram_manage_insights,pages_show_list,"
                       "pages_read_engagement,business_management")


class ErrorOAuth(RuntimeError):
    pass


def ajuste(nombre: str) -> str:
    return (os.environ.get(nombre) or dotenv_values(RAIZ / ".env").get(nombre) or "").strip()


def url_publica() -> str:
    return ajuste("COTORRA_URL_PUBLICA").rstrip("/")


CREDENCIALES = {
    "instagram": ("OAUTH_INSTAGRAM_APP_ID", "OAUTH_INSTAGRAM_APP_SECRET"),
    "tiktok": ("OAUTH_TIKTOK_CLIENT_KEY", "OAUTH_TIKTOK_CLIENT_SECRET"),
    "youtube": ("OAUTH_GOOGLE_CLIENT_ID", "OAUTH_GOOGLE_CLIENT_SECRET"),
    "facebook": ("OAUTH_FACEBOOK_APP_ID", "OAUTH_FACEBOOK_APP_SECRET"),
}


def _tiene(red: str) -> bool:
    return all(ajuste(clave) for clave in CREDENCIALES[red])


def instagram_por_facebook() -> bool:
    """Sin app de "Instagram Login" pero con app de Facebook: Instagram se conecta a través de Facebook."""
    return not _tiene("instagram") and _tiene("facebook")


def disponible(red: str) -> bool:
    """El botón "Conectar con…" funciona si la instalación tiene URL pública y la app de esa red."""
    if not url_publica() or red not in CREDENCIALES:
        return False
    return _tiene(red) or (red == "instagram" and instagram_por_facebook())


def _vuelta(red: str) -> str:
    return f"{url_publica()}/oauth/{red}/vuelta"


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def _guardar(valores: dict[str, str]) -> None:
    """Guarda en el negocio.env del negocio activo (cifrando tokens) y actualiza la configuración en memoria."""
    guardar_en_env(CONFIG.carpeta_negocio / "negocio.env", valores)
    from .config import _MAPA, _convertir
    for clave, valor in valores.items():
        if clave in _MAPA:
            campo, tipo = _MAPA[clave]
            setattr(CONFIG, campo, _convertir(valor, tipo) if valor else ("" if tipo is str else getattr(CONFIG, campo)))


def _json(resp: requests.Response, servicio: str) -> dict:
    try:
        datos = resp.json()
    except ValueError as e:
        raise ErrorOAuth(f"{servicio} respondió algo inesperado ({resp.status_code})") from e
    err = datos.get("error")
    # TikTok responde {"error": {"code": "ok"}} cuando sale bien; Instagram usa error_message con status 400.
    error_real = bool(err) and not (isinstance(err, dict) and err.get("code") == "ok")
    if resp.status_code >= 400 or error_real:
        mensaje = (err.get("message") if isinstance(err, dict) else None) or datos.get("error_description") \
            or datos.get("error_message") or str(err)
        raise ErrorOAuth(f"{servicio}: {mensaje}")
    return datos


# ------------------------------------------------------------------ Instagram (Instagram Login)

def url_instagram(estado: str) -> str:
    if instagram_por_facebook():
        return _dialogo_facebook("instagram", SCOPES_INSTAGRAM_FB, "OAUTH_INSTAGRAM_CONFIG_ID", estado)
    return "https://www.instagram.com/oauth/authorize?" + urlencode({
        "client_id": ajuste("OAUTH_INSTAGRAM_APP_ID"), "redirect_uri": _vuelta("instagram"),
        "response_type": "code", "scope": SCOPES_INSTAGRAM, "state": estado,
    })


def conectar_instagram(codigo: str) -> str:
    """Canjea el código por un token de larga duración (60 días) y lo guarda. Devuelve el @usuario."""
    if instagram_por_facebook():
        return conectar_instagram_por_facebook(codigo)
    corto = _json(requests.post("https://api.instagram.com/oauth/access_token", data={
        "client_id": ajuste("OAUTH_INSTAGRAM_APP_ID"), "client_secret": ajuste("OAUTH_INSTAGRAM_APP_SECRET"),
        "grant_type": "authorization_code", "redirect_uri": _vuelta("instagram"), "code": codigo,
    }, timeout=30), "Instagram")
    largo = _json(requests.get("https://graph.instagram.com/access_token", params={
        "grant_type": "ig_exchange_token", "client_secret": ajuste("OAUTH_INSTAGRAM_APP_SECRET"),
        "access_token": corto["access_token"],
    }, timeout=30), "Instagram")
    yo = _json(requests.get(f"https://graph.instagram.com/{CONFIG.graph_version}/me", params={
        "fields": "user_id,username", "access_token": largo["access_token"]}, timeout=30), "Instagram")
    vence = _ahora() + timedelta(seconds=int(largo.get("expires_in", 5_184_000)))
    _guardar({"IG_API": "instagram", "IG_USER_ID": str(yo.get("user_id") or corto.get("user_id")),
              "IG_ACCESS_TOKEN": largo["access_token"], "IG_USUARIO": yo.get("username", ""),
              "IG_TOKEN_VENCE": vence.isoformat(timespec="seconds")})
    return yo.get("username", "")


def token_instagram() -> str:
    """Devuelve el token vigente; si fue conectado por OAuth y vence en menos de 7 días, lo renueva."""
    if CONFIG.ig_api == "instagram" and CONFIG.ig_token and CONFIG.ig_token_vence:
        vence = datetime.fromisoformat(CONFIG.ig_token_vence)
        if vence - _ahora() < timedelta(days=7):
            nuevo = _json(requests.get("https://graph.instagram.com/refresh_access_token", params={
                "grant_type": "ig_refresh_token", "access_token": CONFIG.ig_token}, timeout=30), "Instagram")
            _guardar({"IG_ACCESS_TOKEN": nuevo["access_token"], "IG_TOKEN_VENCE": (
                _ahora() + timedelta(seconds=int(nuevo.get("expires_in", 5_184_000)))).isoformat(timespec="seconds")})
    return CONFIG.ig_token


# ------------------------------------------------------------------ TikTok (Login Kit v2)

def url_tiktok(estado: str) -> str:
    return "https://www.tiktok.com/v2/auth/authorize/?" + urlencode({
        "client_key": ajuste("OAUTH_TIKTOK_CLIENT_KEY"), "redirect_uri": _vuelta("tiktok"),
        "response_type": "code", "scope": SCOPES_TIKTOK, "state": estado,
    })


def _token_tiktok(datos: dict) -> dict:
    resp = requests.post("https://open.tiktokapis.com/v2/oauth/token/", data={
        "client_key": ajuste("OAUTH_TIKTOK_CLIENT_KEY"), "client_secret": ajuste("OAUTH_TIKTOK_CLIENT_SECRET"), **datos,
    }, headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=30)
    respuesta = _json(resp, "TikTok")
    if not respuesta.get("access_token"):
        raise ErrorOAuth(f"TikTok: {respuesta.get('error_description') or respuesta}")
    return respuesta


def _guardar_tiktok(t: dict, usuario: str | None = None) -> None:
    valores = {"TIKTOK_ACCESS_TOKEN": t["access_token"], "TIKTOK_REFRESH_TOKEN": t.get("refresh_token", ""),
               "TIKTOK_TOKEN_VENCE": (_ahora() + timedelta(seconds=int(t.get("expires_in", 86400)))).isoformat(timespec="seconds")}
    if usuario is not None:
        valores["TIKTOK_USUARIO"] = usuario
    _guardar(valores)


def conectar_tiktok(codigo: str) -> str:
    t = _token_tiktok({"code": codigo, "grant_type": "authorization_code", "redirect_uri": _vuelta("tiktok")})
    usuario = ""
    try:
        info = requests.get("https://open.tiktokapis.com/v2/user/info/", params={"fields": "display_name"},
                            headers={"Authorization": f"Bearer {t['access_token']}"}, timeout=30).json()
        usuario = (info.get("data", {}).get("user") or {}).get("display_name", "")
    except Exception:  # noqa: BLE001 - el nombre es solo informativo
        pass
    _guardar_tiktok(t, usuario)
    return usuario


def token_tiktok() -> str:
    """El token de TikTok dura 24 h: si vence en menos de 10 minutos, se renueva con el refresh token."""
    if CONFIG.tiktok_refresh_token and CONFIG.tiktok_token_vence:
        if datetime.fromisoformat(CONFIG.tiktok_token_vence) - _ahora() < timedelta(minutes=10):
            _guardar_tiktok(_token_tiktok({"grant_type": "refresh_token", "refresh_token": CONFIG.tiktok_refresh_token}))
    return CONFIG.tiktok_token


# ------------------------------------------------------------------ YouTube (Google OAuth)

GOOGLE_AUTORIZAR = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"


def url_youtube(estado: str) -> str:
    return GOOGLE_AUTORIZAR + "?" + urlencode({
        "client_id": ajuste("OAUTH_GOOGLE_CLIENT_ID"), "redirect_uri": _vuelta("youtube"),
        "response_type": "code", "scope": SCOPES_YOUTUBE, "state": estado,
        # offline + consent: Google entrega el refresh token (sin él habría que reconectar cada hora)
        "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true",
    })


def _token_google(datos: dict) -> dict:
    respuesta = _json(requests.post(GOOGLE_TOKEN, data={
        "client_id": ajuste("OAUTH_GOOGLE_CLIENT_ID"), "client_secret": ajuste("OAUTH_GOOGLE_CLIENT_SECRET"), **datos,
    }, timeout=30), "Google")
    if not respuesta.get("access_token"):
        raise ErrorOAuth(f"Google: {respuesta}")
    return respuesta


def _vence_en(segundos) -> str:
    return (_ahora() + timedelta(seconds=int(segundos or 3600))).isoformat(timespec="seconds")


def conectar_youtube(codigo: str) -> str:
    """Canjea el código, guarda los tokens y el canal. Devuelve el nombre del canal."""
    t = _token_google({"code": codigo, "grant_type": "authorization_code", "redirect_uri": _vuelta("youtube")})
    if not t.get("refresh_token"):
        raise ErrorOAuth("Google no entregó el permiso permanente. Quitá el acceso de Cotorra en "
                         "myaccount.google.com/permissions y volvé a conectar.")
    canal = _json(requests.get("https://www.googleapis.com/youtube/v3/channels", params={
        "part": "snippet", "mine": "true"}, headers={"Authorization": f"Bearer {t['access_token']}"}, timeout=30),
        "YouTube")
    items = canal.get("items") or []
    if not items:
        raise ErrorOAuth("Esa cuenta de Google no tiene un canal de YouTube. Creá uno en youtube.com y volvé a "
                         "conectar.")
    nombre = items[0].get("snippet", {}).get("title", "")
    _guardar({"YOUTUBE_REFRESH_TOKEN": t["refresh_token"], "YOUTUBE_ACCESS_TOKEN": t["access_token"],
              "YOUTUBE_TOKEN_VENCE": _vence_en(t.get("expires_in")), "YOUTUBE_CANAL_ID": items[0]["id"],
              "YOUTUBE_CANAL": nombre})
    return nombre


def token_youtube() -> str:
    """El token de Google dura 1 hora: si vence en menos de 5 minutos, se renueva con el refresh token."""
    vence = CONFIG.youtube_token_vence
    if CONFIG.youtube_refresh_token and (not CONFIG.youtube_token or not vence
                                         or datetime.fromisoformat(vence) - _ahora() < timedelta(minutes=5)):
        t = _token_google({"grant_type": "refresh_token", "refresh_token": CONFIG.youtube_refresh_token})
        _guardar({"YOUTUBE_ACCESS_TOKEN": t["access_token"], "YOUTUBE_TOKEN_VENCE": _vence_en(t.get("expires_in"))})
    return CONFIG.youtube_token


# ------------------------------------------------------------------ Facebook (Facebook Login → página)

def _dialogo_facebook(red: str, scopes: str, clave_config: str, estado: str) -> str:
    """Diálogo de Facebook Login. Con una configuración de "Facebook Login for Business" (config_id) los permisos
    salen de esa configuración; si no, se piden con scope."""
    params = {"client_id": ajuste("OAUTH_FACEBOOK_APP_ID"), "redirect_uri": _vuelta(red),
              "response_type": "code", "state": estado}
    config_id = ajuste(clave_config)
    params.update({"config_id": config_id} if config_id else {"scope": scopes})
    return f"https://www.facebook.com/{CONFIG.graph_version}/dialog/oauth?" + urlencode(params)


def url_facebook(estado: str) -> str:
    return _dialogo_facebook("facebook", SCOPES_FACEBOOK, "OAUTH_FACEBOOK_CONFIG_ID", estado)


def _graph(ruta: str, **params) -> dict:
    return _json(requests.get(f"https://graph.facebook.com/{CONFIG.graph_version}/{ruta}", params=params,
                              timeout=30), "Facebook")


def paginas_facebook(token_usuario: str | None = None) -> list[dict]:
    """Páginas que administra la cuenta conectada: [{id, nombre, token}]."""
    datos = _graph("me/accounts", fields="id,name,access_token", limit=100,
                   access_token=token_usuario or CONFIG.fb_user_token)
    return [{"id": p["id"], "nombre": p.get("name", p["id"]), "token": p["access_token"]}
            for p in datos.get("data", []) if p.get("access_token")]


def elegir_pagina_facebook(pagina_id: str) -> str:
    pagina = next((p for p in paginas_facebook() if p["id"] == pagina_id), None)
    if not pagina:
        raise ErrorOAuth("Esa página ya no está disponible para esta cuenta de Facebook.")
    _guardar({"FB_PAGE_ID": pagina["id"], "FB_PAGE_TOKEN": pagina["token"], "FB_PAGINA": pagina["nombre"]})
    return pagina["nombre"]


def _token_largo_facebook(codigo: str, red: str) -> str:
    """Canjea el código del diálogo de Facebook por un token de usuario de larga duración (~60 días)."""
    corto = _graph("oauth/access_token", client_id=ajuste("OAUTH_FACEBOOK_APP_ID"),
                   client_secret=ajuste("OAUTH_FACEBOOK_APP_SECRET"), redirect_uri=_vuelta(red), code=codigo)
    largo = _graph("oauth/access_token", grant_type="fb_exchange_token", client_id=ajuste("OAUTH_FACEBOOK_APP_ID"),
                   client_secret=ajuste("OAUTH_FACEBOOK_APP_SECRET"), fb_exchange_token=corto["access_token"])
    return largo["access_token"]


def cuentas_instagram_por_facebook(token_usuario: str) -> list[dict]:
    """Cuentas profesionales de Instagram vinculadas a las páginas que administra el usuario:
    [{id, usuario, pagina_id, pagina, token}] (el token es el de la página, que no vence)."""
    datos = _graph("me/accounts", fields="id,name,access_token,instagram_business_account{id,username}",
                   limit=100, access_token=token_usuario)
    cuentas = []
    for p in datos.get("data", []):
        ig = p.get("instagram_business_account")
        if ig and p.get("access_token"):
            cuentas.append({"id": ig["id"], "usuario": ig.get("username", ""), "pagina_id": p["id"],
                            "pagina": p.get("name", p["id"]), "token": p["access_token"]})
    return cuentas


def conectar_instagram_por_facebook(codigo: str) -> str:
    """Instagram a través de Facebook: toma la cuenta de Instagram vinculada a la página del negocio (la misma
    página de Facebook si ya está conectada). Devuelve el @usuario."""
    cuentas = cuentas_instagram_por_facebook(_token_largo_facebook(codigo, "instagram"))
    if not cuentas:
        raise ErrorOAuth("No encontramos una cuenta de Instagram profesional vinculada a tus páginas de Facebook. "
                         "Pasá Instagram a cuenta profesional (Empresa o Creador), vinculala a la página del negocio "
                         "desde Meta Business Suite y volvé a conectar, dándole permiso a Cotorra sobre esa página "
                         "y esa cuenta.")
    cuenta = next((c for c in cuentas if c["pagina_id"] == CONFIG.fb_page_id), cuentas[0])
    _guardar({"IG_API": "facebook", "IG_USER_ID": cuenta["id"], "IG_ACCESS_TOKEN": cuenta["token"],
              "IG_USUARIO": cuenta["usuario"], "IG_TOKEN_VENCE": ""})
    return cuenta["usuario"]


def conectar_facebook(codigo: str) -> str:
    """Canjea el código por un token largo de usuario y toma la primera página que administra (se puede cambiar
    en Ajustes). Los tokens de página que salen de un token largo no vencen. Devuelve el nombre de la página."""
    largo = {"access_token": _token_largo_facebook(codigo, "facebook")}
    paginas = paginas_facebook(largo["access_token"])
    if not paginas:
        raise ErrorOAuth("Esa cuenta no administra ninguna página de Facebook (o no le diste permiso a Cotorra "
                         "sobre ella). Los Reels se publican en una página, no en un perfil personal.")
    actual = next((p for p in paginas if p["id"] == CONFIG.fb_page_id), paginas[0])
    _guardar({"FB_USER_TOKEN": largo["access_token"], "FB_PAGE_ID": actual["id"], "FB_PAGE_TOKEN": actual["token"],
              "FB_PAGINA": actual["nombre"]})
    return actual["nombre"]


# ------------------------------------------------------------------ comunes

def url_autorizar(red: str, estado: str) -> str:
    return {"instagram": url_instagram, "tiktok": url_tiktok, "youtube": url_youtube,
            "facebook": url_facebook}[red](estado)


def conectar(red: str, codigo: str) -> str:
    return {"instagram": conectar_instagram, "tiktok": conectar_tiktok, "youtube": conectar_youtube,
            "facebook": conectar_facebook}[red](codigo)


REDES = ("instagram", "tiktok", "youtube", "facebook")


def desconectar(red: str) -> None:
    if red == "instagram":
        _guardar({"IG_API": "", "IG_USER_ID": "", "IG_ACCESS_TOKEN": "", "IG_USUARIO": "", "IG_TOKEN_VENCE": ""})
    elif red == "tiktok":
        _guardar({"TIKTOK_ACCESS_TOKEN": "", "TIKTOK_REFRESH_TOKEN": "", "TIKTOK_TOKEN_VENCE": "", "TIKTOK_USUARIO": ""})
    elif red == "youtube":
        _guardar({"YOUTUBE_REFRESH_TOKEN": "", "YOUTUBE_ACCESS_TOKEN": "", "YOUTUBE_TOKEN_VENCE": "",
                  "YOUTUBE_CANAL_ID": "", "YOUTUBE_CANAL": ""})
    elif red == "facebook":
        _guardar({"FB_PAGE_ID": "", "FB_PAGE_TOKEN": "", "FB_PAGINA": "", "FB_USER_TOKEN": ""})
