"""Cliente de YouTube: subir Shorts (YouTube Data API v3) y leer sus estadísticas.

Un Short es un video vertical de hasta 3 minutos: los reels de Cotorra sirven tal cual. Se suben con la subida
"reanudable" (un pedido para abrir la sesión y otro con el archivo).
Ojo: mientras el proyecto de Google Cloud no pase la auditoría de YouTube (API Services audit), los videos que se
suben por API quedan en privado aunque se pidan públicos. Cuota por defecto: 10.000 unidades por día y por proyecto;
cada subida cuesta bastante (~1.600), así que alcanza para pocos videos por día hasta que Google amplíe la cuota.
Docs: https://developers.google.com/youtube/v3/docs/videos/insert
"""
from __future__ import annotations

import json
from pathlib import Path

import requests

from ..config import CONFIG

API = "https://www.googleapis.com/youtube/v3"
SUBIDA = "https://www.googleapis.com/upload/youtube/v3/videos"
MAX_TITULO = 100
MAX_DESCRIPCION = 5000
CATEGORIA = "22"  # "People & Blogs": la genérica para negocios


class ErrorYouTube(RuntimeError):
    pass


def _headers() -> dict:
    from .. import oauth
    return {"Authorization": f"Bearer {oauth.token_youtube()}"}


def _revisar(resp: requests.Response) -> dict:
    try:
        datos = resp.json() if resp.content else {}
    except ValueError:
        datos = {}
    if resp.status_code >= 400:
        error = datos.get("error") or {}
        motivo = ((error.get("errors") or [{}])[0]).get("reason", "")
        if motivo == "quotaExceeded":
            raise ErrorYouTube("Se terminó la cuota diaria de la API de YouTube (se renueva a medianoche, hora del "
                               "Pacífico). Para subir más videos por día hay que pedirle a Google más cuota.")
        if motivo in {"uploadLimitExceeded", "youtubeSignupRequired"}:
            raise ErrorYouTube(f"YouTube no deja subir videos a este canal: {error.get('message', motivo)}")
        raise ErrorYouTube(f"{error.get('message') or resp.text[:300]} (HTTP {resp.status_code})")
    return datos


def titulo_y_descripcion(texto: str, titulo: str = "") -> tuple[str, str]:
    """YouTube pide título (máx. 100 caracteres, sin < >) y descripción. El título es la primera línea del texto
    (o el que venga) y siempre lleva #Shorts, que ayuda a que YouTube lo trate como Short."""
    lineas = [x.strip() for x in (texto or "").splitlines() if x.strip()]
    base = (titulo or (lineas[0] if lineas else "") or "Nuevo video").replace("<", "").replace(">", "")
    sufijo = " #Shorts"
    if "#shorts" not in base.lower():
        base = base[:MAX_TITULO - len(sufijo)].rstrip() + sufijo
    descripcion = (texto or "").replace("<", "").replace(">", "")[:MAX_DESCRIPCION]
    return base[:MAX_TITULO], descripcion


def publicar_video(video: Path, texto: str, titulo: str = "") -> dict:
    nombre, descripcion = titulo_y_descripcion(texto, titulo)
    privacidad = CONFIG.youtube_privacidad if CONFIG.youtube_privacidad in {"public", "unlisted", "private"} \
        else "public"
    metadatos = {
        "snippet": {"title": nombre, "description": descripcion, "categoryId": CATEGORIA},
        # un negocio no hace contenido "para chicos": declararlo evita que YouTube desactive comentarios y más
        "status": {"privacyStatus": privacidad, "selfDeclaredMadeForKids": False},
    }
    tamano = video.stat().st_size
    inicio = requests.post(SUBIDA, params={"uploadType": "resumable", "part": "snippet,status"}, timeout=60,
                           headers={**_headers(), "Content-Type": "application/json; charset=UTF-8",
                                    "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(tamano)},
                           data=json.dumps(metadatos))
    _revisar(inicio)
    destino = inicio.headers.get("Location")
    if not destino:
        raise ErrorYouTube("YouTube no abrió la sesión de subida")
    with video.open("rb") as f:
        subida = requests.put(destino, data=f, timeout=900,
                              headers={**_headers(), "Content-Type": "video/mp4", "Content-Length": str(tamano)})
    datos = _revisar(subida)
    if not datos.get("id"):
        raise ErrorYouTube(f"YouTube no devolvió el id del video: {str(datos)[:200]}")
    estado = (datos.get("status") or {}).get("privacyStatus")
    return {"id_externo": datos["id"], "enlace": f"https://www.youtube.com/shorts/{datos['id']}",
            "privacidad": estado}


def _lista_subidas() -> str:
    datos = _revisar(requests.get(f"{API}/channels", headers=_headers(), timeout=30,
                                  params={"part": "contentDetails", "mine": "true"}))
    items = datos.get("items") or []
    if not items:
        raise ErrorYouTube("La cuenta conectada no tiene canal de YouTube")
    return items[0]["contentDetails"]["relatedPlaylists"]["uploads"]


def _entero(valor) -> int | None:
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def metricas_recientes(limite: int = 30) -> list[dict]:
    """Vistas, likes y comentarios de los últimos videos del canal (la API pública no da compartidos ni
    guardados; para eso haría falta YouTube Analytics)."""
    lista = _revisar(requests.get(f"{API}/playlistItems", headers=_headers(), timeout=30, params={
        "part": "contentDetails", "playlistId": _lista_subidas(), "maxResults": min(50, limite)}))
    ids = [i["contentDetails"]["videoId"] for i in lista.get("items", []) if i.get("contentDetails")]
    if not ids:
        return []
    videos = _revisar(requests.get(f"{API}/videos", headers=_headers(), timeout=30, params={
        "part": "snippet,statistics", "id": ",".join(ids)}))
    salida = []
    for v in videos.get("items", []):
        e, s = v.get("statistics") or {}, v.get("snippet") or {}
        salida.append({
            "plataforma": "youtube", "id_externo": v["id"], "tipo": "reel",
            "publicado_en": s.get("publishedAt"), "alcance": None, "vistas": _entero(e.get("viewCount")),
            "likes": _entero(e.get("likeCount")), "comentarios": _entero(e.get("commentCount")),
            "compartidos": None, "guardados": None,
            "texto": s.get("title") or s.get("description"), "enlace": f"https://www.youtube.com/shorts/{v['id']}",
        })
    return salida


def seguidores() -> int | None:
    """Suscriptores (YouTube los redondea, y si el canal los oculta no vienen)."""
    datos = _revisar(requests.get(f"{API}/channels", headers=_headers(), timeout=30,
                                  params={"part": "statistics", "mine": "true"}))
    items = datos.get("items") or []
    if not items or items[0].get("statistics", {}).get("hiddenSubscriberCount"):
        return None
    return _entero(items[0]["statistics"].get("subscriberCount"))
