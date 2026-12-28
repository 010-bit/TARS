"""⚙ AJUSTES · pestaña RENDIMIENTO: FPS, modo juego, GPU y diagnóstico.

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


class RendimientoMixin:
    # ---------- RENDIMIENTO ----------
    def _performance_tab(self):
        page, form = self._form()
        form.addRow(self._title("FLUIDEZ"))
        presets = QHBoxLayout()
        for key, (label, *_v) in QUALITY_PRESETS.items():
            presets.addWidget(self._button(label.upper(), lambda _=False, k=key: self._pf_preset(k)))
        form.addRow("Calidad", presets)
        self.pf_fps = QComboBox()
        for v in (60, 45, 30, 20):
            self.pf_fps.addItem(f"{v} FPS", v)
        self.pf_fps.currentIndexChanged.connect(self._pf_changed)
        form.addRow("FPS del núcleo", self.pf_fps)
        for name in VISUAL_PERF:
            self._vis_row(form, name)
        self.pf_gpu = QCheckBox("Dibujar el núcleo y los fondos con la GPU (OpenGL) — mucho más fluido")
        self.pf_gpu.toggled.connect(self._pf_gpu_changed)
        form.addRow("", self.pf_gpu)
        self.pf_dgpu = QCheckBox("Usar la tarjeta gráfica dedicada (NVIDIA/AMD) si el equipo tiene dos")
        self.pf_dgpu.toggled.connect(self._pf_gpu_changed)
        form.addRow("", self.pf_dgpu)
        self.pf_gpu_note = self._note("")
        form.addRow("", self.pf_gpu_note)
        self.pf_adaptive = QCheckBox("Ajustar los FPS solo si el equipo no llega (recomendado)")
        self.pf_adaptive.toggled.connect(self._pf_changed)
        form.addRow("", self.pf_adaptive)
        self.pf_rest = QCheckBox("Ahorrar CPU en reposo: 30 FPS si no lo tocas, 12 si no usas el PC (recomendado)")
        self.pf_rest.toggled.connect(self._pf_changed)
        form.addRow("", self.pf_rest)
        self.pf_bg_fps = QSpinBox()
        self.pf_bg_fps.setRange(5, 60)
        self.pf_bg_fps.setSuffix(" FPS")
        self.pf_bg_fps.valueChanged.connect(self._pf_changed)
        form.addRow("Cuando TARS no está activo", self.pf_bg_fps)
        form.addRow("", self._note("Mientras usas otra ventana TARS sigue animado, pero más despacio, para no "
                                   "gastar CPU. Los efectos no se quitan: solo cambia cada cuánto se redibujan."))
        form.addRow(self._title("JUEGOS"))
        self.pf_mode = QComboBox()
        for key, label in (("auto", "Automático (detecta juegos y pantalla completa)"), ("on", "Siempre activo"),
                           ("off", "Desactivado")):
            self.pf_mode.addItem(label, key)
        self.pf_mode.currentIndexChanged.connect(self._pf_changed)
        form.addRow("Modo juego", self.pf_mode)
        self.pf_game_fps = QSpinBox()
        self.pf_game_fps.setRange(5, 30)
        self.pf_game_fps.setSuffix(" FPS")
        self.pf_game_fps.valueChanged.connect(self._pf_changed)
        form.addRow("TARS durante el juego", self.pf_game_fps)
        self.pf_full = QCheckBox("Contar cualquier app a pantalla completa como juego")
        self.pf_full.toggled.connect(self._pf_changed)
        form.addRow("", self.pf_full)
        self.pf_procs = QPlainTextEdit()
        self.pf_procs.setPlaceholderText("un proceso por línea, admite comodines: juego*.exe")
        self.pf_procs.setMinimumHeight(110)
        self.pf_procs.textChanged.connect(self._pf_changed)
        form.addRow("Procesos de juegos", self.pf_procs)
        self.pf_pm = QLineEdit()
        self.pf_pm.setPlaceholderText("ruta a PresentMon.exe (opcional, para FPS de juegos)")
        self.pf_pm.editingFinished.connect(self._pf_changed)
        form.addRow("PresentMon", self._row(self.pf_pm, self._button("…", self._pf_browse)))
        self.pf_alerts = QCheckBox("Avisarme cuando un juego tenga caídas de FPS")
        self.pf_speak = QCheckBox("Decir los avisos en voz alta")
        self.pf_overlay = QCheckBox("Mostrar panel de rendimiento (F3)")
        for chk in (self.pf_alerts, self.pf_speak, self.pf_overlay):
            chk.toggled.connect(self._pf_changed)
            form.addRow("", chk)
        form.addRow("", self._note("Modo juego: TARS baja su animación, pausa el fondo animado y dibuja la mitad "
                                   "de partículas; el chat y la voz siguen funcionando. Minimizado no consume en "
                                   "pintado. PresentMon (gratis, de Intel) mide FPS sin tocar el juego; necesita "
                                   "permisos de administrador. GPU NVIDIA: python -m pip install nvidia-ml-py. "
                                   "TARS nunca inyecta nada en los juegos."))
        form.addRow(self._title("DIAGNÓSTICO"))
        form.addRow("", self._button("MEDIR RENDIMIENTO (Ctrl+F3)", lambda: self.win.toggle_perf_recording()))
        form.addRow("", self._button("EXPORTAR DIAGNÓSTICO", self._export_diagnostic))
        form.addRow("", self._note("El diagnóstico sirve para reportar fallos: versiones de Windows, Python y "
                                   "paquetes, CPU/GPU, qué funciones usas y los últimos errores. NO incluye la "
                                   "clave, la dirección del servidor ni el modelo, conversaciones, memorias, "
                                   "capturas ni direcciones de tus luces."))
        return page

    def _export_diagnostic(self):
        screens = QApplication.screens() or []
        extra = [f"Pantallas: {len(screens)} · " + ", ".join(
            f"{sc.geometry().width()}×{sc.geometry().height()} @{sc.devicePixelRatio():g}x" for sc in screens),
            f"Tema: {tars_config.get('theme')} · FPS objetivo {self.win.target_fps}"]
        path, _text = sistema.export_diagnostic(tars_config, extra)
        if path:
            QMessageBox.information(self, "Diagnóstico", f"Guardado en:\n{path}\n\nRevísalo antes de compartirlo.")
        else:
            QMessageBox.warning(self, "Diagnóstico", "No se pudo guardar el archivo.")

    def _pf_preset(self, key):
        _label, fps, scene, panels = QUALITY_PRESETS[key]
        section("performance")["fps"] = fps
        set_vis("scene_fps", scene)
        set_vis("panel_fps", panels)
        self._save()
        self.win.apply_performance()
        self.refresh()

    def _pf_browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "PresentMon", "", "Programas (*.exe)")
        if path:
            self.pf_pm.setText(path)
            self._pf_changed()

    def _pf_changed(self, *_):
        if getattr(self, "_filling", False):
            return
        pf = section("performance")
        pf["fps"] = self.pf_fps.currentData()
        pf["adaptive"] = self.pf_adaptive.isChecked()
        pf["rest"] = self.pf_rest.isChecked()
        pf["bg_fps"] = self.pf_bg_fps.value()
        pf["game_mode"] = self.pf_mode.currentData()
        pf["game_fps"] = self.pf_game_fps.value()
        pf["detect_fullscreen"] = self.pf_full.isChecked()
        pf["game_processes"] = [l.strip() for l in self.pf_procs.toPlainText().splitlines() if l.strip()]
        pf["presentmon_path"] = self.pf_pm.text().strip()
        pf["alerts"] = self.pf_alerts.isChecked()
        pf["speak_alerts"] = self.pf_speak.isChecked()
        pf["overlay"] = self.pf_overlay.isChecked()
        self._save()
        self.win.apply_performance()

    def _pf_gpu_changed(self, *_):
        if getattr(self, "_filling", False):
            return
        pf = section("performance")
        pf["gpu"] = self.pf_gpu.isChecked()
        pf["dgpu"] = self.pf_dgpu.isChecked()
        sistema.set_gpu_preference(pf["dgpu"])
        self._save()
        self._pf_gpu_refresh()
        self.pf_gpu_note.setText(self.pf_gpu_note.text() + " Los cambios se aplican al volver a abrir TARS.")

    def _pf_gpu_refresh(self):
        core = self.win.core_widget
        now = (f"Ahora: GPU · {core.gl_info}" if getattr(core, "gl", False) and getattr(core, "gl_info", "")
               else "Ahora: GPU (OpenGL)" if getattr(core, "gl", False) else "Ahora: dibujo por software")
        extra = ("" if getattr(sys, "frozen", False) else
                 " Con Python, la gráfica dedicada se pide para python.exe (también la usarán otros "
                 "programas de Python).")
        self.pf_gpu_note.setText(now + "." + extra)
