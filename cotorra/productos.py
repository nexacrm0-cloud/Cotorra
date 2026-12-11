"""Catálogo de productos de cada negocio y recorte automático del fondo de sus fotos.

Cada producto tiene nombre, precio, precio anterior, talles, colores, link, etiqueta y fotos de la biblioteca.
Las fotos se recortan (fondo transparente) para mostrarlas como protagonistas en las escenas de vitrina.

Recorte: rembg con el modelo isnet-general-use (se descarga una sola vez, ~170 MB, a U2NET_HOME o ~/.u2net).
Si rembg no está o falla, se usa un recorte simple que funciona con fotos de fondo liso.
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from . import biblioteca
from .config import CONFIG

ETIQUETAS = {"": "Sin etiqueta", "nuevo": "NUEVO", "oferta": "OFERTA", "ultimos": "ÚLTIMAS UNIDADES",
             "mas_vendido": "MÁS VENDIDO", "agotado": "AGOTADO"}
MODELO_RECORTE = os.environ.get("COTORRA_MODELO_RECORTE", "isnet-general-use")


class ErrorProducto(ValueError):
    pass


# ------------------------------------------------------------------ catálogo

def _archivo() -> Path:
    return CONFIG.carpeta_negocio / "productos.json"


def listar(incluir_agotados: bool = True) -> list[dict]:
    if not _archivo().exists():
        return []
    items = json.loads(_archivo().read_text(encoding="utf-8"))
    return items if incluir_agotados else [p for p in items if p.get("etiqueta") != "agotado"]


def _guardar(items: list[dict]) -> None:
    _archivo().write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


def buscar(id_producto: str) -> dict | None:
    return next((p for p in listar() if p["id"] == id_producto), None)


def _numero(valor) -> float | None:
    if valor in (None, ""):
        return None
    texto = str(valor).strip().replace("$", "").replace(" ", "")
    if "," in texto and "." in texto:  # 89.990,50 -> 89990.50
        texto = texto.replace(".", "").replace(",", ".")
    elif "," in texto:
        texto = texto.replace(",", ".")
    elif texto.count(".") >= 1 and len(texto.split(".")[-1]) == 3:  # 89.990 -> 89990
        texto = texto.replace(".", "")
    try:
        return float(texto)
    except ValueError as e:
        raise ErrorProducto(f"Precio inválido: {valor}") from e


def _lista(valor) -> list[str]:
    if isinstance(valor, list):
        return [str(v).strip() for v in valor if str(v).strip()]
    return [v.strip() for v in str(valor or "").split(",") if v.strip()]


def guardar(datos: dict, id_producto: str | None = None) -> dict:
    """Crea o actualiza un producto. 'fotos' son archivos de la biblioteca."""
    nombre = str(datos.get("nombre", "")).strip()
    if not nombre:
        raise ErrorProducto("El producto necesita un nombre.")
    disponibles = {i["archivo"] for i in biblioteca.listar() if i["tipo"] == "foto"}
    producto = {
        "id": id_producto or uuid.uuid4().hex[:8],
        "nombre": nombre[:80],
        "precio": _numero(datos.get("precio")),
        "precio_anterior": _numero(datos.get("precio_anterior")),
        "moneda": (str(datos.get("moneda") or "$").strip() or "$")[:4],
        "talles": _lista(datos.get("talles"))[:20],
        "colores": _lista(datos.get("colores"))[:12],
        "link": str(datos.get("link", "")).strip()[:300],
        "etiqueta": datos.get("etiqueta") if datos.get("etiqueta") in ETIQUETAS else "",
        "descripcion": str(datos.get("descripcion", "")).strip()[:500],
        "fotos": [f for f in _lista(datos.get("fotos")) if f in disponibles][:8],
        "actualizado_en": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    items = listar()
    anterior = next((p for p in items if p["id"] == producto["id"]), None)
    if anterior:
        items[items.index(anterior)] = producto
    else:
        items.append(producto)
    _guardar(items)
    return producto


def eliminar(id_producto: str) -> None:
    _guardar([p for p in listar() if p["id"] != id_producto])


def texto_etiqueta(producto: dict) -> str:
    """El cartel del producto (OFERTA, NUEVO...), o vacío si no tiene ("Sin etiqueta" es solo para el formulario)."""
    clave = producto.get("etiqueta") or ""
    return ETIQUETAS.get(clave, "") if clave else ""


def precio_texto(valor: float | None, moneda: str = "$") -> str:
    if valor is None:
        return ""
    entero = abs(valor - round(valor)) < 0.005
    texto = f"{valor:,.0f}" if entero else f"{valor:,.2f}"
    texto = texto.replace(",", "X").replace(".", ",").replace("X", ".")  # 89.990 / 1.234,50
    return f"{moneda} {texto}"


def descuento(producto: dict) -> int | None:
    p, a = producto.get("precio"), producto.get("precio_anterior")
    if p and a and a > p:
        return round((1 - p / a) * 100)
    return None


def para_guionista() -> list[dict]:
    """Lo que ve Claude: solo datos reales, y si el producto tiene foto recortada para mostrarlo."""
    salida = []
    for p in listar(incluir_agotados=False):
        salida.append({
            "id": p["id"], "nombre": p["nombre"],
            "precio": precio_texto(p.get("precio"), p.get("moneda", "$")) or None,
            "precio_anterior": precio_texto(p.get("precio_anterior"), p.get("moneda", "$")) or None,
            "descuento": f"{descuento(p)}%" if descuento(p) else None,
            "talles": p.get("talles"), "colores": p.get("colores"),
            "etiqueta": texto_etiqueta(p) or None,
            "descripcion": p.get("descripcion") or None,
            "tiene_foto": bool(recorte_de(p)),
        })
    return salida


# ------------------------------------------------------------------ recorte del fondo

def _carpeta_recortes() -> Path:
    ruta = biblioteca.carpeta() / "recortes"
    ruta.mkdir(exist_ok=True)
    return ruta


def ruta_recorte(archivo_foto: str) -> Path:
    return _carpeta_recortes() / (Path(archivo_foto).stem + ".png")


def recorte_de(producto: dict) -> Path | None:
    """El primer recorte disponible de las fotos del producto."""
    for foto in producto.get("fotos", []):
        ruta = ruta_recorte(foto)
        if ruta.exists():
            return ruta
    return None


@lru_cache(maxsize=1)
def _sesion():
    from rembg import new_session
    return new_session(MODELO_RECORTE)


def _recorte_simple(img: Image.Image) -> Image.Image | None:
    """Para fotos de producto sobre fondo liso: todo lo que se parece al color del borde pasa a transparente."""
    rgb = np.asarray(img.convert("RGB")).astype(np.int16)
    borde = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    color = np.median(borde, axis=0)
    if np.mean(np.abs(borde - color)) > 22:  # el fondo no es liso: no hay forma confiable de separarlo
        return None
    distancia = np.sqrt(((rgb - color) ** 2).sum(axis=2))
    mascara = Image.fromarray(((distancia > 38) * 255).astype(np.uint8))
    mascara = mascara.filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.GaussianBlur(1.2))
    salida = img.convert("RGBA")
    salida.putalpha(mascara)
    return salida


def quitar_fondo(archivo_foto: str) -> tuple[Path, str]:
    """Recorta el producto de una foto de la biblioteca. Devuelve (ruta del PNG, método usado)."""
    origen = biblioteca.ruta(archivo_foto)
    img = Image.open(origen).convert("RGB")
    img.thumbnail((1600, 1600))
    recorte, metodo = None, ""
    try:
        from rembg import remove
        recorte = remove(img, session=_sesion(), post_process_mask=True)
        metodo = MODELO_RECORTE
    except Exception:  # noqa: BLE001 - sin rembg o sin internet para bajar el modelo: plan B
        recorte = _recorte_simple(img)
        metodo = "fondo liso"
    if recorte is None:
        raise ErrorProducto("No se pudo separar el producto del fondo. Probá con una foto sobre fondo liso.")
    alfa = np.asarray(recorte.getchannel("A"))
    filas, columnas = np.where(alfa > 12)
    if len(filas) < 500:
        raise ErrorProducto("El recorte quedó vacío: probá con otra foto del producto.")
    margen = 16
    caja = (max(0, columnas.min() - margen), max(0, filas.min() - margen),
            min(recorte.width, columnas.max() + margen), min(recorte.height, filas.max() + margen))
    destino = ruta_recorte(archivo_foto)
    recorte.crop(caja).save(destino)
    return destino, metodo
