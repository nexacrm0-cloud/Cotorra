"""Fotos libres para las escenas que no tienen una foto propia del negocio.

El guionista sugiere qué buscar en cada escena (`buscar_foto`, en inglés); acá se busca, se descarga a la biblioteca
del negocio marcada como "foto libre" y el modelo de visión confirma que muestra lo pedido y no tiene marcas de agua.

Fuentes:
  - Pexels (si hay PEXELS_API_KEY, gratis en https://www.pexels.com/api/): la mejor calidad. Licencia Pexels: uso
    comercial sin atribución.
  - Openverse (sin clave): solo fotos de dominio público (CC0 / PDM), uso comercial sin atribución.
Las fotos libres son ilustrativas: el guionista no puede decir que muestran el local ni los productos del negocio.
"""
from __future__ import annotations

import base64
import io
import re

from PIL import Image

from . import biblioteca
from .config import CONFIG

MAX_POR_PIEZA = 3
MAX_BYTES = 25 * 1024 * 1024
LADO_MINIMO = 900          # tamaño informado por la fuente: menos que esto se ve pixelado a 1080 de ancho
LADO_MINIMO_REAL = 600     # lo descargado (algunas fuentes entregan una versión mediana de una foto grande)
INTENTOS_POR_ESCENA = 3    # candidatas que se descargan y se miran antes de rendirse
_AGENTE = {"User-Agent": "Cotorra/1.0 (generador de contenido)"}


def _clave_pexels() -> str:
    from .oauth import ajuste
    return ajuste("PEXELS_API_KEY")


def fuente() -> str:
    return "pexels" if _clave_pexels() else "openverse"


def buscar(consulta: str, cantidad: int = 10) -> list[dict]:
    """Candidatas verticales primero: {url, fuente, autor, licencia, pagina, ancho, alto}."""
    import requests
    if _clave_pexels():
        r = requests.get("https://api.pexels.com/v1/search", timeout=30,
                         headers={"Authorization": _clave_pexels(), **_AGENTE},
                         params={"query": consulta, "orientation": "portrait", "per_page": cantidad})
        r.raise_for_status()
        return [{"url": f["src"].get("large2x") or f["src"]["original"], "fuente": "pexels",
                 "autor": f.get("photographer", ""), "licencia": "Pexels", "pagina": f.get("url", ""),
                 "ancho": f.get("width", 0), "alto": f.get("height", 0)} for f in r.json().get("photos", [])]
    r = requests.get("https://api.openverse.org/v1/images/", timeout=30, headers=_AGENTE,
                     params={"q": consulta, "license": "cc0,pdm", "page_size": cantidad * 2, "mature": "false",
                             "category": "photograph"})
    r.raise_for_status()
    candidatas = [{"url": f["url"], "fuente": f"openverse/{f.get('source', '')}", "autor": f.get("creator") or "",
                   "licencia": (f.get("license") or "").upper(), "pagina": f.get("foreign_landing_url") or "",
                   "ancho": f.get("width") or 0, "alto": f.get("height") or 0} for f in r.json().get("results", [])]
    # sin tamaño informado se acepta (se controla al descargar); las chicas conocidas, no
    candidatas = [c for c in candidatas if not c["ancho"] or min(c["ancho"], c["alto"]) >= LADO_MINIMO]
    # verticales primero (el video es 9:16): menos recorte; las de tamaño desconocido al final
    return sorted(candidatas, key=lambda c: -(c["alto"] / c["ancho"]) if c["ancho"] else 0)[:cantidad]


def _variantes(consulta: str) -> list[str]:
    """La búsqueda pedida y, si no hay resultados, más cortas. Con dos palabras queda la última (en inglés suele ser
    el objeto: «kitchen thermometer» → «thermometer»); con más, las primeras («kettle pouring hot water» →
    «kettle pouring» → «kettle»). El modelo de visión descarta lo que no corresponda."""
    palabras = consulta.split()
    opciones = [palabras[-1:]] if len(palabras) == 2 else [palabras[:2], palabras[:1]]
    salida = [consulta]
    for v in opciones:
        texto = " ".join(v)
        if len(texto) >= 4 and texto not in salida:
            salida.append(texto)
    return salida


def _descargar(url: str) -> bytes:
    import requests
    r = requests.get(url, timeout=60, headers=_AGENTE, stream=True)
    r.raise_for_status()
    datos = b""
    for parte in r.iter_content(256 * 1024):
        datos += parte
        if len(datos) > MAX_BYTES:
            raise ValueError("foto demasiado grande")
    imagen = Image.open(io.BytesIO(datos))
    imagen.verify()  # que sea una imagen de verdad
    if min(imagen.size) < LADO_MINIMO_REAL:
        raise ValueError("foto demasiado chica")
    return datos


def _mirar(datos: bytes, consulta: str, nicho: str) -> tuple[bool, str]:
    """El modelo de visión describe la foto y dice si sirve. Devuelve (sirve, descripción)."""
    from . import ia
    img = Image.open(io.BytesIO(datos)).convert("RGB")
    img.thumbnail((800, 800))
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=85)
    texto = ia.describir_imagen(
        base64.standard_b64encode(buffer.getvalue()).decode(),
        f"Es una foto candidata para ilustrar «{consulta}» en un video de {nicho}. Respondé en dos líneas:\n"
        "1) SIRVE o NO SIRVE: no sirve si no muestra eso, si tiene marca de agua, logo o texto grande encima, si es "
        "un collage, un dibujo o se ve mal.\n2) Una frase corta (máximo 15 palabras) en español con qué se ve.")
    lineas = [x.strip(" -*1)2)") for x in (texto or "").strip().splitlines() if x.strip()]
    sirve = bool(lineas) and lineas[0].upper().startswith("SIRVE")
    descripcion = re.sub(r"^\d\)\s*", "", lineas[-1]) if len(lineas) > 1 else ""
    return sirve, descripcion[:200]


def _ya_descargada(consulta: str, evitar: set[str]) -> str | None:
    for item in biblioteca.listar():
        if item.get("busqueda") == consulta and item["archivo"] not in evitar:
            return item["archivo"]
    return None


def conseguir(consulta: str, evitar: set[str] | None = None) -> str | None:
    """Archivo de la biblioteca con una foto libre para la consulta (reusa una ya bajada con la misma búsqueda).
    None si no hay ninguna que sirva: la escena queda con el fondo de la marca."""
    evitar = evitar or set()
    consulta = consulta.strip()[:80]
    if not consulta:
        return None
    previa = _ya_descargada(consulta, evitar)
    if previa:
        return previa
    from . import negocios
    nicho = negocios.cargar_perfil(CONFIG.negocio).nicho if CONFIG.negocio else "un negocio"
    vistas = {i.get("origen_url") for i in biblioteca.listar()}
    candidatas, busqueda = [], consulta
    for busqueda in _variantes(consulta):
        try:
            candidatas = buscar(busqueda)
        except Exception as e:  # noqa: BLE001 - sin internet o la fuente caída: la escena sigue sin foto
            print(f"  ! No se pudieron buscar fotos libres ({e}).")
            return None
        if candidatas:
            break
    intentos = 0
    for c in candidatas:
        if c["url"] in vistas:
            continue
        if intentos >= INTENTOS_POR_ESCENA:
            break
        intentos += 1
        try:
            datos = _descargar(c["url"])
            sirve, descripcion = _mirar(datos, busqueda, nicho)
        except Exception:  # noqa: BLE001 - una candidata rota no frena: se prueba la siguiente
            continue
        if not sirve:
            continue
        item = biblioteca.agregar(f"libre-{c['fuente'].replace('/', '-')}.jpg", datos,
                                  descripcion or consulta)
        biblioteca.marcar_libre(item["archivo"], busqueda=consulta, fuente=c["fuente"], autor=c["autor"],
                                licencia=c["licencia"], pagina=c["pagina"], origen_url=c["url"])
        return item["archivo"]
    return None


def completar_escenas(guion) -> int:
    """Pone fotos libres en las escenas que pidieron una (buscar_foto) y no tienen foto propia ni producto.
    Devuelve cuántas puso."""
    if not CONFIG.fotos_libres:
        return 0
    usadas = {e.medio for e in guion.escenas if e.medio}
    puestas = 0
    for escena in guion.escenas:
        if puestas >= MAX_POR_PIEZA:
            break
        if escena.medio or escena.producto or not getattr(escena, "buscar_foto", ""):
            continue
        archivo = conseguir(escena.buscar_foto, evitar=usadas)
        if archivo:
            escena.medio = archivo
            usadas.add(archivo)
            puestas += 1
    return puestas
