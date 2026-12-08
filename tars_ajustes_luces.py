"""⚙ AJUSTES · pestaña LUCES: tiras Bluetooth y escenas.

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


class LucesMixin:
    # ---------- LUCES ----------
    def _lights_tab(self):
        page, form = self._form()
        self.li_enabled = QCheckBox("Activar control de luces")
        self.li_sync = QCheckBox("Sincronizar las luces con los estados del núcleo")
        for chk in (self.li_enabled, self.li_sync):
            chk.toggled.connect(self._li_options)
            form.addRow("", chk)
        self.li_base = QComboBox()
        self.li_base.currentIndexChanged.connect(self._li_options)
        form.addRow("Escena en reposo", self.li_base)

        form.addRow(self._title("DISPOSITIVOS"))
        self.li_devices = QListWidget()
        self.li_devices.setMinimumHeight(120)
        form.addRow(self.li_devices)
        self.li_type = QComboBox()
        for key, label in luces.DEVICE_TYPES.items():
            self.li_type.addItem(label, key)
        self.li_addr = QLineEdit()
        self.li_addr.setPlaceholderText("IP (Wi-Fi) o dirección Bluetooth")
        self.li_name = QLineEdit()
        self.li_name.setPlaceholderText("nombre (opcional)")
        self.li_hue_user = QLineEdit()
        self.li_hue_user.setPlaceholderText("solo Hue: usuario del bridge")
        self.li_hue_light = QLineEdit()
        self.li_hue_light.setPlaceholderText("solo Hue: nº de luz")
        form.addRow("Tipo", self.li_type)
        form.addRow("Dirección", self.li_addr)
        form.addRow("Nombre", self.li_name)
        form.addRow("Hue", self._row(self.li_hue_user, self.li_hue_light, stretch_first=False))
        b1 = QHBoxLayout()
        for text, slot in (("AÑADIR", self._li_add), ("PROBAR", self._li_test), ("QUITAR", self._li_remove),
                           ("BUSCAR EN LA RED…", self._li_discover)):
            b1.addWidget(self._button(text, slot))
        form.addRow(b1)
        self.li_status = self._note("")
        form.addRow("Estado", self.li_status)

        form.addRow(self._title("ESCENAS"))
        self.li_scenes = QListWidget()
        self.li_scenes.setMinimumHeight(120)
        form.addRow(self.li_scenes)
        self.sc_name = QLineEdit()
        self.sc_name.setPlaceholderText("nombre (p. ej. Noche)")
        self.sc_color = QPushButton("#1A2A6C")
        self.sc_color.clicked.connect(self._sc_pick)
        self.sc_bright = QSpinBox()
        self.sc_bright.setRange(1, 100)
        self.sc_bright.setValue(60)
        self.sc_bright.setSuffix(" %")
        form.addRow("Nueva escena", self._row(self.sc_name, self.sc_color, self.sc_bright))
        b2 = QHBoxLayout()
        for text, slot in (("GUARDAR ESCENA", self._sc_add), ("ACTIVAR", self._sc_apply), ("BORRAR", self._sc_remove)):
            b2.addWidget(self._button(text, slot))
        form.addRow(b2)
        form.addRow(self._note("Por chat: «TARS, activa el modo Noche», «apaga las luces», «enciende las luces». "
                               "TARS solo controla dispositivos que añadiste aquí. Wi-Fi: activa el control LAN "
                               "en la app del fabricante. Bluetooth (experimental): python -m pip install bleak."))
        return page

    def _li_cfg(self):
        lc = section("lights")
        lc.setdefault("devices", [])
        if not isinstance(lc.get("scenes"), list) or not lc["scenes"]:
            lc["scenes"] = [dict(s) for s in luces.DEFAULT_SCENES]
        return lc

    def _li_options(self, *_):
        if getattr(self, "_filling", False):
            return
        lc = self._li_cfg()
        lc["enabled"] = self.li_enabled.isChecked()
        lc["sync_states"] = self.li_sync.isChecked()
        lc["base_scene"] = self.li_base.currentData() or ""
        self._save()

    def _li_fill(self):
        lc = self._li_cfg()
        self.li_devices.clear()
        for d in lc["devices"]:
            li = QListWidgetItem(f"{d.get('name')}  ·  {luces.DEVICE_TYPES.get(d['type'], d['type'])}  ·  {d['address']}")
            li.setData(Qt.ItemDataRole.UserRole, d["id"])
            self.li_devices.addItem(li)
        self.li_scenes.clear()
        self.li_base.blockSignals(True)
        self.li_base.clear()
        self.li_base.addItem("(ninguna)", "")
        for s in lc["scenes"]:
            li = QListWidgetItem(f"{s['name']}  ·  {s['color']}  ·  {s.get('brightness', 80)} %")
            li.setData(Qt.ItemDataRole.UserRole, s["name"])
            li.setForeground(QBrush(QColor(s["color"])))
            self.li_scenes.addItem(li)
            self.li_base.addItem(s["name"], s["name"])
        self.li_base.setCurrentIndex(max(0, self.li_base.findData(lc.get("base_scene", ""))))
        self.li_base.blockSignals(False)

    def _li_add(self):
        addr = self.li_addr.text().strip()
        if not addr:
            self.set_lights_status(False, "Escribe la IP o la dirección Bluetooth.")
            return
        extra = {}
        if self.li_type.currentData() == "hue":
            extra = {"hue_user": self.li_hue_user.text().strip(), "hue_light": self.li_hue_light.text().strip() or "1"}
        self._li_cfg()["devices"].append(luces.LightsManager.new_device(
            self.li_type.currentData(), addr, self.li_name.text(), **extra))
        self._save()
        self._li_fill()
        self.set_lights_status(True, "Dispositivo añadido. Pulsa PROBAR para comprobarlo.")

    def _li_selected(self):
        li = self.li_devices.currentItem()
        did = li.data(Qt.ItemDataRole.UserRole) if li else None
        return next((d for d in self._li_cfg()["devices"] if d["id"] == did), None)

    def _li_test(self):
        d = self._li_selected()
        if d:
            self.win.lights.test_device(d)
            self.set_lights_status(True, f"Enviando color de prueba a {d['name']}…")

    def _li_remove(self):
        d = self._li_selected()
        if d:
            self._li_cfg()["devices"] = [x for x in self._li_cfg()["devices"] if x["id"] != d["id"]]
            self._save()
            self._li_fill()

    def _li_discover(self):
        self.set_lights_status(True, "Buscando luces WiZ, Govee, Yeelight y tiras Bluetooth…")
        self.win.lights.discover()

    def show_found_lights(self, found):
        if not found:
            self.set_lights_status(False, "No se encontró nada. Revisa que el control LAN esté activo o "
                                          "añade la luz a mano con su IP.")
            return
        names = [f"{f['name']} ({luces.DEVICE_TYPES.get(f['type'], f['type'])})" for f in found]
        choice, ok = QInputDialog.getItem(self, "Luces encontradas", "¿Cuál quieres añadir?", names, 0, False)
        if ok and choice:
            f = found[names.index(choice)]
            self._li_cfg()["devices"].append(luces.LightsManager.new_device(f["type"], f["address"], f["name"]))
            self._save()
            self._li_fill()
            self.set_lights_status(True, f"Añadida: {f['name']}. Pulsa PROBAR.")

    def set_lights_status(self, ok, text):
        self.li_status.setText(("● " if ok else "✖ ") + text)
        self.li_status.setStyleSheet(f"color: {theme['accent'] if ok else '#ff6b6b'};")

    def _sc_pick(self):
        c = QColorDialog.getColor(QColor(self.sc_color.text()), self, "Color de la escena")
        if c.isValid():
            self.sc_color.setText(c.name().upper())
            self.sc_color.setStyleSheet(f"background-color: {c.name()}; color: {'#000' if c.lightnessF() > 0.55 else '#fff'};")

    def _sc_add(self):
        name = " ".join(self.sc_name.text().split())[:30]
        if not name:
            self.set_lights_status(False, "Ponle un nombre a la escena.")
            return
        scenes = [s for s in self._li_cfg()["scenes"] if s["name"].lower() != name.lower()]
        scenes.append({"name": name, "color": self.sc_color.text(), "brightness": self.sc_bright.value()})
        self._li_cfg()["scenes"] = scenes
        self._save()
        self._li_fill()
        self.set_lights_status(True, f"Escena «{name}» guardada. Di: «TARS, activa el modo {name}».")

    def _sc_selected(self):
        li = self.li_scenes.currentItem()
        return li.data(Qt.ItemDataRole.UserRole) if li else None

    def _sc_apply(self):
        name = self._sc_selected()
        if name:
            self.win.lights.apply_scene(name)

    def _sc_remove(self):
        name = self._sc_selected()
        if name:
            self._li_cfg()["scenes"] = [s for s in self._li_cfg()["scenes"] if s["name"] != name]
            self._save()
            self._li_fill()
