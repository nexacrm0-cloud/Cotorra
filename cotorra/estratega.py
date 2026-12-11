"""Revisión de estrategia: cada semana Cotorra mira los KPIs y los resultados que reportó el dueño
y ajusta el plan (diagnóstico, mezcla del embudo, pilares, CTA, metas)."""
from __future__ import annotations

import json
from datetime import datetime

from pydantic import BaseModel, Field

from . import analitica, db, ia, negocios
from .config import CONFIG

DIAS_ENTRE_REVISIONES = 7


class Revision(BaseModel):
    analisis: str = Field(description="Qué pasó estas semanas, con números: qué mejoró, qué no y por qué")
    cambios: list[str] = Field(description="Cambios concretos a la estrategia y su motivo; vacío si no hace falta cambiar")
    estrategia: negocios.Estrategia = Field(description="La estrategia actualizada completa (igual a la anterior si no hay cambios)")


def datos_para_estrategia() -> str:
    """Resumen de métricas para dar contexto al estratega."""
    diag = analitica.diagnostico()
    mejores = [{k: p.get(k) for k in ("plataforma", "tipo", "puntaje", "base", "texto")}
               for p in analitica.ranking(5)]
    return json.dumps({"diagnostico": diag, "mejores_posts": mejores}, ensure_ascii=False, default=str)


def toca_revision() -> bool:
    ultima = negocios.ultima_revision(CONFIG.negocio)
    hay_datos = bool(db.filas("SELECT 1 FROM metricas LIMIT 1")) or bool(db.filas("SELECT 1 FROM bitacora LIMIT 1"))
    return hay_datos and (ultima is None or (datetime.now() - ultima).days >= DIAS_ENTRE_REVISIONES)


def revisar(contexto_extra: str = "") -> Revision:
    perfil = negocios.cargar_perfil(CONFIG.negocio)
    actual = negocios.cargar_estrategia(CONFIG.negocio)
    if actual is None:
        estrategia = negocios.generar_estrategia(perfil, datos_para_estrategia())
        negocios.guardar_estrategia(CONFIG.negocio, perfil, estrategia, "estrategia regenerada")
        return Revision(analisis="No había estrategia vigente: se generó una nueva.", cambios=[], estrategia=estrategia)

    pedido = f"""Revisá la estrategia vigente de este negocio con los resultados reales.

- Compará los KPIs contra las metas y la semana anterior. Si el cuello de botella cambió (por ejemplo, ya hay
  alcance pero no ventas), cambiá el objetivo_principal y la mezcla del embudo.
- Si algo no funciona después de 2 semanas, cambiá de táctica (formatos, ganchos, CTA); si funciona, profundizalo.
- No cambies por cambiar: con pocos datos, ajustes chicos. Mantené paleta, tono y datos del negocio.
- Actualizá el plan de 4 semanas empezando desde hoy.
{f"Comentario del dueño: {contexto_extra}" if contexto_extra else ""}

<objetivos_del_dueño>{", ".join(perfil.objetivos)} · situación: {perfil.situacion or "-"}</objetivos_del_dueño>
<estrategia_vigente>{actual.model_dump_json()}</estrategia_vigente>
<datos>{datos_para_estrategia()}</datos>"""
    from . import idioma
    sistema = f"{negocios.SISTEMA_ESTRATEGA}\n\n{idioma.guia(perfil.ubicacion)}"
    revision = ia.estructurado(sistema, pedido, Revision, esfuerzo="high", tarea="revision")
    revision = idioma.corregir(revision, sistema, perfil.ubicacion)
    motivo = "revisión: " + ("; ".join(revision.cambios) if revision.cambios else "sin cambios")
    negocios.guardar_estrategia(CONFIG.negocio, perfil, revision.estrategia, motivo)
    return revision


def cambiar_objetivos(objetivos: list[str], situacion: str) -> negocios.Estrategia:
    """El dueño cuenta un problema nuevo: se actualiza el perfil y se rearma la estrategia con los datos actuales."""
    perfil = negocios.cargar_perfil(CONFIG.negocio)
    validos = [o for o in objetivos if o in negocios.NOMBRES_OBJETIVO] or perfil.objetivos
    perfil.objetivos = validos  # type: ignore[assignment]
    if situacion:
        perfil.situacion = situacion
    negocios.guardar_perfil(CONFIG.negocio, perfil)
    estrategia = negocios.generar_estrategia(perfil, datos_para_estrategia())
    negocios.guardar_estrategia(CONFIG.negocio, perfil, estrategia, f"nuevo objetivo: {'+'.join(validos)}")
    return estrategia
