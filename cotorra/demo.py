"""Demo pública de Cotorra: el link fijo `/probar`.

Se prende con COTORRA_DEMO=1, en una instalación APARTE y sin claves de IA ni de redes.
Cada visita a `/probar` crea un usuario y un negocio propios (`demo-<hex>`) copiando `demo/plantilla/`
(«Café Tostado», un negocio de ejemplo con estrategia, contenido, métricas y una promoción propuesta) y
entra directo, sin usuario ni clave. Dura DIAS días y después se borra sola.

En la demo nada sale a internet ni gasta plata:
- No hay claves de IA, de redes ni de anuncios en el servidor de demos.
- Las acciones que crean con IA, publican, conectan redes, gastan en promociones o suben archivos se frenan
  con un aviso (ver BLOQUEADAS). «Crear contenido» se simula con una pieza de ejemplo.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import CARPETA_NEGOCIOS, RAIZ

DIAS = 7
PLANTILLA = RAIZ / "demo" / "plantilla"
PREFIJO = "demo-"
DOMINIO_EMAIL = "demo.cotorra.invalid"
_lock = threading.Lock()
_por_ip: dict[str, deque] = defaultdict(deque)

AVISO_BLOQUEO = ("En la demo esto está apagado: con tu cuenta, Cotorra lo hace de verdad (crea con IA, publica en "
                 "tus redes o gasta dentro de tus topes). Si te sirve, escribinos y lo armamos para tu negocio.")

# Lo que en la demo nunca se hace. Mirar las pantallas sí se puede: se frenan los envíos (POST) de estas rutas.
BLOQUEADAS = [re.compile(p) for p in (
    r"^/n/[^/]+/trabajo/(?!crear$)",           # estrategia, ciclo, revisar, objetivo, métricas: usan IA
    r"^/n/[^/]+/contenido/[^/]+/revisar$",    # revisión con IA
    r"^/n/[^/]+/contenido/subir$",
    r"^/n/[^/]+/guion/",                       # editar guion = volver a renderizar el video
    r"^/n/[^/]+/promociones/",                 # aprobar una promoción = gastar en anuncios
    r"^/n/[^/]+/ajustes$",
    r"^/n/[^/]+/biblioteca",
    r"^/n/[^/]+/productos",
    r"^/n/[^/]+/desconectar/", r"^/n/[^/]+/facebook/",
)]
# Estas se frenan siempre (también GET): conectar una red manda a Meta, Google o TikTok.
BLOQUEADAS_SIEMPRE = [re.compile(p) for p in (r"^/n/[^/]+/conectar/", r"^/oauth/")]
# Páginas de cuentas que en el servidor de demos no existen: se entra solo por /probar.
SIN_CUENTAS = re.compile(r"^/(configuracion|registro|ingresar|olvide|restablecer|invitacion|equipo)(/|$)")


class DemoError(RuntimeError):
    pass


def habilitada() -> bool:
    return os.getenv("COTORRA_DEMO", "").strip() == "1"


def _registro() -> Path:
    return RAIZ / "datos" / "demos.json"


def _leer() -> list[dict]:
    try:
        return json.loads(_registro().read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _guardar(lista: list[dict]) -> None:
    _registro().parent.mkdir(parents=True, exist_ok=True)
    tmp = _registro().with_suffix(".tmp")
    tmp.write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(_registro())


def es_demo(usuario: dict | None) -> bool:
    return bool(usuario) and str(usuario.get("email", "")).endswith("@" + DOMINIO_EMAIL)


def info(slug: str) -> dict | None:
    return next((d for d in _leer() if d["slug"] == slug), None)


def ip_de(request) -> str:
    """IP real del visitante: detrás de Cloudflare viene en CF-Connecting-IP."""
    cabecera = os.getenv("COTORRA_DEMO_IP_HEADER", "cf-connecting-ip").lower()
    return (request.headers.get(cabecera) or (request.client.host if request.client else "?")).strip()[:64]


def permitir_ip(ip: str, ahora: float | None = None) -> bool:
    ahora = ahora or time.time()
    cola = _por_ip[ip]
    while cola and cola[0] < ahora - 3600:
        cola.popleft()
    if len(cola) >= int(os.getenv("COTORRA_DEMO_MAX_IP_HORA", "3") or 3):
        return False
    cola.append(ahora)
    return True


def _fechas_futuras(carpeta: Path) -> None:
    """Las piezas en cola quedan programadas para los próximos días (la plantilla tiene fechas viejas)."""
    pendiente = carpeta / "contenido" / "pendiente"
    pendiente.mkdir(parents=True, exist_ok=True)
    piezas = sorted(p for p in pendiente.iterdir() if (p / "post.json").is_file())
    for i, pieza in enumerate(piezas):
        ruta = pieza / "post.json"
        meta = json.loads(ruta.read_text(encoding="utf-8"))
        dia = datetime.now() + timedelta(days=1 + i // 2)
        meta["fecha"] = dia.strftime("%Y-%m-%dT") + ("08:30" if i % 2 == 0 else "19:00")
        ruta.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


def crear(origen: str = "web") -> tuple[int, str]:
    """Crea el usuario y el negocio de una demo nueva. Devuelve (id_usuario, slug)."""
    from .web import datos
    with _lock:
        lista = _leer()
        hace_un_dia = datetime.now(timezone.utc) - timedelta(hours=24)
        hoy = sum(1 for d in lista if datetime.fromisoformat(d["creado"]) > hace_un_dia)
        if hoy >= int(os.getenv("COTORRA_DEMO_MAX_DIA", "40") or 40):
            raise DemoError("Hoy se abrieron muchas demos. Escribinos y te la activamos al toque.")
        slug = PREFIJO + secrets.token_hex(4)
        destino = CARPETA_NEGOCIOS / slug
        shutil.copytree(PLANTILLA, destino)
        _fechas_futuras(destino)
        id_usuario = datos.crear_usuario(f"{slug}@{DOMINIO_EMAIL}", "Prospecto", secrets.token_urlsafe(24))
        datos.asignar_negocio(slug, id_usuario)
        ahora = datetime.now(timezone.utc)
        lista.append({"slug": slug, "usuario_id": id_usuario, "origen": origen, "creado": ahora.isoformat(),
                      "vence": (ahora + timedelta(days=DIAS)).isoformat()})
        _guardar(lista)
    return id_usuario, slug


def simular_crear(slug: str) -> str:
    """«Crear contenido» en la demo: suma a la cola una copia de una pieza de ejemplo (sin IA ni render)."""
    origen = PLANTILLA / "contenido" / "pendiente"
    modelos = sorted(p for p in origen.iterdir() if p.is_dir())
    elegido = modelos[secrets.randbelow(len(modelos))]
    nombre = datetime.now().strftime("%Y%m%d-%H%M%S-") + "nueva-" + elegido.name.split("-", 2)[-1][:30]
    destino = CARPETA_NEGOCIOS / slug / "contenido" / "pendiente" / nombre
    shutil.copytree(elegido, destino)
    meta = json.loads((destino / "post.json").read_text(encoding="utf-8"))
    meta.update(aprobado=False, fecha=(datetime.now() + timedelta(days=3)).strftime("%Y-%m-%dT19:00"))
    (destino / "post.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return nombre


def vencidas(ahora: datetime | None = None) -> list[dict]:
    ahora = ahora or datetime.now(timezone.utc)
    return [d for d in _leer() if datetime.fromisoformat(d["vence"]) <= ahora]


def limpiar(ahora: datetime | None = None) -> list[str]:
    """Borra las demos vencidas: su negocio, su usuario y sus trabajos. Solo toca lo que está en el registro."""
    from .web import datos
    borradas = []
    with _lock:
        lista = _leer()
        for d in vencidas(ahora):
            slug = d["slug"]
            if not slug.startswith(PREFIJO):
                continue
            carpeta = CARPETA_NEGOCIOS / slug
            if carpeta.is_dir() and carpeta.parent == CARPETA_NEGOCIOS:
                shutil.rmtree(carpeta, ignore_errors=True)
            with datos.conexion() as con:
                con.execute("DELETE FROM negocios WHERE slug = ?", (slug,))
                con.execute("DELETE FROM trabajos WHERE negocio = ?", (slug,))
                con.execute("DELETE FROM usuarios WHERE id = ? AND email LIKE ?", (d["usuario_id"], f"%@{DOMINIO_EMAIL}"))
            borradas.append(slug)
        _guardar([d for d in lista if d["slug"] not in borradas])
    return borradas


def limpiar_cada_hora() -> None:
    def ciclo():
        while True:
            try:
                limpiar()
            except Exception:  # noqa: BLE001 - la limpieza nunca tiene que tirar la web
                pass
            time.sleep(3600)
    threading.Thread(target=ciclo, daemon=True).start()
