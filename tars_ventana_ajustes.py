"""Acciones de ajustes de la ventana: tema, apariencia, conexión y almacenamiento de la clave.
"""
from PyQt6.QtWidgets import QMessageBox

import tars_cerebro as cerebro
import tars_estado as estado
import tars_proveedores as proveedores
from tars_estado import (
    set_vis,
    CORE_STYLES,
    THEMES,
    THEME_STATE,
    UI_SCALE,
    appearance,
    comfort_on,
    font_scale,
    set_theme,
    tars_config,
)
from tars_conversacion import (
    background,
    check_link_async,
)
from tars_ajustes import (
    SettingsDialog,
)


class AjustesMixin:
    """Acciones de ajustes de la ventana: tema, apariencia, conexión y almacenamiento de la clave.

    Mezcla de TarsWindow: usa self.* de la ventana."""

    # ---------- tema y apariencia ----------
    def change_theme(self, index):
        key = self.theme_combo.itemData(index)
        if key not in THEMES:
            return
        set_theme(key)
        tars_config["theme"] = key                 # se recuerda al reabrir
        self.config_save_timer.start()
        self.apply_theme_styles()
        self.core_widget.on_theme_changed()
        self._refresh_settings()

    def toggle_comfort(self):
        self.set_comfort(not comfort_on())

    def set_comfort(self, on):
        tars_config["comfort"] = bool(on)
        self._refresh_view_button()
        self.apply_theme_styles()
        self.config_save_timer.start()
        self._refresh_settings()

    def _refresh_view_button(self):
        self.view_button.setText("VISTA: CÓMODA" if comfort_on() else "VISTA: CINE")

    def open_settings(self, tab=None):
        if self.settings_dialog is None:
            self.settings_dialog = SettingsDialog(self)
        self.settings_dialog.refresh()
        if tab:
            self.settings_dialog.show_tab(tab)
        self.settings_dialog.show()
        self.settings_dialog.raise_()
        self.settings_dialog.activateWindow()

    def _refresh_settings(self):
        if self.settings_dialog is not None and self.settings_dialog.isVisible():
            self.settings_dialog.refresh()

    def apply_appearance(self):
        set_theme()
        UI_SCALE[0] = font_scale()
        self.apply_theme_styles()
        self.core_widget.update()
        self.config_save_timer.start()

    def set_theme_override(self, key, value):
        appearance()["themes"].setdefault(THEME_STATE["key"], {})[key] = value
        self.apply_appearance()
        self._refresh_settings()

    def reset_theme_overrides(self):
        appearance()["themes"].pop(THEME_STATE["key"], None)
        self.apply_appearance()
        self._refresh_settings()

    def set_font_scale(self, value):
        appearance()["font_scale"] = round(float(value), 2)
        self.apply_appearance()

    def set_core_style(self, value):
        if value in CORE_STYLES:
            appearance()["core_style"] = value
            self.config_save_timer.start()

    def set_visual(self, name, value):
        """Opción visual de ⚙ AJUSTES (o del chat). name=None: ya se restablecieron todas."""
        if name is not None:
            set_vis(name, value)
        self.config_save_timer.start()
        self.core_widget._layer_dirty = True
        for wdg in (self.panel_stats, self.panel_config, self.panel_chat):
            wdg.update()
        self.core_widget.update()

    def set_spin(self, value):
        appearance()["spin"] = round(float(value), 2)
        self.config_save_timer.start()

    # ---------- conexión ----------
    def set_flag(self, name, value):
        tars_config[name] = bool(value)
        cerebro.save_settings(tars_config)

    def set_key_storage(self, mode):
        if mode not in cerebro.KEY_STORAGES:
            return
        if mode == "auto" and not cerebro.keyring_available():
            QMessageBox.information(self, "Clave protegida",
                                    "Para guardar la clave protegida instala keyring:\n\n"
                                    "    python -m pip install keyring\n\ny reinicia TARS. Mientras tanto, "
                                    "TARS te preguntará cómo guardarla.")
        tars_config["key_storage"] = mode
        cerebro.save_settings(tars_config)
        self._system_line("Clave: " + cerebro.key_storage_label(tars_config) + ".", self.DIM)
        if self.settings_dialog is not None:
            self.settings_dialog.refresh_key_state()

    def ask_key_storage(self):
        """Sin almacén protegido: el usuario decide de forma consciente. Devuelve False si cancela."""
        box = QMessageBox(self)
        box.setWindowTitle("¿Dónde guardo la clave?")
        box.setText("No está instalado «keyring», así que no puedo guardar la clave protegida en el "
                    "Administrador de credenciales de Windows.")
        box.setInformativeText("Para protegerla: python -m pip install keyring y reinicia TARS.\n\n"
                               "«Texto plano» la escribe en ~/.tars/config.json (no compartas ese archivo).\n"
                               "«Solo esta sesión» no la escribe en ningún sitio: al cerrar TARS se olvida.")
        plain = box.addButton("Texto plano", QMessageBox.ButtonRole.AcceptRole)
        session = box.addButton("Solo esta sesión", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is plain:
            tars_config["key_storage"] = "plain"
        elif clicked is session:
            tars_config["key_storage"] = "session"
        else:
            return False
        return True

    def forget_key(self):
        tars_config["api_key"] = ""
        cerebro.apply_connection(tars_config)
        cerebro.API_KEY = ""
        cerebro.save_settings(tars_config)
        cerebro.secret_set("")                        # y del almacén protegido, aunque no se hubiera leído
        estado.client = cerebro.create_client()
        self._system_line("Clave olvidada: ya no está guardada en ningún sitio.", self.DIM)
        if self.settings_dialog is not None:
            self.settings_dialog.refresh_key_state()

    def save_connection(self, url, model, key):
        key = (key or "").strip()
        srv = getattr(self, "local_srv", None)
        if srv is not None and url.strip().rstrip("/") != srv.base_url.rstrip("/"):
            self.stop_local_brain(disable=True)          # eliges otro servidor: el local se apaga
        if key and cerebro.key_storage_mode(tars_config) == "pending" and not self.ask_key_storage():
            self._system_line("No se guardó nada: elige cómo guardar la clave.", "#ffaa33")
            return
        tars_config["base_url"] = url.strip()
        tars_config["model"] = model.strip()
        if key:                                        # vacío = conservar la clave actual
            tars_config["api_key"] = key
        elif not tars_config.get("api_key"):
            tars_config["api_key"] = cerebro.API_KEY or ""
        cerebro.apply_connection(tars_config)
        cerebro.save_settings(tars_config)
        estado.client = cerebro.create_client()
        self._rebuild_voice()
        if self.settings_dialog is not None:
            self.settings_dialog.refresh_key_state()
            self.settings_dialog.set_conn_status(True, "Probando conexión…")
        preset = proveedores.preset_for_url(tars_config["base_url"])
        if preset and tars_config["base_url"]:
            # Conexión rápida: se pregunta al servicio qué modelos tiene esta cuenta y se elige el mejor
            # (Gemini y compañía renuevan nombres a menudo; así no hay que saberlos).
            if self.settings_dialog is not None:
                self.settings_dialog.set_conn_status(True, "Buscando el mejor modelo de tu cuenta…")
            current = tars_config["model"]

            def find():
                ids = [getattr(m, "id", None) for m in
                       cerebro.create_client().with_options(timeout=12, max_retries=0).models.list()]
                return preset, current, proveedores.pick_model(preset, ids, current)
            background("conn_model", find)
            return
        if cerebro.connection_configured():
            check_link_async()
        else:
            self.core_widget.link = ("unset", 0)
            if self.settings_dialog is not None:
                self.settings_dialog.set_conn_status(False, "Falta la URL o el modelo.")

    def _ev_conn_model(self, res):
        preset, before, model = res
        if model and model != tars_config.get("model"):
            tars_config["model"] = model
            cerebro.apply_connection(tars_config)
            cerebro.save_settings(tars_config)
            estado.client = cerebro.create_client()
            if self.settings_dialog is not None:
                self.settings_dialog.model.setText(model)
            self._system_line(f"Conexión rápida ({proveedores.PRESETS[preset]['name'].split(' ·')[0]}): "
                              f"uso el modelo {model}.", self.DIM)
        if cerebro.connection_configured():
            check_link_async()
        elif self.settings_dialog is not None:
            self.settings_dialog.set_conn_status(False, "El servicio no devolvió ningún modelo de chat.")

    def _ev_conn_model_error(self, msg):
        # sin lista de modelos (clave mala, sin internet…): se explica; si no es la clave, se prueba igual
        low = msg.lower()
        bad_key = any(k in low for k in ("401", "403", "api key", "api_key", "apikey", "unauthorized",
                                         "permission", "invalid_api", "authentication"))
        if bad_key:
            self.core_widget.link = ("down", 0)
            if self.settings_dialog is not None:
                self.settings_dialog.set_conn_status(False, "El servicio rechazó la clave: cópiala otra vez entera "
                                                            "(sin espacios) y vuelve a guardar.")
            self._system_line("Conexión rápida: el servicio rechazó la clave.", "#ffaa33")
            return
        if cerebro.connection_configured():
            check_link_async()
        elif self.settings_dialog is not None:
            self.settings_dialog.set_conn_status(False, "No pude ver los modelos: el servicio no responde "
                                                        "(¿está abierto el programa o hay internet?).")
