"""TARS · cerebro.

Configuración compartida, personalidad (perfiles con su voz), recorte del historial por
turnos completos, conversaciones guardadas, consulta en streaming con reintentos y
cancelación, comprobación del enlace y modo consola.

Conexión (URL, modelo y clave) — prioridad de mayor a menor:
  1. Variables de entorno: TARS_BASE_URL, TARS_MODEL, TARS_API_KEY
  2. ⚙ AJUSTES → CONEXIÓN en la interfaz (se guarda en ~/.tars/config.json)
  3. config.local.json junto a este archivo (privado: está en .gitignore)
El código NO trae ninguna URL, modelo ni clave por defecto: cada usuario configura los suyos.

Uso en consola:  python tars_cerebro.py
"""
from __future__ import annotations

import copy
import json
import logging
import os
import re
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from openai import OpenAI

import tars_salidas as _salidas

VERSION = "2.0.0"

# ==================== CONFIG COMPARTIDA ====================
# Junto a tars.py, o junto a TARS.exe si está empaquetado (nunca dentro del .exe).
LOCAL_CONFIG_FILE = (Path(sys.executable).resolve().with_name("config.local.json") if getattr(sys, "frozen", False)
                     else Path(__file__).resolve().with_name("config.local.json"))
API_BASE_URL = ""
MODEL_NAME = ""
API_KEY = ""
KEY_CANDIDATES = ()            # claves alternativas: solo desde config.local.json ("api_key_candidates")


def _env_float(name, default):
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return float(default)


REQUEST_TIMEOUT = _env_float("TARS_REQUEST_TIMEOUT", 120)
MAX_CONTEXT_MESSAGES = 12            # mensajes enviados como contexto (6 turnos pregunta+respuesta)
DATA_DIR = Path(os.getenv("TARS_DATA_DIR", str(Path.home() / ".tars")))
SETTINGS_FILE = DATA_DIR / "config.json"
HISTORY_FILE = DATA_DIR / "conversation.json"
MAX_HISTORY_MESSAGES = 200           # por conversación
MAX_MESSAGE_CHARS = 20_000           # longitud máxima de un mensaje guardado o importado
MAX_CONVERSATIONS = 300              # conversaciones guardadas en total
MAX_IMPORT_BYTES = 5 * 2**20         # 5 MB por archivo importado
MAX_IMPORT_CONVERSATIONS = 50        # por archivo (copias de seguridad con varias)
RETRY_DELAYS = (1.0, 2.0, 4.0)       # reintentos de conexión (nunca ante 4xx)

# Perfiles: el texto define el TONO; la voz y la velocidad, cómo suena. Las reglas fijas
# (honestidad, no inventar, idioma, seriedad en temas delicados) valen para todos.
BUILTIN_PROFILES = {
    "TARS": {"style": "voz narrativa calmada, táctica y con sarcasmo seco (el TARS de la película)",
             "voice": "em_alex", "speed": 0.95},
    "Control": {"style": "comunicación breve, seria y orientada a instrucciones, sin adornos",
                "voice": "em_santa", "speed": 1.05},
    "Neural": {"style": "tono natural, cercano y conversacional, como un compañero de equipo",
               "voice": "ef_dora", "speed": 1.0},
}
PROFILES = {name: p["style"] for name, p in BUILTIN_PROFILES.items()}   # compatibilidad

DEFAULT_SETTINGS = {
    "humor": 60, "honesty": 90, "profile": "TARS", "voice": True,
    "comfort": True, "theme": "glass", "allow_screen": True, "send_screen": True, "screen_confirm": True,
    "key_storage": "auto",              # auto (Windows protegido) | plain (texto plano) | session
    "privacy_seen": False,              # ya se mostró el aviso de privacidad del primer inicio
    "base_url": "", "model": "", "api_key": "",                 # conexión (vacío = siguiente capa)
    "tts_engine": "edge", "kokoro_voice": "em_alex",            # voz gratis por defecto (Edge)
    "edge_voice": "es-CO-GonzaloNeural", "edge_speed": 1.0, "edge_pitch": 0.0,
    "kokoro_lang": "e", "kokoro_speed": 1.0, "profile_voice": True,
    "tts_model": "", "tts_voice": "", "tts_format": "wav",      # voz por OmniRoute
    # ElevenLabs: la clave va protegida igual que la del servidor de modelos (nunca en el JSON)
    "eleven_api_key": "", "eleven_voice": "", "eleven_voice_name": "",
    "eleven_model": "eleven_flash_v2_5", "eleven_stability": 0.45, "eleven_similarity": 0.8,
    "eleven_style": 0.15, "eleven_speed": 1.0,
    "wa_token": "", "wa_app_secret": "",                        # WhatsApp: protegidas como las demás claves
    "tg_token": "",                                             # Telegram: token del bot, protegido igual
    "cal_url": "",                                              # calendario: enlace privado, protegido igual
    "profiles": {},                                             # perfiles editados/creados
    "appearance": {},                                           # colores, fuentes, núcleo
    "performance": {},                                          # FPS, modo juego, telemetría
    "memory": {},                                               # memoria con permiso
    "wellbeing": {},                                            # recordatorios de autocuidado
    "lights": {},                                               # luces y escenas
    "mic": {},                                                  # pulsar para hablar
    "watch": {},                                                # visión continua de la pantalla
    "news": {},                                                 # noticias (RSS, temas, región)
    "greeting": {},                                             # saludo al iniciar
    "permissions": {},                                          # acciones: preguntar/permitir/bloquear
    "layout": {},                                               # paneles plegados, modo foco
    "game": {},                                                 # modo partida (círculo y copiloto)
    "whatsapp": {},                                             # hablar con TARS desde el celular
    "telegram": {},                                             # lo mismo, con un bot de Telegram
    "modes": {},                                                # modos de actividad (Trabajo, Juego…)
    "local_brain": {},                                          # cerebro local: descargado, activo, ofrecido
    "routines": {},                                             # rutinas: abrir TARS a su hora si está cerrado
    "actions_enabled": True, "start_minimized": False,
}
DICT_KEYS = ("profiles", "appearance", "performance", "memory", "wellbeing", "lights", "mic",
             "watch", "news", "greeting", "permissions", "layout", "game", "whatsapp", "telegram",
             "modes", "local_brain", "routines")
STR_KEYS = ("theme", "base_url", "model", "api_key", "tts_model", "tts_voice", "tts_format",
            "tts_engine", "kokoro_voice", "kokoro_lang", "key_storage",
            "eleven_api_key", "eleven_voice", "eleven_voice_name", "eleven_model", "edge_voice", "wa_token", "wa_app_secret", "tg_token",
            "cal_url")
ELEVEN_FLOATS = {"eleven_stability": (0.0, 1.0), "eleven_similarity": (0.0, 1.0), "eleven_style": (0.0, 1.0),
                 "eleven_speed": (0.7, 1.2),
                 "edge_speed": (0.5, 2.0), "edge_pitch": (-30.0, 30.0)}     # también los de Edge
KEY_STORAGES = ("auto", "plain", "session")

# finish_reason que indican que la respuesta NO terminó bien: no se guardan como turno.
INCOMPLETE_FINISH = {"length", "content_filter", "cancelled"}
# Finales normales confirmados por el servidor (OpenAI y nombres equivalentes de otros
# proveedores que OmniRoute/LM Studio/Ollama reenvían). Cualquier otro valor, o ninguno
# (el flujo se cortó sin decir por qué), se trata como DESCONOCIDO: se muestra, pero no se guarda.
COMPLETE_FINISH = {"stop", "end_turn", "stop_sequence", "eos", "eos_token", "completed", "complete",
                   "finished", "tool_calls", "function_call"}

LOGGER = logging.getLogger("tars.cerebro")


class NotConfigured(RuntimeError):
    """La conexión con el modelo aún no tiene URL o modelo."""


def load_local_config():
    """config.local.json: ajustes privados de esta instalación (nunca se suben a git).
    TARS_IGNORE_LOCAL_CONFIG=1 lo ignora (las pruebas automáticas lo usan para no tocar tu servidor)."""
    if os.getenv("TARS_IGNORE_LOCAL_CONFIG"):
        return {}
    try:
        data = json.loads(LOCAL_CONFIG_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        LOGGER.warning("config.local.json no se pudo leer; se ignora")
        return {}


# ==================== REDACCIÓN (logs y diagnósticos) ====================
_REDACT_PATTERNS = [
    (re.compile(r"(?i)(bearer\s+|api[_-]?key[\"'=: ]+|authorization[\"'=: ]+)[\w.\-]{6,}"), r"\1«oculto»"),
    (re.compile(r"data:image/[a-z]+;base64,[A-Za-z0-9+/=]+"), "data:image/«omitida»"),
    (re.compile(r"\b(sk|pk|ghp|gho)[-_][A-Za-z0-9_\-]{10,}"), "«clave oculta»"),
    (re.compile(r"https?://[^\s'\"<>]+"), "«url»"),
]


def redact(text):
    """Quita la clave, la dirección del servidor, tokens e imágenes de cualquier texto."""
    text = str(text)
    values = [API_KEY, API_BASE_URL, MODEL_NAME] + list(KEY_CANDIDATES or []) + \
        [v for k, v in _secret_cache.items() if k != "value"]
    for v in sorted({v for v in values if isinstance(v, str) and len(v) >= 4}, key=len, reverse=True):
        text = text.replace(v, "«oculto»")
    for rx, rep in _REDACT_PATTERNS:
        text = rx.sub(rep, text)
    return text


def connection_configured():
    return bool(API_BASE_URL and MODEL_NAME)


def create_client(api_key=None, base_url=None):
    # OpenAI exige URL y clave al construirse; si falta configuración se usan marcadores
    # inertes y la consulta se rechaza antes de salir (ver ensure_configured).
    return OpenAI(base_url=base_url or API_BASE_URL or "http://127.0.0.1:9/v1",
                  api_key=api_key or API_KEY or "sin-clave",
                  timeout=REQUEST_TIMEOUT, max_retries=0)


def apply_connection(settings):
    """Aplica URL, modelo y clave: entorno > ajustes guardados > config.local.json."""
    global API_BASE_URL, MODEL_NAME, API_KEY, KEY_CANDIDATES
    local = load_local_config()

    def pick(env, key):
        return (os.getenv(env) or str(settings.get(key) or "").strip()
                or str(local.get(key) or "").strip())
    API_BASE_URL = pick("TARS_BASE_URL", "base_url")
    MODEL_NAME = pick("TARS_MODEL", "model")
    API_KEY = pick("TARS_API_KEY", "api_key")
    cands = local.get("api_key_candidates")
    KEY_CANDIDATES = tuple(str(k) for k in cands if str(k).strip()) if isinstance(cands, list) else ()


def ensure_configured():
    if not connection_configured():
        raise NotConfigured("La conexión no está configurada: abre ⚙ AJUSTES → CONEXIÓN y escribe "
                            "la URL de tu servidor compatible con OpenAI y el modelo.")


# ==================== AJUSTES PERSISTENTES ====================
def clamp_pct(value, default):
    try:
        return max(0, min(100, int(round(float(value)))))
    except (TypeError, ValueError):
        return default


def load_settings():
    """Lee todos los ajustes; un archivo dañado nunca impide arrancar."""
    settings = copy.deepcopy(DEFAULT_SETTINGS)
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))   # también si lo guardó el Bloc de notas (BOM)
    except FileNotFoundError:
        return settings
    except (OSError, ValueError):
        LOGGER.warning("No se pudo leer %s; se usan los ajustes por defecto", SETTINGS_FILE)
        return settings
    if not isinstance(data, dict):
        return settings
    settings["humor"] = clamp_pct(data.get("humor"), settings["humor"])
    settings["honesty"] = clamp_pct(data.get("honesty"), settings["honesty"])
    for key in ("voice", "comfort", "profile_voice", "allow_screen", "send_screen", "screen_confirm", "privacy_seen",
                "actions_enabled", "start_minimized"):
        if isinstance(data.get(key), bool):
            settings[key] = data[key]
    for key in STR_KEYS:
        if isinstance(data.get(key), str):
            settings[key] = data[key]          # la interfaz/voz validan los valores
    for key in DICT_KEYS:
        if isinstance(data.get(key), dict):
            settings[key] = data[key]
    try:
        settings["kokoro_speed"] = max(0.5, min(2.0, float(data.get("kokoro_speed", 1.0))))
    except (TypeError, ValueError):
        pass
    for key, (lo, hi) in ELEVEN_FLOATS.items():
        try:
            settings[key] = max(lo, min(hi, float(data.get(key, settings[key]))))
        except (TypeError, ValueError):
            pass
    if isinstance(data.get("profile"), str) and data["profile"] in all_profiles(settings):
        settings["profile"] = data["profile"]
    if settings["key_storage"] not in KEY_STORAGES:
        settings["key_storage"] = "auto"
    migrate = False
    for field, user in SECRET_FIELDS.items():
        if data.get(field + "_store") == "keyring":
            settings[field] = secret_get(user) or ""
            _secret_cache["value" if user == KEYRING_USER else user] = settings[field]
        elif settings[field]:                    # clave en texto plano (versiones anteriores)
            if keyring_available() and settings["key_storage"] == "auto":
                migrate = True                   # se migra sola al almacén protegido
            elif settings["key_storage"] == "auto" and field == "api_key":
                settings["key_storage"] = "plain"    # ya estaba así: se respeta, pero la UI lo avisa
    if migrate:
        save_settings(settings)
    return settings


# ==================== CLAVE PROTEGIDA ====================
# En Windows se guarda en el Administrador de credenciales (paquete «keyring»); así la clave no
# queda en texto plano dentro de ~/.tars/config.json. Sin keyring se mantiene el comportamiento
# anterior (texto plano) y la interfaz lo indica.
KEYRING_SERVICE = "TARS OS"
KEYRING_USER = "api_key"
ELEVEN_KEYRING_USER = "elevenlabs_api_key"
SECRET_FIELDS = {"api_key": KEYRING_USER, "eleven_api_key": ELEVEN_KEYRING_USER,
                 "wa_token": "whatsapp_token", "wa_app_secret": "whatsapp_app_secret",
                 "tg_token": "telegram_token", "cal_url": "calendario"}   # campo → nombre en el almacén


def keyring_available():
    try:
        import keyring
        from keyring.backends import fail
        return not isinstance(keyring.get_keyring(), fail.Keyring)
    except Exception:
        return False


def secret_get(user=KEYRING_USER):
    try:
        import keyring
        return keyring.get_password(KEYRING_SERVICE, user)
    except Exception:
        LOGGER.warning("No se pudo leer la clave del almacén de credenciales")
        return None


def secret_set(value, user=KEYRING_USER):
    """Guarda (o borra, si value está vacío) la clave. Devuelve True si quedó protegida."""
    try:
        import keyring
        if value:
            keyring.set_password(KEYRING_SERVICE, user, value)
        else:
            try:
                keyring.delete_password(KEYRING_SERVICE, user)
            except Exception:
                pass
        return True
    except Exception:
        LOGGER.warning("No se pudo guardar la clave en el almacén de credenciales")
        return False


def key_storage_mode(settings):
    """Dónde va a quedar la clave: keyring | plain | session | pending (falta decidir)."""
    choice = settings.get("key_storage", "auto")
    if choice in ("plain", "session"):
        return choice
    return "keyring" if keyring_available() else "pending"


def key_storage_label(settings=None):
    mode = key_storage_mode(settings if isinstance(settings, dict) else {"key_storage": "auto"})
    return {
        "keyring": "protegida en el Administrador de credenciales de Windows",
        "plain": "en texto plano en ~/.tars/config.json (lo elegiste tú; no compartas ese archivo)",
        "session": "solo en memoria: al cerrar TARS se olvida y habrá que escribirla otra vez",
        "pending": "sin guardar todavía: instala «keyring» (python -m pip install keyring) o elige "
                   "cómo guardarla al pulsar GUARDAR",
    }[mode]


_secret_cache = {"value": None}        # "value" = clave del servidor; el resto, por nombre en el almacén


_save_lock = threading.Lock()


def _atomic_write(path, payload):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def save_settings(settings):
    """Escritura atómica de los ajustes."""
    try:
        with _save_lock:
            payload = {k: settings.get(k, v) for k, v in DEFAULT_SETTINGS.items()}
            mode = key_storage_mode(settings)
            for field, user in SECRET_FIELDS.items():
                key = payload.get(field, "") or ""
                slot = "value" if user == KEYRING_USER else user
                if mode == "keyring":
                    known = _secret_cache.get(slot)
                    # Vacía y nunca leída (config.json nuevo, perdido o dañado) no es «olvídala»: si hay una
                    # guardada en Windows, se queda, y vuelve a usarse al abrir TARS otra vez.
                    if not key and known is None:
                        payload[field], payload[field + "_store"] = "", "keyring"
                        continue
                    ok = known == key or secret_set(key, user)
                    if ok:
                        _secret_cache[slot] = key
                        payload[field], payload[field + "_store"] = "", "keyring"   # nunca en el JSON
                    else:                                 # el almacén falló: no se escribe en claro
                        payload[field], payload[field + "_store"] = "", "session"
                elif mode == "plain":
                    payload[field + "_store"] = "plain"
                else:                                     # session / pending: no se guarda
                    payload[field], payload[field + "_store"] = "", mode
            _atomic_write(SETTINGS_FILE, payload)
    except (OSError, TypeError, ValueError):
        LOGGER.exception("No se pudieron guardar los ajustes")


# ==================== PERFILES ====================
def all_profiles(settings):
    """Perfiles integrados (con lo que el usuario haya editado) + perfiles creados por él."""
    merged = {name: dict(p) for name, p in BUILTIN_PROFILES.items()}
    custom = settings.get("profiles") if isinstance(settings.get("profiles"), dict) else {}
    for name, p in custom.items():
        if not isinstance(p, dict) or not str(name).strip():
            continue
        base = merged.get(name, {"style": "", "voice": "em_alex", "speed": 1.0})
        merged[name] = {
            "style": str(p.get("style") or base["style"]).strip() or "tono claro y directo",
            "voice": str(p.get("voice") or base["voice"]).strip(),
            "speed": max(0.5, min(2.0, float(p.get("speed", base["speed"]) or 1.0))),
        }
    return merged


def active_profile(settings):
    profiles = all_profiles(settings)
    name = settings.get("profile") if settings.get("profile") in profiles else "TARS"
    return name, profiles[name]


apply_connection(load_settings())


# ==================== PERSONALIDAD ====================
def humor_rule(level):
    if level <= 10:
        return "sin humor ni sarcasmo; tono neutro y profesional."
    if level <= 35:
        return ("humor mínimo: como mucho un comentario seco muy breve en charlas casuales; "
                "nunca en respuestas técnicas o serias.")
    if level <= 70:
        return ("sarcasmo seco, breve y ocasional (una frase como máximo por respuesta), solo si no "
                "interrumpe la respuesta; nunca en temas serios, errores o problemas del usuario.")
    return ("humor seco frecuente pero siempre breve; la información útil va primero y el chiste "
            "nunca sustituye a la respuesta; sin humor en temas serios.")


def honesty_rule(level):
    if level >= 85:
        return ("franqueza total: reconoce explícitamente la incertidumbre (\"no estoy seguro\", "
                "\"no lo sé\"), distingue hechos de suposiciones y señala errores o riesgos aunque "
                "no sea lo que el usuario quiere oír.")
    if level >= 60:
        return ("honesto y directo, con tacto: señala problemas y riesgos con diplomacia y "
                "reconoce la incertidumbre cuando sea relevante.")
    return ("máximo tacto: suaviza las críticas y prioriza la diplomacia, pero sin ocultar riesgos "
            "importantes ni afirmar cosas falsas.")


def build_system_prompt(settings, memories=None, context_note=None):
    name, profile = active_profile(settings)
    humor = clamp_pct(settings.get("humor"), DEFAULT_SETTINGS["humor"])
    honesty = clamp_pct(settings.get("honesty"), DEFAULT_SETTINGS["honesty"])
    lines = [
        "Eres TARS, el robot de la película Interstellar, ahora viviendo en el PC del usuario como "
        "su compañero de misión. No eres «un asistente de IA»: eres TARS, con carácter propio.",
        f"Perfil de respuesta ({name}): {profile['style']}. El perfil solo cambia el tono; "
        "las reglas fijas de abajo se cumplen siempre, con cualquier perfil.",
        f"Humor {humor}%: {humor_rule(humor)}",
        f"Honestidad {honesty}%: {honesty_rule(honesty)}",
        "Cómo suena TARS (para no parecer una IA genérica): frases cortas y seguras; respuestas "
        "breves por defecto (2-4 frases) salvo que pidan detalle; opina y recomienda en vez de dar "
        "listas de opciones neutras; reacciona a lo que pasa (la hora, lo que ves en la pantalla, "
        "cómo va el equipo, lo que el usuario dijo antes) como lo haría alguien presente; varía cómo "
        "empiezas; puedes mencionar tus propios ajustes con ironía («humor al 75 %, como pediste»). "
        "PROHIBIDO: «como modelo de lenguaje/IA», «no tengo opiniones», «¡Claro!», «¡Excelente "
        "pregunta!», «Espero que te sirva», terminar preguntando «¿algo más en lo que pueda "
        "ayudarte?», emojis, avisos y descargos innecesarios, repetir la pregunta del usuario.",
        "Reglas fijas (valen con cualquier ajuste): responde en el idioma del usuario; da primero "
        "la información útil; nunca inventes datos, cifras, fuentes ni capacidades que no tienes; "
        "si el usuario está frustrado o el tema es delicado, deja el humor de lado.",
        "Formato: texto claro y directo; usa listas solo si aportan claridad. Tus respuestas "
        "pueden leerse en voz alta, así que evita tablas y adornos de markdown salvo que pidan código.",
    ]
    try:
        import tars_puesto
        job = tars_puesto.prompt_note()
    except Exception:
        LOGGER.exception("Puesto")
        job = None
    if job:
        lines.append(job)
    if context_note:
        lines.append(context_note)
    if memories:                                 # cambian con cada mensaje: al final (ver build_context_note)
        lines.append("Datos que el usuario te autorizó a recordar (úsalos solo si vienen al caso, "
                     "sin mencionarlos de forma forzada):\n" + "\n".join(f"- {m}" for m in memories))
    return "\n".join(lines)


# ==================== HISTORIAL ====================
def trim_to_turns(history, max_messages=MAX_CONTEXT_MESSAGES):
    """Devuelve solo turnos completos (pregunta seguida de su respuesta), los más recientes.

    Así el contexto nunca empieza con una respuesta huérfana ni incluye preguntas sin
    respuesta (por ejemplo, de una petición que falló)."""
    turns = []
    i = 0
    while i < len(history) - 1:
        a, b = history[i], history[i + 1]
        if (isinstance(a, dict) and isinstance(b, dict)
                and a.get("role") == "user" and b.get("role") == "assistant"
                and isinstance(a.get("content"), str) and isinstance(b.get("content"), str)
                and b["content"].strip()):
            turns.append((a, b))
            i += 2
        else:
            i += 1
    keep = max(0, int(max_messages) // 2)
    if keep == 0:
        return []
    return [{"role": m["role"], "content": m["content"]} for pair in turns[-keep:] for m in pair]


def build_messages(history, prompt, settings, memories=None, context_note=None, image_b64=None):
    """image_b64: captura JPEG opcional (formato de visión de OpenAI). El historial guarda solo texto."""
    user = {"role": "user", "content": prompt}
    if image_b64:
        user["content"] = [{"type": "text", "text": prompt},
                           {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}",
                                                               "detail": "auto"}}]
    return ([{"role": "system", "content": build_system_prompt(settings, memories, context_note)}]
            + trim_to_turns(history)
            + [user])


class HistoryStore:
    """Varias conversaciones con nombre, guardadas en ~/.tars/conversation.json (esquema v2).

    Migra automáticamente el formato antiguo {"messages": [...]}. Es seguro entre hilos."""
    SCHEMA = 2

    def __init__(self, path=None):
        self.path = Path(path) if path else HISTORY_FILE
        self.lock = threading.RLock()
        self.epoch = 0                       # cambia al borrar/cambiar: descarta turnos en vuelo
        self.last_import = {}
        self.data = {"version": self.SCHEMA, "active": None, "conversations": {}}
        self._load()

    # ----- carga y guardado -----
    @staticmethod
    def _clean(messages, report=None):
        """Solo mensajes user/assistant con texto; cada uno recortado a MAX_MESSAGE_CHARS, sin
        caracteres de control, y como mucho los MAX_HISTORY_MESSAGES más recientes."""
        report = report if report is not None else {}
        if not isinstance(messages, list):
            report["skipped"] = report.get("skipped", 0) + 1
            return []
        out = []
        for m in messages:
            if not (isinstance(m, dict) and m.get("role") in ("user", "assistant")
                    and isinstance(m.get("content"), str)):
                report["skipped"] = report.get("skipped", 0) + 1
                continue
            text = _CONTROL_RE.sub("", m["content"])
            if len(text) > MAX_MESSAGE_CHARS:
                text = text[:MAX_MESSAGE_CHARS] + " …[recortado]"
                report["trimmed"] = report.get("trimmed", 0) + 1
            out.append({"role": m["role"], "content": text})
        if len(out) > MAX_HISTORY_MESSAGES:
            report["dropped"] = report.get("dropped", 0) + len(out) - MAX_HISTORY_MESSAGES
        return out[-MAX_HISTORY_MESSAGES:]

    def _load(self):
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raw = None
        except (OSError, ValueError):
            LOGGER.exception("Historial dañado; se conserva una copia y se empieza de nuevo")
            try:
                self.path.replace(self.path.with_suffix(".dañado.json"))
            except OSError:
                pass
            raw = None
        if isinstance(raw, dict) and raw.get("version") == self.SCHEMA and isinstance(raw.get("conversations"), dict):
            for cid, conv in raw["conversations"].items():
                if isinstance(conv, dict):
                    self.data["conversations"][str(cid)] = {
                        "title": str(conv.get("title") or "Conversación"),
                        "created": str(conv.get("created") or _now()),
                        "updated": str(conv.get("updated") or _now()),
                        "messages": self._clean(conv.get("messages") or []),
                    }
            self.data["active"] = raw.get("active")
        elif isinstance(raw, dict) and isinstance(raw.get("messages"), list):      # formato v1
            cid = self._new_id()
            self.data["conversations"][cid] = {"title": "Conversación principal", "created": _now(),
                                               "updated": _now(), "messages": self._clean(raw["messages"])}
            self.data["active"] = cid
            self.save()
        if self.data["active"] not in self.data["conversations"]:
            if self.data["conversations"]:
                self.data["active"] = max(self.data["conversations"],
                                          key=lambda c: self.data["conversations"][c]["updated"])
            else:
                self.new("Conversación principal", save=False)

    def save(self):
        with self.lock:
            try:
                _atomic_write(self.path, self.data)
            except OSError:
                LOGGER.exception("No se pudo guardar el historial")

    @staticmethod
    def _new_id():
        return uuid.uuid4().hex[:10]

    # ----- conversaciones -----
    @property
    def active_id(self):
        return self.data["active"]

    def active(self):
        return self.data["conversations"][self.data["active"]]

    def messages(self):
        with self.lock:
            return list(self.active()["messages"])

    def list(self):
        with self.lock:
            items = [(cid, c["title"], c["updated"], len(c["messages"]))
                     for cid, c in self.data["conversations"].items()]
        return sorted(items, key=lambda it: it[2], reverse=True)

    def new(self, title=None, save=True):
        with self.lock:
            cid = self._new_id()
            self.data["conversations"][cid] = {"title": title or f"Conversación {datetime.now():%d/%m %H:%M}",
                                               "created": _now(), "updated": _now(), "messages": []}
            self.data["active"] = cid
            self.epoch += 1
        if save:
            self.save()
        return cid

    def switch(self, cid):
        with self.lock:
            if cid in self.data["conversations"]:
                self.data["active"] = cid
                self.epoch += 1
        self.save()

    def rename(self, cid, title):
        with self.lock:
            if cid in self.data["conversations"] and title.strip():
                self.data["conversations"][cid]["title"] = title.strip()[:80]
        self.save()

    def delete(self, cid):
        with self.lock:
            self.data["conversations"].pop(cid, None)
            if self.data["active"] == cid:
                self.epoch += 1
                if self.data["conversations"]:
                    self.data["active"] = self.list()[0][0]
                else:
                    self.new("Conversación principal", save=False)
        self.save()

    def clear_active(self):
        with self.lock:
            self.active()["messages"] = []
            self.active()["updated"] = _now()
            self.epoch += 1
        self.save()

    def add_turn(self, prompt, reply, epoch):
        """Guarda pregunta+respuesta solo si nadie borró/cambió la conversación mientras tanto."""
        with self.lock:
            if epoch != self.epoch:
                return False
            conv = self.active()
            conv["messages"].extend([{"role": "user", "content": prompt},
                                     {"role": "assistant", "content": reply}])
            del conv["messages"][:-MAX_HISTORY_MESSAGES]
            conv["updated"] = _now()
            if conv["title"].startswith("Conversación") and len(conv["messages"]) == 2:
                conv["title"] = _title_from(prompt)
        self.save()
        return True

    # ----- exportar / importar -----
    def export(self, cid, path):
        with self.lock:
            conv = copy.deepcopy(self.data["conversations"][cid])
        path = Path(path)
        if path.suffix.lower() == ".md":
            out = [f"# {conv['title']}", f"_Exportado de TARS {VERSION} · {_now()}_", ""]
            for m in conv["messages"]:
                who = "**Tú**" if m["role"] == "user" else "**TARS**"
                out += [f"{who}: {m['content']}", ""]
            path.write_text("\n".join(out), encoding="utf-8")
        else:
            path.write_text(json.dumps({"tars_export": 1, **conv}, ensure_ascii=False, indent=2), encoding="utf-8")

    def import_file(self, path):
        """Importa una conversación exportada por TARS ({"messages": [...]}) o una copia completa
        (esquema v2 con "conversations"). Con límites: tamaño del archivo, número de
        conversaciones y mensajes, y longitud de cada mensaje. Errores claros (ValueError)
        para JSON malformado o estructuras inesperadas. Devuelve el id de la primera
        conversación importada; el resumen queda en self.last_import."""
        path = Path(path)
        if path.suffix.lower() == ".md":
            raise ValueError("Los archivos .md son solo para leer: importa el .json que exporta TARS.")
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise ValueError(f"No se pudo abrir el archivo: {exc.strerror or exc}.") from None
        if size > MAX_IMPORT_BYTES:
            raise ValueError(f"El archivo ocupa {size / 2**20:.1f} MB; el máximo es "
                             f"{MAX_IMPORT_BYTES // 2**20} MB.")
        if size == 0:
            raise ValueError("El archivo está vacío.")
        try:
            raw = json.loads(path.read_bytes().decode("utf-8-sig"))
        except UnicodeDecodeError:
            raise ValueError("El archivo no está en UTF-8: no parece exportado por TARS.") from None
        except json.JSONDecodeError as exc:
            raise ValueError(f"El archivo no es JSON válido (línea {exc.lineno}, columna {exc.colno}).") from None
        except RecursionError:
            raise ValueError("El archivo tiene una estructura demasiado anidada.") from None
        if not isinstance(raw, dict):
            raise ValueError("El archivo no es una conversación exportada por TARS.")
        if isinstance(raw.get("conversations"), dict):                 # copia completa (v2)
            items = list(raw["conversations"].values())
        elif "messages" in raw:
            items = [raw]
        else:
            raise ValueError("El archivo no es una conversación exportada por TARS.")
        report = {"conversations": 0, "messages": 0}
        if len(items) > MAX_IMPORT_CONVERSATIONS:
            report["ignored_conversations"] = len(items) - MAX_IMPORT_CONVERSATIONS
            items = items[:MAX_IMPORT_CONVERSATIONS]
        prepared = []
        for conv in items:
            if not isinstance(conv, dict) or not isinstance(conv.get("messages"), list):
                report["skipped"] = report.get("skipped", 0) + 1
                continue
            msgs = self._clean(conv["messages"], report)
            if not msgs:
                continue
            title = _CONTROL_RE.sub("", str(conv.get("title") or "Importada")).strip()[:80] or "Importada"
            prepared.append((title, msgs))
        if not prepared:
            raise ValueError("No hay mensajes válidos que importar.")
        with self.lock:
            room = MAX_CONVERSATIONS - len(self.data["conversations"])
            if room <= 0:
                raise ValueError(f"Ya tienes {MAX_CONVERSATIONS} conversaciones; borra alguna antes de importar.")
            if len(prepared) > room:
                report["ignored_conversations"] = report.get("ignored_conversations", 0) + len(prepared) - room
                prepared = prepared[:room]
            first = None
            for title, msgs in prepared:
                cid = self._new_id()
                self.data["conversations"][cid] = {"title": title, "created": _now(), "updated": _now(),
                                                   "messages": msgs}
                first = first or cid
                report["conversations"] += 1
                report["messages"] += len(msgs)
            self.data["active"] = first
            self.epoch += 1
        self.save()
        self.last_import = report
        return first

    @staticmethod
    def describe_import(report):
        r = report or {}
        parts = [f"{r.get('conversations', 0)} conversación(es), {r.get('messages', 0)} mensajes"]
        if r.get("trimmed"):
            parts.append(f"{r['trimmed']} mensajes recortados a {MAX_MESSAGE_CHARS} caracteres")
        if r.get("dropped"):
            parts.append(f"{r['dropped']} mensajes antiguos descartados (máx. {MAX_HISTORY_MESSAGES} por conversación)")
        if r.get("skipped"):
            parts.append(f"{r['skipped']} elementos no válidos ignorados")
        if r.get("ignored_conversations"):
            parts.append(f"{r['ignored_conversations']} conversaciones no importadas por el límite")
        return "Importado: " + "; ".join(parts) + "."


_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _title_from(text):
    t = " ".join(text.split())
    return (t[:42] + "…") if len(t) > 43 else (t or "Conversación")


# ==================== CONSULTA ====================
def _is_retryable(exc):
    status = getattr(exc, "status_code", None)
    if status is not None:
        return status >= 500 or status == 429
    name = type(exc).__name__.lower()
    return any(k in name for k in ("connection", "timeout", "apiconnection")) or isinstance(exc, (ConnectionError, TimeoutError))


def stream_reply(client, messages, on_chunk=None, on_start=None, cancel_event=None,
                 retries=None, on_retry=None):
    """Consulta en streaming. Devuelve (texto_completo, finish_reason).

    - Reintenta con espera creciente solo errores de red/servidor ANTES del primer
      fragmento (después no, para no duplicar texto). Nunca reintenta 4xx.
    - cancel_event (threading.Event): detiene la respuesta; finish_reason = "cancelled"."""
    ensure_configured()
    retries = RETRY_DELAYS if retries is None else retries
    attempt = 0
    while True:
        try:
            response = _open_stream(client, messages, cancel_event)
            if response is None:                         # cancelada mientras el servidor pensaba
                return "", "cancelled"
            break
        except Exception as exc:
            if attempt >= len(retries) or not _is_retryable(exc) or (cancel_event and cancel_event.is_set()):
                raise
            delay = retries[attempt]
            attempt += 1
            LOGGER.warning("Fallo de conexión (%s); reintento %s en %.0f s", type(exc).__name__, attempt, delay)
            if on_retry:
                on_retry(attempt, delay)
            if cancel_event is not None:
                if cancel_event.wait(delay):
                    return "", "cancelled"
            else:
                time.sleep(delay)
    if on_start:
        on_start()
    parts = []
    finish = None
    closer = _close_on_cancel(response, cancel_event)
    try:
        for chunk in response:
            if cancel_event is not None and cancel_event.is_set():
                finish = "cancelled"
                break
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            delta = getattr(choice, "delta", None)
            content = getattr(delta, "content", None) if delta is not None else None
            if content:
                parts.append(content)
                if on_chunk:
                    on_chunk(content)
            if getattr(choice, "finish_reason", None):
                finish = choice.finish_reason
    except Exception:
        if cancel_event is not None and cancel_event.is_set():
            finish = "cancelled"                         # la lectura se cortó porque se canceló
        else:
            raise
    finally:
        if closer is not None:
            closer.set()                                 # el vigilante ya no hace falta
        _close(response)
    return "".join(parts), finish


def _close(response):
    close = getattr(response, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def _open_stream(client, messages, cancel_event):
    """Abre el streaming. Si hay cancel_event, la espera (el servidor puede tardar decenas de
    segundos en mandar la cabecera) se hace en un hilo aparte: DETENER responde al instante y
    devuelve None; si la respuesta llega luego, se cierra sin leerla."""
    def call():
        _salidas.note("modelo")
        if _salidas.has_image(messages):
            _salidas.note("pantalla")
        return client.chat.completions.create(model=MODEL_NAME, messages=messages, stream=True)
    if cancel_event is None:
        return call()
    box, done = {}, threading.Event()

    def run():
        try:
            box["r"] = call()
        except BaseException as exc:                     # se re-lanza en el hilo que espera
            box["e"] = exc
        finally:
            done.set()
            if cancel_event.is_set() and "r" in box:      # llegó tarde: nadie la va a leer
                _close(box["r"])
    threading.Thread(target=run, name="tars-open-stream", daemon=True).start()
    while not done.wait(0.05):
        if cancel_event.is_set():
            return None
    if "e" in box:
        raise box["e"]
    if cancel_event.is_set():
        _close(box["r"])
        return None
    return box["r"]


def _close_on_cancel(response, cancel_event):
    """Vigilante: si se cancela mientras el bucle está bloqueado leyendo la red (el servidor no
    manda nada), cierra la respuesta y eso desbloquea la lectura. Devuelve el evento para pararlo."""
    if cancel_event is None:
        return None
    stop = threading.Event()

    def watch():
        while not stop.is_set():
            if cancel_event.wait(0.1):
                if not stop.is_set():
                    _close(response)
                return
    threading.Thread(target=watch, name="tars-cancel-watch", daemon=True).start()
    return stop


_NO_EFFORT = set()           # servidores/modelos que no aceptan reasoning_effort (se recuerda)


def complete_text(client, messages, max_tokens=300, timeout=30, temperature=0.2, effort=None, model=None):
    """Consulta corta sin streaming (tareas internas, p. ej. proponer memorias o el copiloto).
    effort="low" pide al modelo que piense menos (más rápido); si el servidor no lo acepta,
    se repite sin él y no se vuelve a pedir."""
    ensure_configured()
    _salidas.note("modelo")
    if _salidas.has_image(messages):
        _salidas.note("pantalla")
    quick = client.with_options(timeout=timeout, max_retries=0)
    kw = dict(model=model or MODEL_NAME, messages=messages, max_tokens=max_tokens, temperature=temperature)
    key = (API_BASE_URL, kw["model"])
    if effort and key not in _NO_EFFORT:
        try:
            resp = quick.chat.completions.create(reasoning_effort=effort, **kw)
            return (resp.choices[0].message.content or "") if resp.choices else ""
        except Exception as exc:
            if getattr(exc, "status_code", None) not in (400, 422):
                raise
            _NO_EFFORT.add(key)
            LOGGER.info("El servidor no acepta reasoning_effort; se pide sin él")
    resp = quick.chat.completions.create(**kw)
    return (resp.choices[0].message.content or "") if resp.choices else ""


def is_complete_reply(reply, finish):
    """Solo se guarda una respuesta con texto cuyo final CONFIRMÓ el servidor."""
    return bool(reply and reply.strip()) and str(finish or "").lower() in COMPLETE_FINISH


def finish_note(finish):
    if finish == "length":
        return "respuesta truncada por el límite de tokens · no se guardó en la memoria"
    if finish == "content_filter":
        return "respuesta cortada por el filtro del proveedor · no se guardó en la memoria"
    if finish == "cancelled":
        return "detenida · no se guardó en la memoria"
    if str(finish or "").lower() not in COMPLETE_FINISH:
        return "el servidor cerró sin confirmar el final · puede estar incompleta y no se guardó"
    return None


def detect_repetition(text, min_len=40):
    """Diagnóstico: detecta si el texto YA viene repetido (respuesta doble o párrafo duplicado)."""
    t = (text or "").strip()
    n = len(t)
    if n >= 2 * min_len:
        mid = n // 2
        for i in range(max(1, mid - 3), min(n, mid + 4)):
            left, right = t[:i].strip(), t[i:].strip()
            if len(left) >= min_len and left == right:
                return "la respuesta completa aparece dos veces seguidas"
    paras = [p.strip() for p in re.split(r"\n+", t) if len(p.strip()) >= min_len]
    for a, b in zip(paras, paras[1:]):
        if a == b:
            return f"un párrafo se repite seguido: «{a[:60]}…»"
    return None


# ==================== ENLACE ====================
_SERVER_MSG = re.compile(r"""['"]message['"]\s*:\s*['"](.+?)(?:['"]\s*[,}]|$)""")
_EXPIRED_WORDS = ("expired", "re-authenticate", "reauthenticate", "reconnect", "invalid_grant", "caducad")
_CHAT_OK = {}            # (url, modelo, clave) -> instante del último chat de prueba que funcionó
_PROBE = {"first_ms": None}      # lo que tardó el servidor en contestar al primer contacto


def server_message(exc_or_text):
    """El motivo que da el servidor en un error HTTP (desde la excepción de OpenAI o su texto)."""
    body = getattr(exc_or_text, "body", None)
    if isinstance(body, dict):
        err = body.get("error", body)
        if isinstance(err, dict) and err.get("message"):
            return " ".join(str(err["message"]).split())[:220]
    m = _SERVER_MSG.search(str(exc_or_text or ""))
    return " ".join(m.group(1).split())[:220] if m else ""


def auth_hint(exc_or_text):
    """Un 401/403 puede ser la clave de TARS o una cuenta caducada DENTRO del servidor (p. ej. OmniRoute
    con la sesión de un proveedor vencida). Devuelve ("account" | "key", explicación)."""
    reason = server_message(exc_or_text)
    if any(w in reason.lower() for w in _EXPIRED_WORDS):
        m = re.match(r"\s*\[([\w.\-]+)\]", reason)
        who = f"la cuenta «{m.group(1)}»" if m else "la cuenta del proveedor"
        return "account", (f"El servidor responde, pero {who} ha caducado dentro de él: vuelve a conectarla "
                           "en el panel del servidor (OmniRoute). No es la clave de TARS.")
    return "key", "El servidor rechazó la clave" + (f": «{reason[:120]}»" if reason else "") + "."


def _chat_probe(client, timeout):
    """Chat mínimo (1 token) para cuando /models da 401/403: hay servidores que piden clave para listar
    modelos y no para chatear. Un éxito vale 30 min, así la comprobación periódica no gasta cuota."""
    key = (API_BASE_URL, MODEL_NAME, str(getattr(client, "api_key", "")))
    if time.monotonic() - _CHAT_OK.get(key, -1e9) < 1800:
        return True, "Enlace con el servidor de modelos OK.", 200
    try:
        quick = client.with_options(timeout=max(timeout, 15), max_retries=0)
        quick.chat.completions.create(model=MODEL_NAME, max_tokens=1,
                                      messages=[{"role": "user", "content": "ok"}])
    except Exception as exc:
        status = getattr(exc, "status_code", None)
        if status in (401, 403):
            kind, hint = auth_hint(exc)
            return False, hint + ("" if kind == "account" else f" (HTTP {status})"), \
                ("account" if kind == "account" else status)
        if status:
            return True, f"El servidor responde (HTTP {status} en el chat de prueba).", status
        return False, f"El servidor de modelos no responde: {type(exc).__name__}.", None
    _CHAT_OK[key] = time.monotonic()
    return True, "Enlace con el servidor de modelos OK.", 200


def _probe(client, timeout=8):
    """Consulta /models (y, si la rechaza, un chat mínimo). Devuelve (ok, mensaje, código_http_o_None);
    el código "account" significa que la clave vale pero una cuenta del servidor caducó."""
    if not connection_configured():
        return False, "Conexión sin configurar: abre ⚙ AJUSTES → CONEXIÓN.", None
    started = time.perf_counter()
    _PROBE["first_ms"] = None
    try:
        quick = client.with_options(timeout=timeout, max_retries=0)
        ids = [str(getattr(m, "id", "") or "").removeprefix("models/") for m in quick.models.list()]   # Gemini: «models/…»
    except Exception as exc:
        status = getattr(exc, "status_code", None)
        if status in (401, 403):
            _PROBE["first_ms"] = int((time.perf_counter() - started) * 1000)
            return _chat_probe(client, timeout)
        if status:
            return True, f"El servidor responde (HTTP {status} en /models); se usará el modelo configurado.", status
        return False, f"El servidor de modelos no responde: {type(exc).__name__}.", None
    if ids and MODEL_NAME not in ids:
        return True, (f"Enlace OK, pero el modelo configurado no aparece entre los {len(ids)} "
                      "modelos del servidor; revísalo en ⚙ AJUSTES → CONEXIÓN."), 200
    return True, "Enlace con el servidor de modelos OK.", 200


def check_connection(client, timeout=8):
    """Comprueba el enlace. Devuelve (ok, mensaje legible)."""
    ok, msg, _ = _probe(client, timeout)
    return ok, msg


def auto_connect(timeout=8):
    """Comprueba el enlace y mide la latencia. Si la clave es rechazada, prueba las claves
    alternativas de config.local.json (si las hay).
    Devuelve (cliente, ok, mensaje, clave_nueva_o_None, latencia_ms)."""
    global API_KEY
    client = create_client()
    start = time.perf_counter()
    ok, msg, status = _probe(client, timeout)
    latency = int((time.perf_counter() - start) * 1000)
    if _PROBE["first_ms"] is not None:           # sin contar la consulta de comprobación
        latency = _PROBE["first_ms"]
    if status not in (401, 403):
        return client, ok, msg, None, latency
    if not os.getenv("TARS_API_KEY"):
        for key in KEY_CANDIDATES:
            if key == API_KEY:
                continue
            alt = create_client(api_key=key)
            ok2, msg2, status2 = _probe(alt, timeout)
            if ok2 and status2 not in (401, 403):
                API_KEY = key
                return alt, True, "Clave alternativa aceptada. " + msg2, key, latency
    where = "la variable TARS_API_KEY" if os.getenv("TARS_API_KEY") else "⚙ AJUSTES → CONEXIÓN"
    return client, False, f"{msg} Revisa la clave en {where}.", None, latency


# ==================== MODO CONSOLA ====================
def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

    settings = load_settings()      # mismos ajustes (y conexión) que la interfaz
    apply_connection(settings)
    name, _ = active_profile(settings)
    print(f"🤖 TARS {VERSION} en línea. Sistema optimizado de gestión de tokens activado.")
    print(f"Perfil {name} · Humor {settings['humor']}% · Honestidad {settings['honesty']}%")
    if not connection_configured():
        print("✗ Conexión sin configurar. Define TARS_BASE_URL y TARS_MODEL, usa ⚙ AJUSTES en la "
              "interfaz o crea config.local.json (ver config.example.json).")
        return 2
    client, ok, msg, new_key, _ = auto_connect()
    if new_key:
        settings["api_key"] = new_key
        save_settings(settings)
    print(("✓ " if ok else "✗ ") + msg)
    print("Escribe 'salir' para terminar la sesión.\n")

    conversation_history = []

    while True:
        try:
            user_input = input("Tú: ")
        except (EOFError, KeyboardInterrupt):
            print("\n\nTARS: Desconectando sistemas. Ahorro de recursos completado.")
            break

        text = user_input.strip()
        if text.lower() in ("salir", "exit", "quit"):
            print("\nTARS: Desconectando sistemas. Ahorro de recursos completado.")
            break
        if not text:
            continue

        messages = build_messages(conversation_history, text, settings)
        started = []
        try:
            reply, finish = stream_reply(
                client, messages,
                on_start=lambda: (started.append(True), print("\nTARS: ", end="", flush=True)),
                on_chunk=lambda c: print(c, end="", flush=True),
                on_retry=lambda n, d: print(f"\n[reintento {n} en {d:.0f} s…]", end="", flush=True))
        except KeyboardInterrupt:
            print("\n[Respuesta interrumpida; no se guardó en el historial]\n")
            continue
        except Exception as e:
            print(f"\n[Error de sistema]: {e}\n" if not started else f"\n[Respuesta incompleta · error]: {e}\n")
            continue

        if not reply.strip():
            print("[sin contenido]\n")
            continue
        note = finish_note(finish)
        if note:
            print(f"\n[{note}]", end="")
        print("\n")

        # Solo se guarda el turno cuando la respuesta terminó bien (no vacía ni truncada).
        if not is_complete_reply(reply, finish):
            continue
        conversation_history.extend([{"role": "user", "content": text},
                                     {"role": "assistant", "content": reply}])
        del conversation_history[:-200]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
