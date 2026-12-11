"""Promoción pagada de los mejores posts, con topes de gasto que el agente no puede saltar.

- Instagram: Meta Marketing API, anuncio con el post existente (campaña de interacción).
- TikTok: Spark Ads vía TikTok Business API (EXPERIMENTAL: verificalo con tu cuenta antes de usarlo en serio).

Por defecto (PROMO_MODO=proponer) el agente solo deja propuestas y vos las aprobás con
`python -m cotorra promociones aprobar <id>`. Nada se lanza fuera de los topes del .env.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import requests

from . import db
from .config import CONFIG


class ErrorPromocion(RuntimeError):
    pass


# ------------------------------------------------------------------ reglas

def _validar(presupuesto_diario: float, dias: int) -> None:
    if presupuesto_diario <= 0 or dias <= 0:
        raise ErrorPromocion("El presupuesto y los días tienen que ser positivos")
    if presupuesto_diario > CONFIG.presupuesto_diario_max:
        raise ErrorPromocion(f"Supera el tope diario ({CONFIG.presupuesto_diario_max})")
    if dias > CONFIG.dias_max:
        raise ErrorPromocion(f"Supera el máximo de días ({CONFIG.dias_max})")
    comprometido = db.gasto_comprometido_mes()
    if comprometido + presupuesto_diario * dias > CONFIG.gasto_mensual_max:
        raise ErrorPromocion(
            f"Superaría el tope mensual: ya hay {comprometido:.2f} comprometido de {CONFIG.gasto_mensual_max:.2f}")


def proponer(plataforma: str, id_externo: str, presupuesto_diario: float, dias: int, motivo: str,
             objetivo: str = "interaccion") -> dict:
    _validar(presupuesto_diario, dias)
    if plataforma not in {"instagram", "tiktok"}:
        raise ErrorPromocion("Las promociones pagas funcionan con Instagram (Meta Ads) y TikTok (TikTok Ads)")
    if id_externo.startswith(("prueba-", "manual-")):
        raise ErrorPromocion("No se puede promocionar un post de prueba o manual")
    id_promo = db.crear_promocion(plataforma=plataforma, id_externo=id_externo,
                                  presupuesto_diario=presupuesto_diario, dias=dias,
                                  objetivo=objetivo, motivo=motivo, estado="propuesta")
    if CONFIG.modo_promocion == "automatico":
        return lanzar(id_promo)
    return {"id": id_promo, "estado": "propuesta",
            "mensaje": "Propuesta creada. Aprobala con: python -m cotorra promociones aprobar " + str(id_promo)}


def lanzar(id_promo: int) -> dict:
    promo = db.filas("SELECT * FROM promociones WHERE id = ?", (id_promo,))
    if not promo:
        raise ErrorPromocion(f"No existe la promoción {id_promo}")
    p = promo[0]
    if p["estado"] != "propuesta":
        raise ErrorPromocion(f"La promoción {id_promo} está en estado '{p['estado']}'")
    _validar(p["presupuesto_diario"], p["dias"])  # los topes se vuelven a chequear al lanzar

    if CONFIG.modo_prueba:
        db.actualizar_promocion(id_promo, estado="activa", ids_anuncio={"prueba": True},
                                detalle="MODO PRUEBA: no se creó ningún anuncio real")
        return {"id": id_promo, "estado": "activa", "mensaje": "MODO PRUEBA: simulado, sin gasto real"}
    try:
        if p["plataforma"] == "instagram":
            ids = _meta_lanzar(p)
        elif p["plataforma"] == "tiktok":
            ids = _tiktok_lanzar(p)
        else:
            raise ErrorPromocion(f"Plataforma desconocida {p['plataforma']}")
    except Exception as e:
        db.actualizar_promocion(id_promo, estado="error", detalle=str(e))
        raise
    db.actualizar_promocion(id_promo, estado="activa", ids_anuncio=ids)
    return {"id": id_promo, "estado": "activa", "ids": ids}


def rechazar(id_promo: int) -> None:
    db.actualizar_promocion(id_promo, estado="rechazada")


def listar(estado: str | None = None) -> list[dict]:
    if estado:
        return db.filas("SELECT * FROM promociones WHERE estado = ? ORDER BY id DESC", (estado,))
    return db.filas("SELECT * FROM promociones ORDER BY id DESC LIMIT 50")


# ------------------------------------------------------------------ Meta (Instagram)

def _meta(ruta: str, **params) -> dict:
    if not (CONFIG.meta_ads_token and CONFIG.meta_ad_account_id and CONFIG.meta_page_id):
        raise ErrorPromocion("Faltan META_ADS_TOKEN / META_AD_ACCOUNT_ID / META_PAGE_ID en el .env")
    params = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in params.items()}
    params["access_token"] = CONFIG.meta_ads_token
    resp = requests.post(f"https://graph.facebook.com/{CONFIG.graph_version}/{ruta}", data=params, timeout=60)
    datos = resp.json()
    if "error" in datos:
        raise ErrorPromocion(f"Meta: {datos['error'].get('error_user_msg') or datos['error'].get('message')}")
    return datos


def _meta_lanzar(p: dict) -> dict:
    cuenta = f"act_{CONFIG.meta_ad_account_id}"
    nombre = f"Cotorra · {p['id_externo']}"
    inicio = datetime.now(timezone.utc) + timedelta(minutes=10)
    fin = inicio + timedelta(days=p["dias"])

    campana = _meta(f"{cuenta}/campaigns", name=nombre, objective="OUTCOME_ENGAGEMENT", status="PAUSED",
                    special_ad_categories=[], is_adset_budget_sharing_enabled="false")["id"]
    conjunto = _meta(
        f"{cuenta}/adsets", name=nombre, campaign_id=campana, status="PAUSED",
        daily_budget=int(round(p["presupuesto_diario"] * 100)),  # en centavos de la moneda de la cuenta
        start_time=inicio.isoformat(), end_time=fin.isoformat(),
        billing_event="IMPRESSIONS", optimization_goal="POST_ENGAGEMENT", destination_type="ON_POST",
        bid_strategy="LOWEST_COST_WITHOUT_CAP",
        targeting={"geo_locations": {"countries": [CONFIG.meta_pais_objetivo]}, "age_min": 18,
                   "publisher_platforms": ["instagram"], "instagram_positions": ["stream", "explore", "reels"]},
    )["id"]
    creativo = _meta(f"{cuenta}/adcreatives", name=nombre, object_id=CONFIG.meta_page_id,
                     instagram_user_id=CONFIG.ig_user_id, source_instagram_media_id=p["id_externo"])["id"]
    anuncio = _meta(f"{cuenta}/ads", name=nombre, adset_id=conjunto, creative={"creative_id": creativo},
                    status="PAUSED")["id"]
    # Todo se crea en pausa y recién al final se activa, así nunca queda gastando algo a medio armar.
    for objeto in (campana, conjunto, anuncio):
        _meta(objeto, status="ACTIVE")
    return {"campaign_id": campana, "adset_id": conjunto, "creative_id": creativo, "ad_id": anuncio}


# ------------------------------------------------------------------ TikTok (Spark Ads, experimental)

def _tiktok(ruta: str, cuerpo: dict) -> dict:
    if not (CONFIG.tiktok_ads_token and CONFIG.tiktok_advertiser_id and CONFIG.tiktok_identity_id):
        raise ErrorPromocion("Faltan TIKTOK_ADS_TOKEN / TIKTOK_ADVERTISER_ID / TIKTOK_IDENTITY_ID en el .env")
    resp = requests.post(f"https://business-api.tiktok.com/open_api/v1.3/{ruta}",
                         headers={"Access-Token": CONFIG.tiktok_ads_token}, json=cuerpo, timeout=60)
    datos = resp.json()
    if datos.get("code") != 0:
        raise ErrorPromocion(f"TikTok Ads: {datos.get('message')}")
    return datos.get("data", {})


def _tiktok_lanzar(p: dict) -> dict:
    adv = CONFIG.tiktok_advertiser_id
    nombre = f"Cotorra {p['id_externo']}"
    inicio = datetime.now(timezone.utc) + timedelta(minutes=15)
    fin = inicio + timedelta(days=p["dias"])
    formato = "%Y-%m-%d %H:%M:%S"
    ubicaciones = [x.strip() for x in CONFIG.tiktok_location_ids.split(",") if x.strip()]
    if not ubicaciones:
        raise ErrorPromocion("Configurá TIKTOK_LOCATION_IDS (ids de ubicación de TikTok Ads)")

    campana = _tiktok("campaign/create/", {
        "advertiser_id": adv, "campaign_name": nombre, "objective_type": "VIDEO_VIEWS",
        "budget_mode": "BUDGET_MODE_INFINITE", "operation_status": "DISABLE"})["campaign_id"]
    grupo = _tiktok("adgroup/create/", {
        "advertiser_id": adv, "campaign_id": campana, "adgroup_name": nombre,
        "placement_type": "PLACEMENT_TYPE_NORMAL", "placements": ["PLACEMENT_TIKTOK"],
        "location_ids": ubicaciones, "budget_mode": "BUDGET_MODE_DAY", "budget": p["presupuesto_diario"],
        "schedule_type": "SCHEDULE_START_END", "schedule_start_time": inicio.strftime(formato),
        "schedule_end_time": fin.strftime(formato), "optimization_goal": "ENGAGED_VIEW",
        "billing_event": "CPV", "bid_type": "BID_TYPE_NO_BID", "pacing": "PACING_MODE_SMOOTH",
        "operation_status": "DISABLE"})["adgroup_id"]
    anuncio = _tiktok("ad/create/", {
        "advertiser_id": adv, "adgroup_id": grupo,
        "creatives": [{"ad_name": nombre, "identity_type": "TT_USER", "identity_id": CONFIG.tiktok_identity_id,
                       "ad_format": "SINGLE_VIDEO", "tiktok_item_id": p["id_externo"]}]})
    _tiktok("campaign/status/update/", {"advertiser_id": adv, "campaign_ids": [campana], "operation_status": "ENABLE"})
    _tiktok("adgroup/status/update/", {"advertiser_id": adv, "adgroup_ids": [grupo], "operation_status": "ENABLE"})
    return {"campaign_id": campana, "adgroup_id": grupo, "ad_ids": anuncio.get("ad_ids")}
