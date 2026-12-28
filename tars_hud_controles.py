"""Controles del HUD: paneles, barras, botones y marco de entrada (con su caché de pintado).

Separado de tars_hud.py en la 1.9.0 sin cambiar el aspecto: el núcleo 3D sigue en tars_hud.py."""
import math
import time
import random
import datetime
import threading
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout,
                             QLineEdit, QPushButton)
from PyQt6.QtCore import Qt, QPointF, QRectF, QLineF
from PyQt6.QtGui import (QPainter, QColor, QPen, QBrush, QPolygonF, QPixmap, QRadialGradient, QLinearGradient, QConicalGradient, QPainterPath,
                         QFontMetricsF, QRegion, QImage)
import numpy as np

from tars_estado import (
    LOGGER,
    ANIM,
    UI_SCALE,
    comfort_on,
    core_style,
    fx_on,
    spin_factor,
    sys_stats,
    theme,
    vis,
)
from tars_pintura import (
    SkinOutline,
    _cl,
    arc,
    bead_sprite,
    chamfer_path,
    col,
    get_weave,
    glow_stroke,
    hexa,
    lerp_col,
    line,
    make_font,
    paint_skin,
    rounded_path,
    scan_pattern,
)
from tars_escenas import (
    BG,
    BUILDERS,
    PLUS,
    SCENES,
)
from tars_ajustes import (
    link_label,
)


# ==================== CACHÉ DE PINTADO DEL HUD ====================
def theme_signature():
    b = theme["border"]
    return (theme["style"], theme["primary"], theme["accent"], theme.get("text"),
            b.name(QColor.NameFormat.HexArgb) if isinstance(b, QColor) else str(b),
            theme["font_sys"], theme["font_mono"], UI_SCALE[0])


def bg_dim():
    """Atenuación del fondo (0-100): la que elegiste en ⚙ AJUSTES o la propia del tema, la mayor."""
    try:
        return max(float(vis("bg_dim")), float(theme.get("bg_dim", 0)))
    except (TypeError, ValueError):
        return vis("bg_dim")


class CachedChrome:
    """Mezcla para widgets del HUD: el marco se dibuja en dos capas.

    • Base (lo caro: degradados, brillos, bordes, textos): se guarda en un pixmap y solo se
      rehace cuando cambia algo que se ve (tamaño, tema, valor, ratón…). Los temas que «respiran»
      (carbono, simbionte) la rehacen a pocos FPS (BASE_FPS).
    • Animación (reflejos, escáner, parpadeos): primitivas baratas que se pintan encima en cada
      repintado, solo en la zona del marco y como mucho a «FPS de los paneles».
    Así el widget se mueve igual de fluido pero cuesta una fracción. Las subclases implementan
    _paint_chrome(p, t) (base) y, si tienen, _paint_overlay(p, t) y overlay_region()."""
    _cc_key = None
    _cc_pix = None
    _cc_offset = 0.0
    _cc_base_tq = None
    _cc_beat = None
    _cc_fresh = False
    _cc_ov_clock = 0.0
    _cc_layer = None               # capa de GPU que pinta los reflejos (ver tars_hud.OverlayGL)
    BASE_FPS = {}                  # estilo → FPS a los que se rehace la base (0 = estática)
    OVERLAY_FPS = {}               # estilo → FPS de la capa animada (0 = sin animación)

    def chrome_state(self):
        return ()

    def chrome_opacity(self):
        return 1.0

    def chrome_fps(self):
        """FPS a los que se rehace la base (0 = solo cuando cambia algo)."""
        fps = self.BASE_FPS.get(theme["style"], 0)
        return min(fps, max(1, vis("panel_fps"))) if fps else 0

    def overlay_fps(self):
        fps = self.OVERLAY_FPS.get(theme["style"], 0)
        return min(fps, max(1, vis("panel_fps"))) if fps and fx_on() else 0

    def overlay_region(self):
        return QRegion(self.rect())

    def _paint_overlay(self, p, t):
        pass

    def overlay_in_layer(self):
        return self._cc_layer is not None and self._cc_layer.ready

    def _base_tq(self):
        fps = self.chrome_fps()
        return (math.floor(ANIM["t"] * fps + self._cc_offset), fps) if fps else (0, 0)

    def tick_chrome(self, dt):
        """Llamado en cada fotograma: repinta solo cuando toca (base o capa animada)."""
        if not self.isVisible():
            return
        tq, fps = self._base_tq()
        if self.overlay_in_layer() and fps:
            # Con la GPU, cada repintado de un control sube a la gráfica casi toda la ventana. Las bases que
            # «respiran» se preparan por turnos (sin tirones) y se enseñan todas en el mismo fotograma.
            if tq != self._cc_base_tq:
                self._cc_base_tq = tq
                self._build_base()
                self._cc_fresh = True
            beat = math.floor(ANIM["t"] * fps)
            if beat != self._cc_beat:
                self._cc_beat = beat
                if self._cc_fresh:
                    self._cc_fresh = False
                    self.update()
            return
        if tq != self._cc_base_tq:
            self._cc_base_tq = tq
            self.update()
            self._cc_ov_clock = 0.0
            return
        ofps = 0 if self.overlay_in_layer() else self.overlay_fps()
        if ofps:
            self._cc_ov_clock += dt
            if self._cc_ov_clock >= 1.0 / ofps:
                self._cc_ov_clock = 0.0
                self.update(self.overlay_region())

    def _build_base(self):
        """Rehace la base guardada si cambió algo de lo que se ve."""
        w, h = self.width(), self.height()
        if w < 2 or h < 2:
            return
        tq, fps = self._base_tq()
        dpr = self.devicePixelRatioF()
        key = (w, h, dpr, theme_signature(), comfort_on(), fx_on(), tq) + tuple(self.chrome_state())
        if key != self._cc_key or self._cc_pix is None:
            pm = QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.GlobalColor.transparent)
            q = QPainter(pm)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            self._paint_chrome(q, (tq - self._cc_offset) / fps if fps else 0.0)
            q.end()
            self._cc_key, self._cc_pix = key, pm

    def paintEvent(self, event):
        if self.width() < 2 or self.height() < 2:
            return
        self._build_base()
        p = QPainter(self)
        op = self.chrome_opacity()
        if op < 0.999:
            p.setOpacity(op)
        p.drawPixmap(0, 0, self._cc_pix)
        if not self.overlay_in_layer() and self.overlay_fps():
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            self._paint_overlay(p, ANIM["t"])


# ==================== PANEL HUD ====================
class HUDPanel(CachedChrome, QWidget):
    TITLE_H = 48               # zona del título: clic para plegar / desplegar
    BASE_FPS = {"forged": 6, "neural": 4}
    OVERLAY_FPS = {"glass": 30, "forged": 12, "led": 30, "neural": 30}

    def __init__(self, title, parent=None, key=None, on_toggle=None):
        super().__init__(parent)
        self.title = title
        self.key = key or title
        self.on_toggle = on_toggle          # callback(panel) al pulsar el título
        self.collapsed = False
        self.phase = random.uniform(0, 6.28)
        self._cc_offset = random.random()
        self.vbox = QVBoxLayout(self)
        self.vbox.setContentsMargins(22, 54, 22, 22)
        self.vbox.setSpacing(9)
        self._skin = SkinOutline()
        self.setToolTip("Clic en el título para plegar o desplegar")

    def chrome_state(self):
        return (self.title, self.collapsed)

    def chrome_opacity(self):
        return vis("panel_opacity") / 100.0

    def tick(self, dt):
        self.tick_chrome(dt)

    def overlay_region(self):
        """Solo el marco y el título: el contenido (p. ej. el chat) no se repinta por la animación."""
        full = QRegion(self.rect())
        w, h = self.width(), self.height()
        if self.collapsed or w < 90 or h < 110:
            return full
        return full.subtracted(QRegion(26, 50, w - 52, h - 76))

    def _paint_overlay(self, p, t):
        t = t + self.phase
        r = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        style = theme["style"]
        p.save()
        p.setClipRegion(self.overlay_region())
        if style == "glass":
            path = rounded_path(r, 18)
            p.save()                                        # reflejo que barre en diagonal
            p.setClipPath(path, Qt.ClipOperation.IntersectClip)
            bx = r.left() + ((t * 0.16) % 1.6 - 0.3) * r.width()
            p.translate(bx, r.center().y())
            p.rotate(20)
            sg = QLinearGradient(-60, 0, 60, 0)
            sg.setColorAt(0.0, QColor(255, 255, 255, 0))
            sg.setColorAt(0.5, QColor(255, 255, 255, 52))
            sg.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.fillRect(QRectF(-60, -r.height(), 120, 2 * r.height()), QBrush(sg))
            p.restore()
            wave = QPainterPath()                           # onda líquida inferior que ondula
            y0 = r.bottom() - 16
            a = 6 * math.sin(t * 1.1)
            wave.moveTo(r.left() + 18, y0)
            wave.cubicTo(r.left() + r.width() * 0.30, y0 - 7 + a, r.left() + r.width() * 0.60, y0 + 6 - a,
                         r.right() - 18, y0 - 3)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 125), 1.6))
            p.drawPath(wave)
        elif style == "led":
            path = chamfer_path(r, 18, (0, 1, 0, 1))
            p.save()                                        # línea de escáner
            p.setClipPath(path, Qt.ClipOperation.IntersectClip)
            sy = r.top() + ((t * 0.28) % 1.0) * r.height()
            sg = QLinearGradient(0, sy - 18, 0, sy + 2)
            sg.setColorAt(0.0, QColor(0, 229, 255, 0))
            sg.setColorAt(1.0, QColor(0, 229, 255, 70))
            p.fillRect(QRectF(r.left(), sy - 18, r.width(), 20), QBrush(sg))
            p.setPen(QPen(QColor(0, 229, 255, 150), 1))
            line(p, r.left(), sy + 2, r.right(), sy + 2)
            p.restore()
            p.setPen(Qt.PenStyle.NoPen)                     # cuadros de estado parpadeantes
            for i in range(3):
                on = math.sin(t * (3 + i) + i) > -0.2
                p.setBrush(QColor(255, 47, 179, 220) if on else QColor(60, 20, 50, 160))
                p.drawRect(QRectF(r.right() - 58 + i * 12, r.top() + 14, 7, 7))
            p.setFont(make_font(theme["font_mono"], 7, True, 1.2))
            p.setPen(hexa(theme["primary"], 120))
            code = "SEC.%03X // %s" % (sum(map(ord, self.title)) % 0xFFF, "ONLINE" if int(t * 2) % 7 else "SYNC")
            p.drawText(QRectF(r.left(), r.bottom() - 16, r.width() - 30, 12),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, code)
            if math.sin(t * 3.1 + self.phase * 7) > 0.985:      # glitch del título
                p.setFont(make_font(theme["font_sys"], 10, True, 2.0))
                x, y = r.left() + 18, r.top() + 27
                p.setPen(QColor(255, 0, 170, 200))
                p.drawText(QPointF(x + 2, y), self.title)
                p.setPen(QColor(0, 255, 255, 200))
                p.drawText(QPointF(x - 2, y + 1), self.title)
        elif style == "neural":
            path = self._skin.path(r, 18, t, amp=1.3, phase=self.phase)
            p.setPen(Qt.PenStyle.NoPen)                     # reflejo líquido que recorre el contorno
            for k in range(9):
                pt = path.pointAtPercent((t * 0.045 - k * 0.005) % 1.0)
                rad = 6.5 - k * 0.6
                rg = QRadialGradient(pt, rad * 2.0)
                rg.setColorAt(0.0, QColor(255, 255, 255, _cl(190 - k * 21)))
                rg.setColorAt(1.0, QColor(180, 160, 255, 0))
                p.setBrush(QBrush(rg))
                p.drawEllipse(pt, rad * 2.0, rad * 2.0)
        if style != "led":                                  # punto de estado que late
            blink = 0.5 + 0.5 * math.sin(t * 4)
            p.setPen(Qt.PenStyle.NoPen)
            dot = QColor(theme["accent"])
            dot.setAlpha(_cl(90 + 165 * blink))
            p.setBrush(dot)
            p.drawEllipse(QPointF(r.right() - 22, r.top() + 22), 3.2, 3.2)
        p.restore()

    def set_collapsed(self, on):
        """Plegado: solo se ve la barra del título; el contenido se oculta (no se borra)."""
        self.collapsed = bool(on)
        for i in range(self.vbox.count()):
            item = self.vbox.itemAt(i)
            wdg = item.widget()
            if wdg is not None:
                wdg.setVisible(not self.collapsed)
            lay = item.layout()
            if lay is not None:
                for j in range(lay.count()):
                    sub = lay.itemAt(j).widget()
                    if sub is not None:
                        sub.setVisible(not self.collapsed)
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and e.position().y() <= self.TITLE_H and self.on_toggle:
            self.on_toggle(self)
            e.accept()
            return
        super().mousePressEvent(e)

    def _paint_chrome(self, p, t):
        t = t + self.phase
        r = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        style = theme["style"]
        if style == "glass":
            self._paint_glass(p, r, t)
        elif style == "forged":
            self._paint_forged(p, r, t)
        elif style == "led":
            self._paint_led(p, r, t)
        else:
            self._paint_neural(p, r, t)
        if comfort_on() and not self.collapsed and r.height() > 70:
            # Vista cómoda: zona de contenido más oscura y uniforme para leer sin esfuerzo.
            p.setPen(Qt.PenStyle.NoPen)
            p.fillPath(rounded_path(r.adjusted(12, 44, -12, -12), 10), QColor(0, 0, 0, 72))
        self._paint_title(p, r, t, style)
        # indicador de plegado (▾ abierto / ▸ plegado)
        c = QColor(theme["primary"])
        c.setAlpha(200)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        x0, y0 = r.right() - 40, r.top() + 22
        if self.collapsed:
            p.drawPolygon(QPolygonF([QPointF(x0 - 3, y0 - 5), QPointF(x0 + 4, y0), QPointF(x0 - 3, y0 + 5)]))
        else:
            p.drawPolygon(QPolygonF([QPointF(x0 - 5, y0 - 3), QPointF(x0 + 5, y0 - 3), QPointF(x0, y0 + 4)]))

    # ---------- LIQUID GLASS: marco cromado, reflejo que barre, onda líquida ----------
    def _paint_glass(self, p, r, t):
        path = rounded_path(r, 18)
        fill = QLinearGradient(0, r.top(), 0, r.bottom())
        fill.setColorAt(0.0, QColor(24, 24, 28, 195))
        fill.setColorAt(0.65, QColor(0, 0, 0, 218))
        fill.setColorAt(1.0, QColor(30, 30, 34, 218))
        p.fillPath(path, QBrush(fill))
        glow_stroke(p, path, QColor(255, 255, 255), (12, 7), (10, 20))
        p.setPen(QPen(QColor(255, 255, 255, 245), 3.2))
        p.drawPath(path)
        p.setPen(QPen(QColor(150, 152, 158, 220), 1.5))
        p.drawPath(rounded_path(r.adjusted(5, 5, -5, -5), 14))
        p.setPen(QPen(QColor(255, 255, 255, 70), 1.0))
        p.drawPath(rounded_path(r.adjusted(9, 9, -9, -9), 11))
        # (el reflejo que barre y la onda inferior van en la capa animada: _paint_overlay)
        # brillo superior
        hl = QLinearGradient(0, r.top(), 0, r.top() + r.height() * 0.3)
        hl.setColorAt(0.0, QColor(255, 255, 255, 48))
        hl.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillPath(rounded_path(r.adjusted(9, 9, -9, -9), 11), QBrush(hl))

    # ---------- CARBONO FORJADO: tejido real, bordes biselados con brasa que parpadea ----------
    def _paint_forged(self, p, r, t):
        path = chamfer_path(r, 16, (1, 0, 1, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(get_weave()))
        p.drawPath(path)
        p.setBrush(QBrush(theme["panel_bg"]))
        p.drawPath(path)
        heat = QLinearGradient(0, r.bottom() - 70, 0, r.bottom())
        heat.setColorAt(0.0, QColor(255, 50, 0, 0))
        heat.setColorAt(1.0, QColor(255, 50, 0, int(44 + 18 * math.sin(t * 2.2))))
        p.fillPath(path, QBrush(heat))
        flick = 0.78 + 0.22 * math.sin(t * 7.0) * math.sin(t * 2.3)
        glow_stroke(p, path, QColor(255, 58, 26), (12, 7), (int(14 * flick), int(30 * flick)))
        p.setPen(QPen(QColor(255, 70, 26, int(245 * flick)), 2.6))
        p.drawPath(path)
        p.setPen(QPen(QColor(255, 30, 0, 90), 1.2))
        p.drawPath(chamfer_path(r.adjusted(5, 5, -5, -5), 12, (1, 0, 1, 0)))
        # remaches metálicos
        p.setPen(QPen(QColor(10, 10, 10), 1))
        p.setBrush(QColor(110, 110, 118))
        for cx, cy in ((r.right() - 10, r.top() + 10), (r.left() + 10, r.bottom() - 10)):
            p.drawEllipse(QPointF(cx, cy), 2.6, 2.6)

    # ---------- CYBERPUNK: esquinas cortadas, escáner, título con glitch ----------
    def _paint_led(self, p, r, t):
        path = chamfer_path(r, 18, (0, 1, 0, 1))
        p.setPen(Qt.PenStyle.NoPen)
        bg = QLinearGradient(0, r.top(), 0, r.bottom())
        bg.setColorAt(0.0, QColor(4, 10, 30, 225))
        bg.setColorAt(1.0, QColor(2, 4, 16, 225))
        p.fillPath(path, QBrush(bg))
        cy_, mg = QColor(theme["border"]), QColor(theme["accent"])
        glow_stroke(p, path, cy_, (12, 7), (14, 30))
        p.setPen(QPen(cy_, 2.2))
        p.drawPath(path)
        # soportes de esquina en magenta
        p.setPen(QPen(mg, 3))
        line(p, r.left(), r.top() + 22, r.left(), r.top())
        line(p, r.left(), r.top(), r.left() + 22, r.top())
        line(p, r.right(), r.bottom() - 22, r.right(), r.bottom())
        line(p, r.right(), r.bottom(), r.right() - 22, r.bottom())
        # (escáner, cuadros de estado y código de sección: capa animada)
        # textura holográfica: líneas de barrido muy finas sobre el cristal del panel
        p.save()
        p.setClipPath(path)
        p.fillRect(r, QBrush(scan_pattern()))
        p.restore()
        # pestaña del título y franja de advertencia diagonal (HUD industrial)
        p.fillRect(QRectF(r.left() + 6, r.top() + 15, 4, 16), mg)
        if r.width() > 330:
            hatch = QRectF(r.right() - 134, r.top() + 14, 62, 7)
            p.save()
            p.setClipRect(hatch)
            hc = QColor(theme["accent"])
            hc.setAlpha(150)
            p.setPen(QPen(hc, 2))
            xx = hatch.left() - 10
            while xx < hatch.right() + 10:
                line(p, xx, hatch.bottom(), xx + 7, hatch.top())
                xx += 6
            p.restore()
        # muesca de datos
        p.fillRect(QRectF(r.left() + 18, r.bottom() - 9, min(80.0, r.width() * 0.2), 2), hexa(theme["primary"], 140))

    # ---------- SIMBIOTE: segunda piel negra, orgánica y brillante ----------
    def _paint_neural(self, p, r, t):
        path = self._skin.path(r, 18, t, amp=1.3, phase=self.phase)
        paint_skin(p, path, r, t, theme["border"], seed=self.phase)
        # (el reflejo líquido que recorre el contorno va en la capa animada)

    def _paint_title(self, p, r, t, style):
        f = make_font(theme["font_sys"], 10, True, 2.0)
        p.setFont(f)
        x, y = r.left() + 18, r.top() + 27
        p.setPen(QColor(theme["primary"]))
        p.drawText(QPointF(x, y), self.title)
        c = QColor(theme["border"])
        c.setAlpha(170)
        p.setPen(QPen(c, 1.2))
        line(p, r.left() + 14, r.top() + 37, r.right() - 14, r.top() + 37)

# ==================== BARRA HUD ANIMADA ====================
class HUDBar(CachedChrome, QWidget):
    """Barra animada. Con on_change se vuelve un control: clic/arrastre, rueda o flechas."""
    BASE_FPS = {"forged": 6}
    OVERLAY_FPS = {"neural": 30}
    def __init__(self, parent=None, on_change=None, step=5):
        super().__init__(parent)
        self.target = 0.0
        self.cur = 0.0
        self.setFixedHeight(16)
        self.setMinimumWidth(60)
        self.on_change = on_change
        self.step = step
        self.dragging = False
        if on_change is not None:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.setToolTip("Clic o arrastra para ajustar · rueda del ratón o flechas ← →")

    def setValue(self, v):
        self.target = max(0.0, min(100.0, float(v)))

    def tick(self, dt):
        old = self.cur
        self.cur += (self.target - self.cur) * min(1.0, dt * 6.0)
        if abs(self.cur - self.target) < 0.05:
            self.cur = self.target
        if round(old, 1) != round(self.cur, 1):
            self.update()
        self.tick_chrome(dt)

    def chrome_state(self):
        return (round(self.cur, 1),)

    def _paint_overlay(self, p, t):
        k = self.cur / 100.0
        if theme["style"] != "neural" or k <= 0.01:
            return
        r = QRectF(self.rect()).adjusted(1, 3, -1, -3)
        fr = QRectF(r.left(), r.top(), max(r.height(), r.width() * k), r.height())
        p.save()                                    # brillo que recorre la barra
        p.setClipPath(rounded_path(fr, fr.height() / 2))
        sx = fr.left() + ((t * 0.5) % 1.4 - 0.2) * fr.width()
        sg = QLinearGradient(sx - 20, 0, sx + 20, 0)
        sg.setColorAt(0.0, QColor(255, 255, 255, 0))
        sg.setColorAt(0.5, QColor(255, 255, 255, 120))
        sg.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(fr, QBrush(sg))
        p.restore()

    # ---------- interacción (solo si es un control) ----------
    def _set_from_user(self, v, immediate=False):
        v = max(0, min(100, int(round(v / self.step) * self.step)))
        changed = int(round(self.target)) != v
        self.target = float(v)
        if immediate:
            self.cur = self.target
        if changed and self.on_change:
            self.on_change(v)

    def _value_at(self, x):
        r = QRectF(self.rect()).adjusted(1, 3, -1, -3)
        return (x - r.left()) / max(1.0, r.width()) * 100.0

    def mousePressEvent(self, e):
        if self.on_change and e.button() == Qt.MouseButton.LeftButton:
            self.dragging = True
            self._set_from_user(self._value_at(e.position().x()), True)
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.dragging:
            self._set_from_user(self._value_at(e.position().x()), True)
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self.dragging:
            self.dragging = False
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def wheelEvent(self, e):
        delta = e.angleDelta().y()
        if self.on_change and delta:
            self._set_from_user(self.target + (self.step if delta > 0 else -self.step))
            e.accept()
            return
        super().wheelEvent(e)

    def keyPressEvent(self, e):
        if self.on_change:
            k = e.key()
            if k in (Qt.Key.Key_Right, Qt.Key.Key_Up):
                self._set_from_user(self.target + self.step)
                return
            if k in (Qt.Key.Key_Left, Qt.Key.Key_Down):
                self._set_from_user(self.target - self.step)
                return
            if k == Qt.Key.Key_Home:
                self._set_from_user(0)
                return
            if k == Qt.Key.Key_End:
                self._set_from_user(100)
                return
        super().keyPressEvent(e)

    def _paint_chrome(self, p, t):
        r = QRectF(self.rect()).adjusted(1, 3, -1, -3)
        k = self.cur / 100.0
        style = theme["style"]
        prim, acc, bord = QColor(theme["primary"]), QColor(theme["accent"]), QColor(theme["border"])

        if style == "glass":
            track = rounded_path(r, r.height() / 2)
            p.fillPath(track, QColor(255, 255, 255, 22))
            p.setPen(QPen(QColor(255, 255, 255, 120), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(track)
            if k > 0.01:
                fr = QRectF(r.left(), r.top(), max(r.height(), r.width() * k), r.height())
                g = QLinearGradient(0, fr.top(), 0, fr.bottom())
                g.setColorAt(0.0, QColor(255, 255, 255, 250))
                g.setColorAt(1.0, QColor(150, 156, 166, 235))
                p.fillPath(rounded_path(fr, fr.height() / 2), QBrush(g))
        elif style == "forged":
            n = 24
            gap = 2.0
            sw = (r.width() - gap * (n - 1)) / n
            lit = int(round(k * n))
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(n):
                x = r.left() + i * (sw + gap)
                if i < lit:
                    f = 1.0 if i != lit - 1 else (0.7 + 0.3 * math.sin(t * 9))
                    mix = i / max(1, n - 1)
                    p.setBrush(lerp_col(QColor(255, 40, 10), QColor(255, 170, 40), mix * 0.9) if f >= 1 else QColor(255, 90, 20, int(255 * f)))
                else:
                    p.setBrush(QColor(60, 20, 14, 170))
                p.drawRect(QRectF(x, r.top(), sw, r.height()))
        elif style == "led":
            n = 22
            gap = 3.0
            sw = (r.width() - gap * (n - 1)) / n
            lit = int(round(k * n))
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(n):
                x = r.left() + i * (sw + gap)
                if i < lit:
                    p.setBrush(QColor(255, 47, 179) if i >= n - 4 and lit > n - 5 else prim)
                else:
                    p.setBrush(QColor(20, 40, 80, 150))
                poly = QPolygonF([QPointF(x + 3, r.top()), QPointF(x + sw + 3, r.top()),
                                  QPointF(x + sw, r.bottom()), QPointF(x, r.bottom())])
                p.drawPolygon(poly)
        else:
            # canal hundido en la piel negra, relleno de líquido oscuro y brillante
            track = rounded_path(r, r.height() / 2)
            p.fillPath(track, QColor(0, 0, 0, 205))
            p.setPen(QPen(QColor(255, 255, 255, 24), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(track)
            if k > 0.01:
                fr = QRectF(r.left(), r.top(), max(r.height(), r.width() * k), r.height())
                g = QLinearGradient(fr.left(), 0, fr.right(), 0)
                g.setColorAt(0.0, QColor(12, 10, 20))
                g.setColorAt(1.0, lerp_col(QColor(30, 24, 46), prim, 0.6))
                fp = rounded_path(fr, fr.height() / 2)
                p.fillPath(fp, QBrush(g))
                gl = QLinearGradient(0, fr.top(), 0, fr.bottom())
                gl.setColorAt(0.0, QColor(255, 255, 255, 95))
                gl.setColorAt(0.55, QColor(255, 255, 255, 0))
                p.fillPath(fp, QBrush(gl))
                mx, my = fr.right() - fr.height() / 2, fr.center().y()      # menisco brillante
                mg = QRadialGradient(QPointF(mx, my), fr.height() * 0.7)
                mg.setColorAt(0.0, QColor(255, 255, 255, 190))
                mg.setColorAt(1.0, QColor(255, 255, 255, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(mg))
                p.drawEllipse(QPointF(mx, my), fr.height() * 0.7, fr.height() * 0.7)

# ==================== BOTÓN HUD ====================
class HUDButton(CachedChrome, QPushButton):
    BASE_FPS = {"forged": 6, "neural": 4}
    OVERLAY_FPS = {"glass": 30}

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self._cc_offset = random.random()
        self.hover = 0.0
        self.hover_target = 0.0
        self.press = 0.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def enterEvent(self, e):
        self.hover_target = 1.0
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.hover_target = 0.0
        super().leaveEvent(e)

    def tick(self, dt):
        old = (round(self.hover, 2), round(self.press, 2))
        self.hover += (self.hover_target - self.hover) * min(1.0, dt * 12.0)
        target = 1.0 if self.isDown() else 0.0
        self.press += (target - self.press) * min(1.0, dt * 20.0)
        if (round(self.hover, 2), round(self.press, 2)) != old:
            self.update()
        self.tick_chrome(dt)

    def chrome_fps(self):
        if theme["style"] == "led" and self.hover > 0.5:
            return 15                               # titileo del texto al pasar el ratón
        return super().chrome_fps()

    def chrome_state(self):
        return (round(self.hover, 2), self.isDown(), self.hasFocus(), self.text())

    def _paint_overlay(self, p, t):
        if theme["style"] != "glass":
            return
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        p.save()
        p.setClipPath(rounded_path(r, r.height() / 2))
        sx = r.left() + (((t + self._cc_offset * 3) * 0.35) % 1.6 - 0.3) * r.width()
        sg = QLinearGradient(sx - 25, 0, sx + 25, 0)
        sg.setColorAt(0.0, QColor(255, 255, 255, 0))
        sg.setColorAt(0.5, QColor(255, 255, 255, 60))
        sg.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(r, QBrush(sg))
        p.restore()

    def _paint_chrome(self, p, t):
        hv = self.hover
        down = self.isDown()
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        style = theme["style"]
        prim, acc, bord = QColor(theme["primary"]), QColor(theme["accent"]), QColor(theme["border"])
        txt_off = 1 if down else 0

        if style == "glass":
            path = rounded_path(r, r.height() / 2)
            g0 = QLinearGradient(0, r.top(), 0, r.bottom())
            g0.setColorAt(0.0, QColor(52, 54, 60))
            g0.setColorAt(1.0, QColor(4, 4, 6))
            p.fillPath(path, QBrush(g0))
            g1 = QLinearGradient(0, r.top(), 0, r.bottom())
            g1.setColorAt(0.0, QColor(255, 255, 255, int(105 * hv)))
            g1.setColorAt(1.0, QColor(135, 150, 175, int(74 * hv)))
            p.fillPath(path, QBrush(g1))
            glow_stroke(p, path, QColor(255, 255, 255), (10, 6), (int(10 + 30 * hv), int(18 + 40 * hv)))
            p.setPen(QPen(QColor(255, 255, 255, 245), 2.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            txt = lerp_col(QColor(255, 255, 255), QColor(0, 0, 0), hv)
        elif style == "forged":
            path = chamfer_path(r, 10, (1, 0, 1, 0))
            g0 = QLinearGradient(0, r.top(), 0, r.bottom())
            g0.setColorAt(0.0, QColor(26, 8, 5))
            g0.setColorAt(1.0, QColor(90, 20, 8))
            p.fillPath(path, QBrush(g0))
            g1 = QLinearGradient(0, r.top(), 0, r.bottom())
            g1.setColorAt(0.0, QColor(255, 110, 40, int(112 * hv)))
            g1.setColorAt(1.0, QColor(200, 25, 0, int(82 * hv)))
            p.fillPath(path, QBrush(g1))
            fl = 0.85 + 0.15 * math.sin(t * 8)
            glow_stroke(p, path, QColor(255, 58, 26), (12, 7), (int((14 + 40 * hv) * fl), int((28 + 60 * hv) * fl)))
            p.setPen(QPen(QColor(255, 80, 30), 2.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            txt = lerp_col(QColor(255, 120, 70), QColor(15, 0, 0), hv)
        elif style == "led":
            path = chamfer_path(r, 11, (0, 1, 0, 1))
            p.fillPath(path, QColor(0, 12, 34, 230))
            p.fillPath(path, QColor(0, 229, 255, int(85 * hv)))
            glow_stroke(p, path, bord, (12, 7), (int(12 + 40 * hv), int(26 + 60 * hv)))
            p.setPen(QPen(bord, 2.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.setPen(QPen(acc, 3))
            line(p, r.left(), r.top() + 9, r.left(), r.top())
            line(p, r.left(), r.top(), r.left() + 9, r.top())
            line(p, r.right(), r.bottom() - 9, r.right(), r.bottom())
            line(p, r.right(), r.bottom(), r.right() - 9, r.bottom())
            txt = lerp_col(prim, QColor(255, 255, 255), hv)
            if hv > 0.5 and math.sin(t * 40) > 0.6:
                txt_off += 1
        else:
            # piel negra: al pasar el ratón la actividad bajo la capa y el brillo aumentan
            path = rounded_path(r, 12)
            paint_skin(p, path, r, t, bord, hover=hv, seed=1.7, gloss=1.2)
            txt = lerp_col(prim, QColor(255, 255, 255), hv)

        p.setFont(make_font(theme["font_sys"], 11, True, 2.0))
        p.setPen(txt)
        if down:
            txt_off += 1
        p.drawText(r.translated(0, txt_off), Qt.AlignmentFlag.AlignCenter, self.text())
        if self.hasFocus():
            focus_color = QColor(acc)
            focus_color.setAlpha(185)
            p.setPen(QPen(focus_color, 1.2, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)

# ==================== CAJA DE ENTRADA HUD ====================
class InputFrame(CachedChrome, QWidget):
    BASE_FPS = {"forged": 6, "neural": 4}
    OVERLAY_FPS = {"glass": 8, "forged": 8, "led": 8, "neural": 8}     # cursor parpadeante

    def __init__(self, placeholder, parent=None):
        super().__init__(parent)
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText(placeholder)
        self.focus = 0.0
        lay = QHBoxLayout(self)
        lay.setContentsMargins(46, 6, 18, 6)
        lay.addWidget(self.edit)
        self.edit.setMaxLength(4000)

    def tick(self, dt):
        target = 1.0 if self.edit.hasFocus() else 0.0
        old = round(self.focus, 2)
        self.focus += (target - self.focus) * min(1.0, dt * 9.0)
        if round(self.focus, 2) != old:
            self.update()
        self.tick_chrome(dt)

    def chrome_state(self):
        return (round(self.focus, 2),)

    def overlay_fps(self):
        return self.OVERLAY_FPS.get(theme["style"], 0)          # el cursor parpadea aunque no haya efectos

    def overlay_region(self):
        return QRegion(18, 0, 34, self.height())

    def _paint_overlay(self, p, t):
        if math.sin(t * 6) > 0:                                 # cursor  _  que parpadea
            r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
            p.setFont(make_font(theme["font_mono"], 13, True))
            p.setPen(QColor(theme["primary"]))
            p.drawText(QPointF(r.left() + 28, r.center().y() + 5), "_")

    def _paint_chrome(self, p, t):
        f = self.focus
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        style = theme["style"]
        prim, acc, bord = QColor(theme["primary"]), QColor(theme["accent"]), QColor(theme["border"])

        if style == "glass":
            path = rounded_path(r, r.height() / 2)
            g = QLinearGradient(0, r.top(), 0, r.bottom())
            g.setColorAt(0.0, QColor(30, 31, 36, 235))
            g.setColorAt(1.0, QColor(0, 0, 0, 235))
            p.fillPath(path, QBrush(g))
            glow_stroke(p, path, QColor(255, 255, 255), (10, 6), (int(8 + 34 * f), int(14 + 44 * f)))
            p.setPen(QPen(QColor(255, 255, 255, int(190 + 60 * f)), 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        elif style == "forged":
            path = chamfer_path(r, 12, (1, 0, 1, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(get_weave()))
            p.drawPath(path)
            p.fillPath(path, QColor(6, 3, 2, 190))
            fl = 0.85 + 0.15 * math.sin(t * 8)
            glow_stroke(p, path, QColor(255, 58, 26), (12, 7), (int((10 + 40 * f) * fl), int((22 + 60 * f) * fl)))
            p.setPen(QPen(QColor(255, 70, 26), 2.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        elif style == "led":
            path = chamfer_path(r, 14, (0, 1, 0, 1))
            p.fillPath(path, QColor(0, 8, 26, 235))
            glow_stroke(p, path, bord, (12, 7), (int(10 + 40 * f), int(22 + 60 * f)))
            p.setPen(QPen(bord, 2.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.setPen(QPen(acc, 3))
            line(p, r.left(), r.top() + 12, r.left(), r.top())
            line(p, r.left(), r.top(), r.left() + 12, r.top())
        else:
            path = rounded_path(r, 14)
            paint_skin(p, path, r, t, bord, hover=f * 0.8, seed=3.1)
        # prompt  >_  con cursor parpadeante
        p.setFont(make_font(theme["font_mono"], 13, True))
        p.setPen(prim)
        p.drawText(QPointF(r.left() + 16, r.center().y() + 5), ">")
