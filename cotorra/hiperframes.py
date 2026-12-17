"""Estilo «Cine»: el video se arma como una composición HTML y lo renderiza HyperFrames (HTML + GSAP → MP4).

Cotorra calcula todo lo de siempre (tiempos de cada escena, voz en off, música, subtítulos palabra por palabra) y
acá solo cambia quién dibuja: en vez de Pillow cuadro por cuadro, una página con animaciones GSAP que HyperFrames
captura con Chrome sin ventana. Da movimiento más fluido (máscaras, desenfoques, tipografía con aire de título).

Necesita Node.js (npx) y Chrome/Chromium. Si no están o el render falla, video.py vuelve al motor propio.
HyperFrames es Apache-2.0; GSAP se usa con su licencia estándar sin cargo (se carga del CDN al renderizar).
"""
from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

VERSION = "0.10.45"  # versión fija: renders reproducibles
GSAP = "https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"
FUENTES = Path(__file__).parent / "web" / "static" / "fuentes"
LATIN = "U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+2000-206F, U+20AC, U+2122, U+2212"
LATIN_EXT = "U+0100-02AF, U+0304, U+0308, U+0329, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C0"


def _npx() -> str | None:
    return shutil.which("npx") or shutil.which("npx.cmd")


def _cli() -> list[str] | None:
    """La CLI instalada (imagen de Docker) o, si no, npx con la versión fija (la baja la primera vez)."""
    instalada = shutil.which("hyperframes")
    if instalada:
        return [instalada]
    npx = _npx()
    return [npx, "--yes", f"hyperframes@{VERSION}"] if npx else None


@lru_cache(maxsize=1)
def disponible() -> bool:
    """Hay Node y la CLI de HyperFrames responde (la primera vez npx la descarga)."""
    cli = _cli()
    if not cli:
        return False
    try:
        r = subprocess.run([*cli, "--version"], capture_output=True, text=True, timeout=300)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _e(texto: str) -> str:
    return html.escape(texto, quote=True)


_HEX = re.compile(r"#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})")


def _color(valor, defecto: str) -> str:
    """Un color hex válido (#rrggbb) o el de respaldo: nunca texto libre dentro del CSS."""
    m = _HEX.fullmatch(str(valor or "").strip())
    if not m:
        return defecto
    c = m.group(1)
    return "#" + ("".join(x * 2 for x in c) if len(c) == 3 else c).lower()


def _palabras(texto: str, destacado: list[str], normal) -> str:
    marcadas = {normal(w) for frase in destacado for w in frase.split()}
    piezas = []
    for w in texto.split():
        clase = "w d" if normal(w) in marcadas else "w"
        marca = '<span class="marca"></span>' if clase == "w d" else ""
        piezas.append(f'<span class="{clase}">{marca}<span class="i">{_e(w)}</span></span>')
    return " ".join(piezas)


def _tamano_titulo(texto: str, tipo: str) -> int:
    n = len(texto.split())
    base = 168 if n <= 3 else 150 if n <= 5 else 128 if n <= 8 else 108
    return int(base * (1.08 if tipo == "gancho" else 1.0))


def componer(escenas: list[dict], paleta: dict, usuario: str, total: float, kicker: str | None) -> str:
    """Arma el index.html. Cada escena: inicio, duracion, tipo, texto, destacado, numero, medio (nombre de archivo
    ya copiado a medios/), es_clip, producto (dict con imagen/precio/anterior/nombre), subtitulos [(ini, fin, [(t0, t1,
    palabra)])]."""
    from .video import _lum, _mezclar, _normal  # colores y normalización iguales al motor propio

    # La paleta la escribe el modelo a partir de los colores que carga el negocio: solo entran hex de verdad,
    # porque van sin escapar al CSS y al JS de la página que renderiza Chrome en el servidor.
    fondo, fondo2 = _color(paleta.get("fondo"), "#101828"), _color(paleta.get("fondo_2"), "#1d2939")
    texto_c, acento = _color(paleta.get("texto"), "#ffffff"), _color(paleta.get("acento"), "#3ddc84")
    claro, oscuro = (fondo, texto_c) if _lum(fondo) > _lum(texto_c) else (texto_c, fondo)
    base1, base2 = _mezclar(oscuro, "#000000", 0.45), _mezclar(oscuro, acento, 0.18)
    brillo = acento if _lum(acento) >= 70 else _mezclar(acento, "#ffffff", 0.45)
    tinta_marca = oscuro if _lum(acento) > 140 else "#ffffff"

    cuerpo, js = [], []
    for k, e in enumerate(escenas):
        sid = f"e{k}"
        ini, dur = round(e["inicio"], 3), round(e["duracion"], 3)
        ultima = k == len(escenas) - 1
        if e.get("medio") and e.get("es_clip"):
            cuerpo.append(f'<video id="{sid}-clip" class="clip media" src="medios/{_e(e["medio"])}" muted playsinline '
                          f'data-start="{ini}" data-duration="{dur}" data-track-index="1"></video>')
        partes = [f'<section id="{sid}" class="clip escena" data-start="{ini}" data-duration="{dur}" '
                  f'data-track-index="2">']
        if e.get("medio") and not e.get("es_clip"):
            partes.append(f'<div class="foto"><img id="{sid}-foto" src="medios/{_e(e["medio"])}" alt=""></div>')
        if e.get("medio"):
            partes.append('<div class="velo"></div>')
        producto = e.get("producto")
        if producto:
            partes.append(f'<div class="vitrina"><img id="{sid}-prod" src="medios/{_e(producto["imagen"])}" alt="">'
                          '</div>')
        volanta = kicker if e["tipo"] == "gancho" else None
        insignia = f"{e['numero']:02d}" if e.get("numero") else volanta
        tamano = _tamano_titulo(e["texto"], e["tipo"]) * (0.62 if producto else 1)
        partes.append(f'<div class="bloque{" abajo" if producto else ""}">')
        if insignia:
            partes.append(f'<div id="{sid}-kick" class="kicker">{_e(insignia)}</div>')
        partes.append(f'<h1 id="{sid}-t" style="font-size:{int(tamano)}px">'
                      f'{_palabras(e["texto"], e.get("destacado") or [], _normal)}</h1>')
        if producto and producto.get("precio"):
            anterior = f'<s>{_e(producto["anterior"])}</s>' if producto.get("anterior") else ""
            partes.append(f'<div id="{sid}-precio" class="precio">{anterior}<b>{_e(producto["precio"])}</b></div>')
        partes.append("</div></section>")
        cuerpo.append("".join(partes))

        # animación de la escena (tiempos globales: el timeline es uno solo, el de la raíz)
        js.append(f'q("#{sid} .i").length && tl.fromTo(q("#{sid} .i"), {{yPercent: 115, rotate: 4, opacity: 0}}, '
                  f'{{yPercent: 0, rotate: 0, opacity: 1, duration: 0.7, ease: "power4.out", stagger: 0.06}}, '
                  f'{ini + 0.12});')
        js.append(f'q("#{sid} .marca").length && tl.fromTo(q("#{sid} .marca"), {{scaleX: 0}}, '
                  f'{{scaleX: 1, duration: 0.45, ease: "power3.inOut", stagger: 0.1}}, {ini + 0.55});')
        if insignia:
            js.append(f'tl.fromTo("#{sid}-kick", {{y: 30, opacity: 0}}, {{y: 0, opacity: 1, duration: 0.5, '
                      f'ease: "power3.out"}}, {ini + 0.05});')
        if e.get("medio") and not e.get("es_clip"):
            js.append(f'tl.fromTo("#{sid}-foto", {{scale: 1.12}}, {{scale: 1.0, duration: {dur}, ease: "none"}}, {ini});')
        if producto:
            js.append(f'tl.fromTo("#{sid}-prod", {{y: 120, scale: 0.85, opacity: 0}}, {{y: 0, scale: 1, opacity: 1, '
                      f'duration: 0.8, ease: "back.out(1.6)"}}, {ini + 0.05});')
            js.append(f'tl.to("#{sid}-prod", {{y: -18, duration: {max(0.5, dur - 1.0):.2f}, ease: "sine.inOut"}}, '
                      f'{ini + 0.9});')
            if producto.get("precio"):
                js.append(f'tl.fromTo("#{sid}-precio", {{scale: 0.6, opacity: 0}}, {{scale: 1, opacity: 1, '
                          f'duration: 0.5, ease: "back.out(2)"}}, {ini + 0.7});')
        if not ultima:  # salida: el texto se va hacia arriba y se desenfoca
            js.append(f'tl.to("#{sid} .bloque", {{y: -50, opacity: 0, filter: "blur(10px)", duration: 0.3, '
                      f'ease: "power2.in"}}, {ini + dur - 0.3});')

        for n, (s_ini, s_fin, palabras) in enumerate(e.get("subtitulos") or []):
            pid = f"{sid}-s{n}"
            spans = " ".join(f'<span id="{pid}-{m}">{_e(p)}</span>' for m, (_, _, p) in enumerate(palabras))
            cuerpo.append(f'<div id="{pid}" class="clip sub" data-start="{s_ini:.3f}" '
                          f'data-duration="{max(0.05, s_fin - s_ini):.3f}" data-track-index="3"><p>{spans}</p></div>')
            for m, (t0, _, _) in enumerate(palabras):
                js.append(f'tl.set("#{pid}-{m}", {{color: "{brillo}"}}, {t0:.3f});')
                if m:
                    js.append(f'tl.set("#{pid}-{m - 1}", {{color: "#ffffff"}}, {t0:.3f});')

    fuentes = "".join(
        f'@font-face{{font-family:"{fam}";src:url("fuentes/{arch}-{sub}.woff2") format("woff2");'
        f'font-weight:100 900;unicode-range:{rango};}}'
        for fam, arch in (("Antonio", "antonio"), ("Onest", "onest")) for sub, rango in (("latin", LATIN),
                                                                                         ("latin-ext", LATIN_EXT)))
    firma = f'<div class="firma">{_e(usuario)}</div>' if usuario else ""
    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=1080, height=1920">
<title>Cotorra</title>
<script src="{GSAP}"></script>
<style>
{fuentes}
body {{ margin: 0; background: {base1}; }}
#root {{ position: relative; width: 100%; height: 100%; overflow: hidden; font-family: "Onest", sans-serif; }}
.fondo {{ position: absolute; inset: 0; background: linear-gradient(170deg, {base1} 0%, {base2} 100%); }}
.luz {{ position: absolute; width: 1300px; height: 1300px; border-radius: 50%; filter: blur(140px); opacity: 0.55; }}
#luz1 {{ left: -420px; top: -260px; background: {acento}; }}
#luz2 {{ left: 300px; top: 1000px; background: {_mezclar(claro, acento, 0.5)}; opacity: 0.3; }}
.grano {{ position: absolute; inset: 0; opacity: 0.09; mix-blend-mode: overlay;
  background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='300' height='300'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2' seed='4'/></filter><rect width='100%' height='100%' filter='url(%23n)'/></svg>"); }}
.media {{ position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }}
.escena {{ position: absolute; inset: 0; }}
.foto {{ position: absolute; inset: 0; overflow: hidden; }}
.foto img {{ display: block; width: 100%; height: 100%; object-fit: cover; }}
.velo {{ position: absolute; inset: 0; background: linear-gradient(180deg, rgba(0,0,0,.35) 0%, rgba(0,0,0,.25) 45%, rgba(0,0,0,.78) 100%); }}
.vitrina {{ position: absolute; left: 0; right: 0; top: 230px; height: 900px; display: flex; align-items: center; justify-content: center; }}
.vitrina img {{ display: block; max-width: 820px; max-height: 860px; object-fit: contain; filter: drop-shadow(0 40px 50px rgba(0,0,0,.45)); }}
.bloque {{ position: absolute; left: 90px; right: 90px; top: 0; bottom: 0; display: flex; flex-direction: column;
  justify-content: center; align-items: center; text-align: center; padding-bottom: 200px; box-sizing: border-box; }}
.bloque.abajo {{ justify-content: flex-end; padding-bottom: 430px; }}
.kicker {{ font-family: "Antonio", sans-serif; font-weight: 700; font-size: 44px; letter-spacing: 6px; color: {tinta_marca};
  background: {acento}; padding: 8px 26px; border-radius: 999px; margin-bottom: 34px; text-transform: uppercase; }}
h1 {{ margin: 0; font-family: "Antonio", sans-serif; font-weight: 700; line-height: 1.04; color: {claro};
  text-transform: uppercase; letter-spacing: 1px; text-shadow: 0 6px 30px rgba(0,0,0,.35); max-width: 900px; }}
.w {{ display: inline-block; position: relative; overflow: hidden; vertical-align: top; padding: 0 6px; }}
.i {{ display: inline-block; position: relative; }}
.w.d .i {{ color: {tinta_marca}; text-shadow: none; }}
.marca {{ position: absolute; left: 0; right: 0; top: 8%; bottom: 4%; display: block; background: {acento};
  transform-origin: left center; border-radius: 6px; }}
.precio {{ margin-top: 34px; font-family: "Antonio", sans-serif; font-weight: 700; font-size: 84px; color: {tinta_marca};
  background: {acento}; padding: 6px 34px; border-radius: 22px; display: flex; gap: 24px; align-items: center; }}
.precio s {{ font-size: 52px; opacity: .6; }}
.sub {{ position: absolute; left: 0; right: 0; top: 1500px; display: flex; justify-content: center; }}
.sub p {{ margin: 0; font-family: "Onest", sans-serif; font-weight: 800; font-size: 50px; color: #ffffff;
  background: rgba(0,0,0,.55); padding: 14px 30px; border-radius: 999px; white-space: nowrap; text-align: center; }}
.barra {{ position: absolute; left: 0; top: 0; width: 100%; height: 10px; display: block; background: {acento}; transform-origin: left center; }}
.firma {{ position: absolute; left: 0; right: 0; bottom: 90px; text-align: center; font-weight: 700; font-size: 40px;
  color: rgba(255,255,255,.75); }}
</style>
</head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-width="1080" data-height="1920" data-duration="{total:.3f}">
<div class="fondo"></div><div id="luz1" class="luz"></div><div id="luz2" class="luz"></div><div class="grano"></div>
{chr(10).join(cuerpo)}
<div id="barra" class="barra"></div>
{firma}
<audio id="mezcla" src="audio.wav" data-start="0" data-duration="{total:.3f}" data-volume="1"></audio>
</div>
<script>
const tl = gsap.timeline({{ paused: true }});
const q = (s) => document.querySelectorAll(s);
tl.fromTo("#barra", {{scaleX: 0}}, {{scaleX: 1, duration: {total:.3f}, ease: "none"}}, 0);
tl.fromTo("#luz1", {{x: 0, y: 0}}, {{x: 520, y: 380, duration: {total:.3f}, ease: "sine.inOut"}}, 0);
tl.fromTo("#luz2", {{x: 0, y: 0}}, {{x: -460, y: -520, duration: {total:.3f}, ease: "sine.inOut"}}, 0);
{chr(10).join(js)}
window.__timelines["main"] = tl;
</script>
</body>
</html>
"""


def renderizar(carpeta: Path, html_texto: str, wav: Path, medios: dict[str, Path], destino: Path) -> Path:
    """Escribe el proyecto en `carpeta` (vacía), copia audio, fuentes y medios, y renderiza con HyperFrames."""
    cli = _cli()
    if not cli:
        raise RuntimeError("no está instalado Node.js (npx)")
    (carpeta / "medios").mkdir(parents=True, exist_ok=True)
    (carpeta / "fuentes").mkdir(exist_ok=True)
    for f in FUENTES.glob("*.woff2"):
        shutil.copy2(f, carpeta / "fuentes" / f.name)
    for nombre, ruta in medios.items():
        shutil.copy2(ruta, carpeta / "medios" / nombre)
    shutil.copy2(wav, carpeta / "audio.wav")
    (carpeta / "index.html").write_text(html_texto, encoding="utf-8")
    salida = carpeta / "salida.mp4"
    # cwd = la carpeta del proyecto: la CLI lee el .env del directorio actual y no tiene que ver el de Cotorra.
    r = subprocess.run([*cli, "render", ".", "-o", "salida.mp4",
                        "--quality", "looks", "--fps", "30"], cwd=carpeta, capture_output=True, text=True,
                       timeout=1800, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not salida.is_file() or salida.stat().st_size == 0:
        lineas = [x.strip() for x in (r.stdout + "\n" + r.stderr).splitlines()
                  if x.strip() and not x.startswith("@hf-progress") and "█" not in x]
        raise RuntimeError("HyperFrames no pudo renderizar: " + " | ".join(lineas[-6:])[-500:])
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(salida), destino)
    return destino

