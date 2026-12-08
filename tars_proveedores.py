"""TARS · conexión rápida: servicios de modelos compatibles con la API de OpenAI listos para usar.

Para quien prueba TARS sin OmniRoute: elige uno, TARS rellena la dirección y el modelo, abre la página
donde se saca la clave (gratis en Gemini y Groq) y, al guardar, elige solo el mejor modelo disponible
de esa cuenta. Sin Qt (se prueba sin ventanas).
"""
from __future__ import annotations

PRESETS = {
    "gemini": {
        "name": "Google Gemini · gratis, ve imágenes",
        "url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        # Medido el 7-12-2026 con una clave nueva del plan gratis: «flash-lite» responde en ~1 s; «flash-latest»
        # daba 503 (saturado) y «2.5-flash» ya no está disponible para cuentas nuevas. Los alias «-latest» los
        # mantiene Google, así que no caducan.
        "model": "gemini-flash-lite-latest",
        "prefer": ("gemini-flash-lite-latest", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite",
                   "gemini-3-flash-preview"),
        "contains": ("flash-lite", "flash"),
        "key_url": "https://aistudio.google.com/apikey",
        "needs_key": True,
        "note": "Clave gratis con tu cuenta de Google (Google AI Studio). Con límite de mensajes por minuto "
                "y por día. Ve imágenes: sirve para «mira mi pantalla» y el copiloto.",
    },
    "groq": {
        "name": "Groq · gratis, muy rápido",
        "url": "https://api.groq.com/openai/v1",
        "model": "llama-3.3-70b-versatile",
        "prefer": ("llama-3.3-70b-versatile", "openai/gpt-oss-120b", "openai/gpt-oss-20b",
                   "llama-3.1-8b-instant"),
        "contains": ("llama", "gpt-oss"),
        "key_url": "https://console.groq.com/keys",
        "needs_key": True,
        "note": "Clave gratis en console.groq.com. Respuestas muy rápidas; con límite de uso. "
                "Los modelos por defecto no ven imágenes.",
    },
    "openrouter": {
        "name": "OpenRouter · modelos gratis y de pago",
        "url": "https://openrouter.ai/api/v1",
        "model": "",
        "prefer": (),
        "contains": (":free",),
        "key_url": "https://openrouter.ai/keys",
        "needs_key": True,
        "note": "Una clave para muchos modelos. TARS elige uno de los marcados como gratis (:free).",
    },
    "lmstudio": {
        "name": "LM Studio · en tu PC, sin internet",
        "url": "http://localhost:1234/v1",
        "model": "",
        "prefer": (),
        "contains": (),
        "key_url": "https://lmstudio.ai",
        "needs_key": False,
        "note": "Instala LM Studio, descarga un modelo y activa su servidor local (Developer → Start). "
                "No necesita clave. Va tan rápido como tu PC.",
    },
    "ollama": {
        "name": "Ollama · en tu PC, sin internet",
        "url": "http://localhost:11434/v1",
        "model": "",
        "prefer": (),
        "contains": (),
        "key_url": "https://ollama.com/download",
        "needs_key": False,
        "note": "Instala Ollama y descarga un modelo (p. ej. «ollama pull llama3.2»). No necesita clave.",
    },
}
ORDER = ("gemini", "groq", "openrouter", "lmstudio", "ollama")
_SKIP = ("embed", "tts", "audio", "image-generation", "imagen", "whisper", "guard", "moderation", "veo",
         "native-audio", "live", "transcribe", "realtime", "aqa")


def clean_id(model_id):
    """Gemini devuelve «models/gemini-2.5-flash»: el chat quiere «gemini-2.5-flash»."""
    s = str(model_id or "").strip()
    return s[len("models/"):] if s.startswith("models/") else s


def chat_models(ids):
    """Solo modelos de chat (fuera embeddings, voz, imagen…)."""
    out = []
    for i in ids or []:
        c = clean_id(i)
        if c and not any(k in c.lower() for k in _SKIP) and c not in out:
            out.append(c)
    return out


def pick_model(preset_key, ids, current=""):
    """El mejor modelo de la lista del servidor para ese servicio. Si el actual existe, se respeta."""
    p = PRESETS.get(preset_key) or {}
    models = chat_models(ids)
    if not models:
        return current or p.get("model", "")
    if current and clean_id(current) in models:
        return clean_id(current)
    for want in p.get("prefer", ()):
        for m in models:
            if m == want or m.startswith(want + "-") and "lite" not in m and "preview" not in m:
                return m
    for want in p.get("prefer", ()):
        for m in models:
            if m.startswith(want):
                return m
    for frag in p.get("contains", ()):
        hits = [m for m in models if frag in m.lower() and ("lite" in frag or "lite" not in m.lower())]
        if hits:
            return sorted(hits)[0] if frag == ":free" else hits[0]
    return models[0]


def preset_for_url(url):
    """¿Esta dirección es la de un servicio de conexión rápida? Devuelve su clave o None."""
    u = str(url or "").strip().rstrip("/").lower()
    for key, p in PRESETS.items():
        if u == p["url"].rstrip("/").lower():
            return key
    return None
