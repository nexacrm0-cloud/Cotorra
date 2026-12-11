"""Cliente de Facebook (páginas): Reels, fotos y posteos con varias fotos, y sus métricas. Graph API.

Los Reels se suben en tres pasos (abrir la subida, mandar el archivo a rupload.facebook.com, publicar) y no necesitan
URL pública. Las fotos sí: Facebook las descarga desde la URL pública de la instalación, como Instagram.
Requisitos de un Reel en Facebook: vertical 9:16, entre 3 y 90 segundos (los de Cotorra duran 20-45).
Permisos: pages_show_list, pages_manage_posts, pages_read_engagement, read_insights.
Docs: https://developers.facebook.com/docs/video-api/guides/reels-publishing
"""
from __future__ import annotations

import time
from pathlib import Path

import requests

from ..config import CONFIG
from ..hosting import url_publica


class ErrorFacebook(RuntimeError):
    pass


def _base() -> str:
    return f"https://graph.facebook.com/{CONFIG.graph_version}"


def _revisar(resp: requests.Response) -> dict:
    try:
        datos = resp.json() if resp.content else {}
    except ValueError:
        datos = {}
    if resp.status_code >= 400 or "error" in datos:
        error = datos.get("error") or {}
        raise ErrorFacebook(f"{error.get('message') or resp.text[:300]} (código {error.get('code')})")
    return datos


def _llamar(metodo: str, ruta: str, **params) -> dict:
    params["access_token"] = CONFIG.fb_page_token
    if metodo == "GET":
        return _revisar(requests.get(f"{_base()}/{ruta}", params=params, timeout=60))
    return _revisar(requests.post(f"{_base()}/{ruta}", data=params, timeout=120))


# ------------------------------------------------------------------ publicar

def publicar_reel(video: Path, texto: str, espera_max_s: int = 600) -> dict:
    pagina = CONFIG.fb_page_id
    inicio = _llamar("POST", f"{pagina}/video_reels", upload_phase="start")
    video_id = inicio.get("video_id")
    destino = inicio.get("upload_url") or f"https://rupload.facebook.com/video-upload/{CONFIG.graph_version}/{video_id}"
    if not video_id:
        raise ErrorFacebook("Facebook no abrió la subida del Reel")
    tamano = video.stat().st_size
    with video.open("rb") as f:
        _revisar(requests.post(destino, data=f, timeout=900, headers={
            "Authorization": f"OAuth {CONFIG.fb_page_token}", "offset": "0", "file_size": str(tamano)}))
    _llamar("POST", f"{pagina}/video_reels", upload_phase="finish", video_id=video_id, video_state="PUBLISHED",
            description=texto[:2200])
    # Facebook procesa el video después de "publicarlo": se espera a que quede listo para tener el enlace
    limite = time.time() + espera_max_s
    while time.time() < limite:
        estado = _llamar("GET", video_id, fields="status,permalink_url")
        s = estado.get("status") or {}
        if s.get("video_status") == "error" or (s.get("processing_phase") or {}).get("status") == "error":
            raise ErrorFacebook(f"Facebook no pudo procesar el Reel: {s}")
        if s.get("video_status") == "ready":
            enlace = estado.get("permalink_url")
            if enlace and enlace.startswith("/"):
                enlace = "https://www.facebook.com" + enlace
            return {"id_externo": video_id, "enlace": enlace}
        time.sleep(5)
    return {"id_externo": video_id, "enlace": None}  # sigue procesándose: igual quedó publicado


def publicar_foto(imagen: Path, texto: str) -> dict:
    datos = _llamar("POST", f"{CONFIG.fb_page_id}/photos", url=url_publica(imagen), message=texto[:5000])
    return {"id_externo": datos.get("post_id") or datos["id"], "enlace": None}


def publicar_fotos(imagenes: list[Path], texto: str) -> dict:
    """Un posteo con varias fotos (el "carrusel" de Facebook): se suben sin publicar y se adjuntan a un post."""
    if len(imagenes) == 1:
        return publicar_foto(imagenes[0], texto)
    ids = [_llamar("POST", f"{CONFIG.fb_page_id}/photos", url=url_publica(i), published="false")["id"]
           for i in imagenes[:10]]
    adjuntos = {f"attached_media[{n}]": f'{{"media_fbid":"{i}"}}' for n, i in enumerate(ids)}
    datos = _llamar("POST", f"{CONFIG.fb_page_id}/feed", message=texto[:5000], **adjuntos)
    return {"id_externo": datos["id"], "enlace": f"https://www.facebook.com/{datos['id']}"}


# ------------------------------------------------------------------ métricas

def _valor(insights: dict, nombre: str):
    for m in insights.get("data", []):
        if m.get("name") == nombre and m.get("values"):
            return m["values"][0].get("value")
    return None


def metricas_recientes(limite: int = 25) -> list[dict]:
    reels = _llamar("GET", f"{CONFIG.fb_page_id}/video_reels", fields="id,description,created_time,permalink_url",
                    limit=limite)
    salida = []
    for r in reels.get("data", []):
        try:
            ins = _llamar("GET", f"{r['id']}/video_insights", metric=(
                "blue_reels_play_count,post_impressions_unique,post_video_social_actions,"
                "post_video_likes_by_reaction_type"))
        except ErrorFacebook:
            ins = {}  # un reel recién subido todavía no tiene métricas
        acciones = _valor(ins, "post_video_social_actions") or {}
        reacciones = _valor(ins, "post_video_likes_by_reaction_type") or {}
        enlace = r.get("permalink_url")
        salida.append({
            "plataforma": "facebook", "id_externo": r["id"], "tipo": "reel", "publicado_en": r.get("created_time"),
            "alcance": _valor(ins, "post_impressions_unique"), "vistas": _valor(ins, "blue_reels_play_count"),
            "likes": sum(reacciones.values()) if isinstance(reacciones, dict) and reacciones else None,
            "comentarios": acciones.get("COMMENT") if isinstance(acciones, dict) else None,
            "compartidos": acciones.get("SHARE") if isinstance(acciones, dict) else None,
            "guardados": None, "texto": r.get("description"),
            "enlace": ("https://www.facebook.com" + enlace) if enlace and enlace.startswith("/") else enlace,
        })
    return salida


def seguidores() -> int | None:
    datos = _llamar("GET", CONFIG.fb_page_id, fields="followers_count,fan_count")
    return datos.get("followers_count") or datos.get("fan_count")
