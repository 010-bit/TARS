"""TARS · sala de control: los módulos de TARS como sistemas de una nave, en una ventana aparte.

Se abre con «sala de control» en el chat o con F6. Solo lee el estado (no cambia nada) y solo se
actualiza mientras está abierta. Usa los colores y las fuentes del tema activo. Nunca muestra la
dirección del servidor, el modelo ni las claves.
"""
from __future__ import annotations

import math
import time

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QDialog

import tars_acciones as acciones
import tars_cerebro as cerebro
from tars_estado import ANIM, DATA_DIR, LOGGER, history, memory_store, monitor, section, tars_config, theme

OK, ACTIVE, WARN, OFF, ERROR = "ok", "activo", "aviso", "apagado", "error"
STATE_LABEL = {OK: "NOMINAL", ACTIVE: "ACTIVO", WARN: "ATENCIÓN", OFF: "APAGADO", ERROR: "FALLO"}
_STARTED = time.monotonic()
_audit_cache = {"mtime": None, "total": 0, "blocked": 0}


def _audit_counts():
    """Acciones registradas y bloqueos (se recuenta solo si el archivo cambió)."""
    path = DATA_DIR / "acciones.log"
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return 0, 0
    if mtime != _audit_cache["mtime"]:
        total = blocked = 0
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    total += 1
                    if "bloqueada por seguridad" in line:
                        blocked += 1
        except OSError:
            pass
        _audit_cache.update(mtime=mtime, total=total, blocked=blocked)
    return _audit_cache["total"], _audit_cache["blocked"]


def _tile(name, state, lines, level=None):
    return {"name": name, "state": state, "lines": [str(x) for x in lines if x][:3], "level": level}


def systems(win):
    """Estado de cada sistema: [{"name", "state", "lines", "level"}]. Nunca lanza excepciones."""
    snap = monitor.snapshot()
    out = []

    def add(name, fn):
        try:
            out.append(fn())
        except Exception:
            LOGGER.exception("Sala de control: no se pudo leer %s", name)
            out.append(_tile(name, ERROR, ["No se pudo leer su estado"]))

    def brain():
        link, lat = win.core_widget.link
        busy = "Respondiendo ahora" if win.request_active else "En espera de órdenes"
        if not cerebro.connection_configured() or link == "unset":
            return _tile("CEREBRO", OFF, ["Sin configurar", "⚙ AJUSTES → CONEXIÓN"])
        if link == "down":
            return _tile("CEREBRO", ERROR, ["Sin enlace con el servidor de modelos", busy])
        state = WARN if link == "slow" else (ACTIVE if win.request_active else OK)
        return _tile("CEREBRO", state, [f"Enlace {'lento' if link == 'slow' else 'estable'} · {int(lat)} ms", busy],
                     min(1.0, float(lat) / 3000.0))

    def voice():
        eng = win.voice_engine
        if eng is None:
            return _tile("VOZ", OFF, [win.voice_status or "Sin configurar"])
        if win.audio.busy:
            return _tile("VOZ", ACTIVE, [eng.describe(), "Hablando"], 1.0)
        on = bool(tars_config.get("voice", True))
        return _tile("VOZ", OK if on else OFF, [eng.describe(), "Lista" if on else "Silenciada por ti"])

    def mic():
        if win.mic is None:
            st = getattr(win, "mic_state", None)
            return _tile("MICRÓFONO", ERROR if st and not st[0] else OFF, [st[1] if st and not st[0] else "Desactivado"])
        if win.mic.recording:
            return _tile("MICRÓFONO", ACTIVE, ["Escuchando", "Suelta F4 para enviar"], min(1.0, win.mic.level))
        return _tile("MICRÓFONO", OK, ["Listo", "F4 o Ctrl+Alt+T para hablar"])

    def vision():
        w = win.watch_cfg()
        if not tars_config.get("allow_screen", True):
            return _tile("VISIÓN", OFF, ["Bloqueada por ti", "No se envía ninguna captura"])
        if win.watch_on():
            return _tile("VISIÓN", ACTIVE, [f"Mirando la pantalla cada {int(w.get('check_s', 20))} s",
                                            "Las capturas no se guardan"])
        return _tile("VISIÓN", OFF, ["En reposo", "Solo mira si se lo pides"])

    def coach():
        cfg = win.game_cfg()
        s = win.game_session
        if s is not None:
            return _tile("COPILOTO", ACTIVE, [f"En partida: {s.name}", f"{len(s.tips)} avisos · {s.errors} fallos"])
        if not cfg.get("coach", True):
            return _tile("COPILOTO", OFF, ["Desactivado", "«activa el copiloto»"])
        if cfg.get("consent") is None:
            return _tile("COPILOTO", WARN, ["Pendiente de tu permiso", "Lo pedirá en la próxima partida"])
        if not win.coach_allowed():
            return _tile("COPILOTO", OFF, ["Sin permiso para mirar la partida"])
        return _tile("COPILOTO", OK, ["Listo", "Se activa al abrir un juego"])

    def memory():
        mem = section("memory")
        n = len(memory_store.items())
        if not mem.get("enabled", True):
            return _tile("MEMORIA", OFF, ["Desactivada", f"{n} recuerdos guardados"])
        return _tile("MEMORIA", OK, [f"{n} recuerdos guardados", f"{len(history.messages())} mensajes en esta charla"])

    def actions():
        if not tars_config.get("actions_enabled", True):
            return _tile("ACCIONES", OFF, ["Desactivadas"])
        perms = acciones.permissions_of(tars_config)
        allow = sum(1 for v in perms.values() if v == "permitir")
        block = sum(1 for v in perms.values() if v == "bloquear")
        pending = len(win.pending_actions())
        log = list(getattr(win, "_action_log", []))
        last = f"Última: {log[-1]['what'][:34]}" if log else "Sin acciones en esta sesión"
        return _tile("ACCIONES", WARN if pending else OK,
                     [f"{pending} esperando tu respuesta" if pending else
                      f"{allow} tipos permitidos · {block} bloqueados", last])

    def security():
        total, blocked = _audit_counts()
        return _tile("SEGURIDAD", OK, [f"{total} acciones en el registro", f"{blocked} bloqueadas por seguridad",
                                       "Comandos destructivos: vetados"])

    def lights():
        cfg = section("lights")
        n = len(win.lights.devices())
        if not cfg.get("enabled") or not n:
            return _tile("LUCES", OFF, ["Sin dispositivos" if not n else "Desactivadas"])
        return _tile("LUCES", OK, [f"{n} dispositivo(s)", f"Escena: {win.lights.user_scene or 'automática'}"])

    def perf():
        cpu, mb = float(snap.get("proc_cpu") or 0), float(snap.get("proc_mb") or 0)
        thr = int(snap.get("proc_threads") or 0)
        return _tile("RENDIMIENTO", WARN if cpu > 15 else OK,
                     [f"TARS: CPU {cpu:.1f} % · RAM {mb:.0f} MB", f"{ANIM.get('fps', 0):.0f} FPS · {thr} hilos"],
                     min(1.0, cpu / 25.0))

    def machine():
        cpu, ram = float(snap.get("cpu") or 0), float(snap.get("ram") or 0)
        g = snap.get("gpu") or {}
        gline = ""
        if g:
            temp = g.get("temp")
            gline = f"GPU {float(g.get('util') or 0):.0f} %" + (f" · {float(temp):.0f} °C" if temp else "")
        game = snap.get("game")
        return _tile("EQUIPO", WARN if ram > 92 or cpu > 95 else OK,
                     [f"CPU {cpu:.0f} % · RAM {ram:.0f} %", gline, f"Juego: {game}" if game else ""],
                     min(1.0, max(cpu, ram) / 100.0))

    def core():
        mins = (time.monotonic() - _STARTED) / 60.0
        up = f"{mins:.0f} min" if mins < 90 else f"{mins / 60:.1f} h"
        return _tile("NÚCLEO", OK, [f"TARS OS {cerebro.VERSION}", f"Sesión: {up}",
                                    theme["name"].split(":")[-1].split("·")[0].strip().title()])

    for name, fn in (("CEREBRO", brain), ("VOZ", voice), ("MICRÓFONO", mic), ("VISIÓN", vision),
                     ("COPILOTO", coach), ("MEMORIA", memory), ("ACCIONES", actions), ("SEGURIDAD", security),
                     ("LUCES", lights), ("RENDIMIENTO", perf), ("EQUIPO", machine), ("NÚCLEO", core)):
        add(name, fn)
    return out


class ControlRoom(QDialog):
    """Ventana de la sala de control (no modal). Se repinta dos veces por segundo solo si está visible."""
    COLS = 4

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("TARS · Sala de control")
        self.setModal(False)
        self.resize(940, 600)
        self.setMinimumSize(640, 420)
        self.tiles = []
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)

    def showEvent(self, e):
        self.refresh()
        self.timer.start(500)
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def refresh(self):
        self.tiles = systems(self.win)
        self.update()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Escape, Qt.Key.Key_F6):
            self.close()
        else:
            super().keyPressEvent(e)

    @staticmethod
    def _state_color(state, prim, acc):
        if state == ERROR:
            return QColor("#ff4d4d")
        if state == WARN:
            return QColor("#ffb347")
        if state == OFF:
            c = QColor(prim)
            c.setAlpha(70)
            return c
        return QColor(acc if state == ACTIVE else prim)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        prim, acc, text = QColor(theme["primary"]), QColor(theme["accent"]), QColor(theme["text"])
        border = QColor(theme["border"])
        p.fillRect(self.rect(), QColor(5, 7, 11))
        t = time.monotonic()
        # rejilla de fondo, muy tenue
        grid = QColor(prim)
        grid.setAlpha(10)
        p.setPen(QPen(grid, 1))
        for x in range(0, w, 40):
            p.drawLine(x, 0, x, h)
        for y in range(0, h, 40):
            p.drawLine(0, y, w, y)
        # cabecera
        sys_font, mono = theme.get("font_sys", "Segoe UI"), theme.get("font_mono", "Consolas")
        p.setPen(prim)
        f = QFont(sys_font, 15)
        f.setBold(True)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3)
        p.setFont(f)
        p.drawText(QRectF(28, 16, w - 56, 34), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "SALA DE CONTROL")
        states = [x["state"] for x in self.tiles]
        bad = states.count(ERROR)
        warn = states.count(WARN)
        resume = (f"{bad} FALLO(S)" if bad else f"{warn} EN ATENCIÓN" if warn else "TODOS LOS SISTEMAS NOMINALES")
        dim = QColor(text)
        dim.setAlpha(150)
        p.setPen(QColor("#ff4d4d") if bad else QColor("#ffb347") if warn else dim)
        p.setFont(QFont(mono, 9))
        p.drawText(QRectF(28, 16, w - 56, 34), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   resume + time.strftime("  ·  %H:%M:%S"))
        line = QColor(border)
        line.setAlpha(120)
        p.setPen(QPen(line, 1))
        p.drawLine(QPointF(28, 56), QPointF(w - 28, 56))
        # baldosas
        n = len(self.tiles)
        if not n:
            p.end()
            return
        cols = self.COLS if w >= 820 else 3 if w >= 620 else 2
        rows = math.ceil(n / cols)
        gap = 14
        tw = (w - 56 - gap * (cols - 1)) / cols
        th = (h - 72 - 46 - gap * (rows - 1)) / rows
        for i, tile in enumerate(self.tiles):
            r = QRectF(28 + (i % cols) * (tw + gap), 72 + (i // cols) * (th + gap), tw, th)
            col = self._state_color(tile["state"], prim, acc)
            off = tile["state"] == OFF
            bg = QColor(theme["panel_bg"])
            bg.setAlpha(150 if off else 205)
            edge = QColor(col if tile["state"] in (ERROR, WARN, ACTIVE) else border)
            edge.setAlpha(60 if off else 150)
            p.setPen(QPen(edge, 1.2))
            p.setBrush(bg)
            p.drawRoundedRect(r, 8, 8)
            # esquinas de «holograma»
            p.setPen(QPen(col, 1.6))
            k = 10
            for (x0, y0, dx, dy) in ((r.left(), r.top(), 1, 1), (r.right(), r.bottom(), -1, -1)):
                p.drawLine(QPointF(x0, y0 + dy * k), QPointF(x0, y0))
                p.drawLine(QPointF(x0, y0), QPointF(x0 + dx * k, y0))
            # piloto de estado (late si está activo)
            led = QColor(col)
            if tile["state"] == ACTIVE:
                led.setAlpha(int(150 + 105 * (0.5 + 0.5 * math.sin(t * 5.0))))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(led)
            p.drawEllipse(QPointF(r.left() + 18, r.top() + 21), 4.5, 4.5)
            # nombre y estado
            name_c = QColor(prim)
            name_c.setAlpha(120 if off else 255)
            p.setPen(name_c)
            f = QFont(sys_font, 10)
            f.setBold(True)
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
            p.setFont(f)
            p.drawText(QRectF(r.left() + 32, r.top() + 8, tw - 44, 26),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, tile["name"])
            p.setPen(col)
            p.setFont(QFont(mono, 7))
            p.drawText(QRectF(r.left() + 12, r.top() + 8, tw - 24, 26),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, STATE_LABEL[tile["state"]])
            # detalle
            body = QColor(text)
            body.setAlpha(110 if off else 215)
            p.setPen(body)
            p.setFont(QFont(mono, 8))
            y = r.top() + 40
            for ln in tile["lines"]:
                p.drawText(QRectF(r.left() + 14, y, tw - 28, 18),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           p.fontMetrics().elidedText(ln, Qt.TextElideMode.ElideRight, int(tw - 28)))
                y += 18
            # barra de nivel
            if tile.get("level") is not None and th > 96:
                bar = QRectF(r.left() + 14, r.bottom() - 14, tw - 28, 3)
                track = QColor(prim)
                track.setAlpha(36)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(track)
                p.drawRoundedRect(bar, 1.5, 1.5)
                p.setBrush(col)
                p.drawRoundedRect(QRectF(bar.left(), bar.top(), bar.width() * max(0.0, min(1.0, tile["level"])), 3),
                                  1.5, 1.5)
        # pie
        p.setPen(dim)
        p.setFont(QFont(mono, 8))
        p.drawText(QRectF(28, h - 34, w - 56, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "Solo lectura · F6 o Esc para cerrar · no muestra el servidor, el modelo ni las claves")
        p.end()
