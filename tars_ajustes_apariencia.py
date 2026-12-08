"""⚙ AJUSTES · pestaña APARIENCIA: tema, colores, fuentes, núcleo y opciones visuales.

Mezcla de SettingsDialog (tars_ajustes.py): usa self.* del diálogo y sus utilidades (_form, _note…).
Separada del archivo principal en la 1.9.0 sin cambiar el aspecto ni el comportamiento."""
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
from tars_ajustes_comun import PRIVACY_SUMMARY, link_label  # noqa: F401


class AparienciaMixin:
    # ---------- APARIENCIA ----------
    def _appearance_tab(self):
        page, form = self._form()
        self.theme_box = QComboBox()
        for key, t in THEMES.items():
            self.theme_box.addItem(t["name"], key)
        self.theme_box.currentIndexChanged.connect(lambda i: self.win.theme_combo.setCurrentIndex(i))
        form.addRow("Tema", self.theme_box)
        self.color_btns = {}
        for key, label in COLOR_KEYS:
            btn = QPushButton()
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key, l=label: self._pick_color(k, l))
            self.color_btns[key] = btn
            form.addRow(label, btn)
        form.addRow("", self._button("RESTABLECER COLORES Y FUENTES DEL TEMA", self.win.reset_theme_overrides))
        self.font_ui = QFontComboBox()
        self.font_ui.currentFontChanged.connect(lambda f: self.win.set_theme_override("font_ui", f.family()))
        form.addRow("Fuente de la interfaz", self.font_ui)
        self.font_mono = QFontComboBox()
        self.font_mono.setFontFilters(QFontComboBox.FontFilter.MonospacedFonts)
        self.font_mono.currentFontChanged.connect(lambda f: self.win.set_theme_override("font_mono", f.family()))
        form.addRow("Fuente del chat y lecturas", self.font_mono)
        self.scale = QSlider(Qt.Orientation.Horizontal)
        self.scale.setRange(80, 130)
        self.scale.setSingleStep(5)
        self.scale.setPageStep(5)
        self.scale_lbl = QLabel()
        self.scale.valueChanged.connect(self._scale_changed)
        form.addRow("Tamaño del texto", self._row(self.scale, self.scale_lbl))
        self.core_box = QComboBox()
        for key, label in CORE_STYLES.items():
            self.core_box.addItem(label, key)
        self.core_box.currentIndexChanged.connect(lambda i: self.win.set_core_style(self.core_box.itemData(i)))
        form.addRow("Estilo del núcleo", self.core_box)
        self.spin = QSlider(Qt.Orientation.Horizontal)
        self.spin.setRange(0, 300)
        self.spin.setSingleStep(10)
        self.spin_lbl = QLabel()
        self.spin.valueChanged.connect(self._spin_changed)
        form.addRow("Giro automático", self._row(self.spin, self.spin_lbl))
        form.addRow("", self._button("REINICIAR ORIENTACIÓN DEL NÚCLEO", self.win.core_widget.reset_orientation))
        self.comfort = QCheckBox("Vista cómoda (chat más grande y legible)")
        self.comfort.toggled.connect(self.win.set_comfort)
        form.addRow("", self.comfort)
        form.addRow("", self._note("Núcleo: arrástralo con el ratón para girarlo (tiene inercia), usa la rueda "
                                   "para acercar y haz doble clic para restablecerlo. Atajos: F1 modo foco, F2 vista, "
                                   "F3 rendimiento, F4 (mantener) hablar, Ctrl+, ajustes, Esc salir. Clic en el "
                                   "título de un panel para plegarlo."))
        form.addRow(self._title("EFECTOS Y NÚCLEO"))
        for name in VISUAL_LOOK:
            self._vis_row(form, name)
        form.addRow("", self._button("RESTABLECER EFECTOS", self._vis_reset))
        return page

    # ---------- opciones visuales genéricas ----------
    def _vis_row(self, form, name):
        label, kind, default, lo, hi, suffix = VISUAL_OPTIONS[name]
        if kind is bool:
            w = QCheckBox(label)
            w.toggled.connect(lambda on, n=name: self.win.set_visual(n, on))
            form.addRow("", w)
            self.vis_widgets[name] = (w, None)
            return
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(lo, hi)
        lbl = QLabel("")
        lbl.setMinimumWidth(64)

        def changed(v, n=name, l=lbl, sfx=suffix):
            l.setText(f"{v}{sfx}")
            if not getattr(self, "_filling", False):
                self.win.set_visual(n, v)
        sl.valueChanged.connect(changed)
        form.addRow(label, self._row(sl, lbl))
        self.vis_widgets[name] = (sl, lbl)

    def _vis_refresh(self):
        for name, (w, lbl) in self.vis_widgets.items():
            w.blockSignals(True)
            if lbl is None:
                w.setChecked(bool(vis(name)))
            else:
                w.setValue(int(vis(name)))
                lbl.setText(f"{vis(name)}{VISUAL_OPTIONS[name][5]}")
            w.blockSignals(False)

    def _vis_reset(self):
        appearance().pop("visual", None)
        self.win.set_visual(None, None)
        self._vis_refresh()

    def _pick_color(self, key, label):
        current = theme[key] if isinstance(theme[key], QColor) else QColor(theme[key])
        c = QColorDialog.getColor(current, self, label)
        if c.isValid():
            self.win.set_theme_override(key, c.name())

    def _scale_changed(self, v):
        v = int(round(v / 5) * 5)
        self.scale_lbl.setText(f"{v} %")
        self.win.set_font_scale(v / 100.0)

    def _spin_changed(self, v):
        self.spin_lbl.setText(f"{v} %")
        self.win.set_spin(v / 100.0)
