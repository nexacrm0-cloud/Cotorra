"""Publica una pieza de la cola en una plataforma, respetando el modo prueba."""
from __future__ import annotations

import json
import uuid

from . import db
from .config import CONFIG
from .contenido import Pieza

# Qué tipos puede publicar cada plataforma por API.
SOPORTADOS = {
    "instagram": {"imagen", "carrusel", "reel", "video", "historia"},
    "tiktok": {"reel", "video", "carrusel", "fotos", "imagen"},
    "youtube": {"reel", "video"},                       # Shorts: solo video vertical
    "facebook": {"reel", "video", "carrusel", "fotos", "imagen"},
}
REDES = tuple(SOPORTADOS)


def redes_para(pieza: Pieza) -> list[str]:
    """Redes conectadas que pueden publicar esta pieza (y las de SOLO_MANUAL, que quedan anotadas para hacer a
    mano). Así una pieza nunca falla por una red que el negocio no conectó."""
    return [r for r in REDES if CONFIG.red_configurada(r)
            and (pieza.tipo in SOPORTADOS[r] or (r, pieza.tipo) in SOLO_MANUAL)]
# Las Notas de Instagram (y las historias de TikTok) no tienen API pública:
# Cotorra deja el texto listo y te avisa para que lo publiques a mano.
SOLO_MANUAL = {("instagram", "nota"), ("tiktok", "historia"), ("tiktok", "nota")}


def publicar(pieza: Pieza, plataforma: str, texto: str) -> dict:
    tipo = pieza.tipo
    if (plataforma, tipo) in SOLO_MANUAL:
        db.registrar_publicacion(
            plataforma=plataforma, tipo=tipo, id_externo=f"manual-{uuid.uuid4().hex[:8]}",
            texto=texto, carpeta_origen=pieza.nombre, estado="manual_pendiente",
            detalle="Sin API pública: publicalo a mano desde la app.",
        )
        return {"estado": "manual_pendiente",
                "mensaje": f"{plataforma} no permite publicar '{tipo}' por API. Quedó registrado para publicar a mano.",
                "texto": texto}
    if tipo not in SOPORTADOS.get(plataforma, set()):
        raise ValueError(f"{plataforma} no soporta el tipo '{tipo}'")
    if not pieza.archivos:
        raise ValueError(f"La pieza '{pieza.nombre}' no tiene imágenes ni videos")

    if CONFIG.modo_prueba:
        id_externo = f"prueba-{uuid.uuid4().hex[:8]}"
        db.registrar_publicacion(plataforma=plataforma, tipo=tipo, id_externo=id_externo, texto=texto,
                                 carpeta_origen=pieza.nombre, estado="prueba",
                                 detalle=json.dumps([p.name for p in pieza.archivos]))
        return {"estado": "prueba", "id_externo": id_externo,
                "mensaje": "MODO PRUEBA: no se publicó nada de verdad (COTORRA_MODO_PRUEBA=true)."}

    if plataforma == "instagram":
        resultado = _instagram(pieza, texto)
    elif plataforma == "tiktok":
        resultado = _tiktok(pieza, texto)
    elif plataforma == "youtube":
        resultado = _youtube(pieza, texto)
    elif plataforma == "facebook":
        resultado = _facebook(pieza, texto)
    else:
        raise ValueError(f"Plataforma desconocida: {plataforma}")

    db.registrar_publicacion(plataforma=plataforma, tipo=tipo, id_externo=resultado["id_externo"],
                             enlace=resultado.get("enlace"), texto=texto, carpeta_origen=pieza.nombre,
                             estado="publicado")
    return {"estado": "publicado", **resultado}


SEGUNDO_PORTADA = 3.0  # en los reels de Cotorra, a los 3 s el gancho ya está completo


def _portada(pieza: Pieza):
    """Portada del reel. Los que Cotorra renderiza la traen (portada.jpg con el gancho completo). Para los generados
    antes de que existiera, se saca un cuadro del segundo 3; los que subió el dueño quedan como él los armó."""
    if pieza.portada or not pieza.videos or not pieza.generado_por_ia:
        return pieza.portada
    import subprocess
    from .audio import ffmpeg
    destino = pieza.carpeta / "portada.jpg"
    try:
        subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-ss", str(SEGUNDO_PORTADA), "-i", str(pieza.videos[0]),
                        "-frames:v", "1", "-q:v", "2", str(destino)], check=True, timeout=60)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None
    pieza.portada, pieza.portada_ms = destino, int(SEGUNDO_PORTADA * 1000)
    return destino


def _instagram(pieza: Pieza, texto: str) -> dict:
    from .plataformas import instagram as ig

    if not CONFIG.instagram_configurado:
        raise RuntimeError("Instagram no está configurado (IG_USER_ID / IG_ACCESS_TOKEN)")
    if pieza.tipo == "historia":
        return ig.publicar_historia(pieza.archivos[0])
    if pieza.tipo in {"reel", "video"}:
        return ig.publicar_reel(pieza.videos[0], texto, portada=_portada(pieza))
    if pieza.tipo == "carrusel":
        return ig.publicar_carrusel(pieza.archivos[:10], texto)
    return ig.publicar_imagen(pieza.imagenes[0], texto)


def _tiktok(pieza: Pieza, texto: str) -> dict:
    from .plataformas import tiktok as tt

    if not CONFIG.tiktok_configurado:
        raise RuntimeError("TikTok no está configurado (TIKTOK_ACCESS_TOKEN)")
    if pieza.videos:
        _portada(pieza)
        return tt.publicar_video(pieza.videos[0], texto, portada_ms=pieza.portada_ms)
    titulo = texto.split("\n", 1)[0]
    return tt.publicar_fotos(pieza.imagenes[:35], titulo, texto)


def _youtube(pieza: Pieza, texto: str) -> dict:
    from .plataformas import youtube as yt

    if not CONFIG.youtube_configurado:
        raise RuntimeError("YouTube no está conectado")
    # el título sale de la primera línea del texto (la de TikTok está pensada como título); si no hay, el interno
    return yt.publicar_video(pieza.videos[0], texto, titulo="" if (texto or "").strip() else pieza.titulo_corto)


def _facebook(pieza: Pieza, texto: str) -> dict:
    from .plataformas import facebook as fb

    if not CONFIG.facebook_configurado:
        raise RuntimeError("Facebook no está conectado (falta elegir la página)")
    if pieza.videos:
        return fb.publicar_reel(pieza.videos[0], texto)
    return fb.publicar_fotos(pieza.imagenes[:10], texto)
