"""Motor 3D mínimo en software (numpy + Pillow) para los estilos 3D de los videos.

Sin GPU ni dependencias extra: rota puntos y planos en el espacio, los proyecta en perspectiva y los texturiza con
Image.transform(PERSPECTIVE). Convención: la cámara mira hacia +z; un objeto en z = 0 queda a la distancia focal,
z positivo lo aleja y z negativo lo acerca.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image

FOCAL = 1700.0


def rotar(puntos: np.ndarray, yaw: float = 0.0, pitch: float = 0.0, roll: float = 0.0) -> np.ndarray:
    """Rota puntos (N, 3) en grados: yaw alrededor de Y (girar a los costados), pitch alrededor de X
    (inclinar hacia adelante/atrás) y roll alrededor de Z."""
    p = np.asarray(puntos, dtype=float).copy()
    if roll:
        a = math.radians(roll)
        x, y = p[:, 0].copy(), p[:, 1].copy()
        p[:, 0], p[:, 1] = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
    if yaw:
        a = math.radians(yaw)
        x, z = p[:, 0].copy(), p[:, 2].copy()
        p[:, 0], p[:, 2] = x * math.cos(a) + z * math.sin(a), -x * math.sin(a) + z * math.cos(a)
    if pitch:
        a = math.radians(pitch)
        y, z = p[:, 1].copy(), p[:, 2].copy()
        p[:, 1], p[:, 2] = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
    return p


def proyectar(puntos: np.ndarray, cx: float, cy: float, focal: float = FOCAL) -> np.ndarray:
    z = focal + puntos[:, 2]
    return np.stack([cx + focal * puntos[:, 0] / z, cy + focal * puntos[:, 1] / z], axis=1)


def _coeficientes(origen, destino) -> tuple:
    """Coeficientes de Image.transform(PERSPECTIVE): para cada píxel de destino, de qué punto de origen sale."""
    filas, valores = [], []
    for (x, y), (u, v) in zip(destino, origen):
        filas.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        valores.append(u)
        filas.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        valores.append(v)
    return tuple(np.linalg.solve(np.array(filas, float), np.array(valores, float)))


def iluminar(img: Image.Image, brillo: float) -> Image.Image:
    if brillo >= 0.99:
        return img
    arr = np.array(img)
    arr[..., :3] = (arr[..., :3].astype(np.float32) * brillo).astype(np.uint8)
    return Image.fromarray(arr)


def plano(sprite: Image.Image, cx: float, cy: float, yaw: float = 0.0, pitch: float = 0.0, roll: float = 0.0,
          z: float = 0.0, pivote: float = 0.0, luz: bool = True, focal: float = FOCAL):
    """Dibuja un sprite como un plano en el espacio.

    pivote: distancia del plano a su eje de giro (0 = gira sobre sí mismo; para la cara de un cubo, medio lado).
    Devuelve (imagen, x, y, profundidad, mira_a_camara) o None si queda detrás de la cámara o demasiado chico.
    """
    w, h = sprite.size
    esquinas = np.array([[-w / 2, -h / 2, -pivote], [w / 2, -h / 2, -pivote],
                         [w / 2, h / 2, -pivote], [-w / 2, h / 2, -pivote]])
    rotadas = rotar(esquinas, yaw, pitch, roll)
    rotadas[:, 2] += pivote + z
    if np.any(focal + rotadas[:, 2] <= 60):
        return None
    normal = rotar(np.array([[0.0, 0.0, -1.0]]), yaw, pitch, roll)[0]
    mira = normal[2] < 0
    destino = proyectar(rotadas, cx, cy, focal)
    x0, y0 = np.floor(destino.min(axis=0)).astype(int)
    x1, y1 = np.ceil(destino.max(axis=0)).astype(int)
    if x1 - x0 < 3 or y1 - y0 < 3 or x1 - x0 > 6000 or y1 - y0 > 6000:
        return None
    relativo = destino - [x0, y0]
    coef = _coeficientes([(0, 0), (w, 0), (w, h), (0, h)], relativo)
    img = sprite.transform((int(x1 - x0), int(y1 - y0)), Image.PERSPECTIVE, coef, Image.BICUBIC)
    if luz:
        img = iluminar(img, 0.55 + 0.45 * max(0.0, -normal[2]))
    return img, int(x0), int(y0), float(rotadas[:, 2].mean()), mira


def poligono(esquinas: np.ndarray, cx: float, cy: float, yaw: float = 0.0, pitch: float = 0.0, roll: float = 0.0,
             desplazamiento=(0.0, 0.0, 0.0), focal: float = FOCAL):
    """Proyecta las esquinas de una cara (N, 3). Devuelve (puntos 2D, profundidad media, normal_z) o None."""
    rotadas = rotar(esquinas, yaw, pitch, roll) + np.array(desplazamiento, float)
    if np.any(focal + rotadas[:, 2] <= 60):
        return None
    a, b = rotadas[1] - rotadas[0], rotadas[2] - rotadas[0]
    normal = np.cross(a, b)
    norma = np.linalg.norm(normal) or 1.0
    return [tuple(p) for p in proyectar(rotadas, cx, cy, focal)], float(rotadas[:, 2].mean()), float(normal[2] / norma)
