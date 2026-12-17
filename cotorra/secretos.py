"""Cifrado de tokens y credenciales guardados en disco (Fernet: AES-128 + HMAC).

La clave sale de COTORRA_CLAVE_CIFRADO (.env) o, si no está, se genera en datos/clave_cifrado.key.
Respaldá esa clave junto con los datos: sin ella los tokens guardados no se pueden leer.
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from dotenv import dotenv_values, set_key

RAIZ = Path(__file__).resolve().parent.parent
ARCHIVO_CLAVE = RAIZ / "datos" / "clave_cifrado.key"
PREFIJO = "enc:"

# Claves de negocio.env que siempre se guardan cifradas.
SECRETOS = {"IG_ACCESS_TOKEN", "TIKTOK_ACCESS_TOKEN", "TIKTOK_REFRESH_TOKEN", "META_ADS_TOKEN", "TIKTOK_ADS_TOKEN",
            "YOUTUBE_REFRESH_TOKEN", "YOUTUBE_ACCESS_TOKEN", "FB_PAGE_TOKEN", "FB_USER_TOKEN"}


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    clave = os.environ.get("COTORRA_CLAVE_CIFRADO") or dotenv_values(RAIZ / ".env").get("COTORRA_CLAVE_CIFRADO")
    if not clave:
        ARCHIVO_CLAVE.parent.mkdir(parents=True, exist_ok=True)
        if not ARCHIVO_CLAVE.exists():
            ARCHIVO_CLAVE.write_bytes(Fernet.generate_key())
        clave = ARCHIVO_CLAVE.read_text(encoding="utf-8").strip()
    return Fernet(clave.encode() if isinstance(clave, str) else clave)


def cifrar(texto: str) -> str:
    if not texto or texto.startswith(PREFIJO):
        return texto
    return PREFIJO + _fernet().encrypt(texto.encode()).decode()


def descifrar(valor: str) -> str:
    if not valor or not valor.startswith(PREFIJO):
        return valor
    try:
        return _fernet().decrypt(valor[len(PREFIJO):].encode()).decode()
    except InvalidToken as e:
        raise RuntimeError("No se pudo descifrar un token: ¿cambió la clave de cifrado?") from e


# Caracteres de control y saltos de línea Unicode: un \r suelto partiría el valor en una clave nueva del .env.
_CONTROL = re.compile(r"[\x00-\x1f\x7f\x85  ]")


def leer_env(archivo: Path) -> dict[str, str | None]:
    """Lee un negocio.env tal cual está escrito.

    Sin interpolación: python-dotenv reemplaza ${VAR} por variables del entorno del servidor,
    y estos archivos los escriben los usuarios (formulario de Ajustes) y las redes (nombres de cuenta).
    """
    return dotenv_values(archivo, interpolate=False)


def guardar_en_env(archivo: Path, valores: dict[str, str]) -> None:
    """Escribe claves en un .env, cifrando las que son secretas."""
    if not archivo.exists():
        archivo.write_text("", encoding="utf-8")
    for clave, valor in valores.items():
        valor = _CONTROL.sub("", valor or "").strip()
        set_key(str(archivo), clave, cifrar(valor) if clave in SECRETOS else valor, quote_mode="never")


def cifrar_existentes(archivo: Path) -> int:
    """Migra tokens guardados en texto plano a cifrados. Devuelve cuántos cifró."""
    if not archivo.exists():
        return 0
    actuales = leer_env(archivo)
    pendientes = {k: v for k, v in actuales.items() if k in SECRETOS and v and not v.startswith(PREFIJO)}
    if pendientes:
        guardar_en_env(archivo, pendientes)
    return len(pendientes)


def clave_app() -> str:
    """Clave para firmar sesiones y enlaces públicos de archivos (COTORRA_SECRETO o datos/secreto.txt)."""
    valor = os.environ.get("COTORRA_SECRETO") or dotenv_values(RAIZ / ".env").get("COTORRA_SECRETO")
    if valor:
        return valor
    archivo = RAIZ / "datos" / "secreto.txt"
    archivo.parent.mkdir(parents=True, exist_ok=True)
    if not archivo.exists():
        import secrets
        archivo.write_text(secrets.token_urlsafe(48), encoding="utf-8")
    return archivo.read_text(encoding="utf-8").strip()
