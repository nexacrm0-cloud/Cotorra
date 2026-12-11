"""Compara modelos (Ollama Cloud o Groq) en las tareas reales de Cotorra y genera un informe.

    .venv\\Scripts\\python scripts\\comparar_modelos.py                      # proveedor del .env, todos sus modelos
    .venv\\Scripts\\python scripts\\comparar_modelos.py --proveedor groq     # todos los modelos de Groq
    .venv\\Scripts\\python scripts\\comparar_modelos.py gemma4:31b beam       # solo algunos

Requiere la clave del proveedor en el .env (OLLAMA_API_KEY o GROQ_API_KEY). En Ollama cada modelo gasta del
orden de centavos de dólar; el plan gratis de Groq no cobra pero limita los tokens por minuto (va de a uno).
Cada modelo trabaja sobre su propio negocio de prueba (una zapatillería), en carpetas temporales:
no toca los negocios reales. Tareas:
  1. estrategia  (JSON largo con esquema)        3. agente  (usar herramientas y responder)
  2. guiones     (2 guiones de video + chequeos)  4. fotos   (describir una imagen; solo si el modelo ve)
Resultado: pruebas_modelos/<fecha>/informe.md y resultados.json (con los textos para revisar la calidad).
"""
from __future__ import annotations

import io
import json
import re
import sys
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import requests  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

from cotorra import config, idioma, negocios  # noqa: E402
from cotorra.negocios import Estrategia, Perfil  # noqa: E402

CONCURRENCIA = {"ollama": 3, "groq": 1}  # Ollama permite 3 pedidos a la vez; Groq gratis limita tokens/minuto
NO_CHAT = ("whisper", "orpheus", "guard", "tts", "playai", "distil", "compound")
SIN_HERRAMIENTAS = {"clef"}
CON_VISION_GROQ = {"qwen/qwen3.8-27b", "meta-models/muse-spark-open"}
CON_VISION = {"glm-5.3-flash", "kimi-k3", "minimax-m3", "clef", "hy4", "mistral-large-4", "gemma4", "muse-spark-open",
              "mimo-v2.6-pro", "kimi-k3.1-pro", "minimax-m3.1-flash", "kimi-k2.7-code", "deepseek-v4.1-flash",
              "mimo-v2.6-flash", "inkling-2-small"}

PERFIL = Perfil(
    nombre="Pisada Urbana", nicho="zapatillería urbana", ubicacion="Córdoba, Argentina",
    descripcion="Zapatillas urbanas y de running de marcas nacionales, con envíos a todo el país y cambio de talle gratis.",
    publico="Jóvenes de 18 a 35 que compran por Instagram", tono="cercano, con humor, voseo",
    usuario_instagram="@pisada.urbana", objetivos=["alcance", "ventas"],
    situacion="Tengo 3.200 seguidores, los reels hacen 400 vistas y vendo poco por redes; casi todo es por el local.")

ESTRATEGIA_BASE = {
    "diagnostico": "Hay poco alcance: primero llegar a gente nueva y después convertir.", "objetivo_principal": "alcance",
    "resumen_negocio": "Zapatillería urbana con envíos a todo el país.", "publico_objetivo": "Jóvenes de 18 a 35.",
    "propuesta_de_valor": "Cambio de talle gratis y envío rápido.", "tono": "Cercano, con humor y voseo.",
    "mezcla": [{"etapa": "descubrimiento", "porcentaje": 60, "para_que": "Llegar a gente nueva"},
               {"etapa": "confianza", "porcentaje": 25, "para_que": "Mostrar calidad"},
               {"etapa": "conversion", "porcentaje": 15, "para_que": "Vender"}],
    "pilares": [{"nombre": "Cómo combinarlas", "etapa": "descubrimiento", "objetivo": "Atraer",
                 "ideas_ejemplo": ["3 outfits con zapatillas blancas"]},
                {"nombre": "Lanzamientos", "etapa": "conversion", "objetivo": "Vender", "ideas_ejemplo": ["Nuevo modelo"]}],
    "formatos_recomendados": ["tips", "errores"], "llamados_a_la_accion": ["Guardalo", "Escribinos ZAPA por DM"],
    "kpis": [{"metrica": "vistas_promedio", "meta": "+40%", "por_que": "Medir alcance"}],
    "plan_4_semanas": [{"semana": 1, "foco": "Outfits", "acciones": ["3 videos de combinaciones"]}],
    "palabras_si": ["zapas", "outfit"], "palabras_no": ["barato"], "hashtags": ["#zapatillas", "#cordoba"],
    "paleta": {"fondo": "#101828", "fondo_2": "#1D2B53", "texto": "#F8FAFC", "acento": "#FF7A1A"},
    "videos_por_semana": 4, "horarios_sugeridos": ["13:00", "20:00"]}

PRODUCTO = {"nombre": "Runner Nube Blanca", "precio": "89.990", "precio_anterior": "119.990", "talles": "38, 39, 40, 41, 42",
            "colores": "blanco", "etiqueta": "oferta", "descripcion": "Capellada de malla, suela de goma liviana."}

PEDIDO_AGENTE = ("Usá las herramientas para consultar la cola de contenido y la estrategia del negocio. Después "
                 "respondeme en dos o tres frases: cuántas piezas hay en la cola y cuál es el objetivo principal. "
                 "No crees contenido ni publiques nada.")


def zapatilla_de_prueba() -> bytes:
    img = Image.new("RGB", (1400, 1000), (226, 228, 232))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((230, 640, 1220, 720), radius=40, fill=(245, 245, 245))
    d.rectangle((230, 690, 1220, 720), fill=(40, 40, 46))
    d.polygon([(260, 650), (330, 420), (560, 340), (760, 380), (980, 520), (1200, 560), (1215, 650)], fill=(252, 252, 252))
    d.polygon([(560, 340), (640, 260), (760, 300), (760, 380)], fill=(250, 250, 250))
    d.polygon([(420, 520), (700, 470), (860, 600), (480, 610)], fill=(242, 140, 60))
    for i in range(6):
        d.line((600 + i * 40, 390 + i * 18, 640 + i * 40, 360 + i * 18), fill=(40, 40, 46), width=8)
    salida = io.BytesIO()
    img.filter(ImageFilter.GaussianBlur(0.8)).save(salida, format="JPEG", quality=90)
    return salida.getvalue()


def modelos_groq() -> list[str]:
    from cotorra.config import CONFIG
    from cotorra.oauth import ajuste
    respuesta = requests.get(f"{CONFIG.groq_url.rstrip('/')}/models", timeout=30,
                             headers={"Authorization": f"Bearer {ajuste('GROQ_API_KEY')}"})
    respuesta.raise_for_status()
    nombres = [m["id"] for m in respuesta.json()["data"] if m.get("active", True)]
    return sorted(n for n in nombres if not any(x in n.lower() for x in NO_CHAT))


def modelos_en_la_nube() -> list[str]:
    nombres = [m.get("name") or m.get("model") for m in requests.get("https://ollama.com/api/tags", timeout=30).json()["models"]]
    bases = set(nombres)
    # versiones fechadas (deepseek-v4.1-flash:1017) duplican al modelo base: se prueba solo el base
    # clef es un modelo "de decisión": no responde por el chat normal, no sirve para Cotorra
    return sorted(n for n in nombres if not (":" in n and n.split(":")[0] in bases and not n.startswith("gpt-oss"))
                  and not n.startswith("clef"))


# ------------------------------------------------------------------ chequeos automáticos de los guiones

VOSEO = re.compile(r"\b(vos|tenés|querés|podés|sabés|mirá|guardalo|probá|escribinos|compartilo|seguinos|elegí|"
                   r"fijate|animate|contanos|decinos|hacé|usá|sumate|aprovechá|llevate|pedí|pasá)\b", re.I)
EMOJI = re.compile(r"[\U00010000-\U0010FFFF☀-➿]")


def revisar_guiones(guiones: list[dict]) -> dict:
    escenas = [e for g in guiones for e in g["escenas"]]
    textos = " ".join(e["texto_pantalla"] + " " + e["narracion"] for e in escenas)
    captions = " ".join(g["texto_instagram"] + " " + g["texto_tiktok"] for g in guiones)
    precios = set(re.findall(r"\$\s?[\d.]+", textos + " " + captions))
    precios_inventados = sorted(p for p in precios if re.sub(r"\D", "", p) not in {"89990", "119990"})
    chequeos = {
        "escenas_4_a_7": all(4 <= len(g["escenas"]) <= 7 for g in guiones),
        "texto_corto": sum(len(e["texto_pantalla"].split()) <= 12 for e in escenas) / max(1, len(escenas)) >= 0.9,
        "voseo": len(VOSEO.findall(textos + " " + captions)) >= 2,
        "sin_tuteo": not idioma.problemas(idioma.texto_de_guiones(guiones), "Córdoba, Argentina"),
        "sin_emojis_en_pantalla": not any(EMOJI.search(e["texto_pantalla"]) for e in escenas),
        "hashtags": all("#" in g["texto_instagram"] for g in guiones),
        "sin_precios_inventados": not precios_inventados,
        "gancho_primero": all(g["escenas"][0]["tipo"] == "gancho" for g in guiones),
    }
    return {"chequeos": chequeos, "puntos": sum(chequeos.values()), "de": len(chequeos),
            "precios_inventados": precios_inventados,
            "idioma": idioma.problemas(idioma.texto_de_guiones(guiones), "Córdoba, Argentina")}


# ------------------------------------------------------------------ prueba de un modelo

def probar(modelo: str, carpeta_base: Path, foto: bytes, proveedor: str = "ollama") -> dict:
    from cotorra import agente, biblioteca, creativo, db, ia, productos
    from cotorra.config import CONFIG

    slug = negocios.slug(modelo.replace(":", "-"))
    (carpeta_base / slug).mkdir(parents=True, exist_ok=True)
    negocios.guardar_perfil(slug, PERFIL)
    negocios.guardar_estrategia(slug, PERFIL, Estrategia.model_validate(ESTRATEGIA_BASE), "base de la prueba")
    config.activar(slug)
    for campo in ("modelo", "modelo_agente", "modelo_vision"):
        setattr(CONFIG, campo, modelo)
    CONFIG.proveedor, CONFIG.voz = proveedor, "ninguna"
    productos.guardar(PRODUCTO)
    base = modelo.split(":")[0] if not modelo.startswith("gpt-oss") else modelo
    resultado: dict = {"modelo": modelo, "precio": ia.PRECIOS.get(modelo) or ia.PRECIOS.get(base), "tareas": {}}

    def tarea(nombre: str, funcion):
        inicio = time.time()
        try:
            salida = funcion()
            resultado["tareas"][nombre] = {"ok": True, "segundos": round(time.time() - inicio, 1), **salida}
        except Exception as e:  # noqa: BLE001 - un modelo que falla no frena al resto
            resultado["tareas"][nombre] = {"ok": False, "segundos": round(time.time() - inicio, 1),
                                           "error": f"{type(e).__name__}: {str(e)[:300]}"}
            if not isinstance(e, ia.ErrorIA):
                resultado["tareas"][nombre]["detalle"] = traceback.format_exc()[-800:]

    def estrategia():
        e = negocios.generar_estrategia(PERFIL)
        return {"diagnostico": e.diagnostico, "pilares": [p.nombre for p in e.pilares],
                "ctas": e.llamados_a_la_accion, "objetivo": e.objetivo_principal}

    def guiones():
        lote = creativo.idear(2)
        datos = [g.model_dump() for g in lote]
        return {"revision": revisar_guiones(datos), "guiones": datos}

    def agente_herramientas():
        usadas = []
        texto = agente.ejecutar(PEDIDO_AGENTE, mostrar=lambda linea: usadas.append(linea.strip()))
        nombres = [re.match(r"→ (\w+)", u).group(1) for u in usadas if re.match(r"→ (\w+)", u)]
        return {"herramientas": nombres, "respuesta": texto[:800],
                "uso_correcto": "ver_cola" in nombres and any(n in nombres for n in ("ver_negocio", "ver_diagnostico"))
                                and "crear_contenido" not in nombres and "publicar" not in nombres and bool(texto)}

    def fotos():
        item = biblioteca.agregar("zapatilla.jpg", foto)
        texto = biblioteca.describir(item["archivo"])
        return {"descripcion": texto, "reconoce": bool(re.search(r"zapat|calzado|tenis|sneaker", texto, re.I))}

    tarea("estrategia", estrategia)
    tarea("guiones", guiones)
    if base not in SIN_HERRAMIENTAS:
        tarea("agente", agente_herramientas)
    if (modelo in CON_VISION_GROQ) if proveedor == "groq" else (base in CON_VISION):
        tarea("fotos", fotos)

    uso = db.uso_del_mes()
    resultado["uso"] = {"llamadas": uso["llamadas"], "tokens_entrada": uso["tokens_entrada"],
                        "tokens_salida": uso["tokens_salida"], "costo_usd": uso["costo_usd"],
                        "intentos_por_tarea": {f["tarea"]: f["llamadas"] for f in uso["detalle"]}}
    return resultado


def puntaje(r: dict) -> float:
    """Calidad automática (0-10): tareas que salen bien, al primer intento, y chequeos de los guiones."""
    t = r["tareas"]
    puntos, maximo = 0.0, 0.0
    for nombre, peso in (("estrategia", 2), ("guiones", 3), ("agente", 3), ("fotos", 1)):
        if nombre not in t:
            continue
        maximo += peso
        if t[nombre]["ok"]:
            puntos += peso * 0.6
            if nombre == "guiones":
                rev = t[nombre]["revision"]
                puntos += peso * 0.4 * rev["puntos"] / rev["de"]
            elif nombre == "agente":
                puntos += peso * 0.4 * t[nombre]["uso_correcto"]
            elif nombre == "fotos":
                puntos += peso * 0.4 * t[nombre]["reconoce"]
            else:
                puntos += peso * 0.4
    intentos = r["uso"]["intentos_por_tarea"]
    extra = max(0, intentos.get("estrategia", 1) - 1) + max(0, intentos.get("guiones", 1) - 1)
    return round(10 * puntos / maximo - 0.5 * extra, 1) if maximo else 0.0


def informe(resultados: list[dict], carpeta: Path) -> Path:
    filas = sorted(resultados, key=lambda r: (-puntaje(r), r["uso"]["costo_usd"]))
    lineas = [f"# Comparación de modelos — {datetime.now():%Y-%m-%d %H:%M}", "",
              "Puntaje automático 0-10: tareas que salen bien, al primer intento y chequeos de calidad de los guiones",
              "(voseo, texto corto, sin emojis, hashtags, sin precios inventados). La calidad de redacción se juzga",
              "leyendo los textos de resultados.json.", "",
              "| Modelo | Puntaje | Estrategia | Guiones (chequeos) | Agente | Fotos | Segundos | Tokens ent/sal | Costo prueba (USD) |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in filas:
        t, u = r["tareas"], r["uso"]
        intentos = u["intentos_por_tarea"]

        def celda(nombre, detalle=""):
            if nombre not in t:
                return "—"
            if not t[nombre]["ok"]:
                return "❌"
            return "✅" + (f" ({intentos.get(nombre, 1)} int.)" if intentos.get(nombre, 1) > 1 else "") + detalle

        g = t.get("guiones", {})
        chequeos = f" {g['revision']['puntos']}/{g['revision']['de']}" if g.get("ok") else ""
        agente_ok = ("✅" if t["agente"].get("uso_correcto") else "⚠️") if t.get("agente", {}).get("ok") else celda("agente")
        fotos_ok = ("✅" if t["fotos"].get("reconoce") else "⚠️") if t.get("fotos", {}).get("ok") else celda("fotos")
        segundos = round(sum(x["segundos"] for x in t.values()))
        lineas.append(f"| `{r['modelo']}` | **{puntaje(r)}** | {celda('estrategia')} | {celda('guiones', chequeos)} | "
                      f"{agente_ok} | {fotos_ok} | {segundos} | {u['tokens_entrada']:,} / {u['tokens_salida']:,} | "
                      f"{u['costo_usd']:.4f} |".replace(",", "."))
    lineas += ["", "## Errores", ""]
    for r in filas:
        for nombre, t in r["tareas"].items():
            if not t["ok"]:
                lineas.append(f"- `{r['modelo']}` · {nombre}: {t['error']}")
    lineas += ["", f"Costo total de la prueba: US$ {sum(r['uso']['costo_usd'] for r in resultados):.4f}"]
    ruta = carpeta / "informe.md"
    ruta.write_text("\n".join(lineas), encoding="utf-8")
    return ruta


def main() -> None:
    from cotorra import ia
    from cotorra.oauth import ajuste
    argumentos = sys.argv[1:]
    proveedor = ia.proveedor()
    if "--proveedor" in argumentos:
        i = argumentos.index("--proveedor")
        proveedor = argumentos[i + 1]
        del argumentos[i:i + 2]
    if proveedor not in ("ollama", "groq"):
        sys.exit("El comparador es para --proveedor ollama o groq.")
    clave = {"ollama": "OLLAMA_API_KEY", "groq": "GROQ_API_KEY"}[proveedor]
    if not ajuste(clave):
        sys.exit(f"Falta {clave} en el .env")
    modelos = argumentos or (modelos_groq() if proveedor == "groq" else modelos_en_la_nube())
    print(f"Probando {len(modelos)} modelo(s) de {proveedor}: {', '.join(modelos)}")
    temporal = Path(tempfile.mkdtemp(prefix="cotorra-modelos-"))
    config.CARPETA_NEGOCIOS = temporal
    negocios.CARPETA_NEGOCIOS = temporal
    foto = zapatilla_de_prueba()
    salida = RAIZ / "pruebas_modelos" / f"{datetime.now():%Y%m%d-%H%M}-{proveedor}"
    salida.mkdir(parents=True, exist_ok=True)
    resultados = []
    with ThreadPoolExecutor(max_workers=CONCURRENCIA[proveedor]) as pool:
        futuros = {pool.submit(probar, m, temporal, foto, proveedor): m for m in modelos}
        for futuro in as_completed(futuros):
            m = futuros[futuro]
            try:
                r = futuro.result()
            except Exception as e:  # noqa: BLE001
                r = {"modelo": m, "precio": None, "tareas": {"estrategia": {"ok": False, "segundos": 0, "error": str(e)}},
                     "uso": {"llamadas": 0, "tokens_entrada": 0, "tokens_salida": 0, "costo_usd": 0.0, "intentos_por_tarea": {}}}
            resultados.append(r)
            estados = " ".join(f"{k}:{'ok' if v['ok'] else 'X'}" for k, v in r["tareas"].items())
            print(f"[{len(resultados)}/{len(modelos)}] {m}: {estados} · US$ {r['uso']['costo_usd']:.4f}", flush=True)
            (salida / "resultados.json").write_text(json.dumps(resultados, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nInforme: {informe(resultados, salida)}")


if __name__ == "__main__":
    main()
