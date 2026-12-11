"""Capa de IA de Cotorra: el resto del código pide "una estrategia", "guiones" o "describí esta foto" y no sabe
qué proveedor responde.

Proveedores (COTORRA_PROVEEDOR en el .env):
- groq:      GroqCloud, API compatible con OpenAI (clave en GROQ_API_KEY). Salidas estructuradas nativas en modo
             estricto (el modelo queda obligado a respetar el esquema); si un modelo no las soporta, se usa el
             método de Ollama.
- ollama:    Ollama Cloud, por su API compatible con OpenAI (https://ollama.com/v1, clave en OLLAMA_API_KEY).
             No garantiza salidas estructuradas en la nube: se pide el JSON en el texto, se valida con Pydantic
             y, si no cumple, se reintenta mostrándole al modelo el error.
- anthropic: Claude, con salida estructurada nativa y respaldo automático si un modelo declina un pedido.

Cada llamada registra los tokens y un costo estimado en la base del negocio (tabla uso_ia).
"""
from __future__ import annotations

import json
import re
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from .config import CONFIG

T = TypeVar("T", bound=BaseModel)

# Modelos por tarea cuando no se configuran (COTORRA_MODELO / _AGENTE / _VISION).
DEFECTO = {
    "ollama": {"texto": "deepseek-v4.1-flash", "agente": "deepseek-v4.1-flash", "vision": "gemma4:31b"},
    "groq": {"texto": "openai/gpt-oss-120b", "agente": "openai/gpt-oss-120b", "vision": "qwen/qwen3.8-27b"},
    "anthropic": {"texto": "claude-opus-5-5", "agente": "claude-opus-5-5", "vision": "claude-opus-5-5"},
}

# Precios en USD por millón de tokens (entrada, salida), para estimar el costo. Fuentes: ollama.com/pricing y
# platform.claude.com (noviembre 2026). clef no publica precio de salida: se toma igual al de entrada.
PRECIOS = {
    # Ollama Cloud (precio normal; deepseek cobra la mitad fuera de 12 a 18 UTC y los fines de semana)
    "beam": (0.125, 0.40), "glm-5.2": (1.40, 4.40), "glm-5.3": (1.40, 4.40), "glm-5.3-flash": (0.15, 0.50),
    "kimi-k3": (3.00, 15.00), "minimax-m3": (0.60, 2.40), "clef": (0.24, 0.24), "hy4": (0.834, 2.501),
    "nemotron-3-super": (0.015, 0.60), "kimi-k2.6": (0.95, 4.00), "mistral-large-4": (0.70, 2.10),
    "gemma4": (0.14, 0.40), "gpt-oss:20b": (0.07, 0.30), "deepseek-v4-pro": (1.32, 3.96),
    "muse-spark-open": (1.25, 4.25), "mimo-v2.6-pro": (0.435, 0.87), "gpt-oss:120b": (0.15, 0.60),
    "kimi-k3.1-pro": (2.00, 10.00), "minimax-m3.1-flash": (0.15, 0.60), "kimi-k2.7-code": (0.95, 4.00),
    "deepseek-v4.1-flash": (0.30, 1.20), "mimo-v2.6-flash": (0.14, 0.28), "nemotron-3-ultra": (0.10, 3.00),
    "inkling-2-small": (0.30, 1.00),
    # GroqCloud
    "openai/gpt-oss-120b": (0.15, 0.60), "openai/gpt-oss-20b": (0.075, 0.30), "qwen/qwen3.8-27b": (0.80, 4.00),
    "openai/gpt-oss-safeguard-20b": (0.075, 0.30),
    # Claude
    "claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50),
    "claude-opus-5": (5.0, 25.0), "claude-fable-5-2": (8.0, 40.0),
}

# Nombres de modelos de Ollama Cloud (para no confundirlos con los de Groq cuando cambia el proveedor).
MODELOS_OLLAMA = {"beam", "glm-5.2", "glm-5.3", "glm-5.3-flash", "kimi-k3", "minimax-m3", "clef", "hy4",
                  "nemotron-3-super", "kimi-k2.6", "mistral-large-4", "gemma4", "deepseek-v4-pro", "muse-spark-open",
                  "mimo-v2.6-pro", "kimi-k3.1-pro", "minimax-m3.1-flash", "kimi-k2.7-code", "deepseek-v4.1-flash",
                  "mimo-v2.6-flash", "nemotron-3-ultra", "inkling-2-small"}

# Si el modelo de Claude declina un pedido, la API lo reintenta en otro modelo dentro de la misma llamada.
_FALLBACK = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
_modo_json_no_soportado: set[str] = set()
_esquema_no_soportado: set[str] = set()


class ErrorIA(RuntimeError):
    pass


# ------------------------------------------------------------------ proveedor, modelo y consumo

def proveedor() -> str:
    elegido = CONFIG.proveedor.strip().lower()
    return elegido if elegido in ("ollama", "groq") else "anthropic"


def compatible_openai() -> bool:
    """Ollama y Groq se usan con la API de chat de OpenAI (mensajes, herramientas e imágenes en ese formato)."""
    return proveedor() != "anthropic"


def modelo(tarea: str = "texto") -> str:
    """Modelo para una tarea: texto (estrategia, guiones), agente (ciclos con herramientas) o vision (fotos)."""
    prov = proveedor()
    elegido = {"agente": CONFIG.modelo_agente, "vision": CONFIG.modelo_vision}.get(tarea) or CONFIG.modelo
    # Los nombres delatan al proveedor: Claude empieza con "claude"; Ollama no usa "/" (y sus modelos se conocen);
    # Groq suele usar "org/modelo", pero también tiene nombres sueltos (allam-2-7b), así que se descartan solo
    # los de Claude y los de Ollama.
    es_claude = elegido.startswith("claude")
    es_ollama_conocido = elegido.split(":")[0] in MODELOS_OLLAMA or ":" in elegido
    es_de_este = {"anthropic": es_claude,
                  "groq": bool(elegido) and not es_claude and not es_ollama_conocido,
                  "ollama": bool(elegido) and not es_claude and "/" not in elegido}[prov]
    if not elegido or not es_de_este:
        return DEFECTO[prov][tarea]  # el modelo configurado es de otro proveedor: se usa el de por defecto
    return elegido


def costo_estimado(nombre_modelo: str, entrada: int, salida: int) -> float | None:
    precio = PRECIOS.get(nombre_modelo) or PRECIOS.get(nombre_modelo.split(":")[0])
    if not precio:
        return None
    return round(entrada / 1e6 * precio[0] + salida / 1e6 * precio[1], 6)


def registrar_uso(tarea: str, nombre_modelo: str, entrada: int | None, salida: int | None) -> None:
    if not CONFIG.negocio:
        return
    from . import db
    entrada, salida = int(entrada or 0), int(salida or 0)
    try:
        db.registrar_uso(proveedor(), nombre_modelo, tarea, entrada, salida,
                         costo_estimado(nombre_modelo, entrada, salida))
    except Exception:  # noqa: BLE001 - registrar el consumo nunca debe frenar el trabajo
        pass


def cliente_anthropic():
    import anthropic
    return anthropic.Anthropic()


def cliente_compatible():
    return cliente_groq() if proveedor() == "groq" else cliente_ollama()


def cliente_groq():
    from openai import OpenAI

    from .oauth import ajuste
    clave = ajuste("GROQ_API_KEY")
    if not clave:
        raise ErrorIA("Falta GROQ_API_KEY en el .env (se crea en https://console.groq.com/keys).")
    # Más reintentos: en el plan gratis los límites por minuto hacen esperar (la librería respeta retry-after).
    return OpenAI(base_url=CONFIG.groq_url.rstrip("/"), api_key=clave, timeout=300, max_retries=5)


def extras_razonamiento(nombre_modelo: str) -> dict:
    """gpt-oss acepta cuánto razonar: se usa el esfuerzo configurado (low/medium/high)."""
    if "gpt-oss" not in nombre_modelo:
        return {}
    esfuerzo = CONFIG.esfuerzo if CONFIG.esfuerzo in ("low", "medium", "high") else "high"
    return {"reasoning_effort": esfuerzo}


def cliente_ollama():
    from openai import OpenAI

    from .oauth import ajuste
    clave = ajuste("OLLAMA_API_KEY")
    if not clave:
        raise ErrorIA("Falta OLLAMA_API_KEY en el .env (se crea en https://ollama.com/settings/keys).")
    return OpenAI(base_url=CONFIG.ollama_url.rstrip("/"), api_key=clave, timeout=300, max_retries=2)


# ------------------------------------------------------------------ salida estructurada

def _extraer_json(texto: str) -> str:
    texto = re.sub(r"<think>.*?</think>", "", texto or "", flags=re.S).strip()
    texto = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto.strip())
    inicio, fin = texto.find("{"), texto.rfind("}")
    if inicio == -1 or fin <= inicio:
        raise ValueError("no hay un objeto JSON en la respuesta")
    return texto[inicio:fin + 1]


def chat(cli, **pedido):
    """chat.completions que se adapta al límite de tokens por minuto.
    Groq responde 429 cuando se acumularon pedidos (la librería espera y reintenta sola) y 413 cuando este pedido
    solo (entrada + tokens de respuesta reservados, que Groq cuenta hasta unos 3-4 mil) supera el límite. En ese
    caso se reintenta una vez reservando menos respuesta; si ni así entra, hay que subir de plan."""
    import openai
    try:
        return cli.chat.completions.create(**pedido)
    except openai.APIStatusError as e:
        if e.status_code == 429 and "per day" in str(e).lower():
            espera = re.search(r"try again in ([\dhms.]+)", str(e))
            raise ErrorIA("Se terminó el cupo diario gratis de Groq (tokens por día)"
                          + (f"; se libera en {espera.group(1).split('.')[0]}s" if espera else "")
                          + ". Para uso real pasá al plan Developer (https://console.groq.com/settings/billing).") from e
        if not (e.status_code == 413 and "per minute" in str(e).lower()):
            raise
        numeros = re.search(r"Limit (\d+), Requested (\d+)", str(e))
        reservado = min(int(pedido.get("max_tokens") or RESERVA_GROQ), RESERVA_GROQ)
        nuevo = reservado - (int(numeros.group(2)) - int(numeros.group(1))) - 300 if numeros else 0
        if nuevo >= RESPUESTA_MINIMA:
            try:
                return cli.chat.completions.create(**{**pedido, "max_tokens": nuevo})
            except openai.APIStatusError as e2:
                if not (e2.status_code == 413 and "per minute" in str(e2).lower()):
                    raise
        raise ErrorIA("El pedido no entra en el límite de tokens por minuto del plan gratis de Groq. Para uso "
                      "real pasá al plan Developer (https://console.groq.com/settings/billing).") from e


RESERVA_GROQ = 4000       # respuesta que Groq cuenta como máximo dentro del límite por minuto (medido: ~3-4 mil)
RESPUESTA_MINIMA = 1500   # menos que esto no alcanza ni para un guion


def _crear_ollama(cli, tarea: str, **pedido):
    """chat.completions con modo JSON si el modelo lo acepta; si no, sin él (y se recuerda para la próxima)."""
    import openai
    nombre = pedido["model"]
    if tarea != "agente" and nombre not in _modo_json_no_soportado and pedido.pop("json", False):
        try:
            return chat(cli, response_format={"type": "json_object"}, **pedido)
        except openai.BadRequestError:
            _modo_json_no_soportado.add(nombre)
    pedido.pop("json", None)
    return chat(cli, **pedido)


def _estructurado_nativo(sistema: str, pedido: str, formato: type[T], tarea: str) -> T | None:
    """Groq: response_format json_schema estricto. Devuelve None si el modelo no lo soporta (se usa el respaldo)."""
    import openai
    from openai.lib._pydantic import to_strict_json_schema
    nombre = modelo("texto")
    if nombre in _esquema_no_soportado:
        return None
    cli = cliente_compatible()
    formato_respuesta = {"type": "json_schema", "json_schema": {
        "name": formato.__name__, "schema": to_strict_json_schema(formato), "strict": True}}
    mensajes = [{"role": "system", "content": sistema}, {"role": "user", "content": pedido}]
    for _ in range(3):
        try:
            respuesta = chat(cli, model=nombre, messages=mensajes, max_tokens=16000,
                             response_format=formato_respuesta, **extras_razonamiento(nombre))
        except openai.BadRequestError as e:
            texto = str(e).lower()
            if any(x in texto for x in ("json_validate_failed", "failed to generate", "does not match the expected",
                                        "failed to validate json", "max completion tokens reached")):
                continue  # la respuesta salió cortada, inválida o le faltó un campo: se reintenta (el formato sí anda)
            if ("schema" in texto or "response_format" in texto) and ("support" in texto or "invalid" in texto):
                _esquema_no_soportado.add(nombre)  # este modelo no acepta json_schema: se usa el respaldo
                return None
            raise
        uso = respuesta.usage
        registrar_uso(tarea, nombre, getattr(uso, "prompt_tokens", 0), getattr(uso, "completion_tokens", 0))
        try:
            return formato.model_validate_json(_extraer_json(respuesta.choices[0].message.content or ""))
        except (ValueError, ValidationError):
            continue  # muy raro en modo estricto (p. ej. respuesta cortada): se reintenta una vez
    return None


def _estructurado_ollama(sistema: str, pedido: str, formato: type[T], tarea: str) -> T:
    esquema = json.dumps(formato.model_json_schema(), ensure_ascii=False)
    instrucciones = (f"{sistema}\n\nFORMATO DE RESPUESTA: respondé únicamente con un objeto JSON válido que cumpla "
                     f"este JSON Schema, con todos los campos obligatorios, sin texto antes ni después y sin ```.\n"
                     f"{esquema}")
    mensajes = [{"role": "system", "content": instrucciones}, {"role": "user", "content": pedido}]
    cli, nombre = cliente_compatible(), modelo("texto")
    error = ""
    for _ in range(3):
        respuesta = _crear_ollama(cli, tarea, model=nombre, messages=mensajes, max_tokens=16000, json=True,
                                  **extras_razonamiento(nombre))
        uso = respuesta.usage
        registrar_uso(tarea, nombre, getattr(uso, "prompt_tokens", 0), getattr(uso, "completion_tokens", 0))
        eleccion = respuesta.choices[0]
        texto = eleccion.message.content or ""
        if eleccion.finish_reason == "length":
            error = "la respuesta quedó cortada por largo"
        else:
            try:
                return formato.model_validate_json(_extraer_json(texto))
            except (ValueError, ValidationError) as e:
                error = str(e)[:1500]
        # Se le muestra el error al modelo y se pide el objeto corregido completo.
        mensajes += [{"role": "assistant", "content": texto[:6000]},
                     {"role": "user", "content": f"Esa respuesta no sirve: {error}. Devolvé el objeto JSON completo "
                                                  "y corregido, cumpliendo el esquema, solo el JSON."}]
    raise ErrorIA(f"El modelo {nombre} no devolvió un JSON válido después de 3 intentos ({error[:200]}).")


def _estructurado_anthropic(sistema: str, pedido: str, formato: type[T], esfuerzo: str | None, tarea: str) -> T:
    nombre = modelo("texto")
    with cliente_anthropic().beta.messages.stream(
        model=nombre,
        max_tokens=32000,
        system=sistema,
        messages=[{"role": "user", "content": pedido}],
        thinking={"type": "adaptive"},
        output_config={"effort": esfuerzo or CONFIG.esfuerzo},
        output_format=formato,
        **_FALLBACK,
    ) as stream:
        respuesta = stream.get_final_message()
    registrar_uso(tarea, nombre, respuesta.usage.input_tokens, respuesta.usage.output_tokens)
    if respuesta.stop_reason == "refusal":
        raise ErrorIA("El modelo declinó el pedido.")
    if respuesta.stop_reason == "max_tokens":
        raise ErrorIA("La respuesta quedó cortada (max_tokens).")
    salida = respuesta.parsed_output
    if salida is None:
        raise ErrorIA("No se pudo interpretar la respuesta del modelo.")
    return salida


def estructurado(sistema: str, pedido: str, formato: type[T], esfuerzo: str | None = None,
                 tarea: str = "texto") -> T:
    """Pide una respuesta que cumpla el modelo Pydantic `formato` y la devuelve validada."""
    if proveedor() == "groq":
        salida = _estructurado_nativo(sistema, pedido, formato, tarea)
        if salida is not None:
            return salida
    if compatible_openai():
        return _estructurado_ollama(sistema, pedido, formato, tarea)
    return _estructurado_anthropic(sistema, pedido, formato, esfuerzo, tarea)


# ------------------------------------------------------------------ imágenes

def describir_imagen(imagen_base64: str, pedido: str, tipo_mime: str = "image/jpeg") -> str:
    """Describe una imagen en una frase (para la biblioteca de fotos del negocio)."""
    nombre = modelo("vision")
    if compatible_openai():
        respuesta = chat(cliente_compatible(), model=nombre, max_tokens=800, messages=[{
            "role": "user", "content": [
                {"type": "text", "text": pedido},
                {"type": "image_url", "image_url": {"url": f"data:{tipo_mime};base64,{imagen_base64}"}},
            ]}])
        uso = respuesta.usage
        registrar_uso("vision", nombre, getattr(uso, "prompt_tokens", 0), getattr(uso, "completion_tokens", 0))
        texto = respuesta.choices[0].message.content or ""
    else:
        respuesta = cliente_anthropic().beta.messages.create(
            model=nombre,
            max_tokens=2000,
            thinking={"type": "adaptive"},
            output_config={"effort": "low"},
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": tipo_mime, "data": imagen_base64}},
                {"type": "text", "text": pedido},
            ]}],
            **_FALLBACK,
        )
        registrar_uso("vision", nombre, respuesta.usage.input_tokens, respuesta.usage.output_tokens)
        if respuesta.stop_reason == "refusal":
            raise ErrorIA("El modelo no describió la imagen.")
        texto = " ".join(b.text for b in respuesta.content if b.type == "text")
    texto = re.sub(r"<think>.*?</think>", "", texto, flags=re.S)
    return texto.strip().strip('"')[:300]
