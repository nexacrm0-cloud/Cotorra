"""Analítica: actualiza métricas, rankea el contenido según el objetivo del negocio y diagnostica.

Cada post se mide con señales relativas a la mediana de su plataforma (1.0 = "un post normal"):
alcance (vistas o alcance), y por cada vista: compartidos, guardados, comentarios, seguidores nuevos
y visitas al perfil. El puntaje pondera esas señales según el objetivo actual de la estrategia:
    alcance -> pesan alcance, compartidos y seguidores nuevos
    ventas  -> pesan guardados, visitas al perfil y comentarios (intención de compra)
"""
from __future__ import annotations

from datetime import datetime, timezone
from statistics import median

from . import db, negocios
from .config import CONFIG

PESOS = {
    "alcance": {"alcance": 0.4, "compartir": 0.3, "seguir": 0.2, "likes": 0.1},
    "ventas": {"guardar": 0.3, "perfil": 0.3, "comentar": 0.25, "alcance": 0.15},
    "equilibrado": {"alcance": 0.3, "compartir": 0.2, "guardar": 0.2, "perfil": 0.15, "comentar": 0.15},
}

PUNTAJE_MINIMO_PROMOCION = 1.3
EDAD_MIN_HORAS = 24
EDAD_MAX_DIAS = 21


def actualizar_metricas() -> dict:
    resumen: dict[str, object] = {}
    if CONFIG.instagram_configurado:
        from .plataformas import instagram
        try:
            resumen["instagram"] = db.guardar_metricas(instagram.metricas_recientes())
            db.guardar_seguidores("instagram", instagram.seguidores())
        except Exception as e:  # noqa: BLE001 - se reporta al agente
            resumen["instagram"] = f"error: {e}"
    else:
        resumen["instagram"] = "no configurado"
    if CONFIG.tiktok_configurado:
        from .plataformas import tiktok
        try:
            resumen["tiktok"] = db.guardar_metricas(tiktok.metricas_recientes())
            try:
                db.guardar_seguidores("tiktok", tiktok.seguidores())
            except Exception:  # noqa: BLE001 - falta el scope user.info.stats
                pass
        except Exception as e:  # noqa: BLE001
            resumen["tiktok"] = f"error: {e}"
    else:
        resumen["tiktok"] = "no configurado"
    for red in ("youtube", "facebook"):
        if not CONFIG.red_configurada(red):
            resumen[red] = "no configurado"
            continue
        import importlib
        modulo = importlib.import_module(f".plataformas.{red}", __package__)
        try:
            resumen[red] = db.guardar_metricas(modulo.metricas_recientes())
            try:
                db.guardar_seguidores(red, modulo.seguidores())
            except Exception:  # noqa: BLE001 - los seguidores son un extra
                pass
        except Exception as e:  # noqa: BLE001 - se reporta al agente
            resumen[red] = f"error: {e}"
    return resumen


def _edad_horas(publicado_en: str | None) -> float | None:
    if not publicado_en:
        return None
    fecha = datetime.fromisoformat(publicado_en.replace("Z", "+00:00").replace("+0000", "+00:00"))
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - fecha).total_seconds() / 3600


def objetivo_actual() -> str:
    if CONFIG.negocio:
        e = negocios.cargar_estrategia(CONFIG.negocio)
        if e:
            return e.objetivo_principal
    return "equilibrado"


def _senales(m: dict) -> dict:
    base = m.get("alcance") or m.get("vistas") or 0

    def tasa(campo: str):
        return None if m.get(campo) is None or not base else m[campo] / base

    return {"alcance": float(base) if base else None, "compartir": tasa("compartidos"), "guardar": tasa("guardados"),
            "comentar": tasa("comentarios"), "seguir": tasa("seguidores_nuevos"), "perfil": tasa("visitas_perfil"),
            "likes": tasa("likes")}


def puntuar(metricas: list[dict], objetivo: str | None = None) -> list[dict]:
    """Agrega 'puntaje' (ponderado según el objetivo), 'tasa' y 'base' a cada post; ordena de mejor a peor.
    Las señales que una plataforma no informa (p. ej. guardados en TikTok) no cuentan para ese post."""
    pesos = PESOS.get(objetivo or objetivo_actual(), PESOS["equilibrado"])
    por_plataforma: dict[str, list[dict]] = {}
    for m in metricas:
        m = dict(m)
        m["base"] = m.get("alcance") or m.get("vistas") or 0
        inter = ((m.get("likes") or 0) + 2 * (m.get("comentarios") or 0)
                 + 3 * (m.get("compartidos") or 0) + 3 * (m.get("guardados") or 0))
        m["interacciones"] = inter
        m["tasa"] = round(inter / m["base"], 4) if m["base"] else 0.0
        m["edad_horas"] = _edad_horas(m.get("publicado_en"))
        m["_senales"] = _senales(m)
        por_plataforma.setdefault(m["plataforma"], []).append(m)

    salida = []
    for posts in por_plataforma.values():
        medianas = {}
        for clave in pesos:
            valores = [p["_senales"][clave] for p in posts if p["_senales"].get(clave)]
            if valores:
                medianas[clave] = median(valores)
        for p in posts:
            total = peso_usado = 0.0
            for clave, peso in pesos.items():
                valor = p["_senales"].get(clave)
                if clave in medianas and valor is not None:
                    total += peso * valor / medianas[clave]
                    peso_usado += peso
            p["puntaje"] = round(total / peso_usado, 2) if peso_usado else 0.0
            del p["_senales"]
            salida.append(p)
    return sorted(salida, key=lambda p: p["puntaje"], reverse=True)


def _ventana(posts: list[dict], desde_h: float, hasta_h: float) -> dict:
    sel = [p for p in posts if p.get("edad_horas") is not None and desde_h <= p["edad_horas"] < hasta_h]
    base = sum(p["base"] for p in sel)

    def suma(campo: str):
        valores = [p.get(campo) for p in sel if p.get(campo) is not None]
        return sum(valores) if valores else None

    def tasa(campo: str):
        v = suma(campo)
        return round(v / base, 4) if v is not None and base else None

    return {"posts": len(sel), "vistas_promedio": round(base / len(sel)) if sel else None,
            "tasa_compartidos": tasa("compartidos"), "tasa_guardados": tasa("guardados"),
            "tasa_comentarios": tasa("comentarios"), "seguidores_nuevos": suma("seguidores_nuevos"),
            "visitas_perfil": suma("visitas_perfil")}


def diagnostico() -> dict:
    """KPIs de esta semana vs. la anterior por plataforma, seguidores y resultados reportados por el dueño."""
    posts = puntuar(db.ultimas_metricas())
    salida: dict = {"objetivo_actual": objetivo_actual(), "plataformas": {}}
    for plataforma in sorted({p["plataforma"] for p in posts}):
        propios = [p for p in posts if p["plataforma"] == plataforma and p["tipo"] != "historia"]
        hist = db.filas("SELECT seguidores FROM cuenta WHERE plataforma = ? ORDER BY id", (plataforma,))
        seguidores = hist[-1]["seguidores"] if hist else None
        esta = _ventana(propios, 0, 168)
        salida["plataformas"][plataforma] = {
            "seguidores": seguidores,
            "vistas_sobre_seguidores": round(esta["vistas_promedio"] / seguidores, 2)
            if seguidores and esta["vistas_promedio"] else None,
            "ultimos_7_dias": esta,
            "7_dias_anteriores": _ventana(propios, 168, 336),
        }
    bitacora = db.filas("SELECT texto, ventas, consultas, creado_en FROM bitacora ORDER BY id DESC LIMIT 20")
    bitacora = [b for b in bitacora if (_edad_horas(b["creado_en"]) or 0) < 28 * 24]
    salida["resultados_reportados_28_dias"] = bitacora
    salida["ventas_reportadas_7_dias"] = sum(
        b["ventas"] or 0 for b in bitacora if (_edad_horas(b["creado_en"]) or 0) < 168) if bitacora else None
    return salida


def ranking(limite: int = 10, plataforma: str | None = None) -> list[dict]:
    posts = puntuar(db.ultimas_metricas())
    if plataforma:
        posts = [p for p in posts if p["plataforma"] == plataforma]
    campos = ("plataforma", "id_externo", "tipo", "puntaje", "tasa", "base", "likes", "comentarios",
              "compartidos", "guardados", "seguidores_nuevos", "visitas_perfil", "vistas", "edad_horas",
              "enlace", "texto")
    return [{k: (round(p[k], 1) if k == "edad_horas" and p[k] else p.get(k)) for k in campos}
            for p in posts[:limite]]


PROMOCIONABLES = {"instagram", "tiktok"}  # las promociones pagas están hechas para Meta Ads (Instagram) y TikTok Ads


def candidatos_promocion() -> list[dict]:
    """Posts que superan claramente la media, tienen edad razonable y no se promocionaron aún."""
    ya = {(r["plataforma"], r["id_externo"]) for r in db.filas(
        "SELECT plataforma, id_externo FROM promociones WHERE estado IN ('propuesta','activa','finalizada')")}
    salida = []
    for p in ranking(limite=200):
        edad = p.get("edad_horas")
        if (p["puntaje"] >= PUNTAJE_MINIMO_PROMOCION and p["tipo"] != "historia"
                and p["plataforma"] in PROMOCIONABLES
                and edad is not None and EDAD_MIN_HORAS <= edad <= EDAD_MAX_DIAS * 24
                and (p["plataforma"], p["id_externo"]) not in ya):
            salida.append(p)
    return salida
