"""Cliente de TikTok: Content Posting API (publicar) + Display API (métricas).

Docs: https://developers.tiktok.com/doc/content-posting-api-reference-direct-post
Scopes necesarios: video.publish, video.upload, video.list, user.info.basic.
Mientras tu app no pase la auditoría de TikTok, los posts quedan en privado (SELF_ONLY).
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from ..config import CONFIG
from ..hosting import url_publica

API = "https://open.tiktokapis.com/v2"
MB = 1024 * 1024


class ErrorTikTok(RuntimeError):
    pass


def _headers() -> dict:
    from .. import oauth
    return {"Authorization": f"Bearer {oauth.token_tiktok()}", "Content-Type": "application/json; charset=UTF-8"}


def _post(ruta: str, cuerpo: dict | None = None, params: dict | None = None) -> dict:
    resp = requests.post(f"{API}/{ruta}", headers=_headers(), json=cuerpo or {}, params=params, timeout=60)
    datos = resp.json() if resp.content else {}
    error = datos.get("error", {})
    if resp.status_code >= 400 or (error and error.get("code") not in (None, "ok")):
        raise ErrorTikTok(f"{error.get('message') or resp.text} (código {error.get('code')})")
    return datos.get("data", {})


def info_creador() -> dict:
    """Niveles de privacidad permitidos, duración máxima de video, etc."""
    return _post("post/publish/creator_info/query/")


def _privacidad() -> str:
    permitidas = info_creador().get("privacy_level_options", [])
    if CONFIG.tiktok_privacidad in permitidas:
        return CONFIG.tiktok_privacidad
    return "SELF_ONLY" if "SELF_ONLY" in permitidas else (permitidas or ["SELF_ONLY"])[0]


def _esperar(publish_id: str, limite_s: int = 900) -> dict:
    inicio = time.time()
    while time.time() - inicio < limite_s:
        datos = _post("post/publish/status/fetch/", {"publish_id": publish_id})
        estado = datos.get("status")
        if estado == "PUBLISH_COMPLETE":
            # (sic) TikTok escribe "publicaly" en este campo.
            ids = datos.get("publicaly_available_post_id") or []
            return {"id_externo": str(ids[0]) if ids else publish_id, "estado_tiktok": estado}
        if estado == "FAILED":
            raise ErrorTikTok(f"TikTok rechazó la publicación: {datos.get('fail_reason')}")
        time.sleep(5)
    raise ErrorTikTok("Tiempo de espera agotado; revisá la app de TikTok")


def publicar_video(video: Path, texto: str, portada_ms: int | None = None) -> dict:
    tamano = video.stat().st_size
    if tamano <= 64 * MB:
        trozo, cantidad = tamano, 1
    else:
        trozo = 10 * MB
        cantidad = tamano // trozo  # el último trozo absorbe el resto
    datos = _post("post/publish/video/init/", {
        "post_info": {
            "title": texto[:2200],
            "privacy_level": _privacidad(),
            "disable_duet": False,
            "disable_comment": False,
            "disable_stitch": False,
            "video_cover_timestamp_ms": portada_ms or 1000,
        },
        "source_info": {"source": "FILE_UPLOAD", "video_size": tamano, "chunk_size": trozo,
                        "total_chunk_count": cantidad},
    })
    url_subida, publish_id = datos["upload_url"], datos["publish_id"]
    with video.open("rb") as f:
        for i in range(cantidad):
            inicio = i * trozo
            fin = tamano - 1 if i == cantidad - 1 else inicio + trozo - 1
            f.seek(inicio)
            parte = f.read(fin - inicio + 1)
            resp = requests.put(url_subida, data=parte, timeout=300, headers={
                "Content-Type": "video/mp4",
                "Content-Length": str(len(parte)),
                "Content-Range": f"bytes {inicio}-{fin}/{tamano}",
            })
            if resp.status_code not in (200, 201, 206):
                raise ErrorTikTok(f"Falló la subida del trozo {i + 1}/{cantidad}: {resp.status_code} {resp.text}")
    resultado = _esperar(publish_id)
    resultado["enlace"] = None
    return resultado


def publicar_fotos(imagenes: list[Path], titulo: str, descripcion: str) -> dict:
    """Carrusel de fotos en TikTok. Las URLs deben ser de un dominio verificado en tu app de TikTok."""
    if not 1 <= len(imagenes) <= 35:
        raise ErrorTikTok("TikTok acepta entre 1 y 35 fotos")
    datos = _post("post/publish/content/init/", {
        "post_info": {
            "title": titulo[:90],
            "description": descripcion[:4000],
            "privacy_level": _privacidad(),
            "disable_comment": False,
            "auto_add_music": True,
        },
        "source_info": {
            "source": "PULL_FROM_URL",
            "photo_cover_index": 0,
            "photo_images": [url_publica(p) for p in imagenes],
        },
        "post_mode": "DIRECT_POST",
        "media_type": "PHOTO",
    })
    resultado = _esperar(datos["publish_id"])
    resultado["enlace"] = None
    return resultado


def metricas_recientes(limite: int = 40) -> list[dict]:
    campos = "id,title,video_description,create_time,share_url,view_count,like_count,comment_count,share_count"
    salida, cursor = [], None
    while len(salida) < limite:
        cuerpo = {"max_count": 20}
        if cursor:
            cuerpo["cursor"] = cursor
        datos = _post("video/list/", cuerpo, params={"fields": campos})
        for v in datos.get("videos", []):
            salida.append({
                "plataforma": "tiktok",
                "id_externo": str(v["id"]),
                "tipo": "video",
                "publicado_en": datetime.fromtimestamp(v["create_time"], timezone.utc).isoformat()
                if v.get("create_time") else None,
                "alcance": None,  # TikTok no expone alcance por esta API: se usan las vistas
                "vistas": v.get("view_count"),
                "likes": v.get("like_count"),
                "comentarios": v.get("comment_count"),
                "compartidos": v.get("share_count"),
                "guardados": None,
                "texto": v.get("video_description") or v.get("title"),
                "enlace": v.get("share_url"),
            })
        if not datos.get("has_more"):
            break
        cursor = datos.get("cursor")
    return salida[:limite]


def seguidores() -> int | None:
    """Requiere el scope user.info.stats."""
    resp = requests.get(f"{API}/user/info/", headers=_headers(), params={"fields": "follower_count"}, timeout=30)
    datos = resp.json() if resp.content else {}
    return (datos.get("data", {}).get("user") or {}).get("follower_count")
