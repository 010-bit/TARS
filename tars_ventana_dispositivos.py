"""Dispositivos y equipo: rendimiento y modo juego, medición Ctrl+F3, compartir pantalla, luces y
recordatorios.
"""
import time
import os
import re
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor

import tars_cerebro as cerebro
import tars_luces as luces
import tars_sistema as sistema
from tars_estado import (
    LOGGER,
    monitor,
    section,
    stats_lock,
    sys_stats,
    tars_config,
    theme,
    uuid_short,
)
from tars_ajustes import (
    ScreenShareDialog,
)


class DispositivosMixin:
    """Dispositivos y equipo: rendimiento y modo juego, medición Ctrl+F3, compartir pantalla, luces y recordatorios.

    Mezcla de TarsWindow: usa self.* de la ventana."""

    # ---------- rendimiento y modo juego ----------
    # Reposo: si nadie toca TARS y no está haciendo nada, el núcleo gira tan despacio (menos de 2 píxeles
    # por fotograma) que a 30 FPS se ve igual y gasta la mitad. «ausente»: nadie toca el PC hace rato.
    REST_AFTER, AWAY_AFTER = 6.0, 300.0
    REST_FPS = {"reposo": 30, "ausente": 12}
    _rest = None
    _last_touch = 0.0

    def wake_up(self):
        """Alguien usa TARS (ratón, teclado, voz) o cambió de estado: vuelve a sus FPS en el acto."""
        self._last_touch = time.monotonic()
        if self._rest is not None:
            self._rest = None
            self.apply_performance()

    def rest_tick(self, now=None, away_s=None):
        """Dos veces por segundo: ¿toca descansar?"""
        now = time.monotonic() if now is None else now
        core = self.core_widget
        busy = (self.state.state != "idle" or self.request_active or core.dragging or core.show_perf
                or core.transition > 0 or abs(core.spin_x) + abs(core.spin_y) > 0.05
                or bool(core.boost_until and time.monotonic() < core.boost_until))
        if busy or not section("performance").get("rest", True):
            self._last_touch, rest = now, None
        elif now - self._last_touch < self.REST_AFTER:
            rest = None
        else:
            rest = "reposo"
            if now - self._last_touch >= self.AWAY_AFTER:
                away_s = sistema.idle_seconds() if away_s is None else away_s
                rest = "ausente" if away_s >= self.AWAY_AFTER else "reposo"
        if rest != self._rest:
            self._rest = rest
            self.apply_performance()

    def apply_performance(self):
        """FPS objetivo según el modo: normal, juego o minimizado."""
        pf = section("performance")
        self.core_widget.show_perf = bool(pf.get("overlay", False))
        if self.core_widget.paused:
            # minimizado: solo procesar eventos (10 veces/s si el círculo de partida está a la vista,
            # para que voz y avisos respondan al momento)
            fps = 10 if getattr(self, "overlay_visible", lambda: False)() else 4
        elif self.game_active:
            fps = int(pf.get("game_fps", 12))
        else:
            fps = int(pf.get("fps", 60))
            cap = getattr(self, "adaptive_cap", None)
            if pf.get("adaptive", True) and cap:
                fps = min(fps, cap)                # el equipo no llega: se baja solo
            if not self.isActiveWindow():
                fps = min(fps, int(pf.get("bg_fps", 24)))   # TARS en segundo plano
            fps = min(fps, self.REST_FPS.get(self._rest, 60))
        fps = max(4, min(60, fps))
        if fps != getattr(self, "target_fps", None):
            self._fps_changed = time.monotonic()
        self.target_fps = fps
        interval = int(1000 / fps)
        if self.timer.interval() != interval or not self.timer.isActive():
            self.timer.start(interval)

    def adapt_fps(self):
        """Cada pocos segundos: si los FPS reales quedan muy por debajo del objetivo, baja el
        objetivo (mínimo 30) para que la animación sea estable; si sobra margen, lo sube."""
        pf = section("performance")
        if not pf.get("adaptive", True) or self.game_active or self.core_widget.paused or not self.isActiveWindow():
            return
        if self._rest is not None or time.monotonic() - getattr(self, "_fps_changed", 0.0) < 3:
            return                                 # en reposo va lento a propósito: no es que el equipo no llegue
        wanted = int(pf.get("fps", 60))
        cap = getattr(self, "adaptive_cap", None) or wanted
        real = self.core_widget.fps_smooth
        cost = sum(self.core_widget.perf_ms.values())         # ms de pintado del núcleo
        if real < cap * 0.82 and cap > 30:
            self.adaptive_cap = max(30, cap - 10)
        elif cap < wanted and real >= cap * 0.97 and cost < 1000.0 / (cap + 10) * 0.6:
            self.adaptive_cap = min(wanted, cap + 10)
        else:
            return
        LOGGER.info("FPS adaptativos: %s (reales %.0f, pintado %.1f ms)", self.adaptive_cap, real, cost)
        self.apply_performance()

    def _set_game(self, game):
        if game == self.game_active:
            return
        self.game_active = game
        self.core_widget.lite = bool(game)
        self.core_widget.game_label = (f"MODO JUEGO · {game}" if game and game != "manual"
                                       else "MODO JUEGO" if game else "")
        LOGGER.info("Modo juego %s", f"activado ({game})" if game else "desactivado")
        if not game and self.reminders.pending:
            QTimer.singleShot(2000, self.check_reminders)          # avisos guardados durante el juego
        self.apply_performance()

    def toggle_perf_recording(self):
        if not self.perf_rec.active:
            self.perf_rec.start()
            if not self.core_widget.show_perf:
                section("performance")["overlay"] = True
                self.apply_performance()
            self._system_line("● Grabando rendimiento. Prueba reposo, una conversación, la voz y un juego; "
                              "pulsa Ctrl+F3 para terminar.", "#7fd6ff")
            return
        path, summary = self.perf_rec.stop()
        if not summary:
            self._system_line("Medición vacía (graba al menos unos segundos).", "#ffaa33")
            return
        self._system_line("■ Medición de rendimiento:", "#7fd6ff")
        for line in sistema.PerfRecorder.describe(summary):
            self._system_line("  · " + line, self.DIM)
        if path:
            self._system_line(f"  CSV guardado en ~/.tars/{path.name}", self.DIM)

    def _perf_lines(self, snap):
        gpu = snap.get("gpu")
        lines = [f"FPS TARS {self.core_widget.fps_smooth:.0f} (objetivo {self.target_fps})   ·   CPU TARS "
                 f"{snap.get('proc_cpu', 0):.1f} %   ·   RAM TARS {snap.get('proc_mb', 0):.0f} MB   ·   "
                 f"hilos {snap.get('proc_threads', 0)}",
                 f"SISTEMA  CPU {snap.get('cpu', 0):.0f} %   ·   RAM {snap.get('ram', 0):.0f} %   ·   "
                 + (f"GPU {gpu['util']:.0f} %  VRAM {gpu['vram_used']:.0f}/{gpu['vram_total']:.0f} MB  {gpu['temp']:.0f} °C"
                    if gpu else "GPU sin datos (NVIDIA: pip install nvidia-ml-py)")]
        lines.append(f"TELEMETRÍA {snap.get('telemetry_cpu_ms', 0):.1f} ms CPU/s   ·   "
                     + (f"● GRABANDO {len(self.perf_rec.rows)} s (Ctrl+F3 para parar)" if self.perf_rec.active
                        else "Ctrl+F3: grabar medición (reposo / conversación / voz / juego)"))
        fs = snap.get("frame_stats")
        if self.game_active:
            lines.append(f"JUEGO {self.game_active}" + (
                f"   ·   FPS {fs['fps']:.0f}   ·   1 % low {fs['low1']:.0f}   ·   tirones {fs['stutters']}"
                if fs else "   ·   FPS: configura PresentMon en ⚙ AJUSTES → RENDIMIENTO"))
        return lines

    def memory_watch(self, snap, now=None):
        """Vigía de memoria: si la RAM de TARS sube más de 250 MB en un minuto, deja en tars.log QUÉ estaba
        pasando (juego, círculo, visión, voz, micrófono, monitores, módulos pesados). Sin datos privados.
        Sirve para encontrar la causa de los picos de ~1,2 GB que se vieron en partidas reales."""
        mb = float(snap.get("proc_mb") or 0.0)
        if mb <= 0:
            return
        now = time.monotonic() if now is None else now
        hist = getattr(self, "_mem_hist", None)
        if hist is None:
            hist = self._mem_hist = []
        hist.append((now, mb))
        while hist and now - hist[0][0] > 60:
            hist.pop(0)
        low = min(v for _t, v in hist)
        if mb - low < 250 or now - getattr(self, "_mem_warned", -1e9) < 600:
            return
        self._mem_warned = now
        import sys as _sys
        heavy = [m for m in ("torch", "kokoro", "faster_whisper", "ctranslate2", "onnxruntime") if m in _sys.modules]
        ctx = {"de": round(low), "a": round(mb), "juego": bool(self.game_active),
               "circulo": bool(getattr(self, "overlay_visible", lambda: False)()), "vision": self.watch_on(),
               "voz": getattr(self.voice_engine, "engine", None) if self.voice_engine is not None else None,
               "microfono": self.mic is not None, "pantallas": len(QApplication.screens() or []),
               "minimizada": self.isMinimized(), "pesados": heavy, "hilos": snap.get("proc_threads")}
        LOGGER.warning("Memoria: TARS subió de %s a %s MB en un minuto · %s", ctx["de"], ctx["a"], ctx)

    def _apply_snapshot(self):
        snap = monitor.snapshot()
        self._snap = snap
        with stats_lock:
            sys_stats["cpu"] = snap.get("cpu", 0.0)
            sys_stats["ram"] = snap.get("ram", 0.0)
        pf = section("performance")
        mode = pf.get("game_mode", "auto")
        self._set_game(None if mode == "off" else snap.get("game"))
        if hasattr(self, "game_update"):
            try:
                self.game_update(snap if mode != "off" else {})
            except Exception:
                LOGGER.exception("Modo partida")
        self.memory_watch(snap)
        if self.perf_rec.active:
            with stats_lock:
                lat = sys_stats.get("latency", 0)
            voice_busy = bool(self.audio.busy or (self.voice_engine is not None and self.voice_engine.busy))
            self.perf_rec.sample(snap, sistema.PerfRecorder.mode_for(self.state.state, self.game_active, voice_busy,
                                                                    self.request_active),
                                 fps_tars=self.core_widget.fps_smooth,
                                 paint_ms=sum(self.core_widget.perf_ms.values()), latency=lat)
        if self.core_widget.show_perf:
            self.core_widget.perf_lines = self._perf_lines(snap)
        for kind, data in monitor.pop_events():
            if kind == "perf_drop" and pf.get("alerts", True):
                text = (f"Caída de rendimiento en {data['game']}: {data['fps']:.0f} FPS frente a "
                        f"{data['baseline']:.0f} habituales (1 % low {data['low1']:.0f}). Causa probable: "
                        f"{data['cause']}.")
                self._system_line("▲ " + text, "#ffaa33")
                if pf.get("speak_alerts") and self._voice_on():
                    self.voice_tag = "alert"
                    self.voice_engine.submit(text, tag="alert")
            elif kind == "perf_error" and data not in self.perf_alerted:
                self.perf_alerted.add(data)
                self._system_line(f"PresentMon: {data}", "#ffaa33")

    # ---------- compartir pantalla ----------
    def screen_sources(self, text=""):
        """Pantallas y ventanas que se pueden enviar. La primera es la sugerida."""
        screens = QApplication.screens() or []
        mine = self.screen() or QApplication.primaryScreen()
        out = []
        for i, sc in enumerate(screens):
            g, dpr = sc.geometry(), sc.devicePixelRatio()
            label = (f"Pantalla {i + 1}" + (" (donde está TARS)" if sc is mine else "")
                     + f" · {round(g.width() * dpr)}×{round(g.height() * dpr)}")
            out.append({"kind": "screen", "index": i, "label": label, "mine": sc is mine})
        out.sort(key=lambda src: not src["mine"])
        try:
            wins = sistema.list_windows(exclude_pid=os.getpid())
        except Exception:
            LOGGER.exception("No se pudieron listar las ventanas")
            wins = []
        win_sources = [{"kind": "window", "label": f"Ventana: {w['title'][:60]}"
                        + (f" ({w['process']})" if w["process"] else ""), **w} for w in wins]
        if re.search(r"\bventana\b", text or "", re.I) and win_sources:
            return win_sources + out                # «analiza esta ventana»: la de debajo de TARS
        return out + win_sources

    def start_screen_share(self, text, on_done):
        sources = self.screen_sources(text)
        if not sources:
            on_done("text", None)
            return
        if not tars_config.get("screen_confirm", True):          # sin vista previa: directo
            self.grab_async(sources[0], lambda pix: on_done("send", self.encode_capture(pix)) if pix is not None
                            else on_done("text", None))
            return

        def done(kind, b64):
            self.share_dialog = None
            on_done(kind, b64)
        self.share_dialog = ScreenShareDialog(self, sources, done)
        self.share_dialog.open()
        self.share_dialog.recapture()

    def grab_async(self, source, callback, hide=()):
        """Oculta TARS (y el diálogo), espera al compositor SIN bloquear y captura.
        callback(QPixmap o None) se llama en el hilo de la interfaz."""
        hidden = [w for w in (self, *hide) if w is not None]
        prev = [(w, w.windowOpacity()) for w in hidden]
        for w in hidden:
            w.setWindowOpacity(0.0)

        def grab():
            pix = None
            try:
                pix = self._grab_source(source)
            except Exception:
                LOGGER.exception("Fallo al capturar la pantalla")
            finally:
                for w, op in prev:
                    w.setWindowOpacity(op)
            callback(pix if pix is not None and not pix.isNull() else None)
        QTimer.singleShot(180, grab)

    def _grab_source(self, source):
        screens = QApplication.screens() or [QApplication.primaryScreen()]
        if source.get("kind") == "screen":
            idx = source.get("index", 0)
            sc = screens[idx] if 0 <= idx < len(screens) else (self.screen() or screens[0])
            return sc.grabWindow(0)
        info = [(x.name(), x.geometry().getRect(), x.devicePixelRatio()) for x in screens]
        idx = sistema.match_screen(info, source.get("monitor"), source.get("monitor_rect"))
        sc = screens[idx] if idx is not None else (self.screen() or screens[0])
        full = sc.grabWindow(0)
        box = sistema.crop_box(source.get("rect"), source.get("monitor_rect"), full.width(), full.height())
        return full.copy(*box) if box else full

    def encode_capture(self, pix, max_side=1600, quality=80):
        """JPEG en base64 (≤1600 px). None si no hay imagen."""
        import base64
        from PyQt6.QtCore import QBuffer, QIODevice
        if pix is None or pix.isNull():
            return None
        if max(pix.width(), pix.height()) > max_side:
            pix = pix.scaled(max_side, max_side, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pix.save(buf, "JPG", int(quality))
        data = bytes(buf.data())
        LOGGER.info("Captura %sx%s (%s KB)", pix.width(), pix.height(), len(data) // 1024)
        return base64.b64encode(data).decode("ascii")

    def handle_local_command(self, text):
        """Órdenes que TARS resuelve sin consultar al modelo (ajustes por chat y luces).
        Devuelve True si las atendió."""
        if self.handle_chat_command(text):
            return True
        cmd = luces.parse_light_command(text, self.lights.scenes())
        if not cmd:
            return False
        self._write_cmd(None, text)
        if not section("lights").get("enabled"):
            reply = "El control de luces está desactivado. Actívalo en ⚙ AJUSTES → LUCES."
        elif cmd[0] == "scene":
            self.lights.apply_scene(cmd[1])
            reply = f"Activando la escena «{cmd[1]}»."
        elif cmd[0] == "unknown_scene":
            names = ", ".join(s["name"] for s in self.lights.scenes())
            reply = f"No tengo una escena «{cmd[1]}». Disponibles: {names}. Puedes crearla en ⚙ AJUSTES → LUCES."
        else:
            self.lights.power(cmd[0] == "on")
            reply = "Encendiendo las luces." if cmd[0] == "on" else "Apagando las luces."
        self._write_local_reply(reply)
        self.speak(reply, "local")
        return True

    # ---------- recordatorios de autocuidado ----------
    def check_reminders(self):
        for cid, card in list(self.cards.items()):         # avisos sin responder cuentan como ignorados
            if card["type"] == "remind" and time.monotonic() - card["at"] > 25 * 60:
                self.cards.pop(cid, None)
                self.reminders.ignored_once(card["kind"])
        due = self.reminders.tick(idle_s=self._snap.get("idle", 0.0), game_active=bool(self.game_active))
        name, _ = cerebro.active_profile(tars_config)
        for kind in due:
            text = self.reminders.message(kind, name)
            cid = "r" + uuid_short()
            self.cards[cid] = {"type": "remind", "kind": kind, "at": time.monotonic()}
            self._card("◇ " + text, [("Hecho", f"tars:rem-done:{cid}"), ("Posponer 10 min", f"tars:rem-snooze:{cid}")],
                       QColor(theme["primary"]).name())
            if section("wellbeing").get("voice") and not self.request_active:
                self.speak(text, "remind")
        if due:
            sb = self.chat_display.verticalScrollBar()
            sb.setValue(sb.maximum())
