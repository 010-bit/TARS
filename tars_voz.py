"""TARS · voz: síntesis de voz en segundo plano y temporales de audio seguros.

Motores:
  • edge       (por defecto) voces neuronales de Microsoft Edge: gratis, sin clave ni límite mensual
              y casi sin RAM (medido en tu PC: ~48 MB el proceso y ~0,7 s hasta el primer audio).
              Necesita internet; sin conexión TARS solo escribe.   python -m pip install edge-tts
  • elevenlabs voces de ElevenLabs con tu clave (el plan gratis da ~10 min de voz al mes).
  • kokoro    Kokoro-82M corriendo en tu PC, sin internet tras la primera
              descarga (~330 MB, automática), pero ocupa ~1,5 GB de RAM mientras está cargado.
              Instalación (Python 3.10–3.12):   python -m pip install kokoro soundfile
  • omniroute síntesis a través de un servidor compatible con OpenAI (/audio/speech),
              p. ej. OmniRoute, con su modelo y voz. Usa la URL y la clave de la conexión del chat.

Configuración: lo más cómodo es ⚙ AJUSTES → VOZ en la interfaz (se guarda en
~/.tars/config.json). También puedes cambiar los valores DEFAULT_* de abajo o usar
variables de entorno, que tienen prioridad: TARS_TTS_ENGINE, TARS_KOKORO_VOICE,
TARS_KOKORO_LANG, TARS_KOKORO_SPEED, TARS_TTS_MODEL, TARS_TTS_VOICE, TARS_TTS_FORMAT.

Autoprueba (sintetiza con tu configuración real y lo reproduce en Windows):
    python tars_voz.py "Hola, soy TARS."
"""
from __future__ import annotations

import glob
import importlib.util
import io
import json
import logging
import os
import queue
import re
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path
from typing import Callable, Optional

# ↓↓↓ Valores por defecto (se pueden cambiar aquí o desde ⚙ AJUSTES → VOZ) ↓↓↓
DEFAULT_TTS_ENGINE = "edge"            # "edge" (gratis, nube), "elevenlabs" (nube), "kokoro" (local) u "omniroute"
DEFAULT_KOKORO_VOICE = "em_alex"       # voz masculina en español
DEFAULT_KOKORO_LANG = "e"              # pronunciación: e = español
DEFAULT_KOKORO_SPEED = 1.0
DEFAULT_TTS_MODEL = ""                 # solo para el motor omniroute
DEFAULT_TTS_VOICE = ""
DEFAULT_TTS_FORMAT = "wav"

TTS_TIMEOUT = os.getenv("TARS_TTS_TIMEOUT", "90")
TTS_MAX_CHARS = os.getenv("TARS_TTS_MAX_CHARS", "3500")

ENGINES = {"edge": "Edge · voces de Microsoft, gratis (nube, casi sin RAM)",
           "elevenlabs": "ElevenLabs · voces realistas (nube, con créditos)", "kokoro": "Kokoro · local en tu PC",
           "omniroute": "OmniRoute · servidor TTS"}

# Edge (servicio «Leer en voz alta» de Microsoft Edge, vía el paquete edge-tts): sin clave.
EDGE_DEFAULT_VOICE = "es-CO-GonzaloNeural"
EDGE_VOICES = {
    "es-CO-GonzaloNeural": "Gonzalo · Colombia, masculina (recomendada)",
    "es-MX-JorgeNeural": "Jorge · México, masculina",
    "es-ES-AlvaroNeural": "Álvaro · España, masculina",
    "es-AR-TomasNeural": "Tomás · Argentina, masculina",
    "es-US-AlonsoNeural": "Alonso · EE. UU., masculina",
    "es-CL-LorenzoNeural": "Lorenzo · Chile, masculina",
    "es-PE-AlexNeural": "Alex · Perú, masculina",
    "es-VE-SebastianNeural": "Sebastián · Venezuela, masculina",
    "es-UY-MateoNeural": "Mateo · Uruguay, masculina",
    "es-CO-SalomeNeural": "Salomé · Colombia, femenina",
    "es-MX-DaliaNeural": "Dalia · México, femenina",
    "es-ES-ElviraNeural": "Elvira · España, femenina",
}
EDGE_VOICE_RE = re.compile(r"[a-z]{2,3}-[A-Z]{2}-[A-Za-z]+(?:Multilingual)?Neural")
EDGE_CHUNK = 170                                    # frase a frase: la primera suena mientras llega la siguiente
EDGE_OFFLINE_WAIT = 30.0                            # tras un fallo de red, no se reintenta en 30 s

# ElevenLabs (https://elevenlabs.io/docs): la clave se crea en elevenlabs.io → My Account → API Keys.
ELEVEN_API = "https://api.elevenlabs.io"
ELEVEN_DEFAULT_VOICE = "JBFqnCBsd6RMkjVDRZzb"      # «George», voz predeterminada de todas las cuentas
ELEVEN_DEFAULT_MODEL = "eleven_flash_v2_5"
ELEVEN_MODELS = {
    "eleven_flash_v2_5": "Flash v2.5 · la más rápida y la mitad de créditos (recomendada)",
    "eleven_v4_turbo": "v4 Turbo · expresiva y rápida",
    "eleven_multilingual_v2": "Multilingual v2 · la más estable en textos largos",
    "eleven_v3": "v3 · muy expresiva (más lenta)",
    "eleven_v4": "v4 · la más expresiva (más lenta)",
}
ELEVEN_RATE = 24000                                 # pcm_24000: disponible en todos los planes
ELEVEN_CHUNK = 320                                  # frases cortas: la primera suena antes
ELEVEN_ERRORS = {
    "quota_exceeded": "Se acabaron los créditos de ElevenLabs de este mes (elevenlabs.io → Subscription).",
    "invalid_api_key": "La clave de ElevenLabs no es válida: revísala en ⚙ AJUSTES → VOZ.",
    "voice_not_found": "Esa voz de ElevenLabs no existe en tu cuenta: elige otra en ⚙ AJUSTES → VOZ.",
    "detected_unusual_activity": "ElevenLabs bloqueó el plan gratuito por «actividad inusual» (pasa con VPN o "
                                 "proxies); desactívalos o usa un plan de pago.",
    "missing_permissions": "La clave de ElevenLabs no tiene permiso de «Text to Speech»: créala con ese permiso.",
    "too_many_concurrent_requests": "ElevenLabs está saturado para tu plan; inténtalo en unos segundos.",
}
SUPPORTED_FORMATS = {"wav", "mp3", "opus", "aac", "flac"}
MAX_AUDIO_BYTES = 32 * 1024 * 1024
TEMP_PREFIX = "tars-voice-"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
KOKORO_REPO = "hexgrad/Kokoro-82M"
KOKORO_RATE = 24000
KOKORO_CHUNK = 350          # frases más cortas = la primera parte suena antes

# Idiomas de pronunciación de Kokoro (el texto se lee con las reglas de este idioma).
KOKORO_LANGS = {"e": "Español", "a": "Inglés (EE. UU.)", "b": "Inglés (Reino Unido)",
                "f": "Francés", "i": "Italiano", "p": "Portugués (Brasil)", "h": "Hindi",
                "j": "Japonés", "z": "Chino mandarín"}

# Voces de Kokoro-82M. La primera letra indica su idioma nativo; la segunda, f/m = femenina/masculina.
KOKORO_VOICES = {
    "em_alex": "Alex · español, masculina (recomendada para TARS)",
    "em_santa": "Santa · español, masculina grave",
    "ef_dora": "Dora · español, femenina",
    "am_onyx": "Onyx · inglés EE. UU., masculina grave",
    "am_adam": "Adam · inglés EE. UU., masculina",
    "am_michael": "Michael · inglés EE. UU., masculina",
    "am_fenrir": "Fenrir · inglés EE. UU., masculina",
    "am_eric": "Eric · inglés EE. UU., masculina",
    "am_echo": "Echo · inglés EE. UU., masculina",
    "am_liam": "Liam · inglés EE. UU., masculina",
    "am_puck": "Puck · inglés EE. UU., masculina",
    "am_santa": "Santa · inglés EE. UU., masculina",
    "bm_george": "George · inglés RU, masculina",
    "bm_lewis": "Lewis · inglés RU, masculina",
    "bm_daniel": "Daniel · inglés RU, masculina",
    "bm_fable": "Fable · inglés RU, masculina",
    "af_heart": "Heart · inglés EE. UU., femenina",
    "af_bella": "Bella · inglés EE. UU., femenina",
    "af_nicole": "Nicole · inglés EE. UU., femenina",
    "af_sarah": "Sarah · inglés EE. UU., femenina",
    "af_sky": "Sky · inglés EE. UU., femenina",
    "bf_emma": "Emma · inglés RU, femenina",
    "bf_isabella": "Isabella · inglés RU, femenina",
    "im_nicola": "Nicola · italiano, masculina",
    "if_sara": "Sara · italiano, femenina",
    "pm_alex": "Alex · portugués, masculina",
    "pf_dora": "Dora · portugués, femenina",
    "ff_siwis": "Siwis · francés, femenina",
}

LOGGER = logging.getLogger("tars.voz")


def kokoro_installed() -> bool:
    return importlib.util.find_spec("kokoro") is not None


def edge_installed() -> bool:
    return importlib.util.find_spec("edge_tts") is not None


def voice_settings_from_env(settings=None):
    """Parámetros para VoiceEngine (sin base_url/api_key/event_sink).

    Prioridad: variable de entorno > ajustes guardados (⚙ AJUSTES → VOZ) > valores de este archivo."""
    s = settings or {}
    def num(raw, default):
        try:
            return float(raw)
        except (TypeError, ValueError):
            return default
    def pick(env, key, default):
        return (os.getenv(env) or str(s.get(key) or "").strip() or default or "").strip()
    engine = pick("TARS_TTS_ENGINE", "tts_engine", DEFAULT_TTS_ENGINE).lower()
    return {
        "engine": engine if engine in ENGINES else DEFAULT_TTS_ENGINE,
        "kokoro_voice": pick("TARS_KOKORO_VOICE", "kokoro_voice", DEFAULT_KOKORO_VOICE),
        "kokoro_lang": pick("TARS_KOKORO_LANG", "kokoro_lang", DEFAULT_KOKORO_LANG).lower(),
        "kokoro_speed": max(0.5, min(2.0, num(os.getenv("TARS_KOKORO_SPEED") or s.get("kokoro_speed"),
                                              DEFAULT_KOKORO_SPEED))),
        "model": pick("TARS_TTS_MODEL", "tts_model", DEFAULT_TTS_MODEL),
        "voice": pick("TARS_TTS_VOICE", "tts_voice", DEFAULT_TTS_VOICE),
        "response_format": pick("TARS_TTS_FORMAT", "tts_format", DEFAULT_TTS_FORMAT).lower() or "wav",
        "timeout": num(TTS_TIMEOUT, 90.0),
        "max_chars": int(num(TTS_MAX_CHARS, 3500)),
        "edge_voice": pick("TARS_EDGE_VOICE", "edge_voice", EDGE_DEFAULT_VOICE),
        "edge_speed": max(0.5, min(2.0, num(os.getenv("TARS_EDGE_SPEED") or s.get("edge_speed"), 1.0))),
        "edge_pitch": max(-30.0, min(30.0, num(os.getenv("TARS_EDGE_PITCH") or s.get("edge_pitch"), 0.0))),
        "eleven_api_key": (os.getenv("TARS_ELEVEN_API_KEY") or str(s.get("eleven_api_key") or "")).strip(),
        "eleven_voice": pick("TARS_ELEVEN_VOICE", "eleven_voice", ELEVEN_DEFAULT_VOICE),
        "eleven_model": pick("TARS_ELEVEN_MODEL", "eleven_model", ELEVEN_DEFAULT_MODEL),
        "eleven_settings": {
            "stability": max(0.0, min(1.0, num(s.get("eleven_stability"), 0.45))),
            "similarity_boost": max(0.0, min(1.0, num(s.get("eleven_similarity"), 0.8))),
            "style": max(0.0, min(1.0, num(s.get("eleven_style"), 0.15))),
            "speed": max(0.7, min(1.2, num(s.get("eleven_speed"), 1.0))),
        },
    }


def config_problem(cfg):
    """Mensaje legible si la configuración de voz no puede funcionar; None si está bien."""
    if cfg.get("engine") == "edge":
        if not edge_installed():
            return "Falta edge-tts para la voz gratis. En la terminal ejecuta:  python -m pip install edge-tts"
        if not EDGE_VOICE_RE.fullmatch(cfg.get("edge_voice") or ""):
            return "Voz de Edge no válida (ejemplo: es-CO-GonzaloNeural): elige una en ⚙ AJUSTES → VOZ."
        return None
    if cfg.get("engine") == "elevenlabs":
        if not cfg.get("eleven_api_key"):
            return ("Falta la clave de ElevenLabs: pégala en ⚙ AJUSTES → VOZ (elevenlabs.io → My Account → "
                    "API Keys).")
        if not re.fullmatch(r"[A-Za-z0-9]{8,40}", cfg.get("eleven_voice") or ""):
            return "Voz de ElevenLabs no válida: elige una en ⚙ AJUSTES → VOZ."
        return None
    if cfg.get("engine") == "kokoro":
        if not kokoro_installed():
            return ("Kokoro no está instalado. En la terminal ejecuta:  "
                    "python -m pip install kokoro soundfile   (luego reinicia TARS)")
        if not re.fullmatch(r"[a-z]{2}_[a-z0-9]+", cfg.get("kokoro_voice") or ""):
            return "Voz de Kokoro no válida (ejemplo: em_alex)."
        if cfg.get("kokoro_lang") not in KOKORO_LANGS:
            return "Idioma de pronunciación de Kokoro no válido."
        return None
    if not cfg.get("model") or not cfg.get("voice"):
        return "Voz de OmniRoute sin configurar: escribe el modelo TTS y la voz en ⚙ AJUSTES → VOZ."
    if not cfg.get("base_url_ok", True):
        return "Falta la URL del servidor: configúrala en ⚙ AJUSTES → CONEXIÓN."
    return None


def clean_for_speech(text):
    """Quita adornos de markdown, código y URLs para que el TTS no los lea en voz alta.

    Cada línea se cierra con un punto si no tiene puntuación, para que la voz haga pausa."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"```.*?```", "\n(bloque de código omitido)\n", text, flags=re.S)
    text = re.sub(r"`([^`\n]*)`", r"\1", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", "enlace", text)
    lines = []
    for raw in text.split("\n"):
        line = re.sub(r"^\s*(?:#{1,6}\s+|>\s*|[-*+•]\s+)", "", raw)
        line = line.replace("**", "").replace("~~", "").replace("*", "")
        line = " ".join(line.split())
        if not line or set(line) <= set("-=_|: "):
            continue
        if line[-1] not in ".!?…:;,":
            line += "."
        lines.append(line)
    return " ".join(lines)


def cleanup_stale_files(max_age=3600):
    """Borra audios temporales que quedaron de ejecuciones anteriores (cierres bruscos)."""
    now = time.time()
    for path in glob.glob(os.path.join(tempfile.gettempdir(), TEMP_PREFIX + "*")):
        try:
            if now - os.path.getmtime(path) > max_age:
                os.unlink(path)
        except OSError:
            pass


def pcm_to_wav(samples, rate=KOKORO_RATE):
    """Audio float (-1..1, mono) → bytes WAV de 16 bits."""
    import numpy as np
    data = np.clip(np.asarray(samples, dtype=np.float32).reshape(-1), -1.0, 1.0)
    pcm = (data * 32767.0).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm)
    return buf.getvalue()


class TTSBackend:
    """Interfaz de un motor de voz. Para añadir otro motor (Piper, XTTS, un servicio en la
    nube…) basta con heredar de esta clase e implementar load() y synthesize()."""
    name = "base"
    output_format = "wav"          # formato de los bytes que devuelve synthesize()
    max_chars = 3500               # longitud máxima de cada fragmento de texto

    def load(self):
        """Prepara el motor (descargas, modelo en memoria). Puede tardar; corre en el hilo de voz."""

    def synthesize(self, text: str) -> bytes:
        raise NotImplementedError

    def set_voice(self, voice=None, speed=None):
        """Cambia voz/velocidad sin recargar el motor (si el motor lo permite)."""

    def describe(self) -> str:
        return self.name


class KokoroBackend(TTSBackend):
    """Kokoro-82M local. El modelo se carga una sola vez (en el hilo de voz) y se reutiliza."""
    name = "kokoro"
    max_chars = KOKORO_CHUNK

    def __init__(self, voice=DEFAULT_KOKORO_VOICE, lang=DEFAULT_KOKORO_LANG, speed=DEFAULT_KOKORO_SPEED):
        self.voice = voice
        self.lang = lang
        self.speed = speed
        self._pipe = None

    def load(self):
        if self._pipe is None:
            try:
                import torch
                from kokoro import KPipeline
            except ImportError as exc:
                raise RuntimeError(f"No se pudo importar Kokoro ({exc}). Instala: python -m pip install kokoro soundfile") from None
            device = "cuda" if torch.cuda.is_available() else "cpu"
            self._pipe = KPipeline(lang_code=self.lang, repo_id=KOKORO_REPO, device=device)
            LOGGER.info("Kokoro listo (idioma %s, voz %s, %s)", self.lang, self.voice, device)
        return self._pipe

    @property
    def device(self):
        model = getattr(self._pipe, "model", None)
        return str(getattr(model, "device", "cpu")) if model is not None else "?"

    def set_voice(self, voice=None, speed=None):
        if voice:
            self.voice = voice
        if speed:
            self.speed = max(0.5, min(2.0, float(speed)))

    def describe(self):
        return f"Kokoro local · voz {self.voice} · {KOKORO_LANGS.get(self.lang, self.lang)} · {self.speed:.2f}×"

    def synthesize(self, text):
        import numpy as np
        pipe = self.load()
        voice, speed = self.voice, self.speed           # copia: puede cambiar desde la UI
        parts = []
        for res in pipe(text, voice=voice, speed=speed, split_pattern=r"\n+"):
            audio = getattr(res, "audio", None)
            if audio is None and isinstance(res, (tuple, list)) and len(res) >= 3:
                audio = res[2]
            if audio is None:
                continue
            if hasattr(audio, "detach"):
                audio = audio.detach().cpu().numpy()
            parts.append(np.asarray(audio, dtype=np.float32).reshape(-1))
        if not parts:
            raise RuntimeError("Kokoro no devolvió audio para este texto.")
        return pcm_to_wav(np.concatenate(parts))


class OmniRouteBackend(TTSBackend):
    """Síntesis a través de un servidor compatible con OpenAI (/audio/speech), p. ej. OmniRoute."""
    name = "omniroute"

    def __init__(self, base_url, api_key, model, voice, response_format="wav", timeout=90, max_chars=3500):
        if not base_url:
            raise ValueError("Falta la URL del servidor: configúrala en ⚙ AJUSTES → CONEXIÓN.")
        self.endpoint = base_url.rstrip("/") + "/audio/speech"
        self.api_key = api_key
        self.model = (model or "").strip()
        self.voice = (voice or "").strip()
        self.output_format = (response_format or "wav").strip().lower()
        if self.output_format not in SUPPORTED_FORMATS:
            raise ValueError("El formato de voz debe ser wav, mp3, opus, aac o flac.")
        self.timeout = max(1.0, float(timeout))
        self.max_chars = max(200, int(max_chars))
        # Servidor local: evitamos que un proxy del sistema intercepte localhost.
        host = (urllib.parse.urlparse(self.endpoint).hostname or "").lower()
        handlers = [urllib.request.ProxyHandler({})] if host in LOCAL_HOSTS else []
        self._opener = urllib.request.build_opener(*handlers)

    def set_voice(self, voice=None, speed=None):
        pass                                  # la voz de OmniRoute es fija por configuración

    def describe(self):
        return f"OmniRoute · {self.model} / {self.voice}"

    def synthesize(self, text):
        payload = json.dumps({"model": self.model, "input": text, "voice": self.voice,
                              "response_format": self.output_format}).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint, data=payload, method="POST",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json",
                     "Accept": "audio/*, application/octet-stream"})
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                content_type = response.headers.get_content_type().lower()
                body = response.read(MAX_AUDIO_BYTES + 1)
        except urllib.error.HTTPError as exc:
            # Nunca incluimos headers de autenticación ni el cuerpo remoto en la UI/log.
            raise RuntimeError(f"El servidor rechazó la síntesis de voz (HTTP {exc.code}).") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"No se pudo conectar con el servidor de voz: {type(exc).__name__}") from None
        if content_type in ("application/json", "text/plain", "text/html"):
            raise RuntimeError("El servidor respondió con texto en vez de audio; revisa el modelo TTS.")
        return body


def _eleven_error(exc):
    """Mensaje claro para un error HTTP de ElevenLabs (sin cabeceras ni la clave)."""
    status = ""
    try:
        detail = json.loads(exc.read(4096).decode("utf-8", "replace")).get("detail")
        status = detail.get("status", "") if isinstance(detail, dict) else ""
    except Exception:
        pass
    if status in ELEVEN_ERRORS:
        return ELEVEN_ERRORS[status]
    if exc.code == 401:
        return ELEVEN_ERRORS["invalid_api_key"]
    if exc.code == 429:
        return ELEVEN_ERRORS["too_many_concurrent_requests"]
    return f"ElevenLabs rechazó la síntesis (HTTP {exc.code}{' · ' + status if status else ''})."


def eleven_request(path, api_key, payload=None, timeout=30, opener=None, accept="application/json"):
    """Petición a la API de ElevenLabs. Devuelve los bytes de la respuesta."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(ELEVEN_API + path, data=data, method="POST" if data else "GET",
                                 headers={"xi-api-key": api_key, "Content-Type": "application/json",
                                          "Accept": accept, "User-Agent": "TARS-OS"})
    try:
        with (opener or urllib.request.build_opener()).open(req, timeout=timeout) as resp:
            return resp.read(MAX_AUDIO_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(_eleven_error(exc)) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"No se pudo conectar con ElevenLabs ({type(exc).__name__}); revisa tu "
                           "conexión a internet.") from None


def eleven_voices(api_key, opener=None):
    """Voces de tu cuenta (predeterminadas + las que añadiste de la Voice Library o clonaste).
    Devuelve [(voice_id, nombre, descripción)]."""
    out, token = [], None
    for _ in range(5):                                       # como mucho 500 voces
        q = {"page_size": 100}
        if token:
            q["next_page_token"] = token
        raw = eleven_request("/v2/voices?" + urllib.parse.urlencode(q), api_key, opener=opener)
        data = json.loads(raw.decode("utf-8"))
        for v in data.get("voices") or []:
            vid = str(v.get("voice_id") or "")
            if not vid:
                continue
            labels = v.get("labels") if isinstance(v.get("labels"), dict) else {}
            bits = [labels.get(k) for k in ("gender", "age", "accent", "language", "descriptive", "use_case")]
            langs = [x.get("language") for x in (v.get("verified_languages") or []) if isinstance(x, dict)]
            if "es" in langs and "es" not in bits:
                bits.append("habla español")
            desc = " · ".join(str(b).replace("_", " ") for b in bits if b)
            out.append((vid, str(v.get("name") or vid), desc))
        token = data.get("next_page_token")
        if not data.get("has_more") or not token:
            break
    return out


class ElevenLabsBackend(TTSBackend):
    """Voces de ElevenLabs. Pide PCM a 24 kHz (todos los planes) y lo entrega como WAV, así que
    se reproduce igual que Kokoro. Envía la frase anterior y la siguiente para que la entonación
    no se corte entre fragmentos."""
    name = "elevenlabs"
    output_format = "wav"
    uses_context = True

    def __init__(self, api_key, voice=ELEVEN_DEFAULT_VOICE, model=ELEVEN_DEFAULT_MODEL, settings=None,
                 timeout=45, opener=None):
        if not api_key:
            raise ValueError("Falta la clave de ElevenLabs: pégala en ⚙ AJUSTES → VOZ.")
        self.api_key = api_key
        self.voice = (voice or ELEVEN_DEFAULT_VOICE).strip()
        self.model = (model or ELEVEN_DEFAULT_MODEL).strip()
        self.settings = dict(settings or {})
        self.base_speed = float(self.settings.get("speed", 1.0))
        self.speed = self.base_speed
        self.timeout = max(5.0, float(timeout))
        self.max_chars = ELEVEN_CHUNK
        self.opener = opener
        self._lang_ok = self.model != "eleven_multilingual_v2"   # language_code no vale en multilingual_v2

    def set_voice(self, voice=None, speed=None):
        # Las voces de los perfiles son de Kokoro: con ElevenLabs se usa la voz elegida y solo
        # se aplica la velocidad del perfil (ElevenLabs admite de 0,7 a 1,2).
        if speed is not None:
            self.speed = max(0.7, min(1.2, self.base_speed * float(speed)))

    def describe(self):
        return f"ElevenLabs · {self.model}"

    def synthesize(self, text, previous_text=None, next_text=None):
        vs = {"stability": self.settings.get("stability", 0.45),
              "similarity_boost": self.settings.get("similarity_boost", 0.8),
              "style": self.settings.get("style", 0.15), "use_speaker_boost": True,
              "speed": round(self.speed, 2)}
        payload = {"text": text, "model_id": self.model, "voice_settings": vs}
        if previous_text:
            payload["previous_text"] = previous_text[-300:]
        if next_text:
            payload["next_text"] = next_text[:300]
        if self._lang_ok:
            payload["language_code"] = "es"
        path = f"/v1/text-to-speech/{urllib.parse.quote(self.voice)}?output_format=pcm_{ELEVEN_RATE}"
        try:
            pcm = eleven_request(path, self.api_key, payload, self.timeout, self.opener, accept="audio/*")
        except RuntimeError as exc:
            if self._lang_ok and "HTTP 4" in str(exc):          # modelo sin language_code: sin él
                self._lang_ok = False
                payload.pop("language_code", None)
                pcm = eleven_request(path, self.api_key, payload, self.timeout, self.opener, accept="audio/*")
            else:
                raise
        if pcm[:1] in (b"{", b"<"):
            raise RuntimeError("ElevenLabs respondió con texto en vez de audio.")
        pcm = pcm[:len(pcm) - (len(pcm) % 2)]
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(ELEVEN_RATE)
            wf.writeframes(pcm)
        return buf.getvalue()


def _edge_error(exc):
    """Fallo de edge-tts → (sin_red, mensaje en cristiano)."""
    name, text = type(exc).__name__, str(exc)
    low = (name + " " + text).lower()
    if "noaudio" in low:
        return False, "Edge no devolvió audio para esa voz: elige otra en ⚙ AJUSTES → VOZ."
    if "handshake" in low or "403" in low or "401" in low:
        return False, ("Microsoft rechazó la conexión de voz; suele arreglarse actualizando edge-tts:  "
                       "python -m pip install -U edge-tts")
    return True, "Sin conexión con la voz de Microsoft (Edge): mientras no vuelva internet, TARS solo escribe."


class EdgeBackend(TTSBackend):
    """Voces neuronales de Microsoft Edge con edge-tts: gratis, sin clave y casi sin RAM (no hay
    modelo en tu PC; el audio llega en MP3 y lo reproduce el mismo reproductor). Necesita internet:
    sin conexión no carga nada pesado de respaldo, falla rápido y TARS sigue solo con texto."""
    name = "edge"
    output_format = "mp3"
    max_chars = EDGE_CHUNK
    first_chunk = 80                              # la primera frase sola: suena en ~1 s

    def __init__(self, voice=EDGE_DEFAULT_VOICE, speed=1.0, pitch=0.0, timeout=20.0, communicate=None):
        voice = (voice or "").strip()
        self.voice = self.base_voice = voice if EDGE_VOICE_RE.fullmatch(voice) else EDGE_DEFAULT_VOICE
        self.base_speed = max(0.5, min(2.0, float(speed)))
        self.speed = self.base_speed
        self.pitch = int(round(max(-30.0, min(30.0, float(pitch)))))
        self.timeout = max(5.0, float(timeout))
        self._communicate = communicate          # para las pruebas (sin red)
        self._down_until = 0.0
        self._down_msg = ""

    def set_voice(self, voice=None, speed=None):
        # Las voces de los perfiles son de Kokoro: con Edge se usa la voz elegida, salvo que el
        # perfil tenga una voz de Edge; la velocidad del perfil sí se aplica.
        v = (voice or "").strip()
        self.voice = v if EDGE_VOICE_RE.fullmatch(v) else self.base_voice
        if speed is not None:
            self.speed = max(0.5, min(2.0, self.base_speed * float(speed)))

    def describe(self):
        return "Edge · " + EDGE_VOICES.get(self.voice, self.voice).split(" (")[0]

    async def _collect(self, text, rate, pitch):
        make = self._communicate
        if make is None:
            import edge_tts
            make = edge_tts.Communicate
        try:
            com = make(text, self.voice, rate=rate, pitch=pitch, connect_timeout=8,
                       receive_timeout=int(self.timeout))
        except TypeError:                         # edge-tts antiguo sin esos parámetros
            com = make(text, self.voice, rate=rate, pitch=pitch)
        data = bytearray()
        async for chunk in com.stream():
            if chunk.get("type") == "audio":
                data += chunk["data"]
        return bytes(data)

    def synthesize(self, text):
        import asyncio
        now = time.monotonic()
        if now < self._down_until:                # sin internet hace un momento: no esperar otra vez
            raise RuntimeError(self._down_msg)
        rate = f"{int(round((self.speed - 1.0) * 100)):+d}%"
        pitch = f"{self.pitch:+d}Hz"
        last = None
        for attempt in range(2):                  # un reintento rápido: un corte breve no deja mudo
            try:
                data = asyncio.run(asyncio.wait_for(self._collect(text, rate, pitch), self.timeout + 5))
                if data:
                    self._down_until = 0.0
                    return data
                last = RuntimeError("NoAudioReceived")
            except Exception as exc:              # red, servidor o voz: se explica abajo
                last = exc
            if attempt == 0:
                time.sleep(0.4)
        offline, msg = _edge_error(last)
        LOGGER.warning("Edge TTS falló: %s: %s", type(last).__name__, str(last)[:160])
        if offline:
            self._down_until, self._down_msg = time.monotonic() + EDGE_OFFLINE_WAIT, msg
        raise RuntimeError(msg)


class VoiceEngine:
    """Cola de síntesis fuera del hilo UI; entrega rutas temporales al consumidor.

    event_sink(kind, payload, tag) se llama desde el hilo de voz con:
        ("voice_status", (ok, mensaje), None)  estado del motor (p. ej. Kokoro cargado)
        ("voice_ready", [ruta], tag)   un fragmento listo (se emiten en orden, frase a frase)
        ("voice_error", mensaje, tag)
        ("voice_done", None, tag)      terminó el trabajo (con o sin error)
    El consumidor es dueño de cada archivo entregado y debe borrarlo (remove_files)."""

    def __init__(self, *, base_url: str, api_key: str, model: str = "", voice: str = "",
                 response_format: str = "wav", timeout: float = 90,
                 max_chars: int = 3500, event_sink: Optional[Callable] = None,
                 engine: str = "omniroute", kokoro_voice: str = DEFAULT_KOKORO_VOICE,
                 kokoro_lang: str = DEFAULT_KOKORO_LANG, kokoro_speed: float = DEFAULT_KOKORO_SPEED,
                 reuse_from: Optional["VoiceEngine"] = None, backend: Optional[TTSBackend] = None,
                 eleven_api_key: str = "", eleven_voice: str = ELEVEN_DEFAULT_VOICE,
                 eleven_model: str = ELEVEN_DEFAULT_MODEL, eleven_settings: Optional[dict] = None,
                 edge_voice: str = EDGE_DEFAULT_VOICE, edge_speed: float = 1.0, edge_pitch: float = 0.0,
                 prewarm_when: Optional[Callable[[], bool]] = None):
        self.event_sink = event_sink or (lambda *_: None)
        self._fallback = None
        self._prewarm_when = prewarm_when       # p. ej. «no hay un juego abierto y la voz está activa»
        if backend is not None:
            self.backend = backend
            self.engine = backend.name
        elif engine == "edge":
            # Gratis y ligera. Sin respaldo con Kokoro (decisión del usuario): sin internet, solo texto.
            self.engine = "edge"
            self.backend = EdgeBackend(edge_voice, edge_speed, edge_pitch, timeout=min(20.0, float(timeout)))
        elif engine == "elevenlabs":
            self.engine = "elevenlabs"
            self.backend = ElevenLabsBackend(eleven_api_key, eleven_voice, eleven_model, eleven_settings)
            # Si ElevenLabs falla (sin créditos del plan gratis, red…), sigue hablando con Edge: también
            # gratis y casi sin RAM. Kokoro solo si no hay Edge (pesa ~1,2 GB).
            if edge_installed():
                self._fallback = lambda: EdgeBackend(edge_voice, edge_speed, edge_pitch,
                                                     timeout=min(20.0, float(timeout)))
            elif kokoro_installed():
                self._fallback = lambda: KokoroBackend((kokoro_voice or DEFAULT_KOKORO_VOICE).strip(),
                                                       kokoro_lang, float(kokoro_speed))
        elif engine == "kokoro":
            self.engine = "kokoro"
            self.backend = KokoroBackend((kokoro_voice or DEFAULT_KOKORO_VOICE).strip(), kokoro_lang,
                                         float(kokoro_speed))
            # Cambiar de voz o velocidad no recarga el modelo: se reutiliza el ya cargado.
            old = getattr(reuse_from, "backend", None)
            if isinstance(old, KokoroBackend) and old.lang == self.backend.lang and old._pipe is not None:
                self.backend._pipe = old._pipe
        else:
            self.engine = "omniroute"
            self.backend = OmniRouteBackend(base_url, api_key, model, voice, response_format, timeout, max_chars)
        self.max_chars = min(max(120, int(max_chars)), self.backend.max_chars)
        self._generation = 0
        self._gen_lock = threading.Lock()
        self._owned = set()            # temporales creados por este motor (para limpiar al cerrar)
        self._owned_lock = threading.Lock()
        self._closed = False
        self._idle = threading.Event()
        self._idle.set()
        self._jobs = queue.Queue(maxsize=2)
        cleanup_stale_files()
        self._thread = threading.Thread(target=self._run, name="tars-tts", daemon=True)
        self._thread.start()

    # ----- compatibilidad con la interfaz -----
    @property
    def model(self):
        return "kokoro" if self.engine == "kokoro" else getattr(self.backend, "model", "")

    @property
    def voice(self):
        return getattr(self.backend, "voice", "")

    @property
    def response_format(self):
        return self.backend.output_format

    @property
    def api_key(self):
        return getattr(self.backend, "api_key", "")

    @api_key.setter
    def api_key(self, value):
        if hasattr(self.backend, "api_key"):
            self.backend.api_key = value

    @property
    def enabled(self) -> bool:
        if self.engine == "kokoro":
            return bool(self.voice) and kokoro_installed()
        if isinstance(self.backend, OmniRouteBackend):
            return bool(self.backend.model and self.backend.voice)
        return True

    def describe(self):
        return self.backend.describe()

    @property
    def busy(self):
        """True mientras haya texto pendiente o sintetizándose."""
        return self._jobs.unfinished_tasks > 0 or not self._idle.is_set()

    def set_voice(self, voice=None, speed=None):
        """Voz por perfil: cambia la voz para las próximas frases sin reiniciar el motor."""
        self.backend.set_voice(voice, speed)

    # ----- cola -----
    def submit(self, text: str, tag=None) -> bool:
        """Encola un texto completo (no fragmentos del streaming)."""
        text = clean_for_speech(text)
        if not text or not self.enabled or self._closed:
            return False
        try:
            self._jobs.put_nowait((self._generation, tag, text))
            return True
        except queue.Full:
            self._emit("voice_error", "La cola de voz está ocupada; inténtalo de nuevo.", tag)
            return False

    def cancel(self):
        """Descarta lo pendiente y lo que se esté sintetizando (no emite más fragmentos)."""
        with self._gen_lock:
            self._generation += 1
        while True:
            try:
                self._jobs.get_nowait()
            except queue.Empty:
                break
            else:
                self._jobs.task_done()

    def shutdown(self, wait=1.5):
        """Al cerrar la app: cancela todo, espera un poco a la síntesis en curso y borra
        todos los temporales que creó este motor (reproducidos o no)."""
        self._closed = True
        self.cancel()
        self._idle.wait(max(0.0, wait))
        # El hilo sale solo (ve «_closed» en menos de medio segundo). Antes se quedaba bloqueado para
        # siempre en la cola: un hilo huérfano por cada cambio de voz, que además retenía el modelo.
        if self._thread is not threading.current_thread():
            self._thread.join(timeout=max(0.0, min(wait, 1.0)))
        with self._owned_lock:
            paths = list(self._owned)
            self._owned.clear()
        for _ in range(6):                       # reintentos síncronos (al salir no hay timers)
            paths = [p for p in paths if os.path.exists(p)]
            for p in paths:
                try:
                    os.unlink(p)
                except OSError:
                    pass
            if not any(os.path.exists(p) for p in paths):
                break
            time.sleep(0.1)

    def _emit(self, kind, payload, tag):
        if self._closed:
            return
        try:
            self.event_sink(kind, payload, tag)
        except Exception:
            LOGGER.exception("Falló el receptor de eventos de voz")

    def _stale(self, generation):
        return self._closed or generation != self._generation

    def _prewarm(self):
        """Carga el motor al arrancar (Kokoro lo descarga la primera vez) para que la primera
        respuesta no espere. Corre en el hilo de voz, sin congelar la interfaz."""
        if self.engine == "edge":
            try:                                         # ~0,3 s menos en la primera frase; casi sin RAM
                import edge_tts  # noqa: F401
            except Exception:
                pass
            return
        if self.engine != "kokoro" or not self.enabled:
            return
        # Cargar Kokoro cuesta ~1 GB de RAM y varios núcleos durante 20-30 s: medido en tu PC, si
        # coincide con una partida provoca tirones. Se espera a que no haya juego ni voz apagada;
        # si llega algo que decir antes, se carga en ese momento.
        while self._prewarm_when is not None and not self._closed and self._jobs.empty():
            try:
                if self._prewarm_when():
                    break
            except Exception:
                break
            time.sleep(2.0)
        if self._closed or not self._jobs.empty():
            return                                       # se cargará al sintetizar
        self._idle.clear()
        try:
            already = getattr(self.backend, "_pipe", None) is not None
            if not already:
                self._emit("voice_status", (True, "Cargando Kokoro… (la primera vez descarga ~330 MB)"), None)
            start = time.perf_counter()
            self.backend.load()
            if not already:
                self.backend.synthesize("Listo.")              # calienta la pronunciación
            self._emit("voice_status", (True, f"Kokoro listo en {time.perf_counter() - start:.0f} s · "
                                              f"voz {self.voice} · {self.backend.device}"), None)
        except Exception as exc:
            LOGGER.exception("No se pudo cargar Kokoro")
            self._emit("voice_status", (False, f"Kokoro no pudo cargarse: {str(exc)[:200]}"), None)
        finally:
            if self._jobs.empty():
                self._idle.set()

    def _run(self):
        self._prewarm()
        while True:
            try:
                generation, tag, text = self._jobs.get(timeout=0.5)
            except queue.Empty:
                if self._closed:
                    return                           # al terminar, nadie retiene ya el motor ni su modelo
                continue
            self._idle.clear()
            try:
                if self._stale(generation):
                    continue
                parts = self._split(text)
                for i, part in enumerate(parts):
                    if self._stale(generation):
                        break
                    ctx = {}
                    if getattr(self.backend, "uses_context", False):
                        ctx = {"previous_text": " ".join(parts[:i])[-300:] or None,
                               "next_text": " ".join(parts[i + 1:])[:300] or None}
                    path = self._synthesize(part, **ctx)
                    if self._stale(generation):
                        self.remove_files([path])
                        break
                    self._emit("voice_ready", [path], tag)
            except Exception as exc:
                if not self._stale(generation):
                    self._emit("voice_error", str(exc)[:240], tag)
            finally:
                self._emit("voice_done", None, tag)
                self._jobs.task_done()
                if self._jobs.empty():
                    self._idle.set()

    def _split(self, text):
        """Divide por frases para respetar límites conservadores de entrada. Si el motor lo pide
        (first_chunk), el primer trozo es corto para que empiece a sonar antes."""
        chunks = []
        current = ""
        first = min(self.max_chars, int(getattr(self.backend, "first_chunk", 0) or self.max_chars))
        for sentence in re.split(r"(?<=[.!?。！？])\s+", text):
            sentence = sentence.strip()
            while len(sentence) > self.max_chars:
                if current:
                    chunks.append(current)
                    current = ""
                cut = sentence.rfind(" ", 0, self.max_chars + 1)
                cut = cut if cut > 0 else self.max_chars
                chunks.append(sentence[:cut].strip())
                sentence = sentence[cut:].strip()
            if sentence:
                candidate = f"{current} {sentence}".strip()
                if current and len(candidate) > (self.max_chars if chunks else first):
                    chunks.append(current)
                    current = sentence
                else:
                    current = candidate
        if current:
            chunks.append(current)
        return chunks

    def _synthesize(self, text, **ctx):
        if getattr(self.backend, "name", "") != "kokoro":     # Kokoro es local: no sale nada del PC
            import tars_salidas
            tars_salidas.note("voz")
        try:
            body = self.backend.synthesize(text, **ctx) if ctx else self.backend.synthesize(text)
        except RuntimeError as exc:
            if self._fallback is None:
                raise
            # ElevenLabs no responde (sin créditos, sin red…): el resto de la sesión habla el respaldo.
            make, self._fallback = self._fallback, None
            self.backend = make()
            self.engine = self.backend.name
            who = "la voz gratis de Edge" if self.engine == "edge" else "Kokoro"
            LOGGER.warning("ElevenLabs falló (%s); se usa %s", exc, who)
            self._emit("voice_status", (False, f"{exc} Mientras tanto hablo con {who}."), None)
            self.backend.load()
            body = self.backend.synthesize(text)
        if len(body) > MAX_AUDIO_BYTES:
            raise RuntimeError("La respuesta de audio supera el límite seguro de 32 MiB.")
        if not body:
            raise RuntimeError("El motor de voz devolvió un audio vacío.")
        if self.response_format == "mp3" and not (body[:3] == b"ID3" or body[:1] == b"\xff"):
            raise RuntimeError("La voz no devolvió un MP3 válido.")
        if self.response_format == "wav" and not (body[:4] == b"RIFF" and body[8:12] == b"WAVE"):
            raise RuntimeError("La respuesta no tiene cabecera WAV aunque se solicitó formato WAV.")
        suffix = "." + self.response_format
        fd, name = tempfile.mkstemp(prefix=TEMP_PREFIX, suffix=suffix)
        try:
            with os.fdopen(fd, "wb") as audio_file:
                audio_file.write(body)
            with self._owned_lock:
                self._owned.add(str(Path(name)))
            return str(Path(name))
        except Exception:
            try:
                os.unlink(name)
            except OSError:
                pass
            raise

    @staticmethod
    def remove_files(paths, retries=4):
        """Borra temporales; si el reproductor aún los tiene abiertos, reintenta en segundo plano."""
        pending = []
        for path in paths:
            if not path:
                continue
            try:
                os.unlink(path)
            except OSError:
                if os.path.exists(path):
                    pending.append(path)
        if pending and retries:
            timer = threading.Timer(0.4, VoiceEngine.remove_files, args=(pending, retries - 1))
            timer.daemon = True
            timer.start()

    _remove = remove_files      # compatibilidad con el nombre anterior


# ==================== MICRÓFONO (PULSAR PARA HABLAR) ====================
MIC_RATE = 16000
MIC_MODELS = {"tiny": "Muy rápido, menos preciso", "base": "Rápido", "small": "Equilibrado (recomendado)",
              "medium": "Preciso, más lento"}


def mic_problem():
    missing = [m for m in ("faster_whisper", "sounddevice") if importlib.util.find_spec(m) is None]
    if missing:
        return ("Para hablarle a TARS instala:  python -m pip install -r requirements-microfono.txt  "
                f"(falta: {', '.join(missing)})")
    return None


class SpeechInput:
    """Pulsar para hablar: graba SOLO mientras mantienes la tecla (o el botón) y transcribe
    en tu PC con faster-whisper. No hay escucha permanente.

    event_sink(kind, payload, None):
        ("mic_status", (ok, mensaje))   carga del modelo de reconocimiento
        ("mic_text", texto)             transcripción lista ("" si no se entendió nada)
        ("mic_error", mensaje)"""
    MAX_SECONDS = 60

    def __init__(self, model_size="small", language="es", event_sink=None):
        self.model_size = model_size if model_size in MIC_MODELS else "small"
        self.language = language or None
        self.event_sink = event_sink or (lambda *_: None)
        self.level = 0.0                     # nivel de entrada 0..1 (para animar el núcleo)
        self._stream = None
        self._frames = []
        self._lock = threading.Lock()
        self._model = None
        self._jobs = queue.Queue(maxsize=4)      # como mucho 4 dictados en espera
        self.recording = False
        self._closed = False
        self._thread = threading.Thread(target=self._run, name="tars-mic", daemon=True)
        self._thread.start()

    def close(self, wait=0.0):
        """Cierra el micrófono y TERMINA su hilo (suelta el modelo de reconocimiento). Antes, cada
        cambio en los ajustes del micrófono dejaba un hilo huérfano con su modelo en memoria."""
        self._closed = True
        self.cancel()
        try:
            self._jobs.put_nowait(("close", None))
        except queue.Full:
            pass                                     # el hilo ve «_closed» igualmente
        if wait and self._thread is not threading.current_thread():
            self._thread.join(timeout=wait)

    def preload(self):
        try:
            self._jobs.put_nowait(("load", None))
        except queue.Full:
            pass

    def start(self):
        if self.recording:
            return True
        try:
            import sounddevice as sd
        except ImportError:
            self.event_sink("mic_error", mic_problem() or "Falta sounddevice.", None)
            return False
        with self._lock:
            self._frames = []
        try:
            self._stream = sd.InputStream(samplerate=MIC_RATE, channels=1, dtype="float32",
                                          callback=self._callback)
            self._stream.start()
        except Exception as exc:
            self._stream = None
            self.event_sink("mic_error", f"No se pudo abrir el micrófono: {exc}", None)
            return False
        self.recording = True
        return True

    def _callback(self, indata, frames, time_info, status):
        import numpy as np
        block = np.array(indata[:, 0], dtype=np.float32)
        with self._lock:
            if sum(len(f) for f in self._frames) < MIC_RATE * self.MAX_SECONDS:
                self._frames.append(block)
        self.level = float(min(1.0, np.sqrt(np.mean(block * block)) * 8.0)) if len(block) else 0.0

    def stop(self):
        """Termina la grabación y encola la transcripción. Devuelve los segundos grabados."""
        if not self.recording:
            return 0.0
        self.recording = False
        self.level = 0.0
        try:
            if self._stream is not None:
                self._stream.stop()
                self._stream.close()
        except Exception:
            LOGGER.exception("Error cerrando el micrófono")
        self._stream = None
        with self._lock:
            frames, self._frames = self._frames, []
        seconds = sum(len(f) for f in frames) / MIC_RATE
        if seconds < 0.35:
            self.event_sink("mic_text", "", None)
            return seconds
        try:
            self._jobs.put_nowait(("transcribe", frames))
        except queue.Full:
            self.event_sink("mic_error", "Aún estoy transcribiendo lo anterior; espera un momento.", None)
        return seconds

    def cancel(self):
        if self.recording:
            self.recording = False
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        with self._lock:
            self._frames = []

    def _load(self):
        if self._model is None:
            self.event_sink("mic_status", (True, f"Cargando reconocimiento de voz ({self.model_size})… "
                                                 "la primera vez se descarga"), None)
            from faster_whisper import WhisperModel
            try:
                import torch
                cuda = torch.cuda.is_available()
            except ImportError:
                cuda = False
            self._model = WhisperModel(self.model_size, device="cuda" if cuda else "cpu",
                                       compute_type="float16" if cuda else "int8")
            self.event_sink("mic_status", (True, "Micrófono listo · mantén F4 o el botón MIC para hablar"), None)
        return self._model

    def _run(self):
        import numpy as np
        while True:
            try:
                kind, frames = self._jobs.get(timeout=0.5)
            except queue.Empty:
                if self._closed:
                    break
                continue
            if self._closed or kind == "close":
                break
            try:
                model = self._load()
                if kind != "transcribe":
                    continue
                audio = np.concatenate(frames).astype(np.float32)
                segments, _info = model.transcribe(audio, language=self.language, vad_filter=True,
                                                   beam_size=1)
                text = " ".join(s.text.strip() for s in segments).strip()
                self.event_sink("mic_text", text, None)
            except Exception as exc:
                LOGGER.exception("Falló el reconocimiento de voz")
                self.event_sink("mic_error", f"Reconocimiento de voz: {str(exc)[:200]}", None)
        self._model = None                           # suelta el modelo al cerrar


# ==================== AUTOPRUEBA ====================
def main(argv=None):
    """python tars_voz.py "texto" → sintetiza con la config real y (en Windows) lo reproduce."""
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    import tars_cerebro as cerebro          # misma URL y clave que el chat

    argv = sys.argv[1:] if argv is None else argv
    cfg = voice_settings_from_env(cerebro.load_settings())
    if cfg["engine"] == "edge":
        print(f"Motor: Edge (gratis) · voz {cfg['edge_voice']} · velocidad {cfg['edge_speed']} · "
              f"tono {cfg['edge_pitch']:+.0f} Hz")
    elif cfg["engine"] == "kokoro":
        print(f"Motor: Kokoro local · voz {cfg['kokoro_voice']} · "
              f"pronunciación {KOKORO_LANGS.get(cfg['kokoro_lang'], cfg['kokoro_lang'])} · velocidad {cfg['kokoro_speed']}")
    else:
        print("Motor: OmniRoute (servidor configurado en ⚙ AJUSTES → CONEXIÓN)")
        print(f"Modelo: {cfg['model'] or '(vacío)'} · Voz: {cfg['voice'] or '(vacía)'} · Formato: {cfg['response_format']}")
    problem = config_problem(cfg)
    if problem:
        print("✗ " + problem)
        return 2

    done = threading.Event()
    events = []

    def sink(kind, payload, tag):
        events.append((kind, payload))
        if kind == "voice_status":
            print(("… " if payload[0] else "✗ ") + payload[1])
        if kind == "voice_done":
            done.set()

    try:
        engine = VoiceEngine(base_url=cerebro.API_BASE_URL, api_key=cerebro.API_KEY,
                             event_sink=sink, **cfg)
    except ValueError as exc:
        print(f"✗ {exc}")
        return 2
    text = " ".join(argv).strip() or "Prueba de voz de TARS. Honestidad al noventa por ciento."
    start = time.perf_counter()
    engine.submit(text)
    done.wait(max(cfg["timeout"] * 4, 900) if cfg["engine"] == "kokoro" else cfg["timeout"] * 4 + 10)
    paths = [p for kind, payload in events if kind == "voice_ready" for p in payload]
    errors = [payload for kind, payload in events if kind == "voice_error"]
    if errors or not paths:
        print("✗ " + (errors[0] if errors else "No llegó audio."))
        VoiceEngine.remove_files(paths)
        return 1
    print(f"✓ {len(paths)} fragmento(s) de audio válidos en {time.perf_counter() - start:.1f} s")
    try:
        import winsound
    except ImportError:
        winsound = None
    if winsound is not None and engine.response_format == "wav":
        print("▶ Reproduciendo…")
        for p in paths:
            winsound.PlaySound(p, winsound.SND_FILENAME)
        engine.shutdown(wait=0)
    else:
        print("Archivos (no se borran para que puedas escucharlos):")
        for p in paths:
            print("  " + p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
