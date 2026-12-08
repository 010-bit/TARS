"""Utilidades de dibujo: colores, trazos, fuentes, tejido de carbono y el material «segunda piel» del
tema Simbionte.
"""
import math
from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import (QPainter, QColor, QPen, QBrush, QFont, QPixmap, QImage,
                         QRadialGradient, QLinearGradient, QPainterPath)

from tars_estado import (
    UI_SCALE,
)


# ==================== UTILIDADES ====================
def _cl(v):
    return max(0, min(255, int(v)))

def col(r, g, b, a=255):
    return QColor(_cl(r), _cl(g), _cl(b), _cl(a))

def hexa(hex_str, a=255):
    c = QColor(hex_str)
    c.setAlpha(_cl(a))
    return c

def lerp_col(c1, c2, k):
    k = max(0.0, min(1.0, k))
    return col(c1.red() + (c2.red() - c1.red()) * k,
               c1.green() + (c2.green() - c1.green()) * k,
               c1.blue() + (c2.blue() - c1.blue()) * k,
               c1.alpha() + (c2.alpha() - c1.alpha()) * k)

def line(p, x1, y1, x2, y2):
    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

def arc(p, cx, cy, r, start_deg, span_deg):
    p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), int(start_deg * 16), int(span_deg * 16))

def rounded_path(r, radius):
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    return path

def chamfer_path(r, c, corners=(1, 1, 1, 1)):
    """Rectángulo con esquinas cortadas. corners = (arriba-izq, arriba-der, abajo-der, abajo-izq)"""
    tl, tr, br, bl = corners
    path = QPainterPath()
    path.moveTo(r.left() + (c if tl else 0), r.top())
    path.lineTo(r.right() - (c if tr else 0), r.top())
    if tr:
        path.lineTo(r.right(), r.top() + c)
    path.lineTo(r.right(), r.bottom() - (c if br else 0))
    if br:
        path.lineTo(r.right() - c, r.bottom())
    path.lineTo(r.left() + (c if bl else 0), r.bottom())
    if bl:
        path.lineTo(r.left(), r.bottom() - c)
    path.lineTo(r.left(), r.top() + (c if tl else 0))
    if tl:
        path.lineTo(r.left() + c, r.top())
    path.closeSubpath()
    return path

def glow_stroke(p, path, color, widths=(10, 6, 3), alphas=(16, 30, 60)):
    p.setBrush(Qt.BrushStyle.NoBrush)
    for w, a in zip(widths, alphas):
        c = QColor(color)
        c.setAlpha(_cl(a))
        p.setPen(QPen(c, w))
        p.drawPath(path)

def make_font(family, size, bold=False, spacing=0.0):
    f = QFont(family)
    f.setPointSizeF(max(6.0, size * UI_SCALE[0]))
    f.setBold(bold)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f

_weave = None
def get_weave():
    """Tejido de fibra de carbono (tile) para los paneles del tema forjado."""
    global _weave
    if _weave is None:
        pm = QPixmap(12, 12)
        pm.fill(QColor(9, 9, 10))
        q = QPainter(pm)
        q.fillRect(0, 0, 6, 6, QColor(27, 27, 30))
        q.fillRect(6, 6, 6, 6, QColor(27, 27, 30))
        q.setPen(QPen(QColor(52, 52, 58), 1))
        q.drawLine(0, 5, 5, 0)
        q.drawLine(6, 11, 11, 6)
        q.end()
        _weave = pm
    return _weave


# ==================== MATERIAL "SEGUNDA PIEL" (TEMA SIMBIONTE) ====================
class SkinOutline:
    """Contorno orgánico: el rectángulo redondeado se ondula ~1 px, como una piel adherida
    a la estructura. Las muestras del contorno se calculan una vez por tamaño."""
    def __init__(self, n=110):
        self.n = n
        self.key = None
        self.pts = []

    def _sample(self, r, radius):
        key = (round(r.x(), 1), round(r.y(), 1), round(r.width(), 1), round(r.height(), 1), radius)
        if key == self.key:
            return
        base = rounded_path(r, radius)
        pts = []
        for i in range(self.n):
            a = base.pointAtPercent(i / self.n)
            b = base.pointAtPercent(((i + 1) % self.n) / self.n)
            tx, ty = b.x() - a.x(), b.y() - a.y()
            ln = math.hypot(tx, ty) or 1.0
            pts.append((a.x(), a.y(), ty / ln, -tx / ln))
        self.key, self.pts = key, pts

    def path(self, r, radius, t, amp=1.2, phase=0.0):
        self._sample(r, radius)
        path = QPainterPath()
        for i, (x, y, nx, ny) in enumerate(self.pts):
            off = amp * (0.7 * math.sin(i * 0.31 + t * 1.1 + phase) + 0.5 * math.sin(i * 0.11 - t * 0.6 + phase))
            if i == 0:
                path.moveTo(x + nx * off, y + ny * off)
            else:
                path.lineTo(x + nx * off, y + ny * off)
        path.closeSubpath()
        return path

def paint_skin(p, path, r, t, rim, hover=0.0, seed=0.0, gloss=1.0):
    """Superficie negra, orgánica y brillante: volumen, zonas que respiran bajo la capa,
    película de luz curva, reflejo líquido que corre y filo de luz que respira."""
    body = QLinearGradient(r.topLeft(), r.bottomRight())
    body.setColorAt(0.0, QColor(18, 15, 27, 240))
    body.setColorAt(0.45, QColor(4, 3, 8, 244))
    body.setColorAt(1.0, QColor(11, 9, 18, 242))
    p.setPen(Qt.PenStyle.NoPen)
    p.fillPath(path, QBrush(body))
    p.save()
    p.setClipPath(path)
    for i in range(2):                                   # actividad bajo la capa exterior
        k = 0.5 + 0.5 * math.sin(t * 0.8 + i * 2.3 + seed)
        bx = r.left() + r.width() * (0.5 + 0.38 * math.sin(t * 0.09 + i * 2.7 + seed))
        by = r.top() + r.height() * (0.5 + 0.36 * math.cos(t * 0.07 + i * 1.9 + seed))
        rad = max(18.0, min(r.width(), r.height()) * (0.42 + 0.1 * k))
        g = QRadialGradient(QPointF(bx, by), rad, QPointF(bx - rad * 0.3, by - rad * 0.3))
        g.setColorAt(0.0, QColor(66, 52, 98, _cl(20 + 26 * k + 40 * hover)))
        g.setColorAt(0.6, QColor(20, 14, 34, _cl(8 + 10 * k)))
        g.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(r, QBrush(g))
    hl = QLinearGradient(0, r.top(), 0, r.top() + r.height() * 0.42)          # película superior
    hl.setColorAt(0.0, QColor(255, 255, 255, _cl((30 + 30 * hover) * gloss)))
    hl.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.setBrush(QBrush(hl))
    p.drawEllipse(QRectF(r.left() + r.width() * 0.04, r.top() - r.height() * 0.32,
                         r.width() * 0.92, r.height() * 0.62))
    bx = r.left() + ((t * 0.06 + seed * 0.1) % 1.6 - 0.3) * r.width()       # reflejo líquido
    p.translate(bx, r.center().y())
    p.rotate(24)
    sg = QLinearGradient(-50, 0, 50, 0)
    sg.setColorAt(0.0, QColor(255, 255, 255, 0))
    sg.setColorAt(0.5, QColor(255, 255, 255, _cl((22 + 30 * hover) * gloss)))
    sg.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillRect(QRectF(-50, -r.height() * 1.5, 100, r.height() * 3), QBrush(sg))
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)                    # banda densa + filo de luz
    p.setPen(QPen(QColor(0, 0, 0, 235), 4.5))
    p.drawPath(path)
    c = QColor(rim)
    c.setAlpha(_cl(95 + 55 * math.sin(t * 1.3 + seed) + 80 * hover))
    p.setPen(QPen(c, 1.3))
    p.drawPath(path)

_scan_brush = []
def scan_pattern():
    """Patrón de líneas de barrido (1 línea oscura cada 3 px) para los paneles cyberpunk."""
    if not _scan_brush:
        pm = QPixmap(4, 3)
        pm.fill(QColor(0, 0, 0, 0))
        q = QPainter(pm)
        q.fillRect(0, 0, 4, 1, QColor(120, 200, 255, 14))
        q.end()
        _scan_brush.append(pm)
    return _scan_brush[0]

_bead_cache = {}
def bead_sprite(size, rim_hex):
    """Gota negra brillante (partícula del núcleo con la piel): cuerpo negro, filo del color
    principal y brillo especular. Se pre-renderiza para no costar FPS."""
    key = (size, rim_hex)
    pm = _bead_cache.get(key)
    if pm is None:
        d = int(math.ceil(size * 2 + 6))
        img = QImage(d, d, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor(0, 0, 0, 0))
        q = QPainter(img)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(Qt.PenStyle.NoPen)
        c = d / 2
        rim = QColor(rim_hex)
        g = QRadialGradient(QPointF(c, c), size + 1.6)
        g.setColorAt(0.0, QColor(0, 0, 0, 255))
        g.setColorAt(0.70, QColor(6, 5, 11, 255))
        rim.setAlpha(175)
        g.setColorAt(0.86, rim)
        rim.setAlpha(0)
        g.setColorAt(1.0, rim)
        q.setBrush(QBrush(g))
        q.drawEllipse(QPointF(c, c), size + 1.6, size + 1.6)
        sp = QRadialGradient(QPointF(c - size * 0.35, c - size * 0.4), size * 0.6)
        sp.setColorAt(0.0, QColor(255, 255, 255, 235))
        sp.setColorAt(1.0, QColor(255, 255, 255, 0))
        q.setBrush(QBrush(sp))
        q.drawEllipse(QPointF(c - size * 0.35, c - size * 0.4), size * 0.6, size * 0.6)
        q.end()
        pm = QPixmap.fromImage(img)
        if len(_bead_cache) > 64:
            _bead_cache.clear()
        _bead_cache[key] = pm
    return pm
