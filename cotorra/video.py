"""Renderiza guiones como videos verticales animados (1080x1920, 30 fps) o carruseles (1080x1350).

Todo se dibuja en código con Pillow y se codifica con ffmpeg: no hace falta ningún servicio de video externo.

Cada estilo (DEFINICIONES) combina cuatro piezas independientes:
    tipografía (familia) · efecto del texto · fondo · animación de entrada
y se pinta con la paleta de la marca. Cualquier escena puede llevar de fondo una foto (con zoom lento) o un clip real
del negocio ("medio"). Con voz en off se agregan subtítulos sincronizados palabra por palabra.
"""
from __future__ import annotations

import glob
import json
import math
import re
import subprocess
import tempfile
import zlib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from . import audio, tresd

FPS = 30
MARGEN = 90
FORMATOS_NUMERADOS = {"lista", "tips", "errores", "mitos", "pasos"}

# Tipografías: primero las rutas exactas (Windows / Docker), después se busca por nombre en /usr/share/fonts.
_SANS = ["C:/Windows/Fonts/seguibl.ttf", "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf",
         "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "**/DejaVuSans-Bold.ttf"]
FAMILIAS = {
    "sans": _SANS,
    "cuerpo": ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",
               "**/DejaVuSans.ttf"] + _SANS,  # texto corrido (carruseles): peso normal, se lee mejor que la negrita
    "serif": ["C:/Windows/Fonts/georgiab.ttf", "**/RobotoSlab-Bold.*", "C:/Windows/Fonts/cambriab.ttf",
              "**/DejaVuSerif-Bold.ttf"] + _SANS,
    "condensada": ["**/BebasNeue-Bold.*", "C:/Windows/Fonts/impact.ttf", "**/DejaVuSansCondensed-Bold.ttf"] + _SANS,
    "redondeada": ["**/Comfortaa-Bold.*", "C:/Windows/Fonts/BRITANIC.TTF", "C:/Windows/Fonts/trebucbd.ttf"] + _SANS,
    "fina": ["**/Comfortaa-Regular.*", "C:/Windows/Fonts/segoeuisl.ttf", "C:/Windows/Fonts/segoeui.ttf",
             "**/DejaVuSans.ttf"] + _SANS,
    "mono": ["C:/Windows/Fonts/consolab.ttf", "**/JetBrainsMono-Bold.*", "**/JetBrainsMono*Bold*",
             "**/DejaVuSansMono-Bold.ttf"] + _SANS,
    "elegante": ["**/EBGaramond12-Regular.*", "**/EBGaramond*Medium*", "**/EBGaramond*Regular*", "C:/Windows/Fonts/BOD_R.TTF",
                 "C:/Windows/Fonts/GARA.TTF", "C:/Windows/Fonts/georgia.ttf", "**/DejaVuSerif.ttf"] + _SANS,
    "manuscrita": ["C:/Windows/Fonts/segoeprb.ttf", "**/ComicNeue-Bold.*", "**/Humor-Sans.ttf",
                   "C:/Windows/Fonts/comicbd.ttf"] + _SANS,
}


@dataclass(frozen=True)
class Estilo:
    nombre: str
    descripcion: str
    familia: str = "sans"
    efecto: str = "plano"       # plano | resaltador | cajas | barra | subrayado | contorno | neon | tiza | sombra_dura | glitch
    animacion: str = "subir"    # por palabra: subir | pop | parpadeo | trazo | maquina | deslizar | teclear | fundido |
                                # glitch | una_palabra · por bloque: caer | chat
    fondo: str = "luces"        # luces | claro | franjas | neon | papel | puntos | pizarra | rayos | aurora |
                                # noticia | escritorio | terminal | lujo | glitch | chat
    marco: str = ""             # vidrio | burbuja | polaroid  (forma detrás del bloque de texto)
    tracking: float = 0.0       # espaciado extra entre letras (proporción del tamaño)
    centrado: bool = False
    y_texto: float = 0.44       # centro vertical del bloque de texto (proporción del alto)
    mayusculas: bool = False
    escala: float = 1.0         # multiplicador del tamaño de letra
    insignia: str = "circulo"   # circulo | texto | etiqueta | ninguna  (numeración en listas / volanta)
    robusto: bool = False       # conserva su efecto sobre fotos/clips (si no, pasa a texto claro con sombra)
    contar: bool = False        # los números del texto cuentan desde cero (y los porcentajes llenan un anillo)
    garabatos: bool = False     # círculos, subrayados y flechas a mano que se dibujan solos
    transicion: str = ""        # cortina: cada escena entra con una cortina de comparación (antes y después)
    motor: str = ""             # hyperframes: lo dibuja HyperFrames (HTML + GSAP); si no está, el motor propio


DEFINICIONES: dict[str, Estilo] = {e.nombre: e for e in [
    Estilo("oscuro", "Oscuro: degradé de la marca con luces suaves"),
    Estilo("claro", "Claro: fondo luminoso y palabras clave con resaltador", efecto="resaltador", fondo="claro"),
    Estilo("bloques", "Bloques: texto en cajas de color, muy llamativo", efecto="cajas", fondo="franjas", robusto=True),
    Estilo("foto", "Foto: texto centrado abajo, ideal con fotos del negocio", centrado=True, y_texto=0.60),
    Estilo("neon", "Neón: letras luminosas que se encienden sobre fondo oscuro", familia="fina", efecto="neon",
           animacion="parpadeo", fondo="neon", centrado=True, escala=1.25, robusto=True),
    Estilo("editorial", "Editorial: papel, tipografía serif y subrayados, como una revista", familia="serif",
           efecto="subrayado", animacion="maquina", fondo="papel", y_texto=0.46, insignia="texto"),
    Estilo("pop", "Pop: color saturado, puntos de historieta y letras con contorno", familia="condensada",
           efecto="contorno", animacion="pop", fondo="puntos", centrado=True, mayusculas=True, escala=1.4,
           robusto=True),
    Estilo("pizarra", "Pizarra: tiza sobre pizarrón, ideal para menús y tips", familia="manuscrita", efecto="tiza",
           animacion="trazo", fondo="pizarra", escala=1.15, insignia="texto"),
    Estilo("retro", "Retro: rayos de sol, colores cálidos y sombra dura", familia="redondeada", efecto="sombra_dura",
           animacion="pop", fondo="rayos", centrado=True, escala=1.1, insignia="texto"),
    Estilo("vidrio", "Vidrio: luces de colores detrás de una tarjeta translúcida", marco="vidrio", fondo="aurora",
           centrado=True, robusto=True),
    Estilo("kinetico", "Kinético: una palabra gigante por vez, con mucho ritmo", familia="condensada",
           animacion="una_palabra", centrado=True, mayusculas=True, y_texto=0.46, insignia="ninguna"),
    Estilo("chat", "Chat: burbujas de mensaje con «escribiendo…», ideal para preguntas frecuentes", marco="burbuja",
           animacion="chat", fondo="chat", y_texto=0.47, escala=1.0, insignia="ninguna", robusto=True),
    Estilo("noticia", "Noticia: barras de titular, volanta y cinta que corre abajo", efecto="barra",
           animacion="deslizar", fondo="noticia", y_texto=0.60, escala=0.95, insignia="etiqueta", robusto=True),
    Estilo("polaroid", "Polaroid: tarjeta de papel con cinta que cae sobre el escritorio", familia="manuscrita",
           marco="polaroid", animacion="caer", fondo="escritorio", centrado=True, escala=0.95, insignia="ninguna",
           robusto=True),
    Estilo("terminal", "Terminal: consola de computadora que tipea con cursor", familia="mono",
           animacion="teclear", fondo="terminal", escala=1.0, insignia="texto"),
    Estilo("lujo", "Lujo: fondo profundo, marco dorado y letras espaciadas", familia="elegante",
           animacion="fundido", fondo="lujo", centrado=True, mayusculas=True, tracking=0.12, escala=0.8,
           insignia="texto"),
    Estilo("glitch", "Glitch: colores desfasados e interferencias digitales", familia="condensada", efecto="glitch",
           animacion="glitch", fondo="glitch", centrado=True, mayusculas=True, escala=1.35),
    Estilo("recorte", "Recorte: palabras en papeles recortados que se pegan como un collage", familia="condensada",
           efecto="recorte", animacion="pop", fondo="carton", centrado=True, mayusculas=True, escala=1.15,
           insignia="etiqueta", robusto=True),
    Estilo("dato", "Dato: los números cuentan hasta su valor y los porcentajes llenan un anillo, ideal para cifras",
           familia="condensada", efecto="cifra", animacion="subir", fondo="grafico", centrado=True, escala=1.05,
           y_texto=0.56, insignia="texto", contar=True),
    Estilo("antesdespues", "Antes y después: una cortina con manija revela cada escena, ideal para mostrar cambios",
           efecto="cajas", animacion="subir", fondo="dividido", centrado=True, y_texto=0.5, robusto=True,
           transicion="cortina"),
    Estilo("cine", "Cine: títulos que aparecen con máscara, luces en movimiento y grano de película (HyperFrames)",
           familia="condensada", animacion="fundido", centrado=True, mayusculas=True, escala=1.1, insignia="etiqueta",
           motor="hyperframes"),
    Estilo("garabato", "Garabato: marcador sobre papel, con círculos, subrayados y flechas que se dibujan solos",
           familia="manuscrita", efecto="marcador", animacion="trazo", fondo="cuaderno", y_texto=0.47, escala=1.1,
           insignia="texto", garabatos=True),
    Estilo("artnouveau", "Art nouveau: papel crema con marco de enredaderas y letras elegantes, ideal para cafés y estética",
           familia="elegante", animacion="fundido", fondo="nouveau", centrado=True, escala=0.86, y_texto=0.47,
           insignia="texto"),
    Estilo("bauhaus", "Bauhaus: círculos, bloques y diagonales de color, ordenado y moderno, ideal para estudios y diseño",
           efecto="cajas", animacion="deslizar", fondo="bauhaus", mayusculas=True, y_texto=0.58, escala=0.95,
           insignia="etiqueta", robusto=True),
    Estilo("pixel", "8 bits: letras pixeladas y paisaje de videojuego retro, ideal para público joven y gamer",
           efecto="pixel", animacion="pop", fondo="pixel", centrado=True, mayusculas=True, y_texto=0.42, escala=1.05,
           insignia="etiqueta", robusto=True),
    Estilo("acuarela", "Acuarela: manchas de pintura que se funden sobre papel, suave y artesanal, ideal para té, flores y bienestar",
           familia="serif", animacion="fundido", fondo="acuarela", centrado=True, y_texto=0.47, insignia="texto"),
    Estilo("vaporwave", "Vaporwave: sol a rayas, grilla en perspectiva y degradé rosa y violeta, nostalgia de los 90",
           familia="condensada", efecto="vapor", animacion="deslizar", fondo="vaporwave", centrado=True, mayusculas=True,
           tracking=0.05, y_texto=0.36, escala=1.2, insignia="etiqueta", robusto=True),
]}
ESTILOS_3D = [
    Estilo("texto3d", "Texto 3D: letras con volumen que giran sobre un piso en perspectiva", familia="condensada",
           animacion="extrusion", fondo="piso3d", centrado=True, mayusculas=True, escala=1.25, y_texto=0.40,
           insignia="texto", robusto=True),
    Estilo("cartas3d", "Cartas 3D: el texto en una tarjeta que se da vuelta en el espacio", marco="carta",
           animacion="volteo", fondo="flotantes", centrado=True, robusto=True),
    Estilo("cubo3d", "Cubo 3D: cada escena es una cara de un cubo que gira", marco="cubo", animacion="cubo",
           fondo="estudio", centrado=True, escala=1.1, y_texto=0.45, robusto=True),
    Estilo("profundidad", "Profundidad: viaje entre partículas y el texto llega desde el fondo", animacion="acercar",
           fondo="espacio", centrado=True, escala=1.1, insignia="texto", robusto=True),
    Estilo("isometrico", "Isométrico: cartel con volumen que sube, con cubos flotando", marco="panel",
           animacion="podio", fondo="isometrico", centrado=True, escala=0.9, robusto=True),
]
DEFINICIONES.update({e.nombre: e for e in ESTILOS_3D})
ANIMACIONES_3D = {"extrusion", "volteo", "cubo", "acercar", "podio"}
ANIMACIONES_BLOQUE = {"caer", "chat"} | ANIMACIONES_3D

KICKERS = {"errores": "ERRORES COMUNES", "mitos": "MITO O VERDAD", "tips": "TIPS", "lista": "TOP", "pasos": "PASO A PASO",
           "pregunta": "PREGUNTA", "dato": "DATO", "historia": "HISTORIA"}
ESTILOS = {nombre: e.descripcion for nombre, e in DEFINICIONES.items()}


# ------------------------------------------------------------------ colores, fuentes y utilidades

def _hex(color: str, alfa: int = 255) -> tuple[int, int, int, int]:
    c = color.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(x * 2 for x in c)
    try:
        return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alfa
    except ValueError:
        return 255, 255, 255, alfa


def _a_hex(rgb) -> str:
    return "#" + "".join(f"{int(max(0, min(255, v))):02x}" for v in rgb[:3])


def _lum(color: str) -> float:
    r, g, b, _ = _hex(color)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _mezclar(c1: str, c2: str, t: float) -> str:
    a, b = np.array(_hex(c1)[:3], float), np.array(_hex(c2)[:3], float)
    return _a_hex(a * (1 - t) + b * t)


@lru_cache(maxsize=16)
def _ruta_fuente(familia: str) -> str | None:
    for candidata in FAMILIAS.get(familia, _SANS):
        if candidata.startswith("**/"):
            for base in ("/usr/share/fonts", "/usr/local/share/fonts"):
                encontradas = sorted(glob.glob(f"{base}/{candidata}", recursive=True))
                if encontradas:
                    return encontradas[0]
        elif Path(candidata).exists():
            return candidata
    return None


@lru_cache(maxsize=128)
def fuente(tamano: int, familia: str = "sans") -> ImageFont.FreeTypeFont:
    ruta = _ruta_fuente(familia)
    return ImageFont.truetype(ruta, tamano) if ruta else ImageFont.load_default(tamano)


_SIMPLES = str.maketrans({"‐": "-", "‑": "-", "‒": "-", "−": "-", " ": " ",
                          " ": " ", " ": " ", "​": "", "⁠": ""})


def _limpiar(texto: str) -> str:
    # Las fuentes del sistema no tienen emojis: se quitan para no mostrar cuadraditos. Los guiones, espacios y
    # caracteres invisibles "tipográficos" que muchas fuentes no traen se pasan a su forma simple.
    texto = texto.translate(_SIMPLES)
    return re.sub(r"[\U00010000-\U0010FFFF\u2600-\u27BF\uFE0F]", "", texto).strip()


def _normal(palabra: str) -> str:
    return re.sub(r"[^\wáéíóúüñ]", "", palabra.lower())


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def ease_rebote(x: float) -> float:
    """Pasa un poco del final y vuelve (ease-out-back)."""
    x = min(1.0, max(0.0, x))
    c1 = 1.70158
    return 1 + (c1 + 1) * (x - 1) ** 3 + c1 * (x - 1) ** 2


def ease_bote(x: float) -> float:
    """Caída con rebotes (ease-out-bounce)."""
    x = min(1.0, max(0.0, x))
    n, d = 7.5625, 2.75
    if x < 1 / d:
        return n * x * x
    if x < 2 / d:
        x -= 1.5 / d
        return n * x * x + 0.75
    if x < 2.5 / d:
        x -= 2.25 / d
        return n * x * x + 0.9375
    x -= 2.625 / d
    return n * x * x + 0.984375


def _con_alfa(sprite: Image.Image, alfa: float) -> Image.Image:
    if alfa >= 0.999:
        return sprite
    arr = np.array(sprite)
    arr[..., 3] = (arr[..., 3].astype(np.float32) * alfa).astype(np.uint8)
    return Image.fromarray(arr)


def _pegar(destino: Image.Image, sprite: Image.Image, x: int, y: int) -> None:
    """alpha_composite que tolera sprites parcialmente fuera del cuadro."""
    W, H = destino.size
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W, x + sprite.width), min(H, y + sprite.height)
    if x1 <= x0 or y1 <= y0:
        return
    destino.alpha_composite(sprite.crop((x0 - x, y0 - y, x1 - x, y1 - y)), (x0, y0))


def _sprite_texto(texto: str, tamano: int, color: tuple, familia: str = "sans") -> Image.Image:
    f = fuente(tamano, familia)
    asc, desc = f.getmetrics()
    x0, _, x1, _ = f.getbbox(texto, anchor="ls")
    img = Image.new("RGBA", (x1 - x0 + 8, asc + desc + 8), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((4 - x0, 4 + asc), texto, font=f, fill=color, anchor="ls")
    return img


# ------------------------------------------------------------------ aspecto: estilo + paleta resueltos

@dataclass
class Aspecto:
    estilo: Estilo
    efecto: str
    fondo1: str
    fondo2: str
    claro: str
    oscuro: str
    acento: str
    texto: str            # color principal del texto
    sombra: bool          # sombra suave (sobre fotos)

    @property
    def tinta(self) -> str:
        """Color legible sobre el fondo (firma, contador)."""
        return self.oscuro if _lum(self.fondo1) > 150 else self.claro

    @property
    def barra(self) -> str:
        return self.oscuro if self.estilo.fondo == "puntos" else self.acento


def aspecto(nombre: str, paleta: dict, con_medio: bool = False) -> Aspecto:
    est = DEFINICIONES.get(nombre, DEFINICIONES["oscuro"])
    a, b = paleta["fondo"], paleta["texto"]
    claro, oscuro = (a, b) if _lum(a) > _lum(b) else (b, a)
    acento = paleta["acento"]
    f1, f2, texto = paleta["fondo"], paleta["fondo_2"], paleta["texto"]
    efecto = est.efecto
    if est.fondo in ("claro", "papel"):
        f1, f2, texto = _mezclar(claro, "#ffffff", 0.75), _mezclar(claro, "#ffffff", 0.45), oscuro
    elif est.fondo == "neon":
        f1, f2, texto = _mezclar(oscuro, "#000000", 0.7), _mezclar(oscuro, "#000000", 0.5), _mezclar(claro, "#ffffff", 0.7)
    elif est.fondo == "puntos":
        f1, f2, texto = acento, _mezclar(acento, oscuro, 0.25), "#ffffff"
    elif est.fondo == "pizarra":
        f1, f2, texto = _mezclar(oscuro, "#1d3a2b", 0.7), _mezclar(oscuro, "#16301f", 0.75), "#f3f1ea"
    elif est.fondo == "rayos":
        f1, f2, texto = _mezclar(claro, "#fff1d6", 0.55), _mezclar(claro, "#ffe2b8", 0.5), oscuro
    elif est.fondo == "aurora":
        f1, f2, texto = _mezclar(oscuro, "#000000", 0.35), _mezclar(oscuro, "#000000", 0.15), "#ffffff"
    elif est.fondo == "noticia":
        f1, f2 = _mezclar(oscuro, "#000000", 0.35), _mezclar(oscuro, "#000000", 0.1)
    elif est.fondo == "escritorio":
        f1, f2, texto = _mezclar(claro, "#d9c4a3", 0.6), _mezclar(claro, "#c3a77f", 0.6), oscuro
    elif est.fondo == "terminal":
        f1, f2 = _mezclar(oscuro, "#06110b", 0.85), _mezclar(oscuro, "#020604", 0.9)
        texto = _mezclar("#8ef0a8", claro, 0.15)
    elif est.fondo == "lujo":
        f1, f2, texto = _mezclar(oscuro, "#000000", 0.45), _mezclar(oscuro, "#000000", 0.2), claro
    elif est.fondo == "glitch":
        f1, f2, texto = _mezclar(oscuro, "#000000", 0.6), _mezclar(oscuro, "#000000", 0.35), "#ffffff"
    elif est.fondo == "chat":
        f1, f2, texto = _mezclar(claro, "#efe9e1", 0.6), _mezclar(claro, "#e3dbd0", 0.6), oscuro
    elif est.fondo == "piso3d":
        f1, f2, texto = _mezclar(oscuro, "#000000", 0.55), _mezclar(oscuro, acento, 0.3), claro
    elif est.fondo == "estudio":
        f1, f2 = _mezclar(oscuro, "#000000", 0.2), _mezclar(oscuro, "#000000", 0.65)
    elif est.fondo == "espacio":
        f1, f2, texto = _mezclar(oscuro, "#000000", 0.8), _mezclar(oscuro, "#000000", 0.55), claro
    elif est.fondo == "isometrico":
        f1, f2 = _mezclar(claro, "#ffffff", 0.65), _mezclar(claro, "#ffffff", 0.3)
    elif est.fondo == "carton":
        f1, f2, texto = _mezclar(claro, "#c9a77c", 0.7), _mezclar(claro, "#b38d61", 0.7), oscuro
    elif est.fondo == "grafico":
        f1, f2, texto = _mezclar(oscuro, "#000000", 0.55), _mezclar(oscuro, "#000000", 0.25), claro
    elif est.fondo == "dividido":
        f1, f2, texto = _mezclar(oscuro, "#000000", 0.3), _mezclar(oscuro, "#000000", 0.1), claro
    elif est.fondo == "nouveau":
        f1, f2, texto = _mezclar(claro, "#f6ecd6", 0.7), _mezclar(claro, "#ead9b6", 0.65), _mezclar(oscuro, "#3a2a1a", 0.4)
    elif est.fondo == "bauhaus":
        f1, f2, texto = "#f1ece2", "#e8e1d3", "#151515"
    elif est.fondo == "pixel":
        f1, f2, texto = _mezclar(oscuro, "#1a1440", 0.6), _mezclar(acento, "#ff8a5c", 0.4), "#ffffff"
    elif est.fondo == "acuarela":
        f1, f2, texto = "#fbf8f2", "#f4efe6", _mezclar(oscuro, "#2b2b35", 0.5)
    elif est.fondo == "vaporwave":
        f1, f2, texto = "#2a0f4f", "#ff6ec7", "#ffffff"
    elif est.fondo == "cuaderno":
        f1, f2, texto = _mezclar(claro, "#ffffff", 0.85), _mezclar(claro, "#ffffff", 0.7), oscuro
    if efecto in ("cajas", "barra"):
        texto = oscuro
    if est.marco in ("burbuja", "polaroid", "carta", "cubo", "panel"):
        texto = oscuro
    sombra = False
    if con_medio and not est.robusto:
        efecto, texto, sombra = "plano", claro, True
    elif est.nombre == "foto":
        texto, sombra = claro, True
    return Aspecto(est, efecto, f1, f2, claro, oscuro, acento, texto, sombra)


# ------------------------------------------------------------------ efectos de texto (sprites por palabra)

def _papel(ancho: int, alto: int, color: str, semilla: int, irregular: float = 5.0) -> Image.Image:
    """Papel recortado a mano: rectángulo con los bordes rasgados (irregulares)."""
    rng = np.random.default_rng(semilla)
    paso = 16
    puntos = []
    for x in range(0, ancho, paso):
        puntos.append((x, rng.uniform(0, irregular)))
    for y in range(0, alto, paso):
        puntos.append((ancho - rng.uniform(0, irregular), y))
    for x in range(ancho, 0, -paso):
        puntos.append((x, alto - rng.uniform(0, irregular)))
    for y in range(alto, 0, -paso):
        puntos.append((rng.uniform(0, irregular), y))
    img = Image.new("RGBA", (ancho + 1, alto + 1), (0, 0, 0, 0))
    ImageDraw.Draw(img).polygon(puntos, fill=_hex(color))
    img.alpha_composite(_ruido(ancho + 1, alto + 1, 14, semilla=semilla % 97).filter(ImageFilter.GaussianBlur(0.6)),
                        (0, 0))
    mascara = Image.new("L", img.size, 0)
    ImageDraw.Draw(mascara).polygon(puntos, fill=255)
    img.putalpha(mascara)
    return img


_CIFRA = re.compile(r"([^\d]*?)(\d+(?:[.,]\d{3})*)(?:([.,])(\d{1,2}))?(\D*)")


def _cifra(palabra: str) -> dict | None:
    """Si la palabra es una cifra («70%», «$15.000», «3,5»), devuelve cómo contarla; si no, None."""
    m = _CIFRA.fullmatch(palabra)
    if not m:
        return None
    previo, entero, sep_dec, decimales, resto = m.groups()
    if not previo and not resto.strip(".,;:!?") and len(entero) == 4 and entero[:2] in ("19", "20"):
        return None  # un año: no tiene sentido contarlo desde cero
    sep_mil = next((c for c in entero if c in ".,"), "")
    valor = int(entero.replace(".", "").replace(",", ""))
    if decimales:
        valor += int(decimales) / 10 ** len(decimales)
    return {"previo": previo, "resto": resto, "valor": valor, "sep_mil": sep_mil, "sep_dec": sep_dec or "",
            "decimales": len(decimales or "")}


def _formatear_cifra(c: dict, valor: float) -> str:
    if c["decimales"]:
        entero, dec = f"{valor:.{c['decimales']}f}".split(".")
    else:
        entero, dec = str(int(round(valor))), ""
    if c["sep_mil"]:
        entero = f"{int(entero):,}".replace(",", c["sep_mil"])
    return c["previo"] + entero + (c["sep_dec"] + dec if dec else "") + c["resto"]


def _legible_sobre(fondo: str, asp: "Aspecto") -> str:
    return asp.oscuro if _lum(fondo) > 140 else "#ffffff"


def _ancho_espaciado(palabra: str, f: ImageFont.FreeTypeFont, extra: int) -> int:
    return int(sum(f.getlength(c) for c in palabra) + extra * (len(palabra) - 1))


def _texto_espaciado(img: Image.Image, pos: tuple, palabra: str, f, color: tuple, extra: int, sombra: bool,
                     tamano: int) -> None:
    """Letras con espaciado extra (estilo elegante): se dibujan de a una."""
    capas = [(img, color, 0)]
    if sombra:
        capas.insert(0, (Image.new("RGBA", img.size, (0, 0, 0, 0)), (0, 0, 0, 170), 4))
    for destino, tinta, dy in capas:
        d = ImageDraw.Draw(destino)
        x = pos[0]
        for c in palabra:
            d.text((x, pos[1] + dy), c, font=f, fill=tinta, anchor="ls")
            x += f.getlength(c) + extra
        if destino is not img:
            img.alpha_composite(destino.filter(ImageFilter.GaussianBlur(tamano * 0.06)))

def _sprite_palabra(palabra: str, tamano: int, asp: Aspecto, destacada: bool) -> tuple[Image.Image, int]:
    """Devuelve (sprite, margen): el margen es el espacio extra alrededor de la palabra (sombras, brillos)."""
    familia = asp.estilo.familia
    f = fuente(tamano, familia)
    asc, desc = f.getmetrics()
    x0, _, x1, _ = f.getbbox(palabra, anchor="ls")
    ancho = x1 - x0
    if asp.estilo.tracking:
        ancho = _ancho_espaciado(palabra, f, int(tamano * asp.estilo.tracking))
    alto = asc + desc
    efecto = asp.efecto

    if efecto == "barra":
        # Titular de noticiero: barras rectas y continuas; la palabra clave en el color de acento.
        px, py = int(tamano * 0.16), int(tamano * 0.1)
        img = Image.new("RGBA", (ancho + 2 * px, alto + 2 * py), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        fondo = asp.acento if destacada else asp.claro
        d.rectangle((0, 0, img.width, img.height), fill=_hex(fondo))
        d.text((px - x0, py + asc), palabra, font=f, fill=_hex(_legible_sobre(fondo, asp)), anchor="ls")
        return img, 0

    if efecto == "cajas" or (efecto == "resaltador" and destacada):
        px, py = int(tamano * 0.22), int(tamano * 0.12)
        img = Image.new("RGBA", (ancho + 2 * px, alto + 2 * py), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((0, 0, img.width - 1, img.height - 1), radius=int(tamano * 0.14),
                            fill=_hex(asp.acento if destacada else asp.claro))
        d.text((px - x0, py + asc), palabra, font=f, fill=_hex(asp.oscuro), anchor="ls")
        return img, 0

    if efecto == "recorte":
        # Cada palabra en su papelito recortado, un poco torcido y con sombra, como un collage.
        semilla = zlib.crc32(palabra.encode())
        papeles = [_mezclar(asp.claro, "#ffffff", 0.7), "#ffffff", _mezclar(asp.claro, "#f3e6c8", 0.5)]
        fondo = asp.acento if destacada else papeles[semilla % 3]
        px, py = int(tamano * 0.2), int(tamano * 0.1)
        hoja = _papel(ancho + 2 * px, alto + 2 * py, fondo, semilla, irregular=max(3.0, tamano * 0.05))
        ImageDraw.Draw(hoja).text((px - x0, py + asc), palabra, font=f, fill=_hex(_legible_sobre(fondo, asp)),
                                  anchor="ls")
        giro = ((semilla % 1000) / 1000 - 0.5) * 7
        hoja = hoja.rotate(giro, expand=True, resample=Image.BICUBIC)
        m = int(tamano * 0.16)
        img = Image.new("RGBA", (hoja.width + 2 * m, hoja.height + 2 * m), (0, 0, 0, 0))
        sombra = Image.new("RGBA", img.size, (0, 0, 0, 0))
        sombra.paste((0, 0, 0, 110), (m + 5, m + 8), hoja.getchannel("A"))
        img.alpha_composite(sombra.filter(ImageFilter.GaussianBlur(6)))
        img.alpha_composite(hoja, (m, m))
        return img, m + (hoja.width - (ancho + 2 * px)) // 2

    if efecto == "pixel":
        # Letras de videojuego: se dibujan chiquitas, sin suavizado, y se agrandan con píxeles duros.
        bloque = max(4, tamano // 16)
        chica = fuente(max(8, tamano // bloque), familia)
        cx0, _, cx1, _ = chica.getbbox(palabra, anchor="ls")
        casc, cdesc = chica.getmetrics()
        lienzo = Image.new("RGBA", (cx1 - cx0 + 4, casc + cdesc + 4), (0, 0, 0, 0))
        color = asp.acento if destacada else asp.texto
        ImageDraw.Draw(lienzo).text((1 - cx0, 1 + casc), palabra, font=chica, fill=_hex(color), anchor="ls")
        alfa = lienzo.getchannel("A").point(lambda v: 255 if v > 110 else 0)
        lienzo.putalpha(alfa)
        grande = lienzo.resize((lienzo.width * bloque, lienzo.height * bloque), Image.NEAREST)
        img = Image.new("RGBA", (grande.width + bloque, grande.height + bloque), (0, 0, 0, 0))
        sombra = Image.new("RGBA", grande.size, _hex(_mezclar(asp.oscuro, "#000000", 0.5)))
        sombra.putalpha(grande.getchannel("A"))
        img.alpha_composite(sombra, (bloque, bloque))
        img.alpha_composite(grande, (0, 0))
        return img, 0

    m = int(tamano * 0.3)
    img = Image.new("RGBA", (ancho + 2 * m, alto + 2 * m), (0, 0, 0, 0))
    pos = (m - x0, m + asc)
    d = ImageDraw.Draw(img)

    if efecto == "vapor":
        # Vaporwave: dos sombras corridas (cian y magenta) detrás de la letra blanca.
        paso = max(3, int(tamano * 0.045))
        for color, k in (("#3ee8ff", 2), ("#ff4fd8", 1)):
            d.text((pos[0] + paso * k, pos[1] + paso * k), palabra, font=f, fill=_hex(color), anchor="ls")
        d.text(pos, palabra, font=f, fill=_hex("#fff36b" if destacada else "#ffffff"), anchor="ls")
        return img, m

    if efecto == "neon":
        # Tubo de neón: letra fina con un borde de color, núcleo casi blanco y halo difuso.
        brillo = asp.acento if destacada else _mezclar(asp.claro, "#ffffff", 0.3)
        tubo = max(2, tamano // 24)
        halo = Image.new("RGBA", img.size, (0, 0, 0, 0))
        intensidad = 235 if destacada else 150  # el blanco encandila más que el color: halo más suave
        ImageDraw.Draw(halo).text(pos, palabra, font=f, fill=_hex(brillo, intensidad), anchor="ls",
                                  stroke_width=tubo * 2, stroke_fill=_hex(brillo, intensidad))
        for radio in (tamano * 0.2, tamano * 0.06):
            img.alpha_composite(halo.filter(ImageFilter.GaussianBlur(radio)))
        d = ImageDraw.Draw(img)
        d.text(pos, palabra, font=f, fill=_hex(brillo), anchor="ls", stroke_width=tubo, stroke_fill=_hex(brillo))
        d.text(pos, palabra, font=f, fill=_hex(_mezclar(brillo, "#ffffff", 0.8)), anchor="ls")
        return img, m

    if efecto == "contorno":
        grosor = max(3, int(tamano * 0.07))
        relleno, borde = (asp.oscuro, "#ffffff") if destacada else ("#ffffff", asp.oscuro)
        sombra = (int(tamano * 0.06), int(tamano * 0.07))
        d.text((pos[0] + sombra[0], pos[1] + sombra[1]), palabra, font=f, fill=_hex(asp.oscuro), anchor="ls",
               stroke_width=grosor, stroke_fill=_hex(asp.oscuro))
        d.text(pos, palabra, font=f, fill=_hex(relleno), anchor="ls", stroke_width=grosor, stroke_fill=_hex(borde))
        return img, m

    if efecto == "sombra_dura":
        dx = max(4, int(tamano * 0.085))
        frente, atras = (asp.acento, asp.oscuro) if destacada else (asp.texto, asp.acento)
        d.text((pos[0] + dx, pos[1] + dx), palabra, font=f, fill=_hex(atras), anchor="ls")
        d.text(pos, palabra, font=f, fill=_hex(frente), anchor="ls")
        return img, m

    if efecto == "tiza":
        color = _mezclar(asp.acento, "#ffffff", 0.35) if destacada else asp.texto
        d.text(pos, palabra, font=f, fill=_hex(color), anchor="ls")
        arr = np.array(img)
        rng = np.random.default_rng(zlib.crc32(palabra.encode()))
        ruido = rng.uniform(0.45, 1.0, arr.shape[:2])
        arr[..., 3] = (arr[..., 3] * ruido).astype(np.uint8)  # textura de tiza: trazo irregular
        img = Image.fromarray(arr).filter(ImageFilter.GaussianBlur(0.7))
        if destacada:
            linea = ImageDraw.Draw(img)
            y = m + asc + int(tamano * 0.12)
            linea.line((m, y, m + ancho, y + int(tamano * 0.04)), fill=_hex(color, 220), width=max(3, tamano // 18))
        return img, m

    if efecto == "glitch":
        # Desfase de color: copia cian a la izquierda, magenta a la derecha, núcleo blanco (o acento).
        corrimiento = max(3, int(tamano * 0.045))
        for color, dx in (("#00e5ff", -corrimiento), ("#ff2bd6", corrimiento)):
            capa = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(capa).text((pos[0] + dx, pos[1]), palabra, font=f, fill=_hex(color, 190), anchor="ls")
            img.alpha_composite(capa)
        ImageDraw.Draw(img).text(pos, palabra, font=f, fill=_hex(asp.acento if destacada else "#ffffff"), anchor="ls")
        return img, m

    color = asp.acento if destacada else asp.texto
    if efecto == "cifra" and destacada and _lum(asp.acento) < 70:
        color = _mezclar(asp.acento, "#ffffff", 0.45)  # sobre el fondo oscuro, que la cifra brille
    if asp.estilo.tracking:
        _texto_espaciado(img, pos, palabra, f, _hex(color), int(tamano * asp.estilo.tracking), asp.sombra, tamano)
        return img, m
    if asp.sombra:
        sombra = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sombra).text((pos[0], pos[1] + 4), palabra, font=f, fill=(0, 0, 0, 170), anchor="ls")
        img.alpha_composite(sombra.filter(ImageFilter.GaussianBlur(tamano * 0.06)))
        d = ImageDraw.Draw(img)
    d.text(pos, palabra, font=f, fill=_hex(color), anchor="ls")
    if efecto == "subrayado" and destacada:
        y = m + asc + int(tamano * 0.1)
        d.rectangle((m, y, m + ancho, y + max(4, int(tamano * 0.07))), fill=_hex(asp.acento))
    return img, m


# ------------------------------------------------------------------ maquetado de una escena

@dataclass
class Palabra:
    sprite: Image.Image
    x: int
    y: int
    retraso: float
    destacada: bool = False
    margen: int = 0
    letras: int = 0
    cifra: dict | None = None   # estilo Dato: la palabra es un número que cuenta desde cero
    tamano: int = 0


@dataclass
class Subtitulo:
    inicio: float
    fin: float
    palabras: list[tuple[float, float, str]]


@dataclass
class Escena:
    palabras: list[Palabra]
    insignia: tuple[Image.Image, int, int] | None
    tipo: str
    medio: Path | None = None
    aspecto: Aspecto | None = None
    tarjeta: tuple[Image.Image, int, int] | None = None
    una_palabra: bool = False
    bloque: tuple[Image.Image, int, int] | None = None              # texto + marco ya compuestos (animación por bloque)
    anterior: Image.Image | None = None   # cara de la escena anterior (para el giro del cubo)
    indicador: list[tuple[Image.Image, int, int]] = field(default_factory=list)  # «escribiendo…» del chat
    inicio: float = 0.0
    duracion: float = 0.0
    subtitulos: list[Subtitulo] = field(default_factory=list)
    vitrina: dict | None = None   # producto del catálogo como protagonista (recorte, precio, talles, etiqueta)
    texto: str = ""
    anillo: tuple | None = None   # estilo Dato: (cx, cy, radio, palabra con el porcentaje)
    trazos: list[tuple] = field(default_factory=list)  # estilo Garabato: (puntos, color, grosor, inicio, duración)
    cache_cifras: dict = field(default_factory=dict)


def _etiqueta(texto: str, tamano: int, asp: Aspecto) -> Image.Image:
    f = fuente(max(28, int(tamano * 0.42)))
    x0, y0, x1, y1 = f.getbbox(texto)
    px, py = int(tamano * 0.22), int(tamano * 0.14)
    img = Image.new("RGBA", (x1 - x0 + 2 * px, y1 - y0 + 2 * py), _hex(asp.acento))
    ImageDraw.Draw(img).text((px - x0, py - y0), texto, font=f, fill=_hex(_legible_sobre(asp.acento, asp)))
    return img


def _insignia(numero: int | None, tamano: int, asp: Aspecto, volanta: str | None = None) -> Image.Image | None:
    tipo = asp.estilo.insignia
    if tipo == "ninguna":
        return None
    if tipo == "etiqueta":
        texto = f"#{numero}" if numero is not None else volanta
        return _etiqueta(texto, tamano, asp) if texto else None
    if numero is None:
        return None
    if tipo == "texto":
        return _sprite_texto(f"{numero:02d}", int(tamano * 1.1), _hex(asp.acento), asp.estilo.familia)
    d = int(tamano * 1.35)
    img = Image.new("RGBA", (d, d), (0, 0, 0, 0))
    dib = ImageDraw.Draw(img)
    dib.ellipse((0, 0, d - 1, d - 1), fill=_hex(asp.acento))
    dib.text((d / 2, d / 2), str(numero), font=fuente(int(d * 0.55)), fill=_hex(asp.oscuro), anchor="mm")
    return img


def _maquetar_una_palabra(palabras: list[str], marcadas: set[str], ancho: int, alto: int,
                          asp: Aspecto) -> list[Palabra]:
    """Kinético: cada palabra ocupa la pantalla sola, lo más grande que entre."""
    from dataclasses import replace
    # En las palabras clave el fondo pasa al color de acento: ahí la palabra va en el color oscuro de la marca.
    sobre_acento = replace(asp, texto=asp.oscuro)
    salida = []
    for w in palabras:
        tamano = int(260 * ancho / 1080)
        clave = _normal(w) in marcadas
        while True:
            if clave and not asp.sombra:
                sprite, m = _sprite_palabra(w, tamano, sobre_acento, False)
            else:
                sprite, m = _sprite_palabra(w, tamano, asp, clave)
            if sprite.width - 2 * m <= ancho - 2 * MARGEN or tamano < 60:
                break
            tamano -= 12
        salida.append(Palabra(sprite, (ancho - sprite.width) // 2, int(alto * asp.estilo.y_texto - sprite.height / 2),
                              0.0, _normal(w) in marcadas))
    return salida


def _marco(tipo: str, ancho: int, alto: int, asp: Aspecto) -> tuple[Image.Image, int]:
    """Forma detrás del bloque de texto. Devuelve (imagen, margen exterior para sombra/cinta/cola)."""
    if tipo == "vidrio":
        img = Image.new("RGBA", (ancho, alto), (0, 0, 0, 0))
        ImageDraw.Draw(img).rounded_rectangle((0, 0, ancho - 1, alto - 1), radius=48, fill=(255, 255, 255, 38),
                                              outline=(255, 255, 255, 110), width=3)
        return img, 0
    if tipo in ("carta", "cubo", "panel"):
        img = Image.new("RGBA", (ancho, alto), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        cara = _mezclar(asp.claro, "#ffffff", 0.6)
        if tipo == "carta":
            d.rounded_rectangle((0, 0, ancho - 1, alto - 1), radius=40, fill=_hex(cara), outline=_hex(asp.acento),
                                width=8)
        elif tipo == "cubo":
            d.rectangle((0, 0, ancho - 1, alto - 1), fill=_hex(cara), outline=_hex(asp.acento), width=14)
        else:
            d.rectangle((0, 0, ancho - 1, alto - 1), fill=_hex("#ffffff"), outline=_hex(asp.oscuro, 60), width=3)
        return img, 0
    m = 50
    img = Image.new("RGBA", (ancho + 2 * m, alto + 2 * m), (0, 0, 0, 0))
    sombra = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ds = ImageDraw.Draw(sombra)
    if tipo == "burbuja":
        ds.rounded_rectangle((m, m + 8, m + ancho, m + alto + 8), radius=44, fill=(0, 0, 0, 60))
        img.alpha_composite(sombra.filter(ImageFilter.GaussianBlur(14)))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((m, m, m + ancho, m + alto), radius=44, fill=(255, 255, 255, 255))
        d.polygon([(m + 6, m + alto - 50), (m - 22, m + alto + 6), (m + 60, m + alto - 2)], fill=(255, 255, 255, 255))
        return img, m
    # polaroid: papel crema, sombra y dos tiras de cinta
    ds.rectangle((m + 6, m + 14, m + ancho + 6, m + alto + 14), fill=(0, 0, 0, 90))
    img.alpha_composite(sombra.filter(ImageFilter.GaussianBlur(16)))
    d = ImageDraw.Draw(img)
    d.rectangle((m, m, m + ancho, m + alto), fill=_hex("#fbf8f1"))
    d.rectangle((m + 22, m + 22, m + ancho - 22, m + alto - 90), outline=_hex(asp.oscuro, 35), width=2)
    for cx, giro in ((m + 70, 28), (m + ancho - 70, -28)):
        cinta = Image.new("RGBA", (190, 54), _hex("#efe2b8", 175))
        cinta = cinta.rotate(giro, expand=True, resample=Image.BICUBIC)
        _pegar(img, cinta, cx - cinta.width // 2, m - cinta.height // 2 + 6)
    return img, m


def _maquetar(texto: str, destacado: list[str], tipo: str, ancho: int, alto: int, asp: Aspecto,
              numero: int | None, estatico: bool, volanta: str | None = None
              ) -> tuple[list[Palabra], tuple | None, tuple | None, bool]:
    est = asp.estilo
    texto = _limpiar(texto) or "…"
    if est.mayusculas:
        texto = texto.upper()
    palabras = texto.split()
    marcadas = {_normal(w) for frase in destacado for w in frase.split()}
    if est.contar:
        marcadas |= {_normal(w) for w in palabras if _cifra(w)}
    if est.animacion == "una_palabra" and not estatico:
        return _maquetar_una_palabra(palabras, marcadas, ancho, alto, asp), None, None, True

    base = int({"gancho": 118, "cierre": 96}.get(tipo, 98) * ancho / 1080 * est.escala)
    if asp.efecto == "cajas":
        base = int(base * 0.9)
    max_lineas = 6 if alto > ancho * 1.5 else 5
    con_marco = bool(est.marco)
    ancho_max = ancho - 2 * MARGEN - (160 if con_marco else 0)

    tamano = base
    while True:
        sprites = [_sprite_palabra(w, tamano, asp, _normal(w) in marcadas) for w in palabras]
        visibles = [s.width - 2 * m for s, m in sprites]
        en_caja = asp.efecto in ("cajas", "barra")
        if asp.efecto == "barra":
            hueco = 0  # barras continuas
        elif asp.efecto == "recorte":
            hueco = int(tamano * 0.14)
        elif en_caja:
            hueco = int(tamano * 0.12)
        else:
            hueco = int(fuente(tamano, est.familia).getlength(" ") * (1 + est.tracking * 2))
        lineas: list[list[int]] = [[]]
        actual = 0
        for i, v in enumerate(visibles):
            if lineas[-1] and actual + hueco + v > ancho_max:
                lineas.append([])
                actual = 0
            actual += (hueco if lineas[-1] else 0) + v
            lineas[-1].append(i)
        if (len(lineas) <= max_lineas and max(visibles) <= ancho_max) or tamano < 40:
            break
        tamano -= 6

    f = fuente(tamano, est.familia)
    asc, desc = f.getmetrics()
    if asp.efecto == "barra":
        alto_linea = sprites[0][0].height + 8
    elif en_caja:
        alto_linea = sprites[0][0].height + int(tamano * 0.1)
    elif asp.efecto == "recorte":
        alto_linea = int((asc + desc) * 1.18)
    else:
        alto_linea = int((asc + desc) * (1.02 + est.tracking))
    alto_bloque = alto_linea * len(lineas)
    y0 = int(alto * est.y_texto - alto_bloque / 2)

    resultado, orden, cajas, letras_previas = [], 0, [], 0
    for n, linea in enumerate(lineas):
        ancho_linea = sum(visibles[i] for i in linea) + hueco * (len(linea) - 1)
        x = (ancho - ancho_linea) // 2 if est.centrado else MARGEN + (80 if con_marco else 0)
        for i in linea:
            sprite, m = sprites[i]
            if est.animacion == "deslizar":
                retraso = 0.15 + n * 0.16 + (orden % 3) * 0.02  # entra línea por línea
            elif est.animacion == "teclear":
                retraso = 0.25 + letras_previas * PASO_TECLA
            elif est.animacion == "fundido":
                retraso = 0.2 + orden * 0.12
            else:
                retraso = 0.15 + orden * (0.09 if est.animacion == "maquina" else 0.07)
            resultado.append(Palabra(sprite, int(x - m), y0 + n * alto_linea - m, retraso,
                                     _normal(palabras[i]) in marcadas, m, len(palabras[i]),
                                     _cifra(palabras[i]) if est.contar else None, tamano))
            letras_previas += len(palabras[i]) + 1
            cajas.append((int(x), y0 + n * alto_linea, int(x + visibles[i]), y0 + (n + 1) * alto_linea))
            x += visibles[i] + hueco
            orden += 1

    insignia = None
    img = _insignia(numero, tamano, asp, volanta)
    if img:
        separacion = 14 if est.insignia == "etiqueta" else 30
        insignia = (img, (ancho - img.width) // 2 if est.centrado else MARGEN, y0 - img.height - separacion)

    tarjeta = None
    if con_marco:
        pad_x, pad_arriba = 60, 50
        pad_abajo = 130 if est.marco == "polaroid" else 40
        izq = min(c[0] for c in cajas) - pad_x
        der = max(c[2] for c in cajas) + pad_x
        arriba = min(c[1] for c in cajas) - pad_arriba - (insignia[0].height + 30 if insignia else 0)
        abajo = max(c[3] for c in cajas) + pad_abajo
        if est.marco == "cubo":  # todas las caras del cubo miden lo mismo
            lado = min(ancho - 2 * MARGEN + 20, 900)
            izq, arriba = (ancho - lado) // 2, int(alto * est.y_texto - lado / 2)
            der, abajo = izq + lado, arriba + lado
        forma, margen = _marco(est.marco, der - izq, abajo - arriba, asp)
        tarjeta = (forma, izq - margen, arriba - margen)
    return resultado, insignia, tarjeta, False


PASO_TECLA = 0.045  # segundos por letra en el estilo terminal


def _componer_bloque(palabras: list[Palabra], tarjeta: tuple, insignia: tuple | None,
                     giro: float = 0.0) -> tuple[Image.Image, int, int]:
    """Une marco + insignia + palabras en una sola imagen, para animarla como bloque."""
    forma, x0, y0 = tarjeta
    bloque = forma.copy()
    if insignia:
        _pegar(bloque, insignia[0], insignia[1] - x0, insignia[2] - y0)
    for p in palabras:
        _pegar(bloque, p.sprite, p.x - x0, p.y - y0)
    if giro:
        ancho, alto = bloque.size
        bloque = bloque.rotate(giro, expand=True, resample=Image.BICUBIC)
        x0 -= (bloque.width - ancho) // 2
        y0 -= (bloque.height - alto) // 2
    return bloque, x0, y0


def _componer_libre(palabras: list[Palabra], insignia: tuple | None) -> tuple[Image.Image, int, int] | None:
    """Bloque solo con el texto (sin marco), para los estilos que mueven el texto entero en 3D."""
    piezas = [(p.sprite, p.x, p.y) for p in palabras] + ([insignia] if insignia else [])
    if not piezas:
        return None
    x0 = min(x for _, x, _ in piezas)
    y0 = min(y for _, _, y in piezas)
    x1 = max(x + sp.width for sp, x, _ in piezas)
    y1 = max(y + sp.height for sp, _, y in piezas)
    bloque = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
    for sp, x, y in piezas:
        _pegar(bloque, sp, x - x0, y - y0)
    return bloque, x0, y0


def _indicador_escribiendo(x: int, y: int) -> list[tuple[Image.Image, int, int]]:
    """Burbujita «escribiendo…» con tres puntos; un cuadro por cada punto resaltado."""
    cuadros = []
    for activo in range(3):
        img = Image.new("RGBA", (190, 110), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((10, 10, 180, 100), radius=45, fill=(255, 255, 255, 255))
        for i in range(3):
            gris = 90 if i == activo else 175
            d.ellipse((48 + i * 36, 44, 70 + i * 36, 66), fill=(gris, gris, gris, 255))
        cuadros.append((img, x, y))
    return cuadros


# ------------------------------------------------------------------ fondos

def _degrade(ancho: int, alto: int, c1: str, c2: str) -> Image.Image:
    a, b = np.array(_hex(c1)[:3], np.float32), np.array(_hex(c2)[:3], np.float32)
    t = np.linspace(0, 1, alto, dtype=np.float32)[:, None, None]
    arr = (a * (1 - t) + b * t).repeat(ancho, axis=1).astype(np.uint8)
    return Image.fromarray(arr, "RGB").convert("RGBA")


def _mancha(diametro: int, color: str, alfa_max: int = 70) -> Image.Image:
    r = diametro / 2
    yy, xx = np.mgrid[0:diametro, 0:diametro]
    dist = np.sqrt((xx - r) ** 2 + (yy - r) ** 2) / r
    arr = np.zeros((diametro, diametro, 4), np.uint8)
    arr[..., :3] = _hex(color)[:3]
    arr[..., 3] = (np.clip(1 - dist, 0, 1) ** 2 * alfa_max).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def _ruido(ancho: int, alto: int, intensidad: int, semilla: int = 7) -> Image.Image:
    rng = np.random.default_rng(semilla)
    arr = np.zeros((alto, ancho, 4), np.uint8)
    arr[..., :3] = 255
    arr[..., 3] = (rng.random((alto, ancho)) * intensidad).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def _velo(ancho: int, alto: int) -> Image.Image:
    """Oscurece las fotos y clips para que el texto se lea: más oscuro abajo."""
    t = np.linspace(0, 1, alto, dtype=np.float32)[:, None]
    arr = np.zeros((alto, ancho, 4), np.uint8)
    arr[..., 3] = (110 + 115 * t ** 1.5).repeat(ancho, axis=1).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


class FondoMedio:
    """Foto con zoom lento (efecto Ken Burns) o clip real en loop, recortados para cubrir el cuadro."""

    def __init__(self, ruta: Path, ancho: int, alto: int):
        self.ruta, self.ancho, self.alto = ruta, ancho, alto
        self.es_clip = ruta.suffix.lower() == ".mp4"
        self._gen = None
        if not self.es_clip:
            img = ImageOps.exif_transpose(Image.open(ruta)).convert("RGB")
            self.base = ImageOps.fit(img, (int(ancho * 1.1), int(alto * 1.1)), Image.LANCZOS).convert("RGBA")

    def _frames(self):
        import imageio_ffmpeg
        gen = imageio_ffmpeg.read_frames(str(self.ruta))
        meta = next(gen)
        return gen, tuple(meta["size"])

    def cuadro(self, progreso: float) -> Image.Image:
        if not self.es_clip:
            z = 1 + 0.08 * progreso
            w, h = self.base.width / z, self.base.height / z
            cx = self.base.width / 2 + (self.base.width - w) * 0.25 * (progreso - 0.5)
            cy = self.base.height / 2
            caja = (int(cx - w / 2), int(cy - h / 2), int(cx + w / 2), int(cy + h / 2))
            return self.base.crop(caja).resize((self.ancho, self.alto), Image.BILINEAR)
        if self._gen is None:
            self._gen, self._tam = self._frames()
        try:
            crudo = next(self._gen)
        except StopIteration:
            self._gen, self._tam = self._frames()  # el clip es más corto que la escena: vuelve a empezar
            crudo = next(self._gen)
        img = Image.frombytes("RGB", self._tam, crudo)
        if img.size != (self.ancho, self.alto):
            img = ImageOps.fit(img, (self.ancho, self.alto), Image.BILINEAR)
        return img.convert("RGBA")

    def cerrar(self) -> None:
        if self._gen is not None:
            self._gen.close()
            self._gen = None


class Lienzo:
    """Fondo animado de cada estilo. Lo animado se dibuja a 1/4 de resolución y se escala (rápido y suave)."""

    def __init__(self, ancho: int, alto: int, asp: Aspecto, usuario: str):
        self.ancho, self.alto, self.asp = ancho, alto, asp
        self.tipo = asp.estilo.fondo
        aw, ah = ancho // 4, alto // 4
        self.chico = _degrade(aw, ah, asp.fondo1, asp.fondo2)
        self.velo = _velo(ancho, alto)
        self.firma = (_sprite_texto(_limpiar(usuario), 40 * ancho // 1080, _hex(asp.tinta, 200)) if usuario else None)
        self.manchas: list[Image.Image] = []
        self.franjas: list[Image.Image] = []
        self.fijo: Image.Image | None = None      # fondo estático a resolución completa
        self.patron: Image.Image | None = None    # patrón que se desplaza (grilla, puntos)
        self.paso = 0

        if self.tipo in ("luces", "claro"):
            alfa = 40 if self.tipo == "claro" else 60
            self.manchas = [_mancha(int(aw * 0.9), asp.acento, alfa), _mancha(int(aw * 0.7), asp.claro, 25)]
        elif self.tipo == "aurora":
            self.manchas = [_mancha(int(aw * 1.3), asp.acento, 170), _mancha(int(aw * 1.1), asp.fondo2 if _lum(asp.fondo2) > 60
                                                                        else _mezclar(asp.claro, asp.acento, 0.5), 150),
                            _mancha(int(aw * 1.0), asp.claro, 90)]
        elif self.tipo == "franjas":
            self.franjas = [self._franja(aw, ah, asp.acento, 70), self._franja(aw, ah, asp.claro, 30)]
        elif self.tipo == "neon":
            self.paso = 90 * ancho // 1080
            grilla = _degrade(ancho, alto + self.paso, asp.fondo1, asp.fondo2)
            d = ImageDraw.Draw(grilla)
            for x in range(0, ancho, self.paso):
                d.line((x, 0, x, grilla.height), fill=_hex(asp.acento, 26), width=2)
            for y in range(0, grilla.height, self.paso):
                d.line((0, y, ancho, y), fill=_hex(asp.acento, 26), width=2)
            self.patron = grilla
            self.fijo = self._vineta(ancho, alto, 170)
        elif self.tipo == "puntos":
            self.paso = 36 * ancho // 1080
            puntos = _degrade(ancho + self.paso, alto + self.paso, asp.fondo1, asp.fondo1)
            d = ImageDraw.Draw(puntos)
            oscuro = _hex(_mezclar(asp.fondo1, asp.oscuro, 0.35), 255)
            for fila, y in enumerate(range(0, puntos.height, self.paso)):
                r = 3 + 9 * (y / puntos.height) ** 1.3  # semitono: puntos más grandes hacia abajo
                desplazado = (self.paso // 2) if fila % 2 else 0
                for x in range(desplazado, puntos.width, self.paso):
                    d.ellipse((x - r, y - r, x + r, y + r), fill=oscuro)
            self.patron = puntos
        elif self.tipo == "papel":
            fijo = _degrade(ancho, alto, asp.fondo1, asp.fondo2)
            fijo.alpha_composite(_ruido(ancho, alto, 18))
            d = ImageDraw.Draw(fijo)
            for y in (int(alto * 0.1), int(alto * 0.1) + 10, int(alto * 0.86)):
                d.line((MARGEN, y, ancho - MARGEN, y), fill=_hex(asp.oscuro, 150), width=3 if y != int(alto * 0.1) + 10 else 1)
            self.fijo = fijo
        elif self.tipo == "pizarra":
            fijo = _degrade(ancho, alto, asp.fondo1, asp.fondo2)
            fijo.alpha_composite(_ruido(ancho, alto, 22, semilla=3))
            rng = np.random.default_rng(11)
            for _ in range(6):  # marcas de borrador
                m = _mancha(int(ancho * rng.uniform(0.4, 0.8)), "#ffffff", 16)
                _pegar(fijo, m, int(rng.uniform(-0.2, 0.8) * ancho), int(rng.uniform(0, 0.9) * alto))
            borde = max(14, ancho // 60)
            ImageDraw.Draw(fijo).rectangle((0, 0, ancho - 1, alto - 1), outline=_hex("#6b4a2b"), width=borde)
            self.fijo = fijo
        elif self.tipo == "rayos":
            self.rayos = Image.new("RGBA", (aw, ah), (0, 0, 0, 0))
        elif self.tipo == "noticia":
            self.manchas = [_mancha(int(aw * 0.9), asp.acento, 45)]
            alto_cinta = 66 * ancho // 1080
            f = fuente(int(alto_cinta * 0.5))
            nombre = _limpiar(usuario) or "COTORRA"
            texto = f"  {nombre.upper()}   •   "
            ancho_texto = int(f.getlength(texto))
            cinta = Image.new("RGBA", (ancho + ancho_texto * 2, alto_cinta), _hex(asp.acento))
            d = ImageDraw.Draw(cinta)
            for k in range(cinta.width // ancho_texto + 1):
                d.text((k * ancho_texto, alto_cinta / 2), texto, font=f, fill=_hex(_legible_sobre(asp.acento, asp)),
                       anchor="lm")
            self.cinta, self.paso_cinta = cinta, ancho_texto
            self.firma = None  # el nombre corre en la cinta
        elif self.tipo == "escritorio":
            fijo = _degrade(ancho, alto, asp.fondo1, asp.fondo2)
            fijo.alpha_composite(_ruido(ancho, alto, 26, semilla=5))
            fijo.alpha_composite(self._vineta(ancho, alto, 120))
            self.fijo = fijo
        elif self.tipo in ("terminal", "chat"):
            fijo = _degrade(ancho, alto, asp.fondo1, asp.fondo2)
            d = ImageDraw.Draw(fijo)
            nombre = _limpiar(usuario).lstrip("@") or "cotorra"
            cabecera = 150 * ancho // 1080
            if self.tipo == "terminal":
                for y in range(0, alto, 4):  # líneas de barrido de monitor
                    d.line((0, y, ancho, y), fill=(0, 0, 0, 40))
                d.rectangle((0, 0, ancho, cabecera), fill=_hex(_mezclar(asp.fondo1, "#ffffff", 0.08)))
                for i, color in enumerate(("#ff5f56", "#ffbd2e", "#27c93f")):
                    d.ellipse((50 + i * 54, cabecera / 2 - 16, 82 + i * 54, cabecera / 2 + 16), fill=_hex(color))
                d.text((ancho / 2, cabecera / 2), f"~/{nombre}", font=fuente(38, "mono"),
                       fill=_hex(asp.texto, 170), anchor="mm")
                fijo.alpha_composite(self._vineta(ancho, alto, 150))
            else:
                for y in range(cabecera + 30, alto, 70):  # textura suave de fondo de chat
                    for x in range((y // 70 % 2) * 35, ancho, 70):
                        d.ellipse((x, y, x + 6, y + 6), fill=_hex(asp.oscuro, 18))
                d.rectangle((0, 0, ancho, cabecera), fill=_hex("#ffffff"))
                d.ellipse((50, cabecera / 2 - 42, 134, cabecera / 2 + 42), fill=_hex(asp.acento))
                d.text((92, cabecera / 2), nombre[:1].upper(), font=fuente(46),
                       fill=_hex(_legible_sobre(asp.acento, asp)), anchor="mm")
                d.text((160, cabecera / 2 - 20), nombre, font=fuente(40), fill=_hex(asp.oscuro), anchor="lm")
                d.text((160, cabecera / 2 + 24), "en línea", font=fuente(30, "fina"), fill=_hex("#25a45c"), anchor="lm")
            self.fijo = fijo
            self.firma = None  # el nombre ya está en la cabecera
        elif self.tipo == "lujo":
            fijo = _degrade(ancho, alto, asp.fondo1, asp.fondo2)
            fijo.alpha_composite(_ruido(ancho, alto, 10, semilla=9))
            d = ImageDraw.Draw(fijo)
            for inset, grosor in ((48, 3), (64, 1)):
                d.rectangle((inset, inset, ancho - inset, alto - inset), outline=_hex(asp.acento, 200), width=grosor)
            for cx, cy in ((48, 48), (ancho - 48, 48), (48, alto - 48), (ancho - 48, alto - 48)):
                d.polygon([(cx, cy - 14), (cx + 14, cy), (cx, cy + 14), (cx - 14, cy)], fill=_hex(asp.acento))
            fijo.alpha_composite(self._vineta(ancho, alto, 140))
            self.fijo = fijo
        elif self.tipo in ("piso3d", "espacio", "flotantes", "estudio", "isometrico"):
            self._iniciar_3d(ancho, alto, asp)
        elif self.tipo in ("carton", "grafico", "dividido", "cuaderno", "nouveau", "bauhaus", "pixel", "acuarela",
                           "vaporwave"):
            self.fijo = self._fondo_dibujado(ancho, alto, asp)
        elif self.tipo == "glitch":
            fijo = _degrade(ancho, alto, asp.fondo1, asp.fondo2)
            fijo.alpha_composite(_ruido(ancho, alto, 30, semilla=13))
            d = ImageDraw.Draw(fijo)
            for y in range(0, alto, 3):
                d.line((0, y, ancho, y), fill=(0, 0, 0, 55))
            self.fijo = fijo

    def _fondo_dibujado(self, ancho: int, alto: int, asp: Aspecto) -> Image.Image:
        """Fondos fijos de Recorte (cartón con recortes), Dato (grilla de gráfico), Antes y después (pantalla
        partida) y Garabato (hoja de cuaderno)."""
        fijo = _degrade(ancho, alto, asp.fondo1, asp.fondo2)
        capa = Image.new("RGBA", (ancho, alto), (0, 0, 0, 0))  # líneas semitransparentes: se mezclan al final
        d = ImageDraw.Draw(capa)
        rng = np.random.default_rng(21)
        if self.tipo == "carton":
            fijo.alpha_composite(_ruido(ancho, alto, 30, semilla=4))
            colores = [asp.acento, _mezclar(asp.claro, "#ffffff", 0.5), _mezclar(asp.oscuro, asp.acento, 0.4), "#f4ecd8"]
            for k, (fx, fy) in enumerate(((0.08, 0.1), (0.82, 0.14), (0.12, 0.84), (0.86, 0.8), (0.5, 0.04),
                                          (0.55, 0.95))):
                w, h = int(ancho * rng.uniform(0.22, 0.38)), int(ancho * rng.uniform(0.12, 0.22))
                hoja = _papel(w, h, colores[k % len(colores)], 100 + k, irregular=7)
                hoja = _con_alfa(hoja.rotate(rng.uniform(-18, 18), expand=True, resample=Image.BICUBIC), 0.55)
                _pegar(fijo, hoja, int(ancho * fx - hoja.width / 2), int(alto * fy - hoja.height / 2))
            for fx, fy, giro in ((0.2, 0.06, 20), (0.78, 0.9, -15)):  # tiras de cinta
                cinta = Image.new("RGBA", (200, 56), _hex("#efe2b8", 170)).rotate(giro, expand=True,
                                                                                  resample=Image.BICUBIC)
                _pegar(fijo, cinta, int(ancho * fx), int(alto * fy))
            fijo.alpha_composite(self._vineta(ancho, alto, 110))
        elif self.tipo == "grafico":
            paso = 90 * ancho // 1080
            for x in range(0, ancho, paso):
                d.line((x, 0, x, alto), fill=_hex(asp.claro, 14), width=1)
            for y in range(0, alto, paso):
                d.line((0, y, ancho, y), fill=_hex(asp.claro, 14), width=1)
            base = int(alto * 0.86)
            d.line((MARGEN, base, ancho - MARGEN, base), fill=_hex(asp.claro, 60), width=3)
            self.barras = [(MARGEN + 30 + k * 120, rng.uniform(0.25, 1.0), rng.uniform(0, 6)) for k in
                           range((ancho - 2 * MARGEN - 60) // 120 + 1)]
            self.base_barras = base
            fijo.alpha_composite(self._vineta(ancho, alto, 150))
        elif self.tipo == "dividido":
            mitad = Image.new("RGBA", (ancho // 2, alto), _hex(_mezclar(asp.fondo1, asp.acento, 0.28)))
            fijo.alpha_composite(mitad, (ancho // 2, 0))
            fijo.alpha_composite(_ruido(ancho, alto, 12, semilla=8))
            d.line((ancho // 2, 0, ancho // 2, alto), fill=_hex(asp.claro, 70), width=3)
        elif self.tipo == "nouveau":
            self._nouveau(fijo, d, ancho, alto, asp)
        elif self.tipo == "bauhaus":
            self._bauhaus(d, ancho, alto, asp)
        elif self.tipo == "pixel":
            self._pixel(fijo, ancho, alto, asp, rng)
        elif self.tipo == "acuarela":
            self._acuarela(fijo, ancho, alto, asp)
        elif self.tipo == "vaporwave":
            self._vaporwave(d, ancho, alto)
        else:  # cuaderno
            fijo.alpha_composite(_ruido(ancho, alto, 10, semilla=6))
            renglon = 74 * ancho // 1080
            for y in range(int(alto * 0.08), alto, renglon):
                d.line((0, y, ancho, y), fill=_hex("#7fa7d6", 70), width=2)
            d.line((MARGEN - 24, 0, MARGEN - 24, alto), fill=_hex("#e07a7a", 120), width=3)
            for y in (alto * 0.2, alto * 0.5, alto * 0.8):  # agujeros de carpeta
                d.ellipse((22, y - 18, 58, y + 18), fill=_hex(_mezclar(asp.fondo1, "#000000", 0.18)))
        fijo.alpha_composite(capa)
        return fijo

    @staticmethod
    def _nouveau(fijo: Image.Image, d: ImageDraw.ImageDraw, ancho: int, alto: int, asp: Aspecto) -> None:
        """Marco art nouveau: doble filete con esquinas en arco y tallos con hojas que suben por los costados."""
        fijo.alpha_composite(_ruido(ancho, alto, 14, semilla=12))
        oro = _mezclar(asp.acento, "#b08a3e", 0.5)
        m = 56
        for inset, grosor in ((m, 4), (m + 16, 2)):
            d.rounded_rectangle((inset, inset, ancho - inset, alto - inset), radius=150, outline=_hex(oro, 230),
                                width=grosor)
        for lado in (1, -1):  # tallos ondulados con hojas
            x_base = m + 40 if lado == 1 else ancho - m - 40
            puntos = [(x_base + lado * 26 * math.sin(y / 120), y) for y in range(int(alto * 0.2), int(alto * 0.8), 6)]
            d.line(puntos, fill=_hex(oro, 200), width=4, joint="curve")
            for k, (x, y) in enumerate(puntos[::14]):
                dx = lado * (1 if k % 2 else -1) * 34
                d.ellipse((x + dx - 22, y - 11, x + dx + 22, y + 11), fill=_hex(oro, 150))
        for cx, cy in ((ancho / 2, m + 8), (ancho / 2, alto - m - 8)):  # flor en el centro de arriba y abajo
            for k in range(6):
                a = k * math.pi / 3
                d.ellipse((cx + 26 * math.cos(a) - 16, cy + 26 * math.sin(a) - 16, cx + 26 * math.cos(a) + 16,
                           cy + 26 * math.sin(a) + 16), fill=_hex(oro, 210))
            d.ellipse((cx - 14, cy - 14, cx + 14, cy + 14), fill=_hex(asp.acento))

    @staticmethod
    def _bauhaus(d: ImageDraw.ImageDraw, ancho: int, alto: int, asp: Aspecto) -> None:
        """Composición geométrica: círculo, medio círculo, bloque y diagonal, con los colores de la marca + negro."""
        negro, rojo, amarillo = "#151515", asp.acento, _mezclar(asp.acento, "#f2c230", 0.55)
        azul = _mezclar(asp.oscuro, "#1f4fa3", 0.55)
        d.ellipse((ancho * 0.42, alto * 0.04, ancho * 0.42 + 560, alto * 0.04 + 560), fill=_hex(rojo))
        d.rectangle((0, alto * 0.08, ancho * 0.34, alto * 0.3), fill=_hex(azul))
        d.pieslice((ancho * 0.05, alto * 0.24, ancho * 0.05 + 520, alto * 0.24 + 520), 180, 360, fill=_hex(amarillo))
        d.polygon([(0, alto * 0.42), (ancho, alto * 0.36), (ancho, alto * 0.38), (0, alto * 0.44)], fill=_hex(negro))
        d.rectangle((ancho * 0.82, alto * 0.82, ancho * 0.82 + 110, alto * 0.82 + 110), fill=_hex(rojo))
        for k in range(5):
            d.ellipse((MARGEN + k * 44, alto * 0.88, MARGEN + k * 44 + 22, alto * 0.88 + 22), fill=_hex(negro))

    @staticmethod
    def _pixel(fijo: Image.Image, ancho: int, alto: int, asp: Aspecto, rng) -> None:
        """Paisaje de videojuego: cielo en franjas, estrellas, montañas y piso de bloques, todo en píxeles."""
        p = 12
        chico = Image.new("RGBA", (ancho // p, alto // p), (0, 0, 0, 0))
        d = ImageDraw.Draw(chico)
        w, h = chico.size
        for i in range(8):  # cielo en franjas (como una paleta limitada)
            d.rectangle((0, h * i / 14, w, h * (i + 1) / 14), fill=_hex(_mezclar(asp.fondo1, asp.fondo2, i / 8)))
        d.rectangle((0, h * 8 / 14, w, h), fill=_hex(asp.fondo2))
        for _ in range(40):
            x, y = int(rng.uniform(0, w)), int(rng.uniform(0, h * 0.45))
            d.point((x, y), fill=(255, 255, 255, 220))
        d.ellipse((w * 0.68, h * 0.1, w * 0.68 + 14, h * 0.1 + 14), fill=_hex("#fff3b0"))
        for x0, alto_m, color in ((-10, 0.3, _mezclar(asp.oscuro, "#3b2a6b", 0.5)), (30, 0.24, _mezclar(asp.oscuro, "#24184a", 0.6))):
            cima = h * (0.78 - alto_m)
            d.polygon([(x0, h * 0.78), (x0 + 30, cima), (x0 + 60, h * 0.78)], fill=_hex(color))
            d.polygon([(x0 + 40, h * 0.78), (x0 + 75, cima + 8), (x0 + 110, h * 0.78)], fill=_hex(color))
        verde, tierra = _mezclar(asp.acento, "#3fbf4f", 0.6), _mezclar(asp.oscuro, "#7a4a24", 0.5)
        d.rectangle((0, h * 0.78, w, h * 0.8), fill=_hex(verde))
        d.rectangle((0, h * 0.8, w, h), fill=_hex(tierra))
        for x in range(0, w, 6):
            for y in range(int(h * 0.82), h, 5):
                d.point(((x + (y // 5) * 3) % w, y), fill=_hex(_mezclar(tierra, "#000000", 0.3)))
        fijo.alpha_composite(chico.resize((ancho, alto), Image.NEAREST))

    @staticmethod
    def _acuarela(fijo: Image.Image, ancho: int, alto: int, asp: Aspecto) -> None:
        """Manchas de acuarela: formas irregulares con borde más oscuro (donde se seca el pigmento)."""
        fijo.alpha_composite(_ruido(ancho, alto, 16, semilla=31))
        rng = np.random.default_rng(17)
        tintas = [asp.acento, _mezclar(asp.acento, "#7fb3d5", 0.5), _mezclar(asp.claro, asp.acento, 0.4),
                  _mezclar(asp.acento, "#e8a0b4", 0.5)]
        for k, (fx, fy, tam) in enumerate(((0.15, 0.12, 0.75), (0.9, 0.25, 0.6), (0.1, 0.85, 0.7), (0.85, 0.9, 0.65),
                                           (0.55, 0.05, 0.45))):
            r = ancho * tam / 2
            cx, cy = ancho * fx, alto * fy
            puntos = []
            for i in range(48):
                a = i / 48 * 2 * math.pi
                rr = r * (0.75 + 0.25 * math.sin(3 * a + k) + rng.uniform(-0.08, 0.08))
                puntos.append((cx + rr * math.cos(a), cy + rr * 0.8 * math.sin(a)))
            mascara = Image.new("L", (ancho, alto), 0)
            ImageDraw.Draw(mascara).polygon(puntos, fill=255)
            mascara = mascara.filter(ImageFilter.GaussianBlur(10))
            borde = mascara.filter(ImageFilter.FIND_EDGES).filter(ImageFilter.GaussianBlur(3))
            capa = Image.new("RGBA", (ancho, alto), _hex(tintas[k % len(tintas)]))
            capa.putalpha(mascara.point(lambda v: int(v * 0.5)))
            fijo.alpha_composite(capa)
            filo = Image.new("RGBA", (ancho, alto), _hex(_mezclar(tintas[k % len(tintas)], "#000000", 0.2)))
            filo.putalpha(borde.point(lambda v: min(255, v * 5)))
            fijo.alpha_composite(filo)

    @staticmethod
    def _vaporwave(d: ImageDraw.ImageDraw, ancho: int, alto: int) -> None:
        """Sol a rayas sobre el horizonte (la grilla del piso se mueve en _grilla_vapor)."""
        horizonte = int(alto * 0.62)
        cx, r = ancho / 2, ancho * 0.36
        for y in range(int(horizonte - 2 * r), horizonte):
            dy = y - (horizonte - r)
            if abs(dy) > r:
                continue
            franja = (horizonte - y) < r * 0.9 and int((horizonte - y) / 22) % 2 == 0 and (horizonte - y) < r
            if franja and (horizonte - y) < r * 0.75:
                continue  # rayas del sol
            mitad = math.sqrt(r * r - dy * dy)
            t = (y - (horizonte - 2 * r)) / (2 * r)
            color = _mezclar("#fff36b", "#ff3ea5", min(1.0, max(0.0, t * 1.3)))
            d.line((cx - mitad, y, cx + mitad, y), fill=_hex(color))
        d.rectangle((0, horizonte, ancho, alto), fill=_hex("#1b0835"))

    def _grilla_vapor(self, img: Image.Image, t: float) -> None:
        capa = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(capa)
        w, h = self.ancho, self.alto
        hy, cx = int(h * 0.62), w / 2
        for i in range(-12, 13):
            d.line((cx + i * 14, hy, cx + i * w * 0.2, h), fill=(255, 79, 216, 200), width=3)
        avance = (t * 0.6) % 1.0
        for k in range(14):
            distancia = 1 + k - avance
            if distancia > 0.25:
                y = hy + (h - hy) / distancia
                d.line((0, y, w, y), fill=(255, 79, 216, int(220 * min(1.0, 1.6 / distancia))), width=3)
        img.alpha_composite(capa)

    def _barras(self, img: Image.Image, t: float) -> None:
        """Dato: barras de gráfico que suben y bajan suavemente detrás del texto."""
        capa = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(capa)
        for x, altura, fase in self.barras:
            h = self.alto * 0.1 * altura * (0.75 + 0.25 * math.sin(0.9 * t + fase))
            d.rectangle((x, self.base_barras - h, x + 70, self.base_barras), fill=_hex(self.asp.acento, 34))
        img.alpha_composite(capa)

    @staticmethod
    def _franja(aw: int, ah: int, color: str, alfa: int) -> Image.Image:
        img = Image.new("RGBA", (aw * 2, int(ah * 0.12)), _hex(color, alfa))
        return img.rotate(-14, expand=True, resample=Image.BICUBIC)

    @staticmethod
    def _vineta(ancho: int, alto: int, fuerza: int) -> Image.Image:
        yy, xx = np.mgrid[0:alto:4, 0:ancho:4]
        d = np.sqrt(((xx - ancho / 2) / (ancho / 2)) ** 2 + ((yy - alto / 2) / (alto / 2)) ** 2)
        arr = np.zeros((*d.shape, 4), np.uint8)
        arr[..., 3] = (np.clip(d - 0.55, 0, 1) * fuerza).astype(np.uint8)
        return Image.fromarray(arr, "RGBA").resize((ancho, alto), Image.BILINEAR)

    # ---------------------------------------------------------- fondos 3D
    def _iniciar_3d(self, ancho: int, alto: int, asp: Aspecto) -> None:
        fijo = _degrade(ancho, alto, asp.fondo1, asp.fondo2)
        rng = np.random.default_rng(5)
        if self.tipo == "piso3d":
            self.horizonte = int(alto * 0.68)
            piso = _degrade(ancho, alto - self.horizonte, _mezclar(asp.fondo2, "#000000", 0.3),
                            _mezclar(asp.fondo1, "#000000", 0.4))
            fijo.alpha_composite(piso, (0, self.horizonte))
            brillo = _mancha(int(ancho * 1.6), asp.acento, 90)
            _pegar(fijo, brillo, int(ancho / 2 - brillo.width / 2), int(self.horizonte - brillo.height / 2))
            ImageDraw.Draw(fijo, "RGBA").line((0, self.horizonte, ancho, self.horizonte),
                                              fill=_hex(_mezclar(asp.acento, "#ffffff", 0.4), 220), width=3)
        elif self.tipo == "espacio":
            for color, alfa, x, y, diametro in ((asp.acento, 55, 0.3, 0.3, 1.4), (asp.claro, 25, 0.75, 0.7, 1.2)):
                nebulosa = _mancha(int(ancho * diametro), color, alfa)
                _pegar(fijo, nebulosa, int(ancho * x - nebulosa.width / 2), int(alto * y - nebulosa.height / 2))
            n = 240
            self.particulas = rng.uniform(-1, 1, (n, 2)) * [ancho * 1.3, alto * 1.3]
            self.prof_part = rng.uniform(0, 1, n)
            self.color_part = rng.integers(0, 3, n)
        elif self.tipo == "flotantes":
            for color, alfa, x, y in ((asp.acento, 50, 0.2, 0.25), (asp.claro, 20, 0.8, 0.75)):
                luz = _mancha(int(ancho * 1.2), color, alfa)
                _pegar(fijo, luz, int(ancho * x - luz.width / 2), int(alto * y - luz.height / 2))
            n = 11
            self.fichas = list(zip(rng.uniform(-700, 700, n), rng.uniform(-1200, 1200, n), rng.uniform(0, 1, n),
                                   rng.uniform(140, 300, n), rng.uniform(0, 360, n), rng.uniform(-1, 1, n),
                                   rng.uniform(-1, 1, n), rng.integers(0, 3, n)))
        elif self.tipo == "estudio":
            foco = _mancha(int(ancho * 1.5), asp.claro, 55)
            _pegar(fijo, foco, int(ancho / 2 - foco.width / 2), int(alto * 0.25 - foco.height / 2))
            piso_y = int(alto * 0.72)
            piso = _degrade(ancho, alto - piso_y, _mezclar(asp.fondo1, "#ffffff", 0.08), asp.fondo2)
            fijo.alpha_composite(piso, (0, piso_y))
            fijo.alpha_composite(self._vineta(ancho, alto, 170))
        elif self.tipo == "isometrico":
            d = ImageDraw.Draw(fijo, "RGBA")
            paso, pendiente = 90, math.tan(math.radians(30))
            for k in range(-int(alto / pendiente / paso) - 2, int(ancho / paso) + int(alto / pendiente / paso) + 2):
                x0 = k * paso
                d.line((x0, 0, x0 + alto / pendiente, alto), fill=_hex(asp.oscuro, 22), width=2)
                d.line((x0, 0, x0 - alto / pendiente, alto), fill=_hex(asp.oscuro, 22), width=2)
            self.cubos = [(0.14, 0.14, 105, 0.0), (0.86, 0.1, 75, 1.3), (0.1, 0.8, 90, 2.1), (0.88, 0.82, 125, 3.4),
                          (0.8, 0.32, 55, 4.2), (0.22, 0.9, 65, 5.0)]
        self.fijo = fijo

    def _capa_3d(self, img: Image.Image, t: float) -> None:
        d = ImageDraw.Draw(img, "RGBA")
        w, h, asp = self.ancho, self.alto, self.asp
        if self.tipo == "piso3d":  # grilla del piso en perspectiva, avanzando hacia la cámara
            hy, cx = self.horizonte, w / 2
            for i in range(-14, 15):
                xb = cx + i * w * 0.16
                d.line((cx + (xb - cx) * 0.03, hy + 2, xb, h), fill=_hex(asp.acento, 150), width=2)
            avance = (t * 0.9) % 1.0
            for k in range(18):
                distancia = 1 + k - avance
                if distancia <= 0.2:
                    continue
                y = hy + (h - hy) / distancia
                d.line((0, y, w, y), fill=_hex(asp.acento, int(170 * min(1.0, 1.4 / distancia))), width=2)
        elif self.tipo == "espacio":  # partículas que vienen hacia la cámara, con estela
            colores = (asp.acento, asp.claro, _mezclar(asp.acento, asp.claro, 0.5))
            z = ((self.prof_part - t * 0.28) % 1.0) * 2600 + 120
            focal = tresd.FOCAL
            for (px, py), zz, c in zip(self.particulas, z, self.color_part):
                x, y = w / 2 + focal * px / zz, h / 2 + focal * py / zz
                x2, y2 = w / 2 + focal * px / (zz + 110), h / 2 + focal * py / (zz + 110)
                if -50 < x < w + 50 and -50 < y < h + 50:
                    d.line((x2, y2, x, y), fill=_hex(colores[c], int(255 * min(1.0, 700 / zz))),
                           width=max(1, int(2600 / zz)))
        elif self.tipo == "flotantes":  # tarjetas translúcidas que giran y se acercan lentamente
            colores = (asp.acento, asp.claro, _mezclar(asp.acento, asp.claro, 0.5))
            caras = []
            for x, y, z0, lado, fase, vy, vp, c in self.fichas:
                mitad = lado / 2
                esquinas = np.array([[-mitad, -mitad, 0], [mitad, -mitad, 0], [mitad, mitad, 0], [-mitad, mitad, 0]])
                z = ((z0 - t * 0.05) % 1.0) * 1800 + 150
                r = tresd.poligono(esquinas, w / 2, h / 2, fase + t * 25 * vy, fase / 2 + t * 18 * vp,
                                   desplazamiento=(x, y, z))
                if r:
                    caras.append((r, c))
            for (puntos, profundidad, nz), c in sorted(caras, key=lambda x: -x[0][1]):
                brillo = 0.45 + 0.55 * abs(nz)
                color = _mezclar(colores[c], "#000000", 1 - brillo)
                d.polygon(puntos, fill=_hex(color, 95), outline=_hex(_mezclar(color, "#ffffff", 0.4), 140))
        elif self.tipo == "isometrico":  # cubos isométricos que flotan
            for fx, fy, lado, fase in self.cubos:
                x, y = w * fx, h * fy + 14 * math.sin(1.1 * t + fase)
                dx, dy = lado * 0.866, lado / 2
                d.polygon([(x, y - lado), (x + dx, y - dy), (x, y), (x - dx, y - dy)],
                          fill=_hex(_mezclar(asp.acento, "#ffffff", 0.35)))
                d.polygon([(x - dx, y - dy), (x, y), (x, y + lado), (x - dx, y + dy)], fill=_hex(asp.acento))
                d.polygon([(x, y), (x + dx, y - dy), (x + dx, y + dy), (x, y + lado)],
                          fill=_hex(_mezclar(asp.acento, "#000000", 0.25)))

    def _interferencia(self, img: Image.Image, t: float) -> None:
        """Barras de color al azar en algunos cuadros (más fuertes cada ~2,4 s)."""
        cuadro = int(t * FPS)
        rng = np.random.default_rng(cuadro)
        fuerte = (t % 2.4) < 0.12
        if not fuerte and rng.random() > 0.22:
            return
        d = ImageDraw.Draw(img)
        for _ in range(rng.integers(2, 6) if fuerte else rng.integers(1, 3)):
            y = int(rng.uniform(0, self.alto))
            alto = int(rng.uniform(4, 40 if fuerte else 14))
            color = ("#00e5ff", "#ff2bd6", self.asp.acento)[int(rng.integers(0, 3))]
            x = int(rng.uniform(-200, self.ancho * 0.6))
            d.rectangle((x, y, x + int(rng.uniform(200, self.ancho)), y + alto), fill=_hex(color, 80 if fuerte else 50))

    def _animado(self, t: float) -> Image.Image:
        chico = self.chico.copy()
        cw, ch = chico.size
        velocidad = 0.45 if self.tipo == "aurora" else 0.25
        for i, m in enumerate(self.manchas):
            fase = t * (velocidad + 0.1 * i) + i * 2.1
            _pegar(chico, m, int(cw * (0.5 + 0.38 * math.sin(fase)) - m.width / 2),
                   int(ch * (0.2 + 0.32 * i + 0.14 * math.cos(fase * 1.3)) - m.height / 2))
        for i, franja in enumerate(self.franjas):
            corrimiento = int((t * 18 * (1 + i)) % (cw * 0.6)) - int(cw * 0.3)
            _pegar(chico, franja, corrimiento - franja.width // 4, int(ch * (0.15 + 0.62 * i)))
        if self.tipo == "rayos":
            capa = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            d = ImageDraw.Draw(capa)
            cx, cy, r = cw / 2, ch * 0.46, max(cw, ch) * 1.2
            giro = math.radians(t * 6)
            for k in range(0, 24, 2):
                a1, a2 = giro + k * math.pi / 12, giro + (k + 1) * math.pi / 12
                d.polygon([(cx, cy), (cx + r * math.cos(a1), cy + r * math.sin(a1)),
                           (cx + r * math.cos(a2), cy + r * math.sin(a2))], fill=_hex(self.asp.acento, 45))
            chico.alpha_composite(capa)
            sol = _mancha(int(cw * 0.9), "#ffffff", 120)
            _pegar(chico, sol, int(cx - sol.width / 2), int(cy - sol.height / 2))
        return chico.resize((self.ancho, self.alto), Image.BILINEAR)

    def base(self, t: float, medio: FondoMedio | None = None, progreso: float = 0.0) -> Image.Image:
        w, h = self.ancho, self.alto
        if medio:
            img = medio.cuadro(progreso)
            img.alpha_composite(self.velo)
        elif self.patron is not None:
            corrimiento = int(t * 22) % self.paso
            img = self.patron.crop((corrimiento if self.tipo == "puntos" else 0, corrimiento,
                                    (corrimiento if self.tipo == "puntos" else 0) + w, corrimiento + h))
            if self.fijo is not None:
                img.alpha_composite(self.fijo)
        elif self.fijo is not None:
            img = self.fijo.copy()
            if self.tipo == "glitch":
                self._interferencia(img, t)
            elif self.tipo in ("piso3d", "espacio", "flotantes", "isometrico"):
                self._capa_3d(img, t)
            elif self.tipo == "grafico":
                self._barras(img, t)
            elif self.tipo == "vaporwave":
                self._grilla_vapor(img, t)
        else:
            img = self._animado(t)
        if self.tipo == "noticia" and not medio:
            corrimiento = int(t * 140) % self.paso_cinta
            _pegar(img, self.cinta.crop((corrimiento, 0, corrimiento + w, self.cinta.height)), 0, int(h * 0.9))
        if self.firma:
            _pegar(img, self.firma, (w - self.firma.width) // 2, h - self.firma.height - int(h * 0.05))
        return img


# ------------------------------------------------------------------ subtítulos

def _agrupar_subtitulos(palabras: list[tuple[float, float, str]], desplazamiento: float) -> list[Subtitulo]:
    """Frases cortas de hasta 4 palabras, cortando en pausas y puntuación (más fáciles de leer en el celular)."""
    grupos: list[list[tuple[float, float, str]]] = [[]]
    for i, (ini, fin, txt) in enumerate(palabras):
        actual = grupos[-1]
        pausa = actual and ini - actual[-1][1] > 0.35
        if actual and (len(actual) >= 4 or pausa):
            grupos.append([])
        grupos[-1].append((ini + desplazamiento, fin + desplazamiento, txt))
        if re.search(r"[.,;:!?]$", txt) and i < len(palabras) - 1:
            grupos.append([])
    grupos = [g for g in grupos if g]
    salida = []
    for i, g in enumerate(grupos):
        fin = grupos[i + 1][0][0] if i + 1 < len(grupos) else g[-1][1] + 0.4
        salida.append(Subtitulo(g[0][0], fin, g))
    return salida


def _dibujar_subtitulo(img: Image.Image, sub: Subtitulo, t: float, asp: Aspecto) -> None:
    W, H = img.size
    tamano = 54 * W // 1080
    f = fuente(tamano)
    textos = [_limpiar(p[2]) for p in sub.palabras]
    hueco = f.getlength(" ")
    anchos = [f.getlength(x) for x in textos]
    total = sum(anchos) + hueco * (len(textos) - 1)
    alto = int(tamano * 1.55)
    x = (W - total) / 2
    y = int(H * 0.79)
    capa = Image.new("RGBA", (int(total + tamano), alto), (0, 0, 0, 0))
    ImageDraw.Draw(capa).rounded_rectangle((0, 0, capa.width - 1, alto - 1), radius=alto // 2, fill=(0, 0, 0, 150))
    _pegar(img, capa, int(x - tamano / 2), y)
    dib = ImageDraw.Draw(img)
    cx = x
    actual = max((i for i, p in enumerate(sub.palabras) if p[0] <= t), default=0)
    resalte = asp.acento if _lum(asp.acento) > 70 else _mezclar(asp.acento, "#ffffff", 0.5)
    for i, (texto, ancho) in enumerate(zip(textos, anchos)):
        color = _hex(resalte) if i == actual else (255, 255, 255, 255)
        dib.text((cx, y + alto / 2), texto, font=f, fill=color, anchor="lm")
        cx += ancho + hueco


# ------------------------------------------------------------------ animación de escenas

def _aparicion(animacion: str, t: float, palabra: Palabra) -> tuple[float, float, float, float, float]:
    """Para una palabra en el instante t (desde que arranca la escena) devuelve
    (opacidad, desplazamiento horizontal, desplazamiento vertical, escala, fracción visible de izq. a der.)."""
    x = t - palabra.retraso
    if animacion == "maquina":
        return (1.0 if x >= 0 else 0.0), 0.0, 0.0, 1.0, 1.0
    if animacion == "trazo":
        return (1.0 if x >= 0 else 0.0), 0.0, 0.0, 1.0, ease(x / 0.4)
    if animacion == "teclear":
        if x < 0:
            return 0.0, 0.0, 0.0, 1.0, 0.0
        letras = min(palabra.letras, int(x / PASO_TECLA) + 1)
        ancho_letras = (palabra.sprite.width - 2 * palabra.margen) * letras / max(1, palabra.letras)
        return 1.0, 0.0, 0.0, 1.0, min(1.0, (palabra.margen + ancho_letras + (palabra.margen if letras == palabra.letras
                                                                                else 0)) / palabra.sprite.width)
    if animacion == "pop":
        if x <= 0:
            return 0.0, 0.0, 0.0, 1.0, 1.0
        return min(1.0, x / 0.12), 0.0, 0.0, 0.55 + 0.45 * ease_rebote(x / 0.4), 1.0
    if animacion == "deslizar":
        a = ease(x / 0.4)
        return a, -(1 - a) * 260, 0.0, 1.0, 1.0
    if animacion == "fundido":
        a = ease(x / 0.8)
        return a, 0.0, (1 - a) * 12, 1.0, 1.0
    if animacion == "glitch":
        if x <= 0:
            return 0.0, 0.0, 0.0, 1.0, 1.0
        rng = np.random.default_rng(int(t * FPS) * 31 + palabra.x)
        if x < 0.35:  # entra con sacudón: titila y salta de lugar
            return (1.0 if rng.random() > 0.3 else 0.25), float(rng.uniform(-28, 28)), 0.0, 1.0, 1.0
        if (t % 2.4) < 0.12:
            return 1.0, float(rng.uniform(-14, 14)), 0.0, 1.0, 1.0
        return 1.0, 0.0, 0.0, 1.0, 1.0
    if animacion == "parpadeo":
        if x <= 0:
            return 0.0, 0.0, 0.0, 1.0, 1.0
        if x < 0.5:  # se enciende como un tubo de neón: titila y queda prendido
            cuadro = int(x * FPS)
            encendido = ((cuadro * 7 + zlib.crc32(str(palabra.x).encode())) % 5) not in (0, 3) or cuadro > 12
            return (0.95 if encendido else 0.15), 0.0, 0.0, 1.0, 1.0
        return 0.93 + 0.07 * math.sin(t * 9 + palabra.x), 0.0, 0.0, 1.0, 1.0
    a = ease(x / 0.35)
    return a, 0.0, (1 - a) * 45, 1.0, 1.0


def _dibujar_palabra(img: Image.Image, p: Palabra, alfa: float, dy: float, escala: float, visible: float,
                     dx: float = 0.0) -> None:
    if alfa <= 0.01 or visible <= 0.01:
        return
    sprite = p.sprite
    x, y = p.x + int(dx), p.y
    if visible < 0.999:
        sprite = sprite.crop((0, 0, max(1, int(sprite.width * visible)), sprite.height))
    if abs(escala - 1) > 0.01:
        w, h = max(1, int(sprite.width * escala)), max(1, int(sprite.height * escala))
        x, y = x + (p.sprite.width - w) // 2, y + (p.sprite.height - h) // 2
        sprite = sprite.resize((w, h), Image.BILINEAR)
    _pegar(img, _con_alfa(sprite, round(alfa, 2)), x, int(y + dy))


def _dibujar_escena(img: Image.Image, esc: Escena, t_local: float, final: bool, animar: bool = True) -> None:
    asp = esc.aspecto
    animacion = asp.estilo.animacion if (animar and asp) else "estatica"
    if esc.una_palabra:
        n = len(esc.palabras)
        util = max(0.3, esc.duracion - 0.15)
        i = min(n - 1, int(t_local / (util / n)))
        p = esc.palabras[i]
        if p.destacada and not esc.medio:  # golpe de color en las palabras clave
            img.paste(Image.new("RGBA", img.size, _hex(asp.acento)), (0, 0))
        dentro = t_local - i * (util / n)
        _dibujar_palabra(img, p, 1.0, 0.0, 1.0 + 0.18 * (1 - ease(dentro / 0.14)), 1.0)
        return
    salida = 1.0 if (final or not animar) else ease((esc.duracion - t_local) / 0.25)
    if esc.vitrina:
        _dibujar_vitrina(img, esc.vitrina, t_local, salida, animacion == "estatica")
    if esc.bloque:
        _dibujar_bloque(img, esc, t_local, animacion, salida)
        return
    if esc.tarjeta:
        sprite, x, y = esc.tarjeta
        a = min(ease(t_local / 0.3) if animar else 1.0, salida)
        _pegar(img, _con_alfa(sprite, round(a, 2)), x, y + int((1 - a) * 30))
    if esc.insignia:
        sprite, x, y = esc.insignia
        a = ease(t_local / 0.3) if animar else 1.0
        _pegar(img, _con_alfa(sprite, round(min(a, salida), 2)), x, y + int((1 - a) * 30))
    if esc.anillo:
        _dibujar_anillo(img, esc, t_local if animacion != "estatica" else 99, salida)
    for p in esc.palabras:
        if p.cifra and animacion != "estatica":
            p = _palabra_contando(esc, p, t_local)
        if animacion == "estatica":
            _dibujar_palabra(img, p, 1.0, 0.0, 1.0, 1.0)
            continue
        alfa, dx, dy, escala, visible = _aparicion(animacion, t_local, p)
        _dibujar_palabra(img, p, min(alfa, salida), dy - (1 - salida) * 40, escala, visible, dx)
    if esc.trazos:
        _dibujar_trazos(img, esc.trazos, t_local if animacion != "estatica" else 99, salida)
    if animacion == "teclear":
        _dibujar_cursor(img, esc, t_local, salida)


DURACION_CONTEO = 1.1


def _palabra_contando(esc: Escena, p: Palabra, t: float) -> Palabra:
    """Dato: mientras cuenta, la cifra se redibuja con el valor del momento, centrada donde va la final."""
    avance = ease((t - p.retraso) / DURACION_CONTEO)
    if avance >= 1:
        return p
    texto = _formatear_cifra(p.cifra, p.cifra["valor"] * avance)
    clave = (texto, p.tamano)
    if clave not in esc.cache_cifras:
        esc.cache_cifras[clave] = _sprite_palabra(texto, p.tamano, esc.aspecto, True)[0]
    sprite = esc.cache_cifras[clave]
    from dataclasses import replace
    return replace(p, sprite=sprite, x=p.x + (p.sprite.width - sprite.width) // 2)


def _dibujar_anillo(img: Image.Image, esc: Escena, t: float, salida: float) -> None:
    cx, cy, radio, p = esc.anillo
    asp = esc.aspecto
    avance = ease((t - p.retraso) / DURACION_CONTEO)
    alfa = min(1.0, max(0.0, (t - p.retraso + 0.3) / 0.3), salida)
    if alfa <= 0.01:
        return
    capa = Image.new("RGBA", (radio * 2 + 40, radio * 2 + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(capa)
    caja = (20, 20, 20 + radio * 2, 20 + radio * 2)
    grosor = max(14, radio // 6)
    d.ellipse(caja, outline=_hex(asp.claro, 40), width=grosor)
    fraccion = p.cifra["valor"] / 100 * avance
    if fraccion > 0.002:
        brillo = asp.acento if _lum(asp.acento) >= 70 else _mezclar(asp.acento, "#ffffff", 0.45)
        d.arc(caja, -90, -90 + 360 * fraccion, fill=_hex(brillo), width=grosor)
    valor = _formatear_cifra(p.cifra, p.cifra["valor"] * avance)
    d.text((20 + radio, 20 + radio), valor.strip(".,;:!?"), font=fuente(int(radio * 0.62), "condensada"),
           fill=_hex(asp.claro), anchor="mm")
    _pegar(img, _con_alfa(capa, round(alfa, 2)), cx - capa.width // 2, cy - capa.height // 2)


def _dibujar_trazos(img: Image.Image, trazos: list[tuple], t: float, salida: float) -> None:
    """Garabato: cada trazo aparece de a poco, como si lo dibujara un marcador."""
    capa = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(capa)
    for puntos, color, grosor, inicio, duracion in trazos:
        avance = ease((t - inicio) / duracion)
        if avance <= 0:
            continue
        n = max(2, int(round(len(puntos) * avance)))
        d.line(puntos[:n], fill=_hex(color, int(235 * salida)), width=grosor, joint="curve")
        for x, y in (puntos[0], puntos[n - 1]):  # puntas redondeadas
            d.ellipse((x - grosor / 2, y - grosor / 2, x + grosor / 2, y + grosor / 2), fill=_hex(color, int(235 * salida)))
    img.alpha_composite(capa)


def _dibujar_cursor(img: Image.Image, esc: Escena, t: float, salida: float) -> None:
    """Cursor de bloque: sigue a la letra que se está tipeando y titila al terminar."""
    escritas = [p for p in esc.palabras if t >= p.retraso]
    if not escritas or salida < 0.5:
        return
    p = escritas[-1]
    letras = min(p.letras, int((t - p.retraso) / PASO_TECLA) + 1)
    ancho_letra = (p.sprite.width - 2 * p.margen) / max(1, p.letras)
    terminado = p is esc.palabras[-1] and letras == p.letras
    if terminado and int(t * 2.2) % 2:
        return
    x = int(p.x + p.margen + ancho_letra * letras + 6)
    alto = int(p.sprite.height - 2 * p.margen)
    y = p.y + p.margen + int(alto * 0.12)
    ImageDraw.Draw(img).rectangle((x, y, x + int(ancho_letra * 0.55), y + int(alto * 0.8)),
                                  fill=_hex(esc.aspecto.acento, 230))


@lru_cache(maxsize=32)
def _sombra(ancho: int, alto: int, fuerza: int = 130) -> Image.Image:
    img = Image.new("RGBA", (ancho + 80, alto + 80), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((40, 40, 40 + ancho, 40 + alto), fill=(0, 0, 0, fuerza))
    return img.filter(ImageFilter.GaussianBlur(26))


def _texto_extruido(img: Image.Image, sprite: Image.Image, cx: float, cy: float, yaw: float, pitch: float,
                    z: float, asp: Aspecto, alfa: float, profundidad: float = 150) -> None:
    """Letras con volumen: la cara frontal en perspectiva y, detrás, capas de color más oscuro hacia el fondo."""
    frente = tresd.plano(sprite, cx, cy, yaw, pitch, z=z, luz=False)
    if not frente or alfa <= 0.01:
        return
    cara, x0, y0, _, _ = frente
    centros = tresd.proyectar(tresd.rotar(np.array([[0.0, 0.0, 0.0], [0.0, 0.0, profundidad]]), yaw, pitch)
                              + [0.0, 0.0, z], cx, cy)
    dx, dy = centros[1] - centros[0]
    mascara = cara.getchannel("A")
    lados = []
    for mezcla in (0.5, 0.22):
        lado = Image.new("RGBA", cara.size, _hex(_mezclar(asp.acento, "#000000", mezcla)))
        lado.putalpha(mascara)
        lados.append(_con_alfa(lado, alfa))
    capas = 14
    for k in range(capas, 0, -1):
        f = k / capas
        _pegar(img, lados[0] if f > 0.4 else lados[1], int(x0 + dx * f), int(y0 + dy * f))
    _pegar(img, _con_alfa(cara, alfa), x0, y0)


def _dibujar_3d(img: Image.Image, esc: Escena, t: float, salida: float, estatico: bool) -> None:
    asp = esc.aspecto
    anim = asp.estilo.animacion
    sprite, bx, by = esc.bloque
    cx, cy = bx + sprite.width / 2, by + sprite.height / 2
    if estatico:
        t, salida = 4.0, 1.0
    a = 1.0 if estatico else (t - 0.05) / 0.7
    vaiven = 0.0 if estatico else 1.0  # movimiento suave mientras el texto está quieto

    if anim == "extrusion":
        a = 1.0 if estatico else (t - 0.05) / 1.0
        e = ease(a)
        yaw = (1 - e) * -80 + vaiven * 20 * math.sin(0.9 * t) + (-20 if estatico else 0) + (1 - salida) * 70
        pitch = (1 - e) * 30 + (10 if estatico else 8 + 5 * math.sin(0.7 * t + 1))
        z = (1 - ease(a)) * 500
        _texto_extruido(img, sprite, cx, cy, yaw, pitch, z, asp, min(1.0, max(0.0, a) * 4, salida))
        return

    if anim == "volteo":
        a = 1.0 if estatico else (t - 0.05) / 0.9
        e = ease(a)
        yaw = (1 - e) * 88 + vaiven * 5 * math.sin(0.8 * t) + (10 if estatico else 0) - (1 - salida) * 88
        pitch = 4 if estatico else 4 * math.sin(0.6 * t)
        if abs(yaw) >= 89 or a <= 0:
            return
        ancho_sombra = int(sprite.width * max(0.15, math.cos(math.radians(yaw))))
        sombra = _sombra(ancho_sombra, 90)
        _pegar(img, sombra, int(cx - sombra.width / 2), int(by + sprite.height + 10))
        r = tresd.plano(sprite, cx, cy, yaw, pitch, z=(1 - ease(a)) * 300)
        if r:
            _pegar(img, r[0], r[1], r[2])
        return

    if anim == "cubo":
        lado = sprite.width
        entrada = 1.0 if estatico else ease(min(1.0, max(0.0, (t - 0.05) / 0.75)))
        yaw = 90 * (1 - entrada) + vaiven * 7 * math.sin(0.8 * t) + (-24 if estatico else 0)
        pitch = -9
        z = 260
        anterior = esc.anterior or Image.new("RGBA", sprite.size, _hex(asp.acento))
        lateral = Image.new("RGBA", sprite.size, _hex(_mezclar(asp.acento, "#000000", 0.15)))
        sombra = _sombra(int(lado * 1.05), 120, 150)
        _pegar(img, sombra, int(cx - sombra.width / 2), int(cy + lado * 0.42))
        caras = []
        for textura, angulo in ((sprite, yaw), (anterior, yaw - 90), (lateral, yaw + 90)):
            r = tresd.plano(textura, cx, cy, angulo, pitch, z=z, pivote=lado / 2)
            if r and r[4]:
                caras.append(r)
        mitad = lado / 2
        techo = np.array([[-mitad, -mitad, -mitad], [mitad, -mitad, -mitad], [mitad, -mitad, mitad], [-mitad, -mitad, mitad]])
        tapa = tresd.poligono(techo, cx, cy, yaw, pitch, desplazamiento=(0, 0, mitad + z))
        d = ImageDraw.Draw(img, "RGBA")
        if tapa and tapa[2] < 0:
            d.polygon(tapa[0], fill=_hex(_mezclar(asp.acento, "#ffffff", 0.25)))
        for cara, x, y, _, _ in sorted(caras, key=lambda c: -c[3]):
            _pegar(img, cara, x, y)
        return

    if anim == "acercar":
        e = ease(a)
        z = (1 - e) * 2600 - (1 - salida) * 700
        pitch = (1 - e) * 35 + vaiven * 4 * math.sin(0.7 * t)
        r = tresd.plano(sprite, cx, cy, 0, pitch, z=z, luz=False)
        if r:
            alfa = min(1.0, max(0.0, a) * 2.5, salida)
            _pegar(img, _con_alfa(r[0], alfa), r[1], r[2])
        return

    # podio: cartel con volumen (proyección oblicua) que sube desde abajo y flota
    e = ease_rebote(a)
    x = bx
    y = int(by + (1 - e) * img.height * 0.55 + vaiven * 8 * math.sin(1.3 * t) + (1 - salida) * 60)
    alfa = min(1.0, max(0.0, a) * 3, salida)
    if alfa <= 0.01:
        return
    w, h, prof = sprite.width, sprite.height, 46
    sombra = _sombra(int(w * 0.9), 70, 90)
    _pegar(img, _con_alfa(sombra, alfa), int(x + w / 2 - sombra.width / 2 + prof), int(by + h + 40))
    d = ImageDraw.Draw(img, "RGBA")
    a8 = int(255 * alfa)
    d.polygon([(x + w, y), (x + w + prof, y - prof), (x + w + prof, y + h - prof), (x + w, y + h)],
              fill=_hex(_mezclar(asp.acento, "#000000", 0.3), a8))
    d.polygon([(x, y), (x + prof, y - prof), (x + w + prof, y - prof), (x + w, y)],
              fill=_hex(_mezclar(asp.acento, "#ffffff", 0.2), a8))
    _pegar(img, _con_alfa(sprite, alfa), x, y)


def _dibujar_bloque(img: Image.Image, esc: Escena, t: float, animacion: str, salida: float) -> None:
    sprite, x, y = esc.bloque
    if esc.aspecto and esc.aspecto.estilo.animacion in ANIMACIONES_3D:
        _dibujar_3d(img, esc, t, salida, animacion == "estatica")
        return
    if animacion == "estatica":
        _pegar(img, sprite, x, y)
        return
    if animacion == "chat":
        if t < 0.65 and esc.indicador:  # «escribiendo…»
            cuadro, ix, iy = esc.indicador[int(t / 0.15) % len(esc.indicador)]
            _pegar(img, cuadro, ix, iy)
            return
        a = (t - 0.65) / 0.3
        escala = 0.85 + 0.15 * ease_rebote(a)
        alfa = min(1.0, a * 3, salida)
    else:  # caer: la tarjeta baja desde arriba, pega contra la mesa y da dos rebotes chicos
        a = (t - 0.1) / 0.8
        escala, alfa = 1.0, min(1.0 if a > 0 else 0.0, salida)
        y = int(y - (1 - ease_bote(a)) * (y + sprite.height)) if a < 1 else y
    if alfa <= 0.01:
        return
    if abs(escala - 1) > 0.01:
        w, h = max(1, int(sprite.width * escala)), max(1, int(sprite.height * escala))
        x, y = x + (sprite.width - w) // 2, y + (sprite.height - h)  # crece desde abajo, como un mensaje
        sprite = sprite.resize((w, h), Image.BILINEAR)
    _pegar(img, _con_alfa(sprite, round(alfa, 2)), x, int(y + (1 - salida) * 40))


# ------------------------------------------------------------------ vitrina de producto

ANIMACIONES_PALABRA = {"subir", "pop", "parpadeo", "trazo", "maquina", "deslizar", "teclear", "fundido", "glitch"}


def _pastilla(texto: str, tamano: int, fondo: str, tinta: str, familia: str = "sans", radio: float = 0.5,
              borde: str | None = None) -> Image.Image:
    f = fuente(tamano, familia)
    x0, y0, x1, y1 = f.getbbox(texto)
    px, py = int(tamano * 0.55), int(tamano * 0.32)
    img = Image.new("RGBA", (x1 - x0 + 2 * px, y1 - y0 + 2 * py), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, img.width - 1, img.height - 1), radius=int(img.height * radio),
                        fill=_hex(fondo) if fondo else None, outline=_hex(borde) if borde else None,
                        width=3 if borde else 0)
    d.text((px - x0, py - y0), texto, font=f, fill=_hex(tinta))
    return img


def _preparar_vitrina(producto: dict, recorte: Path, asp: Aspecto, ancho: int, alto: int) -> dict:
    """Arma los elementos de la vitrina: recorte escalado, precio, talles y etiqueta."""
    from . import productos as cat
    vertical = alto > ancho * 1.5
    caja_w, caja_h = int(ancho * 0.8), int(alto * (0.31 if vertical else 0.33))
    centro_y = int(alto * (0.29 if vertical else 0.31))
    img = Image.open(recorte).convert("RGBA")
    escala = min(caja_w / img.width, caja_h / img.height)
    img = img.resize((max(1, int(img.width * escala)), max(1, int(img.height * escala))), Image.LANCZOS)
    tinta = asp.tinta
    piezas: dict = {"recorte": img, "centro": (ancho // 2, centro_y), "base_y": centro_y + img.height // 2}
    y = piezas["base_y"] + int(alto * 0.05)
    precio = cat.precio_texto(producto.get("precio"), producto.get("moneda", "$"))
    if precio:
        # si el fondo ya es del color de acento (pop), el precio va en el oscuro de la marca para que resalte
        color_precio = asp.oscuro if abs(_lum(asp.acento) - _lum(asp.fondo1)) < 40 else asp.acento
        fila = [_pastilla(precio, int(64 * ancho / 1080), color_precio, _legible_sobre(color_precio, asp), radio=0.35)]
        anterior = cat.precio_texto(producto.get("precio_anterior"), producto.get("moneda", "$"))
        if anterior and producto.get("precio_anterior", 0) > producto.get("precio", 0):
            viejo = _sprite_texto(anterior, int(38 * ancho / 1080), _hex(tinta, 190))
            d = ImageDraw.Draw(viejo)
            d.line((2, viejo.height * 0.55, viejo.width - 2, viejo.height * 0.45), fill=_hex(tinta, 230), width=4)
            fila.insert(0, viejo)
            fila.append(_pastilla(f"-{cat.descuento(producto)}%", int(34 * ancho / 1080), tinta,
                                  _legible_sobre(tinta, asp), radio=0.5))
        piezas["precio"] = (fila, y)
        y += max(f.height for f in fila) + int(alto * 0.018)
    talles = producto.get("talles") or []
    if talles:
        if len(talles) > 9:
            fichas = [_pastilla(f"Talles {talles[0]} al {talles[-1]}", int(30 * ancho / 1080), "", tinta,
                                borde=tinta)]
        else:
            fichas = [_pastilla(t, int(30 * ancho / 1080), "", tinta, borde=tinta, radio=0.3) for t in talles]
        piezas["talles"] = (fichas, y)
        y += fichas[0].height + int(alto * 0.02)
    etiqueta = cat.texto_etiqueta(producto)
    if etiqueta:
        insignia = _pastilla(etiqueta, int(34 * ancho / 1080), _mezclar(asp.acento, "#000000", 0.35), "#ffffff",
                             radio=0.25).rotate(8, expand=True, resample=Image.BICUBIC)
        piezas["etiqueta"] = (insignia, ancho // 2 - img.width // 2 - 10, centro_y - img.height // 2 - 20)
    piezas["texto_y"] = (y + int(alto * 0.13)) / alto  # el texto de la escena va debajo de todo
    return piezas


def _fila(img: Image.Image, sprites: list[Image.Image], y: int, alfa: float, dy: float = 0.0) -> None:
    hueco = 18
    total = sum(s.width for s in sprites) + hueco * (len(sprites) - 1)
    x = (img.width - total) // 2
    alto_fila = max(s.height for s in sprites)
    for s in sprites:
        _pegar(img, _con_alfa(s, alfa), x, int(y + (alto_fila - s.height) / 2 + dy))
        x += s.width + hueco


def _dibujar_vitrina(img: Image.Image, v: dict, t: float, salida: float, estatico: bool) -> None:
    recorte = v["recorte"]
    cx, cy = v["centro"]
    if estatico:
        t, salida = 5.0, 1.0
    entrada = ease_rebote((t - 0.05) / 0.6)
    flota = 0.0 if estatico else 10 * math.sin(1.2 * t)
    alfa = min(1.0, max(0.0, (t - 0.05) / 0.15), salida)
    sombra = _sombra(int(recorte.width * 0.85), 60, 150)
    _pegar(img, _con_alfa(sombra, alfa * (0.8 - flota / 60)), int(cx - sombra.width / 2), int(v["base_y"] - 30))
    yaw = 0.0 if estatico else 16 * math.sin(0.7 * t)
    r = tresd.plano(recorte, cx, cy + (1 - entrada) * 160 + flota, yaw, 0, z=(1 - entrada) * 400, luz=False)
    if r:
        cara, x, y = r[0], r[1], r[2]
        reflejo = cara.transpose(Image.FLIP_TOP_BOTTOM)
        arr = np.array(reflejo)
        degrade = np.linspace(0.28, 0.0, arr.shape[0], dtype=np.float32)[:, None]
        arr[..., 3] = (arr[..., 3] * degrade).astype(np.uint8)
        _pegar(img, _con_alfa(Image.fromarray(arr), alfa), x, int(v["base_y"] + (v["base_y"] - (y + cara.height)) + 6))
        _pegar(img, _con_alfa(cara, alfa), x, y)
    if "etiqueta" in v:
        sprite, x, y = v["etiqueta"]
        a = ease_rebote((t - 0.35) / 0.4)
        if a > 0:
            w, h = max(1, int(sprite.width * a)), max(1, int(sprite.height * a))
            _pegar(img, _con_alfa(sprite.resize((w, h), Image.BILINEAR), min(1.0, salida)), x + (sprite.width - w) // 2,
                   y + (sprite.height - h) // 2)
    if "precio" in v:
        fila, y = v["precio"]
        a = ease((t - 0.5) / 0.35)
        _fila(img, fila, y, min(a, salida), (1 - a) * 30)
    if "talles" in v:
        fichas, y = v["talles"]
        a = ease((t - 0.7) / 0.35)
        _fila(img, fichas, y, min(a, salida), (1 - a) * 30)


# ------------------------------------------------------------------ API pública

def _duracion_lectura(texto: str) -> float:
    return min(6.0, max(2.2, 1.0 + 0.38 * len(texto.split())))


def _resolver_medio(nombre: str | None, biblioteca: Path | None) -> Path | None:
    if not nombre or not biblioteca or "/" in nombre or "\\" in nombre or ".." in nombre:
        return None
    ruta = biblioteca / nombre
    return ruta if ruta.is_file() else None


def _aspecto_vitrina(asp: Aspecto, y_texto: float) -> Aspecto:
    """En la vitrina el producto es el protagonista: el texto va más chico, centrado y debajo,
    y con una animación por palabra (los estilos de bloque animan el texto por palabras acá)."""
    from dataclasses import replace
    est = asp.estilo
    animacion = est.animacion if est.animacion in ANIMACIONES_PALABRA else "pop"
    estilo = replace(est, y_texto=min(0.74, y_texto), escala=est.escala * 0.62, centrado=True, marco="",
                     animacion=animacion, insignia="ninguna")
    return replace(asp, estilo=estilo, texto=asp.tinta if est.marco else asp.texto)


def _anillo(palabras: list[Palabra], insignia: tuple | None, ancho: int) -> tuple | None:
    """Dato: el primer porcentaje de la escena (hasta 100 %) llena un anillo arriba del texto."""
    if insignia or not palabras:
        return None
    for p in palabras:
        c = p.cifra
        if c and c["resto"].startswith("%") and 0 < c["valor"] <= 100:
            radio = int(170 * ancho / 1080)
            arriba = min(q.y + q.margen for q in palabras)
            cy = arriba - radio - 70
            return (ancho // 2, cy, radio, p) if cy - radio > 80 else None
    return None


def _garabatos(palabras: list[Palabra], tipo: str, asp: Aspecto, ancho: int) -> list[tuple]:
    """Garabato: trazos a mano (círculos, subrayados, flecha) alrededor de las palabras clave. Cada trazo es una
    lista de puntos que se dibuja de a poco, después de que aparece su palabra."""
    if not palabras:
        return []
    color = asp.acento if _lum(asp.acento) < 200 else _mezclar(asp.acento, asp.oscuro, 0.45)
    elegidas = [p for p in palabras if p.destacada] or [max(palabras, key=lambda p: p.sprite.width)]
    trazos = []
    for k, p in enumerate(elegidas[:3]):
        rng = np.random.default_rng(p.x * 7 + p.y)
        x0, x1 = p.x + p.margen, p.x + p.sprite.width - p.margen
        y0, y1 = p.y + p.margen, p.y + p.sprite.height - p.margen
        grosor = max(6, int((y1 - y0) * 0.07))
        inicio = p.retraso + 0.4
        if k % 2 == 0:  # círculo a mano: un poco más de una vuelta, irregular
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2 + (y1 - y0) * 0.05
            rx, ry = (x1 - x0) / 2 + (y1 - y0) * 0.12, (y1 - y0) * 0.56
            arranque = math.radians(rng.uniform(150, 210))
            fase = rng.uniform(0, 6)
            puntos = []
            for i in range(120):  # vuelta y pico, apenas ovalada y con la punta que no cierra justo
                u = i / 119
                a = arranque + u * math.radians(390)
                r = 1 + 0.035 * math.sin(2 * a + fase) + 0.08 * u
                puntos.append((cx + rx * r * math.cos(a), cy + ry * r * math.sin(a) - 6 * u))
            trazos.append((puntos, color, grosor, inicio, 0.5))
        else:  # subrayado ondulado
            y = y1 + (y1 - y0) * 0.02
            puntos = [(x0 - 10 + (x1 - x0 + 20) * i / 40, y + 7 * math.sin(i * 0.55) + i * 0.15) for i in range(41)]
            trazos.append((puntos, color, grosor, inicio, 0.4))
    if tipo == "gancho":  # flecha curva que baja desde arriba a la derecha y señala el texto
        p = palabras[0]
        destino_x, destino_y = p.x + p.sprite.width / 2, p.y + p.margen - 14
        origen = (min(ancho - MARGEN, destino_x + 330), destino_y - 250)
        control = (origen[0] - 10, destino_y - 30)
        curva = [((1 - u) ** 2 * origen[0] + 2 * (1 - u) * u * control[0] + u ** 2 * destino_x,
                  (1 - u) ** 2 * origen[1] + 2 * (1 - u) * u * control[1] + u ** 2 * destino_y)
                 for u in (i / 30 for i in range(31))]
        if origen[1] > 60:
            grosor = max(6, int(ancho / 1080 * 8))
            inicio = palabras[-1].retraso + 0.5
            trazos.append((curva, color, grosor, inicio, 0.45))
            dx, dy = curva[-1][0] - curva[-4][0], curva[-1][1] - curva[-4][1]
            angulo = math.atan2(dy, dx)
            for lado in (2.6, -2.6):
                punta = (destino_x + 46 * math.cos(angulo + lado), destino_y + 46 * math.sin(angulo + lado))
                trazos.append(([(destino_x, destino_y), punta], color, grosor, inicio + 0.45, 0.15))
    return trazos


def _preparar(escenas: list[dict], formato: str, ancho: int, alto: int, paleta: dict, estilo: str,
              biblioteca: Path | None, estatico: bool = False, catalogo: dict | None = None) -> list[Escena]:
    salida, numero = [], 0
    for e in escenas:
        num = None
        if formato in FORMATOS_NUMERADOS and e.get("tipo") == "desarrollo":
            numero += 1
            num = numero
        producto = (catalogo or {}).get(e.get("producto") or "")
        if producto:
            asp = aspecto(estilo, paleta)
            vitrina = _preparar_vitrina(producto["producto"], producto["recorte"], asp, ancho, alto)
            asp = _aspecto_vitrina(asp, vitrina["texto_y"])
            palabras, _, _, _ = _maquetar(e["texto_pantalla"], e.get("destacado") or [], e.get("tipo", "desarrollo"),
                                          ancho, alto, asp, None, True)
            for pal in palabras:
                pal.retraso += 0.85  # primero aparece el producto, después el texto
            escena = Escena(palabras, None, e.get("tipo", "desarrollo"), None, asp)
            escena.vitrina = vitrina
            salida.append(escena)
            continue
        medio = _resolver_medio(e.get("medio"), biblioteca)
        asp = aspecto(estilo, paleta, con_medio=medio is not None)
        volanta = KICKERS.get(formato) if e.get("tipo") == "gancho" else None
        palabras, insignia, tarjeta, una = _maquetar(e["texto_pantalla"], e.get("destacado") or [],
                                                     e.get("tipo", "desarrollo"), ancho, alto, asp, num, estatico,
                                                     volanta)
        escena = Escena(palabras, insignia, e.get("tipo", "desarrollo"), medio, asp, tarjeta, una)
        escena.texto = e.get("texto_pantalla", "")
        if asp.estilo.contar and not una:
            escena.anillo = _anillo(palabras, insignia, ancho)
        if asp.estilo.garabatos and not una:
            escena.trazos = _garabatos(palabras, escena.tipo, asp, ancho)
        if asp.estilo.animacion in ANIMACIONES_BLOQUE and (tarjeta or palabras) and not una:
            giro = -2.5 if asp.estilo.marco == "polaroid" else 0.0
            escena.bloque = (_componer_bloque(palabras, tarjeta, insignia, giro) if tarjeta
                             else _componer_libre(palabras, insignia))
            escena.palabras, escena.tarjeta, escena.insignia = [], None, None
            if salida and salida[-1].bloque:
                escena.anterior = salida[-1].bloque[0]
            if asp.estilo.animacion == "chat":
                forma, bx, by = escena.bloque
                escena.indicador = _indicador_escribiendo(bx + 30, by + forma.height - 150)
        salida.append(escena)
    return salida


def renderizar_video(guion: dict, paleta: dict, usuario: str, destino: Path, voz: str = "es-AR-ElenaNeural",
                     semilla: int = 0, estilo: str = "oscuro", biblioteca: Path | None = None,
                     subtitulos: bool = True, catalogo: dict | None = None, musica: str = "") -> Path:
    ancho, alto = 1080, 1920
    estilo = estilo if estilo in DEFINICIONES else "oscuro"
    escenas = _preparar(guion["escenas"], guion.get("formato", ""), ancho, alto, paleta, estilo, biblioteca,
                        catalogo=catalogo)
    asp_base = aspecto(estilo, paleta)
    lienzo = Lienzo(ancho, alto, asp_base, usuario)

    with tempfile.TemporaryDirectory() as tmp:
        voces, t = [], 0.0
        for i, (e, datos) in enumerate(zip(escenas, guion["escenas"])):
            narracion = audio.narrar(datos.get("narracion", ""), Path(tmp) / f"voz{i}.wav", voz)
            animacion = e.aspecto.estilo.animacion if e.aspecto else ""
            if e.vitrina:
                minimo = 3.4  # que se lea el producto, el precio y el texto
            elif e.una_palabra:
                minimo = 0.32 * len(e.palabras) + 0.5  # cada palabra tiene que llegar a leerse
            elif animacion == "teclear":
                minimo = 0.25 + PASO_TECLA * len(datos["texto_pantalla"]) + 1.0
            elif animacion in ANIMACIONES_BLOQUE:
                minimo = 1.0 + 0.1 * len(datos["texto_pantalla"].split()) + 0.9
            else:
                minimo = 0.35 + len(e.palabras) * 0.08 + 0.7
            dur = max(minimo, (len(narracion.senal) / audio.TASA + 0.45) if narracion is not None
                      else _duracion_lectura(datos["texto_pantalla"]))
            if narracion is not None:
                voces.append((t + 0.15, narracion.senal))
                if subtitulos and narracion.palabras:
                    e.subtitulos = _agrupar_subtitulos(narracion.palabras, t + 0.15)
            e.inicio, e.duracion = t, dur
            t += dur
        total = t + 0.8  # respiro final
        wav = Path(tmp) / "audio.wav"
        from . import musica as motor_musica
        genero = musica if (musica in motor_musica.GENEROS or musica == "ninguna") else \
            motor_musica.elegir(estilo, guion.get("etapa", ""), semilla)
        audio.escribir_wav(wav, audio.mezclar(voces, total, semilla, genero))
        if DEFINICIONES[estilo].motor == "hyperframes" and _renderizar_hyperframes(
                guion, escenas, paleta, usuario, total, wav, catalogo, destino):
            return destino

        fondos = {e.medio: FondoMedio(e.medio, ancho, alto) for e in escenas if e.medio}
        destino.parent.mkdir(parents=True, exist_ok=True)
        comando = [
            audio.ffmpeg(), "-y", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{ancho}x{alto}", "-r", str(FPS), "-i", "-",
            "-i", str(wav),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(destino),
        ]
        proceso = subprocess.Popen(comando, stdin=subprocess.PIPE)
        assert proceso.stdin is not None
        try:
            anterior = -1
            previo: Image.Image | None = None  # último cuadro de la escena anterior (para la cortina)
            for n in range(int(total * FPS)):
                tg = n / FPS
                idx = next((i for i, e in enumerate(escenas) if e.inicio <= tg < e.inicio + e.duracion),
                           len(escenas) - 1)
                esc = escenas[idx]
                if idx != anterior and esc.medio and fondos[esc.medio].es_clip:
                    fondos[esc.medio].cerrar()  # cada escena arranca su clip desde el principio
                anterior = idx
                medio = fondos.get(esc.medio) if esc.medio else None
                t_local = tg - esc.inicio
                img = lienzo.base(tg, medio, min(1.0, t_local / max(esc.duracion, 0.1)))
                _dibujar_escena(img, esc, t_local, final=idx == len(escenas) - 1)
                if (n + 1) / FPS >= esc.inicio + esc.duracion:
                    previo_nuevo = img.copy()
                else:
                    previo_nuevo = None
                if asp_base.estilo.transicion == "cortina" and idx > 0 and previo is not None:
                    _cortina(img, previo, t_local, escenas[idx - 1].texto, esc.texto)
                if previo_nuevo is not None:
                    previo = previo_nuevo
                sub = next((s for s in esc.subtitulos if s.inicio <= tg < s.fin), None)
                if sub:
                    _dibujar_subtitulo(img, sub, tg, esc.aspecto or asp_base)
                ImageDraw.Draw(img).rectangle((0, 0, int(ancho * min(1, tg / total)), 10), fill=_hex(asp_base.barra))
                proceso.stdin.write(img.tobytes())
        finally:
            proceso.stdin.close()
            for f in fondos.values():
                f.cerrar()
        if proceso.wait() != 0:
            raise RuntimeError("ffmpeg no pudo generar el video")
    _guardar_portada(escenas[0], lienzo, destino, ancho, alto)
    return destino


def _renderizar_hyperframes(guion: dict, escenas: list[Escena], paleta: dict, usuario: str, total: float, wav: Path,
                            catalogo: dict | None, destino: Path) -> bool:
    """Estilo Cine: le pasa a HyperFrames los mismos tiempos, audio y subtítulos. Devuelve False si no se pudo
    (sin Node o error de render): entonces el video sale con el motor propio."""
    from . import hiperframes
    from . import productos as cat
    if not hiperframes.disponible():
        print("  ! HyperFrames no está disponible (falta Node.js): el estilo Cine sale con el motor propio.")
        return False
    formato = guion.get("formato", "")
    medios: dict[str, Path] = {}
    datos, numero = [], 0
    for e, g in zip(escenas, guion["escenas"]):
        num = None
        if formato in FORMATOS_NUMERADOS and g.get("tipo") == "desarrollo":
            numero += 1
            num = numero
        d = {"inicio": e.inicio, "duracion": e.duracion, "tipo": g.get("tipo", "desarrollo"),
             "texto": _limpiar(g.get("texto_pantalla", "")) or "…", "destacado": g.get("destacado") or [],
             "numero": num, "subtitulos": [(s.inicio, s.fin, [(a, b, _limpiar(t)) for a, b, t in s.palabras])
                                           for s in e.subtitulos]}
        if e.medio:
            nombre = f"m{len(medios)}{e.medio.suffix.lower()}"
            medios[nombre] = e.medio
            d["medio"], d["es_clip"] = nombre, e.medio.suffix.lower() == ".mp4"
        item = (catalogo or {}).get(g.get("producto") or "") if e.vitrina else None
        if item:
            prod = item["producto"]
            nombre = f"p{len(medios)}{Path(item['recorte']).suffix.lower()}"
            medios[nombre] = Path(item["recorte"])
            anterior = ""
            if prod.get("precio_anterior", 0) and prod.get("precio_anterior", 0) > prod.get("precio", 0):
                anterior = cat.precio_texto(prod.get("precio_anterior"), prod.get("moneda", "$"))
            d["producto"] = {"imagen": nombre, "precio": cat.precio_texto(prod.get("precio"), prod.get("moneda", "$")),
                             "anterior": anterior}
        datos.append(d)
    pagina = hiperframes.componer(datos, paleta, _limpiar(usuario), total, KICKERS.get(formato))
    try:
        # en Windows, Chrome a veces tarda en soltar archivos: que eso no cuente como falla del render
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as carpeta:
            hiperframes.renderizar(Path(carpeta), pagina, wav, medios, destino)
    except Exception as error:  # noqa: BLE001 - cualquier falla de Node/Chrome: sigue el motor propio
        import sys
        aviso = f"  ! {error}; el estilo Cine sale con el motor propio."
        print(aviso.encode(sys.stdout.encoding or "utf-8", "replace").decode(sys.stdout.encoding or "utf-8"))
        return False
    primera = escenas[0]
    momento = primera.inicio + max(0.5, min(primera.duracion * 0.8, primera.duracion - 0.2))
    subprocess.run([audio.ffmpeg(), "-y", "-loglevel", "error", "-ss", f"{momento:.2f}", "-i", str(destino),
                    "-frames:v", "1", "-q:v", "2", str(destino.with_name("portada.jpg"))], check=False)
    destino.with_name("portada.json").write_text(json.dumps({"ms": int(momento * 1000)}), encoding="utf-8")
    return True


def _es_comparacion(antes: str, despues: str) -> bool:
    a, b = _normal(antes.split()[0]) if antes.split() else "", _normal(despues.split()[0]) if despues.split() else ""
    return a == "antes" and b in ("después", "despues", "ahora")


def _cortina(img: Image.Image, previo: Image.Image, t: float, texto_antes: str, texto_despues: str) -> None:
    """Antes y después: una cortina con manija barre la pantalla y revela la escena nueva. Si una escena empieza
    con «Antes» y la siguiente con «Después» (o «Ahora»), la cortina se frena en el medio para comparar."""
    ancho, alto = img.size
    comparar = _es_comparacion(texto_antes, texto_despues)
    if comparar:
        if t < 0.6:
            pos = 0.5 * ease(t / 0.6)
        elif t < 1.8:
            pos = 0.5
        else:
            pos = 0.5 + 0.5 * ease((t - 1.8) / 0.6)
    else:
        pos = ease(t / 0.7)
    if pos >= 0.999:
        return
    x = int(ancho * pos)
    img.paste(previo.crop((x, 0, ancho, alto)), (x, 0))
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle((x - 3, 0, x + 3, alto), fill=(255, 255, 255, 240))
    cy, r = alto // 2, 52
    d.ellipse((x - r, cy - r, x + r, cy + r), fill=(255, 255, 255, 250))
    for signo in (-1, 1):  # flechitas de la manija
        d.polygon([(x + signo * 14, cy - 16), (x + signo * 34, cy), (x + signo * 14, cy + 16)], fill=(40, 40, 40, 255))
    if comparar:
        for etiqueta, lado in (("ANTES", 1), ("DESPUÉS", -1)):
            sprite = _pastilla(etiqueta, 40, "#ffffff", "#202020")
            ex = x + 30 if lado == 1 else x - 30 - sprite.width
            if (lado == 1 and ex + sprite.width < ancho) or (lado == -1 and ex > 0):
                _pegar(img, sprite, ex, int(alto * 0.12))


def _guardar_portada(esc: Escena, lienzo: "Lienzo", destino: Path, ancho: int, alto: int) -> None:
    """Portada del reel: el gancho ya completo (el primer cuadro del video está vacío porque el texto todavía no
    apareció). Se guarda portada.jpg para Instagram (cover_url) y en portada.json el momento del video en que el
    gancho ya se lee entero, para TikTok (video_cover_timestamp_ms)."""
    medio = FondoMedio(esc.medio, ancho, alto) if esc.medio else None
    try:
        img = lienzo.base(esc.inicio + esc.duracion * 0.8, medio, 0.8)
        _dibujar_escena(img, esc, 99, final=True, animar=False)
        img.convert("RGB").save(destino.with_name("portada.jpg"), quality=92)
    finally:
        if medio:
            medio.cerrar()
    momento = esc.inicio + max(0.5, min(esc.duracion * 0.8, esc.duracion - 0.2))
    destino.with_name("portada.json").write_text(json.dumps({"ms": int(momento * 1000)}), encoding="utf-8")


def _parrafo(texto: str, tamano: int, ancho_max: int, color: tuple, familia: str = "sans") -> Image.Image:
    """Texto corrido en varias líneas que entran en ancho_max."""
    f = fuente(tamano, familia)
    lineas, actual = [], ""
    for palabra in texto.split():
        prueba = f"{actual} {palabra}".strip()
        if actual and f.getlength(prueba) > ancho_max:
            lineas.append(actual)
            actual = palabra
        else:
            actual = prueba
    if actual:
        lineas.append(actual)
    interlineado = int(tamano * 1.32)
    img = Image.new("RGBA", (ancho_max + 8, interlineado * len(lineas) + 8), (0, 0, 0, 0))
    dibujo = ImageDraw.Draw(img)
    for i, linea in enumerate(lineas):
        dibujo.text((4, 4 + i * interlineado), linea, font=f, fill=color)
    return img


def _cuerpo_carrusel(img: Image.Image, esc: Escena, texto: str, asp: Aspecto) -> None:
    """En el carrusel no hay voz: la explicación (la narración del guion) va como texto debajo del título."""
    texto = _limpiar(texto)
    if not texto or esc.una_palabra or esc.vitrina:
        return
    ancho, alto = img.size
    bordes = [p.y + p.sprite.height for p in esc.palabras]
    for compuesto in (esc.bloque, esc.tarjeta):
        if compuesto:  # se mide lo que se ve (sin la sombra difusa ni el margen del giro)
            sprite, _, y = compuesto
            caja = sprite.getchannel("A").point(lambda v: 255 if v > 160 else 0).getbbox()
            bordes.append(y + (caja[3] if caja else sprite.height))
    arriba = (max(bordes) if bordes else alto // 3) + 56
    limite = alto - 170  # deja libre la firma (@usuario)
    claro_el_panel = not esc.medio and _lum(asp.fondo1) > 150
    color = _hex(asp.oscuro if claro_el_panel else asp.claro, 235)
    for tamano in (46, 42, 38, 34):
        cuerpo = _parrafo(texto, tamano, ancho - 2 * MARGEN, color, "cuerpo")
        if arriba + cuerpo.height <= limite:
            break
    else:
        return  # no entra sin tapar el título: mejor sin cuerpo que encimado
    # Panel detrás del texto: oscuro sobre fotos; del color del fondo sobre tramas, grillas o cubos (en fondos lisos
    # casi no se nota). Así se lee en todos los estilos.
    relleno = (0, 0, 0, 150) if esc.medio else _hex(asp.fondo1, 225)
    franja = Image.new("RGBA", (cuerpo.width + 48, cuerpo.height + 36), (0, 0, 0, 0))
    ImageDraw.Draw(franja).rounded_rectangle((0, 0, franja.width - 1, franja.height - 1), 24, fill=relleno)
    _pegar(img, franja, MARGEN - 24, arriba - 18)
    _pegar(img, cuerpo, MARGEN - 4, arriba)


def renderizar_carrusel(guion: dict, paleta: dict, usuario: str, carpeta: Path, estilo: str = "oscuro",
                        biblioteca: Path | None = None, catalogo: dict | None = None) -> list[Path]:
    ancho, alto = 1080, 1350
    estilo = estilo if estilo in DEFINICIONES else "oscuro"
    escenas = _preparar(guion["escenas"], guion.get("formato", ""), ancho, alto, paleta, estilo, biblioteca,
                        estatico=True, catalogo=catalogo)
    asp_base = aspecto(estilo, paleta)
    lienzo = Lienzo(ancho, alto, asp_base, usuario)
    carpeta.mkdir(parents=True, exist_ok=True)
    for viejo in carpeta.glob("[0-9][0-9].png"):
        viejo.unlink()  # al regenerar, que no queden diapositivas de más
    rutas = []
    for i, esc in enumerate(escenas):
        medio = FondoMedio(esc.medio, ancho, alto) if esc.medio else None
        img = lienzo.base(i * 1.7, medio, 0.5)
        if medio:
            medio.cerrar()
        _dibujar_escena(img, esc, 99, final=True, animar=False)
        if len(escenas) == len(guion["escenas"]) and guion["escenas"][i].get("tipo") != "gancho":
            _cuerpo_carrusel(img, esc, guion["escenas"][i].get("narracion", ""), esc.aspecto or asp_base)
        tinta = (esc.aspecto or asp_base).tinta if not esc.medio else asp_base.claro
        contador = _sprite_texto(f"{i + 1}/{len(escenas)}", 34, _hex(tinta, 170))
        _pegar(img, contador, ancho - MARGEN - contador.width, 60)
        ruta = carpeta / f"{i + 1:02d}.png"
        img.convert("RGB").save(ruta, optimize=True)
        rutas.append(ruta)
    return rutas
