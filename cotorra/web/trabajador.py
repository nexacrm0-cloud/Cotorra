"""Hilo de trabajo en segundo plano: ejecuta la cola de trabajos y el piloto automático.

Los trabajos se ejecutan de a uno (renderizar video usa mucha CPU). Cada trabajo activa su negocio en el
contexto del hilo, así nunca se mezclan configuraciones ni credenciales entre negocios.
Para escalar a muchos clientes, esto se reemplaza por una cola real (Redis + RQ/Celery) con varios workers.
"""
from __future__ import annotations

import json
import threading
import time
import traceback
from datetime import datetime, timezone

from .. import config
from . import datos

_detener = threading.Event()
_hilo: threading.Thread | None = None
REVISAR_AUTOPILOTO_CADA_S = 60


def _ejecutar(trabajo: dict) -> str:
    from .. import agente, analitica, creativo, estratega, negocios

    config.activar(trabajo["negocio"])
    p = json.loads(trabajo["parametros"])
    avisar = lambda linea: datos.progreso(trabajo["id"], str(linea))  # noqa: E731
    tipo = trabajo["tipo"]

    if tipo == "estrategia":
        avisar("Analizando el negocio y armando la estrategia...")
        e = negocios.generar_y_guardar(trabajo["negocio"])
        return f"Estrategia lista. Foco: {negocios.NOMBRES_OBJETIVO[e.objetivo_principal]}."
    if tipo == "crear":
        avisar("Ideando guiones según el nicho y la estrategia...")
        creadas = creativo.crear(int(p.get("cantidad", 3)), p.get("tema", ""), p.get("formato", "video"), mostrar=avisar,
                                 estilo=p.get("estilo", ""), productos_pedidos=p.get("productos") or None)
        return f"{len(creadas)} pieza(s) nuevas en la cola."
    if tipo == "regenerar":
        avisar("Volviendo a generar la pieza con el guion editado...")
        creativo.regenerar(p["pieza"])
        return "Pieza regenerada: revisala y aprobala."
    if tipo == "revisar_pieza":
        avisar("Revisando la pieza: datos inventados, datos falsos, promesas y contradicciones...")
        r = creativo.revisar_pieza(p["pieza"])
        if r["avisos"]:
            return f"Revisada, pero quedan {len(r['avisos'])} cosa(s) para mirar: están en la pieza."
        return "Revisada y corregida: lista para aprobar." if r["cambio"] else "Revisada: no se encontraron problemas."
    if tipo == "recortar":
        from .. import productos
        hechos, errores = 0, []
        for archivo in p.get("fotos", []):
            if productos.ruta_recorte(archivo).exists():
                continue
            avisar(f"Recortando el fondo de {archivo} (la primera vez se descarga el modelo: puede tardar)...")
            try:
                productos.quitar_fondo(archivo)
                hechos += 1
            except productos.ErrorProducto as e:
                errores.append(f"{archivo}: {e}")
        return f"{hechos} foto(s) recortadas." + (" Problemas: " + "; ".join(errores) if errores else "")
    if tipo == "describir":
        from .. import biblioteca
        hechas = 0
        for archivo in p.get("archivos", []):
            if biblioteca.buscar(archivo) and not biblioteca.buscar(archivo)["descripcion"]:
                avisar(f"Mirando {archivo}...")
                biblioteca.describir(archivo)
                hechas += 1
        return f"{hechas} archivo(s) descriptos."
    if tipo == "ciclo":
        avisar("Ciclo del agente: métricas, estrategia, contenido, publicación y promociones...")
        return agente.ciclo(mostrar=avisar)
    if tipo == "revisar":
        avisar("Revisando la estrategia con los resultados...")
        r = estratega.revisar(p.get("comentario", ""))
        return r.analisis + ("\n\nCambios:\n- " + "\n- ".join(r.cambios) if r.cambios else "\n\nSin cambios.")
    if tipo == "objetivo":
        avisar("Rearmando la estrategia para el nuevo objetivo...")
        e = estratega.cambiar_objetivos(p.get("objetivos", []), p.get("situacion", ""))
        return e.diagnostico
    if tipo == "metricas":
        return json.dumps(analitica.actualizar_metricas(), ensure_ascii=False)
    raise ValueError(f"Tipo de trabajo desconocido: {tipo}")


def _autopiloto() -> None:
    for slug in datos.todos_los_negocios():
        try:
            _autopiloto_de(slug)
        except FileNotFoundError:
            continue
        except Exception:  # noqa: BLE001 - un negocio con un ajuste roto no frena el autopiloto de los demás
            traceback.print_exc()


def _autopiloto_de(slug: str) -> None:
    cfg = config.construir(slug)
    if not cfg.autopiloto or datos.activos(slug):
        return
    ultimo = datos.ultimo(slug, "ciclo")
    if ultimo and ultimo.get("creado_en"):
        transcurrido = datetime.now(timezone.utc) - datetime.fromisoformat(ultimo["creado_en"])
        if transcurrido.total_seconds() < max(cfg.cada_minutos, 15) * 60:
            return
    datos.encolar(slug, "ciclo", origen="autopiloto")


def _bucle() -> None:
    ultima_revision = 0.0
    while not _detener.is_set():
        if time.time() - ultima_revision > REVISAR_AUTOPILOTO_CADA_S:
            ultima_revision = time.time()
            try:
                _autopiloto()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        trabajo = datos.tomar_siguiente()
        if not trabajo:
            _detener.wait(2)
            continue
        try:
            datos.terminar(trabajo["id"], "ok", _ejecutar(trabajo) or "Listo.")
        except Exception as e:  # noqa: BLE001 - el error queda visible en el panel
            traceback.print_exc()
            datos.terminar(trabajo["id"], "error", f"{type(e).__name__}: {e}")
            from ..correo import avisar_soporte
            avisar_soporte(f"Falló '{trabajo['tipo']}' en {trabajo['negocio']}",
                           f"Trabajo #{trabajo['id']}\n{type(e).__name__}: {e}\n\n{traceback.format_exc()}",
                           clave=f"{trabajo['negocio']}:{trabajo['tipo']}")


def iniciar() -> None:
    global _hilo
    if _hilo and _hilo.is_alive():
        return
    datos.reiniciar_interrumpidos()
    _detener.clear()
    _hilo = threading.Thread(target=_bucle, name="cotorra-trabajador", daemon=True)
    _hilo.start()


def detener() -> None:
    _detener.set()
