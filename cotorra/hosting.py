"""Convierte archivos locales en URLs públicas (Instagram y las fotos de TikTok las necesitan).

Orden de preferencia:
1. COTORRA_HOSTING=s3          -> sube a S3 / Cloudflare R2.
2. COTORRA_URL_BASE_PUBLICA    -> la carpeta contenido/ del negocio está sincronizada en ese hosting.
3. COTORRA_URL_PUBLICA         -> la propia instalación sirve el archivo con un enlace firmado que vence en 48 h.
"""
from __future__ import annotations

import mimetypes
import uuid
from pathlib import Path
from urllib.parse import quote

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import CONFIG

VIGENCIA_ENLACE_S = 48 * 3600


class ErrorHosting(RuntimeError):
    pass


def _firmador() -> URLSafeTimedSerializer:
    from .secretos import clave_app
    return URLSafeTimedSerializer(clave_app(), salt="cotorra-medios")


def url_publica(archivo: Path) -> str:
    if CONFIG.hosting == "s3":
        return _subir_s3(archivo)
    if CONFIG.url_base_publica:
        relativa = archivo.resolve().relative_to(CONFIG.carpeta_contenido.resolve())
        return CONFIG.url_base_publica.rstrip("/") + "/" + quote(relativa.as_posix())
    from .oauth import url_publica as base_instalacion
    if base_instalacion():
        relativa = archivo.resolve().relative_to(CONFIG.carpeta_negocio.resolve()).as_posix()
        token = _firmador().dumps({"n": CONFIG.negocio, "r": relativa})
        return f"{base_instalacion()}/medios/{token}/{quote(archivo.name)}"
    raise ErrorHosting(
        "Instagram necesita los archivos en una URL pública. Configurá COTORRA_URL_PUBLICA (la dirección de esta "
        "instalación), COTORRA_URL_BASE_PUBLICA o COTORRA_HOSTING=s3."
    )


def resolver_enlace(token: str) -> tuple[str, str]:
    """Devuelve (negocio, ruta relativa) de un enlace firmado vigente, o lanza ErrorHosting."""
    try:
        datos = _firmador().loads(token, max_age=VIGENCIA_ENLACE_S)
    except SignatureExpired as e:
        raise ErrorHosting("Enlace vencido") from e
    except BadSignature as e:
        raise ErrorHosting("Enlace inválido") from e
    return datos["n"], datos["r"]


def _subir_s3(archivo: Path) -> str:
    try:
        import boto3  # type: ignore
    except ImportError as e:  # pragma: no cover
        raise ErrorHosting("Para COTORRA_HOSTING=s3 instalá boto3: pip install boto3") from e
    if not (CONFIG.s3_bucket and CONFIG.s3_url_publica):
        raise ErrorHosting("Faltan S3_BUCKET y/o S3_URL_PUBLICA en el .env")
    cliente = boto3.client("s3", endpoint_url=CONFIG.s3_endpoint or None)
    clave = f"cotorra/{uuid.uuid4().hex[:10]}-{archivo.name}"
    tipo = mimetypes.guess_type(archivo.name)[0] or "application/octet-stream"
    cliente.upload_file(str(archivo), CONFIG.s3_bucket, clave, ExtraArgs={"ContentType": tipo})
    return CONFIG.s3_url_publica.rstrip("/") + "/" + quote(clave)
