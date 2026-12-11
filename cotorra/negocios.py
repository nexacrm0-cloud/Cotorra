"""Negocios: perfil que carga el usuario (incluido su problema) + estrategia de contenido que arma Claude."""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from . import ia
from .config import CARPETA_NEGOCIOS, RAIZ

Objetivo = Literal["alcance", "ventas"]
Etapa = Literal["descubrimiento", "confianza", "conversion"]

NOMBRES_OBJETIVO = {"alcance": "ser viral / crecer en alcance y seguidores", "ventas": "convertir seguidores en ventas"}


class Perfil(BaseModel):
    nombre: str
    nicho: str
    descripcion: str = ""
    ubicacion: str = ""
    usuario_instagram: str = ""
    usuario_tiktok: str = ""
    publico: str = ""
    tono: str = ""
    colores: str = ""
    notas: str = ""
    objetivos: list[Objetivo] = Field(default_factory=lambda: ["alcance", "ventas"])
    situacion: str = ""  # el problema contado por el dueño, con sus palabras


class Pilar(BaseModel):
    nombre: str
    etapa: Etapa = Field(description="Etapa del embudo que trabaja este pilar")
    objetivo: str = Field(description="Qué logra este pilar")
    ideas_ejemplo: list[str]


class Paleta(BaseModel):
    fondo: str = Field(description="Color hex de fondo, ej. #101828")
    fondo_2: str = Field(description="Segundo color hex para degradé")
    texto: str = Field(description="Color hex del texto principal, con buen contraste sobre el fondo")
    acento: str = Field(description="Color hex de acento para resaltar palabras")


class Mezcla(BaseModel):
    etapa: Etapa
    porcentaje: int = Field(description="Porcentaje de las piezas que van a esta etapa; las tres suman 100")
    para_que: str


class Kpi(BaseModel):
    metrica: Literal["vistas_promedio", "tasa_compartidos", "seguidores_nuevos_semana", "tasa_guardados",
                     "tasa_comentarios", "visitas_perfil_semana", "ventas_reportadas_semana"]
    meta: str = Field(description="Meta concreta y alcanzable para las próximas 4 semanas, ej. '+30%' o '≥ 2%'")
    por_que: str


class Semana(BaseModel):
    semana: int
    foco: str
    acciones: list[str]


class Estrategia(BaseModel):
    diagnostico: str = Field(description="Cuál es el cuello de botella real del negocio y por qué, con datos si hay")
    objetivo_principal: Objetivo
    resumen_negocio: str
    publico_objetivo: str
    propuesta_de_valor: str
    tono: str
    mezcla: list[Mezcla] = Field(description="Reparto del contenido entre descubrimiento, confianza y conversión")
    pilares: list[Pilar]
    formatos_recomendados: list[str]
    llamados_a_la_accion: list[str] = Field(description="CTA acordes al objetivo: seguir/compartir para alcance, "
                                            "DM con palabra clave / link en bio para ventas")
    kpis: list[Kpi]
    plan_4_semanas: list[Semana]
    palabras_si: list[str]
    palabras_no: list[str]
    hashtags: list[str]
    paleta: Paleta
    videos_por_semana: int
    horarios_sugeridos: list[str] = Field(description="Horarios locales HH:MM para publicar")


def slug(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", texto.lower()).strip("-")[:40] or "negocio"


def carpeta(slug_negocio: str) -> Path:
    return CARPETA_NEGOCIOS / slug_negocio


def cargar_perfil(slug_negocio: str) -> Perfil:
    return Perfil.model_validate_json((carpeta(slug_negocio) / "perfil.json").read_text(encoding="utf-8"))


def guardar_perfil(slug_negocio: str, perfil: Perfil) -> None:
    (carpeta(slug_negocio) / "perfil.json").write_text(perfil.model_dump_json(indent=1), encoding="utf-8")


def cargar_estrategia(slug_negocio: str) -> Estrategia | None:
    archivo = carpeta(slug_negocio) / "estrategia.json"
    if not archivo.exists():
        return None
    try:
        return Estrategia.model_validate_json(archivo.read_text(encoding="utf-8"))
    except ValueError:
        return None  # estrategia de una versión anterior: se regenera


PLAYBOOKS = """Guía de diagnóstico y tácticas según el problema:

ALCANCE ("no soy viral", "no crezco", "nadie me ve")
- Señales en datos: vistas por video bajas en relación a los seguidores (< 30%), pocos compartidos, pocos seguidores nuevos.
- Tácticas: contenido de DESCUBRIMIENTO para gente que todavía no conoce al negocio: temas amplios del nicho
  (no del negocio), ganchos en el primer segundo, formatos compartibles (errores, mitos, listas, "etiquetá a alguien",
  opiniones con postura), series recurrentes, videos de 15-25 s para retención, más frecuencia.
- CTA: seguir para la parte 2, compartir, etiquetar. Casi sin venta directa.
- KPIs: vistas_promedio, tasa_compartidos, seguidores_nuevos_semana.

VENTAS ("me ven pero no me compran", "no vendo")
- Señales en datos: vistas aceptables pero pocas visitas al perfil, pocos guardados y comentarios con intención.
- Tácticas: contenido de CONFIANZA (proceso, detrás de escena, preguntas frecuentes, objeciones, comparativas,
  cómo elegir, qué incluye) y de CONVERSIÓN (producto en uso con beneficio concreto, oferta clara, CTA directo:
  "escribí QUIERO por DM", "link en la bio"). Urgencia solo si es real. No inventar testimonios ni cifras.
- KPIs: tasa_guardados, tasa_comentarios, visitas_perfil_semana, ventas_reportadas_semana.

AMBOS
- Embudo descubrimiento → confianza → conversión. Primero resolver el cuello de botella: sin alcance no hay a quién
  venderle (si las vistas son muy bajas, priorizar alcance aunque el dueño pida ventas); con alcance y sin ventas,
  priorizar confianza/conversión. Mezcla orientativa 50/30/20, ajustada al diagnóstico.

Siempre: decí con honestidad cuál creés que es el problema real aunque no coincida con lo que dijo el dueño."""

SISTEMA_ESTRATEGA = f"""Sos estratega de crecimiento en redes (Instagram Reels y TikTok) para pequeños y medianos
negocios de habla hispana. Diseñás estrategias concretas y aplicables, pensadas para videos cortos verticales sin cara
(texto animado + voz en off). No inventes datos del negocio (precios, premios, trayectoria, testimonios).

{PLAYBOOKS}"""


def generar_estrategia(perfil: Perfil, datos: str = "") -> Estrategia:
    objetivos = ", ".join(NOMBRES_OBJETIVO[o] for o in perfil.objetivos) or "no especificado"
    pedido = (
        f"Armá la estrategia de crecimiento para este negocio. El dueño quiere: {objetivos}.\n"
        f"Lo que cuenta de su situación: {perfil.situacion or '(no contó nada)'}\n\n"
        "Primero diagnosticá el cuello de botella real (usá los datos si hay). Después definí la mezcla del embudo, "
        "4 o 5 pilares (cada uno con su etapa y 5 ideas de video concretas del nicho, nada genérico), CTA y KPIs "
        "acordes, y un plan de 4 semanas. Si el perfil trae colores, respetalos en la paleta.\n\n"
        f"<perfil>\n{perfil.model_dump_json(indent=1)}\n</perfil>\n"
        f"<datos_de_la_cuenta>\n{datos or 'Sin métricas todavía.'}\n</datos_de_la_cuenta>"
    )
    from . import idioma
    sistema = f"{SISTEMA_ESTRATEGA}\n\n{idioma.guia(perfil.ubicacion)}"
    estrategia = ia.estructurado(sistema, pedido, Estrategia, esfuerzo="high", tarea="estrategia")
    return idioma.corregir(estrategia, sistema, perfil.ubicacion)


def marca_md(perfil: Perfil, e: Estrategia) -> str:
    pilares = "\n".join(f"- **{p.nombre}** [{p.etapa}] ({p.objetivo}): " + "; ".join(p.ideas_ejemplo[:3])
                        for p in e.pilares)
    mezcla = " · ".join(f"{m.etapa} {m.porcentaje}%" for m in e.mezcla)
    kpis = "\n".join(f"- {k.metrica}: {k.meta} ({k.por_que})" for k in e.kpis)
    plan = "\n".join(f"- Semana {s.semana}: {s.foco}" for s in e.plan_4_semanas)
    return f"""# {perfil.nombre}

## Diagnóstico
{e.diagnostico}

**Objetivo principal:** {NOMBRES_OBJETIVO[e.objetivo_principal]} · **Mezcla:** {mezcla}

## Marca
- **Nicho:** {perfil.nicho}
- **Qué hacemos:** {e.resumen_negocio}
- **Ubicación:** {perfil.ubicacion or "-"}
- **Público:** {e.publico_objetivo}
- **Propuesta de valor:** {e.propuesta_de_valor}
- **Tono:** {e.tono}
- **Palabras que sí usamos:** {", ".join(e.palabras_si)}
- **Palabras o temas que evitamos:** {", ".join(e.palabras_no)}
- **Hashtags:** {" ".join(e.hashtags)}
- **Llamados a la acción:** {" / ".join(e.llamados_a_la_accion)}
- **Cuentas:** IG {perfil.usuario_instagram or "-"} · TikTok {perfil.usuario_tiktok or "-"}
- **Notas del dueño:** {perfil.notas or "-"}

## Pilares de contenido
{pilares}

## KPIs
{kpis}

## Plan de 4 semanas
{plan}
"""


def guardar_estrategia(slug_negocio: str, perfil: Perfil, estrategia: Estrategia, motivo: str = "") -> None:
    base = carpeta(slug_negocio)
    (base / "estrategia.json").write_text(estrategia.model_dump_json(indent=1), encoding="utf-8")
    (base / "marca.md").write_text(marca_md(perfil, estrategia), encoding="utf-8")
    historial = base / "historial_estrategia"
    historial.mkdir(exist_ok=True)
    (historial / f"{datetime.now():%Y%m%d-%H%M%S}.json").write_text(json.dumps(
        {"motivo": motivo, "estrategia": estrategia.model_dump()}, ensure_ascii=False, indent=1), encoding="utf-8")


def ultima_revision(slug_negocio: str) -> datetime | None:
    historial = carpeta(slug_negocio) / "historial_estrategia"
    archivos = sorted(historial.glob("*.json")) if historial.exists() else []
    return datetime.strptime(archivos[-1].stem, "%Y%m%d-%H%M%S") if archivos else None


def guardar(perfil: Perfil, estrategia: Estrategia, slug_negocio: str | None = None) -> str:
    s = slug_negocio or slug(perfil.nombre)
    base = carpeta(s)
    base.mkdir(parents=True, exist_ok=True)
    guardar_perfil(s, perfil)
    guardar_estrategia(s, perfil, estrategia, "estrategia inicial")
    env = base / "negocio.env"
    if not env.exists():
        env.write_text((RAIZ / "negocio.env.example").read_text(encoding="utf-8"), encoding="utf-8")
    return s


def slug_libre(nombre: str) -> str:
    base = slug(nombre)
    candidato, n = base, 2
    while carpeta(candidato).exists():
        candidato, n = f"{base}-{n}", n + 1
    return candidato


def registrar(perfil: Perfil) -> str:
    """Crea la carpeta del negocio con su perfil, sin estrategia todavía (se genera aparte)."""
    s = slug_libre(perfil.nombre)
    base = carpeta(s)
    base.mkdir(parents=True)
    guardar_perfil(s, perfil)
    (base / "negocio.env").write_text((RAIZ / "negocio.env.example").read_text(encoding="utf-8"), encoding="utf-8")
    return s


def generar_y_guardar(slug_negocio: str) -> Estrategia:
    perfil = cargar_perfil(slug_negocio)
    estrategia = generar_estrategia(perfil)
    guardar_estrategia(slug_negocio, perfil, estrategia, "estrategia inicial")
    return estrategia


def crear(perfil: Perfil) -> str:
    s = registrar(perfil)
    generar_y_guardar(s)
    return s


def resumen(slug_negocio: str) -> dict:
    perfil = cargar_perfil(slug_negocio)
    e = cargar_estrategia(slug_negocio)
    return {"negocio": slug_negocio, "nombre": perfil.nombre, "nicho": perfil.nicho,
            "objetivos": "+".join(perfil.objetivos),
            "foco_actual": e.objetivo_principal if e else None,
            "videos_por_semana": e.videos_por_semana if e else None}
