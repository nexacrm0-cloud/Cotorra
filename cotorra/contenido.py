"""Cola de contenido: cada subcarpeta de contenido/pendiente/ es una publicación.

Estructura de una publicación:
    contenido/pendiente/2026-11-28-lanzamiento/
        01.jpg, 02.jpg ...      -> imágenes (varias = carrusel)
        video.mp4               -> video (reel / TikTok)
        brief.md                -> (opcional) idea, tono, datos para que el agente escriba el texto
        post.json               -> (opcional) {"tipo": "...", "plataformas": [...], "fecha": "...", "texto": "..."}

post.json también acepta "texto_instagram" y "texto_tiktok" para fijar un texto por red.
Tipos válidos en post.json: imagen, carrusel, reel, historia, video, fotos, nota.
Si no hay post.json, el tipo se deduce de los archivos y de un prefijo "historia-" o "nota-" en el nombre.
"""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import CONFIG

IMAGENES = {".jpg", ".jpeg", ".png", ".webp"}
VIDEOS = {".mp4", ".mov"}


@dataclass
class Pieza:
    nombre: str
    carpeta: Path
    imagenes: list[Path] = field(default_factory=list)
    videos: list[Path] = field(default_factory=list)
    brief: str = ""
    tipo: str = ""
    plataformas: list[str] = field(default_factory=list)
    fecha: str | None = None
    texto: str | None = None
    textos: dict = field(default_factory=dict)  # texto por plataforma (lo escribe el módulo creativo)
    generado_por_ia: bool = False
    aprobado: bool = True
    etapa: str | None = None
    portada: Path | None = None        # portada.jpg del reel (gancho completo), si Cotorra la generó
    portada_ms: int | None = None      # momento del video que sirve de portada (TikTok)
    avisos: list[str] = field(default_factory=list)        # problemas que la revisión de calidad no pudo resolver
    correcciones: list[str] = field(default_factory=list)  # lo que la revisión corrigió sola

    @property
    def tiene_guion(self) -> bool:
        return (self.carpeta / "guion.json").exists()

    @property
    def espera_aprobacion(self) -> bool:
        if self.avisos and not self.aprobado:
            return True  # con un problema conocido nunca se publica sola, aunque el piloto automático esté prendido
        return CONFIG.aprobacion_manual and self.generado_por_ia and not self.aprobado

    def texto_para(self, plataforma: str) -> str | None:
        """Instagram y TikTok tienen su texto propio; Facebook usa el de Instagram (mismo público y largo) y
        YouTube el de TikTok (corto, la primera línea sirve de título)."""
        respaldo = {"facebook": "instagram", "youtube": "tiktok"}.get(plataforma)
        return self.textos.get(plataforma) or (self.textos.get(respaldo) if respaldo else None) or self.texto

    @property
    def titulo_corto(self) -> str:
        """Título del brief ("# Título"), para YouTube."""
        return self.brief.split("\n", 1)[0].lstrip("# ").strip() if self.brief else ""

    @property
    def archivos(self) -> list[Path]:
        return self.videos + self.imagenes

    def lista_para_publicar(self) -> bool:
        if self.espera_aprobacion:
            return False
        if not self.fecha:
            return True
        zona = ZoneInfo(CONFIG.zona_horaria)
        momento = datetime.fromisoformat(self.fecha)
        if momento.tzinfo is None:
            momento = momento.replace(tzinfo=zona)
        return datetime.now(zona) >= momento

    def resumen(self) -> dict:
        return {
            "nombre": self.nombre,
            "tipo": self.tipo,
            "plataformas": self.plataformas,
            "archivos": [p.name for p in self.archivos],
            "fecha_programada": self.fecha,
            "lista_para_publicar": self.lista_para_publicar(),
            "espera_aprobacion": self.espera_aprobacion,
            "etapa": self.etapa,
            "avisos": self.avisos,
            "texto_fijado": self.texto,
            "textos_por_plataforma": self.textos,
            "generado_por_ia": self.generado_por_ia,
            "brief": self.brief[:2000],
        }


def _deducir_tipo(nombre: str, imagenes: list[Path], videos: list[Path]) -> str:
    nombre = nombre.lower()
    if nombre.startswith("nota"):
        return "nota"
    if nombre.startswith("historia"):
        return "historia"
    if videos:
        return "reel"
    if len(imagenes) > 1:
        return "carrusel"
    return "imagen"


def _plataformas_por_defecto(tipo: str) -> list[str]:
    if tipo in {"reel", "video"}:
        return ["instagram", "tiktok", "youtube", "facebook"]
    if tipo in {"carrusel", "fotos"}:
        return ["instagram", "tiktok", "facebook"]
    if tipo == "imagen":
        return ["instagram", "facebook"]
    return ["instagram"]


def leer_pieza(carpeta: Path) -> Pieza:
    archivos = sorted(p for p in carpeta.iterdir() if p.is_file() and p.stem != "portada")
    imagenes = [p for p in archivos if p.suffix.lower() in IMAGENES]
    portada = carpeta / "portada.jpg"
    portada_ms = None
    if (carpeta / "portada.json").exists():
        try:
            portada_ms = int(json.loads((carpeta / "portada.json").read_text(encoding="utf-8"))["ms"])
        except (ValueError, KeyError):
            portada_ms = None
    videos = [p for p in archivos if p.suffix.lower() in VIDEOS]
    meta: dict = {}
    if (carpeta / "post.json").exists():
        meta = json.loads((carpeta / "post.json").read_text(encoding="utf-8"))
    brief = (carpeta / "brief.md").read_text(encoding="utf-8") if (carpeta / "brief.md").exists() else ""
    tipo = meta.get("tipo") or _deducir_tipo(carpeta.name, imagenes, videos)
    return Pieza(
        nombre=carpeta.name,
        carpeta=carpeta,
        imagenes=imagenes,
        videos=videos,
        brief=brief,
        tipo=tipo,
        plataformas=meta.get("plataformas") or _plataformas_por_defecto(tipo),
        fecha=meta.get("fecha"),
        texto=meta.get("texto"),
        textos={k: meta[f"texto_{k}"] for k in ("instagram", "tiktok") if meta.get(f"texto_{k}")},
        generado_por_ia=bool(meta.get("generado_por_ia")),
        aprobado=bool(meta.get("aprobado", True)),
        etapa=meta.get("etapa"),
        portada=portada if portada.exists() and videos else None,
        portada_ms=portada_ms if videos else None,
        avisos=meta.get("avisos") or [],
        correcciones=meta.get("correcciones") or [],
    )


def cola() -> list[Pieza]:
    pendiente = CONFIG.carpeta("pendiente")
    return [leer_pieza(c) for c in sorted(pendiente.iterdir()) if c.is_dir()]


def buscar(nombre: str) -> Pieza:
    # El nombre puede venir del agente (texto del modelo): solo una carpeta directa de pendiente/,
    # nunca "../" hacia otro negocio.
    pendiente = CONFIG.carpeta("pendiente")
    if not nombre or "/" in nombre or "\\" in nombre or ".." in nombre:
        raise FileNotFoundError(f"Nombre de pieza no válido: '{nombre}'")
    carpeta = pendiente / nombre
    if carpeta.resolve().parent != pendiente.resolve() or not carpeta.is_dir():
        raise FileNotFoundError(f"No existe la pieza '{nombre}' en contenido/pendiente/")
    return leer_pieza(carpeta)


def archivar(pieza: Pieza, destino: str = "publicado") -> Path:
    """Mueve la carpeta a contenido/publicado/ (o contenido/error/)."""
    final = CONFIG.carpeta(destino) / pieza.nombre
    if final.exists():
        final = final.with_name(f"{pieza.nombre}-{datetime.now():%Y%m%d%H%M%S}")
    shutil.move(str(pieza.carpeta), str(final))
    return final


def _meta(pieza: Pieza) -> tuple[Path, dict]:
    ruta = pieza.carpeta / "post.json"
    return ruta, (json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {})


def actualizar(nombre: str, **cambios) -> Pieza:
    """Cambia campos del post.json de una pieza en cola (aprobado, fecha, texto_instagram, texto_tiktok...)."""
    pieza = buscar(nombre)
    ruta, meta = _meta(pieza)
    meta.update(cambios)
    ruta.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return buscar(nombre)


def descartar(nombre: str) -> None:
    archivar(buscar(nombre), "descartado")


def publicadas(limite: int = 30) -> list[Pieza]:
    carpetas = sorted((c for c in CONFIG.carpeta("publicado").iterdir() if c.is_dir()),
                      key=lambda c: c.stat().st_mtime, reverse=True)
    return [leer_pieza(c) for c in carpetas[:limite]]
