"""Importaciones y utilidades comunes de las pestañas de ⚙ AJUSTES (tars_ajustes*.py)."""
import sys
import os
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                             QLabel, QLineEdit, QPushButton, QComboBox, QDialog,
                             QTabWidget, QFormLayout, QSlider, QCheckBox, QColorDialog, QFontComboBox,
                             QScrollArea, QListWidget, QListWidgetItem, QInputDialog, QFileDialog,
                             QMessageBox, QSpinBox, QTimeEdit, QPlainTextEdit)
from PyQt6.QtCore import Qt, QTime
from PyQt6.QtGui import QColor, QBrush, QFont

import tars_cerebro as cerebro
import tars_memoria as memoria
import tars_luces as luces
import tars_sistema as sistema
import tars_acciones as acciones
import tars_noticias as noticias
import tars_modos as modos
from tars_voz import (voice_settings_from_env, ENGINES, ELEVEN_DEFAULT_MODEL, ELEVEN_DEFAULT_VOICE, ELEVEN_MODELS,
                     KOKORO_VOICES, KOKORO_LANGS, mic_problem, MIC_MODELS, EDGE_VOICES, EDGE_DEFAULT_VOICE)
from tars_estado import (
    QUALITY_PRESETS,
    VISUAL_LOOK,
    VISUAL_OPTIONS,
    VISUAL_PERF,
    appearance,
    set_vis,
    vis,
    COLOR_KEYS,
    CORE_STYLES,
    THEMES,
    THEME_STATE,
    VERSION,
    comfort_on,
    core_style,
    font_scale,
    history,
    memory_store,
    section,
    spin_factor,
    tars_config,
    theme,
)


def link_label():
    """Tipo de enlace para el pie de pantalla. Nunca muestra la dirección ni el puerto reales
    (para que capturas o directos no revelen tu servidor)."""
    try:
        from urllib.parse import urlparse
        host = (urlparse(cerebro.API_BASE_URL).hostname or "").lower()
    except ValueError:
        return "SIN CONFIGURAR"
    if not host:
        return "SIN CONFIGURAR"
    local = host in ("localhost", "127.0.0.1", "::1") or host.startswith(("192.168.", "10.")) or host.endswith(".local")
    return "LOCAL" if local else "REMOTO"


PRIVACY_SUMMARY = (
    "• Al servidor de modelos que configures se envían: tu mensaje, los últimos 6 intercambios, "
    "como mucho 5 memorias que aprobaste y un resumen del PC (uso de CPU/RAM/GPU; si preguntas por "
    "el equipo, nombres de procesos y título de la ventana activa).\n"
    "• La pantalla solo se envía si la pides, después de enseñártela, y nunca se guarda.\n"
    "• La voz (Kokoro) y el micrófono (faster-whisper) funcionan en tu PC: el audio no sale.\n"
    "• Conversaciones, memorias y ajustes se quedan en ~/.tars/. El registro tars.log no "
    "guarda la clave, la dirección del servidor ni capturas.")
