"""Ventanas de diálogo: ajustes (9 pestañas) y confirmación para compartir pantalla.

Cada pestaña de ajustes vive en su propio módulo (tars_ajustes_<pestaña>.py) como mezcla de
SettingsDialog; aquí quedan el diálogo, sus utilidades comunes y la sincronización (refresh).
"""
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
from tars_ajustes_comun import PRIVACY_SUMMARY, link_label  # noqa: F401  (otros módulos los importan de aquí)
from tars_ajustes_apariencia import AparienciaMixin
from tars_ajustes_asistente import AsistenteTabMixin
from tars_ajustes_conexion import ConexionMixin
from tars_ajustes_voz import VozTabMixin
from tars_ajustes_datos import DatosMixin
from tars_ajustes_luces import LucesMixin
from tars_ajustes_rendimiento import RendimientoMixin


class ScreenShareDialog(QDialog):
    """Confirmación antes de enviar la pantalla: vista previa exacta de lo que verá el modelo
    y elección de pantalla o ventana. Nada sale del equipo hasta pulsar ENVIAR CAPTURA."""

    def __init__(self, win, sources, on_done):
        super().__init__(win)
        self.win, self.sources, self.on_done = win, sources, on_done
        self.pix = None
        self.done_ = False
        self.setObjectName("tarsSettings")            # mismo estilo que los ajustes
        self.setWindowTitle("Compartir pantalla con TARS")
        self.setModal(True)
        self.resize(720, 560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)
        info = QLabel("Esto es exactamente lo que verá el modelo. La imagen no se guarda en ningún sitio.")
        info.setObjectName("note")
        info.setWordWrap(True)
        lay.addWidget(info)
        self.combo = QComboBox()
        for src in sources:
            self.combo.addItem(src["label"])
        self.combo.currentIndexChanged.connect(lambda _: self.recapture())
        lay.addWidget(self.combo)
        self.preview = QLabel("Capturando…")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(640, 360)
        self.preview.setStyleSheet("background: rgba(255,255,255,8); border: 1px solid rgba(255,255,255,30);")
        lay.addWidget(self.preview, 1)
        row = QHBoxLayout()
        again = QPushButton("VOLVER A CAPTURAR")
        again.clicked.connect(self.recapture)
        self.send_btn = QPushButton("ENVIAR CAPTURA")
        self.send_btn.setEnabled(False)
        self.send_btn.clicked.connect(lambda: self._finish("send", self.win.encode_capture(self.pix)))
        text_only = QPushButton("ENVIAR SIN IMAGEN")
        text_only.clicked.connect(lambda: self._finish("text", None))
        cancel = QPushButton("CANCELAR")
        cancel.clicked.connect(lambda: self._finish("cancel", None))
        for b in (again, text_only, cancel):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.send_btn)
        lay.addLayout(row)
        self.finished.connect(lambda _: self._finish("cancel", None))     # cerrar con la X = cancelar

    def current(self):
        i = self.combo.currentIndex()
        return self.sources[i] if 0 <= i < len(self.sources) else self.sources[0]

    def recapture(self):
        self.send_btn.setEnabled(False)
        self.preview.setText("Capturando…")
        self.win.grab_async(self.current(), self._show, hide=(self,))

    def _show(self, pix):
        if self.done_:
            return
        self.pix = pix
        if pix is None:
            self.preview.setText("No pude capturar esta fuente. Prueba otra.")
            return
        self.preview.setPixmap(pix.scaled(self.preview.width(), self.preview.height(),
                                          Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation))
        self.send_btn.setEnabled(True)

    def _finish(self, kind, b64):
        if self.done_:
            return
        self.done_ = True
        if kind == "send" and not b64:
            kind = "text"
        self.on_done(kind, b64)
        self.pix = None                                 # no conservar la imagen
        self.accept()


class SettingsDialog(AparienciaMixin, AsistenteTabMixin, ConexionMixin, VozTabMixin, DatosMixin, LucesMixin, RendimientoMixin, QDialog):
    """Panel de ajustes en vivo (no bloquea la ventana principal). Cada cambio se aplica al
    instante y se guarda en ~/.tars/config.json."""
    TAB_NAMES = ("APARIENCIA", "ASISTENTE", "CONEXIÓN", "VOZ", "MEMORIA", "CONVERSACIONES", "BIENESTAR", "LUCES",
                 "RENDIMIENTO")

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setObjectName("tarsSettings")
        self.setWindowTitle(f"TARS {VERSION} · Ajustes")
        self.setModal(False)
        self.resize(720, 760)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)
        self.vis_widgets = {}              # opciones visuales: nombre → (control, etiqueta)
        self._filling = False
        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(True)
        for name, build in zip(self.TAB_NAMES, (self._appearance_tab, self._assistant_tab, self._connection_tab,
                                                self._voice_tab,
                                                self._memory_tab, self._conversations_tab, self._wellbeing_tab,
                                                self._lights_tab, self._performance_tab)):
            self.tabs.addTab(self._scroll(build()), name)
        lay.addWidget(self.tabs)
        close = QPushButton("CERRAR")
        close.clicked.connect(self.close)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        self.refresh()

    # ---------- utilidades ----------
    @staticmethod
    def _scroll(page):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.Shape.NoFrame)
        area.setWidget(page)
        return area

    @staticmethod
    def _form():
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(16, 16, 16, 16)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return page, form

    @staticmethod
    def _sub_form():
        box = QWidget()
        f = QFormLayout(box)
        f.setContentsMargins(0, 0, 0, 0)
        f.setHorizontalSpacing(14)
        f.setVerticalSpacing(10)
        f.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return box, f

    @staticmethod
    def _note(text):
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setObjectName("note")
        return lbl

    @staticmethod
    def _title(text):
        lbl = QLabel(text)
        lbl.setObjectName("section")
        return lbl

    @staticmethod
    def _row(*widgets, stretch_first=True):
        row = QHBoxLayout()
        row.setSpacing(8)
        for i, w in enumerate(widgets):
            row.addWidget(w, 1 if (i == 0 and stretch_first) else 0)
        return row

    @staticmethod
    def _button(text, slot):
        b = QPushButton(text)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(slot)
        return b

    def show_tab(self, name):
        if name in self.TAB_NAMES:
            self.tabs.setCurrentIndex(self.TAB_NAMES.index(name))

    def _save(self):
        self.win.config_save_timer.start()

    # ---------- sincronizar controles con el estado actual (sin disparar cambios) ----------
    def refresh(self):
        self._filling = True
        blocked = [self.theme_box, self.font_ui, self.font_mono, self.scale, self.core_box, self.spin, self.comfort,
                   self.tts_format, self.tts_engine, self.kokoro_voice, self.kokoro_lang, self.kokoro_speed,
                   self.profile_voice_chk, self.prof_pick, self.mic_enabled, self.mic_model, self.mic_lang,
                   self.mic_autosend, self.mem_enabled, self.mem_suggest, self.mem_sensitive, self.wb_enabled,
                   self.wb_bed, self.wb_bed_time, self.wb_quiet, self.wb_q_from, self.wb_q_to, self.wb_voice,
                   self.li_enabled, self.li_sync, self.li_base, self.pf_fps, self.pf_mode, self.pf_game_fps,
                   self.pf_full, self.pf_procs, self.pf_alerts, self.pf_speak, self.pf_overlay,
                   self.pf_adaptive, self.pf_rest, self.pf_bg_fps, self.pf_gpu, self.pf_dgpu]
        blocked += [w for pair in self.wb_rows.values() for w in pair]
        for wdg in blocked:
            wdg.blockSignals(True)
        try:
            # apariencia
            self.theme_box.setCurrentIndex(max(0, self.theme_box.findData(THEME_STATE["key"])))
            for key, btn in self.color_btns.items():
                c = theme[key] if isinstance(theme[key], QColor) else QColor(theme[key])
                ink = "#000000" if c.lightnessF() > 0.55 else "#ffffff"
                btn.setText(c.name().upper())
                btn.setStyleSheet(f"background-color: {c.name()}; color: {ink}; border: 2px solid #3a3a44;"
                                  "border-radius: 6px; padding: 6px 10px; font-weight: bold;")
            self.font_ui.setCurrentFont(QFont(theme["font_sys"]))
            self.font_mono.setCurrentFont(QFont(theme["font_mono"]))
            self.scale.setValue(int(round(font_scale() * 100)))
            self.scale_lbl.setText(f"{self.scale.value()} %")
            self.core_box.setCurrentIndex(max(0, self.core_box.findData(core_style())))
            self.spin.setValue(int(round(spin_factor() * 100)))
            self.spin_lbl.setText(f"{self.spin.value()} %")
            self.comfort.setChecked(comfort_on())
            self._vis_refresh()
            self._as_refresh()
            # conexión
            self.url.setText(cerebro.API_BASE_URL)
            self.model.setText(cerebro.MODEL_NAME)
            self.refresh_key_state()          # nunca se rellena con la clave real
            # voz
            vs = voice_settings_from_env(tars_config)
            self.tts_model.setText(vs["model"])
            self.tts_voice.setText(vs["voice"])
            self.tts_format.setCurrentIndex(max(0, self.tts_format.findData(vs["response_format"])))
            self.tts_engine.setCurrentIndex(max(0, self.tts_engine.findData(vs["engine"])))
            idx = self.kokoro_voice.findData(vs["kokoro_voice"])
            if idx < 0:
                self.kokoro_voice.addItem(vs["kokoro_voice"], vs["kokoro_voice"])
                idx = self.kokoro_voice.count() - 1
            self.kokoro_voice.setCurrentIndex(idx)
            self.kokoro_lang.setCurrentIndex(max(0, self.kokoro_lang.findData(vs["kokoro_lang"])))
            self.kokoro_speed.setValue(int(round(vs["kokoro_speed"] * 100)))
            self.kokoro_speed_lbl.setText(f"{self.kokoro_speed.value()} %")
            idx = self.edge_voice.findData(vs["edge_voice"])
            if idx < 0:
                self.edge_voice.addItem(vs["edge_voice"], vs["edge_voice"])
                idx = self.edge_voice.count() - 1
            self.edge_voice.setCurrentIndex(idx)
            self.edge_speed.setValue(int(round(vs["edge_speed"] * 100)))
            self.edge_speed_lbl.setText(f"{self.edge_speed.value()} %")
            self.edge_pitch.setValue(int(round(vs["edge_pitch"])))
            self.edge_pitch_lbl.setText(f"{self.edge_pitch.value():+d} Hz")
            self._eleven_fill()
            self._engine_changed()
            if self.win.voice_engine is None:
                self.set_voice_status(False, self.win.voice_status or "Voz sin configurar.")
            elif self.win.voice_state:
                self.set_voice_status(*self.win.voice_state)
            else:
                self.set_voice_status(True, "Lista · " + self.win.voice_engine.describe())
            # perfiles
            self.profile_voice_chk.setChecked(bool(tars_config.get("profile_voice", True)))
            current = self.prof_pick.currentData() or tars_config.get("profile")
            self.prof_pick.clear()
            for name in cerebro.all_profiles(tars_config):
                self.prof_pick.addItem(name, name)
            self.prof_pick.setCurrentIndex(max(0, self.prof_pick.findData(current)))
            self._profile_selected()
            # micrófono
            mic = section("mic")
            self.mic_enabled.setChecked(bool(mic.get("enabled", True)))
            self.mic_model.setCurrentIndex(max(0, self.mic_model.findData(mic.get("model", "small"))))
            self.mic_lang.setCurrentIndex(max(0, self.mic_lang.findData(mic.get("language", "es"))))
            self.mic_autosend.setChecked(bool(mic.get("autosend", True)))
            problem = mic_problem()
            if problem:
                self.set_mic_status(False, problem)
            elif self.win.mic_state:
                self.set_mic_status(*self.win.mic_state)
            # memoria
            mem = section("memory")
            self.mem_enabled.setChecked(bool(mem.get("enabled", True)))
            self.mem_suggest.setChecked(bool(mem.get("suggest", True)))
            self.mem_sensitive.setChecked(bool(mem.get("no_sensitive", False)))
            self._mem_fill()
            # conversaciones
            self._conv_fill()
            # bienestar
            wb = section("wellbeing")
            self.wb_enabled.setChecked(bool(wb.get("enabled", True)))
            for kind, (chk, spin) in self.wb_rows.items():
                cfg = wb.get(kind, {})
                chk.setChecked(bool(cfg.get("enabled", sistema.REMINDER_TYPES[kind].get("default", False))))
                spin.setValue(int(cfg.get("minutes", sistema.REMINDER_TYPES[kind]["minutes"])))
            bed = wb.get("dormir", {})
            self.wb_bed.setChecked(bool(bed.get("enabled", False)))
            self.wb_bed_time.setTime(QTime.fromString(bed.get("time", "23:30"), "HH:mm"))
            q = wb.get("quiet", {})
            self.wb_quiet.setChecked(bool(q.get("enabled", False)))
            self.wb_q_from.setTime(QTime.fromString(q.get("from", "22:00"), "HH:mm"))
            self.wb_q_to.setTime(QTime.fromString(q.get("to", "08:00"), "HH:mm"))
            self.wb_voice.setChecked(bool(wb.get("voice", False)))
            # luces
            lc = self._li_cfg()
            self.li_enabled.setChecked(bool(lc.get("enabled", False)))
            self.li_sync.setChecked(bool(lc.get("sync_states", False)))
            self._li_fill()
            # rendimiento
            pf = section("performance")
            self.pf_fps.setCurrentIndex(max(0, self.pf_fps.findData(int(pf.get("fps", 60)))))
            self.pf_mode.setCurrentIndex(max(0, self.pf_mode.findData(pf.get("game_mode", "auto"))))
            self.pf_game_fps.setValue(int(pf.get("game_fps", 12)))
            self.pf_gpu.setChecked(bool(pf.get("gpu", True)))
            dg = pf.get("dgpu")
            self.pf_dgpu.setChecked(bool(sistema.gpu_preference()) if dg is None else bool(dg))
            self._pf_gpu_refresh()
            self.pf_adaptive.setChecked(bool(pf.get("adaptive", True)))
            self.pf_rest.setChecked(bool(pf.get("rest", True)))
            self.pf_bg_fps.setValue(int(pf.get("bg_fps", 24)))
            self.pf_full.setChecked(bool(pf.get("detect_fullscreen", True)))
            self.pf_procs.setPlainText("\n".join(pf.get("game_processes") or sistema.DEFAULT_GAME_PROCESSES))
            self.pf_pm.setText(pf.get("presentmon_path", ""))
            self.pf_alerts.setChecked(bool(pf.get("alerts", True)))
            self.pf_speak.setChecked(bool(pf.get("speak_alerts", False)))
            self.pf_overlay.setChecked(bool(pf.get("overlay", False)))
        finally:
            for wdg in blocked:
                wdg.blockSignals(False)
            self._filling = False
