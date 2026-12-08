"""Modos de actividad en la ventana: aplicar y deshacer cambios, cambio automático y etiqueta del HUD.

Mezcla de TarsWindow: usa self.* de la ventana. La lógica sin Qt está en tars_modos.py."""
import time

from PyQt6.QtCore import QTimer

import tars_modos as modos
import tars_sistema as sistema
from tars_estado import LOGGER, appearance, tars_config


class ModosMixin:
    def setup_modes(self):
        self._mode_private_since = None          # desde cuándo NO hay ventanas privadas
        self.mode_timer = QTimer(self)
        self.mode_timer.timeout.connect(self.mode_tick)
        self.mode_timer.start(4000)
        self._refresh_mode_label()

    def modes_cfg(self):
        c = tars_config.get("modes")
        if not isinstance(c, dict):
            c = tars_config["modes"] = {}
        c.setdefault("auto", True)
        c.setdefault("custom", {})
        c.setdefault("skip", {})
        return c

    def active_mode(self):
        return modos.cfg_of(tars_config)["active"]

    # ---------- aplicar un campo ----------
    def _mode_put(self, field, value):
        if field == "humor":
            v = max(0, min(100, int(value)))
            self.bar_humor.setValue(v)
            self.change_humor(v)
        elif field == "profile":
            idx = self.voice_combo.findData(value)
            if idx >= 0:
                self.voice_combo.setCurrentIndex(idx)
        elif field == "voice":
            on = bool(value)
            if not on:
                self.stop_voice()
            tars_config["voice"] = on
            self._refresh_voice_button()
        elif field == "core_style":
            if value:
                self.set_core_style(value)
            else:
                appearance().pop("core_style", None)
        elif field == "allow_screen":
            tars_config["allow_screen"] = bool(value)
            self.apply_watch()
            self._refresh_watch_button()
        elif "." in field:
            sec, key = field.split(".", 1)
            d = tars_config.get(sec)
            if not isinstance(d, dict):
                d = tars_config[sec] = {}
            if value is None:
                d.pop(key, None)
            else:
                d[key] = value
            if sec == "watch":
                self.apply_watch()

    # ---------- entrar y salir ----------
    def set_mode(self, key, reason=None, quiet=False):
        """Entra en un modo (o sale con key=None). reason: "game", "night", "private" o None (a mano)."""
        c = self.modes_cfg()
        cur = c.get("active") if c.get("active") in modos.MODES else None
        if key == cur and (reason or None) == c.get("reason"):
            return
        if reason is None:                            # a mano: lo que elijas manda sobre lo automático
            if cur and c.get("reason"):
                c["skip"][c["reason"]] = True         # no volver a imponer ese modo automático
            c["before"] = None
        elif cur and not c.get("reason") and key:
            c["before"] = cur                         # al acabar lo automático, vuelve a tu modo
        # 1) deshacer el modo actual: devolver lo que había antes
        saved = c.get("saved") if isinstance(c.get("saved"), dict) else {}
        for field, value in saved.items():
            self._mode_put(field, value)
        c["saved"] = {}
        c["active"], c["reason"] = None, None
        # 2) aplicar el nuevo
        if key in modos.MODES:
            ov = modos.overrides(key, c)
            c["saved"] = {f: modos.get(tars_config, f) for f in ov}
            for field, value in ov.items():
                self._mode_put(field, value)
            c["active"], c["reason"] = key, reason
        self.config_save_timer.start()
        self._refresh_mode_label()
        self._refresh_settings()
        LOGGER.info("Modo de actividad: %s (%s)", key or "ninguno", reason or "a mano")
        if not quiet:
            why = {"game": " (detecté un juego)", "night": " (es de noche)",
                   "private": " (hay una ventana privada en pantalla)"}.get(reason, "")
            if key in modos.MODES:
                self._system_line(f"{modos.MODES[key]['icon']} Modo {modos.MODES[key]['name']}{why}: "
                                  f"{modos.MODES[key]['desc']} «sal del modo» para volver.", self.DIM)
            else:
                self._system_line("Sin modo de actividad: todo vuelve a como lo tenías.", self.DIM)

    def leave_auto_mode(self, reason):
        """Termina un modo automático y vuelve al que tenías antes (si había uno)."""
        c = self.modes_cfg()
        if c.get("reason") != reason:
            return
        back = c.get("before") if c.get("before") in modos.MODES else None
        c["before"] = None
        self.set_mode(None, reason="restore", quiet=True)
        if back:
            self.set_mode(back, quiet=True)
        self._system_line(f"Fin del modo automático. {'Vuelvo al modo ' + modos.MODES[back]['name'] if back else 'Todo como estaba'}.",
                          self.DIM)

    def mode_command(self, cmd):
        """Órdenes de modo (chat, voz o Telegram). Devuelve la respuesta en texto."""
        action, key = cmd
        c = self.modes_cfg()
        if action == "set":
            self.set_mode(key, quiet=True)
            return modos.describe(key, modos.cfg_of(tars_config)) + ". «sal del modo» para volver."
        if action == "off":
            if not self.active_mode():
                return "No hay ningún modo activo."
            self.set_mode(None, quiet=True)
            return "Fuera del modo. Todo vuelve a como lo tenías."
        if action in ("auto_on", "auto_off"):
            c["auto"] = action == "auto_on"
            self.config_save_timer.start()
            self._refresh_settings()
            return ("Cambiaré de modo solo: Juego al jugar, Descanso de noche y Privacidad con ventanas privadas."
                    if c["auto"] else "Ya no cambio de modo por mi cuenta.")
        cfg = modos.cfg_of(tars_config)
        cur = cfg["active"]
        lines = [modos.describe(k, cfg) for k in modos.ORDER]
        lines.append("Activo: " + (modos.MODES[cur]["name"] if cur else "ninguno") +
                     (" · cambio automático " + ("activado" if cfg["auto"] else "apagado")))
        return "\n".join(lines)

    def _refresh_mode_label(self):
        key = self.active_mode()
        self.core_widget.mode_label = modos.label(key)

    # ---------- cambio automático (cada 4 s) ----------
    def _private_visible(self):
        try:
            wins = sistema.list_windows(exclude_pid=None, limit=8)
        except Exception:
            return False
        extra = [x for x in self.watch_cfg().get("exclude", []) if isinstance(x, str)]
        return any(sistema.is_private_window(w, extra) for w in wins)

    def mode_tick(self, now=None, hour=None):
        if self.closing:
            return
        c = self.modes_cfg()
        if not c.get("auto", True):
            return
        now = time.monotonic() if now is None else now
        hour = time.localtime().tm_hour if hour is None else hour
        private = self._private_visible()
        if private:
            self._mode_private_since = None
        elif c.get("reason") == "private":
            # sin ventanas privadas un rato: se puede salir (evita parpadeos al cambiar de pestaña)
            if self._mode_private_since is None:
                self._mode_private_since = now
            private = now - self._mode_private_since < 20
        game = bool(self.game_active and self.game_active != "manual")
        skip = c.get("skip") or {}
        # Cuando desaparece la situación, se olvida el «no me lo pongas» para la próxima vez.
        for why, still in (("private", private), ("game", game), ("night", modos.is_night(hour))):
            if not still and skip.get(why):
                skip.pop(why, None)
        cur, reason = c.get("active"), c.get("reason")
        target, why = modos.auto_target(game=game, private=private, hour=hour, active=cur, reason=reason, skip=skip)
        if target and (target, why) != (cur, reason):
            if reason is None and cur and modos.PRIORITY.get(target, 0) <= modos.PRIORITY.get(cur, 0) and why == "night":
                return                                # de noche no se pisa un modo que elegiste tú
            if reason and reason != why:              # de un modo automático a otro: se conserva «tu» modo
                prev_before = c.get("before")
                self.set_mode(None, reason="restore", quiet=True)
                c["before"] = prev_before
            self.set_mode(target, reason=why)
        elif reason in ("private", "game", "night") and (target is None or why != reason):
            self.leave_auto_mode(reason)
