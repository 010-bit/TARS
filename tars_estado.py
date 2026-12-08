"""Estado compartido de la aplicación: ajustes, historial, memoria, telemetría, cola de eventos,
cliente del modelo y tema activo. Lo importan todos los módulos de la interfaz.

Los valores mutables se modifican EN SITIO (theme, tars_config) o como atributo del módulo
(estado.client), para que todos vean siempre el mismo objeto.
"""
import queue
import random
import threading
import logging
import os
from logging.handlers import RotatingFileHandler
from PyQt6.QtGui import QColor

import tars_cerebro as cerebro
import tars_memoria as memoria
import tars_sistema as sistema


# ==================== CONFIG ====================
# La conexión (URL, modelo, clave) vive en tars_cerebro.py y se cambia en caliente desde
# ⚙ AJUSTES → CONEXIÓN. El código no contiene ninguna URL ni clave por defecto.
VERSION = cerebro.VERSION
MAX_CONTEXT_MESSAGES = cerebro.MAX_CONTEXT_MESSAGES
MAX_CHAT_BLOCKS = 500
DATA_DIR = cerebro.DATA_DIR
MAX_HISTORY_MESSAGES = cerebro.MAX_HISTORY_MESSAGES
LOGGER = logging.getLogger("tars")


class RedactingFormatter(logging.Formatter):
    """El log nunca contiene la clave, la dirección del servidor, el modelo, tokens ni imágenes."""

    def format(self, record):
        return cerebro.redact(super().format(record))


def setup_logging():
    """Log en ~/.tars/tars.log: cada respuesta queda registrada con su número, fragmentos y tamaño."""
    root = logging.getLogger("tars")
    if root.handlers:
        return
    root.setLevel(logging.INFO)
    fmt = RedactingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        fh = RotatingFileHandler(DATA_DIR / "tars.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
        fh.setFormatter(fmt)
        root.addHandler(fh)
    except OSError:
        pass
    sh = logging.StreamHandler()
    sh.setLevel(logging.WARNING)
    sh.setFormatter(fmt)
    root.addHandler(sh)


setup_logging()

client = cerebro.create_client()
response_queue = queue.Queue()
sys_stats = {"cpu": 0.0, "ram": 0.0, "latency": 0}       # lo leen el retículo y los paneles
stats_lock = threading.Lock()
tars_config = cerebro.load_settings()   # todos los ajustes (persisten en ~/.tars/config.json)
history = cerebro.HistoryStore()        # conversaciones con nombre (esquema v2, migra el antiguo)
memory_store = memoria.MemoryStore(DATA_DIR / "memoria.json")


def section(name):
    """Sub-diccionario de ajustes (performance, memory, wellbeing, lights, mic), siempre válido."""
    d = tars_config.get(name)
    if not isinstance(d, dict):
        d = {}
        tars_config[name] = d
    return d


monitor = sistema.SystemMonitor(lambda: section("performance"))

ANIM = {"t": 0.0, "fps": 60.0}   # reloj global de animación (lo usan paneles, botones, barras)

THEMES = {
    "glass": {
        "name": "TEMA 1: LIQUID GLASS",
        "panel_bg": QColor(0, 0, 0, 175),
        "border": QColor(235, 240, 246),
        "primary": "#EAF2FA",
        "accent": "#FFFFFF",
        "text": "#E8EDF2",
        "style": "glass",
        "font_sys": "Segoe UI"
    },
    "carbon": {
        "name": "TEMA 2: CARBONO FORJADO",
        "panel_bg": QColor(8, 5, 4, 200),
        "border": QColor(255, 58, 26),
        "primary": "#FF3A1A",
        "accent": "#FF9A3D",
        "text": "#F0F0F0",
        "style": "forged",
        "font_sys": "Trebuchet MS"
    },
    "cyberpunk": {
        "name": "TEMA 3: CYBERPUNK · MEGACIUDAD NEÓN",
        "panel_bg": QColor(2, 6, 20, 215),
        "border": QColor(0, 229, 255),
        "primary": "#38B6FF",
        "accent": "#FF2FB3",
        "text": "#E6EEFF",
        "style": "led",
        "font_sys": "Impact"
    },
    "simbiote": {
        "name": "TEMA 4: SIMBIOTE · SEGUNDA PIEL",
        "panel_bg": QColor(4, 3, 8, 232),
        "border": QColor(176, 150, 235),
        "primary": "#CDBEFF",
        "accent": "#F2ECFF",
        "text": "#ECE7F6",
        "style": "neural",
        "font_sys": "Segoe UI Semibold"
    },
    "wayne": {                           # modo Bruce Wayne: negro, acero y un hilo de oro viejo
        "name": "TEMA 5: BRUCE WAYNE · NOCHE CERRADA",
        "panel_bg": QColor(3, 4, 6, 232),
        "border": QColor(74, 80, 90),
        "primary": "#C3CAD4",
        "accent": "#D9AE5F",
        "text": "#D8DCE2",
        "style": "glass",
        "font_sys": "Bahnschrift",
        "bg_dim": 80                     # el cristal del fondo, casi apagado: solo se intuye
    }
}

# ---------- personalización: colores y fuentes por tema, escala de texto, núcleo ----------
BASE_THEMES = {k: dict(v, font_mono="Consolas") for k, v in THEMES.items()}
COLOR_KEYS = (("primary", "Color principal"), ("accent", "Color de acento"),
              ("text", "Color del texto"), ("border", "Color de bordes"))
CORE_STYLES = {"full": "Completo · anillos + esfera", "rings": "Solo anillos", "sphere": "Solo esfera",
               "avatar": "Avatar · cara robótica"}
UI_SCALE = [1.0]            # escala global de fuentes (se actualiza al aplicar la apariencia)

def appearance():
    a = tars_config.get("appearance")
    if not isinstance(a, dict):
        a = {}
        tars_config["appearance"] = a
    if not isinstance(a.get("themes"), dict):
        a["themes"] = {}
    return a

def _num(value, default, lo, hi):
    try:
        return max(lo, min(hi, float(value)))
    except (TypeError, ValueError):
        return default

def font_scale():
    return _num(appearance().get("font_scale"), 1.0, 0.8, 1.3)

def spin_factor():
    return _num(appearance().get("spin"), 1.0, 0.0, 3.0)

def core_style():
    st = appearance().get("core_style")
    return st if st in CORE_STYLES else "full"

def build_theme(key):
    """Tema base + lo que el usuario cambió en ⚙ AJUSTES (colores y fuentes)."""
    t = dict(BASE_THEMES[key])
    over = appearance()["themes"].get(key, {})
    if isinstance(over, dict):
        for k in ("primary", "accent", "text"):
            if isinstance(over.get(k), str) and QColor(over[k]).isValid():
                t[k] = QColor(over[k]).name()
        if isinstance(over.get("border"), str) and QColor(over["border"]).isValid():
            t["border"] = QColor(over["border"])
        if isinstance(over.get("font_ui"), str) and over["font_ui"].strip():
            t["font_sys"] = over["font_ui"]
        if isinstance(over.get("font_mono"), str) and over["font_mono"].strip():
            t["font_mono"] = over["font_mono"]
    return t

THEME_STATE = {"key": tars_config.get("theme") if tars_config.get("theme") in THEMES else "glass"}
theme = {}                       # se actualiza EN SITIO con set_theme(): todos ven el mismo dict


def set_theme(key=None):
    """Cambia (o recalcula) el tema activo sin crear un dict nuevo."""
    if key:
        THEME_STATE["key"] = key
    theme.clear()
    theme.update(build_theme(THEME_STATE["key"]))
    return theme


set_theme()
UI_SCALE[0] = font_scale()

def comfort_on():
    """Vista cómoda: chat más grande y zona de lectura más oscura. Ya NO apaga el fondo ni los
    efectos (eso va aparte: «Atenuar el fondo» y «Destellos y glitches»)."""
    return bool(tars_config.get("comfort", True))


# ---------- opciones visuales (⚙ AJUSTES → APARIENCIA → EFECTOS) ----------
# nombre: (etiqueta, tipo, valor por defecto, mínimo, máximo, sufijo)
VISUAL_OPTIONS = {
    "fx": ("Destellos, glitches y parpadeos de neón", bool, True, 0, 1, ""),
    "bg_dim": ("Atenuar el fondo", int, 0, 0, 80, " %"),
    "bg_speed": ("Velocidad de la escena de fondo", int, 100, 0, 200, " %"),
    "particles": ("Densidad de partículas del núcleo", int, 100, 25, 100, " %"),
    "glow": ("Intensidad del brillo del núcleo", int, 100, 0, 160, " %"),
    "core_size": ("Tamaño del núcleo", int, 100, 60, 140, " %"),
    "panel_opacity": ("Opacidad de los paneles", int, 100, 40, 100, " %"),
    "links": ("Enlaces entre partículas", bool, True, 0, 1, ""),
    "reticle": ("Retícula alrededor del núcleo", bool, True, 0, 1, ""),
    "header": ("Cabecera y pie del HUD (reloj, estado, lecturas)", bool, True, 0, 1, ""),
    "scene_fps": ("FPS de la escena de fondo", int, 30, 10, 60, " FPS"),
    "panel_fps": ("FPS de los paneles", int, 20, 5, 60, " FPS"),
}
VISUAL_LOOK = ("fx", "bg_dim", "bg_speed", "particles", "glow", "core_size", "panel_opacity", "links", "reticle",
               "header")
VISUAL_PERF = ("scene_fps", "panel_fps")
QUALITY_PRESETS = {     # (FPS del núcleo, FPS escena, FPS paneles)
    "maxima": ("Máxima", 60, 60, 30),
    "equilibrada": ("Equilibrada", 60, 30, 20),
    "ligera": ("Ligera", 30, 20, 12),
}


def vis(name):
    """Valor de una opción visual, siempre válido."""
    label, kind, default, lo, hi, _ = VISUAL_OPTIONS[name]
    raw = appearance().get("visual", {}).get(name, default) if isinstance(appearance().get("visual"), dict) \
        else default
    if kind is bool:
        return bool(raw) if isinstance(raw, bool) else default
    try:
        return int(max(lo, min(hi, int(raw))))
    except (TypeError, ValueError):
        return default


def set_vis(name, value):
    a = appearance()
    if not isinstance(a.get("visual"), dict):
        a["visual"] = {}
    kind = VISUAL_OPTIONS[name][1]
    a["visual"][name] = bool(value) if kind is bool else int(value)


def fx_on():
    return vis("fx")

STREAM_DEBUG = os.getenv("TARS_DEBUG_STREAM", "") == "1"   # registra cada fragmento en tars.log


def uuid_short():
    return "%08x" % random.getrandbits(32)


def history_count_msg():
    n = len(history.list())
    return f"Tienes {n} conversaciones guardadas: ⚙ AJUSTES → CONVERSACIONES." if n > 1 else ""
