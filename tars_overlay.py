"""TARS · modo partida: solo el círculo, flotando encima del juego.

Ventana diminuta, siempre visible, que NO recibe el ratón ni el teclado (los clics atraviesan
hasta el juego), no se activa nunca, no sale en la barra de tareas y no aparece en capturas
(así TARS no se ve a sí mismo al mirar la partida). Se dibuja a 20–30 FPS en ~120 px: su coste
es mínimo. La burbuja con el aviso se abre hacia el centro de la pantalla y se desvanece sola.
"""
from __future__ import annotations

import math
import random
import time

import numpy as np
from PyQt6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath, QPen, QRadialGradient, QBrush
from PyQt6.QtWidgets import QWidget

import tars_sistema as sistema
from tars_estado import LOGGER, theme
from tars_pintura import _cl, hexa, make_font


class GameOverlay(QWidget):
    BUBBLE_W = 340
    GAP = 12

    def __init__(self, size=120):
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                 | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus
                 | Qt.WindowType.NoDropShadowWindowHint)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setWindowTitle("TARS · partida")
        self.size_px = int(size)
        self.state = "idle"
        self.voice = 0.0
        self.text = ""
        self.text_start = 0.0
        self.text_secs = 7.0
        self.side = "left"                    # hacia dónde se abre la burbuja
        self.anchor = (0.955, 0.42)
        self.screen_rect = QRect()
        self._pos = None                      # posición actual (se desliza hacia la nueva)
        self._target = None
        self.exclude_capture = True
        self.opacity_idle = 0.88
        self._last = time.monotonic()
        self.t = 0.0
        self.fps = 0.0
        self._frames = 0
        self._fps_clock = time.monotonic()
        self._top_clock = 0.0
        self._paint_ms = 0.0
        rnd = random.Random(11)
        pts = []
        for _ in range(110):                 # nube de partículas en una esfera
            u, v = rnd.uniform(-1, 1), rnd.uniform(0, 2 * math.pi)
            r = rnd.uniform(0.55, 1.0) ** 0.5
            pts.append((r * math.sqrt(1 - u * u) * math.cos(v), r * math.sqrt(1 - u * u) * math.sin(v), r * u))
        self.P = np.array(pts, dtype=np.float32)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self._relayout()

    # ---------- control ----------
    def start(self):
        if not self.timer.isActive():
            self._last = time.monotonic()
            self.timer.start(33)
        if not self.isVisible():
            self.show()
            if self.exclude_capture:
                try:
                    sistema.exclude_from_capture(int(self.winId()))
                except Exception:
                    LOGGER.exception("No se pudo ocultar el círculo de las capturas")
            sistema.keep_on_top(int(self.winId()))

    def stop(self):
        self.timer.stop()
        self.hide()

    def set_size(self, size):
        size = max(70, min(220, int(size)))
        if size != self.size_px:
            self.size_px = size
            self._relayout()

    def place(self, screen_rect, anchor):
        """screen_rect: QRect lógico del monitor del juego; anchor: centro normalizado (x, y)."""
        self.screen_rect = QRect(screen_rect)
        self.anchor = anchor
        side = "right" if anchor[0] < 0.5 else "left"
        if side != self.side:
            self.side = side
            self._relayout()
        self._target = self._top_left_for(anchor)
        if self._pos is None or not self.isVisible():
            self._pos = QPointF(self._target)
            self.move(int(self._pos.x()), int(self._pos.y()))

    def say(self, text, secs=None):
        self.text = str(text or "").strip()
        self.text_start = time.monotonic()
        words = len(self.text.split())
        self.text_secs = secs or max(5.0, min(12.0, 2.5 + words * 0.42))
        self.update()

    def set_state(self, state, voice=0.0):
        self.state = state or "idle"
        self.voice = max(0.0, min(1.0, float(voice or 0.0)))

    # ---------- geometría ----------
    def _relayout(self):
        d = self.size_px
        self._bubble_h = int(d * 0.9)
        self.resize(d + self.GAP + self.BUBBLE_W, max(d, self._bubble_h))
        cy = self.height() / 2
        cx = d / 2 if self.side == "right" else self.width() - d / 2
        self._center = QPointF(cx, cy)

    def _top_left_for(self, anchor):
        r = self.screen_rect
        if r.isNull():
            return QPointF(0, 0)
        ax, ay = r.x() + anchor[0] * r.width(), r.y() + anchor[1] * r.height()
        half = self.size_px / 2 + 2                  # el círculo nunca se sale del monitor
        ax = max(r.x() + half, min(ax, r.x() + r.width() - half))
        ay = max(r.y() + self.height() / 2 + 2, min(ay, r.y() + r.height() - self.height() / 2 - 2))
        return QPointF(ax - self._center.x(), ay - self._center.y())

    # ---------- animación ----------
    def _tick(self):
        now = time.monotonic()
        dt = min(0.1, now - self._last)
        self._last = now
        self.t += dt
        if self._target is not None and self._pos is not None:
            k = min(1.0, dt * 5.0)                   # se desliza suavemente a su nuevo sitio
            nx = self._pos.x() + (self._target.x() - self._pos.x()) * k
            ny = self._pos.y() + (self._target.y() - self._pos.y()) * k
            if abs(nx - self._pos.x()) + abs(ny - self._pos.y()) > 0.3:
                self._pos = QPointF(nx, ny)
                self.move(int(round(nx)), int(round(ny)))
        self._top_clock += dt
        if self._top_clock > 3.0:
            self._top_clock = 0.0
            sistema.keep_on_top(int(self.winId()))
        busy = self.text or self.state != "idle"
        want = 33 if busy else 50                    # 30 FPS con algo que contar, 20 en reposo
        if self.timer.interval() != want:
            self.timer.setInterval(want)
        self._frames += 1
        if now - self._fps_clock >= 1.0:
            self.fps = self._frames / (now - self._fps_clock)
            self._frames, self._fps_clock = 0, now
        self.update()

    def _text_alpha(self):
        if not self.text:
            return 0.0
        age = time.monotonic() - self.text_start
        if age > self.text_secs:
            self.text = ""
            return 0.0
        return min(1.0, age / 0.25) * min(1.0, (self.text_secs - age) / 0.6)

    # ---------- dibujo ----------
    def paintEvent(self, _e):
        t0 = time.perf_counter()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        ta = self._text_alpha()
        active = self.state != "idle" or ta > 0
        p.setOpacity(1.0 if active else self.opacity_idle)
        self._paint_core(p)
        if ta > 0:
            p.setOpacity(ta)
            self._paint_bubble(p)
        p.end()
        self._paint_ms += ((time.perf_counter() - t0) * 1000 - self._paint_ms) * 0.1

    def _paint_core(self, p):
        d = self.size_px
        c = self._center
        r = d * 0.42
        t = self.t
        prim = QColor(theme["primary"])
        acc = QColor(theme["accent"])
        speaking = self.state in ("speaking", "error")
        tint = acc if speaking or self.state == "listening" else prim
        pulse = 1.0 + self.voice * 0.35 + (0.06 * math.sin(t * 6) if self.state == "thinking" else 0.0)
        # fondo oscuro suave: se lee igual sobre escenas claras
        # (medido en capturas reales: sobre escenas muy claras hacía falta más contraste)
        bg = QRadialGradient(c, r * 1.2)
        bg.setColorAt(0.0, QColor(2, 4, 8, 205))
        bg.setColorAt(0.8, QColor(2, 4, 8, 175))
        bg.setColorAt(1.0, QColor(2, 4, 8, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(bg))
        p.drawEllipse(c, r * 1.18, r * 1.18)
        # halo central que late con la voz
        g = QRadialGradient(c, r * 0.62 * pulse)
        gc = QColor(tint)
        gc.setAlpha(_cl(120 + 100 * self.voice))
        g.setColorAt(0.0, gc)
        gc2 = QColor(tint)
        gc2.setAlpha(0)
        g.setColorAt(1.0, gc2)
        p.setBrush(QBrush(g))
        p.drawEllipse(c, r * 0.62 * pulse, r * 0.62 * pulse)
        # nube de partículas que gira (proyección 3D con NumPy)
        ay, ax = t * 0.7, 0.35 + 0.15 * math.sin(t * 0.4)
        cy_, sy_ = math.cos(ay), math.sin(ay)
        cx_, sx_ = math.cos(ax), math.sin(ax)
        P = self.P
        x = P[:, 0] * cy_ + P[:, 2] * sy_
        z = -P[:, 0] * sy_ + P[:, 2] * cy_
        y = P[:, 1] * cx_ - z * sx_
        z = P[:, 1] * sx_ + z * cx_
        depth = (z + 1.0) * 0.5
        sx = c.x() + x * r * 0.78 * pulse
        sy = c.y() + y * r * 0.78 * pulse
        order = np.argsort(depth)
        for lvl in (0, 1, 2):                         # 3 tamaños por profundidad: 3 llamadas
            sel = order[(depth[order] >= lvl / 3) & (depth[order] < (lvl + 1) / 3 + (1 if lvl == 2 else 0))]
            if not len(sel):
                continue
            pc = QColor(tint)
            pc.setAlpha(70 + 70 * lvl)
            p.setPen(QPen(pc, 1.2 + lvl * 0.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPoints([QPointF(a, b) for a, b in zip(sx[sel].tolist(), sy[sel].tolist())])
        # anillo con arcos que giran (más deprisa pensando)
        spin = t * (140 if self.state == "thinking" else 40)
        p.setBrush(Qt.BrushStyle.NoBrush)
        rc = QColor(prim)
        rc.setAlpha(150)
        p.setPen(QPen(rc, 1.2))
        p.drawEllipse(c, r, r)
        ac = QColor(tint)
        ac.setAlpha(230)
        pen = QPen(ac, max(2.0, d * 0.022))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        box = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
        for k in range(3):
            p.drawArc(box, int((-spin + k * 120) * 16), int(48 * 16))
        if self.state == "listening":                  # escuchando: onda que se expande
            w = (t * 1.6) % 1.0
            lc = QColor(acc)
            lc.setAlpha(_cl(200 * (1 - w)))
            p.setPen(QPen(lc, 1.5))
            p.drawEllipse(c, r * (1.0 + 0.25 * w), r * (1.0 + 0.25 * w))

    def _paint_bubble(self, p):
        d = self.size_px
        bw = self.BUBBLE_W
        x0 = d + self.GAP if self.side == "right" else 0
        font = make_font(theme["font_sys"], 10.5, True, 0.6)
        p.setFont(font)
        fm = QFontMetricsF(font)
        inner = QRectF(0, 0, bw - 28, 400)
        br = fm.boundingRect(inner, int(Qt.TextFlag.TextWordWrap), self.text)
        h = min(self.height() - 4, br.height() + 34)
        w = min(bw, max(140.0, br.width() + 30))
        if self.side == "left":
            x0 = bw - w
        y0 = (self.height() - h) / 2
        rect = QRectF(x0, y0, w, h)
        path = QPainterPath()
        path.addRoundedRect(rect, 12, 12)
        p.setPen(QPen(hexa(theme["primary"], 170), 1.3))
        p.setBrush(QColor(4, 6, 10, 215))
        p.drawPath(path)
        p.setPen(hexa(theme["accent"], 230))
        p.setFont(make_font(theme["font_mono"], 7.5, True, 1.5))
        p.drawText(QPointF(rect.left() + 14, rect.top() + 15), "TARS")
        p.setFont(font)
        p.setPen(QColor(235, 240, 245))
        p.drawText(rect.adjusted(14, 20, -14, -8), int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignVCenter),
                   self.text)
