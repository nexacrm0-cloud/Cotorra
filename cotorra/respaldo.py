"""Respaldo completo de una instalación: negocios, bases de datos, claves y configuración en un .zip.

Las bases SQLite se copian con la API de backup de SQLite, así el respaldo es consistente aunque la app esté corriendo.
OJO: el .zip incluye la clave de cifrado y el .env (credenciales). Guardalo en un lugar seguro.
"""
from __future__ import annotations

import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from .config import CARPETA_NEGOCIOS, RAIZ

PESADOS = {".mp4", ".mov", ".png", ".jpg", ".jpeg", ".webp", ".mp3", ".wav"}


def _copiar_sqlite(origen: Path, destino: Path) -> None:
    fuente = sqlite3.connect(origen)
    copia = sqlite3.connect(destino)
    try:
        fuente.backup(copia)
    finally:
        copia.close()
        fuente.close()


def crear(destino: Path | None = None, sin_medios: bool = False) -> Path:
    carpeta = destino or (RAIZ / "respaldos")
    carpeta.mkdir(parents=True, exist_ok=True)
    archivo = carpeta / f"cotorra-{datetime.now():%Y%m%d-%H%M%S}.zip"
    raices = [p for p in (CARPETA_NEGOCIOS, RAIZ / "datos") if p.exists()]
    with zipfile.ZipFile(archivo, "w", compression=zipfile.ZIP_DEFLATED) as z, tempfile.TemporaryDirectory() as tmp:
        for raiz in raices:
            for ruta in raiz.rglob("*"):
                if not ruta.is_file() or ruta.suffix in {".db-journal", ".db-wal", ".db-shm"}:
                    continue
                if sin_medios and ruta.suffix.lower() in PESADOS:
                    continue
                nombre = (Path(raiz.name) / ruta.relative_to(raiz)).as_posix()  # negocios/... o datos/...
                if ruta.suffix == ".db":
                    copia = Path(tmp) / ruta.name
                    _copiar_sqlite(ruta, copia)
                    z.write(copia, nombre)
                    copia.unlink()
                else:
                    z.write(ruta, nombre)
        if (RAIZ / ".env").exists():
            z.write(RAIZ / ".env", ".env")
    return archivo


def restaurar(archivo: Path) -> None:
    """Restaura un respaldo sobre esta instalación (con la app detenida)."""
    with zipfile.ZipFile(archivo) as z:
        for nombre in z.namelist():
            destino = (RAIZ / nombre).resolve()
            if not destino.is_relative_to(RAIZ.resolve()):
                raise ValueError(f"Ruta insegura en el respaldo: {nombre}")
        z.extractall(RAIZ)
