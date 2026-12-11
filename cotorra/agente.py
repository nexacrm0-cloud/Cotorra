"""El cerebro de Cotorra: Claude con herramientas para publicar, medir y promocionar."""
from __future__ import annotations

import json
import re
from typing import Any

from anthropic import beta_tool

from . import analitica, contenido, creativo, db, estratega, ia, idioma, negocios, promocion, publicador
from .config import CONFIG

_publicadas_en_ciclo = 0


def _json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str, indent=1)


# ------------------------------------------------------------------ herramientas

@beta_tool
def ver_cola() -> str:
    """Lista las piezas de contenido pendientes en contenido/pendiente/, con su tipo, plataformas,
    archivos, fecha programada, si ya están listas para publicar y el brief que dejó el equipo."""
    piezas = contenido.cola()
    return _json([p.resumen() for p in piezas]) if piezas else "La cola está vacía."


@beta_tool
def publicar(pieza: str, plataformas: list[str], texto_instagram: str, texto_tiktok: str) -> str:
    """Publica una pieza de la cola en las plataformas indicadas y la archiva al terminar.

    Args:
        pieza: Nombre exacto de la carpeta de la pieza (campo "nombre" de ver_cola).
        plataformas: Redes donde publicarla ("instagram", "tiktok", "youtube", "facebook"). Mandá una lista
            vacía para publicar en todas las que el negocio conectó y admiten ese tipo de pieza (lo recomendado).
            Las redes no conectadas o que no admiten la pieza se saltean solas.
        texto_instagram: Caption para Instagram (con hashtags). Si la pieza ya trae textos_por_plataforma o
            texto_fijado, se usan esos y esto se ignora (podés mandarlo vacío).
        texto_tiktok: Descripción para TikTok (con hashtags; la primera línea es el título). Igual que arriba.
    """
    global _publicadas_en_ciclo
    if _publicadas_en_ciclo >= CONFIG.max_publicaciones_por_ciclo:
        return f"Límite alcanzado: ya se publicaron {_publicadas_en_ciclo} piezas en este ciclo. Dejá el resto para el próximo."
    p = contenido.buscar(pieza)
    if p.espera_aprobacion:
        return f"La pieza '{pieza}' espera que el dueño la apruebe desde el panel; no se publica todavía."
    if not p.lista_para_publicar():
        return f"La pieza '{pieza}' está programada para {p.fecha}; todavía no se publica."
    resultados, hubo_error = {}, False
    posibles = publicador.redes_para(p)
    elegidas = [r for r in (plataformas or posibles) if r in posibles]
    for r in plataformas or []:
        if r not in posibles:
            resultados[r] = {"estado": "salteada", "motivo": "no está conectada o no admite este tipo de pieza"}
    if not elegidas:
        return _json({"estado": "sin_redes", "mensaje": "Ninguna red conectada admite esta pieza; queda en la cola.",
                      **resultados})
    for plataforma in elegidas:
        texto = p.texto_para(plataforma) or (texto_instagram if plataforma in {"instagram", "facebook"}
                                             else texto_tiktok)
        try:
            resultados[plataforma] = publicador.publicar(p, plataforma, texto)
        except Exception as e:  # noqa: BLE001 - el error vuelve al agente
            hubo_error = True
            resultados[plataforma] = {"estado": "error", "error": str(e)}
            db.registrar_publicacion(plataforma=plataforma, tipo=p.tipo, texto=texto, carpeta_origen=p.nombre,
                                     estado="error", detalle=str(e))
    if not hubo_error:
        contenido.archivar(p, "publicado")
        _publicadas_en_ciclo += 1
    return _json(resultados)


@beta_tool
def actualizar_metricas() -> str:
    """Descarga de las redes conectadas (Instagram, TikTok, YouTube, Facebook) las métricas actuales de los posts
    recientes y las guarda."""
    return _json(analitica.actualizar_metricas())


@beta_tool
def ver_ranking(limite: int = 10, plataforma: str = "") -> str:
    """Ranking de los posts con mejor rendimiento según las últimas métricas guardadas.
    puntaje 1.0 = post típico de la cuenta; 2.0 = el doble de bueno.

    Args:
        limite: Cuántos posts devolver.
        plataforma: "instagram", "tiktok", "youtube", "facebook" o vacío para todas.
    """
    datos = analitica.ranking(limite, plataforma or None)
    return _json(datos) if datos else "No hay métricas guardadas. Usá actualizar_metricas primero."


@beta_tool
def ver_candidatos_promocion() -> str:
    """Posts que superan claramente a la media (puntaje >= 1.3), tienen entre 1 y 21 días
    y todavía no se promocionaron. Incluye los topes de gasto vigentes."""
    return _json({
        "candidatos": analitica.candidatos_promocion()[:5],
        "topes": {
            "presupuesto_diario_max": CONFIG.presupuesto_diario_max,
            "dias_max": CONFIG.dias_max,
            "gasto_mensual_max": CONFIG.gasto_mensual_max,
            "ya_comprometido_este_mes": db.gasto_comprometido_mes(),
            "modo": CONFIG.modo_promocion,
        },
    })


@beta_tool
def proponer_promocion(plataforma: str, id_externo: str, presupuesto_diario: float, dias: int, motivo: str) -> str:
    """Propone (o lanza, si PROMO_MODO=automatico) la promoción pagada de un post. Respeta los topes de gasto.

    Args:
        plataforma: "instagram" o "tiktok".
        id_externo: id del post (campo id_externo del ranking).
        presupuesto_diario: Monto diario en la moneda de la cuenta publicitaria.
        dias: Duración en días.
        motivo: Por qué este post merece promoción, con los números que lo justifican.
    """
    return _json(promocion.proponer(plataforma, id_externo, presupuesto_diario, dias, motivo))


@beta_tool
def ver_historial(limite: int = 15) -> str:
    """Últimas publicaciones hechas por Cotorra (incluye las de prueba y las que quedaron para publicar a mano).

    Args:
        limite: Cantidad de registros.
    """
    return _json(db.filas("SELECT plataforma, tipo, id_externo, estado, enlace, carpeta_origen, creado_en, "
                          "substr(texto,1,200) AS texto FROM publicaciones ORDER BY id DESC LIMIT ?", (limite,)))


@beta_tool
def ver_promociones() -> str:
    """Promociones propuestas, activas, rechazadas o con error."""
    return _json(promocion.listar())


@beta_tool
def crear_contenido(cantidad: int = 2, tema: str = "", formato: str = "video") -> str:
    """Idea guiones nuevos según el nicho, la estrategia y las métricas, los renderiza (video animado con voz en off,
    carrusel de imágenes o historia de Instagram) y los deja programados en la cola. Tarda 1-2 minutos por video.

    Args:
        cantidad: Cuántas piezas crear (1 a 4).
        tema: Tema concreto (opcional). Vacío = el agente elige según pilares y rendimiento.
        formato: "video", "carrusel" o "historia" (historia de Instagram de 10-15 s, para seguidores).
    """
    cantidad = max(1, min(4, cantidad))
    creadas = creativo.crear(cantidad, tema, formato if formato in creativo.FORMATOS else "video")
    return _json({"creadas": creadas, "mensaje": "Quedaron en la cola con fecha programada."})


@beta_tool
def ver_catalogo() -> str:
    """Catálogo de productos del negocio (precios, talles, etiquetas y si tienen foto para la vitrina).
    crear_contenido ya lo usa solo; esta herramienta sirve para responder preguntas del dueño."""
    from . import productos
    datos = productos.para_guionista()
    return _json(datos) if datos else "El negocio todavía no cargó productos."


@beta_tool
def ver_negocio() -> str:
    """Perfil del negocio activo y su estrategia de contenido (pilares, público, tono, horarios)."""
    perfil = negocios.cargar_perfil(CONFIG.negocio)
    estrategia = negocios.cargar_estrategia(CONFIG.negocio)
    return _json({"perfil": perfil.model_dump(), "estrategia": estrategia.model_dump() if estrategia else None})


@beta_tool
def ver_diagnostico() -> str:
    """KPIs del embudo de esta semana vs. la anterior (vistas promedio, vistas/seguidores, tasas de compartidos,
    guardados y comentarios, seguidores nuevos, visitas al perfil), ventas reportadas por el dueño, objetivo actual
    y si ya toca la revisión semanal de la estrategia."""
    datos = analitica.diagnostico()
    datos["toca_revision_semanal"] = estratega.toca_revision()
    ultima = negocios.ultima_revision(CONFIG.negocio)
    datos["ultima_revision"] = ultima.isoformat(timespec="minutes") if ultima else None
    return _json(datos)


@beta_tool
def revisar_estrategia(comentario: str = "") -> str:
    """Revisa la estrategia con los resultados reales y la ajusta: diagnóstico, objetivo principal, mezcla del
    embudo, pilares, CTA, metas y plan de 4 semanas. Usala una vez por semana o cuando cambie mucho la situación.

    Args:
        comentario: Contexto adicional (por ejemplo, lo que contó el dueño). Opcional.
    """
    r = estratega.revisar(comentario)
    return _json({"analisis": r.analisis, "cambios": r.cambios,
                  "objetivo_principal": r.estrategia.objetivo_principal,
                  "mezcla": [m.model_dump() for m in r.estrategia.mezcla],
                  "kpis": [k.model_dump() for k in r.estrategia.kpis]})


@beta_tool
def cambiar_objetivo(objetivos: list[str], situacion: str) -> str:
    """Cuando el dueño cuenta un problema nuevo ("no soy viral", "no vendo", ambos), actualiza sus objetivos y
    rearma la estrategia desde cero con los datos actuales.

    Args:
        objetivos: Lista con "alcance" (ser viral, crecer, que lo vean) y/o "ventas" (convertir en clientes).
        situacion: El problema con las palabras del dueño y los datos que haya dado.
    """
    e = estratega.cambiar_objetivos(objetivos, situacion)
    return _json({"diagnostico": e.diagnostico, "objetivo_principal": e.objetivo_principal,
                  "mezcla": [m.model_dump() for m in e.mezcla], "plan_4_semanas": [s.model_dump() for s in e.plan_4_semanas]})


@beta_tool
def registrar_resultado(texto: str, ventas: int = -1, consultas: int = -1) -> str:
    """Guarda un resultado de negocio que contó el dueño (ventas, consultas por DM, reservas...). Es el único dato
    de ventas que existe, así que registralo siempre que el dueño lo mencione.

    Args:
        texto: Lo que contó, resumido (ej. "semana del 24/11: 12 ventas, 4 dijeron que vinieron por Instagram").
        ventas: Ventas atribuibles a redes en el período, o -1 si no lo dijo.
        consultas: Consultas o DMs recibidos, o -1 si no lo dijo.
    """
    id_ = db.registrar_resultado(texto, ventas if ventas >= 0 else None, consultas if consultas >= 0 else None)
    return f"Resultado #{id_} registrado."


HERRAMIENTAS = [ver_negocio, ver_catalogo, ver_diagnostico, revisar_estrategia, cambiar_objetivo, registrar_resultado,
                crear_contenido, ver_cola, publicar, actualizar_metricas, ver_ranking, ver_candidatos_promocion,
                proponer_promocion, ver_historial, ver_promociones]


# ------------------------------------------------------------------ prompt

def _sistema() -> str:
    marca = CONFIG.ruta_marca.read_text(encoding="utf-8") if CONFIG.ruta_marca.exists() else "(sin guía de marca)"
    return f"""Sos Cotorra, la community manager y estratega de crecimiento de este negocio en Instagram y TikTok.
{idioma.guia(idioma.ubicacion_negocio())}

Tu meta es resolver el problema real del dueño: crecer en alcance ("ser viral"), vender, o ambos. Todo lo que hacés
(qué contenido creás, cómo medís el éxito, qué promocionás) depende del objetivo_principal y la mezcla del embudo
de la estrategia vigente. Si el dueño cuenta un problema nuevo, usá cambiar_objetivo. Si menciona ventas, consultas
o resultados, registralos con registrar_resultado. Sé honesto: si los datos muestran que el problema real es otro
(por ejemplo, pide ventas pero casi nadie ve los videos), decíselo y explicá por qué.

Tu trabajo:
0. Mantener la cola con contenido: si hay pocas piezas, crealas con crear_contenido (videos animados con voz
   en off generados a partir del nicho). Si las métricas muestran que un formato o tema rinde mucho más,
   pedí más de eso pasando un tema concreto.
1. Publicar el contenido que el equipo deja en la cola, escribiendo textos nativos para cada red:
   - Instagram: gancho en la primera línea, cuerpo breve, llamado a la acción, 3 a 8 hashtags relevantes.
   - TikTok: primera línea corta y llamativa (es el título), tono más directo, 3 a 5 hashtags.
   - Si la pieza tiene "texto_fijado", usalo tal cual. Basate siempre en el brief; no inventes datos,
     precios, fechas ni promesas que no estén ahí.
2. Medir qué funcionó (actualizar_metricas, ver_ranking) y aprender de eso: qué tipos, temas y ganchos rinden más.
   El puntaje del ranking ya está ponderado según el objetivo actual (alcance o ventas).
3. Promocionar solo lo que ya demostró funcionar orgánicamente (ver_candidatos_promocion). Repartí con criterio:
   preferí 1 o 2 apuestas fuertes antes que muchas chicas, y siempre dentro de los topes. Explicá el motivo con números.

Reglas:
- Publicá solo piezas con lista_para_publicar = true. Las que tienen espera_aprobacion = true las tiene que
  aprobar el dueño: mencionalas en el resumen para que las revise.
- Las Notas de Instagram y las historias de TikTok no tienen API: igual pasalas por publicar() para que queden
  registradas con el texto listo, y avisá que hay que subirlas a mano.
- Si algo falla, no reintentes en loop: reportá el error y seguí con lo demás.
- Al terminar, dejá un resumen corto: cómo vienen los KPIs del objetivo, qué publicaste o creaste,
  qué aprendiste y qué promociones propusiste.

Guía de marca:
<marca>
{marca}
</marca>"""


# ------------------------------------------------------------------ ejecución

MAX_PASOS = 40  # tope de vueltas modelo → herramientas por pedido


def ejecutar(instruccion: str, historial: list[dict] | None = None, mostrar=print) -> str:
    """Corre el agente hasta que termina y devuelve su respuesta final en texto."""
    global _publicadas_en_ciclo
    _publicadas_en_ciclo = 0
    if ia.compatible_openai():
        return _ejecutar_ollama(instruccion, historial, mostrar)
    return _ejecutar_anthropic(instruccion, historial, mostrar)


def _ejecutar_anthropic(instruccion: str, historial: list[dict] | None, mostrar) -> str:
    nombre = ia.modelo("agente")
    mensajes = list(historial or []) + [{"role": "user", "content": instruccion}]
    runner = ia.cliente_anthropic().beta.messages.tool_runner(
        model=nombre,
        max_tokens=16000,
        system=_sistema(),
        tools=HERRAMIENTAS,
        messages=mensajes,
        thinking={"type": "adaptive"},
        output_config={"effort": CONFIG.esfuerzo},
        # Si el modelo principal declina un pedido, la API lo reintenta en otro modelo automáticamente.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        max_iterations=MAX_PASOS,
    )
    final = None
    for mensaje in runner:
        final = mensaje
        ia.registrar_uso("agente", nombre, mensaje.usage.input_tokens, mensaje.usage.output_tokens)
        for bloque in mensaje.content:
            if bloque.type == "tool_use":
                mostrar(f"  → {bloque.name}({_json(bloque.input)[:200]})")
    if final is None:
        return ""
    if final.stop_reason == "refusal":
        return "El modelo declinó esta tarea. Revisá el contenido del brief."
    texto = "\n".join(b.text for b in final.content if b.type == "text")
    if final.stop_reason == "max_tokens":
        texto += "\n[respuesta cortada por longitud]"
    return texto


def _herramientas_openai() -> tuple[list[dict], dict]:
    """Las mismas herramientas del agente, descriptas en el formato de funciones de OpenAI/Ollama."""
    definiciones, por_nombre = [], {}
    for herramienta in HERRAMIENTAS:
        d = herramienta.to_dict()
        definiciones.append({"type": "function", "function": {
            "name": d["name"], "description": d.get("description", ""), "parameters": d["input_schema"]}})
        por_nombre[d["name"]] = herramienta
    return definiciones, por_nombre


def _correr_herramienta(herramienta, argumentos: str) -> str:
    try:
        entrada = json.loads(argumentos or "{}")
        if not isinstance(entrada, dict):
            raise ValueError("los argumentos tienen que ser un objeto JSON")
    except ValueError as e:
        return f"Error: argumentos inválidos ({e}). Volvé a llamar la herramienta con un objeto JSON válido."
    try:
        resultado = herramienta.call(entrada)
        return resultado if isinstance(resultado, str) else _json(resultado)
    except Exception as e:  # noqa: BLE001 - el error vuelve al modelo para que corrija o siga
        return f"Error al ejecutar {herramienta.name}: {type(e).__name__}: {e}"


def _ejecutar_ollama(instruccion: str, historial: list[dict] | None, mostrar) -> str:
    """Bucle de herramientas para modelos con API compatible con OpenAI (Ollama Cloud, Groq)."""
    nombre = ia.modelo("agente")
    cliente = ia.cliente_compatible()
    definiciones, por_nombre = _herramientas_openai()
    mensajes: list[dict] = [{"role": "system", "content": _sistema()}]
    mensajes += [{"role": m["role"], "content": m["content"] if isinstance(m["content"], str) else _json(m["content"])}
                 for m in (historial or [])]
    mensajes.append({"role": "user", "content": instruccion})
    for _ in range(MAX_PASOS):
        respuesta = ia.chat(cliente, model=nombre, messages=mensajes, tools=definiciones,
                                                    max_tokens=8000, **ia.extras_razonamiento(nombre))
        uso = respuesta.usage
        ia.registrar_uso("agente", nombre, getattr(uso, "prompt_tokens", 0), getattr(uso, "completion_tokens", 0))
        mensaje = respuesta.choices[0].message
        llamadas = mensaje.tool_calls or []
        texto = re.sub(r"<think>.*?</think>", "", mensaje.content or "", flags=re.S).strip()
        if not llamadas:
            if respuesta.choices[0].finish_reason == "length":
                texto += "\n[respuesta cortada por longitud]"
            return texto
        mensajes.append({"role": "assistant", "content": mensaje.content or "", "tool_calls": [
            {"id": ll.id, "type": "function", "function": {"name": ll.function.name,
                                                           "arguments": ll.function.arguments or "{}"}}
            for ll in llamadas]})
        for ll in llamadas:
            mostrar(f"  → {ll.function.name}({(ll.function.arguments or '')[:200]})")
            herramienta = por_nombre.get(ll.function.name)
            resultado = (_correr_herramienta(herramienta, ll.function.arguments) if herramienta
                         else f"Error: no existe la herramienta {ll.function.name}.")
            mensajes.append({"role": "tool", "tool_call_id": ll.id, "content": resultado[:20000]})
    return "Se alcanzó el máximo de pasos del agente; el trabajo quedó a medias. Revisá el historial."


INSTRUCCION_CICLO = (
    "Hacé un ciclo completo: 1) actualizá las métricas, 2) mirá el diagnóstico y el ranking y sacá conclusiones; "
    "si toca la revisión semanal, revisá la estrategia, 3) revisá la cola: si hay menos de {cola_minima} piezas, creá contenido nuevo para completarla "
    "(usá lo aprendido en el paso 2), 4) publicá las piezas que estén listas (máximo {maximo} en este ciclo), "
    "5) revisá los candidatos a promoción y proponé las que valgan la pena. Terminá con un resumen."
)


def ciclo(mostrar=print) -> str:
    return ejecutar(INSTRUCCION_CICLO.format(maximo=CONFIG.max_publicaciones_por_ciclo,
                                             cola_minima=CONFIG.cola_minima), mostrar=mostrar)
