"""WhatsApp en la ventana: arranca el puente, responde con el modelo y lo muestra en el chat.

Mezcla de TarsWindow: usa self.* de la ventana."""
import tars_acciones as acciones
import tars_cerebro as cerebro
import tars_estado as estado
import tars_sistema as sistema
import tars_whatsapp as wa
from tars_conversacion import background
from tars_estado import LOGGER, monitor, response_queue, tars_config


class WhatsAppMixin:
    def setup_whatsapp(self):
        self.wa = None
        self._wa_history = []
        self.wa_state = (False, "Desactivado")
        if wa.cfg_of(tars_config).get("enabled"):
            self.start_whatsapp(quiet=True)

    def wa_cfg(self):
        c = tars_config.get("whatsapp")
        if not isinstance(c, dict):
            c = tars_config["whatsapp"] = {}
        if not c.get("verify_token"):
            c["verify_token"] = wa.new_verify_token()
            self.config_save_timer.start()
        return c

    def stop_whatsapp(self):
        if self.wa is not None:
            try:
                self.wa.stop()
            except Exception:
                LOGGER.exception("Cierre de WhatsApp")
            self.wa = None

    def start_whatsapp(self, quiet=False):
        self.stop_whatsapp()
        self.wa_cfg()
        cfg = wa.cfg_of(tars_config)
        if not cfg["enabled"]:
            self._wa_status(False, "Desactivado", quiet=True)
            return False
        token, secret = tars_config.get("wa_token", ""), tars_config.get("wa_app_secret", "")
        prob = wa.problem(cfg, token, secret)
        if prob:
            self._wa_status(False, prob, quiet)
            return False
        bridge = wa.WhatsAppBridge(
            cfg, token, secret,
            on_message=lambda text: response_queue.put(("wa_message", None, text)),
            on_status=lambda ok, msg: response_queue.put(("wa_status", None, (ok, msg))))
        try:
            bridge.start()
        except OSError as exc:
            self._wa_status(False, f"No se pudo abrir el puerto {cfg['port']}: {exc}", quiet)
            return False
        self.wa = bridge
        self._wa_status(True, f"Escuchando en http://127.0.0.1:{cfg['port']}/ · solo responde a tu número", quiet)
        return True

    def _wa_status(self, ok, msg, quiet=False):
        self.wa_state = (ok, msg)
        if not quiet:
            self._system_line(("📱 WhatsApp: " if ok else "✖ WhatsApp: ") + msg, self.DIM if ok else "#ffaa33")
        dlg = getattr(self, "settings_dialog", None)
        if dlg is not None and hasattr(dlg, "set_wa_status"):
            dlg.set_wa_status(ok, msg)

    def _ev_wa_status(self, res):
        self._wa_status(*res)

    def wa_test(self):
        if self.wa is None and not self.start_whatsapp():
            return
        bridge = self.wa
        background("wa_test", lambda: bridge.send_text("TARS en línea. Escríbeme por aquí cuando quieras."))

    def _ev_wa_test(self, res):
        ok, msg = res
        self._wa_status(ok, "Mensaje de prueba enviado a tu WhatsApp." if ok else msg)

    def _ev_wa_message(self, text):
        bridge = self.wa
        if bridge is None:
            return
        self._system_line(f"📱 Tú (WhatsApp): {text}", "#7fd6ff")
        settings = dict(tars_config)
        history = list(self._wa_history[-wa.HISTORY_TURNS * 2:])

        def ask():
            note = sistema.system_context(monitor.snapshot()) + "\n" + wa.SYSTEM_NOTE
            msgs = [{"role": "system", "content": cerebro.build_system_prompt(settings, None, note)}]
            msgs += history + [{"role": "user", "content": text}]
            try:
                reply = cerebro.complete_text(estado.client, msgs, max_tokens=700, timeout=60, temperature=0.7)
            except Exception as exc:
                reply = "Ahora mismo no llego a mi cerebro (" + (cerebro.server_message(exc)[:80] or
                                                                 type(exc).__name__) + "). Prueba en un rato."
            visible, actions = acciones.extract(reply)
            if actions:
                visible += ("\n\n(Me pediste algo en el PC: " + "; ".join(acciones.describe(a) for a in actions) +
                            ". Por WhatsApp no ejecuto acciones; confírmalo delante del PC.)")
            visible = visible.strip() or "…"
            ok, msg = bridge.send_text(visible)
            return {"user": text, "reply": visible, "ok": ok, "msg": msg}
        background("wa_reply", ask)

    def _ev_wa_reply(self, res):
        self._wa_history += [{"role": "user", "content": res["user"]},
                             {"role": "assistant", "content": res["reply"]}]
        self._wa_history = self._wa_history[-wa.HISTORY_TURNS * 2:]
        self._system_line(f"📱 TARS → WhatsApp: {res['reply'][:400]}", self.DIM)
        if not res["ok"]:
            self._wa_status(False, res["msg"])

    def _ev_wa_reply_error(self, msg):
        self._wa_status(False, f"No pude responder: {msg}")
