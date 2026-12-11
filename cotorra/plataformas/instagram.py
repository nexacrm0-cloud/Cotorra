"""Cliente de Instagram Graph API (cuenta profesional: Business o Creator).

Publicación en tres pasos: crear contenedor -> esperar a que esté FINISHED -> media_publish.
Docs: https://developers.facebook.com/docs/instagram-platform/content-publishing
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import requests

from ..config import CONFIG
from ..hosting import url_publica


class ErrorInstagram(RuntimeError):
    pass


def _base() -> str:
    # Cuentas conectadas con "Instagram Login" usan graph.instagram.com; las de Facebook Login, graph.facebook.com.
    host = "graph.instagram.com" if CONFIG.ig_api == "instagram" else "graph.facebook.com"
    return f"https://{host}/{CONFIG.graph_version}"


def _llamar(metodo: str, ruta: str, **params: Any) -> dict:
    from .. import oauth
    params["access_token"] = oauth.token_instagram()
    resp = requests.request(metodo, f"{_base()}/{ruta}", data=params if metodo == "POST" else None,
                            params=params if metodo == "GET" else None, timeout=60)
    datos = resp.json() if resp.content else {}
    if resp.status_code >= 400 or "error" in datos:
        err = datos.get("error", {})
        raise ErrorInstagram(f"{err.get('message', resp.text)} (código {err.get('code')})")
    return datos


def _crear_contenedor(**params: Any) -> str:
    return _llamar("POST", f"{CONFIG.ig_user_id}/media", **params)["id"]


def _esperar(contenedor: str, limite_s: int = 600) -> None:
    inicio = time.time()
    while time.time() - inicio < limite_s:
        estado = _llamar("GET", contenedor, fields="status_code,status").get("status_code")
        if estado == "FINISHED":
            return
        if estado in {"ERROR", "EXPIRED"}:
            detalle = _llamar("GET", contenedor, fields="status").get("status")
            raise ErrorInstagram(f"Instagram rechazó el archivo: {detalle}")
        time.sleep(5)
    raise ErrorInstagram("Tiempo de espera agotado procesando el contenido")


def _publicar(contenedor: str) -> dict:
    _esperar(contenedor)
    media_id = _llamar("POST", f"{CONFIG.ig_user_id}/media_publish", creation_id=contenedor)["id"]
    info = _llamar("GET", media_id, fields="permalink")
    return {"id_externo": media_id, "enlace": info.get("permalink")}


def _es_video(archivo: Path) -> bool:
    return archivo.suffix.lower() in {".mp4", ".mov"}


def publicar_imagen(archivo: Path, texto: str) -> dict:
    return _publicar(_crear_contenedor(image_url=url_publica(archivo), caption=texto))


def publicar_reel(video: Path, texto: str, compartir_en_feed: bool = True, portada: Path | None = None) -> dict:
    extra = {"cover_url": url_publica(portada)} if portada else {}  # sin portada, Instagram usa el primer cuadro
    return _publicar(_crear_contenedor(
        media_type="REELS", video_url=url_publica(video), caption=texto,
        share_to_feed="true" if compartir_en_feed else "false", **extra,
    ))


def publicar_carrusel(archivos: list[Path], texto: str) -> dict:
    if not 2 <= len(archivos) <= 10:
        raise ErrorInstagram("Un carrusel necesita entre 2 y 10 archivos")
    hijos = []
    for archivo in archivos:
        if _es_video(archivo):
            hijo = _crear_contenedor(media_type="VIDEO", video_url=url_publica(archivo), is_carousel_item="true")
        else:
            hijo = _crear_contenedor(image_url=url_publica(archivo), is_carousel_item="true")
        _esperar(hijo)
        hijos.append(hijo)
    return _publicar(_crear_contenedor(media_type="CAROUSEL", children=",".join(hijos), caption=texto))


def publicar_historia(archivo: Path) -> dict:
    clave = "video_url" if _es_video(archivo) else "image_url"
    return _publicar(_crear_contenedor(media_type="STORIES", **{clave: url_publica(archivo)}))


# ---------------------------------------------------------------- métricas

_METRICAS = {
    "REELS": ["reach", "views", "likes", "comments", "shares", "saved", "follows", "profile_visits"],
    "FEED": ["reach", "views", "likes", "comments", "shares", "saved", "follows", "profile_visits"],
    "STORY": ["reach", "views", "replies", "shares"],
}


def _insights(media_id: str, producto: str) -> dict[str, int]:
    metricas = _METRICAS.get(producto, _METRICAS["FEED"])
    try:
        datos = _llamar("GET", f"{media_id}/insights", metric=",".join(metricas))["data"]
        return {d["name"]: (d.get("values") or [{}])[0].get("value", 0) for d in datos}
    except ErrorInstagram:
        # Alguna métrica no está disponible para este post: se piden de a una.
        resultado = {}
        for m in metricas:
            try:
                d = _llamar("GET", f"{media_id}/insights", metric=m)["data"][0]
                resultado[m] = (d.get("values") or [{}])[0].get("value", 0)
            except ErrorInstagram:
                continue
        return resultado


def _tipo_local(media: dict) -> str:
    if media.get("media_product_type") == "STORY":
        return "historia"
    if media.get("media_product_type") == "REELS":
        return "reel"
    if media.get("media_type") == "CAROUSEL_ALBUM":
        return "carrusel"
    return "imagen"


def metricas_recientes(limite: int = 30) -> list[dict]:
    """Métricas de los últimos posts del feed y de las historias activas (24 h)."""
    campos = "id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count"
    medios = _llamar("GET", f"{CONFIG.ig_user_id}/media", fields=campos, limit=limite).get("data", [])
    try:
        medios += _llamar("GET", f"{CONFIG.ig_user_id}/stories", fields=campos).get("data", [])
    except ErrorInstagram:
        pass
    salida = []
    for m in medios:
        ins = _insights(m["id"], m.get("media_product_type", "FEED"))
        salida.append({
            "plataforma": "instagram",
            "id_externo": m["id"],
            "tipo": _tipo_local(m),
            "publicado_en": m.get("timestamp"),
            "alcance": ins.get("reach"),
            "vistas": ins.get("views"),
            "likes": ins.get("likes", m.get("like_count")),
            "comentarios": ins.get("comments", m.get("comments_count")),
            "compartidos": ins.get("shares"),
            "guardados": ins.get("saved"),
            "seguidores_nuevos": ins.get("follows"),
            "visitas_perfil": ins.get("profile_visits"),
            "texto": m.get("caption"),
            "enlace": m.get("permalink"),
        })
    return salida


def seguidores() -> int | None:
    return _llamar("GET", CONFIG.ig_user_id, fields="followers_count").get("followers_count")
