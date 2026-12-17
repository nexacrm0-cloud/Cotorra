"""Biblioteca de fotos y clips reales de cada negocio, para usar de fondo en los videos.

Cada archivo subido se normaliza (las fotos se re-codifican: sin metadatos, orientación corregida, máx. 2160 px)
y lleva una descripción corta, escrita por el dueño o generada por Claude mirando la imagen.
"""
from __future__ import annotations

import io
import json
import subprocess
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageOps

from .config import CONFIG

FOTOS = {".jpg", ".jpeg", ".png", ".webp", ".heic"}
CLIPS = {".mp4", ".mov", ".m4v", ".webm"}
MAX_BYTES = 80 * 1024 * 1024
MAX_SEGUNDOS_CLIP = 60
# Una foto de 40 MP decodificada ocupa ~120 MB. Una imagen chica en bytes pero enorme en píxeles (una "bomba"
# de descompresión) podría pedir gigas al decodificarla y tumbar el servidor de todos los negocios.
MAX_PIXELES = 40_000_000
# ffmpeg solo abre el archivo subido como contenedor de video: una lista HLS o concat disfrazada de .mp4 podría
# hacerle leer otros archivos del servidor o pedir URLs internas.
SOLO_CONTENEDORES_VIDEO = ["-format_whitelist", "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm", "-protocol_whitelist", "file"]
# Transcodificaciones simultáneas (ffmpeg / Pillow) entre todos los negocios: el resto espera su turno.
_PROCESANDO = threading.BoundedSemaphore(2)


class ErrorBiblioteca(ValueError):
    pass


def abrir_imagen(contenido: bytes) -> Image.Image:
    """Abre una imagen subida, rechazando las de demasiados píxeles antes de decodificarla."""
    try:
        imagen = Image.open(io.BytesIO(contenido))  # solo lee el encabezado
    except Exception as e:  # noqa: BLE001 - archivo dañado o no es una imagen
        raise ErrorBiblioteca("No se pudo leer la imagen.") from e
    if imagen.width * imagen.height > MAX_PIXELES:
        raise ErrorBiblioteca(f"La imagen es demasiado grande ({imagen.width}×{imagen.height} píxeles).")
    try:
        return ImageOps.exif_transpose(imagen).convert("RGB")
    except Exception as e:  # noqa: BLE001
        raise ErrorBiblioteca("No se pudo leer la imagen.") from e


def carpeta() -> Path:
    ruta = CONFIG.carpeta_negocio / "biblioteca"
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def _indice() -> Path:
    return carpeta() / "biblioteca.json"


def listar() -> list[dict]:
    if not _indice().exists():
        return []
    return json.loads(_indice().read_text(encoding="utf-8"))


def _guardar(items: list[dict]) -> None:
    _indice().write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


def buscar(archivo: str) -> dict | None:
    return next((i for i in listar() if i["archivo"] == archivo), None)


def ruta(archivo: str) -> Path:
    if not buscar(archivo):
        raise ErrorBiblioteca(f"'{archivo}' no está en la biblioteca")
    return carpeta() / archivo


def miniatura(archivo: str) -> Path:
    return carpeta() / "miniaturas" / (Path(archivo).stem + ".jpg")


def _ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def agregar(nombre_original: str, contenido: bytes, descripcion: str = "", solo_fotos: bool = False) -> dict:
    """Agrega un archivo a la biblioteca. Bloquea (Pillow, ffmpeg): desde la web, llamala en un hilo."""
    extension = Path(nombre_original).suffix.lower()
    if len(contenido) > MAX_BYTES:
        raise ErrorBiblioteca("El archivo supera los 80 MB.")
    if extension not in (FOTOS if solo_fotos else FOTOS | CLIPS):
        raise ErrorBiblioteca("Formato no soportado. Subí fotos (JPG, PNG, WEBP)"
                              + ("." if solo_fotos else " o clips (MP4, MOV)."))
    with _PROCESANDO:
        return _agregar(nombre_original, extension, contenido, descripcion)


def _agregar(nombre_original: str, extension: str, contenido: bytes, descripcion: str) -> dict:
    identificador = uuid.uuid4().hex[:10]
    (carpeta() / "miniaturas").mkdir(exist_ok=True)

    if extension in FOTOS:
        imagen = abrir_imagen(contenido)
        imagen.thumbnail((2160, 2160))
        archivo = f"foto-{identificador}.jpg"
        imagen.save(carpeta() / archivo, quality=90)
        imagen.copy().resize((240, int(240 * imagen.height / imagen.width))).save(miniatura(archivo), quality=80)
        tipo, duracion = "foto", None
    else:
        crudo = carpeta() / f"subida-{identificador}{extension}"
        crudo.write_bytes(contenido)
        archivo = f"clip-{identificador}.mp4"
        try:
            # Normaliza a MP4 vertical 1080x1920 30 fps sin audio (recorte "cover"), máximo 60 s.
            subprocess.run([
                _ffmpeg(), "-y", "-loglevel", "error", *SOLO_CONTENEDORES_VIDEO, "-i", str(crudo),
                "-t", str(MAX_SEGUNDOS_CLIP), "-an",
                "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", str(carpeta() / archivo),
            ], check=True, timeout=300)
            subprocess.run([_ffmpeg(), "-y", "-loglevel", "error", "-ss", "0.5", "-i", str(carpeta() / archivo),
                            "-frames:v", "1", "-vf", "scale=240:-1", str(miniatura(archivo))], check=True, timeout=60)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            (carpeta() / archivo).unlink(missing_ok=True)
            raise ErrorBiblioteca("No se pudo procesar el video. Probá con un MP4 o MOV.") from e
        finally:
            crudo.unlink(missing_ok=True)
        import imageio_ffmpeg
        duracion = round(imageio_ffmpeg.count_frames_and_secs(str(carpeta() / archivo))[1], 1)
        tipo = "clip"

    item = {"archivo": archivo, "tipo": tipo, "descripcion": descripcion.strip()[:300], "duracion": duracion,
            "nombre_original": Path(nombre_original).name[:120],
            "subido_en": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    items = listar()
    items.append(item)
    _guardar(items)
    return item


def describir(archivo: str) -> str:
    """Pide a Claude una descripción corta mirando la foto (o un cuadro del clip) y la guarda."""
    import base64
    from . import ia, negocios
    item = buscar(archivo)
    if not item:
        raise ErrorBiblioteca("No existe")
    imagen = miniatura(archivo) if item["tipo"] == "clip" else carpeta() / archivo
    if item["tipo"] == "foto":
        # una versión mediana alcanza para describir y gasta menos
        buffer = io.BytesIO()
        img = Image.open(imagen)
        img.thumbnail((800, 800))
        img.save(buffer, format="JPEG", quality=85)
        datos = buffer.getvalue()
    else:
        datos = imagen.read_bytes()
    nicho = negocios.cargar_perfil(CONFIG.negocio).nicho if CONFIG.negocio else "un negocio"
    texto = ia.describir_imagen(
        base64.standard_b64encode(datos).decode(),
        f"Es {'un cuadro de un video' if item['tipo'] == 'clip' else 'una foto'} de {nicho}. Describí en una sola "
        "frase corta (máximo 15 palabras) qué se ve, para elegirla después como fondo de un video. Solo la frase.")
    actualizar(archivo, descripcion=texto)
    return texto


def actualizar(archivo: str, **cambios) -> None:
    items = listar()
    for item in items:
        if item["archivo"] == archivo:
            item.update({k: v for k, v in cambios.items() if k in {"descripcion"}})
    _guardar(items)


def marcar_libre(archivo: str, **datos) -> None:
    """Marca una foto como libre (Pexels / Openverse): de dónde salió y con qué búsqueda, para reusarla y para que
    el guionista sepa que es ilustrativa y no del negocio."""
    items = listar()
    for item in items:
        if item["archivo"] == archivo:
            item.update(libre=True, **{k: v for k, v in datos.items()
                                       if k in {"busqueda", "fuente", "autor", "licencia", "pagina", "origen_url"}})
    _guardar(items)


def propias() -> list[dict]:
    """Fotos y clips que subió el dueño (sin las fotos libres)."""
    return [i for i in listar() if not i.get("libre")]


def eliminar(archivo: str) -> None:
    items = [i for i in listar() if i["archivo"] != archivo]
    (carpeta() / archivo).unlink(missing_ok=True)
    miniatura(archivo).unlink(missing_ok=True)
    _guardar(items)


def para_guionista() -> list[dict]:
    """Lo que ve Claude al escribir guiones: archivo, tipo y descripción."""
    return [{"archivo": i["archivo"], "tipo": i["tipo"], "descripcion": i["descripcion"] or "(sin descripción)",
             **({"segundos": i["duracion"]} if i.get("duracion") else {}),
             **({"foto_libre": "ilustrativa, NO es del negocio"} if i.get("libre") else {})} for i in listar()]
