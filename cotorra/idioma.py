"""Variedad de español según el país del negocio: instrucciones para el modelo y detector de errores.

Los modelos abiertos tienden a escribir en español "neutro" (tú) aunque se les pida voseo. Para negocios de
Argentina y Uruguay, Cotorra le da al modelo una guía concreta y después revisa los textos: si encuentra tuteo o
palabras de otros países, le pide que los corrija.
"""
from __future__ import annotations

import re

VOSEO_PAISES = ("argentin", "uruguay", "buenos aires", "córdoba", "cordoba", "rosario", "mendoza", "montevideo",
                "la plata", "mar del plata", "tucumán", "tucuman", "salta", "neuquén", "neuquen")
ESPANA = ("españa", "espana", "madrid", "barcelona", "valencia", "sevilla", "bilbao", "málaga", "malaga")

# Formas de tú (tuteo) frecuentes en textos de marketing, con su equivalente en voseo.
TUTEO_A_VOSEO = {
    "tienes": "tenés", "puedes": "podés", "quieres": "querés", "sabes": "sabés", "eres": "sos", "vienes": "venís",
    "haces": "hacés", "dices": "decís", "sigues": "seguís", "piensas": "pensás", "buscas": "buscás",
    "necesitas": "necesitás", "obtienes": "obtenés", "prefieres": "preferís", "encuentras": "encontrás",
    "descubres": "descubrís", "compras": "comprás", "pruebas": "probás", "eliges": "elegís", "imaginas": "imaginás",
    "mira": "mirá", "compra": "comprá", "guarda": "guardá", "sigue": "seguí", "combina": "combiná",
    "prueba": "probá", "elige": "elegí", "descubre": "descubrí", "comparte": "compartí", "escribe": "escribí",
    "evita": "evitá", "aprovecha": "aprovechá", "investiga": "investigá", "visita": "visitá", "pide": "pedí",
    "suma": "sumá", "usa": "usá", "cuenta": "contá", "piensa": "pensá", "aprende": "aprendé", "elígelo": "elegilo",
    "síguenos": "seguinos", "escríbenos": "escribinos", "cuéntanos": "contanos", "guárdalo": "guardalo",
    "compártelo": "compartilo", "pruébalo": "probalo", "únete": "sumate", "etiquétanos": "etiquetanos",
    "mándanos": "mandanos", "pídelo": "pedilo", "pon": "poné", "haz": "hacé", "ven": "vení", "ten": "tené",
    "vosotros": "ustedes", "tenéis": "tienen", "podéis": "pueden", "queréis": "quieren",
}
# Palabras de otros países que en el Río de la Plata suenan raras, con la que se usa allá.
VOCABULARIO_RIOPLATENSE = {
    "playera": "remera", "playeras": "remeras",
    "chaqueta": "campera", "chaquetas": "camperas", "jersey": "buzo", "sudadera": "buzo", "chamarra": "campera",
    "coche": "auto", "carro": "auto", "ordenador": "computadora", "móvil": "celular", "movil": "celular",
    "vale": "dale", "guay": "copado", "chido": "copado", "padre": "genial", "bacano": "copado",
    "pastel": "torta", "pasteles": "tortas", "frijoles": "porotos", "aguacate": "palta",
    "talla": "talle", "tallas": "talles", "calcetín": "media", "calcetines": "medias", "calcetin": "media",
    "bañador": "malla", "falda": "pollera", "faldas": "polleras",
    "grifo": "canilla", "nevera": "heladera", "zumo": "jugo", "gafas": "anteojos",
    "fresa": "frutilla", "fresas": "frutillas", "piña": "ananá", "maíz": "choclo", "cacahuate": "maní",
}
# Palabras que también son correctas en otro sentido: solo cuentan al empezar una frase (ahí sí son órdenes).
# Los imperativos de «tú» sin pronombre (mira, usa, evita, elige...) se escriben igual que la 3.ª persona
# («la crema evita grietas»), así que entran todos acá.
_AMBIGUAS = {"padre", "vale", "pastel", "pasteles", "piña", "compras", "pruebas", "ten", "ven"} | {
    t for t in TUTEO_A_VOSEO if re.fullmatch(r"[a-zñ]+[ae]", t)}


def region(ubicacion: str) -> str:
    texto = (ubicacion or "").lower()
    if any(p in texto for p in ESPANA):
        return "espana"
    if not texto or any(p in texto for p in VOSEO_PAISES):
        return "voseo"  # sin ubicación se asume el mercado principal de Cotorra (Argentina)
    return "tuteo"


def guia(ubicacion: str) -> str:
    r = region(ubicacion)
    if r == "voseo":
        ejemplos = ", ".join(f"{v} (no «{t}»)" for t, v in list(TUTEO_A_VOSEO.items())[:24])
        palabras = ", ".join(f"{v} (no «{t}»)" for t, v in list(VOCABULARIO_RIOPLATENSE.items())[:14])
        return f"""IDIOMA (obligatorio en TODOS los textos: pantalla, voz en off, captions, hashtags y CTA):
- Español rioplatense con VOSEO, como habla la gente en Argentina y Uruguay. Nunca «tú» ni «vosotros».
- Verbos en voseo: {ejemplos}.
- Imperativos con tilde en la última sílaba y pronombres pegados sin tilde: guardalo, compartilo, seguinos,
  escribinos, contanos, probalo, sumate, animate, fijate.
- Para varias personas usá «ustedes» (no «vosotros»). El voseo es solo para «vos»: con «la mayoría», «muchos»
  o «la gente» el verbo va en tercera persona («la mayoría comete», no «la mayoría cometés»).
- Vocabulario de Argentina: {palabras}.
- Ropa y calzado: talle o número (nunca «talla»), medias, remera, campera, buzo, pollera, malla, zapatillas.
- Tono natural, como un local que le habla a sus clientes; nada de español «neutro» de doblaje."""
    if r == "espana":
        return """IDIOMA: español de España (tú para una persona, vosotros para varias), con vocabulario de España
(móvil, ordenador, coche, zumo). Nada de voseo ni de regionalismos latinoamericanos."""
    return """IDIOMA: español latinoamericano con «tú» (sin voseo ni «vosotros»), con el vocabulario del país del
negocio. Tono natural y cercano."""


# Primera palabra de la frase en voseo imperativo (probá, descubrí, guardá) y, más adelante, «y» + palabra en -a/-e
# seguida de un determinante: ahí la palabra es un verbo en tuteo («y mejora tu taza», «y prueba el café»).
_ORDEN_Y_TUTEO = re.compile(r"^\s*[a-zñ]+[áéí]\b[^.]*?\by ([a-zñ]{3,}[ae]) (?:tu|tus|el|la|los|las|un|una|este|esta|"
                            r"estos|estas|lo|le|les|nos|me|te)\b")
_NO_VERBOS = {"nada", "toda", "todo", "esta", "este", "otra", "otre", "nunca", "siempre", "ahora", "mañana", "tarde",
              "noche", "luego", "entre", "sobre", "desde", "hasta", "contra", "para", "como", "donde", "mientras",
              "cada", "toda", "media", "tanta", "mucha", "poca", "nuestra", "nuestre", "vuestra", "aquella", "misma",
              # verbos que al empezar una frase suelen ir en 3.ª persona con el sujeto implícito («Hace la diferencia»)
              "hace", "sabe", "pasa", "queda", "viene", "tiene", "cuesta", "parece", "existe", "importa", "falta",
              "sobra", "basta", "depende", "llega", "sale", "entra", "cambia", "cuenta", "vale", "resulta", "suena"}
# Frase que arranca con un verbo en -a/-e seguido de un determinante: orden en tuteo («Mide la temperatura»,
# «Pone el agua»). En voseo va con tilde al final: medí, poné.
_INICIO_TUTEO = re.compile(r"^\s*([a-zñ]{3,}[ae]) (?:tu|tus|el|la|los|las|un|una|este|esta|estos|estas|lo|le|les|"
                           r"nos|me|te)\b")


def _orden_en_tuteo(verbo: str) -> str:
    """No se adivina la forma (mide → medí, muele → molé): se explica la regla y el modelo la aplica."""
    if verbo.endswith("a"):
        return f"«{verbo}» → «{verbo[:-1]}á» (orden en voseo)"
    return (f"«{verbo}» es una orden en tuteo: pasala a voseo, que sale del infinitivo sin la r y con tilde "
            "(medir → medí, moler → molé, poner → poné, elegir → elegí)")


def problemas(texto: str, ubicacion: str) -> list[str]:
    """Para negocios con voseo: formas de tuteo y palabras de otros países encontradas (sin repetir)."""
    if region(ubicacion) != "voseo" or not texto:
        return []
    encontrados = []
    for palabra in re.findall(r"[a-záéíóúüñ]+", texto.lower()):
        if palabra in _AMBIGUAS:
            continue
        if palabra in TUTEO_A_VOSEO:
            encontrados.append(f"«{palabra}» → «{TUTEO_A_VOSEO[palabra]}»")
        elif palabra in VOCABULARIO_RIOPLATENSE:
            encontrados.append(f"«{palabra}» → «{VOCABULARIO_RIOPLATENSE[palabra]}»")
    # imperativos ambiguos solo cuentan al inicio de una frase (ahí sí son órdenes: «Mira esto», «Guarda el post»)
    for frase in re.split(r"[.!?¡¿\n\"«»:;]", texto):
        primera = re.findall(r"[a-záéíóúüñ]+", frase.lower())[:1]
        if primera and primera[0] in _AMBIGUAS and primera[0] in TUTEO_A_VOSEO:
            encontrados.append(f"«{primera[0]}» → «{TUTEO_A_VOSEO[primera[0]]}»")
        inicio = _INICIO_TUTEO.match(frase.lower())
        if inicio and inicio.group(1) not in _NO_VERBOS and inicio.group(1) not in TUTEO_A_VOSEO:
            verbo = inicio.group(1)
            encontrados.append(_orden_en_tuteo(verbo))
        # orden en voseo + «y» + verbo en tuteo: «Descubrí la guía y mejora tu taza» (debería ser «mejorá»)
        for m in _ORDEN_Y_TUTEO.finditer(frase.lower()):
            verbo = m.group(1)
            if verbo in TUTEO_A_VOSEO:
                encontrados.append(f"«{verbo}» → «{TUTEO_A_VOSEO[verbo]}»")
            elif verbo not in _NO_VERBOS:
                encontrados.append(_orden_en_tuteo(verbo))
    vistos, salida = set(), []
    for e in encontrados:
        if e not in vistos:
            vistos.add(e)
            salida.append(e)
    return salida


def corregir(objeto, sistema: str, ubicacion: str, tarea: str = "correccion_idioma", texto: str | None = None):
    """Si los textos de una respuesta (guiones, estrategia...) se escaparon del voseo o usan palabras de otro país,
    se le pide al modelo una vez que la corrija, marcándole exactamente qué cambiar. Si falla, queda la original."""
    from . import ia
    errores = problemas(texto if texto is not None else objeto.model_dump_json(), ubicacion)
    if not errores:
        return objeto
    pedido = ("Este contenido está bien, pero tiene errores de idioma para el público del negocio. Corregí SOLO "
              f"esto, sin cambiar el contenido, los datos ni la estructura: {'; '.join(errores)}. Revisá también "
              "cualquier otra forma parecida. Ojo: el voseo es solo para «vos»; con «la crema», «la gente» o "
              "«muchos» el verbo va en tercera persona («la crema evita», no «la crema evitá»). Devolvé el mismo "
              "objeto completo, corregido.\n\n" + objeto.model_dump_json())
    try:
        return ia.estructurado(sistema, pedido, type(objeto), esfuerzo="low", tarea=tarea)
    except ia.ErrorIA:
        return objeto


# Imperativo de voseo + un solo pronombre: es palabra grave terminada en vocal, va sin tilde
# («compartilo», «probala», «decile», «dale»; no «compartílo»). Con dos pronombres sí lleva («probátelo»).
_TILDE_ENCLITICO = re.compile(r"\b([a-zñ]+)([áéí])(lo|la|los|las|le|les|me|te|nos|se)\b", re.IGNORECASE)
_SIN_TILDE = str.maketrans("áéíÁÉÍ", "aeiAEI")


def arreglar_tildes(texto: str) -> str:
    def cambio(m: re.Match) -> str:
        if re.search(r"[áéíóú]", m.group(1), re.IGNORECASE):
            return m.group(0)
        return m.group(1) + m.group(2).translate(_SIN_TILDE) + m.group(3)
    return _TILDE_ENCLITICO.sub(cambio, texto)


def ubicacion_negocio() -> str:
    from .config import CONFIG
    if not CONFIG.negocio:
        return ""
    from . import negocios
    try:
        return negocios.cargar_perfil(CONFIG.negocio).ubicacion
    except FileNotFoundError:
        return ""


def texto_de_guiones(guiones: list) -> str:
    """Todo lo que el público va a leer o escuchar de un lote de guiones, para revisarlo."""
    partes = []
    for g in guiones:
        datos = g if isinstance(g, dict) else g.model_dump()
        for e in datos["escenas"]:
            partes += [e["texto_pantalla"] + ".", e["narracion"]]
        partes += [datos["texto_instagram"], datos["texto_tiktok"]]
    return "\n".join(partes)


# Lenguaje inclusivo escrito (much@s, todxs, chicos/as): la voz lo lee literal («much arroba s»). Para narrar se
# pasa a la forma que se dice en voz alta. Los @usuario y los emails no se tocan.
_INCLUSIVO = [
    (re.compile(r"(?<=[a-záéíóúñ])@s(?![\w@])", re.I), "os"),
    (re.compile(r"(?<=[a-záéíóúñ])@(?![\w@]|\.\w)", re.I), "o"),
    (re.compile(r"\b([a-záéíóúñ]+)xs\b", re.I), r"\1os"),
    (re.compile(r"\blxs\b", re.I), "los"),
    (re.compile(r"\b([a-záéíóúñ]+os)/as\b", re.I), r"\1"),
    (re.compile(r"\b([a-záéíóúñ]+o)/a\b", re.I), r"\1"),
]


def para_voz(texto: str) -> str:
    """Texto listo para la voz en off: sin formas de lenguaje inclusivo que el narrador lee letra por letra."""
    for patron, reemplazo in _INCLUSIVO:
        texto = patron.sub(reemplazo, texto)
    return texto

