"""⚙ AJUSTES · pestaña MEMORIA, CONVERSACIONES y BIENESTAR.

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


class DatosMixin:
    # ---------- MEMORIA ----------
    def _memory_tab(self):
        page, form = self._form()
        self.mem_enabled = QCheckBox("Usar las memorias guardadas al responder")
        self.mem_suggest = QCheckBox("Proponer cosas para recordar (siempre pide permiso)")
        self.mem_sensitive = QCheckBox("No proponer nunca datos sensibles (salud, dinero, documentos…)")
        for chk in (self.mem_enabled, self.mem_suggest, self.mem_sensitive):
            chk.toggled.connect(self._mem_options)
            form.addRow("", chk)
        self.mem_list = QListWidget()
        self.mem_list.setMinimumHeight(260)
        self.mem_list.itemDoubleClicked.connect(lambda *_: self._mem_edit())
        form.addRow(self.mem_list)
        btns = QHBoxLayout()
        for text, slot in (("AÑADIR", self._mem_add), ("EDITAR", self._mem_edit), ("BORRAR", self._mem_delete),
                           ("BORRAR TODO", self._mem_clear)):
            btns.addWidget(self._button(text, slot))
        form.addRow(btns)
        form.addRow(self._note("TARS nunca guarda nada sin tu permiso. Las memorias viven solo en tu equipo "
                               "(~/.tars/memoria.json) y solo las relevantes para cada pregunta (máx. 5) se "
                               "envían al modelo. Cada 90 días te pregunta si siguen siendo válidas. "
                               "🔒 = dato sensible."))
        return page

    def _mem_options(self, *_):
        m = section("memory")
        m["enabled"] = self.mem_enabled.isChecked()
        m["suggest"] = self.mem_suggest.isChecked()
        m["no_sensitive"] = self.mem_sensitive.isChecked()
        self._save()

    def _mem_fill(self):
        self.mem_list.clear()
        for item in memory_store.items():
            label = f"{'🔒 ' if item.get('sensitive') else ''}[{memoria.CATEGORIES.get(item['category'], 'Otro')}] {item['text']}"
            li = QListWidgetItem(label)
            li.setData(Qt.ItemDataRole.UserRole, item["id"])
            self.mem_list.addItem(li)

    def _mem_selected(self):
        li = self.mem_list.currentItem()
        return li.data(Qt.ItemDataRole.UserRole) if li else None

    def _mem_add(self):
        text, ok = QInputDialog.getText(self, "Nueva memoria", "¿Qué debe recordar TARS?")
        if ok and text.strip():
            try:
                memory_store.add(text, "otro")
            except ValueError as exc:
                QMessageBox.warning(self, "No se guardó", str(exc))
            self._mem_fill()

    def _mem_edit(self):
        mid = self._mem_selected()
        item = memory_store.get(mid) if mid else None
        if not item:
            return
        text, ok = QInputDialog.getText(self, "Editar memoria", "Texto:", text=item["text"])
        if ok and text.strip():
            try:
                memory_store.update(mid, text=text)
            except ValueError as exc:
                QMessageBox.warning(self, "No se guardó", str(exc))
            self._mem_fill()

    def _mem_delete(self):
        mid = self._mem_selected()
        if mid:
            memory_store.delete(mid)
            self._mem_fill()

    def _mem_clear(self):
        if QMessageBox.question(self, "Borrar todo", "¿Borrar TODAS las memorias, la lista «nunca preguntar» "
                                "y las copias antiguas? No se puede deshacer.") \
                == QMessageBox.StandardButton.Yes:
            memory_store.clear(everything=True)
            self._mem_fill()

    # ---------- CONVERSACIONES ----------
    def _conversations_tab(self):
        page, form = self._form()
        self.conv_list = QListWidget()
        self.conv_list.setMinimumHeight(300)
        self.conv_list.itemDoubleClicked.connect(lambda *_: self._conv_open())
        form.addRow(self.conv_list)
        b1 = QHBoxLayout()
        for text, slot in (("NUEVA", self._conv_new), ("ABRIR", self._conv_open), ("RENOMBRAR", self._conv_rename),
                           ("BORRAR", self._conv_delete)):
            b1.addWidget(self._button(text, slot))
        form.addRow(b1)
        b2 = QHBoxLayout()
        for text, slot in (("EXPORTAR…", self._conv_export), ("IMPORTAR…", self._conv_import)):
            b2.addWidget(self._button(text, slot))
        form.addRow(b2)
        form.addRow(self._note("Cada conversación guarda hasta 200 mensajes; al modelo se envían los últimos 6 "
                               "intercambios completos. Exportar: Markdown (.md) para leer o JSON para volver "
                               "a importar."))
        return page

    def _conv_fill(self):
        self.conv_list.clear()
        for cid, title, updated, n in history.list():
            mark = "▶ " if cid == history.active_id else ""
            li = QListWidgetItem(f"{mark}{title}   ·   {n // 2} intercambios   ·   {updated.replace('T', ' ')[:16]}")
            li.setData(Qt.ItemDataRole.UserRole, cid)
            self.conv_list.addItem(li)

    def _conv_selected(self):
        li = self.conv_list.currentItem()
        return li.data(Qt.ItemDataRole.UserRole) if li else None

    def _conv_new(self):
        self.win.new_conversation()
        self._conv_fill()

    def _conv_open(self):
        cid = self._conv_selected()
        if cid:
            self.win.open_conversation(cid)
            self._conv_fill()

    def _conv_rename(self):
        cid = self._conv_selected()
        if not cid:
            return
        title, ok = QInputDialog.getText(self, "Renombrar", "Nuevo nombre:")
        if ok and title.strip():
            history.rename(cid, title)
            self._conv_fill()

    def _conv_delete(self):
        cid = self._conv_selected()
        if cid and QMessageBox.question(self, "Borrar conversación", "¿Borrar esta conversación?") \
                == QMessageBox.StandardButton.Yes:
            was_active = cid == history.active_id
            history.delete(cid)
            if was_active:
                self.win.open_conversation(history.active_id)
            self._conv_fill()

    def _conv_export(self):
        cid = self._conv_selected() or history.active_id
        path, _ = QFileDialog.getSaveFileName(self, "Exportar conversación", "conversacion_tars.md",
                                              "Markdown (*.md);;JSON (*.json)")
        if path:
            try:
                history.export(cid, path)
                QMessageBox.information(self, "Exportar", "Conversación exportada.")
            except OSError as exc:
                QMessageBox.warning(self, "Exportar", f"No se pudo exportar: {exc}")

    def _conv_import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar conversación", "", "JSON (*.json)")
        if path:
            try:
                cid = history.import_file(path)
                self.win.open_conversation(cid)
                self._conv_fill()
                QMessageBox.information(self, "Importar", history.describe_import(history.last_import))
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "Importar", str(exc))

    # ---------- BIENESTAR ----------
    def _wellbeing_tab(self):
        page, form = self._form()
        self.wb_enabled = QCheckBox("Activar recordatorios de autocuidado")
        self.wb_enabled.toggled.connect(self._wb_changed)
        form.addRow("", self.wb_enabled)
        self.wb_rows = {}
        for kind in ("agua", "vista", "moverse"):
            chk = QCheckBox(sistema.REMINDER_TYPES[kind]["label"])
            spin = QSpinBox()
            spin.setRange(5, 240)
            spin.setSuffix(" min")
            chk.toggled.connect(self._wb_changed)
            spin.valueChanged.connect(self._wb_changed)
            self.wb_rows[kind] = (chk, spin)
            form.addRow(self._row(chk, QLabel("cada"), spin))
        self.wb_bed = QCheckBox(sistema.REMINDER_TYPES["dormir"]["label"])
        self.wb_bed_time = QTimeEdit()
        self.wb_bed_time.setDisplayFormat("HH:mm")
        self.wb_bed.toggled.connect(self._wb_changed)
        self.wb_bed_time.timeChanged.connect(self._wb_changed)
        form.addRow(self._row(self.wb_bed, QLabel("a las"), self.wb_bed_time))
        self.wb_quiet = QCheckBox("Horas de silencio (solo se permite el aviso de dormir)")
        self.wb_q_from, self.wb_q_to = QTimeEdit(), QTimeEdit()
        for te in (self.wb_q_from, self.wb_q_to):
            te.setDisplayFormat("HH:mm")
            te.timeChanged.connect(self._wb_changed)
        self.wb_quiet.toggled.connect(self._wb_changed)
        form.addRow(self._row(self.wb_quiet, QLabel("de"), self.wb_q_from, QLabel("a"), self.wb_q_to))
        self.wb_voice = QCheckBox("Decir los recordatorios en voz alta")
        self.wb_voice.toggled.connect(self._wb_changed)
        form.addRow("", self.wb_voice)
        form.addRow("", self._note("Una pausa real (5 min sin usar teclado ni ratón) reinicia los contadores. "
                                   "Mientras juegas no hay avisos: se guardan para cuando termines. Si ignoras "
                                   "un aviso varias veces, se espacia en lugar de insistir."))
        return page

    def _wb_changed(self, *_):
        if getattr(self, "_filling", False):
            return
        wb = section("wellbeing")
        wb["enabled"] = self.wb_enabled.isChecked()
        for kind, (chk, spin) in self.wb_rows.items():
            wb[kind] = {"enabled": chk.isChecked(), "minutes": spin.value()}
        wb["dormir"] = {"enabled": self.wb_bed.isChecked(), "time": self.wb_bed_time.time().toString("HH:mm")}
        wb["quiet"] = {"enabled": self.wb_quiet.isChecked(), "from": self.wb_q_from.time().toString("HH:mm"),
                       "to": self.wb_q_to.time().toString("HH:mm")}
        wb["voice"] = self.wb_voice.isChecked()
        self._save()
