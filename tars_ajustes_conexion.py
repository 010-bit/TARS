"""⚙ AJUSTES · pestaña CONEXIÓN: servidor de modelos, clave y pantalla.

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
import tars_proveedores as proveedores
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


class ConexionMixin:
    # ---------- CONEXIÓN ----------
    def _connection_tab(self):
        page, form = self._form()
        # Conexión rápida: servicios listos (gratis o en el PC) para quien no tiene OmniRoute
        self.quick = QComboBox()
        self.quick.addItem("Elige un servicio para rellenarlo todo…", None)
        self.quick.addItem("TARS local · en tu PC, sin cuentas ni internet (recomendado)", "local")
        for key in proveedores.ORDER:
            self.quick.addItem(proveedores.PRESETS[key]["name"], key)
        self.quick.currentIndexChanged.connect(self._quick_selected)
        self.quick_link = self._button("SACAR CLAVE GRATIS", self._quick_open)
        self.quick_link.setEnabled(False)
        form.addRow("Conexión rápida", self._row(self.quick, self.quick_link))
        self.quick_note = self._note("¿No tienes servidor de modelos? Elige un servicio: TARS rellena la "
                                     "dirección, abre la página de la clave y, al guardar, elige el modelo solo.")
        form.addRow("", self.quick_note)
        self.url = QLineEdit()
        self.url.setPlaceholderText("http://localhost:PUERTO/v1")
        self.model = QLineEdit()
        self.model.setPlaceholderText("identificador del modelo en tu servidor")
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        # La clave guardada NUNCA se vuelve a cargar en el campo: «Mostrar» solo enseña lo que
        # escribas ahora. Dejarlo vacío conserva la clave actual.
        show = QCheckBox("Mostrar lo que escribo")
        show.toggled.connect(lambda on: self.key.setEchoMode(
            QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        forget = self._button("OLVIDAR CLAVE", lambda: self.win.forget_key())
        form.addRow("URL del servidor", self.url)
        form.addRow("Modelo", self.model)
        form.addRow("Clave (API key)", self._row(self.key, show, forget))
        self.key_store = QComboBox()
        for value, label in (("auto", "Protegida (Administrador de credenciales de Windows)"),
                             ("plain", "Texto plano en ~/.tars/config.json"),
                             ("session", "Solo esta sesión (se olvida al cerrar)")):
            self.key_store.addItem(label, value)
        self.key_store.currentIndexChanged.connect(
            lambda _: self.win.set_key_storage(self.key_store.currentData()))
        form.addRow("Guardar la clave", self.key_store)
        self.key_note = self._note("")
        form.addRow("", self.key_note)
        form.addRow("", self._button("GUARDAR Y PROBAR CONEXIÓN", lambda: self.win.save_connection(
            self.url.text(), self.model.text(), self.key.text())))
        self.conn_status = self._note("")
        form.addRow("Estado", self.conn_status)
        self.allow_screen = QCheckBox("Permitir que TARS vea la pantalla cuando se lo pidas")
        self.allow_screen.setChecked(bool(tars_config.get("allow_screen", True)))
        self.allow_screen.toggled.connect(self._toggle_screen)
        form.addRow("Pantalla", self.allow_screen)
        self.send_screen = QCheckBox("Permitir enviar imágenes de la pantalla al modelo (visión continua, "
                                     "copiloto y «mira mi pantalla»)")
        self.send_screen.setChecked(bool(tars_config.get("send_screen", True)))
        self.send_screen.toggled.connect(lambda on: (self.win.set_flag("send_screen", on), self.win.apply_watch(),
                                                     self.win._refresh_watch_button()))
        form.addRow("", self.send_screen)
        self.screen_confirm = QCheckBox("Enseñarme la captura y dejarme elegir pantalla o ventana antes de enviarla")
        self.screen_confirm.setChecked(bool(tars_config.get("screen_confirm", True)))
        self.screen_confirm.toggled.connect(lambda on: self.win.set_flag("screen_confirm", on))
        form.addRow("", self.screen_confirm)
        form.addRow("", self._note("Solo captura cuando escribes algo como «mira mi pantalla» o «analiza esta "
                                   "ventana». TARS se oculta durante la captura, la imagen no se guarda y "
                                   "necesita un modelo con visión."))
        envs = [n for n in ("TARS_BASE_URL", "TARS_MODEL", "TARS_API_KEY") if os.getenv(n)]
        tip = ("TARS funciona con cualquier servidor compatible con la API de OpenAI (por ejemplo "
               "OmniRoute, LM Studio u Ollama). Estos datos se guardan solo en tu equipo "
               "(~/.tars/config.json). Alternativa: un archivo config.local.json junto a TARS, "
               "que git ignora.")
        if envs:
            tip += " Atención: " + ", ".join(envs) + " está definida en el sistema y tiene prioridad."
        form.addRow("", self._note(tip))
        return page

    def _quick_selected(self, *_):
        key = self.quick.currentData()
        if key == "local":
            import tars_cerebro_local as local
            k = local.installed() or local.choose_model()
            m = local.MODELS[k]
            self.quick_link.setEnabled(True)
            self.quick_link.setText("USAR" if local.installed() else "DESCARGAR Y USAR")
            self.quick_note.setText(f"Un modelo ({m['name']}) que funciona en tu PC: gratis, sin cuentas ni claves y, "
                                    f"después de descargarlo ({local.download_size(k) / 1e9:.1f} GB, una sola vez), "
                                    "sin internet. Nada de lo que hablas sale del equipo. Con gráfica dedicada va "
                                    "rápido; solo con el procesador, más despacio. No ve imágenes.")
            return
        p = proveedores.PRESETS.get(key)
        self.quick_link.setEnabled(bool(p))
        if not p:
            return
        self.quick_link.setText("SACAR CLAVE GRATIS" if p["needs_key"] and key in ("gemini", "groq")
                                else "SACAR CLAVE" if p["needs_key"] else "DESCARGAR")
        self.url.setText(p["url"])
        self.model.setText(p["model"])
        self.model.setPlaceholderText("se elige solo al guardar" if not p["model"] else "")
        steps = (" 1) Pulsa «SACAR CLAVE», crea una y cópiala. 2) Pégala en «Clave». 3) GUARDAR Y PROBAR CONEXIÓN."
                 if p["needs_key"] else " Cuando esté abierto con un modelo, pulsa GUARDAR Y PROBAR CONEXIÓN.")
        self.quick_note.setText(p["note"] + steps)
        if p["needs_key"]:
            self.key.setFocus()

    def _quick_open(self):
        if self.quick.currentData() == "local":
            self.win.install_local_brain()
            return
        p = proveedores.PRESETS.get(self.quick.currentData())
        if p:
            from PyQt6.QtCore import QUrl
            from PyQt6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl(p["key_url"]))

    def _toggle_screen(self, on):
        tars_config["allow_screen"] = bool(on)
        cerebro.save_settings(tars_config)

    def refresh_key_state(self):
        has = bool(cerebro.API_KEY)
        self.key.clear()
        self.key.setPlaceholderText("•••••••• guardada — escribe otra solo si quieres cambiarla" if has
                                    else "clave de API (si tu servidor la pide)")
        self.key_store.blockSignals(True)
        self.key_store.setCurrentIndex(max(0, self.key_store.findData(tars_config.get("key_storage", "auto"))))
        self.key_store.blockSignals(False)
        mode = cerebro.key_storage_mode(tars_config)
        self.key_note.setText(("La clave está " if has else "Cuando la escribas, quedará ")
                              + cerebro.key_storage_label(tars_config) + ".")
        self.key_note.setStyleSheet("" if mode in ("keyring", "session") else "color: #ffaa33;")

    def set_conn_status(self, ok, text):
        self.conn_status.setText(("● " if ok else "✖ ") + text)
        self.conn_status.setStyleSheet(f"color: {theme['accent'] if ok else '#ff6b6b'};")
