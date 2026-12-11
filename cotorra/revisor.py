"""Revisión de calidad de los guiones antes de renderizarlos.

Un segundo par de ojos (otra llamada al modelo, con otro rol) lee cada guion como lo leería el público y el dueño:
  - datos del negocio que no salen del perfil ni del catálogo (inventados),
  - datos del rubro incorrectos o dudosos,
  - una pregunta o promesa del gancho que el contenido nunca responde,
  - contradicciones entre lo que se ve en pantalla, lo que dice la voz y el texto del posteo.
Lo que encuentra se corrige con una llamada por guion. Si después de corregir sigue habiendo algo (o la revisión
no se pudo hacer), la pieza queda con avisos y espera que el dueño la apruebe aunque el piloto automático esté
prendido: nunca se publica sola una pieza con un problema conocido.
"""
from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, Field

from . import ia

TIPOS = {
    "dato_inventado": "dato del negocio que no está en la ficha",
    "dato_incorrecto": "dato del rubro incorrecto o dudoso",
    "sin_respuesta": "el gancho promete algo que el contenido no cumple",
    "contradiccion": "contradicción entre pantalla, voz y texto del posteo",
}


class Problema(BaseModel):
    guion: int = Field(description="Número del guion (el de <guion n=...>)")
    tipo: Literal["dato_inventado", "dato_incorrecto", "sin_respuesta", "contradiccion"]
    detalle: str = Field(description="Qué está mal, citando el texto exacto")
    arreglo: str = Field(description="Cómo arreglarlo en una frase (sacar el dato, cambiarlo por X, responder Y...)")


class Afirmacion(BaseModel):
    guion: int
    texto: str = Field(description="La afirmación concreta, citada (de la pantalla, la voz o el posteo)")
    sobre_el_negocio: bool = Field(description="true si dice algo de ESTE negocio (lo que hace, tiene u ofrece)")
    respaldada: bool = Field(description="Si es del negocio: true solo si sale de la ficha. Si es del rubro: true si "
                                         "es correcta")


class Informe(BaseModel):
    afirmaciones: list[Afirmacion] = Field(
        description="Primero, TODAS las afirmaciones concretas de cada guion (datos, procesos, promesas, servicios "
                    "como envíos o reservas, cifras), una por una, sin saltear ninguna")
    problemas: list[Problema] = Field(description="Después, solo problemas reales; lista vacía si el guion está bien")


SISTEMA_REVISOR = """Sos editor de contenido para redes de pequeños negocios. Revisás guiones ANTES de publicarlos
y solo marcás problemas reales que harían quedar mal al negocio. No opinás de estilo, tono, largo ni creatividad.

Marcá únicamente:
1. dato_inventado: afirmaciones concretas sobre ESTE negocio que no salen de <ficha> (días u horarios de tostado,
   máquinas, procesos propios, tiempos, cantidades, premios, clientes, personal, origen de los productos,
   promociones, envíos o entregas a domicilio, precios, reconocimientos, opiniones de clientes o expertos). Solo cuenta lo que habla
   del negocio: "nosotros", "nuestro", "acá", "el local" o su nombre. Lo general del rubro ("el café se oxida
   con el aire", "el café en grano se mantiene rico unas semanas") NO es dato del negocio: si hay que marcarlo,
   es dato_incorrecto y solo si es falso. Las ideas de la estrategia no cuentan como datos: solo vale la ficha.
2. dato_incorrecto: datos técnicos o del rubro falsos o muy dudosos (temperaturas, tiempos, cantidades,
   causas y efectos). Si es una aproximación razonable y aceptada en el rubro, no lo marques.
3. sin_respuesta: el gancho hace una pregunta o promete algo ("3 errores", "el secreto") y el contenido no lo
   responde o no cumple la cantidad prometida. En carruseles la respuesta puede estar en la narración (se lee
   debajo del título).
4. contradiccion: la pantalla, la voz o el texto del posteo dicen cosas que no coinciden (números, cantidades,
   afirmaciones opuestas). Decir lo mismo con otras palabras ("2 semanas" y "quince días") no es contradicción.

Las cuentas del negocio y los llamados_a_la_accion de la ficha son válidos tal cual (no los marques).
Sé preciso: si dudás, no lo marques. Un guion sin problemas reales no lleva ninguno."""


def _ficha(perfil, catalogo: list[dict]) -> str:
    """Lo que el dueño confirmó: su perfil, sus cuentas, los llamados a la acción acordados y el catálogo."""
    from . import negocios
    from .config import CONFIG
    datos = perfil.model_dump(include={"nombre", "nicho", "descripcion", "ubicacion", "publico", "notas", "situacion",
                                       "usuario_instagram", "usuario_tiktok"})
    estrategia = negocios.cargar_estrategia(CONFIG.negocio) if CONFIG.negocio else None
    productos = [{k: v for k, v in p.items() if v and k not in ("id", "tiene_foto")} for p in catalogo]
    return json.dumps({"perfil": datos, "llamados_a_la_accion": estrategia.llamados_a_la_accion if estrategia else [],
                       "catalogo": productos}, ensure_ascii=False)


def _para_revisar(i: int, guion, formato: str) -> str:
    escenas = [{"tipo": e.tipo, "pantalla": e.texto_pantalla, "voz": e.narracion} for e in guion.escenas]
    texto = {"titulo": guion.titulo, "escenas": escenas, "posteo_instagram": guion.texto_instagram,
             "posteo_tiktok": guion.texto_tiktok}
    return f'<guion n="{i}" formato="{formato}">{json.dumps(texto, ensure_ascii=False)}</guion>'


def detectar(guiones: list, perfil, catalogo: list[dict], formato: str = "video") -> dict[int, list[Problema]]:
    """Devuelve los problemas por índice de guion. Revisa de a un guion por llamada (la lista de afirmaciones es
    larga y varios juntos no entran en el límite por minuto del plan gratis de Groq). Si una revisión falla, lanza
    la excepción: revisar() la convierte en aviso para el dueño."""
    from .config import CONFIG
    ficha = _ficha(perfil, catalogo)
    lecturas = 2 if CONFIG.revision_doble else 1  # el modelo no ve siempre lo mismo: dos lecturas atrapan más
    por_guion: dict[int, list[Problema]] = {}
    for i, g in enumerate(guiones):
        problemas: list[Problema] = []
        for _ in range(lecturas):
            for p in _detectar_uno(g, ficha, formato):
                clave = p.detalle.lower()[:50]
                if not any(clave == q.detalle.lower()[:50] for q in problemas):
                    problemas.append(p)
        if problemas:
            por_guion[i] = problemas
    return por_guion


def _detectar_uno(guion, ficha: str, formato: str) -> list[Problema]:
    pedido = (f"<ficha>{ficha}</ficha>\n\n{_para_revisar(0, guion, formato)}"
              "\n\nRevisá el guion y devolvé los problemas reales.")
    informe = ia.estructurado(SISTEMA_REVISOR, pedido, Informe, esfuerzo="medium", tarea="revision_calidad")
    problemas = [p for p in informe.problemas if p.guion == 0]
    citados = " ".join(p.detalle for p in problemas).lower()
    for a in informe.afirmaciones:  # el modelo a veces clasifica bien una afirmación pero no la pasa a problemas
        if not a.respaldada and a.texto[:40].lower() not in citados:
            problemas.append(Problema(
                guion=0, tipo="dato_inventado" if a.sobre_el_negocio else "dato_incorrecto",
                detalle=f"«{a.texto}»",
                arreglo="sacarlo o decir solo lo que está en la ficha" if a.sobre_el_negocio else "corregir el dato"))
    return problemas


def _corregir(guion, problemas: list[Problema], sistema: str, ficha: str):
    lista = "\n".join(f"- {TIPOS[p.tipo]}: {p.detalle} → {p.arreglo}" for p in problemas)
    pedido = ("Un editor revisó este guion y encontró estos problemas:\n" + lista +
              "\n\nCorregí SOLO eso y dejá todo lo demás igual (estructura, escenas, estilo, música, medios, "
              "productos). Si el gancho promete algo que falta (una cantidad, una respuesta), completá el "
              "contenido (agregá o cambiá escenas) en vez de achicar la promesa, y que el texto del posteo diga lo "
              "mismo. Si un dato del negocio no está confirmado, NO lo cambies por otra afirmación sobre el "
              "negocio, ni siquiera más vaga («controlamos el proceso», «tostamos en lotes chicos», «los expertos "
              "nos destacan», «nuestros clientes dicen»): reemplazalo por un dato general del rubro, útil y cierto, "
              "contado en general y no como algo que hace el negocio. Del negocio solo podés decir lo que está en "
              "la ficha.\n\n<ficha>" + ficha + "</ficha>\n\nDevolvé el guion completo corregido.\n\n"
              + guion.model_dump_json())
    return ia.estructurado(sistema, pedido, type(guion), esfuerzo="low", tarea="correccion_calidad")


RONDAS = 2  # correcciones como máximo por guion; lo que quede después va como aviso al dueño


def _texto(p: Problema) -> str:
    return f"{TIPOS[p.tipo]}: {p.detalle}"


def revisar(guiones: list, sistema: str, perfil, catalogo: list[dict], formato: str = "video") -> list:
    """Revisa, corrige y vuelve a revisar lo corregido (hasta RONDAS veces). Deja en cada guion `_avisos` (lo que
    quedó sin resolver) y `_correcciones` (lo que se arregló), que producir() guarda en post.json."""
    ficha = _ficha(perfil, catalogo)
    salida = list(guiones)
    pendientes = list(range(len(salida)))  # índices que hay que (re)revisar
    arreglado: dict[int, list[str]] = {}
    for ronda in range(RONDAS + 1):
        try:
            encontrados = detectar([salida[i] for i in pendientes], perfil, catalogo, formato)
        except Exception as e:  # noqa: BLE001 - el revisor nunca frena la creación: deja aviso
            for i in pendientes:
                salida[i]._avisos = [f"No se pudo hacer la revisión automática ({str(e)[:120]}). "
                                     "Revisala antes de aprobar."]
            break
        encontrados = {pendientes[j]: problemas for j, problemas in encontrados.items()}
        if ronda == RONDAS or not encontrados:
            for i, problemas in encontrados.items():
                salida[i]._avisos = [_texto(p) for p in problemas]
            break
        siguientes = []
        for i, problemas in encontrados.items():
            try:
                corregido = _corregir(salida[i], problemas, sistema, ficha)
            except Exception:  # noqa: BLE001
                salida[i]._avisos = [_texto(p) for p in problemas]
                continue
            if len(corregido.escenas) < 2:
                salida[i]._avisos = [_texto(p) for p in problemas]
                continue
            arreglado.setdefault(i, []).extend(_texto(p) for p in problemas)
            salida[i] = corregido
            siguientes.append(i)
        if not siguientes:
            break
        pendientes = siguientes
    for i, cosas in arreglado.items():
        salida[i]._correcciones = cosas
    return salida
