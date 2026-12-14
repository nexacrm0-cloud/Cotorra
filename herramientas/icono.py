"""Dibuja el ícono de Cotorra (1024×1024) que piden TikTok, Meta y Google para las apps.

    .venv/Scripts/python.exe herramientas/icono.py

Genera cotorra/web/static/icono-1024.png (y un favicon de 64 px). Se dibuja a 4x y se reduce para que los bordes
queden suaves.
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "cotorra" / "web" / "static"
S = 4096  # lienzo de trabajo
VERDE_CLARO = (46, 184, 104)
VERDE = (31, 157, 85)
VERDE_OSC = (15, 81, 50)
CABEZA = (108, 214, 150)
AMARILLO = (245, 197, 24)
AMARILLO_OSC = (214, 158, 10)
BLANCO = (255, 255, 255)
CREMA = (246, 245, 239)


def bezier(puntos: list[tuple[float, float]], pasos: int = 60) -> list[tuple[float, float]]:
    """Curva de Bézier de cualquier grado (De Casteljau)."""
    salida = []
    for i in range(pasos + 1):
        t = i / pasos
        p = list(puntos)
        while len(p) > 1:
            p = [((1 - t) * a[0] + t * b[0], (1 - t) * a[1] + t * b[1]) for a, b in zip(p, p[1:])]
        salida.append(p[0])
    return salida


def fondo() -> Image.Image:
    """Degradé diagonal verde, de claro (arriba a la izquierda) a oscuro."""
    chico = Image.new("RGB", (256, 256))
    px = chico.load()
    for y in range(256):
        for x in range(256):
            t = min(1.0, (x + y) / 510 * 1.1)
            a, b = (VERDE_CLARO, VERDE) if t < 0.5 else (VERDE, VERDE_OSC)
            u = t * 2 if t < 0.5 else (t - 0.5) * 2
            px[x, y] = tuple(round(a[i] + (b[i] - a[i]) * u) for i in range(3))
    return chico.resize((S, S), Image.BICUBIC)


def pluma(d: ImageDraw.ImageDraw, base: tuple[float, float], largo: float, ancho: float, angulo: float, color) -> None:
    """Una pluma con forma de gota que sale de `base` hacia `angulo` (grados, 0 = derecha, sentido horario)."""
    a = math.radians(angulo)
    ux, uy = math.cos(a), math.sin(a)
    nx, ny = -uy, ux
    bx, by = base
    punta = (bx + ux * largo, by + uy * largo)
    lado1 = bezier([(bx + nx * ancho * .5, by + ny * ancho * .5),
                    (bx + ux * largo * .45 + nx * ancho, by + uy * largo * .45 + ny * ancho), punta])
    lado2 = bezier([punta, (bx + ux * largo * .45 - nx * ancho, by + uy * largo * .45 - ny * ancho),
                    (bx - nx * ancho * .5, by - ny * ancho * .5)])
    d.polygon(lado1 + lado2, fill=color)


def loro() -> Image.Image:
    """El loro sobre fondo transparente, en las coordenadas originales del lienzo."""
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # copete de plumas
    for angulo, largo, ancho, color in ((-128, 760, 260, VERDE_CLARO), (-105, 880, 280, CABEZA), (-82, 700, 240, VERDE_CLARO)):
        pluma(d, (1880, 1500), largo, ancho, angulo, color)

    # cabeza
    d.ellipse((1150, 1350, 2650, 2850), fill=CABEZA)
    # pecho / mejilla clara
    d.ellipse((1350, 2050, 2350, 2950), fill=VERDE_CLARO)
    d.ellipse((1950, 1800, 2550, 2400), fill=(220, 240, 228))

    # pico: parte de arriba curvada hacia abajo y parte de abajo más chica
    arriba = bezier([(2380, 1720), (2950, 1640), (3200, 2050), (2980, 2480)]) + \
        bezier([(2980, 2480), (2930, 2240), (2700, 2150), (2420, 2240)])
    d.polygon(arriba, fill=AMARILLO)
    abajo = bezier([(2440, 2250), (2700, 2210), (2860, 2330), (2800, 2500)]) + \
        bezier([(2800, 2500), (2650, 2620), (2470, 2560), (2420, 2420)])
    d.polygon(abajo, fill=AMARILLO_OSC)
    d.line(bezier([(2420, 2240), (2700, 2150), (2930, 2240), (2980, 2480)]), fill=AMARILLO_OSC, width=26)

    # ojo
    d.ellipse((2060, 1880, 2380, 2200), fill=BLANCO)
    d.ellipse((2140, 1950, 2340, 2150), fill=VERDE_OSC)
    d.ellipse((2250, 1980, 2310, 2040), fill=BLANCO)
    return img


def dibujar() -> Image.Image:
    img = fondo().convert("RGBA")
    figura = loro()
    caja = figura.getbbox()
    figura = figura.crop(caja)
    escala = 2700 / figura.height  # el loro ocupa ~2/3 del alto
    figura = figura.resize((round(figura.width * escala), round(figura.height * escala)), Image.LANCZOS)
    x, y = 560, (S - figura.height) // 2 + 60

    # sombra suave para despegarlo del fondo
    sombra = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sombra.paste((*VERDE_OSC, 150), (x + 40, y + 90), figura.split()[3])
    img.alpha_composite(sombra.filter(ImageFilter.GaussianBlur(70)))
    img.alpha_composite(figura, (x, y))

    # líneas de "habla" a la derecha del pico: Cotorra habla por el negocio
    d = ImageDraw.Draw(img)
    cx, cy = x + figura.width - 120, y + round(figura.height * 0.62)
    for radio in (420, 700, 980):
        d.arc((cx - radio, cy - radio, cx + radio, cy + radio), -32, 32, fill=CREMA, width=150)
    return img.convert("RGB")


def main() -> None:
    DESTINO.mkdir(parents=True, exist_ok=True)
    img = dibujar()
    img.resize((1024, 1024), Image.LANCZOS).save(DESTINO / "icono-1024.png", optimize=True)
    img.resize((64, 64), Image.LANCZOS).save(DESTINO / "icono-64.png", optimize=True)
    print("Ícono guardado en", DESTINO / "icono-1024.png")


if __name__ == "__main__":
    main()
