"""TARS OS · interfaz principal (ventana). El lanzador oficial es tars.py.

La interfaz está dividida por responsabilidades:
  tars_estado.py             estado compartido (ajustes, historial, tema…)
  tars_pintura.py            utilidades de dibujo
  tars_escenas.py            fondos y escenas de cada tema
  tars_hud.py                paneles, barras, botones y núcleo 3D
  tars_conversacion.py       consulta al modelo, worker, estados
  tars_reproductor.py        audio de la voz
  tars_ajustes.py            diálogos de ajustes y de compartir pantalla
  tars_ventana_*.py          partes de la ventana: voz, dispositivos, ajustes, tarjetas
"""
import os
import re
import sys
import time
import queue
import datetime
import html
import itertools
from PyQt6.QtWidgets import (QApplication, QMainWindow, QHBoxLayout, QWidget,
                             QLabel, QPushButton, QTextBrowser, QComboBox)
from PyQt6.QtCore import Qt, QTimer, QEvent, QObject
from PyQt6.QtGui import QColor, QBrush, QTextCursor, QTextCharFormat, QTextBlockFormat

import tars_cerebro as cerebro
import tars_inicio as inicio
import tars_luces as luces
import tars_modos as modos
import tars_rutinas as rutinas
import tars_sistema as sistema
from tars_voz import VoiceEngine
import tars_estado as estado
from tars_estado import (
    ANIM,
    DATA_DIR,
    LOGGER,
    MAX_CHAT_BLOCKS,
    MAX_CONTEXT_MESSAGES,
    MAX_HISTORY_MESSAGES,
    THEMES,
    THEME_STATE,
    VERSION,
    comfort_on,
    font_scale,
    history,
    history_count_msg,
    memory_store,
    monitor,
    response_queue,
    section,
    stats_lock,
    sys_stats,
    tars_config,
    theme,
)
from tars_hud import (
    Core3DWidget,
    make_core,
    make_overlay,
    HUDBar,
    HUDButton,
    HUDPanel,
    InputFrame,
)
from tars_reproductor import (
    AudioPlayer,
)
from tars_conversacion import (
    CoreStateMachine,
    chat_worker,
    check_link_async,
)
from tars_ventana_voz import (
    VozMixin,
)
from tars_ventana_dispositivos import (
    DispositivosMixin,
)
from tars_ventana_ajustes import (
    AjustesMixin,
)
from tars_ventana_asistente import AsistenteMixin
from tars_ventana_juego import JuegoMixin
from tars_ventana_whatsapp import WhatsAppMixin
from tars_ventana_telegram import TelegramMixin
from tars_ventana_operaciones import OperacionesMixin
from tars_ventana_modos import ModosMixin
from tars_ventana_cerebro_local import CerebroLocalMixin
from tars_ventana_tarjetas import (
    TarjetasMixin,
)


# Compatibilidad: nombres que antes vivían en este archivo (scripts y pruebas antiguas).
# history, tars_config, memory_store, monitor, chat_worker, THEMES… ya se importan arriba.
from tars_estado import RedactingFormatter, appearance  # noqa: E402,F401
from tars_escenas import BUILDERS, SCENES  # noqa: E402,F401
from tars_conversacion import ChatWorker, query_model  # noqa: E402,F401
from tars_ajustes import ScreenShareDialog, SettingsDialog  # noqa: E402,F401


def _windows_timer_1ms():
    """Windows reparte el tiempo en saltos de 15,6 ms: si un fotograma tarda 17 ms, el siguiente
    llega a los 31 ms (32 FPS). Con resolución de 1 ms la animación va a lo que da el equipo."""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.winmm.timeBeginPeriod(1)
        except Exception:
            pass


class PushToTalkFilter(QObject):
    """Captura F4 (pulsar y mantener) en toda la aplicación, aunque el foco esté en el chat."""

    KONAMI_KEYS = {Qt.Key.Key_Up: "up", Qt.Key.Key_Down: "down", Qt.Key.Key_Left: "left",
                   Qt.Key.Key_Right: "right", Qt.Key.Key_B: "b", Qt.Key.Key_A: "a"}

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        import tars_bobadas
        self.konami = tars_bobadas.Konami()
        self._last_stamp = None

    # Cualquier señal de que alguien usa TARS lo saca del reposo en ese mismo instante.
    ACTIVITY = frozenset((QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
                          QEvent.Type.Wheel, QEvent.Type.KeyPress, QEvent.Type.TouchBegin, QEvent.Type.TouchUpdate,
                          QEvent.Type.DragMove))

    def eventFilter(self, obj, event):
        et = event.type()
        if et in self.ACTIVITY:
            self.win.wake_up()
        if et == QEvent.Type.KeyPress and not event.isAutoRepeat():
            stamp = (event.timestamp(), event.key())         # el mismo evento pasa por varios objetos
            if stamp != self._last_stamp:
                self._last_stamp = stamp
                name = self.KONAMI_KEYS.get(event.key())
                if (name and self.konami.feed(name)) or (not name and self.konami.feed("")):
                    QTimer.singleShot(0, self.win.konami)
        if et in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and event.key() == Qt.Key.Key_F4:
            if not event.isAutoRepeat():
                if et == QEvent.Type.KeyPress:
                    self.win.mic_start()
                else:
                    self.win.mic_stop()
            return True
        return False


class _Stage(QWidget):
    """Contenedor de la ventana: el núcleo (software u OpenGL) al fondo y el resto encima."""
    core = None
    layer = None                       # reflejos de los controles, en la GPU (tars_hud.OverlayGL)

    def resizeEvent(self, e):
        for wdg in (self.core, self.layer):
            if wdg is not None:
                wdg.setGeometry(self.rect())
        super().resizeEvent(e)


# ==================== VENTANA ====================
class TarsWindow(OperacionesMixin, CerebroLocalMixin, ModosMixin, TelegramMixin, WhatsAppMixin, JuegoMixin, AsistenteMixin, VozMixin, DispositivosMixin, AjustesMixin, TarjetasMixin, QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"TARS OS {VERSION}")
        self.setMinimumSize(960, 640)
        # El núcleo ocupa todo el escenario y los paneles van ENCIMA como hermanos (no como
        # hijos): así, con la GPU, repintar el núcleo no obliga a repintar los paneles.
        self.stage = _Stage(self)
        self.setCentralWidget(self.stage)
        self.core_widget = make_core(self.stage, gpu=bool(section("performance").get("gpu", True)))
        self.stage.core = self.core_widget
        self.frame = 0
        self.last_time = time.perf_counter()
        self.speak_timer = 0.0
        self.request_active = False
        self.closing = False
        self.state = CoreStateMachine(self._on_state_change)

        # chat: cada petición tiene un número; la respuesta se escribe en su propio bloque
        self.req_counter = itertools.count(1)
        self.active_req = None         # petición en vuelo
        self.display_req = None        # petición cuyo texto se muestra (None tras borrar/cambiar)
        self.reply = None              # {"id", "cursor", "chars", ...} del bloque abierto
        self.cards = {}                # tarjetas con enlaces (memoria, recordatorios) pendientes

        # ajustes persistentes (guardado diferido para no escribir en cada paso del arrastre)
        self.config_save_timer = QTimer(self)
        self.config_save_timer.setSingleShot(True)
        self.config_save_timer.setInterval(500)
        self.config_save_timer.timeout.connect(lambda: cerebro.save_settings(tars_config))

        # voz y micrófono
        self.voice_tag = None          # petición cuya voz se está reproduciendo/esperando
        self.voice_error_tag = None
        self.audio = AudioPlayer(self, on_error=self._audio_error)
        self.voice_engine = None
        self.voice_status = ""
        self.voice_state = None
        self.settings_dialog = None
        self.mic = None
        self.mic_state = None
        self._create_voice_engine()
        self.rebuild_mic(silent=True)

        # luces, recordatorios y rendimiento
        self.lights = luces.LightsManager(lambda: section("lights"), self._bg_event)
        self.reminders = sistema.ReminderScheduler(lambda: section("wellbeing"))
        self.game_active = None
        self.perf_alerted = set()
        self.perf_rec = sistema.PerfRecorder(DATA_DIR)     # Ctrl+F3: medición por modos
        self.share_dialog = None                           # captura esperando confirmación
        self._snap = monitor.snapshot()
        self._snap_clock = 0.0
        self._last_stats = None

        self.build_ui()
        self.apply_theme_styles()
        self.reload_profiles()
        self.render_history(intro=True)
        if inicio.started_for_routines() or (inicio.started_at_login() and tars_config.get("start_minimized", False)):
            # lo abrió Windows: discreto, en la barra de tareas; al pulsarlo sale a pantalla completa, como siempre.
            # (WA_ShowWithoutActivating no vale aquí: en Windows deja la ventana a la vista)
            self.setWindowState(Qt.WindowState.WindowMinimized | Qt.WindowState.WindowFullScreen)
            self.show()
        else:
            self.showFullScreen()

        _windows_timer_1ms()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)   # en Windows el «grueso» redondea a 15,6 ms y no llega a 60 FPS
        self.timer.timeout.connect(self.update_logic)
        self.apply_performance()
        self.reminder_timer = QTimer(self)
        self.reminder_timer.timeout.connect(self.check_reminders)
        self.reminder_timer.start(30_000)
        self.health_timer = QTimer(self)                 # comprobación periódica del enlace
        self.health_timer.timeout.connect(lambda: (not self.request_active) and check_link_async())
        self.health_timer.start(120_000)
        self._keys = PushToTalkFilter(self)
        QApplication.instance().installEventFilter(self._keys)

        local_on = bool((tars_config.get("local_brain") or {}).get("enabled"))
        if cerebro.connection_configured() and not local_on:
            check_link_async()
        elif not local_on:
            self.core_widget.link = ("unset", 0)
            offer = (tars_config.get("local_brain") or {}).get("offer", True)
            self._system_line("Bienvenido a TARS." + (" Elige abajo cómo quieres que piense." if offer else
                              " Primero configura tu servidor de modelos en ⚙ AJUSTES → CONEXIÓN."), "#ffaa33")
            if not offer:
                QTimer.singleShot(700, lambda: self.open_settings("CONEXIÓN"))
        QTimer.singleShot(4000, self.ask_stale_memory)
        self.setup_operations()
        self.setup_game()
        self.setup_assistant()
        self.setup_whatsapp()
        self.setup_telegram()
        self.setup_modes()
        self.setup_local_brain()
        self._refresh_watch_button()

    # ---------- interfaz ----------
    def build_ui(self):
        self.panel_stats = HUDPanel("TELEMETRÍA DEL SISTEMA", self.stage, key="stats",
                                    on_toggle=self.toggle_panel)
        self.lbl_lat = QLabel("Latencia Orbital: 0 ms")
        self.lbl_cpu = QLabel("Carga CPU: 0%")
        self.bar_cpu = HUDBar()
        self.lbl_ram = QLabel("Uso Memoria: 0%")
        self.bar_ram = HUDBar()
        for w in [self.lbl_lat, self.lbl_cpu, self.bar_cpu, self.lbl_ram, self.bar_ram]:
            self.panel_stats.vbox.addWidget(w)
        self.panel_stats.vbox.addStretch(1)

        self.panel_config = HUDPanel("MATRIZ DE PERSONALIDAD", self.stage, key="config",
                                     on_toggle=self.toggle_panel)
        self.lbl_prof = QLabel(f"Perfil: {tars_config['profile']}")
        self.lbl_honesty = QLabel(f"Honestidad: {tars_config['honesty']}%")
        self.bar_honesty = HUDBar(on_change=self.change_honesty)
        self.bar_honesty.setValue(tars_config['honesty'])
        self.lbl_humor = QLabel(f"Humor: {tars_config['humor']}%")
        self.bar_humor = HUDBar(on_change=self.change_humor)
        self.bar_humor.setValue(tars_config['humor'])
        for w in [self.lbl_prof, self.lbl_honesty, self.bar_honesty, self.lbl_humor, self.bar_humor]:
            self.panel_config.vbox.addWidget(w)
        self.voice_combo = QComboBox(self.stage)
        self.voice_combo.currentIndexChanged.connect(self.change_voice_profile)
        self.panel_config.vbox.addWidget(QLabel("Perfil de voz y respuesta:"))
        self.panel_config.vbox.addWidget(self.voice_combo)
        self.history_button = QPushButton("BORRAR HISTORIAL", self.stage)
        self.history_button.setToolTip("Borra la conversación actual (las demás se conservan)")
        self.history_button.clicked.connect(self.clear_history)
        self.panel_config.vbox.addWidget(self.history_button)
        self.voice_button = QPushButton("", self.stage)
        self.voice_button.clicked.connect(self.toggle_voice)
        self.view_button = QPushButton("", self.stage)
        self.view_button.clicked.connect(self.toggle_comfort)
        self.view_button.setToolTip("Vista cómoda: chat más grande y legible (F2). F1: modo foco")
        self._refresh_voice_button()
        self._refresh_view_button()
        toggles = QHBoxLayout()
        toggles.setSpacing(8)
        toggles.addWidget(self.voice_button)
        toggles.addWidget(self.view_button)
        self.panel_config.vbox.addLayout(toggles)
        self.panel_config.vbox.addStretch(1)

        self.panel_chat = HUDPanel("REGISTRO DE TRANSMISIÓN", self.stage, key="chat",
                                   on_toggle=self.toggle_panel)
        self.chat_display = QTextBrowser()
        self.chat_display.setReadOnly(True)
        self.chat_display.setOpenLinks(False)
        self.chat_display.setOpenExternalLinks(False)
        self.chat_display.anchorClicked.connect(self.on_card_link)
        self.chat_display.setUndoRedoEnabled(False)
        self.chat_display.document().setMaximumBlockCount(MAX_CHAT_BLOCKS)
        self.chat_display.document().setDocumentMargin(6)
        self.panel_chat.vbox.addWidget(self.chat_display)

        self.input_frame = InputFrame("Transmita su comando...  (F4: mantener para hablar · Ctrl+Alt+T: manos libres)", self.stage)
        self.input_box = self.input_frame.edit
        # Enter envía; mientras TARS responde, Enter no hace nada (solo el botón DETENER detiene).
        self.input_box.returnPressed.connect(lambda: None if self.request_active else self.send_command())

        self.btn_send = HUDButton("ENVIAR", self.stage)
        self.btn_send.clicked.connect(self.send_command)
        self.btn_mic = HUDButton("MIC", self.stage)
        self.btn_mic.setToolTip("Mantén pulsado para hablar (o mantén F4)")
        self.btn_mic.pressed.connect(self.mic_start)
        self.btn_mic.released.connect(self.mic_stop)

        self.stage.layer = make_overlay(self.core_widget, self.stage, (
            self.panel_stats, self.panel_config, self.panel_chat, self.input_frame, self.btn_send, self.btn_mic,
            self.bar_cpu, self.bar_ram, self.bar_honesty, self.bar_humor))

        self.theme_combo = QComboBox(self.stage)
        for key, t in THEMES.items():
            self.theme_combo.addItem(t["name"], key)
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(THEME_STATE["key"])))
        self.theme_combo.currentIndexChanged.connect(self.change_theme)

        self.settings_button = QPushButton("⚙  AJUSTES", self.stage)
        self.settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_button.setToolTip("Apariencia, conexión, voz, memoria, conversaciones, bienestar, "
                                        "luces y rendimiento (Ctrl+,)")
        self.settings_button.clicked.connect(lambda: self.open_settings())
        self.watch_button = QPushButton("", self.stage)
        self.watch_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.watch_button.setToolTip("Visión continua de tu pantalla: TARS la ve y la comenta si merece la "
                                     "pena. Clic para activar o desactivar (también «deja de mirar mi pantalla»).")
        self.watch_button.clicked.connect(lambda: self.set_watch(not self.watch_on()))
        self.ops_button = QPushButton("OPERACIONES", self.stage)
        self.ops_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ops_button.setToolTip("Centro de operaciones (F8): lo que espera tu firma, rutinas, recetas, permisos "
                                   "y lo que ha aprendido")
        self.ops_button.clicked.connect(lambda: self.open_operations())

    def resizeEvent(self, event):
        if event is not None:
            super().resizeEvent(event)
        if not hasattr(self, 'panel_stats'):
            return
        w, h = self.width(), self.height()
        margin = max(18, int(w * 0.025))
        combo_w = min(285, max(190, int(w * 0.22)))
        combo_x = max(margin, w - combo_w - margin)
        self.theme_combo.setGeometry(combo_x, 22, combo_w, 32)
        set_w = 132
        self.settings_button.setGeometry(combo_x - set_w - 10, 22, set_w, 32)
        watch_w = 138
        self.watch_button.setGeometry(combo_x - set_w - watch_w - 20, 22, watch_w, 32)
        self.core_widget.clock_right = combo_x - set_w - watch_w - 36
        for wdg in (self.settings_button, self.watch_button, self.ops_button, self.voice_combo, self.history_button, self.voice_button,
                    self.view_button):
            wdg.setStyleSheet(self.theme_combo.styleSheet())
        left_w = min(int(w * 0.225), max(205, int(w * 0.25)))
        chat_x = int(w * 0.735)
        chat_w = max(240, w - chat_x - margin)
        self._layout_panels(margin, left_w, chat_x, chat_w)
        self.core_widget.safe_left = margin + left_w            # las lecturas no van debajo
        self.core_widget.safe_right = chat_x                    # de los paneles
        input_x = int(w * 0.23)
        input_y = int(h * 0.855)
        send_x = int(w * 0.65)
        send_w = min(int(w * 0.10), max(96, w - send_x - margin))
        mic_w = max(70, int(send_w * 0.6))
        self.input_frame.setGeometry(input_x, input_y, max(180, send_x - input_x - 12), int(h * 0.07))
        self.btn_send.setGeometry(send_x, input_y, send_w, int(h * 0.07))
        self.btn_mic.setGeometry(send_x + send_w + 8, input_y, mic_w, int(h * 0.07))
        ops_x = send_x + send_w + mic_w + 20                    # hueco libre a la derecha del micrófono
        ops_w = max(118, min(170, w - margin - ops_x))
        self.ops_button.setGeometry(w - margin - ops_w, input_y + (int(h * 0.07) - 32) // 2, ops_w, 32)

    # ---------- paneles plegables y modo foco ----------
    def layout_state(self):
        lay = tars_config.get("layout")
        if not isinstance(lay, dict):
            lay = tars_config["layout"] = {}
        if not isinstance(lay.get("collapsed"), dict):
            # Por defecto, interfaz despejada: los paneles laterales plegados (un clic los abre).
            lay["collapsed"] = {"stats": True, "config": True, "chat": False}
        lay.setdefault("focus", False)
        return lay

    def toggle_panel(self, panel):
        lay = self.layout_state()
        lay["collapsed"][panel.key] = not lay["collapsed"].get(panel.key, False)
        self.config_save_timer.start()
        self._relayout()

    def set_focus_mode(self, on=None):
        lay = self.layout_state()
        lay["focus"] = (not lay["focus"]) if on is None else bool(on)
        self.config_save_timer.start()
        self._relayout()
        self._system_line("Modo foco activado: F1 para volver a ver los paneles." if lay["focus"]
                          else "Modo foco desactivado.", self.DIM)

    def _relayout(self):
        self.resizeEvent(None)

    def _layout_panels(self, margin, left_w, chat_x, chat_w):
        w, h = self.width(), self.height()
        lay = self.layout_state()
        col = lay["collapsed"]
        focus = lay["focus"]
        bar_h = HUDPanel.TITLE_H + 18
        y = int(h * 0.085)
        covers = []
        for panel, full_h in ((self.panel_stats, int(h * 0.32)), (self.panel_config, int(h * 0.40))):
            panel.setVisible(not focus)
            if focus:
                continue
            collapsed = bool(col.get(panel.key))
            panel.set_collapsed(collapsed)
            ph = bar_h if collapsed else full_h
            panel.setGeometry(margin, y, left_w, ph)
            covers.append(panel.geometry())
            y += ph + int(h * 0.035)
        collapsed = bool(col.get("chat"))
        self.panel_chat.set_collapsed(collapsed)
        self.panel_chat.setGeometry(chat_x, int(h * 0.085), chat_w, bar_h if collapsed else int(h * 0.70))
        covers.append(self.panel_chat.geometry())
        self.core_widget.cover_rects = covers

    def apply_theme_styles(self):
        f_sys = theme["font_sys"]
        prim = theme["primary"]
        bord = theme["border"].name()
        sc = font_scale()
        chat_px = f"{(13.5 if comfort_on() else 12) * sc:.1f}px"      # vista cómoda: chat más grande
        ui_px = f"{12.5 * sc:.1f}px"
        in_px = f"{13.5 * sc:.1f}px"
        text_c = theme["text"]
        qss = f"""
        QWidget {{
            font-family: "{f_sys}";
            font-size: {ui_px};
            color: {text_c};
        }}
        QLabel {{ background: transparent; }}
        QTextEdit, QTextBrowser {{
            background-color: transparent;
            border: none;
            font-family: "{theme['font_mono']}";
            font-size: {chat_px};
            selection-background-color: {prim};
            selection-color: #000000;
        }}
        QLineEdit {{
            background: transparent;
            border: none;
            font-size: {in_px};
            selection-background-color: {prim};
            selection-color: #000000;
        }}
        QScrollBar:vertical {{
            background: rgba(0, 0, 0, 70);
            width: 8px;
            border-radius: 4px;
            margin: 0;
        }}
        QScrollBar::handle:vertical {{
            background: {prim};
            border-radius: 4px;
            min-height: 24px;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
        QComboBox {{
            background-color: rgba(0, 0, 0, 205);
            border: 2px solid {bord};
            border-radius: 6px;
            padding: 5px 10px;
            font-weight: bold;
        }}
        QComboBox::drop-down {{ border: none; }}
        QPushButton {{
            background-color: rgba(0, 0, 0, 205);
            border: 2px solid {bord};
            border-radius: 6px;
            padding: 5px 8px;
            font-weight: bold;
        }}
        QComboBox QAbstractItemView {{
            background-color: rgba(5, 5, 8, 250);
            border: 1px solid {bord};
            selection-background-color: {prim};
            selection-color: #000000;
        }}
        QPushButton:hover, QComboBox:hover {{ border-color: {prim}; }}
        QToolTip {{
            background-color: rgb(10, 10, 14);
            color: {text_c};
            border: 1px solid {bord};
            padding: 6px;
        }}
        #tarsSettings {{ background-color: rgb(9, 9, 13); }}
        #tarsSettings QScrollArea, #tarsSettings QScrollArea > QWidget > QWidget {{ background: transparent; }}
        #tarsSettings QLabel {{ color: {text_c}; }}
        #tarsSettings QLabel#note {{ color: rgba(220, 224, 232, 150); }}
        #tarsSettings QLabel#section {{ color: {prim}; font-weight: bold; padding-top: 10px; letter-spacing: 1px; }}
        #tarsSettings QLineEdit, #tarsSettings QPlainTextEdit, #tarsSettings QSpinBox, #tarsSettings QTimeEdit {{
            background-color: rgba(255, 255, 255, 12);
            border: 1px solid {bord};
            border-radius: 6px;
            padding: 6px 8px;
        }}
        #tarsSettings QLineEdit:focus, #tarsSettings QPlainTextEdit:focus {{ border-color: {prim}; }}
        #tarsSettings QListWidget {{
            background-color: rgba(255, 255, 255, 8);
            border: 1px solid {bord};
            border-radius: 6px;
            padding: 4px;
        }}
        #tarsSettings QListWidget::item {{ padding: 5px; }}
        #tarsSettings QListWidget::item:selected {{ background: {prim}; color: #000000; }}
        #tarsSettings QTabWidget::pane {{
            border: 1px solid {bord};
            border-radius: 8px;
            top: -1px;
        }}
        #tarsSettings QTabBar::tab {{
            background: rgba(255, 255, 255, 10);
            color: {text_c};
            padding: 8px 12px;
            margin-right: 3px;
            border-top-left-radius: 6px;
            border-top-right-radius: 6px;
            font-weight: bold;
        }}
        #tarsSettings QTabBar::tab:selected {{ background: {prim}; color: #000000; }}
        #tarsSettings QSlider::groove:horizontal {{
            height: 6px;
            background: rgba(255, 255, 255, 30);
            border-radius: 3px;
        }}
        #tarsSettings QSlider::handle:horizontal {{
            background: {prim};
            width: 16px;
            margin: -6px 0;
            border-radius: 8px;
        }}
        #tarsSettings QCheckBox {{ spacing: 8px; }}
        """
        self.setStyleSheet(qss)
        self.chat_display.document().setDefaultStyleSheet(
            f"a {{ color: {theme['accent']}; font-weight: bold; text-decoration: none; }}")
        self.core_widget.update()

    def changeEvent(self, event):
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, "timer"):
            self.core_widget.paused = self.isMinimized()
            self.apply_performance()
        elif event.type() == QEvent.Type.ActivationChange and hasattr(self, "timer"):
            self.wake_up()
            self.apply_performance()               # en segundo plano, menos FPS
        super().changeEvent(event)

    def change_honesty(self, value):
        tars_config["honesty"] = int(value)
        self.lbl_honesty.setText(f"Honestidad: {tars_config['honesty']}%")
        self.config_save_timer.start()

    def change_humor(self, value):
        tars_config["humor"] = int(value)
        self.lbl_humor.setText(f"Humor: {tars_config['humor']}%")
        self.config_save_timer.start()

    # ---------- registro de transmisión ----------
    # Todo se escribe con cursores propios y bloques con formato: interlineado cómodo,
    # separación entre mensajes y sin depender del cursor visible.
    DIM = "#8a8f98"

    @staticmethod
    def _fmt(color):
        f = QTextCharFormat()
        f.setForeground(QBrush(QColor(color)))
        return f

    def _block_format(self, top=0.0):
        f = QTextBlockFormat()
        if comfort_on():
            f.setLineHeight(135.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        f.setTopMargin(top if comfort_on() else top * 0.5)
        return f

    def _new_block(self, top=0.0):
        doc = self.chat_display.document()
        cursor = QTextCursor(doc)
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if doc.isEmpty():
            cursor.setBlockFormat(self._block_format(0.0))
        else:
            cursor.insertBlock(self._block_format(top))
        return cursor

    def _system_line(self, text, color=None):
        c = self._new_block(top=6)
        c.insertText(text, self._fmt(color or theme["accent"]))

    def _write_cmd(self, req_id, text):
        c = self._new_block(top=14)
        c.insertText(datetime.datetime.now().strftime("%H:%M  "), self._fmt(self.DIM))
        c.insertText(f"CMD #{req_id}: " if req_id else "CMD: ", self._fmt(theme["primary"]))
        c.insertText(text.replace("\r\n", "\n").replace("\r", "\n"), self._fmt(theme["primary"]))

    def _write_local_reply(self, text):
        c = self._new_block(top=5)
        c.insertText("TARS: ", self._fmt(theme["accent"]))
        c.insertText(text, self._fmt(theme["text"]))

    def _card(self, text, actions, color=None):
        """Tarjeta con enlaces de acción (memoria, recordatorios). actions: [(etiqueta, url)]."""
        c = self._new_block(top=8)
        c.insertText(text + "  ", self._fmt(color or theme["accent"]))
        links = "  ·  ".join(f'<a href="{html.escape(url)}">{html.escape(label)}</a>' for label, url in actions)
        c.insertHtml(links)

    def render_history(self, intro=False, limit=30):
        """Muestra los últimos mensajes de la conversación activa."""
        self.chat_display.clear()
        self.chat_display.document().setMaximumBlockCount(MAX_CHAT_BLOCKS)
        conv = history.active()
        msgs = history.messages()[-limit:]
        turns = len(cerebro.trim_to_turns(history.messages(), MAX_HISTORY_MESSAGES)) // 2
        self._system_line(f"Conversación «{conv['title']}»" + (
            f" · {'1 intercambio previo' if turns == 1 else f'{turns} intercambios previos'} "
            f"(como contexto se envían los últimos {MAX_CONTEXT_MESSAGES // 2})" if turns else " · nueva"))
        for m in msgs:
            if m["role"] == "user":
                c = self._new_block(top=12)
                c.insertText("CMD: " + m["content"], self._fmt(theme["primary"]))
            else:
                c = self._new_block(top=4)
                c.insertText("TARS: ", self._fmt(theme["accent"]))
                c.insertText(m["content"], self._fmt(theme["text"]))
        if intro and history_count_msg():
            self._system_line(history_count_msg(), self.DIM)
        sb = self.chat_display.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _begin_reply(self, req_id):
        """Abre un bloque propio para la respuesta; los fragmentos se escriben solo ahí,
        con un cursor independiente del cursor visible (clics o selección no lo mueven)."""
        cursor = self._new_block(top=5)
        label = f"TARS #{req_id}: "
        first_block = cursor.block()
        cursor.insertText(label, self._fmt(theme["accent"]))
        self.reply = {"id": req_id, "cursor": cursor, "chars": 0, "label": label,
                      "first_block": first_block, "received": []}

    def _append_reply(self, text):
        if self.reply is None:
            return
        self.reply["received"].append(text)
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        self.reply["cursor"].insertText(text, self._fmt(theme["text"]))
        self.reply["chars"] += len(text)

    def _visible_reply_text(self):
        """Texto que realmente quedó en pantalla para la respuesta abierta (sin la etiqueta)."""
        r = self.reply
        block = r["first_block"]
        if not block.isValid():
            return None                        # el límite de bloques ya recortó su inicio
        last = r["cursor"].block().blockNumber()
        parts = []
        for _ in range(MAX_CHAT_BLOCKS + 1):          # tope de seguridad
            if not block.isValid():
                break
            parts.append(block.text())
            if block.blockNumber() >= last:
                break
            block = block.next()
        text = "\n".join(parts)
        return text[len(r["label"]):] if text.startswith(r["label"]) else None

    def _verify_reply(self, req_id, assembled, n_chunks):
        """Diagnóstico de repeticiones: compara lo enviado por el servidor, lo recibido por la UI
        y lo que se ve. Así se sabe si una duplicación viene del modelo/servidor o de la UI."""
        if self.reply is None:
            return
        norm = lambda s: (s or "").replace("\r\n", "\n").replace("\r", "\n")
        # Los bloques [[ACCION]] se quitan del texto: los espacios y saltos que dejan no cuentan.
        tidy = lambda s: re.sub(r"\n{3,}", "\n\n", s).strip()
        received = norm("".join(self.reply["received"]))
        visible = self._visible_reply_text()
        assembled = norm(assembled)
        if tidy(received) == tidy(assembled):
            received = assembled
            if visible is not None and tidy(visible) == tidy(assembled):
                visible = assembled
        repeated = cerebro.detect_repetition(assembled)
        if repeated:
            LOGGER.warning("Respuesta #%s: el modelo/servidor la envió repetida (%s)", req_id, repeated)
            self._system_line(f"Diagnóstico #{req_id}: la respuesta ya llegó repetida desde el "
                              f"modelo/servidor ({repeated}).", "#ffaa33")
        problems = []
        if received != assembled:
            problems.append(f"recibido por la UI ({len(received)}) ≠ enviado ({len(assembled)})")
        if visible is not None and visible != received:
            idx = next((i for i, (a, b) in enumerate(zip(visible, received)) if a != b),
                       min(len(visible), len(received)))
            problems.append(f"visible ({len(visible)}) ≠ recibido ({len(received)}), difiere en el carácter {idx}")
        if problems:
            LOGGER.warning("Respuesta #%s con discrepancias: %s", req_id, "; ".join(problems))
            self._system_line(f"Diagnóstico #{req_id}: el texto mostrado no coincide con el recibido "
                              "(detalles en ~/.tars/tars.log).", "#ffaa33")
        else:
            LOGGER.info("Respuesta #%s verificada: %s fragmentos, %s caracteres, enviado = recibido = visible",
                        req_id, n_chunks, len(assembled))

    def _close_reply(self, note=None, color=None):
        if self.reply is None:
            return
        if note:
            self.reply["cursor"].insertText(f"  [{note}]", self._fmt(color or self.DIM))
        self.reply = None

    # ---------- conversaciones ----------
    def _abandon_current(self):
        """Al cambiar/borrar conversación: lo que esté en vuelo ya no se muestra ni se guarda."""
        if self.request_active:
            chat_worker.cancel()
        self.stop_voice()
        self.reply = None
        self.display_req = None

    def clear_history(self):
        self._abandon_current()
        history.clear_active()
        self.render_history()
        self._system_line("Historial de esta conversación borrado.")

    def new_conversation(self):
        self._abandon_current()
        self._taint_turns = 0
        history.new()
        self.render_history()

    def open_conversation(self, cid):
        self._abandon_current()
        history.switch(cid)
        self.render_history()

    # ---------- enviar / detener ----------
    def send_command(self, text=None):
        if self.request_active:                     # el botón hace de DETENER
            chat_worker.cancel()
            self.btn_send.setText("…")
            return
        text = (text if isinstance(text, str) else self.input_box.text()).strip()
        if not text:
            return
        self.input_box.clear()
        if self.handle_local_command(text):
            return
        if not cerebro.connection_configured():
            self._write_cmd(None, text)
            self._system_line("Falta configurar la conexión: ⚙ AJUSTES → CONEXIÓN.", "#ffaa33")
            self.open_settings("CONEXIÓN")
            return
        if self.share_dialog is not None:
            self._system_line("Hay una captura esperando tu confirmación.", "#ffaa33")
            self.input_box.setText(text)
            return
        req_id = next(self.req_counter)
        self._write_cmd(req_id, text)
        mem = section("memory")
        memories = (memory_store.relevant(text, include_sensitive=not mem.get("no_sensitive", False))
                    if mem.get("enabled", True) else None)
        lights_cfg = section("lights")
        extras = {"lights": ([sc["name"] for sc in self.lights.scenes()] if lights_cfg.get("enabled") else []),
                  "screen_allowed": bool(tars_config.get("allow_screen", True)) and
                  bool(tars_config.get("send_screen", True)), "image": None,
                  "actions_note": self.actions_note()}
        self._last_prompt = text                 # por si hay que repetirla con el cerebro local
        self._action_hops = 0                    # una orden nueva reinicia la cadena de acciones
        self._taint_turns = max(0, self._taint_turns - 1)
        self.note_seen(text)
        routines = self.routine_context(text)
        if routines:
            extras["actions_note"] = (extras["actions_note"] or "") + routines
            extras["taint"] = "se apoya en lo que dijo una rutina"
        text = self.expand_recipe(text)          # «/receta»: el modelo recibe los pasos
        if self.watch_on() and self.watch_cfg().get("attach", False):
            # Visión continua activada: la pantalla actual va con el mensaje, sin preguntar.
            b64 = self.watch_capture_b64(fresh=True)
            if b64:
                extras["image"], extras["watching"] = b64, True
            self._dispatch(req_id, text, memories, extras)
            return
        if extras["screen_allowed"] and sistema.wants_screen(text):
            # La captura es asíncrona (nunca congela la interfaz) y, por defecto, se confirma
            # con vista previa; la petición sale cuando el usuario decide.
            self.start_screen_share(text, lambda kind, b64: self._after_share(req_id, text, memories, extras,
                                                                             kind, b64))
            return
        self._dispatch(req_id, text, memories, extras)

    def _after_share(self, req_id, text, memories, extras, kind, b64):
        if kind == "cancel":
            self._system_line("Cancelado: no se envió nada al modelo.", self.DIM)
            return
        if kind == "send" and b64:
            extras["image"] = b64
            self._system_line("◉ Captura enviada al modelo (no se guarda).", "#7fd6ff")
        else:
            extras["screen_declined"] = True
            self._system_line("Enviado sin imagen.", self.DIM)
        self._dispatch(req_id, text, memories, extras)

    def _dispatch(self, req_id, text, memories, extras):
        mem = section("memory")
        # Contenido que no escribió el usuario (su pantalla, la salida de un comando): si de esta
        # respuesta salen acciones delicadas, se confirman aunque el permiso sea «permitir».
        taint = extras.get("taint") or ("se generó viendo tu pantalla" if extras.get("image") else None)
        if taint:
            if not hasattr(self, "_req_taint"):
                self._req_taint = {}
            if len(self._req_taint) > 50:
                self._req_taint.clear()
            self._req_taint[req_id] = taint
        if not chat_worker.submit(req_id, text, tars_config, memories, extras):
            self._system_line("ERROR: la cola de consultas está llena.", "#ff3333")
            return
        self.stop_voice()                          # una orden nueva interrumpe la voz anterior
        self.request_active = True
        self.active_req = self.display_req = req_id
        self.btn_send.setText("DETENER")
        self.state.set("thinking", f"petición #{req_id}")
        sb = self.chat_display.verticalScrollBar()
        sb.setValue(sb.maximum())
        name = memory_store.note_mentions(text) if mem.get("suggest", True) else None
        if name:
            self._propose_memory({"text": f"Trabaja en el proyecto {name}", "category": "proyecto",
                                  "sensitive": False, "reason": "lo has mencionado varias veces"},
                                 lead=f"Has mencionado «{name}» varias veces. ¿Lo guardo como proyecto activo?")













    # ---------- estados ----------
    def _on_state_change(self, old, new):
        self.core_widget.tars_state = new
        self.wake_up()
        if new == "error":
            self.speak_timer = 2.3
        try:
            self.lights.state_effect(new, theme["primary"])
        except Exception:
            LOGGER.exception("Sincronización de luces falló")

    def _finish_request(self, req_id):
        if req_id == self.active_req:
            self.request_active = False
            self.active_req = None
            self.display_req = None
            self.btn_send.setText("ENVIAR")

    # ---------- eventos de los hilos ----------
    def _handle_event(self, kind, req_id, msg):
        if kind == "stream_start":
            if req_id == self.display_req:
                self._begin_reply(req_id)
        elif kind == "stream_retry":
            if req_id == self.display_req:
                self._system_line(f"Sin respuesta del servidor; reintento {msg[0]} en {msg[1]:.0f} s…", self.DIM)
                self.core_widget.link = ("slow", self.core_widget.link[1])
        elif kind == "stream_chunk":
            if req_id == self.display_req:
                if self.reply is None or self.reply["id"] != req_id:
                    self._begin_reply(req_id)
                self._append_reply(msg)
            if req_id == self.active_req:
                self.state.set("speaking", "texto en curso")
        elif kind == "stream_end":
            data = msg if isinstance(msg, dict) else {}
            reply_text = data.get("reply", "") or ""
            finish = data.get("finish")
            if req_id == self.display_req:
                if self.reply is None and (reply_text or finish != "cancelled"):
                    self._begin_reply(req_id)
                if self.reply is not None:
                    try:                              # el diagnóstico nunca debe bloquear el cierre
                        self._verify_reply(req_id, reply_text, data.get("chunks", 0))
                    except Exception:
                        LOGGER.exception("Diagnóstico de la respuesta #%s falló", req_id)
                note = cerebro.finish_note(finish)
                if not reply_text.strip() and data.get("actions"):
                    self._close_reply()
                elif not reply_text.strip() and finish != "cancelled":
                    self._close_reply("sin contenido")
                elif note:
                    # Se ve que está incompleta y NO pasó al historial como respuesta completa.
                    if self.reply is None:
                        self._system_line(f"[{note}]", self.DIM)
                    self._close_reply(note, "#ffaa33")
                else:
                    self._close_reply()
                # La voz recibe la respuesta completa, nunca fragmentos del streaming.
                if finish != "cancelled":
                    self.speak(reply_text, req_id)
                    self.game_echo(reply_text)
                if cerebro.is_complete_reply(reply_text, finish):
                    self._suggest_memories(data.get("prompt", ""), reply_text)
                    self.suggest_incident(data.get("prompt", ""), reply_text)
                    self.check_claim(data.get("prompt", ""), reply_text, data.get("actions"))
                if data.get("actions") and finish != "cancelled":
                    self.handle_actions(req_id, data["actions"])
            if self.core_widget.link[0] in ("slow", "down"):
                self.core_widget.link = ("ok", self.core_widget.link[1])
            self._finish_request(req_id)
            self.state.set("speaking" if self.audio.busy or self.voice_tag == req_id else "idle", "respuesta lista")
        elif kind == "error":
            if req_id == self.display_req:
                if self.reply is not None:
                    self._close_reply("RESPUESTA INCOMPLETA · no se guardó en la memoria", "#ff3333")
                self._system_line(f"ERROR #{req_id}: {msg}", "#ff3333")
                if "401" in str(msg) or "403" in str(msg):
                    kind, hint = cerebro.auth_hint(msg)
                    self._system_line(hint if kind == "account" else
                                      "La clave fue rechazada: revísala en ⚙ AJUSTES → CONEXIÓN.", "#ffaa33")
            if req_id == self.active_req:
                self.core_widget.link = ("down", 0) if "Connection" in str(msg) or "Timeout" in str(msg) \
                    else self.core_widget.link
                self._finish_request(req_id)
                self.state.set("error", "fallo de la petición")
                # Si ya se hizo algún paso del encargo, no se repite solo: podría hacer dos veces lo mismo.
                self.offer_fallback(msg, None if self._action_hops else getattr(self, "_last_prompt", None))
        elif kind == "voice_ready":
            # Solo suena el audio actual; lo viejo o silenciado se descarta.
            wanted = req_id is not None and req_id == self.voice_tag
            if wanted and (self._voice_on() or req_id == "test") and not self.closing:
                self.audio.enqueue(msg)
                if req_id == "test" and self.settings_dialog is not None:
                    self.settings_dialog.set_voice_status(True, "Audio recibido · reproduciendo")
            else:
                VoiceEngine.remove_files(msg)
        elif kind == "voice_error":
            if req_id == self.voice_tag and self.voice_error_tag != req_id:
                self.voice_error_tag = req_id          # un aviso por respuesta, sin spam
                self._system_line(f"VOZ: {msg}", "#ff3333")
                if req_id == "test" and self.settings_dialog is not None:
                    self.settings_dialog.set_voice_status(False, msg)
        elif kind == "voice_status":
            ok, text = msg
            self.voice_state = (ok, text)
            if self.settings_dialog is not None:
                self.settings_dialog.set_voice_status(ok, text)
            if not ok or text.startswith("Kokoro listo") or text.startswith("Cargando"):
                self._system_line(("● VOZ: " if ok else "✖ VOZ: ") + text, theme["accent"] if ok else "#ff3333")
            self.apply_profile_voice()
        elif kind == "link_status":
            ok, text, new_client, new_key, latency = msg
            if new_client is not None:
                estado.client = new_client                 # puede traer la clave alternativa
            if new_key:
                tars_config["api_key"] = new_key
                cerebro.save_settings(tars_config)
                if self.voice_engine is not None:
                    self.voice_engine.api_key = new_key
            with stats_lock:
                sys_stats["latency"] = latency
            if not cerebro.connection_configured():
                self.core_widget.link = ("unset", 0)
            else:
                self.core_widget.link = ("down", 0) if not ok else ("slow" if latency > 1500 else "ok", latency)
            previous = getattr(self, "_last_link", None)
            if (ok, text) != previous:                  # solo se avisa si cambia
                self._system_line(("● " if ok else "✖ ") + text, theme["accent"] if ok else "#ff3333")
            self._last_link = (ok, text)
            if self.settings_dialog is not None:
                self.settings_dialog.set_conn_status(ok, text)
        elif kind == "mic_status":
            self.mic_state = msg
            if self.settings_dialog is not None:
                self.settings_dialog.set_mic_status(*msg)
        elif kind == "mic_text":
            text = (msg or "").strip()
            if self.state.state in ("thinking", "listening") and not self.request_active:
                self.state.set("idle", "transcripción lista")
            if not text:
                self._system_line("No te he entendido. Mantén F4 mientras hablas.", self.DIM)
            elif section("mic").get("autosend", True):
                self.send_command(text)
            else:
                self.input_box.setText(text)
                self.input_box.setFocus()
        elif kind == "mic_error":
            if self.state.state in ("listening", "thinking") and not self.request_active:
                self.state.set("error", "micrófono")
            self._system_line(f"MICRÓFONO: {msg}", "#ff3333")
        elif kind == "mem_candidates":
            epoch, cands = msg if isinstance(msg, tuple) else (history.epoch, msg)
            if epoch != history.epoch or self.closing:      # cambiaste de conversación: ya no aplica
                LOGGER.info("Propuestas de memoria descartadas (conversación cambiada)")
                return
            for cand in cands or []:
                self._propose_memory(cand)
        elif kind == "mem_candidates_error":
            LOGGER.info("Propuesta de memoria no disponible: %s", msg)
        elif kind == "lights_status":
            ok, text = msg
            if self.settings_dialog is not None:
                self.settings_dialog.set_lights_status(ok, text)
            if not ok:
                self._system_line(f"LUCES: {text}", "#ffaa33")
        elif kind == "lights_found":
            if self.settings_dialog is not None:
                self.settings_dialog.show_found_lights(msg)
        else:
            handler = getattr(self, f"_ev_{kind}", None)     # eventos de los módulos del asistente
            if handler is not None:
                handler(msg)
        # "voice_done": no requiere acción; el estado se deriva del reproductor.

    # ---------- bucle principal ----------
    def update_logic(self):
        if self.closing:
            return
        now = time.perf_counter()
        dt = min(0.1, now - self.last_time)
        self.last_time = now
        ANIM["t"] += dt
        self.frame += 1

        if now - self._snap_clock >= 0.5:               # telemetría: 2 veces por segundo basta
            self._snap_clock = now
            self._apply_snapshot()
            self.rest_tick()
            self._adapt_tick = getattr(self, "_adapt_tick", 0) + 1
            if self._adapt_tick % 6 == 0:                # cada 3 s
                self.adapt_fps()

        paused = self.core_widget.paused
        self.hands_free_tick()                          # también minimizado (manos libres en partida)
        self.game_frame()
        if not paused:
            if self.mic is not None:
                self.core_widget.mic_level = self.mic.level
            self.core_widget.update_animation(dt)
            with stats_lock:
                stats = dict(sys_stats)
            self.bar_cpu.setValue(stats["cpu"])
            self.bar_ram.setValue(stats["ram"])
            current_stats = (stats["latency"], round(stats["cpu"], 1), round(stats["ram"], 1))
            if current_stats != self._last_stats:
                self.lbl_lat.setText(f"Latencia Orbital: {stats['latency']} ms")
                self.lbl_cpu.setText(f"Carga CPU: {stats['cpu']:.1f}%")
                self.lbl_ram.setText(f"Uso Memoria: {stats['ram']:.1f}%")
                self._last_stats = current_stats
            for bar in (self.bar_cpu, self.bar_ram, self.bar_honesty, self.bar_humor):
                bar.tick(dt)                               # se repinta sola solo si cambia
            self.btn_send.tick(dt)
            self.btn_mic.tick(dt)
            self.input_frame.tick(dt)
            for panel in (self.panel_stats, self.panel_config, self.panel_chat):
                panel.tick(dt)
            if self.stage.layer is not None:
                self.stage.layer.tick(dt)
            # Los paneles no se fuerzan: el núcleo los repinta a «FPS de los paneles» y su
            # dibujo está en caché (ver tars_hud.CachedChrome y Core3DWidget._request_paint).

        # Solo se baja el scroll si el usuario ya estaba abajo (no le roba la lectura).
        sb = self.chat_display.verticalScrollBar()
        follow = sb.value() >= sb.maximum() - 30
        processed = False
        try:
            for _ in range(300):                         # tope por fotograma: la interfaz nunca se queda atrás
                kind, req_id, msg = response_queue.get_nowait()
                processed = True
                try:
                    self._handle_event(kind, req_id, msg)
                except Exception:
                    LOGGER.exception("Error procesando el evento %s", kind)
        except queue.Empty:
            pass
        if processed and follow:
            sb.setValue(sb.maximum())

        self.audio.poll()
        st = self.state.state
        if st == "error":
            self.speak_timer -= dt
            if self.speak_timer <= 0:
                self.state.set("idle", "fin del aviso de error")
        elif st == "speaking" and not self.request_active and not self.audio.busy and (
                self.voice_tag is None or self.voice_engine is None or not self.voice_engine.busy):
            self.state.set("idle", "fin del audio")
        elif st == "idle" and self.audio.busy:
            self.state.set("speaking", "audio")

    def bring_to_front(self):
        """Otra copia de TARS pidió mostrarse: se restaura esta ventana."""
        if self.isMinimized() or not self.isVisible():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)    # como estaba
            self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        """Cierre limpio: guarda ajustes, corta la voz y el micrófono, cancela la síntesis en
        curso y borra todos los audios temporales (también los que aún esperaban en la cola)."""
        self.closing = True
        self.timer.stop()
        try:
            if self.game_session is not None:
                self._end_game_session()                 # guarda el informe de la partida
            if self.overlay is not None:
                self.overlay.stop()
        except Exception:
            LOGGER.exception("Cierre del modo partida")
        self.stop_operations()
        self.reminder_timer.stop()
        self.health_timer.stop()
        if self.config_save_timer.isActive():
            self.config_save_timer.stop()
        cerebro.save_settings(tars_config)
        chat_worker.shutdown(wait=1.5)              # cancela lo encolado y lo que esté en curso
        self.stop_whatsapp()                         # cierra el servidor local y el túnel
        self.stop_telegram()
        self.stop_local_brain()                      # apaga el servidor del modelo local
        if self.mic is not None:
            self.mic.close()
        self.stop_voice()
        if self.voice_engine is not None:
            self.voice_engine.shutdown(wait=1.5)
        try:
            self.lights.shutdown()                   # cierra las conexiones Bluetooth
        except Exception:
            LOGGER.exception("Cierre de luces")
        monitor.stop()
        leftovers = []
        while True:                                # audios que llegaron y nadie reprodujo
            try:
                kind, _, msg = response_queue.get_nowait()
            except queue.Empty:
                break
            if kind == "voice_ready":
                leftovers.extend(msg)
        VoiceEngine.remove_files(leftovers, retries=0)
        super().closeEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.close()
        elif key == Qt.Key.Key_F1:
            self.set_focus_mode()
        elif key == Qt.Key.Key_F2:
            self.toggle_comfort()
        elif key == Qt.Key.Key_F3 and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.toggle_perf_recording()
        elif key == Qt.Key.Key_F3:
            pf = section("performance")
            pf["overlay"] = not pf.get("overlay", False)
            self.config_save_timer.start()
            self.apply_performance()
            self._refresh_settings()
        elif key == Qt.Key.Key_F6:
            self.open_control_room()
        elif key == Qt.Key.Key_F7:
            self.open_privacy_center()
        elif key == Qt.Key.Key_F8:
            self.open_operations()
        elif key == Qt.Key.Key_Comma and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.open_settings()
        else:
            super().keyPressEvent(event)


INSTANCE_NAME = "tars-os-" + "".join(ch for ch in (os.getenv("USERNAME") or os.getenv("USER") or "u") if ch.isalnum())


def _already_running(show=True):
    """Una sola copia de TARS: si ya hay una abierta (p. ej. arrancó con Windows y vuelves a
    abrir TARS.exe), se le pide que se muestre y esta se cierra."""
    from PyQt6.QtNetwork import QLocalSocket
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_NAME)
    if sock.waitForConnected(300):
        if show:
            sock.write(b"show")
            sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return True
    return False


def _nothing_to_wake_for():
    """Windows abrió esta copia por una rutina: ¿sobra? (ya no se quiere, modo privacidad o fuera de hora)."""
    if not section("routines").get("wake"):
        try:
            inicio.remove_wake()                      # quedó una tarea suelta (p. ej. borraste tus datos)
        except OSError:
            LOGGER.exception("Quitar la tarea de las rutinas")
        return True
    return modos.cfg_of(tars_config)["active"] == "privacidad" or not rutinas.RoutineStore(DATA_DIR).worth_opening()


def _listen_for_others(window):
    from PyQt6.QtNetwork import QLocalServer
    QLocalServer.removeServer(INSTANCE_NAME)          # restos de un cierre brusco
    server = QLocalServer(window)

    def on_new():
        conn = server.nextPendingConnection()
        if conn is not None:
            conn.readyRead.connect(lambda c=conn: (c.readAll(), window.bring_to_front()))
    server.newConnection.connect(on_new)
    server.listen(INSTANCE_NAME)
    return server


def _report_crash(text):
    """Con consola se imprime; sin consola (TARS.exe / pythonw) se guarda y se muestra."""
    path = cerebro.DATA_DIR / "error.log"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    except OSError:
        path = None
    if sys.stdout is not None and sys.stdin is not None and sys.stdin.isatty():
        print("\n" + "=" * 55 + "\nERROR CRÍTICO\n" + "=" * 55 + "\n" + text + "=" * 55)
        try:
            input("\nPresiona ENTER para salir...")
        except EOFError:
            pass
        return
    try:
        from PyQt6.QtWidgets import QMessageBox
        _app = QApplication.instance() or QApplication(sys.argv)
        QMessageBox.critical(None, "TARS OS", "TARS no pudo arrancar.\n\n" + text[-1200:]
                             + (f"\n\nDetalles en: {path}" if path else ""))
    except Exception:
        pass


def main():
    """Arranca la interfaz. El lanzador oficial es tars.py (comprueba dependencias antes)."""
    import traceback
    try:
        app = QApplication(sys.argv)
        app.setApplicationName("TARS OS")
        icon = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "assets", "tars.ico")
        if os.path.exists(icon):
            from PyQt6.QtGui import QIcon
            app.setWindowIcon(QIcon(icon))
        woken = inicio.started_for_routines()
        if _already_running(show=not woken) or (woken and _nothing_to_wake_for()):
            return 0
        window = TarsWindow()      # noqa: F841 (debe seguir vivo mientras corre la app)
        window._instance_server = _listen_for_others(window)
        return app.exec()
    except Exception:
        _report_crash(traceback.format_exc())
        return 1


if __name__ == '__main__':
    sys.exit(main())
