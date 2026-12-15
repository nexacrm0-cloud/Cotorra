"""Genera la imagen de muestra de cada estilo visual (cotorra/web/static/estilos/<estilo>.jpg).

Son las que se ven al elegir el estilo en la web. Se generan una vez y se suben al repositorio; hay que volver a
correr esto cuando se agrega o se cambia un estilo:

    python herramientas/vistas_estilos.py            # todos
    python herramientas/vistas_estilos.py pop cine   # solo esos

El estilo Cine se dibuja con HyperFrames (necesita Node.js); si no está, se deja la imagen que ya había.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from cotorra import hiperframes, video  # noqa: E402

DESTINO = RAIZ / "cotorra" / "web" / "static" / "estilos"
ANCHO, ALTO = 1080, 1920
TAMANO_VISTA = (360, 640)
PALETA = {"fondo": "#1f2a24", "fondo_2": "#2f4a3c", "texto": "#f5f1e8", "acento": "#f2a541"}
USUARIO = "@tunegocio"

# Texto de muestra: el mismo para casi todos, para comparar estilos de un vistazo.
MUESTRA = {"tipo": "gancho", "texto_pantalla": "3 secretos que tus clientes no saben", "destacado": ["secretos"]}
ESPECIALES = {
    "dato": {"tipo": "gancho", "texto_pantalla": "El 70% elige por la foto", "destacado": []},
    "chat": {"tipo": "desarrollo", "texto_pantalla": "¿Hacen envíos? ¡Sí, a todo el país!", "destacado": ["envíos"]},
    "terminal": {"tipo": "gancho", "texto_pantalla": "3 secretos que tus clientes no saben", "destacado": []},
}


def _guardar(img, nombre: str) -> None:
    img.convert("RGB").resize(TAMANO_VISTA, resample=video.Image.LANCZOS).save(DESTINO / f"{nombre}.jpg", quality=84,
                                                                               optimize=True)


def _foto_simulada(colores: list[str], semilla: int, gris: bool = False):
    """Una «foto» desenfocada (bokeh) hecha en código: muestra cómo queda el estilo sobre una foto sin usar
    imágenes de nadie."""
    import numpy as np
    from PIL import ImageFilter
    rng = np.random.default_rng(semilla)
    img = video._degrade(ANCHO, ALTO, colores[0], colores[1])
    for _ in range(26):
        diametro = int(rng.uniform(160, 620))
        mancha = video._mancha(diametro, colores[int(rng.integers(0, len(colores)))], int(rng.uniform(90, 200)))
        video._pegar(img, mancha, int(rng.uniform(-200, ANCHO)), int(rng.uniform(-200, ALTO)))
    img = img.filter(ImageFilter.GaussianBlur(6))
    if gris:
        img = video.ImageOps.grayscale(img.convert("RGB")).convert("RGBA")
    return img


def _quieto(nombre: str) -> None:
    escena = dict(ESPECIALES.get(nombre, MUESTRA))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        biblioteca = None
        if nombre == "foto":  # el estilo Foto existe para ir sobre fotos del negocio
            biblioteca = Path(tmp)
            _foto_simulada(["#6b4a2e", "#d9a066", "#f3d9a4", "#3b2a1c"], 3).convert("RGB").save(biblioteca / "f.jpg")
            escena["medio"] = "f.jpg"
        escenas = video._preparar([escena], "tips", ANCHO, ALTO, PALETA, nombre, biblioteca, estatico=True)
        lienzo = video.Lienzo(ANCHO, ALTO, video.aspecto(nombre, PALETA), USUARIO)
        medio = video.FondoMedio(escenas[0].medio, ANCHO, ALTO) if escenas[0].medio else None
        img = lienzo.base(2.0, medio, 0.5)
        video._dibujar_escena(img, escenas[0], 99, final=True, animar=False)
    _guardar(img, nombre)


def _antes_despues() -> None:
    """La cortina frenada en el medio: a la derecha la foto de antes (apagada), a la izquierda la de después."""
    colores = ["#2f4a3c", "#f2a541", "#f5d08a", "#9fd3b0"]
    antes = _foto_simulada(colores, 8, gris=True)
    despues = _foto_simulada(colores, 8)
    video._cortina(despues, antes, 1.2, "Antes", "Después")
    _guardar(despues, "antesdespues")


def _cine() -> None:
    if not hiperframes.disponible():
        print("  cine: HyperFrames no está disponible, se deja la imagen anterior")
        return
    escena = {"inicio": 0.0, "duracion": 4.0, "tipo": "gancho", "texto": MUESTRA["texto_pantalla"],
              "destacado": MUESTRA["destacado"], "numero": None, "subtitulos": []}
    pagina = hiperframes.componer([escena], PALETA, USUARIO, 4.0, "TIPS").replace(
        '<audio id="mezcla" src="audio.wav" data-start="0" data-duration="4.000" data-volume="1"></audio>', "")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        carpeta = Path(tmp)
        (carpeta / "fuentes").mkdir()
        for f in hiperframes.FUENTES.glob("*.woff2"):
            shutil.copy2(f, carpeta / "fuentes" / f.name)
        (carpeta / "index.html").write_text(pagina, encoding="utf-8")
        subprocess.run([hiperframes._npx(), "--yes", f"hyperframes@{hiperframes.VERSION}", "snapshot", ".",
                        "--at", "2.5", "--no-end", "-o", "fotos"], cwd=carpeta, check=True, capture_output=True)
        foto = next((carpeta / "fotos").glob("frame-*.png"))
        _guardar(video.Image.open(foto), "cine")


def main(nombres: list[str]) -> None:
    DESTINO.mkdir(parents=True, exist_ok=True)
    for nombre in nombres or list(video.ESTILOS):
        if nombre == "antesdespues":
            _antes_despues()
        elif nombre == "cine":
            _cine()
        else:
            _quieto(nombre)
        print(f"  {nombre}")


if __name__ == "__main__":
    main(sys.argv[1:])
