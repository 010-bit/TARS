"""Modo partida de la ventana: cuando juegas, TARS se reduce a un círculo flotante encima del
juego, mira la partida cada pocos segundos y te avisa (voz + burbuja) de oportunidades y
peligros, con humor. Al cerrar el juego deja un informe REAL de lo que costó.

Mezcla de TarsWindow: usa self.* de la ventana."""
import time

from PyQt6.QtCore import QRect, QTimer
from PyQt6.QtWidgets import QApplication

import tars_bobadas as bobadas
import tars_captura as captura
import tars_cerebro as cerebro
import tars_estadisticas as stats
import tars_juegos as juegos
import tars_sistema as sistema
from tars_conversacion import background
from tars_estado import DATA_DIR, LOGGER, monitor, tars_config, uuid_short

GAME_DEFAULTS = {
    "overlay": True,          # círculo flotante encima del juego
    "coach": True,            # mirar la partida y avisar
    "voice": True,            # decir los avisos en voz alta (además de la burbuja)
    "check_s": 5,             # cada cuánto mira la pantalla
    "tip_min_s": 10,          # como mucho un aviso cada…
    "size": 120,              # tamaño del círculo (px)
    "hide_main": True,        # minimizar la ventana grande mientras juegas (en el mismo monitor)
    "exclude_capture": True,  # el círculo no sale en capturas ni en directos
    "max_side": 960,          # resolución de la imagen que se envía (más pequeña = respuesta antes)
    "museum": True,           # guardar en el PC la captura de los mejores momentos
    "funeral": True,          # informe solemne y ridículo cuando pierdes una partida
    "telegram_summary": True, # al terminar, resumen comparado con tu media por Telegram (si está vinculado)
}


class JuegoMixin:
    # ---------- estado ----------
    def setup_game(self):
        self.overlay = None
        self.game_session = None
        self._game_key = "generic"
        self._game_fg = None
        self._game_fg_lost = None
        self._game_restore = None             # estado de la ventana grande antes de la partida
        self._game_busy = False
        self._game_ask_t = 0.0
        self._game_last_tip = 0.0
        self._game_tips = []
        self._game_black = 0
        self._game_black_warned = False
        self._game_last_thumb = None
        self._game_retry_at = 0.0             # tras un fallo de conexión, esperar antes de volver a preguntar
        self._game_fails = 0
        self._game_capturing = False
        self._game_want_ask = False
        self._game_capture_fn = captura.capture_job if captura.available() else None
        self._placer = juegos.Placer()
        self.game_timer = QTimer(self)
        self.game_timer.timeout.connect(self.game_tick)

    def game_cfg(self):
        g = tars_config.get("game")
        if not isinstance(g, dict):
            g = tars_config["game"] = {}
        for k, v in GAME_DEFAULTS.items():
            g.setdefault(k, v)
        return g

    def overlay_visible(self):
        return self.overlay is not None and self.overlay.isVisible()

    def coach_allowed(self):
        """El copiloto ENVÍA capturas del juego al servidor de modelos (el círculo no: solo mira en
        local para colocarse). Por eso exige el permiso general de pantalla y haberlo aceptado una vez."""
        cfg = self.game_cfg()
        return bool(cfg.get("coach", True)) and bool(tars_config.get("allow_screen", True)) \
            and bool(tars_config.get("send_screen", True)) and cfg.get("consent") is True

    def _ask_coach_consent(self):
        """Primera partida con el copiloto: lo pregunta una sola vez, con una tarjeta en el chat."""
        cfg = self.game_cfg()
        if not cfg.get("coach", True) or cfg.get("consent") is not None or \
                not tars_config.get("allow_screen", True) or any(c.get("type") == "coach" for c in self.cards.values()):
            return
        cid = "g" + uuid_short()
        self.cards[cid] = {"type": "coach"}
        model = str(cfg.get("model") or cerebro.MODEL_NAME or "tu modelo")
        self._card(f"◆ Modo partida: para avisarte, el copiloto envía una captura del juego cada "
                   f"{int(cfg.get('check_s', 5))} s a tu servidor de modelos ({model}). Las capturas no se "
                   "guardan. El círculo funciona igual sin esto. ¿Permito el copiloto?\n",
                   [("Sí", f"tars:coach-yes:{cid}"), ("No", f"tars:coach-no:{cid}")])
        if self.overlay_visible():
            self.overlay.say("Necesito tu permiso para mirar la partida: respóndeme en la ventana de TARS.", 9)

    def coach_consent(self, yes):
        cfg = self.game_cfg()
        cfg["consent"] = bool(yes)
        self.config_save_timer.start()
        self._system_line("Copiloto activado: miraré la partida. Para pararlo: «desactiva el copiloto»." if yes else
                          "De acuerdo: no miro la partida. Si cambias de idea: «activa el copiloto».", self.DIM)

    # ---------- ciclo (2 veces por segundo, desde la telemetría) ----------
    def game_update(self, snap):
        if not hasattr(self, "game_timer"):
            return
        cfg = self.game_cfg()
        game = self.game_active if self.game_active != "manual" else None
        fg = snap.get("game_fg")
        if not game:
            if self.game_session is not None:
                self._end_game_session()
            return
        if self.game_session is None:
            key = (fg or {}).get("profile") or juegos.identify(game)
            self._start_game_session(key)
        self.game_session.sample(snap, self.overlay.fps if self.overlay_visible() else 0.0)
        now = time.monotonic()
        if fg:
            self._game_fg, self._game_fg_lost = fg, None
            key = fg.get("profile") or self._game_key
            if key != self._game_key and key != "generic":
                self._game_key = key
                self.game_session.key, self.game_session.name = key, juegos.profile(key)["name"]
            self._placer.set_game(self._game_key)
            if cfg.get("overlay", True):
                self._show_overlay(fg)
            if cfg.get("hide_main", True):
                self._minimize_for_game(fg)
            # con copiloto: cada «check_s»; solo con el círculo: cada 15 s (para recolocarlo);
            # sin ninguno de los dos, no se captura nada
            self._ask_coach_consent()
            if self.coach_allowed():
                interval = max(2, int(cfg.get("check_s", 5))) * 1000
            elif cfg.get("overlay", True):
                interval = 15000
            else:
                interval = 0
            if not interval:
                self.game_timer.stop()
            elif not self.game_timer.isActive() or self.game_timer.interval() != interval:
                self.game_timer.start(interval)
        else:
            if self._game_fg_lost is None:
                self._game_fg_lost = now
            elif now - self._game_fg_lost > 1.5:       # el juego ya no está delante (Alt+Tab)
                if self.overlay is not None:
                    self.overlay.stop()
                self.game_timer.stop()

    def _start_game_session(self, key):
        self._game_key = key
        self._game_tips = []
        self._game_last_tip = 0.0
        self._game_black = 0
        self._game_black_warned = False
        self._game_last_thumb = None
        self._game_retry_at, self._game_fails = 0.0, 0
        self._game_capturing = False
        self.game_session = juegos.SessionLog(key, juegos.profile(key)["name"])
        LOGGER.info("Partida empezada: %s", self.game_session.name)

    def _end_game_session(self):
        s = self.game_session
        self.game_session = None
        self.game_timer.stop()
        if self.overlay is not None:
            self.overlay.stop()
        self._restore_after_game()
        if s is None or not s.rows:
            return
        summary = s.summary()
        LOGGER.info("Partida terminada: %s", summary)
        if summary["minutos"] < stats.MIN_MINUTES:
            return                                       # falso positivo o menú: ni CSV ni estadística
        folder = DATA_DIR / "partidas"
        path = s.save(folder)
        try:
            before = stats.load(folder)
            entry = stats.record(folder, summary, s.key, s.started_at)
            comparison = stats.compare(entry, before) if entry else []
            stats.build_page(folder)
        except Exception:
            LOGGER.exception("No se pudieron guardar las estadísticas de la partida")
            entry, comparison = None, []
        self._system_line("■ Informe de la partida (medido en tu PC):", "#7fd6ff")
        for line in juegos.SessionLog.describe(summary):
            self._system_line("  · " + line, self.DIM)
        if comparison:
            self._system_line("■ Comparado con tus partidas anteriores:", "#7fd6ff")
            for line in comparison:
                self._system_line("  · " + line, self.DIM)
        if path:
            self._system_line(f"  Detalle en ~/.tars/partidas/{path.name} · gráficas: «mis estadísticas»", self.DIM)
        if entry and self.game_cfg().get("telegram_summary", True) and hasattr(self, "tg_notify"):
            self.tg_notify(stats.telegram_text(entry, comparison))

    def open_game_stats(self):
        """«mis estadísticas»: resumen en el chat y la página con gráficas en el navegador."""
        folder = DATA_DIR / "partidas"
        try:
            history = stats.load(folder)
            page = stats.build_page(folder, history)
        except Exception:
            LOGGER.exception("Estadísticas de partidas")
            self._system_line("No pude leer el historial de partidas.", "#ffaa33")
            return
        for line in stats.overview_text(history).splitlines():
            self._system_line(line, self.DIM)
        if history:
            from PyQt6.QtCore import QUrl
            from PyQt6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(page)))

    # ---------- ventana flotante ----------
    def _game_screen(self, fg=None):
        fg = fg or self._game_fg or {}
        screens = QApplication.screens() or []
        if not screens:
            return None
        info = [(x.name(), x.geometry().getRect(), x.devicePixelRatio()) for x in screens]
        idx = sistema.match_screen(info, fg.get("monitor"), fg.get("monitor_rect"))
        return screens[idx] if idx is not None else QApplication.primaryScreen()

    def _show_overlay(self, fg):
        from tars_overlay import GameOverlay
        cfg = self.game_cfg()
        if self.overlay is None:
            self.overlay = GameOverlay(cfg.get("size", 120))
        self.overlay.exclude_capture = bool(cfg.get("exclude_capture", True))
        self.overlay.set_size(cfg.get("size", 120))
        sc = self._game_screen(fg)
        rect = sc.geometry() if sc is not None else QRect(0, 0, 1920, 1080)
        self.overlay.place(rect, self._placer.choose())
        if not self.overlay.isVisible():
            self.overlay.start()
            if not self.game_session.tips and not getattr(self, "_game_hello", False):
                self._game_hello = True
                self.overlay.say(_hello(self._game_key), 6)

    def _minimize_for_game(self, fg):
        """La ventana grande se minimiza (deja de dibujarse) si está en el monitor del juego."""
        if self._game_restore is not None or not self.isVisible() or self.isMinimized():
            return
        sc = self._game_screen(fg)
        if sc is not None and self.screen() is not sc:
            return                                       # está en otro monitor: se queda
        self._game_restore = self.windowState()
        self.showMinimized()

    def _restore_after_game(self):
        state, self._game_restore = self._game_restore, None
        self._game_hello = False
        if state is None or not self.isMinimized():
            return
        from PyQt6.QtCore import Qt
        if state & Qt.WindowState.WindowFullScreen:
            self.showFullScreen()
        elif state & Qt.WindowState.WindowMaximized:
            self.showMaximized()
        else:
            self.showNormal()

    def game_frame(self):
        """En cada vuelta del bucle: el círculo refleja el estado de TARS."""
        if self.overlay_visible():
            self.overlay.set_state(self.state.state, getattr(self.core_widget, "voice", 0.0))

    def game_echo(self, reply_text):
        """Respuestas a lo que preguntas en partida (Ctrl+Alt+T): también en la burbuja."""
        if self.overlay_visible() and reply_text and reply_text.strip():
            t = " ".join(reply_text.split())
            self.overlay.say(t if len(t) <= 160 else t[:157].rsplit(" ", 1)[0] + "…")

    # ---------- copiloto ----------
    def game_tick(self):
        cfg = self.game_cfg()
        s = self.game_session
        if s is None or self.closing or self._game_fg is None or self._game_fg_lost is not None:
            return                                        # sin partida o el juego no está delante
        if self._game_capturing:
            return
        now = time.monotonic()
        want_ask = (self.coach_allowed() and not self._game_busy and cerebro.connection_configured()
                    and self.watch_cfg().get("vision_ok", True)
                    and now - self._game_last_tip >= float(cfg.get("tip_min_s", 10)) and now >= self._game_retry_at)
        max_side = int(cfg.get("max_side", 960))
        rect = (self._game_fg or {}).get("monitor_rect")
        if self._game_capture_fn is not None and rect:
            # captura en otro hilo: ni TARS ni el juego se paran (ver tars_captura)
            self._game_capturing, self._game_want_ask = True, want_ask
            background("game_frame", self._game_capture_fn, rect, max_side, 72, want_ask)
            return
        sc = self._game_screen()                         # respaldo: captura de Qt en este hilo
        if sc is None:
            return
        t0 = time.perf_counter()
        try:
            pix = sc.grabWindow(0)
        except Exception:
            LOGGER.exception("Captura de la partida")
            return
        cap_ms = (time.perf_counter() - t0) * 1000
        if pix.isNull():
            return
        from tars_ventana_asistente import _thumb
        thumb = _thumb(pix)
        b64, enc_ms = None, 0.0
        if want_ask:
            t1 = time.perf_counter()
            b64 = self.encode_capture(pix, max_side=max_side, quality=72)
            enc_ms = (time.perf_counter() - t1) * 1000
        self._game_after_frame(thumb, b64, cap_ms, enc_ms, want_ask)

    def _ev_game_frame(self, res):
        self._game_capturing = False
        if isinstance(res, dict) and self.game_session is not None:
            self._game_after_frame(res.get("thumb"), res.get("b64"), res.get("cap_ms", 0.0), res.get("enc_ms", 0.0),
                                   self._game_want_ask)

    def _ev_game_frame_error(self, msg):
        self._game_capturing = False
        LOGGER.info("Captura de la partida falló (%s); se usa la de Qt", msg)
        self._game_capture_fn = None

    def _game_after_frame(self, thumb, b64, cap_ms, enc_ms, want_ask):
        s = self.game_session
        if s is None:
            return
        s.capture(cap_ms, enc_ms)
        if thumb is not None:
            if float(thumb.max()) < 0.04:                 # imagen negra: el juego no se deja capturar
                self._game_black += 1
                if self._game_black >= 2 and not self._game_black_warned:
                    self._game_black_warned = True
                    if self.overlay is not None:
                        self.overlay.say("No veo el juego (sale negro). Ponlo en «ventana sin bordes» y te ayudo.", 9)
                    self._system_line("Modo partida: la captura sale negra. En las opciones de vídeo del juego "
                                      "elige «Pantalla completa sin bordes» o «Ventana sin bordes».", "#ffaa33")
                return
            self._game_black = 0
            self._placer.feed(thumb)
            sc = self._game_screen()
            if self.overlay is not None and sc is not None:
                self.overlay.place(sc.geometry(), self._placer.choose())
        if not want_ask or not b64:
            return
        from tars_ventana_asistente import _diff
        if thumb is not None and self._game_last_thumb is not None and _diff(self._game_last_thumb, thumb) < 0.008:
            return                                        # pantalla quieta (menú, pausa): nada que decir
        self._game_last_thumb = thumb
        self._game_last_b64 = b64                        # por si el modelo dice que fue un momentazo
        self._game_busy = True
        self._game_ask_t = time.perf_counter()
        prompt = juegos.tip_prompt(self._game_key, (time.monotonic() - s.start) / 60.0, self._game_tips,
                                   max(75, int(tars_config.get("humor", 60))))   # en partida, con chispa
        settings = dict(tars_config)
        coach_model = str(self.game_cfg().get("model") or "").strip()   # p. ej. uno rápido con visión

        def ask():
            note = sistema.system_context(monitor.snapshot(), screen_attached=True, watching=True)
            messages = [{"role": "system", "content": cerebro.build_system_prompt(settings, None, note)},
                        {"role": "user", "content": [
                            {"type": "text", "text": prompt},
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]}]
            # Medido en tu partida: con OmniRoute la imagen pasa por un modelo de visión y luego por el
            # de chat (10-20 s); con 20 s de límite se cortaban justo los momentos con acción.
            return cerebro.complete_text(estado_client(), messages, max_tokens=70, timeout=COACH_TIMEOUT,
                                         temperature=0.85, effort="low", model=coach_model or None)
        background("game_tip", ask)

    def _ev_game_tip(self, text):
        self._game_busy = False
        if self._game_fails >= 2 and self.overlay_visible():     # cumple lo prometido: avisa al volver
            self.overlay.say("Vuelvo a tener conexión con el modelo. Sigo mirando.", 5)
        self._game_fails = 0
        ms = (time.perf_counter() - self._game_ask_t) * 1000
        kind, body = bobadas.split_tag(text)
        tip = juegos.clean_tip(body)
        if tip and juegos.too_similar(tip, self._game_tips):
            tip = None
        if tip and ms > COACH_STALE_MS:                  # llegó tarde: la jugada ya pasó
            LOGGER.info("Aviso descartado por llegar tarde (%.0f s): %s", ms / 1000, tip)
            tip = None
        if tip and self.game_session is not None and kind != "aviso":
            self._game_moment(kind, tip)
        s = self.game_session
        if s is not None:
            s.answer(ms, tip)
        if not tip or s is None:
            return
        self._game_last_tip = time.monotonic()
        self._game_tips.append(tip)
        if self.overlay_visible():
            self.overlay.say(tip)
        self._write_local_reply("◆ " + tip)
        if self.game_cfg().get("voice", True) and not self.request_active:
            self.speak(tip, "game")

    def _ev_game_tip_error(self, msg):
        self._game_busy = False
        if self.game_session is not None:
            self.game_session.errors += 1
        self._game_fails += 1
        expired = ("401" in str(msg) or "403" in str(msg)) and cerebro.auth_hint(msg)[0] == "account"
        # sin conexión con el modelo: 15 s, 30 s, 60 s… (máx. 2 min) en vez de insistir cada 5 s;
        # una cuenta caducada no se arregla sola: directamente 2 min
        self._game_retry_at = time.monotonic() + (120.0 if expired else
                                                  min(120.0, 15.0 * 2 ** (self._game_fails - 1)))
        if expired and self._game_fails == 1:
            self._system_line("Modo partida: " + cerebro.auth_hint(msg)[1], "#ffaa33")
            if self.overlay_visible():
                self.overlay.say("Mi cuenta del modelo caducó en OmniRoute. Reconéctala y vuelvo a opinar.", 8)
        elif self._game_fails == 2:
            why = _why_no_answer(msg)
            self._system_line(f"Modo partida: {why} ({str(msg)[:140]}). Reintento cada 15 s, 30 s, 1 min…",
                              "#ffaa33")
            if self.overlay_visible():
                self.overlay.say(why + " Sigo mirando; avisaré cuando vuelva.", 8)
        from tars_ventana_asistente import _looks_like_no_vision
        if _looks_like_no_vision(msg):
            self._ev_vision_unsupported(msg)

    # ---------- museo de victorias y funeral de partidas ----------
    def museum(self):
        if getattr(self, "_museum", None) is None:
            self._museum = bobadas.Museum(DATA_DIR / "museo")
        return self._museum

    def _game_moment(self, kind, tip):
        """El copiloto etiquetó lo que vio: se cuenta, lo bueno va al museo y una derrota tiene funeral."""
        s = self.game_session
        s.event(kind)
        cfg = self.game_cfg()
        now = time.monotonic()
        if kind in ("logro", "victoria") and cfg.get("museum", True) and \
                now - getattr(self, "_museum_last", 0.0) > 20 and getattr(self, "_game_last_b64", None):
            self._museum_last = now
            path = self.museum().save(s.name, kind, tip, self._game_last_b64)
            if path:
                LOGGER.info("Museo: guardado %s", path.name)
        if kind == "derrota" and cfg.get("funeral", True) and now - getattr(self, "_funeral_last", -1e9) > 240:
            self._funeral_last = now
            summary = s.summary()
            stats = {"muertes": summary.get("muertes", 0), "logros": summary.get("logros", 0),
                     "minutos": summary.get("minutos", 0),
                     "ultimo": next(reversed(self._game_tips), "")}
            name, humor = s.name, max(80, int(tars_config.get("humor", 60)))
            model = str(cfg.get("model") or "").strip() or None

            def ask():
                try:
                    msgs = [{"role": "system", "content": "Eres TARS, el robot de Interstellar: sarcasmo seco y cariño."},
                            {"role": "user", "content": bobadas.funeral_prompt(name, stats, humor)}]
                    text = cerebro.complete_text(estado_client(), msgs, max_tokens=160, timeout=40,
                                                 temperature=0.9, effort="low", model=model)
                except Exception:
                    text = ""
                return (text or "").strip() or bobadas.funeral_local(name, stats)
            background("game_funeral", ask)

    def _ev_game_funeral(self, text):
        lines = [ln.strip(" -•*") for ln in str(text).splitlines() if ln.strip()][:5]
        if not lines:
            return
        self._system_line("⚰ Funeral de la partida:", "#7fd6ff")
        for ln in lines:
            self._system_line("  " + ln, self.DIM)

    def _ev_game_funeral_error(self, msg):
        pass

    def open_museum(self):
        """«abre el museo»: crea la galería (una página local) y la abre."""
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices
        m = self.museum()
        path = m.build_gallery()
        n = len(m.items())
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        return (f"Museo abierto: {n} momentos guardados." if n else
                "Museo abierto, pero está vacío: juega una partida con el copiloto y lo llenamos.")

    def set_game_coach(self, on):
        cfg = self.game_cfg()
        cfg["coach"] = bool(on)
        if on:
            cfg["consent"] = True                  # lo pide el usuario con sus palabras: es su permiso
            tars_config["allow_screen"] = True
        cfg["overlay"] = bool(on) or cfg.get("overlay", True)
        self.config_save_timer.start()


COACH_TIMEOUT = 45.0             # límite de cada consulta del copiloto
COACH_STALE_MS = 30000           # un aviso que llega más tarde ya no sirve: se calla


def _why_no_answer(msg):
    """Motivo corto y comprensible de por qué el copiloto no recibe respuesta."""
    low = str(msg).lower()
    if "timeout" in low or "timed out" in low:
        return f"El modelo tarda demasiado en mirar la partida (más de {COACH_TIMEOUT:.0f} s)."
    if "connection" in low or "refused" in low or "connect" in low:
        return "No llego a OmniRoute: ¿está encendido?"
    if any(c in low for c in ("429", "rate", "quota", "limit")):
        return "El modelo me pide que espere (límite de uso)."
    if any(c in low for c in (" 500", " 502", " 503", "error code: 5")):
        return "OmniRoute responde con un error del proveedor."
    return "No llego al servidor de modelos."


def estado_client():
    import tars_estado
    return tars_estado.client


def _hello(key):
    return {"halo": "Copiloto en línea. Tú dispara, yo miro el radar.",
            "cyberpunk": "Night City otra vez. Intentaré que no te frían los implantes.",
            "minecraft": "Minecraft detectado. Vigilaré los creepers; tú, el hambre."}.get(
        key, "Modo partida activado. Miro y aviso; tú juegas.")
