"""Audio de los videos: voz en off (edge-tts) + música de fondo sintetizada, mezcladas con ducking."""
from __future__ import annotations

import asyncio
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .config import CONFIG

TASA = 48000

VOCES = {
    "AR": "es-AR-ElenaNeural", "MX": "es-MX-DaliaNeural", "ES": "es-ES-ElviraNeural",
    "CO": "es-CO-SalomeNeural", "CL": "es-CL-CatalinaNeural", "UY": "es-UY-ValentinaNeural",
    "PE": "es-PE-CamilaNeural", "US": "es-US-PalomaNeural",
}


_PAISES = {"argentin": "AR", "méxic": "MX", "mexic": "MX", "españ": "ES", "espan": "ES", "colombi": "CO",
           "chile": "CL", "uruguay": "UY", "perú": "PE", "peru": "PE", "estados unidos": "US", "usa": "US"}


def voz_para(ubicacion: str) -> str:
    texto = (ubicacion or "").lower()
    for clave, pais in _PAISES.items():
        if clave in texto:
            return VOCES[pais]
    return VOCES["AR"]


def ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def leer_wav(ruta: Path) -> np.ndarray:
    with wave.open(str(ruta), "rb") as w:
        datos = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return datos.astype(np.float32) / 32768.0


def escribir_wav(ruta: Path, senal: np.ndarray) -> None:
    estereo = np.clip(np.repeat(senal[:, None], 2, axis=1), -1, 1)
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(TASA)
        w.writeframes((estereo * 32767).astype(np.int16).tobytes())


def voz_disponible() -> bool:
    if CONFIG.voz == "ninguna":
        return False
    if elevenlabs_listo():
        return True
    try:
        import edge_tts  # noqa: F401
        return True
    except ImportError:
        return False


@dataclass
class Narracion:
    senal: np.ndarray                          # mono, 48 kHz
    palabras: list[tuple[float, float, str]]   # (inicio_s, fin_s, palabra) para los subtítulos


# ------------------------------------------------------------------ ElevenLabs (voces más naturales, pago)

ELEVENLABS_URL = "https://api.elevenlabs.io/v1"
# US$ por 1.000 caracteres (lista oficial, elevenlabs.io/pricing/api). Los planes mensuales traen caracteres incluidos.
PRECIO_ELEVENLABS = {"eleven_v4": 0.08, "eleven_v4_turbo": 0.04, "eleven_v3": 0.08, "eleven_multilingual_v2": 0.08,
                     "eleven_flash_v2_5": 0.04, "eleven_turbo_v2_5": 0.04}
MODELO_ELEVENLABS = "eleven_v4"  # el más nuevo y expresivo; acepta language_code y devuelve los tiempos
_PUNTUACION = "\"'«»“”‘’.,;:!?¡¿…()[]"


def _clave_elevenlabs() -> str:
    from .oauth import ajuste
    return ajuste("ELEVENLABS_API_KEY")


def elevenlabs_listo() -> bool:
    return CONFIG.voz == "elevenlabs" and bool(_clave_elevenlabs()) and bool(CONFIG.elevenlabs_voz)


# Voces de fábrica (andan en el plan gratis) que probamos con la indicación de acento rioplatense y suenan bien.
VOCES_RECOMENDADAS = {"TX3LPaxmHKxFdv7VOQHJ": ("Liam", "masculina, joven y enérgica"),
                      "FGY2WhTYpPnrIDTdsKH5": ("Laura", "femenina, joven y entusiasta")}


def voces_elevenlabs() -> list[dict]:
    """Voces de la cuenta de ElevenLabs (las propias y las agregadas desde la biblioteca de voces), para Ajustes."""
    clave = _clave_elevenlabs()
    if not clave:
        return []
    import time
    if _CACHE_VOCES and time.time() - _CACHE_VOCES[0] < 600:
        return _CACHE_VOCES[1]
    import requests
    try:
        respuesta = requests.get(f"{ELEVENLABS_URL}/voices", headers={"xi-api-key": clave}, timeout=20)
        respuesta.raise_for_status()
    except Exception:  # noqa: BLE001 - sin conexión se muestra el campo para pegar el id a mano
        return []
    try:
        plan = requests.get(f"{ELEVENLABS_URL}/user/subscription", headers={"xi-api-key": clave},
                            timeout=20).json().get("tier", "")
    except Exception:  # noqa: BLE001
        plan = ""
    voces = []
    for v in respuesta.json().get("voices", []):
        etiquetas = v.get("labels") or {}
        detalle = ", ".join(x for x in (etiquetas.get("accent"), etiquetas.get("gender"), etiquetas.get("age"),
                                         etiquetas.get("use_case") or etiquetas.get("descriptive")) if x)
        if plan == "free" and v.get("category") not in ("premade", None):
            detalle = f"{detalle} · necesita plan pago" if detalle else "necesita plan pago"
        nombre = v.get("name", v["voice_id"])
        if v["voice_id"] in VOCES_RECOMENDADAS:  # su etiqueta dice «american», pero con la indicación suenan de acá
            nombre, detalle = VOCES_RECOMENDADAS[v["voice_id"]]
        voces.append({"id": v["voice_id"], "nombre": nombre, "detalle": detalle,
                      "recomendada": v["voice_id"] in VOCES_RECOMENDADAS})
    voces.sort(key=lambda v: (not v["recomendada"], "argentin" not in (v["detalle"] + v["nombre"]).lower(),
                              v["nombre"]))
    _CACHE_VOCES[:] = [time.time(), voces]
    return voces


_CACHE_VOCES: list = []


def palabras_de_alineacion(alineacion: dict) -> list[tuple[float, float, str]]:
    """Convierte la alineación por caracter de ElevenLabs en (inicio, fin, palabra), como los subtítulos esperan."""
    caracteres = alineacion.get("characters") or []
    inicios = alineacion.get("character_start_times_seconds") or []
    fines = alineacion.get("character_end_times_seconds") or []
    palabras, actual, ini, fin, entre_corchetes = [], "", 0.0, 0.0, False
    for c, a, b in zip(caracteres, inicios, fines):
        if c == "[":  # indicaciones de actuación ([acento rioplatense]): no se dicen, no van al subtítulo
            entre_corchetes = True
        if entre_corchetes:
            entre_corchetes = c != "]"
            continue
        if c.isspace():
            if actual.strip(_PUNTUACION):
                palabras.append((ini, fin, actual.strip(_PUNTUACION)))
            actual = ""
            continue
        if not actual:
            ini = a
        actual += c
        fin = b
    if actual.strip(_PUNTUACION):
        palabras.append((ini, fin, actual.strip(_PUNTUACION)))
    return palabras


ACENTOS = {"AR": "acento argentino rioplatense", "UY": "acento uruguayo rioplatense", "MX": "acento mexicano",
           "CO": "acento colombiano", "CL": "acento chileno", "PE": "acento peruano", "ES": "acento de España"}


def indicacion_de_acento(ubicacion: str, modelo: str) -> str:
    """Los modelos v3/v4 aceptan indicaciones entre corchetes: así una voz de fábrica habla con el acento del país."""
    if not modelo.startswith(("eleven_v3", "eleven_v4")):
        return ""
    texto = (ubicacion or "").lower()
    pais = next((p for clave, p in _PAISES.items() if clave in texto), "")
    if not pais:  # ciudades sin país («Madrid», «Rosario»): se usa la región de la guía de idioma
        from .idioma import region
        pais = {"voseo": "AR", "espana": "ES"}.get(region(ubicacion), "")
    return f"[{ACENTOS[pais]}] " if pais in ACENTOS else ""


def _narrar_elevenlabs(texto: str, destino: Path) -> Narracion:
    import base64

    import requests
    modelo = CONFIG.elevenlabs_modelo or MODELO_ELEVENLABS
    if CONFIG.elevenlabs_acento:
        from .idioma import ubicacion_negocio
        texto = indicacion_de_acento(ubicacion_negocio(), modelo) + texto
    cuerpo = {"text": texto, "model_id": modelo,
              "voice_settings": {"stability": 0.45, "similarity_boost": 0.8, "style": 0.25, "speed": 1.05,
                                 "use_speaker_boost": True}}
    if modelo != "eleven_multilingual_v2":  # ese modelo no acepta el idioma explícito
        cuerpo["language_code"] = "es"
    voz = CONFIG.elevenlabs_voz
    if not voz.isascii() or not voz.isalnum():  # los ids de ElevenLabs son alfanuméricos; nada de "../" ni "?"
        raise RuntimeError(f"El id de voz de ElevenLabs no es válido: '{voz}'")
    respuesta = requests.post(
        f"{ELEVENLABS_URL}/text-to-speech/{voz}/with-timestamps",
        params={"output_format": "mp3_44100_128"}, headers={"xi-api-key": _clave_elevenlabs()}, timeout=120,
        json=cuerpo)
    if respuesta.status_code == 402:
        raise RuntimeError("esta voz necesita un plan pago de ElevenLabs (el plan gratis solo permite las voces "
                           "de fábrica por la API)")
    if respuesta.status_code != 200:
        raise RuntimeError(f"ElevenLabs respondió {respuesta.status_code}: {respuesta.text[:200]}")
    datos = respuesta.json()
    mp3 = destino.with_suffix(".mp3")
    mp3.write_bytes(base64.b64decode(datos["audio_base64"]))
    subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-i", str(mp3), "-ar", str(TASA), "-ac", "1", str(destino)],
                   check=True)
    _registrar_costo_voz(modelo, len(texto))
    return Narracion(leer_wav(destino), palabras_de_alineacion(datos.get("alignment") or {}))


def _registrar_costo_voz(modelo: str, caracteres: int) -> None:
    if not CONFIG.negocio:
        return
    from . import db
    try:
        precio = PRECIO_ELEVENLABS.get(modelo, 0.08)
        db.registrar_uso("elevenlabs", modelo, "voz", caracteres, 0, round(caracteres / 1000 * precio, 6))
    except Exception:  # noqa: BLE001 - registrar el consumo nunca frena el video
        pass


def narrar(texto: str, destino: Path, voz: str) -> Narracion | None:
    """Genera la voz en off de una frase con el tiempo exacto de cada palabra.
    Devuelve None si falla (p. ej. sin internet): el video igual se genera, sin voz.
    Ojo: edge-tts envía el texto al servicio de voz online de Microsoft."""
    if not texto.strip() or not voz_disponible():
        return None
    from .idioma import para_voz
    texto = para_voz(texto)
    if elevenlabs_listo():
        try:
            return _narrar_elevenlabs(texto, destino)
        except Exception as e:  # noqa: BLE001 - si ElevenLabs falla (sin saldo, sin internet), sigue la voz gratis
            print(f"  ! ElevenLabs no respondió ({e}); se usa la voz gratis.")
    try:
        import edge_tts
    except ImportError:
        return None

    mp3 = destino.with_suffix(".mp3")

    async def generar() -> list[tuple[float, float, str]]:
        palabras: list[tuple[float, float, str]] = []
        comunicador = edge_tts.Communicate(texto, voz, rate="+6%", boundary="WordBoundary")
        with mp3.open("wb") as f:
            async for trozo in comunicador.stream():
                if trozo["type"] == "audio":
                    f.write(trozo["data"])
                elif trozo["type"] == "WordBoundary":  # offset y duración vienen en unidades de 100 ns
                    inicio = trozo["offset"] / 1e7
                    palabras.append((inicio, inicio + trozo["duration"] / 1e7, trozo["text"]))
        return palabras

    try:
        palabras = asyncio.run(generar())
        subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-i", str(mp3), "-ar", str(TASA), "-ac", "1",
                        str(destino)], check=True)
        return Narracion(leer_wav(destino), palabras)
    except Exception:  # noqa: BLE001 - sin voz el video igual se genera
        return None


def musica(duracion: float, semilla: int = 0, genero: str = "") -> np.ndarray:
    """Música de fondo del género pedido (ver musica.GENEROS). Sin derechos de autor de terceros."""
    from . import musica as motor
    return motor.generar(genero or motor.elegir(semilla=semilla), duracion, semilla)


def _media_movil(x: np.ndarray, ventana: int) -> np.ndarray:
    """Promedio móvil centrado en O(n) con suma acumulada."""
    acum = np.concatenate([[0.0], np.cumsum(x, dtype=np.float64)])
    mitad = ventana // 2
    idx = np.arange(len(x))
    ini, fin = np.clip(idx - mitad, 0, len(x)), np.clip(idx + mitad + 1, 0, len(x))
    return ((acum[fin] - acum[ini]) / ventana).astype(np.float32)


def mezclar(voces: list[tuple[float, np.ndarray]], duracion: float, semilla: int = 0,
            genero: str = "") -> np.ndarray:
    """Voz en off + música del género ("ninguna" = solo voz), con la música bajando cuando hay voz."""
    n = int(duracion * TASA)
    pista_voz = np.zeros(n, dtype=np.float32)
    for inicio, senal in voces:
        i0 = int(inicio * TASA)
        largo = min(len(senal), n - i0)
        if largo > 0:
            pista_voz[i0:i0 + largo] += senal[:largo]
    # ducking: la música baja cuando hay voz
    hay_voz = _media_movil((np.abs(pista_voz) > 0.01).astype(np.float32), int(0.3 * TASA))
    nivel_musica = 0.28 - 0.18 * np.clip(hay_voz * 3, 0, 1)
    fondo = np.zeros(n, dtype=np.float32) if genero == "ninguna" else musica(duracion, semilla, genero)[:n]
    if len(fondo) < n:
        fondo = np.pad(fondo, (0, n - len(fondo)))
    mezcla = pista_voz * 0.95 + fondo * nivel_musica
    return mezcla / max(1.0, float(np.abs(mezcla).max()) / 0.95)
