"""Música de fondo sintetizada en código, por géneros (sin derechos de autor de terceros).

Cada género define tempo, swing, progresión de acordes y patrones de 16 pasos por compás para la batería, el bajo,
los acordes y un arpegio. Los instrumentos son síntesis aditiva y ruido filtrado: no hay samples ni archivos externos.
La tonalidad y los pequeños cambios de intensidad salen de la semilla, así dos videos del mismo género no suenan iguales.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
from scipy import signal

TASA = 48000

# ------------------------------------------------------------------ acordes (semitonos desde la tónica)

MAYOR = {"I": [0, 4, 7], "IV": [5, 9, 12], "V": [7, 11, 14], "vi": [9, 12, 16], "ii": [2, 5, 9], "iii": [4, 7, 11],
         "Imaj7": [0, 4, 7, 11], "IVmaj7": [5, 9, 12, 16], "V7": [7, 11, 14, 17], "vi7": [9, 12, 16, 19],
         "ii7": [2, 5, 9, 12], "iii7": [4, 7, 11, 14]}
MENOR = {"i": [0, 3, 7], "iv": [5, 8, 12], "v": [7, 10, 14], "VI": [8, 12, 15], "III": [3, 7, 10], "VII": [10, 14, 17],
         "i7": [0, 3, 7, 10], "iv7": [5, 8, 12, 15], "VImaj7": [8, 12, 15, 19], "v7": [7, 10, 14, 17]}
ACORDES = {**MAYOR, **MENOR}


@dataclass
class Parte:
    instrumento: str
    ritmo: str                 # 16 o 32 pasos: "x" nota, "X" acento, "o" octava arriba, "5" quinta, "." silencio
    volumen: float = 0.5
    octava: int = 0            # desplazamiento en octavas


@dataclass
class Genero:
    nombre: str
    descripcion: str
    bpm: float
    progresion: list[str]
    acordes: Parte | None = None
    bajo: Parte | None = None
    arpegio: Parte | None = None
    bateria: dict[str, str] = field(default_factory=dict)   # instrumento de percusión -> patrón
    volumen_bateria: float = 0.8
    swing: float = 0.0          # fracción de semicorchea que se atrasan los contratiempos
    compases_por_acorde: int = 1
    entrada: int = 1            # compases del principio sin batería
    relleno: bool = False       # redoble al final de cada 4 compases
    paso_bajo: float = 0.0      # filtro pasa bajos global (Hz); 0 = sin filtro
    vinilo: bool = False        # crujido de disco
    energia: str = "media"      # baja | media | alta (para elegir según la etapa)


GENEROS: dict[str, Genero] = {g.nombre: g for g in [
    Genero("lofi", "Lo-fi: beat relajado con piano eléctrico y crujido de vinilo", 78,
           ["Imaj7", "vi7", "ii7", "V7"], swing=0.22, paso_bajo=3600, vinilo=True, energia="baja",
           acordes=Parte("rhodes", "x.......x.....x.", 0.42), bajo=Parte("bajo_electrico", "x.....x...x.....", 0.55),
           bateria={"bombo": "x.......x.x.....", "redoblante": "....x.......x...", "hihat": "x.x.x.x.x.x.x.x."},
           volumen_bateria=0.6),
    Genero("pop", "Pop: alegre y luminoso, con palmas y sintetizador", 112, ["I", "V", "vi", "IV"], energia="alta",
           acordes=Parte("pluck", "x..x..x...x..x..", 0.42), bajo=Parte("sub", "x.x.x.x.x.x.x.x.", 0.5),
           arpegio=Parte("campana", "x...x...x...x.x.", 0.16, octava=1), relleno=True,
           bateria={"bombo": "x...x...x...x...", "palmas": "....x.......x...", "hihat": ".x.x.x.x.x.x.x.x"}),
    Genero("house", "House: bombo en negras, acordes cortados y hi-hat abierto", 124, ["i7", "VImaj7", "III", "VII"],
           energia="alta", acordes=Parte("organo", "..x..x....x..x..", 0.38),
           bajo=Parte("sub", "..x...x...x...x.", 0.6),
           bateria={"bombo": "x...x...x...x...", "palmas": "....x.......x...", "hihat_abierto": "..x...x...x...x.",
                    "shaker": "xxxxxxxxxxxxxxxx"}),
    Genero("trap", "Trap: 808 profundo, hi-hats rápidos y clima oscuro", 140, ["i", "VI", "III", "VII"],
           compases_por_acorde=2, energia="alta", acordes=Parte("pad", "x...............", 0.35),
           bajo=Parte("808", "x.........x..x..", 0.75),
           arpegio=Parte("campana", "x.....x.....x...", 0.14, octava=1),
           bateria={"bombo": "x.........x..x..", "redoblante": "........x.......",
                    "hihat": "x.x.x.x.x.xxx.x.x.x.x.x.xxxxx.x."}),
    Genero("reggaeton", "Reggaetón: ritmo dembow bailable", 94, ["i", "VI", "III", "VII"], energia="alta",
           acordes=Parte("pluck", "x..x..x.x..x..x.", 0.36), bajo=Parte("808", "x.......x.......", 0.6),
           bateria={"bombo": "x...x...x...x...", "redoblante": "...x..x....x..x.", "hihat": "x.x.x.x.x.x.x.x."}),
    Genero("funk", "Funk/disco: bajo saltarín, guitarra rítmica y hi-hat abierto", 116, ["i7", "iv7"],
           compases_por_acorde=2, energia="alta", relleno=True,
           acordes=Parte("clavinet", "x..x..x...x.x...", 0.32), bajo=Parte("bajo_electrico", "x..x.ox...x.ox..", 0.6),
           bateria={"bombo": "x...x...x...x...", "redoblante": "....x.......x...", "hihat_abierto": "..x...x...x...x.",
                    "hihat": "x.x.x.x.x.x.x.x."}),
    Genero("synthwave", "Synthwave: retro ochentoso, bajo en corcheas y caja con eco", 100, ["i", "VI", "III", "VII"],
           energia="media", paso_bajo=7000, acordes=Parte("pad", "x.......x.......", 0.4),
           bajo=Parte("sierra", "xoxoxoxoxoxoxoxo", 0.34, octava=0),
           arpegio=Parte("cuadrada", "x.x.x.x.x.x.x.x.", 0.12, octava=1),
           bateria={"bombo": "x.......x.......", "redoblante_grande": "....x.......x...", "hihat": "x.x.x.x.x.x.x.x."}),
    Genero("corporativo", "Inspirador: piano en arpegio, pad y pulso suave (marca, servicios)", 100,
           ["I", "V", "vi", "IV"], energia="media", acordes=Parte("pad", "x...............", 0.3),
           arpegio=Parte("piano", "x.x.x.x.x.x.x.x.", 0.4), bajo=Parte("sub", "x.......x.......", 0.45),
           bateria={"bombo": "x.......x.......", "palmas": "....x.......x...", "shaker": "x.xxx.xxx.xxx.xx"},
           volumen_bateria=0.55, entrada=2),
    Genero("acustico", "Acústico: guitarra rasgueada y percusión liviana, cálido y cercano", 96, ["I", "IV", "vi", "V"],
           energia="media", acordes=Parte("guitarra", "x..x..x.x.x..x..", 0.5), bajo=Parte("bajo_electrico", "x.......x.......", 0.4),
           bateria={"aro": "....x.......x...", "shaker": "x.x.x.x.x.x.x.x.", "bombo": "x.........x....."},
           volumen_bateria=0.5),
    Genero("bossa", "Bossa/jazz: guitarra con acordes de séptima y escobillas, elegante", 128,
           ["ii7", "V7", "Imaj7", "vi7"], energia="baja",
           acordes=Parte("guitarra", "x..x..x...x..x..", 0.42), bajo=Parte("bajo_electrico", "x.....5.x.....5.", 0.5),
           bateria={"escobilla": "x.x.x.x.x.x.x.x.", "aro": "x..x..x...x..x.."}, volumen_bateria=0.45, entrada=0),
    Genero("piano", "Piano emotivo: arpegios lentos, íntimo y sin batería", 72, ["vi", "IV", "I", "V"], energia="baja",
           arpegio=Parte("piano", "x.x.x.x.x.x.x.x.", 0.5), acordes=Parte("pad", "x...............", 0.18),
           bajo=Parte("piano", "x.......x.......", 0.35, octava=-1)),
    Genero("cinematico", "Cinemático: cuerdas, tambores graves y tensión épica", 84, ["i", "VI", "III", "VII"],
           energia="media", acordes=Parte("cuerdas", "x...............", 0.45),
           arpegio=Parte("piano", "x...x...x...x...", 0.28), bajo=Parte("sub", "x...............", 0.45),
           bateria={"tom": "x.....x.x.......", "bombo": "x...............", "redoblante_grande": "............x..."},
           volumen_bateria=0.75, entrada=2),
    Genero("chiptune", "Chiptune: 8 bits de videojuego, divertido y rápido", 132, ["I", "V", "vi", "IV"], energia="alta",
           arpegio=Parte("cuadrada", "xxxxxxxxxxxxxxxx", 0.16, octava=1), bajo=Parte("cuadrada", "x.x.x.x.x.x.x.x.", 0.24, octava=-1),
           acordes=Parte("cuadrada", "x.......x.......", 0.1),
           bateria={"ruido_8bit": "x...x...x...x...", "hihat": "..x...x...x...x."}),
    Genero("tropical", "Tropical house: marimba, bombo suave y aire de verano", 104, ["vi", "IV", "I", "V"],
           energia="media", arpegio=Parte("marimba", "x..x..x...x..x..", 0.4, octava=1),
           acordes=Parte("pad", "x...............", 0.22), bajo=Parte("sub", "x...x...x...x...", 0.45),
           bateria={"bombo": "x...x...x...x...", "palmas": "....x.......x...", "shaker": ".x.x.x.x.x.x.x.x"},
           volumen_bateria=0.6),
]}

NOMBRES = {n: g.descripcion for n, g in GENEROS.items()}

# Qué géneros combinan con cada estilo visual (el primero es el más natural).
POR_ESTILO = {
    "oscuro": ["corporativo", "lofi", "synthwave", "cinematico"], "claro": ["pop", "tropical", "acustico", "corporativo"],
    "bloques": ["pop", "house", "funk", "reggaeton"], "foto": ["acustico", "corporativo", "lofi", "tropical"],
    "neon": ["synthwave", "house", "trap"], "editorial": ["bossa", "piano", "lofi"],
    "pop": ["pop", "funk", "chiptune", "reggaeton"], "pizarra": ["acustico", "lofi", "bossa"],
    "retro": ["funk", "synthwave", "bossa"], "vidrio": ["tropical", "house", "corporativo"],
    "kinetico": ["trap", "house", "reggaeton", "pop"], "chat": ["lofi", "pop", "tropical"],
    "noticia": ["cinematico", "corporativo", "synthwave"], "polaroid": ["acustico", "lofi", "piano"],
    "terminal": ["chiptune", "synthwave", "lofi"], "lujo": ["bossa", "piano", "cinematico"],
    "glitch": ["trap", "synthwave", "chiptune"], "texto3d": ["cinematico", "trap", "house"],
    "cartas3d": ["pop", "tropical", "funk"], "cubo3d": ["house", "synthwave", "trap"],
    "profundidad": ["cinematico", "synthwave", "lofi"], "isometrico": ["corporativo", "chiptune", "tropical"],
    "recorte": ["funk", "pop", "chiptune", "tropical"], "dato": ["corporativo", "cinematico", "synthwave"],
    "antesdespues": ["pop", "house", "tropical"], "cine": ["cinematico", "house", "synthwave", "lofi"],
    "artnouveau": ["bossa", "piano", "acustico"], "bauhaus": ["corporativo", "house", "funk"],
    "pixel": ["chiptune", "synthwave", "funk"], "acuarela": ["piano", "acustico", "lofi"],
    "vaporwave": ["synthwave", "lofi", "funk"], "garabato": ["acustico", "lofi", "pop"],
}
POR_ETAPA = {"descubrimiento": {"alta", "media"}, "confianza": {"baja", "media"}, "conversion": {"media", "alta"}}


def elegir(estilo_visual: str = "", etapa: str = "", semilla: int = 0) -> str:
    """Género automático: combina con el estilo visual y la etapa del embudo; la semilla varía entre los posibles."""
    candidatos = POR_ESTILO.get(estilo_visual) or list(GENEROS)
    energias = POR_ETAPA.get(etapa)
    if energias:
        candidatos = [g for g in candidatos if GENEROS[g].energia in energias] or candidatos
    return candidatos[semilla % len(candidatos)]


def variar(guiones: list, etapa_de) -> None:
    """Si dos guiones del lote traen el mismo género, al segundo se le da otro de energía parecida que no esté usado."""
    usados: set[str] = set()
    for g in guiones:
        if g.musica and g.musica in usados:
            energias = POR_ETAPA.get(etapa_de(g), {GENEROS[g.musica].energia})
            libres = [n for n, gen in GENEROS.items() if n not in usados and gen.energia in energias] or                      [n for n in GENEROS if n not in usados]
            g.musica = libres[0] if libres else g.musica
        if g.musica:
            usados.add(g.musica)


# ------------------------------------------------------------------ instrumentos


def _midi(nota: float) -> float:
    return 440.0 * 2 ** ((nota - 69) / 12)


def _aditivo(f: float, n: int, armonicos: int, exp_amp: float, dec_base: float, dec_arm: float,
             solo_impares: bool = False, ataque: float = 0.004) -> np.ndarray:
    t = np.arange(n) / TASA
    salida = np.zeros(n, dtype=np.float64)
    for k in range(1, armonicos + 1):
        if solo_impares and k % 2 == 0:
            continue
        if k * f > 16000:
            break
        decaimiento = dec_base + (k - 1) * dec_arm
        salida += (1 / k ** exp_amp) * np.exp(-decaimiento * t) * np.sin(2 * np.pi * k * f * t)
    return salida * np.minimum(1, t / ataque)


def _desafinado(f: float, n: int, armonicos: int, exp_amp: float, ataque: float, vibrato: float = 0.0) -> np.ndarray:
    t = np.arange(n) / TASA
    salida = np.zeros(n, dtype=np.float64)
    for cents in (-9, 0, 9):
        fd = f * 2 ** (cents / 1200)
        fase = 2 * np.pi * fd * (t + (vibrato * np.sin(2 * np.pi * 5.2 * t) / (2 * np.pi * 5.2) if vibrato else 0))
        for k in range(1, armonicos + 1):
            if k * fd > 14000:
                break
            salida += (1 / k ** exp_amp) * np.sin(k * fase + cents)
    return salida / 3 * np.minimum(1, t / ataque)


def _instrumento(nombre: str, f: float, n: int) -> np.ndarray:
    t = np.arange(n) / TASA
    if nombre == "piano":
        x = _aditivo(f, n, 10, 1.5, 1.4, 0.8) + 0.003 * np.random.default_rng(int(f)).standard_normal(n) * np.exp(-t * 60)
    elif nombre == "rhodes":
        x = (np.sin(2 * np.pi * f * t) * np.exp(-t * 1.3) + 0.3 * np.sin(4 * np.pi * f * t) * np.exp(-t * 3)
             + 0.12 * np.sin(2 * np.pi * 7 * f * t) * np.exp(-t * 25)) * (1 + 0.12 * np.sin(2 * np.pi * 4.5 * t))
        x *= np.minimum(1, t / 0.005)
    elif nombre in ("guitarra", "pluck"):
        x = _aditivo(f, n, 14, 1.0, 2.2 if nombre == "guitarra" else 4.0, 1.6 if nombre == "guitarra" else 2.5,
                     ataque=0.002)
    elif nombre == "bajo_electrico":
        x = _aditivo(f, n, 7, 1.5, 1.8, 1.4, ataque=0.003)
    elif nombre == "sub":
        x = (np.sin(2 * np.pi * f * t) + 0.25 * np.sin(4 * np.pi * f * t)) * np.minimum(1, t / 0.008)
    elif nombre == "808":
        frec = f * (1 + 0.7 * np.exp(-t / 0.035))
        fase = 2 * np.pi * np.cumsum(frec) / TASA
        x = np.tanh(2.2 * np.sin(fase)) * np.exp(-t * 1.1) * np.minimum(1, t / 0.002)
    elif nombre == "pad":
        x = _desafinado(f, n, 6, 1.0, 0.35)
    elif nombre == "cuerdas":
        x = _desafinado(f, n, 8, 1.2, 0.6, vibrato=0.0012)
    elif nombre == "sierra":
        x = _aditivo(f, n, 14, 1.0, 0.8, 0.25, ataque=0.003)
    elif nombre == "cuadrada":
        x = _aditivo(f, n, 15, 1.0, 0.0, 0.0, solo_impares=True, ataque=0.002)
    elif nombre == "organo":
        x = sum(a * np.sin(2 * np.pi * m * f * t) for m, a in ((0.5, 0.5), (1, 1), (2, 0.6), (3, 0.3), (4, 0.25)))
        x = x * np.exp(-t * 6) * np.minimum(1, t / 0.003)
    elif nombre == "clavinet":
        x = _aditivo(f, n, 12, 0.8, 9.0, 2.0, ataque=0.001)
    elif nombre == "campana":
        x = (np.sin(2 * np.pi * f * t) * np.exp(-t * 3) + 0.4 * np.sin(2 * np.pi * 2.76 * f * t) * np.exp(-t * 8)
             + 0.2 * np.sin(2 * np.pi * 5.4 * f * t) * np.exp(-t * 15)) * np.minimum(1, t / 0.002)
    elif nombre == "marimba":
        x = (np.sin(2 * np.pi * f * t) * np.exp(-t * 7) + 0.35 * np.sin(2 * np.pi * 3.9 * f * t) * np.exp(-t * 25)
             ) * np.minimum(1, t / 0.0015)
    else:
        x = np.sin(2 * np.pi * f * t)
    return x.astype(np.float32)


def _filtro(x: np.ndarray, tipo: str, corte) -> np.ndarray:
    sos = signal.butter(2, corte, btype=tipo, fs=TASA, output="sos")
    return signal.sosfilt(sos, x).astype(np.float32)


@lru_cache(maxsize=32)
def _percusion(nombre: str) -> np.ndarray:
    rng = np.random.default_rng(len(nombre) * 7919)
    largo = {"bombo": 0.45, "tom": 0.6, "hihat_abierto": 0.35, "redoblante_grande": 0.6}.get(nombre, 0.22)
    n = int(largo * TASA)
    t = np.arange(n) / TASA
    ruido = rng.standard_normal(n).astype(np.float32)
    if nombre == "bombo":
        frec = 48 + 115 * np.exp(-t / 0.032)
        x = np.sin(2 * np.pi * np.cumsum(frec) / TASA) * np.exp(-t * 8) + 0.15 * ruido * np.exp(-t * 300)
    elif nombre == "tom":
        frec = 70 + 55 * np.exp(-t / 0.06)
        x = np.sin(2 * np.pi * np.cumsum(frec) / TASA) * np.exp(-t * 5) + 0.1 * _filtro(ruido, "lowpass", 800) * np.exp(-t * 20)
    elif nombre in ("redoblante", "redoblante_grande"):
        cola = 9 if nombre == "redoblante_grande" else 20
        x = 0.8 * _filtro(ruido, "highpass", 1400) * np.exp(-t * cola) + 0.5 * np.sin(2 * np.pi * 185 * t) * np.exp(-t * 32)
        if nombre == "redoblante_grande":  # eco tipo años 80
            eco = np.zeros_like(x)
            d = int(0.09 * TASA)
            eco[d:] = x[:-d] * 0.35
            x = x + eco
    elif nombre == "palmas":
        env = np.zeros(n)
        for i, t0 in enumerate((0, 0.011, 0.022)):
            m = t >= t0
            env[m] += np.exp(-(t[m] - t0) * (160 if i < 2 else 14))
        x = _filtro(ruido, "bandpass", (900, 3200)) * env
    elif nombre == "hihat":
        x = _filtro(ruido, "highpass", 7000) * np.exp(-t * 85)
    elif nombre == "hihat_abierto":
        x = _filtro(ruido, "highpass", 6500) * np.exp(-t * 11)
    elif nombre == "shaker":
        x = _filtro(ruido, "bandpass", (4000, 10000)) * np.minimum(1, t / 0.012) * np.exp(-t * 35)
    elif nombre == "aro":
        x = 0.6 * np.sin(2 * np.pi * 1650 * t) * np.exp(-t * 110) + 0.5 * _filtro(ruido, "highpass", 2500) * np.exp(-t * 90)
    elif nombre == "escobilla":
        x = _filtro(ruido, "bandpass", (1500, 6000)) * np.minimum(1, t / 0.02) * np.exp(-t * 14)
    elif nombre == "ruido_8bit":
        cuantizado = np.sign(ruido[:: 8].repeat(8)[:n])
        x = cuantizado * np.exp(-t * 30) * 0.6 + np.sin(2 * np.pi * np.cumsum(60 + 120 * np.exp(-t / 0.02)) / TASA) * np.exp(-t * 12)
    else:
        x = ruido * np.exp(-t * 50)
    x = np.asarray(x, dtype=np.float32)
    return x / (np.abs(x).max() + 1e-9)


VOLUMEN_PERCUSION = {"bombo": 1.0, "redoblante": 0.55, "redoblante_grande": 0.6, "palmas": 0.5, "hihat": 0.18,
                     "hihat_abierto": 0.16, "shaker": 0.14, "aro": 0.3, "escobilla": 0.2, "tom": 0.75, "ruido_8bit": 0.5}


# ------------------------------------------------------------------ secuenciador


def _sumar(buf: np.ndarray, inicio: int, x: np.ndarray, ganancia: float) -> None:
    if inicio >= len(buf) or inicio < 0:
        return
    largo = min(len(x), len(buf) - inicio)
    buf[inicio:inicio + largo] += x[:largo] * ganancia


def _golpes(ritmo: str, compas: int) -> list[tuple[int, str]]:
    """Pasos (0-15) con nota en este compás, según un patrón de 16 o 32 pasos."""
    tramo = ritmo[(compas % (len(ritmo) // 16)) * 16:][:16]
    return [(i, c) for i, c in enumerate(tramo) if c != "."]


def generar(genero: str, duracion: float, semilla: int = 0) -> np.ndarray:
    g = GENEROS.get(genero) or GENEROS["corporativo"]
    rng = np.random.default_rng(semilla)
    n = int(duracion * TASA)
    buf = np.zeros(n + TASA * 2, dtype=np.float32)
    tonica = int(rng.integers(-4, 4))
    semicorchea = 60 / g.bpm / 4
    compases = int(duracion / (16 * semicorchea)) + 2

    def momento(compas: int, paso: int) -> int:
        t = (compas * 16 + paso) * semicorchea + (g.swing * semicorchea if paso % 2 else 0)
        return int(t * TASA)

    for c in range(compases):
        acorde = ACORDES[g.progresion[(c // g.compases_por_acorde) % len(g.progresion)]]
        # instrumentos con altura
        for parte, rol in ((g.acordes, "acordes"), (g.bajo, "bajo"), (g.arpegio, "arpegio")):
            if parte is None:
                continue
            golpes = _golpes(parte.ritmo, c)
            for j, (paso, marca) in enumerate(golpes):
                siguiente = golpes[j + 1][0] if j + 1 < len(golpes) else 16
                dur = max(1, siguiente - paso) * semicorchea
                vel = (1.15 if marca == "X" else 1.0) * float(rng.uniform(0.85, 1.0))
                if rol == "acordes":
                    notas = [60 + tonica + s for s in acorde]
                elif rol == "bajo":
                    raiz = acorde[0] % 12
                    raiz = raiz - 12 if raiz > 6 else raiz
                    notas = [36 + tonica + raiz + {"o": 12, "5": 7}.get(marca, 0)]
                else:
                    tonos = sorted(acorde) + [acorde[0] + 12]
                    subida = tonos + tonos[-2:0:-1]  # sube y baja: 1-3-5-8-5-3
                    notas = [60 + tonica + subida[j % len(subida)]]
                largo = int((dur + 0.35) * TASA)
                for nota in notas:
                    x = _instrumento(parte.instrumento, _midi(nota + 12 * parte.octava), largo)
                    # suelta la nota al terminar su duración
                    corte = int(dur * TASA)
                    if corte < largo:
                        x[corte:] *= np.exp(-np.arange(largo - corte) / (0.08 * TASA)).astype(np.float32)
                    _sumar(buf, momento(c, paso), x, parte.volumen * vel / (len(notas) ** 0.5))
        # batería
        if c < g.entrada:
            continue
        for instrumento, patron in g.bateria.items():
            muestra = _percusion(instrumento)
            for paso, marca in _golpes(patron, c):
                if instrumento == "bombo" and c % 8 == 7 and paso >= 8 and g.relleno:
                    continue  # respiro antes del cambio de frase
                vel = (1.2 if marca == "X" else 1.0) * float(rng.uniform(0.8, 1.0))
                if instrumento in ("hihat", "shaker", "escobilla") and paso % 4:
                    vel *= 0.7  # acentos en los tiempos
                _sumar(buf, momento(c, paso), muestra, VOLUMEN_PERCUSION.get(instrumento, 0.4) * vel * g.volumen_bateria)
        if g.relleno and c % 4 == 3 and c >= g.entrada:
            muestra = _percusion("redoblante")
            for k, paso in enumerate((12, 13, 14, 15)):
                _sumar(buf, momento(c, paso), muestra, 0.3 + 0.08 * k)

    mezcla = buf[:n]
    if g.vinilo:
        crujido = np.zeros(n, dtype=np.float32)
        posiciones = rng.integers(0, n, size=int(duracion * 25))
        crujido[posiciones] = rng.uniform(-0.5, 0.5, size=len(posiciones)).astype(np.float32)
        mezcla = mezcla + _filtro(crujido, "highpass", 2000) * 0.25 + rng.standard_normal(n).astype(np.float32) * 0.003
    if g.paso_bajo:
        mezcla = _filtro(mezcla, "lowpass", g.paso_bajo)
    mezcla = _filtro(mezcla, "highpass", 32)
    # volumen parejo entre géneros (por energía, no por pico) y saturación suave para que nada recorte
    rms = float(np.sqrt(np.mean(mezcla ** 2))) + 1e-9
    mezcla = np.tanh(mezcla * (0.16 / rms) * 1.2) / 1.2
    t = np.arange(n) / TASA
    mezcla *= np.minimum(1, t / 0.8) * np.minimum(1, (duracion - t) / 1.5)
    return mezcla.astype(np.float32)
