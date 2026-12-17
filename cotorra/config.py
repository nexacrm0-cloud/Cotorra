"""Configuración de Cotorra.

Hay dos niveles:
- Global (.env en la raíz): clave de Claude, modelo, modo prueba, hosting S3 compartido, voz.
- Por negocio (negocios/<slug>/negocio.env): cuentas de Instagram/TikTok, anuncios y topes de gasto.

Las credenciales de plataformas y los topes de gasto se leen SOLO del archivo del negocio,
así un negocio nunca puede publicar o gastar con las cuentas de otro.
"""
from __future__ import annotations

import math
import os
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_NEGOCIOS = RAIZ / "negocios"
load_dotenv(RAIZ / ".env")  # deja ANTHROPIC_API_KEY disponible para el SDK

# Claves que solo pueden venir del negocio.env de cada negocio.
SOLO_NEGOCIO = ("IG_", "META_AD", "META_PAGE", "META_PAIS", "TIKTOK_", "YOUTUBE_", "FB_", "PROMO_",
                "COTORRA_URL_BASE_PUBLICA")

# Ajustes generales que cada negocio puede elegir para sí (los escribe el formulario de Ajustes).
# Todo lo demás (proveedor y modelos de IA, sus URLs, hosting, S3, versión de la API de Meta)
# sale solo de la configuración global: un negocio.env no puede redirigir las claves del operador.
AJUSTES_NEGOCIO = frozenset({
    "COTORRA_MODO_PRUEBA", "COTORRA_AUTOPILOTO", "COTORRA_CADA_MINUTOS", "COTORRA_APROBACION_MANUAL",
    "COTORRA_ESTILO_VIDEO", "COTORRA_MUSICA", "COTORRA_VOZ", "ELEVENLABS_VOZ", "COTORRA_SUBTITULOS",
})


def clave_de_negocio(clave: str) -> bool:
    """True si la clave puede venir del negocio.env de un negocio."""
    return clave.startswith(SOLO_NEGOCIO) or clave in AJUSTES_NEGOCIO


def _fuente_global() -> dict[str, str]:
    valores = {k: v or "" for k, v in dotenv_values(RAIZ / ".env").items()}
    # Las variables del entorno (Coolify, Docker) pisan al archivo: las de Cotorra y cualquier otra que mapee a un ajuste.
    valores.update({k: v for k, v in os.environ.items() if k.startswith(("COTORRA_", "S3_")) or k in _MAPA})
    return {k: v for k, v in valores.items() if not k.startswith(SOLO_NEGOCIO)}


@dataclass
class Config:
    negocio: str = ""
    carpeta_negocio: Path = RAIZ
    # General
    modo_prueba: bool = True
    proveedor: str = "anthropic"  # anthropic (Claude) | ollama (Ollama Cloud) | groq (GroqCloud)
    modelo: str = "claude-opus-5-5"
    modelo_agente: str = ""        # vacío = el mismo que "modelo"
    modelo_vision: str = ""        # para describir fotos; vacío = el que corresponda al proveedor
    ollama_url: str = "https://ollama.com/v1"
    groq_url: str = "https://api.groq.com/openai/v1"
    esfuerzo: str = "medium"
    zona_horaria: str = "America/Argentina/Buenos_Aires"
    max_publicaciones_por_ciclo: int = 2
    cola_minima: int = 3          # si hay menos piezas en cola, el agente crea contenido nuevo
    voz: str = "edge"             # edge (gratis) | elevenlabs (más natural, pago) | ninguna
    elevenlabs_voz: str = ""      # id de la voz de ElevenLabs del negocio
    elevenlabs_modelo: str = "eleven_v4"
    elevenlabs_acento: bool = True  # pide el acento del país del negocio (modelos v3/v4)
    autopiloto: bool = False      # la web corre ciclos automáticos para este negocio
    cada_minutos: int = 180       # cada cuánto corre el ciclo automático
    aprobacion_manual: bool = True  # el contenido creado por IA espera aprobación antes de publicarse
    estilo_video: str = "oscuro"  # oscuro | claro | bloques | foto
    musica: str = "auto"          # auto | ninguna | un género de musica.GENEROS
    fotos_libres: bool = True  # fotos de Pexels/Openverse en escenas sin foto propia
    revisar_calidad: bool = True  # segunda lectura de cada guion antes de renderizar (datos inventados, etc.)
    revision_doble: bool = False  # dos lecturas por guion: atrapa más datos dudosos, el doble de tokens
    subtitulos: bool = True       # subtítulos sincronizados con la voz en off
    # Rutas (dependen del negocio)
    carpeta_contenido: Path = RAIZ / "contenido"
    ruta_db: Path = RAIZ / "datos" / "cotorra.db"
    ruta_marca: Path = RAIZ / "marca.md"
    # Hosting
    hosting: str = "url_base"
    url_base_publica: str = ""
    s3_bucket: str = ""
    s3_endpoint: str = ""
    s3_url_publica: str = ""
    # Instagram
    ig_user_id: str = ""
    ig_token: str = ""
    ig_api: str = "facebook"      # facebook (graph.facebook.com) | instagram (Instagram Login, graph.instagram.com)
    ig_usuario: str = ""
    ig_token_vence: str = ""
    graph_version: str = "v24.0"
    # Meta Ads
    meta_ad_account_id: str = ""
    meta_page_id: str = ""
    meta_ads_token: str = ""
    meta_pais_objetivo: str = "AR"
    # TikTok
    tiktok_token: str = ""
    tiktok_refresh_token: str = ""
    tiktok_token_vence: str = ""
    tiktok_usuario: str = ""
    tiktok_privacidad: str = "SELF_ONLY"
    # YouTube (Shorts): conectado con Google; el token de acceso dura 1 h y se renueva con el refresh token
    youtube_refresh_token: str = ""
    youtube_token: str = ""
    youtube_token_vence: str = ""
    youtube_canal_id: str = ""
    youtube_canal: str = ""
    youtube_privacidad: str = "public"   # public | unlisted | private
    # Facebook (Reels y posts en una página): token de la página, que no vence si sale de un token largo
    fb_page_id: str = ""
    fb_page_token: str = ""
    fb_pagina: str = ""
    fb_user_token: str = ""              # para listar las páginas y cambiar de página sin reconectar
    tiktok_ads_token: str = ""
    tiktok_advertiser_id: str = ""
    tiktok_identity_id: str = ""
    tiktok_location_ids: str = ""
    # Promoción
    modo_promocion: str = "proponer"
    presupuesto_diario_max: float = 5.0
    dias_max: int = 3
    gasto_mensual_max: float = 50.0

    @property
    def instagram_configurado(self) -> bool:
        return bool(self.ig_user_id and self.ig_token)

    @property
    def tiktok_configurado(self) -> bool:
        return bool(self.tiktok_token)

    @property
    def youtube_configurado(self) -> bool:
        return bool(self.youtube_refresh_token or self.youtube_token)

    @property
    def facebook_configurado(self) -> bool:
        return bool(self.fb_page_id and self.fb_page_token)

    def red_configurada(self, red: str) -> bool:
        return {"instagram": self.instagram_configurado, "tiktok": self.tiktok_configurado,
                "youtube": self.youtube_configurado, "facebook": self.facebook_configurado}.get(red, False)

    def carpeta(self, nombre: str) -> Path:
        ruta = self.carpeta_contenido / nombre
        ruta.mkdir(parents=True, exist_ok=True)
        return ruta


# variable de entorno -> (campo, tipo)
_MAPA = {
    "COTORRA_MODO_PRUEBA": ("modo_prueba", bool),
    "COTORRA_PROVEEDOR": ("proveedor", str),
    "COTORRA_MODELO": ("modelo", str),
    "COTORRA_MODELO_AGENTE": ("modelo_agente", str),
    "COTORRA_MODELO_VISION": ("modelo_vision", str),
    "OLLAMA_BASE_URL": ("ollama_url", str),
    "GROQ_BASE_URL": ("groq_url", str),
    "COTORRA_ESFUERZO": ("esfuerzo", str),
    "COTORRA_ZONA_HORARIA": ("zona_horaria", str),
    "COTORRA_MAX_PUBLICACIONES_POR_CICLO": ("max_publicaciones_por_ciclo", int),
    "COTORRA_COLA_MINIMA": ("cola_minima", int),
    "COTORRA_VOZ": ("voz", str),
    "ELEVENLABS_VOZ": ("elevenlabs_voz", str),
    "ELEVENLABS_MODELO": ("elevenlabs_modelo", str),
    "ELEVENLABS_ACENTO": ("elevenlabs_acento", bool),
    "COTORRA_AUTOPILOTO": ("autopiloto", bool),
    "COTORRA_CADA_MINUTOS": ("cada_minutos", int),
    "COTORRA_APROBACION_MANUAL": ("aprobacion_manual", bool),
    "COTORRA_ESTILO_VIDEO": ("estilo_video", str),
    "COTORRA_MUSICA": ("musica", str),
    "COTORRA_REVISAR_CALIDAD": ("revisar_calidad", bool),
    "COTORRA_FOTOS_LIBRES": ("fotos_libres", bool),
    "COTORRA_REVISION_DOBLE": ("revision_doble", bool),
    "COTORRA_SUBTITULOS": ("subtitulos", bool),
    "COTORRA_HOSTING": ("hosting", str),
    "COTORRA_URL_BASE_PUBLICA": ("url_base_publica", str),
    "S3_BUCKET": ("s3_bucket", str),
    "S3_ENDPOINT_URL": ("s3_endpoint", str),
    "S3_URL_PUBLICA": ("s3_url_publica", str),
    "IG_USER_ID": ("ig_user_id", str),
    "IG_ACCESS_TOKEN": ("ig_token", str),
    "IG_API": ("ig_api", str),
    "IG_USUARIO": ("ig_usuario", str),
    "IG_TOKEN_VENCE": ("ig_token_vence", str),
    "META_GRAPH_VERSION": ("graph_version", str),
    "META_AD_ACCOUNT_ID": ("meta_ad_account_id", str),
    "META_PAGE_ID": ("meta_page_id", str),
    "META_ADS_TOKEN": ("meta_ads_token", str),
    "META_PAIS_OBJETIVO": ("meta_pais_objetivo", str),
    "TIKTOK_ACCESS_TOKEN": ("tiktok_token", str),
    "TIKTOK_REFRESH_TOKEN": ("tiktok_refresh_token", str),
    "TIKTOK_TOKEN_VENCE": ("tiktok_token_vence", str),
    "TIKTOK_USUARIO": ("tiktok_usuario", str),
    "TIKTOK_PRIVACIDAD": ("tiktok_privacidad", str),
    "TIKTOK_ADS_TOKEN": ("tiktok_ads_token", str),
    "YOUTUBE_REFRESH_TOKEN": ("youtube_refresh_token", str),
    "YOUTUBE_ACCESS_TOKEN": ("youtube_token", str),
    "YOUTUBE_TOKEN_VENCE": ("youtube_token_vence", str),
    "YOUTUBE_CANAL_ID": ("youtube_canal_id", str),
    "YOUTUBE_CANAL": ("youtube_canal", str),
    "YOUTUBE_PRIVACIDAD": ("youtube_privacidad", str),
    "FB_PAGE_ID": ("fb_page_id", str),
    "FB_PAGE_TOKEN": ("fb_page_token", str),
    "FB_PAGINA": ("fb_pagina", str),
    "FB_USER_TOKEN": ("fb_user_token", str),
    "TIKTOK_ADVERTISER_ID": ("tiktok_advertiser_id", str),
    "TIKTOK_IDENTITY_ID": ("tiktok_identity_id", str),
    "TIKTOK_LOCATION_IDS": ("tiktok_location_ids", str),
    "PROMO_MODO": ("modo_promocion", str),
    "PROMO_PRESUPUESTO_DIARIO_MAX": ("presupuesto_diario_max", float),
    "PROMO_DIAS_MAX": ("dias_max", int),
    "PROMO_GASTO_MENSUAL_MAX": ("gasto_mensual_max", float),
}


def _convertir(valor: str, tipo: type):
    valor = valor.strip()
    if tipo is bool:
        return valor.lower() in {"1", "true", "si", "sí", "yes", "on"}
    if tipo is int:
        return int(float(valor))
    if tipo is float:
        return float(valor)
    return valor


def construir(negocio: str = "") -> Config:
    fuente = _fuente_global()
    cfg = Config()
    if negocio:
        carpeta = CARPETA_NEGOCIOS / negocio
        if not carpeta.is_dir():
            raise FileNotFoundError(f"No existe el negocio '{negocio}'. Crealo con: python -m cotorra negocio nuevo")
        archivo = carpeta / "negocio.env"
        if archivo.exists():
            from .secretos import cifrar_existentes, descifrar, leer_env
            cifrar_existentes(archivo)  # tokens viejos en texto plano pasan a cifrados
            fuente.update({k: descifrar(v or "") for k, v in leer_env(archivo).items() if clave_de_negocio(k)})
        cfg.negocio = negocio
        cfg.carpeta_negocio = carpeta
        cfg.carpeta_contenido = carpeta / "contenido"
        cfg.ruta_db = carpeta / "cotorra.db"
        cfg.ruta_marca = carpeta / "marca.md"
    for clave, (campo, tipo) in _MAPA.items():
        if fuente.get(clave, "").strip():
            try:
                valor = _convertir(fuente[clave], tipo)
            except (ValueError, OverflowError):
                continue  # un número mal escrito deja el valor por defecto en vez de romper todo el negocio
            if tipo in (int, float) and (not math.isfinite(valor) or valor < 0):
                continue  # topes de gasto infinitos o negativos no valen
            setattr(cfg, campo, valor)
    return cfg


# El negocio activo vive en un ContextVar: cada solicitud web y cada hilo de trabajo tiene el suyo,
# así dos usuarios simultáneos nunca comparten configuración ni credenciales.
_actual: ContextVar[Config] = ContextVar("cotorra_config", default=construir())


class _ConfigActual:
    """Fachada: `CONFIG.algo` lee la configuración del contexto actual."""

    def __getattr__(self, nombre: str):
        return getattr(_actual.get(), nombre)

    def __setattr__(self, nombre: str, valor) -> None:
        setattr(_actual.get(), nombre, valor)


CONFIG = _ConfigActual()


def activar(negocio: str) -> Config:
    """Activa un negocio en el contexto actual (solicitud, hilo o comando)."""
    cfg = construir(negocio)
    _actual.set(cfg)
    return cfg


def negocios_existentes() -> list[str]:
    if not CARPETA_NEGOCIOS.exists():
        return []
    return sorted(c.name for c in CARPETA_NEGOCIOS.iterdir() if (c / "perfil.json").exists())
