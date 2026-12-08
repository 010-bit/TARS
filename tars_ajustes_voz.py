"""⚙ AJUSTES · pestaña VOZ: motor, voces, perfiles y micrófono.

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


class VozTabMixin:
    # ---------- VOZ (motor, perfiles, micrófono) ----------
    def _voice_tab(self):
        page, form = self._form()
        form.addRow(self._title("MOTOR DE VOZ"))
        self.tts_engine = QComboBox()
        for key, label in ENGINES.items():
            self.tts_engine.addItem(label, key)
        self.tts_engine.currentIndexChanged.connect(self._engine_changed)
        form.addRow("Motor", self.tts_engine)
        self.edge_box, gf = self._sub_form()
        self.edge_voice = QComboBox()
        for key, label in EDGE_VOICES.items():
            self.edge_voice.addItem(label, key)
        gf.addRow("Voz", self.edge_voice)
        self.edge_speed = QSlider(Qt.Orientation.Horizontal)
        self.edge_speed.setRange(50, 200)
        self.edge_speed.setSingleStep(5)
        self.edge_speed_lbl = QLabel()
        self.edge_speed.valueChanged.connect(lambda v: self.edge_speed_lbl.setText(f"{v} %"))
        gf.addRow("Velocidad", self._row(self.edge_speed, self.edge_speed_lbl))
        self.edge_pitch = QSlider(Qt.Orientation.Horizontal)
        self.edge_pitch.setRange(-30, 30)
        self.edge_pitch.setToolTip("Negativo = más grave; positivo = más aguda")
        self.edge_pitch_lbl = QLabel()
        self.edge_pitch.valueChanged.connect(lambda v: self.edge_pitch_lbl.setText(f"{v:+d} Hz"))
        gf.addRow("Tono", self._row(self.edge_pitch, self.edge_pitch_lbl))
        gf.addRow("", self._note("Gratis y sin clave: usa las voces de «Leer en voz alta» de Microsoft Edge (no "
                                 "hace falta tener Edge abierto). Casi no gasta RAM, pero necesita internet: sin "
                                 "conexión, TARS solo escribe."))
        form.addRow(self.edge_box)
        self.eleven_box, ef = self._sub_form()
        self.eleven_key = QLineEdit()
        self.eleven_key.setEchoMode(QLineEdit.EchoMode.Password)
        ef.addRow("Clave API", self.eleven_key)
        self.eleven_voice = QComboBox()
        self.eleven_voice.setMinimumContentsLength(28)
        self.eleven_voices_btn = self._button("CARGAR MIS VOCES", self._eleven_load_voices)
        ef.addRow("Voz", self._row(self.eleven_voice, self.eleven_voices_btn))
        self.eleven_model = QComboBox()
        for key, label in ELEVEN_MODELS.items():
            self.eleven_model.addItem(label, key)
        ef.addRow("Modelo", self.eleven_model)
        self.eleven_sliders = {}
        for key, label, lo, hi, tip in (
                ("eleven_stability", "Estabilidad", 0, 100, "Baja = más expresiva y variable; alta = más uniforme"),
                ("eleven_similarity", "Parecido a la voz", 0, 100, "Cuánto se ciñe a la voz original"),
                ("eleven_style", "Estilo", 0, 100, "Exagera la interpretación (gasta algo más de tiempo)"),
                ("eleven_speed", "Velocidad", 70, 120, "De 70 % a 120 %")):
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(lo, hi)
            sl.setToolTip(tip)
            lbl = QLabel()
            sl.valueChanged.connect(lambda v, l=lbl: l.setText(f"{v} %"))
            self.eleven_sliders[key] = sl
            ef.addRow(label, self._row(sl, lbl))
        self.eleven_note = self._note("")
        ef.addRow("", self.eleven_note)
        ef.addRow("", self._note("Crea la clave en elevenlabs.io → My Account → API Keys (con permiso de «Text to "
                                 "Speech» y de lectura de voces). Se guarda protegida, igual que la del servidor. "
                                 "Para un acento de España o Latinoamérica añade voces desde la Voice Library de "
                                 "elevenlabs.io (filtra por Spanish) y pulsa CARGAR MIS VOCES. Cada respuesta "
                                 "hablada gasta créditos de tu plan; si fallan, TARS usa Kokoro si está instalado."))
        form.addRow(self.eleven_box)
        self.kokoro_box, kf = self._sub_form()
        self.kokoro_voice = QComboBox()
        for key, label in KOKORO_VOICES.items():
            self.kokoro_voice.addItem(label, key)
        self.kokoro_lang = QComboBox()
        for key, label in KOKORO_LANGS.items():
            self.kokoro_lang.addItem(label, key)
        self.kokoro_speed = QSlider(Qt.Orientation.Horizontal)
        self.kokoro_speed.setRange(50, 200)
        self.kokoro_speed.setSingleStep(5)
        self.kokoro_speed_lbl = QLabel()
        self.kokoro_speed.valueChanged.connect(lambda v: self.kokoro_speed_lbl.setText(f"{v} %"))
        kf.addRow("Voz por defecto", self.kokoro_voice)
        kf.addRow("Pronunciación", self.kokoro_lang)
        kf.addRow("Velocidad", self._row(self.kokoro_speed, self.kokoro_speed_lbl))
        kf.addRow("", self._note("Kokoro corre en tu PC (tras una descarga única de ~330 MB). Con "
                                 "pronunciación Español, cualquier voz lee en español. "
                                 "Instalación: python -m pip install -r requirements-voz.txt"))
        form.addRow(self.kokoro_box)
        self.omni_box, of = self._sub_form()
        self.tts_model = QLineEdit()
        self.tts_model.setPlaceholderText("modelo TTS de tu servidor")
        self.tts_voice = QLineEdit()
        self.tts_voice.setPlaceholderText("voz del proveedor")
        self.tts_format = QComboBox()
        for f in ("wav", "mp3", "opus", "aac", "flac"):
            self.tts_format.addItem(f.upper() + ("  (recomendado)" if f == "wav" else ""), f)
        of.addRow("Modelo TTS", self.tts_model)
        of.addRow("Voz", self.tts_voice)
        of.addRow("Formato", self.tts_format)
        form.addRow(self.omni_box)
        form.addRow("", self._button("GUARDAR Y PROBAR VOZ", self._save_voice))
        self.voice_status = self._note("")
        form.addRow("Estado", self.voice_status)

        form.addRow(self._title("PERFILES (PERSONALIDAD + VOZ)"))
        self.profile_voice_chk = QCheckBox("Cada perfil habla con su propia voz y velocidad")
        self.profile_voice_chk.toggled.connect(self._profile_voice_toggled)
        form.addRow("", self.profile_voice_chk)
        self.prof_pick = QComboBox()
        self.prof_pick.currentIndexChanged.connect(self._profile_selected)
        form.addRow("Perfil", self.prof_pick)
        self.prof_style = QLineEdit()
        self.prof_style.setPlaceholderText("cómo habla: tono, longitud, actitud…")
        form.addRow("Personalidad", self.prof_style)
        self.prof_voice = QComboBox()
        for key, label in KOKORO_VOICES.items():
            self.prof_voice.addItem(label, key)
        form.addRow("Voz del perfil", self.prof_voice)
        self.prof_speed = QSlider(Qt.Orientation.Horizontal)
        self.prof_speed.setRange(50, 200)
        self.prof_speed_lbl = QLabel()
        self.prof_speed.valueChanged.connect(lambda v: self.prof_speed_lbl.setText(f"{v} %"))
        form.addRow("Velocidad", self._row(self.prof_speed, self.prof_speed_lbl))
        btns = QHBoxLayout()
        for text, slot in (("GUARDAR PERFIL", self._profile_save), ("NUEVO PERFIL", self._profile_new),
                           ("BORRAR PERFIL", self._profile_delete)):
            btns.addWidget(self._button(text, slot))
        form.addRow("", btns)
        form.addRow("", self._note("Los integrados (TARS, Control, Neural) se pueden editar pero no borrar. "
                                   "Las reglas de honestidad valen para todos los perfiles."))

        form.addRow(self._title("MICRÓFONO (PULSAR PARA HABLAR)"))
        self.mic_enabled = QCheckBox("Activar micrófono (mantén F4 o el botón MIC mientras hablas)")
        self.mic_enabled.toggled.connect(self._mic_changed)
        form.addRow("", self.mic_enabled)
        self.mic_model = QComboBox()
        for key, label in MIC_MODELS.items():
            self.mic_model.addItem(f"{key} · {label}", key)
        self.mic_model.currentIndexChanged.connect(self._mic_changed)
        form.addRow("Modelo de reconocimiento", self.mic_model)
        self.mic_lang = QComboBox()
        for code, label in (("es", "Español"), ("en", "Inglés"), ("", "Detectar automáticamente")):
            self.mic_lang.addItem(label, code)
        self.mic_lang.currentIndexChanged.connect(self._mic_changed)
        form.addRow("Idioma", self.mic_lang)
        self.mic_autosend = QCheckBox("Enviar automáticamente lo que dije")
        self.mic_autosend.toggled.connect(self._mic_changed)
        form.addRow("", self.mic_autosend)
        self.mic_status = self._note("")
        form.addRow("Estado", self.mic_status)
        form.addRow("", self._note("Solo graba mientras mantienes la tecla; no hay escucha permanente. "
                                   "Todo se transcribe en tu PC. Instalación: "
                                   "python -m pip install -r requirements-microfono.txt"))
        return page

    def _engine_changed(self, *_):
        engine = self.tts_engine.currentData()
        self.edge_box.setVisible(engine == "edge")
        self.kokoro_box.setVisible(engine == "kokoro")
        self.omni_box.setVisible(engine == "omniroute")
        self.eleven_box.setVisible(engine == "elevenlabs")

    def _eleven_key_state(self):
        has = bool(tars_config.get("eleven_api_key"))
        self.eleven_key.clear()                     # nunca se rellena con la clave guardada
        self.eleven_key.setPlaceholderText("•••••••• guardada — escribe otra solo si quieres cambiarla" if has
                                           else "pega aquí tu clave de ElevenLabs (sk_…)")

    def _eleven_fill(self):
        self._eleven_key_state()
        vid = tars_config.get("eleven_voice") or ELEVEN_DEFAULT_VOICE
        name = tars_config.get("eleven_voice_name") or ("George (predeterminada)" if vid == ELEVEN_DEFAULT_VOICE
                                                        else vid)
        if self.eleven_voice.findData(vid) < 0:
            self.eleven_voice.addItem(name, vid)
        self.eleven_voice.setCurrentIndex(self.eleven_voice.findData(vid))
        self.eleven_model.setCurrentIndex(max(0, self.eleven_model.findData(
            tars_config.get("eleven_model") or ELEVEN_DEFAULT_MODEL)))
        for key, sl in self.eleven_sliders.items():
            sl.setValue(int(round(float(tars_config.get(key, cerebro.DEFAULT_SETTINGS[key])) * 100)))

    def _eleven_load_voices(self):
        key = self.eleven_key.text().strip() or tars_config.get("eleven_api_key", "")
        if not key:
            self.eleven_note.setText("✖ Primero pega la clave de ElevenLabs.")
            return
        self.eleven_voices_btn.setEnabled(False)
        self.eleven_note.setText("Cargando las voces de tu cuenta…")
        self.win.load_eleven_voices(key)

    def set_eleven_voices(self, voices, error=None):
        """Llega desde la ventana cuando termina la descarga de la lista de voces."""
        self.eleven_voices_btn.setEnabled(True)
        if error:
            self.eleven_note.setText("✖ " + error)
            return
        current = self.eleven_voice.currentData()
        self.eleven_voice.blockSignals(True)
        self.eleven_voice.clear()
        for vid, name, desc in sorted(voices, key=lambda v: ("habla español" not in v[2], v[1].lower())):
            self.eleven_voice.addItem(f"{name}" + (f" · {desc}" if desc else ""), vid)
            self.eleven_voice.setItemData(self.eleven_voice.count() - 1, name, Qt.ItemDataRole.UserRole + 1)
        idx = self.eleven_voice.findData(current)
        self.eleven_voice.setCurrentIndex(max(0, idx))
        self.eleven_voice.blockSignals(False)
        self.eleven_note.setText(f"● {len(voices)} voces cargadas. Elige una y pulsa GUARDAR Y PROBAR VOZ.")

    def _save_voice(self):
        key = self.eleven_key.text().strip()
        idx = self.eleven_voice.currentIndex()
        name = self.eleven_voice.itemData(idx, Qt.ItemDataRole.UserRole + 1) or self.eleven_voice.currentText()
        values = {"eleven_voice": self.eleven_voice.currentData() or ELEVEN_DEFAULT_VOICE,
                  "eleven_voice_name": str(name).split(" · ")[0][:60],
                  "eleven_model": self.eleven_model.currentData() or ELEVEN_DEFAULT_MODEL}
        values.update({k: round(sl.value() / 100.0, 2) for k, sl in self.eleven_sliders.items()})
        if key:
            values["eleven_api_key"] = key
        self.win.save_voice({
            **values,
            "tts_engine": self.tts_engine.currentData(),
            "edge_voice": self.edge_voice.currentData() or EDGE_DEFAULT_VOICE,
            "edge_speed": round(self.edge_speed.value() / 100.0, 2),
            "edge_pitch": float(self.edge_pitch.value()),
            "kokoro_voice": self.kokoro_voice.currentData(),
            "kokoro_lang": self.kokoro_lang.currentData(),
            "kokoro_speed": round(self.kokoro_speed.value() / 100.0, 2),
            "tts_model": self.tts_model.text().strip(),
            "tts_voice": self.tts_voice.text().strip(),
            "tts_format": self.tts_format.currentData() or "wav",
        })

    def set_voice_status(self, ok, text):
        self.voice_status.setText(("● " if ok else "✖ ") + text)
        self.voice_status.setStyleSheet(f"color: {theme['accent'] if ok else '#ff6b6b'};")

    def set_mic_status(self, ok, text):
        self.mic_status.setText(("● " if ok else "✖ ") + text)
        self.mic_status.setStyleSheet(f"color: {theme['accent'] if ok else '#ff6b6b'};")

    def _profile_voice_toggled(self, on):
        tars_config["profile_voice"] = bool(on)
        self._save()
        self.win.apply_profile_voice()

    def _profile_selected(self, *_):
        name = self.prof_pick.currentData()
        prof = cerebro.all_profiles(tars_config).get(name)
        if not prof:
            return
        for w in (self.prof_style, self.prof_voice, self.prof_speed):
            w.blockSignals(True)
        self.prof_style.setText(prof["style"])
        idx = self.prof_voice.findData(prof["voice"])
        if idx < 0:
            self.prof_voice.addItem(prof["voice"], prof["voice"])
            idx = self.prof_voice.count() - 1
        self.prof_voice.setCurrentIndex(idx)
        self.prof_speed.setValue(int(round(prof["speed"] * 100)))
        self.prof_speed_lbl.setText(f"{self.prof_speed.value()} %")
        for w in (self.prof_style, self.prof_voice, self.prof_speed):
            w.blockSignals(False)

    def _profile_save(self):
        name = self.prof_pick.currentData()
        if not name:
            return
        tars_config.setdefault("profiles", {})[name] = {
            "style": self.prof_style.text().strip(), "voice": self.prof_voice.currentData(),
            "speed": round(self.prof_speed.value() / 100.0, 2)}
        cerebro.save_settings(tars_config)
        self.win.reload_profiles()
        self.set_voice_status(True, f"Perfil «{name}» guardado.")

    def _profile_new(self):
        name, ok = QInputDialog.getText(self, "Nuevo perfil", "Nombre del perfil:")
        name = " ".join((name or "").split())[:24]
        if not ok or not name:
            return
        if name in cerebro.all_profiles(tars_config):
            QMessageBox.information(self, "Nuevo perfil", "Ya existe un perfil con ese nombre.")
            return
        tars_config.setdefault("profiles", {})[name] = {"style": "tono claro y directo", "voice": "em_alex", "speed": 1.0}
        cerebro.save_settings(tars_config)
        self.win.reload_profiles()
        self.refresh()
        self.prof_pick.setCurrentIndex(max(0, self.prof_pick.findData(name)))

    def _profile_delete(self):
        name = self.prof_pick.currentData()
        if name in cerebro.BUILTIN_PROFILES:
            tars_config.setdefault("profiles", {}).pop(name, None)       # vuelve a los valores originales
            msg = f"«{name}» restablecido a sus valores originales."
        else:
            tars_config.setdefault("profiles", {}).pop(name, None)
            if tars_config.get("profile") == name:
                tars_config["profile"] = "TARS"
            msg = f"Perfil «{name}» borrado."
        cerebro.save_settings(tars_config)
        self.win.reload_profiles()
        self.refresh()
        self.set_voice_status(True, msg)

    def _mic_changed(self, *_):
        m = section("mic")
        m["enabled"] = self.mic_enabled.isChecked()
        m["model"] = self.mic_model.currentData()
        m["language"] = self.mic_lang.currentData()
        m["autosend"] = self.mic_autosend.isChecked()
        self._save()
        self.win.rebuild_mic()
