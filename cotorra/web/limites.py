"""Límite de intentos en memoria (ingresar, olvidé mi contraseña, primer arranque).

Alcanza para un solo proceso, que es como corre Cotorra. Si el servidor se reinicia, los contadores empiezan de cero.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

_candado = threading.Lock()
_intentos: dict[str, deque[float]] = defaultdict(deque)
_VENTANA_MAXIMA_S = 60 * 60


def _podar(clave: str, ventana_s: float, ahora: float) -> deque[float]:
    marcas = _intentos[clave]
    while marcas and ahora - marcas[0] > ventana_s:
        marcas.popleft()
    return marcas


def permitido(clave: str, maximo: int, ventana_s: float) -> bool:
    """True si la clave registró menos de `maximo` intentos en los últimos `ventana_s` segundos."""
    with _candado:
        return len(_podar(clave, ventana_s, time.monotonic())) < maximo


def registrar(clave: str) -> None:
    ahora = time.monotonic()
    with _candado:
        _podar(clave, _VENTANA_MAXIMA_S, ahora).append(ahora)
        if len(_intentos) > 10_000:  # no crecer sin límite con claves que no vuelven
            for vieja in [k for k, v in _intentos.items() if not v or ahora - v[-1] > _VENTANA_MAXIMA_S]:
                del _intentos[vieja]


def limpiar(clave: str) -> None:
    with _candado:
        _intentos.pop(clave, None)
