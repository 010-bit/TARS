"""Cerebro local en la ventana: ofrecerlo la primera vez, descargarlo con progreso, arrancarlo y apagarlo.

Mezcla de TarsWindow: usa self.* de la ventana. La lógica sin Qt está en tars_cerebro_local.py."""
import threading

import tars_cerebro as cerebro
import tars_cerebro_local as local
import tars_estado as estado
from tars_conversacion import background, check_link_async
from tars_estado import LOGGER, response_queue, tars_config, uuid_short


class CerebroLocalMixin:
    def setup_local_brain(self):
        self.local_srv = None
        self._local_cancel = None
        self._local_pct = -1
        c = self.local_cfg()
        if c.get("enabled") and local.installed(c.get("model")):
            self.start_local_brain(quiet=True)
        elif c.get("enabled"):                       # lo borraron a mano: vuelve a la conexión normal
            c["enabled"] = False
            self.config_save_timer.start()
            if cerebro.connection_configured():
                check_link_async()
        elif not cerebro.connection_configured() and c.get("offer", True):
            self.offer_local_brain()

    def local_cfg(self):
        c = tars_config.get("local_brain")
        if not isinstance(c, dict):
            c = tars_config["local_brain"] = {}
        return c

    def local_active(self):
        return bool(self.local_cfg().get("enabled")) and self.local_srv is not None

    # ---------- primera vez: ofrecerlo ----------
    def offer_local_brain(self):
        if any(card.get("type") == "local" for card in self.cards.values()):
            return
        key = local.choose_model()
        m = local.MODELS[key]
        gb = local.download_size(key) / 1e9
        cid = "l" + uuid_short()
        self.cards[cid] = {"type": "local", "model": key}
        self._card(f"◆ Para pensar necesito un cerebro. Puedo descargar uno que funciona en tu PC: {m['name']} "
                   f"({gb:.1f} GB, una sola vez). Gratis, sin cuentas ni claves, y después funciona sin internet; "
                   "nada de lo que hablemos sale de tu equipo. Si tu PC es modesto irá algo lento. ¿Lo descargo?\n",
                   [("Descargar y usar", f"tars:local-yes:{cid}"), ("Prefiero uno en la nube", f"tars:local-no:{cid}")])

    def local_card(self, action, card):
        if action == "local-yes":
            self.install_local_brain(card.get("model"))
        else:
            self.local_cfg()["offer"] = False
            self.config_save_timer.start()
            self._system_line("De acuerdo. En ⚙ AJUSTES → CONEXIÓN → «Conexión rápida» tienes Gemini o Groq gratis "
                              "(con tu propia clave).", self.DIM)
            self.open_settings("CONEXIÓN")

    # ---------- descarga ----------
    def install_local_brain(self, key=None):
        if self._local_cancel is not None:
            self._system_line("El cerebro local ya se está descargando.", self.DIM)
            return
        key = key or local.choose_model()
        if local.installed(key):
            self._ev_local_installed(key)
            return
        cancel = self._local_cancel = threading.Event()
        self._local_pct = -1
        m = local.MODELS[key]
        self._system_line(f"⬇ Descargando el cerebro local ({m['name']}, {local.download_size(key) / 1e9:.1f} GB). "
                          "Puedes seguir usando TARS; te aviso al terminar. «cancela la descarga» para pararla.",
                          "#7fd6ff")

        def progress(done, total, what):
            response_queue.put(("local_progress", None, (done, total, what)))
        background("local_installed", lambda: local.install(key, progress, cancel))

    def cancel_local_download(self):
        if self._local_cancel is not None:
            self._local_cancel.set()
            return True
        return False

    def _ev_local_progress(self, res):
        done, total, what = res
        pct = int(done * 100 / max(1, total))
        if pct // 10 != self._local_pct // 10 and pct < 100:
            self._local_pct = pct
            self._system_line(f"⬇ Cerebro local: {pct} % ({done / 1e9:.2f} de {total / 1e9:.2f} GB) · {what}", self.DIM)
        dlg = getattr(self, "settings_dialog", None)
        if dlg is not None and hasattr(dlg, "set_conn_status"):
            dlg.set_conn_status(True, f"Descargando el cerebro local: {pct} %")

    def _ev_local_installed(self, key):
        self._local_cancel = None
        c = self.local_cfg()
        c.update(enabled=True, model=key, offer=False)
        self.config_save_timer.start()
        self._system_line("✔ Cerebro local descargado y comprobado.", self.DIM)
        self.start_local_brain()

    def _ev_local_installed_error(self, msg):
        self._local_cancel = None
        if "Cancelled" in msg:
            self._system_line("Descarga del cerebro local cancelada. Lo ya bajado se conserva: si vuelves a pedirlo, "
                              "sigue donde iba.", self.DIM)
        else:
            self._system_line(f"✖ No pude descargar el cerebro local: {msg}. Si se cortó internet, vuelve a "
                              "intentarlo: seguirá donde iba.", "#ffaa33")

    # ---------- arranque ----------
    def start_local_brain(self, quiet=False):
        key = self.local_cfg().get("model") or local.installed()
        if not key or not local.installed(key):
            return False
        if self.local_srv is None:
            self.local_srv = local.LocalServer(key)
        srv = self.local_srv
        self.core_widget.link = ("slow", 0)
        if not quiet:
            self._system_line("Arrancando el cerebro local…", self.DIM)

        def run():
            ok, msg = srv.start()
            return srv, ok, msg
        background("local_ready", run)
        return True

    def _ev_local_ready(self, res):
        srv, ok, msg = res
        if srv is not self.local_srv:
            srv.stop()
            return
        if not ok:
            self.core_widget.link = ("down", 0)
            self._system_line(f"✖ {msg}", "#ffaa33")
            return
        tars_config["base_url"], tars_config["model"] = srv.base_url, local.ALIAS
        cerebro.apply_connection(tars_config)
        cerebro.save_settings(tars_config)
        estado.client = cerebro.create_client()
        name = local.MODELS[srv.key]["name"]
        self._system_line(f"🧠 Cerebro local {name} {msg}. Todo lo que hablemos se queda en tu PC.", self.DIM)
        LOGGER.info("Cerebro local: %s (%s)", msg, srv.device or "cpu")
        check_link_async()
        dlg = getattr(self, "settings_dialog", None)
        if dlg is not None:
            dlg.refresh()

    def _ev_local_ready_error(self, msg):
        self._system_line(f"✖ El cerebro local no arrancó: {msg}", "#ffaa33")

    def stop_local_brain(self, disable=False):
        if self.local_srv is not None:
            self.local_srv.stop()
            self.local_srv = None
        if disable:
            self.local_cfg()["enabled"] = False
            self.config_save_timer.start()
