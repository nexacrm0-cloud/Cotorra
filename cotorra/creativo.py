"""Creación de contenido: Claude idea guiones a partir del nicho y de lo que funcionó, y se renderizan a video."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, PrivateAttr

from . import analitica, audio, biblioteca, contenido, db, ia, idioma, musica, negocios, productos, revisor, video
from .config import CONFIG


class EscenaGuion(BaseModel):
    tipo: Literal["gancho", "desarrollo", "cierre"]
    texto_pantalla: str = Field(description="Texto grande en pantalla: máximo 12 palabras, sin emojis ni hashtags")
    destacado: list[str] = Field(description="1 o 2 palabras del texto_pantalla a resaltar con el color de acento")
    narracion: str = Field(description="Lo que dice la voz en off en esta escena: natural, 1 a 3 frases cortas")
    medio: str = Field(default="", description="Archivo de la biblioteca del negocio para usar de fondo en esta "
                                                 "escena (foto o clip real), o vacío para el fondo de la marca")
    producto: str = Field(default="", description="id de un producto del catálogo para mostrarlo en vitrina "
                                                   "(foto recortada, precio y talles), o vacío")
    buscar_foto: str = Field(default="", description="Si la escena no usa medio propio ni producto y una foto "
                                                      "sumaría: 2 a 5 palabras EN INGLÉS, concretas y visuales, para "
                                                      "buscar una foto libre (ej. 'espresso cup wooden table'). "
                                                      "Vacío si no hace falta")


class Guion(BaseModel):
    titulo: str = Field(description="Título interno corto")
    pilar: str
    etapa: Literal["descubrimiento", "confianza", "conversion"] = Field(
        description="Etapa del embudo: descubrimiento (llegar a gente nueva), confianza (demostrar que sabés y "
                    "derribar objeciones) o conversion (que compren / consulten)")
    formato: Literal["lista", "tips", "errores", "mitos", "pasos", "pregunta", "dato", "historia"]
    por_que_funciona: str = Field(description="Hipótesis de por qué va a rendir, apoyada en las métricas si las hay")
    escenas: list[EscenaGuion] = Field(description="Entre 4 y 7 escenas: 1 gancho, desarrollo, 1 cierre con llamado a la acción")
    texto_instagram: str = Field(description="Caption de Instagram con gancho, cuerpo breve, CTA y 3-8 hashtags")
    texto_tiktok: str = Field(description="Descripción de TikTok: primera línea corta (título) y 3-5 hashtags")
    estilo: str = Field(default="", description="Estilo visual del video (nombre de la lista de estilos), "
                                                  "solo si se pide elegirlo; si no, vacío")
    musica: str = Field(default="", description="Género de la música de fondo (nombre de la lista de géneros), "
                                                  "solo si se pide elegirlo; si no, vacío")
    # Resultado de la revisión de calidad (no lo escribe el guionista ni va en el esquema)
    _avisos: list[str] = PrivateAttr(default_factory=list)
    _correcciones: list[str] = PrivateAttr(default_factory=list)


class Lote(BaseModel):
    guiones: list[Guion]


SISTEMA_CREATIVO = """Sos guionista de videos cortos verticales (Reels y TikTok) para negocios. Los videos son sin cara:
texto grande animado en pantalla + voz en off + música suave, de 20 a 45 segundos.

Qué hace que estos videos funcionen y tenés que aplicar siempre:
- El gancho de la primera escena decide todo: promesa concreta, número, contradicción o pregunta que pique.
  Nada de "Hola, hoy les traigo...". Debe entenderse en 1 segundo de lectura.
- Una sola idea por escena, texto en pantalla cortísimo; la narración amplía, no repite literalmente.
- Contenido específico del nicho, útil y verificable. Nada genérico. No inventes datos del negocio
  (precios, premios, cantidad de clientes, máquinas, sensores, tiempos, cantidades, personal, procesos propios)
  que no estén en el perfil o la estrategia: si hablás del detrás de escena, quedate en lo que el dueño contó y
  en lo general del oficio. Lo que el público va a poder chequear tiene que ser cierto.
- Los datos técnicos del nicho (temperaturas, tiempos, medidas, causas y efectos) tienen que ser correctos.
  Si no estás seguro de un dato, elegí otro tip que sí sepas.
- Cada guion trabaja UNA etapa del embudo y eso define el tema, el gancho y el cierre:
  · descubrimiento: tema amplio del nicho que le sirva a cualquiera (no hablar del negocio), formato compartible,
    15-25 s, CTA de seguir o compartir.
  · confianza: proceso, detrás de escena, preguntas frecuentes, objeciones, cómo elegir; CTA de guardar o comentar.
  · conversion: producto o servicio en uso con un beneficio concreto, oferta clara, CTA directo
    (DM con palabra clave, link en la bio, reservar). Urgencia solo si es real.
- Usá los llamados a la acción de la estrategia.
- Hashtags: 1 o 2 de la estrategia (marca o barrio) + 3 a 5 ESPECÍFICOS del tema de esta pieza, en español,
  como los buscaría alguien interesado en ese tema (para un video de molienda: #molienda #espresso #cafeencasa).
  Nada genérico (#love, #instagood, #reels, #viral) y que no sea el mismo grupo en todas las piezas.
- Si el negocio tiene fotos o clips propios en su biblioteca, usalos de fondo ("medio") en las escenas donde lo
  que muestran corresponde a lo que se dice: el producto, el local, el equipo, el proceso. Rinden mucho mejor que
  un fondo genérico, sobre todo en confianza y conversión. Nunca uses una imagen para ilustrar algo que no muestra,
  ni la misma en dos escenas seguidas. Si ninguna corresponde, dejá "medio" vacío.
- Si una escena no tiene foto propia que corresponda pero una imagen sumaría (el gancho, un objeto, un paso del
  oficio), pedí una foto libre en "buscar_foto": en 1 a 3 escenas por pieza, no en todas. Las fotos libres (y las
  de la biblioteca marcadas "foto_libre") son ilustrativas: nunca digas que muestran el local, el equipo, el
  proceso propio ni los productos del negocio.
- Si el negocio tiene catálogo de productos, mostralos en "vitrina": poné el id en "producto" de la escena y
  la pantalla muestra el producto recortado y grande, con su precio real, precio anterior, descuento, talles y
  etiqueta. Usá un producto por escena, solo productos con "tiene_foto": true, y el texto_pantalla corto (va
  debajo del producto): el nombre del modelo o un beneficio, SIN precio ni descuento (la vitrina ya los muestra
  grandes; la voz sí puede decirlos). Ideal para conversión: lanzamientos, ofertas, "top 3", combinaciones, comparativas.
- Precios, descuentos, talles y stock: solo los del catálogo, nunca inventados. Si un dato no está, no lo digas.
  El link de compra no es clickeable en el texto: usá "link en la bio" o "escribinos por DM".
- Escribí como habla el público del negocio (español de su país; voseo si es Argentina o Uruguay).
- Sin lenguaje inclusivo escrito (nada de «much@s», «todxs» ni «chicos/as»): la voz en off lo lee letra por
  letra. Usá formas que se digan bien en voz alta, como «muchos», «todos» o «la gente».
- Variá formatos y pilares; no repitas temas ya publicados o en cola."""


def _contexto_rendimiento() -> str:
    ranking = analitica.ranking(limite=200)
    if not ranking:
        return "Todavía no hay métricas: priorizá formatos probados para el nicho y variá para aprender."
    for post in ranking:
        post["estilo"] = estilo_de(post["plataforma"], post["id_externo"])
    mejores = ranking[:5]
    peores = [p for p in ranking[-3:] if p not in mejores]
    def corto(p: dict) -> dict:
        return {k: p.get(k) for k in ("plataforma", "tipo", "puntaje", "tasa", "estilo", "texto")}
    return json.dumps({"mejores": [corto(p) for p in mejores], "peores": [corto(p) for p in peores],
                       "rendimiento_por_estilo": rendimiento_por_estilo(ranking),
                       "nota": "puntaje 1.0 = post típico de la cuenta"}, ensure_ascii=False)


def estilo_de(plataforma: str, id_externo: str) -> str | None:
    """Qué estilo visual tenía una publicación (se lee del guion guardado de la pieza publicada)."""
    fila = db.filas("SELECT carpeta_origen FROM publicaciones WHERE plataforma = ? AND id_externo = ?",
                    (plataforma, id_externo))
    if not fila or not fila[0]["carpeta_origen"]:
        return None
    guion = CONFIG.carpeta("publicado") / fila[0]["carpeta_origen"] / "guion.json"
    return json.loads(guion.read_text(encoding="utf-8")).get("estilo") if guion.exists() else None


def rendimiento_por_estilo(ranking: list[dict]) -> dict:
    """Puntaje promedio por estilo visual (solo estilos con al menos 2 publicaciones medidas)."""
    grupos: dict[str, list[float]] = {}
    for post in ranking:
        if post.get("estilo"):
            grupos.setdefault(post["estilo"], []).append(post["puntaje"])
    return {e: {"publicaciones": len(v), "puntaje_promedio": round(sum(v) / len(v), 2)}
            for e, v in sorted(grupos.items(), key=lambda x: -sum(x[1]) / len(x[1])) if len(v) >= 2}


def _resumen_pieza(carpeta, texto_alternativo: str = "") -> dict | None:
    """De qué trata una pieza: título, gancho, pilar y formato (del guion si lo hay; si no, del texto del post)."""
    guion = carpeta / "guion.json"
    if guion.exists():
        try:
            g = json.loads(guion.read_text(encoding="utf-8"))["guion"]
            return {"titulo": g["titulo"], "gancho": g["escenas"][0]["texto_pantalla"] if g["escenas"] else "",
                    "pilar": g.get("pilar", ""), "formato": g.get("formato", ""), "etapa": g.get("etapa", "")}
        except (ValueError, KeyError, IndexError):
            pass
    texto = texto_alternativo
    post = carpeta / "post.json"
    if not texto and post.exists():
        try:
            texto = json.loads(post.read_text(encoding="utf-8")).get("texto_instagram", "")
        except ValueError:
            texto = ""
    primera = next((linea.strip() for linea in (texto or "").splitlines() if linea.strip()), "")
    return {"titulo": primera[:120]} if primera else None


def _temas_usados() -> list[dict]:
    """Lo que ya está en la cola y lo último publicado, descripto por su tema (no por el nombre de la carpeta)."""
    usados = []
    for pieza in contenido.cola():
        resumen = _resumen_pieza(pieza.carpeta)
        if resumen:
            usados.append({**resumen, "estado": "en cola"})
    vistos = set()
    for fila in db.filas("SELECT carpeta_origen, texto FROM publicaciones ORDER BY id DESC LIMIT 80"):
        if fila["carpeta_origen"] in vistos or len(vistos) >= 40:
            continue
        vistos.add(fila["carpeta_origen"])
        resumen = _resumen_pieza(CONFIG.carpeta("publicado") / (fila["carpeta_origen"] or "-"), fila["texto"] or "")
        if resumen:
            usados.append({**resumen, "estado": "publicado"})
    return usados


_VACIAS = set("""a al algo como con cual cuales de del donde el ella en era es esa ese eso esta este esto la las le
lo los mas me mi mis muy no o para pero por que se si sin su sus te tu tus un una uno unos y ya vos tenes como
hacer hace cada todo toda todos todas paso pasos tips tip""".split())


def _claves(texto: str) -> set[str]:
    """Palabras con contenido de un tema, recortadas para que «errores» y «error» coincidan."""
    palabras = re.findall(r"[a-záéíóúüñ]+", texto.lower().translate(str.maketrans("áéíóúü", "aeiouu")))
    return {w[:5] for w in palabras if len(w) > 2 and w not in _VACIAS}


def _parecido(a: str, b: str) -> float:
    ca, cb = _claves(a), _claves(b)
    if len(ca) < 2 or len(cb) < 2:
        return 0.0
    return len(ca & cb) / min(len(ca), len(cb))


UMBRAL_REPETIDO = 0.6


def repetidos(guiones: list[Guion], usados: list[dict]) -> dict[int, str]:
    """Guiones cuyo tema ya está en la cola, publicado o en otro guion del mismo lote: índice -> con qué choca."""
    choques: dict[int, str] = {}
    for i, g in enumerate(guiones):
        tema = g.titulo
        for u in usados:
            if _parecido(tema, u["titulo"]) >= UMBRAL_REPETIDO:
                choques[i] = f"«{u['titulo']}» ({u['estado']})"
                break
        else:
            for j in range(i):
                if j not in choques and _parecido(tema, guiones[j].titulo) >= UMBRAL_REPETIDO:
                    choques[i] = f"«{guiones[j].titulo}» (otro guion de este lote)"
                    break
    return choques


def _evitar_repetidos(guiones: list[Guion], sistema: str, pedido: str, usados: list[dict]) -> list[Guion]:
    """Si algún guion repite un tema, se le pide al modelo que reemplace solo esos (una vez)."""
    choques = repetidos(guiones, usados)
    if not choques:
        return guiones
    detalle = "; ".join(f"«{guiones[i].titulo}» repite {con}" for i, con in choques.items())
    otros = [g.titulo for i, g in enumerate(guiones) if i not in choques]
    reemplazo = (f"{pedido}\n\nIMPORTANTE: ya escribiste otros guiones y estos repiten temas: {detalle}. "
                 f"Escribí {len(choques)} guiones NUEVOS para reemplazarlos, misma etapa del embudo que los que "
                 f"reemplazan, con un tema y un ángulo que no estén en <ya_usados> ni en: {json.dumps(otros, ensure_ascii=False)}.")
    try:
        nuevos = ia.estructurado(sistema, reemplazo, Lote, esfuerzo="high", tarea="guiones_sin_repetir").guiones
    except ia.ErrorIA:
        return guiones
    salida = list(guiones)
    for i, nuevo in zip(choques, nuevos):
        salida[i] = nuevo
    return salida


def _etapas_recientes() -> dict[str, int]:
    """Cuántas piezas de cada etapa hay en cola y entre las últimas 15 publicadas."""
    conteo = {"descubrimiento": 0, "confianza": 0, "conversion": 0}
    carpetas = [p.carpeta for p in contenido.cola()]
    publicadas = sorted(CONFIG.carpeta("publicado").iterdir(), key=lambda c: c.name)[-15:]
    for carpeta in carpetas + publicadas:
        meta = carpeta / "post.json"
        if meta.exists():
            etapa = json.loads(meta.read_text(encoding="utf-8")).get("etapa")
            if etapa in conteo:
                conteo[etapa] += 1
    return conteo


def _reparto(cantidad: int) -> str:
    """Qué etapas faltan para acercarse a la mezcla de la estrategia."""
    estrategia = negocios.cargar_estrategia(CONFIG.negocio)
    if not estrategia or not estrategia.mezcla:
        return "Sin mezcla definida: repartí entre etapas."
    actual = _etapas_recientes()
    total = sum(actual.values()) + cantidad
    deficit = {m.etapa: m.porcentaje / 100 * total - actual.get(m.etapa, 0) for m in estrategia.mezcla}
    plan: dict[str, int] = {}
    for _ in range(cantidad):
        etapa = max(deficit, key=deficit.get)
        plan[etapa] = plan.get(etapa, 0) + 1
        deficit[etapa] -= 1
    objetivo = negocios.NOMBRES_OBJETIVO[estrategia.objetivo_principal]
    return (f"Objetivo actual: {objetivo}. Mezcla buscada: "
            + ", ".join(f"{m.etapa} {m.porcentaje}%" for m in estrategia.mezcla)
            + f". Recientes: {actual}. Para equilibrar, este lote debería ser: {plan}.")


def _pedido_estilo(elegir: bool) -> str:
    if not elegir:
        return 'El estilo visual ya está definido por el negocio: dejá "estilo" vacío.'
    lista = "\n".join(f"- {nombre}: {desc}" for nombre, desc in video.ESTILOS.items())
    return f"""Elegí el "estilo" visual de cada video de esta lista:
{lista}
Elegilo por lo que pide el contenido:
- descubrimiento (energía y ritmo): pop, kinetico, neon, bloques, glitch (público joven), noticia (datos y novedades),
  recorte (collage llamativo, público joven o creativo), cine (títulos de película, se ve premium; ideal con
  fotos del negocio), pixel (8 bits: público joven, gamer), vaporwave (moda, música, nostalgia),
  bauhaus (estudios, diseño, arquitectura) y los 3D, que frenan el scroll: texto3d, profundidad, cubo3d
- confianza (cercanía y proceso): pizarra (menús, tips), acuarela (té, flores, bienestar, artesanal),
  artnouveau (cafés, estética, deco, regalos), garabato (tips y explicaciones, con círculos y flechas a mano),
  polaroid (detrás de escena), editorial, retro, isometrico (procesos y pasos), foto (si hay fotos del negocio),
  terminal (rubros tecnológicos)
- conversión (claridad y oferta): chat (preguntas frecuentes, invitar a escribir por DM), claro, vidrio, cartas3d, oscuro,
  lujo (productos o servicios premium), dato (cuando el texto tiene cifras: «70%», «$15.000», «3 de cada 4»; escribí
  la cifra con números y, si hay porcentaje, ponelo pegado: «70%»), antesdespues (transformaciones: peluquería,
  estética, reformas, limpieza; poné una escena que empiece con «Antes» y la siguiente con «Después», idealmente cada
  una con su foto: la cortina se frena en el medio para comparar)
Respetá la identidad del rubro. Si "rendimiento_por_estilo" muestra que un estilo rinde
claramente más en esta cuenta, usalo más; igual probá de vez en cuando uno distinto para seguir aprendiendo."""


def _pedido_musica(elegir: bool) -> str:
    if not elegir:
        return 'La música ya está definida por el negocio: dejá "musica" vacío.'
    lista = "\n".join(f"- {nombre}: {desc}" for nombre, desc in musica.NOMBRES.items())
    return f"""Elegí el género de "musica" de fondo de cada video de esta lista:
{lista}
Que combine con el rubro, el estilo visual y la etapa: energía (pop, house, reggaetón, trap, funk) para
descubrimiento; cercanía (lo-fi, acústico, bossa, piano) para confianza; claridad y empuje (corporativo, tropical,
pop) para conversión. Un rubro premium pide bossa, piano o cinemático; uno joven, trap, reggaetón o chiptune.
No repitas el mismo género en dos videos del mismo lote."""


def _pedido_productos(ids: list[str] | None) -> str:
    if not ids:
        return ""
    nombres = [p["nombre"] for p in productos.listar() if p["id"] in ids]
    return (f"Este pedido es sobre estos productos del catálogo (ids {', '.join(ids)}: {', '.join(nombres)}). "
            "Mostralos en vitrina en las escenas centrales; si es un carrusel, una diapositiva por producto con "
            "una portada y un cierre.")


def _corregir_idioma(guiones: list[Guion], sistema: str, ubicacion: str) -> list[Guion]:
    """Si los guiones se escaparon del voseo (o usan palabras de otro país), se le pide al modelo que los
    corrija una vez, marcándole exactamente qué cambiar."""
    corregidos = idioma.corregir(Lote(guiones=guiones), sistema, ubicacion,
                                 texto=idioma.texto_de_guiones(guiones)).guiones
    if len(corregidos) != len(guiones):
        return guiones
    return corregidos


FORMATOS = ("video", "carrusel", "historia")
MAX_HASHTAGS = {"instagram": 8, "tiktok": 5}
_GENERICOS = {"love", "instagood", "reels", "reel", "viral", "fyp", "foryou", "parati", "fypシ", "tiktok", "instagram",
              "explore", "explorar", "trending", "follow", "like", "likes", "photooftheday"}


def ordenar_hashtags(texto: str, maximo: int) -> str:
    """Saca los hashtags del medio del texto y los deja juntos al final: sin repetir (sin importar mayúsculas),
    sin los genéricos que no traen a nadie, y como mucho `maximo`."""
    if not texto:
        return texto
    etiquetas, vistos = [], set()
    for h in re.findall(r"#[\wáéíóúüñÁÉÍÓÚÜÑ]+", texto):
        clave = h[1:].lower()
        if clave in vistos or clave in _GENERICOS:
            continue
        vistos.add(clave)
        etiquetas.append(h)
    cuerpo = re.sub(r"[ \t]*#[\wáéíóúüñÁÉÍÓÚÜÑ]+", "", texto)
    cuerpo = re.sub(r"[ \t]+\n", "\n", cuerpo).strip()
    return f"{cuerpo}\n\n{' '.join(etiquetas[:maximo])}".strip() if etiquetas else cuerpo


def sin_precios(texto: str) -> str:
    """Quita precios y descuentos de un texto de pantalla («Oxford Negro – $ 89.990 (19% off)» → «Oxford Negro»)."""
    limpio = re.sub(r"\(?\s*-?\d+\s?%\s*(off|de descuento|desc\.?)?\s*\)?", "", texto, flags=re.I)
    limpio = re.sub(r"(antes\s*)?\$\s?[\d.,]+", "", limpio, flags=re.I)
    limpio = re.sub(r"\s*[–—|·:,-]\s*$", "", re.sub(r"\s{2,}", " ", limpio)).strip(" –—-|·:,")
    # si no queda una frase (p. ej. «Antes $79.990, hoy $64.990» → «hoy»), mejor el texto original
    return limpio if len([w for w in limpio.split() if len(w) >= 3]) >= 2 else texto


# Partes de la estrategia que no hacen al guion (y alargan el pedido): colores, metas, calendario.
PARA_GUIONISTA_NO = {"paleta", "kpis", "plan_4_semanas", "videos_por_semana", "horarios_sugeridos"}
MAX_ESCENAS_HISTORIA = 4

PEDIDO_HISTORIA = """Son HISTORIAS de Instagram (no reels): video vertical corto, de 10 a 15 segundos, que ven sobre
todo los que ya te siguen. Reglas para historias:
- Exactamente 3 o 4 escenas: gancho directo, 1 o 2 escenas de contenido, cierre con UNA acción simple
  (respondé esta historia, mandanos un DM con una palabra, pasá por el local, link en la bio).
- Tono de día a día, cercano y urgente: novedad, oferta por tiempo limitado, detrás de escena, pregunta.
- Textos de pantalla muy cortos (máximo 8 palabras) y narración breve (una frase por escena).
- texto_instagram: una sola línea interna de referencia, sin hashtags (las historias no llevan caption).
- texto_tiktok: igual que texto_instagram (las historias no se publican en TikTok).
- Usá formato "historia"."""


PEDIDO_CARRUSEL = """Son CARRUSELES de imágenes (no videos): cada escena es una diapositiva y no hay voz en off.
En los textos decí «carrusel» o «posteo», nunca «reel» ni «video». Cerrá con guardar, compartir o escribir por DM.
En cada diapositiva, texto_pantalla es el título y narracion es el texto que se lee debajo (salvo en la portada):
1 o 2 frases, máximo 150 caracteres, que den la respuesta o el dato completo. Si la portada hace una pregunta,
alguna diapositiva tiene que responderla con claridad."""


def idear(cantidad: int = 3, tema: str = "", elegir_estilo: bool | None = None,
          productos_pedidos: list[str] | None = None, formato: str = "video") -> list[Guion]:
    if elegir_estilo is None:
        elegir_estilo = CONFIG.estilo_video == "auto"
    if not CONFIG.negocio:
        raise RuntimeError("No hay negocio activo")
    perfil = negocios.cargar_perfil(CONFIG.negocio)
    estrategia = negocios.cargar_estrategia(CONFIG.negocio)
    pieza = {"historia": "historias de Instagram", "carrusel": "carruseles"}.get(formato, "guiones de video")
    usados = _temas_usados()
    pedido = f"""Escribí {cantidad} {pieza} nuevos para este negocio.
{PEDIDO_HISTORIA if formato == "historia" else PEDIDO_CARRUSEL if formato == "carrusel" else ""}
{f"Tema pedido por el dueño: {tema}" if tema else "Elegí los temas vos, repartiendo entre pilares."}
Etapas del embudo: {_reparto(cantidad)}

<perfil>{perfil.model_dump_json()}</perfil>
<estrategia>{estrategia.model_dump_json(exclude=PARA_GUIONISTA_NO) if estrategia else "sin estrategia"}</estrategia>
<rendimiento>{_contexto_rendimiento()}</rendimiento>
<ya_usados>{json.dumps([f"{u['titulo']} ({u['estado']})" for u in usados[:40]], ensure_ascii=False)}</ya_usados>
<biblioteca>{json.dumps(biblioteca.para_guionista(), ensure_ascii=False) or "[]"}</biblioteca>
<catalogo>{json.dumps(productos.para_guionista(), ensure_ascii=False)}</catalogo>
{_pedido_productos(productos_pedidos)}

Si hay métricas, apoyate en lo que funcionó (formatos, temas, tipo de gancho) y evitá lo que rindió mal.
No repitas temas: cada guion tiene que tratar algo distinto de todo lo que está en <ya_usados> (en cola y
publicado) y de los otros guiones de este pedido, aunque cambies las palabras. Si ya hay uno de «errores al preparar
café», no hagas otro de errores al preparar café: buscá otro pilar, otra pregunta del público u otro producto.
Lo que más rindió se puede retomar, pero con un ángulo nuevo y diciéndolo en por_que_funciona.
El título es un nombre corto del tema, sin fechas ni números de archivo.
{_pedido_estilo(elegir_estilo)}
{_pedido_musica(CONFIG.musica not in musica.GENEROS and CONFIG.musica != "ninguna")}"""
    sistema = f"{SISTEMA_CREATIVO}\n\n{idioma.guia(perfil.ubicacion)}"
    guiones = ia.estructurado(sistema, pedido, Lote, esfuerzo="high", tarea="guiones").guiones
    if not tema:  # si el dueño pidió un tema puntual, se respeta aunque se parezca a otro
        guiones = _evitar_repetidos(guiones, sistema, pedido, usados)
    if CONFIG.revisar_calidad:  # antes del idioma: las correcciones también pasan por el control de voseo
        guiones = revisor.revisar(guiones, sistema, perfil, productos.para_guionista(), formato)
    revisados = guiones
    guiones = _corregir_idioma(guiones, sistema, perfil.ubicacion)
    guiones = [Guion.model_validate_json(idioma.arreglar_tildes(g.model_dump_json())) for g in guiones]
    for g in guiones:
        g.texto_instagram = ordenar_hashtags(g.texto_instagram, MAX_HASHTAGS["instagram"])
        g.texto_tiktok = ordenar_hashtags(g.texto_tiktok, MAX_HASHTAGS["tiktok"])
    for antes, despues in zip(revisados, guiones):  # el resultado de la revisión no viaja en el JSON
        despues._avisos, despues._correcciones = antes._avisos, antes._correcciones
    for g in guiones:
        if g.estilo not in video.DEFINICIONES:
            g.estilo = ""
        if g.musica not in musica.GENEROS:
            g.musica = ""
        if formato == "historia" and len(g.escenas) > MAX_ESCENAS_HISTORIA:
            g.escenas = g.escenas[:MAX_ESCENAS_HISTORIA - 1] + g.escenas[-1:]  # se conserva el cierre con la acción
    musica.variar(guiones, lambda g: g.etapa)  # nunca el mismo género dos veces en un lote
    disponibles = {i["archivo"] for i in biblioteca.listar()}
    con_foto = {p["id"] for p in productos.listar(incluir_agotados=False) if productos.recorte_de(p)}
    for g in guiones:
        for e in g.escenas:
            if e.medio not in disponibles:
                e.medio = ""  # el modelo no puede inventar archivos
            if e.producto and e.producto not in con_foto:
                e.producto = ""  # ni productos que no existen o no tienen foto recortada
            if e.producto:  # la vitrina ya muestra precio, descuento y talles: no repetirlos en el texto
                e.texto_pantalla = sin_precios(e.texto_pantalla)
    return guiones


def _proximos_horarios(cantidad: int) -> list[str]:
    """Reparte las piezas nuevas en los próximos horarios sugeridos que estén libres."""
    estrategia = negocios.cargar_estrategia(CONFIG.negocio)
    horarios = (estrategia.horarios_sugeridos if estrategia else None) or ["12:00", "19:00"]
    zona = ZoneInfo(CONFIG.zona_horaria)
    ocupados = {p.fecha[:13] for p in contenido.cola() if p.fecha}
    ahora = datetime.now(zona)
    salida: list[str] = []
    for dia in range(30):
        for h in sorted(horarios):
            try:
                hh, mm = (int(x) for x in h.split(":")[:2])
            except ValueError:
                continue
            momento = (ahora + timedelta(days=dia)).replace(hour=hh, minute=mm, second=0, microsecond=0)
            clave = momento.strftime("%Y-%m-%dT%H")
            if momento > ahora + timedelta(minutes=30) and clave not in ocupados:
                salida.append(momento.strftime("%Y-%m-%dT%H:%M"))
                ocupados.add(clave)
                if len(salida) == cantidad:
                    return salida
    return salida + [None] * (cantidad - len(salida))  # type: ignore[list-item]


def _datos_render() -> tuple[dict, str, str]:
    perfil = negocios.cargar_perfil(CONFIG.negocio)
    estrategia = negocios.cargar_estrategia(CONFIG.negocio)
    paleta = estrategia.paleta.model_dump() if estrategia else {
        "fondo": "#111827", "fondo_2": "#1F2937", "texto": "#F9FAFB", "acento": "#F59E0B"}
    usuario = perfil.usuario_instagram or perfil.usuario_tiktok or perfil.nombre
    if usuario and not usuario.startswith("@") and " " not in usuario:
        usuario = "@" + usuario
    return paleta, usuario, audio.voz_para(perfil.ubicacion)


def catalogo_para_render() -> dict:
    """Productos con foto recortada, listos para la vitrina: {id: {"producto": ..., "recorte": ruta}}."""
    salida = {}
    for p in productos.listar(incluir_agotados=False):
        recorte = productos.recorte_de(p)
        if recorte:
            salida[p["id"]] = {"producto": p, "recorte": recorte}
    return salida


def renderizar(carpeta, guion: Guion, formato: str, estilo: str) -> tuple[str, list[str]]:
    """Genera el video (o las diapositivas) de un guion en la carpeta de la pieza."""
    paleta, usuario, voz = _datos_render()
    catalogo = catalogo_para_render()
    datos = guion.model_dump()
    # la elegida para esta pieza (guionista o editor) > la fija del negocio > automática según estilo y etapa
    genero = guion.musica if guion.musica in musica.GENEROS else (
        CONFIG.musica if CONFIG.musica in musica.GENEROS or CONFIG.musica == "ninguna" else "")
    if formato == "carrusel":
        (carpeta / "video.mp4").unlink(missing_ok=True)
        video.renderizar_carrusel(datos, paleta, usuario, carpeta, estilo, biblioteca.carpeta(), catalogo)
        return "carrusel", ["instagram", "tiktok", "facebook"]
    for diapositiva in carpeta.glob("[0-9][0-9].png"):
        diapositiva.unlink()
    if formato == "historia":
        if len(datos["escenas"]) > MAX_ESCENAS_HISTORIA:
            datos["escenas"] = datos["escenas"][:MAX_ESCENAS_HISTORIA - 1] + datos["escenas"][-1:]
        video.renderizar_video(datos, paleta, usuario, carpeta / "video.mp4", voz=voz,
                               semilla=abs(hash(guion.titulo)) % 1000, estilo=estilo, biblioteca=biblioteca.carpeta(),
                               subtitulos=CONFIG.subtitulos, catalogo=catalogo, musica=genero)
        return "historia", ["instagram"]  # TikTok no permite publicar historias por API
    video.renderizar_video(datos, paleta, usuario, carpeta / "video.mp4", voz=voz,
                           semilla=abs(hash(guion.titulo)) % 1000, estilo=estilo, biblioteca=biblioteca.carpeta(),
                           subtitulos=CONFIG.subtitulos, catalogo=catalogo, musica=genero)
    return "reel", ["instagram", "tiktok", "youtube", "facebook"]


def _escribir_brief(carpeta, guion: Guion) -> None:
    nombres = {p["id"]: p["nombre"] for p in productos.listar()}
    guion_md = "\n".join(f"{i + 1}. [{e.tipo}] {e.texto_pantalla}" + (f" (fondo: {e.medio})" if e.medio else "")
                         + (f" (producto: {nombres.get(e.producto, e.producto)})" if e.producto else "")
                         + f"\n   Voz: {e.narracion}" for i, e in enumerate(guion.escenas))
    (carpeta / "brief.md").write_text(
        f"# {guion.titulo}\n\nPilar: {guion.pilar} · Etapa: {guion.etapa} · Formato: {guion.formato}\n\n"
        f"Por qué: {guion.por_que_funciona}\n\n## Guion\n{guion_md}\n", encoding="utf-8")


def producir(guion: Guion, formato: str = "video", fecha: str | None = None, estilo: str = "") -> str:
    """Renderiza un guion y lo deja en la cola. formato: 'video' (reel + TikTok), 'carrusel' o 'historia'."""
    if estilo not in video.ESTILOS:
        automatico = estilo == "auto" or (not estilo and CONFIG.estilo_video == "auto")
        estilo = (guion.estilo or "oscuro") if automatico else CONFIG.estilo_video
    estilo = estilo if estilo in video.ESTILOS else "oscuro"
    titulo = re.sub(r"^[\d\s_-]+", "", negocios.slug(guion.titulo)) or "pieza"  # sin fechas copiadas de otras piezas
    base = f"{datetime.now():%Y%m%d-%H%M%S}-{titulo[:30]}"
    nombre, n = base, 2
    while (CONFIG.carpeta("pendiente") / nombre).exists() or (CONFIG.carpeta("publicado") / nombre).exists():
        nombre, n = f"{base}-{n}", n + 1  # mismo título en el mismo segundo: no pisar otra pieza
    carpeta = CONFIG.carpeta("pendiente") / nombre
    carpeta.mkdir(parents=True)
    from . import fotos_libres
    fotos_libres.completar_escenas(guion)  # antes de renderizar: las escenas que pidieron foto libre
    try:
        tipo, plataformas = renderizar(carpeta, guion, formato, estilo)
    except Exception:
        import shutil
        shutil.rmtree(carpeta, ignore_errors=True)
        raise
    (carpeta / "post.json").write_text(json.dumps({
        "tipo": tipo, "plataformas": plataformas, "fecha": fecha, "etapa": guion.etapa,
        "texto_instagram": guion.texto_instagram, "texto_tiktok": guion.texto_tiktok,
        "generado_por_ia": True, "aprobado": False,
        "avisos": guion._avisos, "correcciones": guion._correcciones,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    (carpeta / "guion.json").write_text(json.dumps(
        {"guion": guion.model_dump(), "formato": formato, "estilo": estilo}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    _escribir_brief(carpeta, guion)
    return nombre


def cargar_guion(nombre: str) -> dict | None:
    archivo = CONFIG.carpeta("pendiente") / nombre / "guion.json"
    return json.loads(archivo.read_text(encoding="utf-8")) if archivo.exists() else None


def guardar_guion(nombre: str, guion: Guion, formato: str, estilo: str) -> None:
    carpeta = CONFIG.carpeta("pendiente") / nombre
    (carpeta / "guion.json").write_text(json.dumps(
        {"guion": guion.model_dump(), "formato": formato, "estilo": estilo}, ensure_ascii=False, indent=1),
        encoding="utf-8")


def regenerar(nombre: str) -> str:
    """Vuelve a generar una pieza de la cola a partir de su guion.json (después de editarlo en la web)."""
    datos = cargar_guion(nombre)
    if not datos:
        raise FileNotFoundError(f"La pieza '{nombre}' no tiene guion editable")
    carpeta = CONFIG.carpeta("pendiente") / nombre
    guion = Guion.model_validate(datos["guion"])
    estilo = datos.get("estilo") if datos.get("estilo") in video.ESTILOS else (guion.estilo or "oscuro")
    tipo, _ = renderizar(carpeta, guion, datos.get("formato", "video"), estilo)
    _escribir_brief(carpeta, guion)
    meta_ruta = carpeta / "post.json"
    meta = json.loads(meta_ruta.read_text(encoding="utf-8"))
    meta.update(tipo=tipo, aprobado=False)  # cambió el contenido: hay que volver a aprobarlo
    meta_ruta.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return nombre


def revisar_pieza(nombre: str) -> dict:
    """Pasa una pieza de la cola por la revisión de calidad (y el control de idioma). Si se corrigió algo, guarda el
    guion y vuelve a renderizar. Sirve para piezas viejas o para las que no se pudieron revisar al crearlas."""
    datos = cargar_guion(nombre)
    if not datos:
        raise FileNotFoundError(f"La pieza '{nombre}' no tiene guion editable")
    perfil = negocios.cargar_perfil(CONFIG.negocio)
    sistema = f"{SISTEMA_CREATIVO}\n\n{idioma.guia(perfil.ubicacion)}"
    formato = datos.get("formato", "video")
    original = Guion.model_validate(datos["guion"])
    revisado = revisor.revisar([original], sistema, perfil, productos.para_guionista(), formato)[0]
    final = _corregir_idioma([revisado], sistema, perfil.ubicacion)[0]
    final = Guion.model_validate_json(idioma.arreglar_tildes(final.model_dump_json()))
    cambio = final.model_dump() != original.model_dump()
    if cambio:
        guardar_guion(nombre, final, formato, datos.get("estilo", ""))
        regenerar(nombre)
    meta_ruta = CONFIG.carpeta("pendiente") / nombre / "post.json"
    meta = json.loads(meta_ruta.read_text(encoding="utf-8"))
    meta.update(avisos=revisado._avisos, correcciones=revisado._correcciones)
    if cambio:
        meta.update(texto_instagram=final.texto_instagram, texto_tiktok=final.texto_tiktok, aprobado=False)
    meta_ruta.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"cambio": cambio, "avisos": revisado._avisos, "correcciones": revisado._correcciones}


def crear(cantidad: int = 3, tema: str = "", formato: str = "video", mostrar=print, estilo: str = "",
          productos_pedidos: list[str] | None = None) -> list[str]:
    automatico = estilo == "auto" or (not estilo and CONFIG.estilo_video == "auto")
    guiones = idear(cantidad, tema, elegir_estilo=automatico, productos_pedidos=productos_pedidos, formato=formato)
    fechas = _proximos_horarios(len(guiones))
    creadas = []
    for guion, fecha in zip(guiones, fechas):
        mostrar(f"  > Renderizando «{guion.titulo}» ({formato}, programado {fecha or 'sin fecha'})...")
        creadas.append(producir(guion, formato, fecha, estilo))
    return creadas
