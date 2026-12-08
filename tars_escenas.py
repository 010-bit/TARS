"""Fondos y escenas animadas de cada tema (Liquid Glass, Carbono, Cyberpunk, Simbionte).
"""
import math
import queue
import random
import threading

import numpy as np
from PyQt6.QtCore import Qt, QPointF, QRectF, QLineF
from PyQt6.QtGui import (QPainter, QColor, QPen, QBrush, QFont, QPolygonF, QImage, QPixmap,
                         QRadialGradient, QLinearGradient, QPainterPath,
                         QFontMetricsF)

from tars_estado import (
    fx_on,
    LOGGER,
)
from tars_pintura import (
    arc,
    line,
    rounded_path,
)


# ==================== FONDOS ESTÁTICOS (SE GENERAN EN HILO APARTE) ====================
def _new_image(w, h, base=QColor(0, 0, 0)):
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(base)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    return img, p

def _vignette(p, w, h, strength=190):
    g = QRadialGradient(w * 0.5, h * 0.5, max(w, h) * 0.75)
    g.setColorAt(0.0, QColor(0, 0, 0, 0))
    g.setColorAt(0.6, QColor(0, 0, 0, int(strength * 0.25)))
    g.setColorAt(1.0, QColor(0, 0, 0, strength))
    p.setPen(Qt.PenStyle.NoPen)
    p.fillRect(QRectF(0, 0, w, h), QBrush(g))

def build_glass(w, h):
    rnd = random.Random(11)
    img, p = _new_image(w, h)
    g = QRadialGradient(w * 0.5, h * 0.48, max(w, h) * 0.65)
    g.setColorAt(0.0, QColor(30, 33, 40))
    g.setColorAt(0.45, QColor(9, 10, 13))
    g.setColorAt(1.0, QColor(0, 0, 0))
    p.fillRect(QRectF(0, 0, w, h), QBrush(g))
    # Vetas de luz amplias para dar profundidad al cristal sin competir con el núcleo.
    p.save()
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
    for x, y, rx, ry, alpha in ((0.16, 0.25, 0.34, 0.20, 22), (0.88, 0.72, 0.30, 0.24, 16)):
        cx, cy = w * x, h * y
        grad = QRadialGradient(cx, cy, max(w * rx, h * ry))
        grad.setColorAt(0, QColor(170, 205, 255, alpha))
        grad.setColorAt(1, QColor(50, 75, 110, 0))
        p.setBrush(QBrush(grad))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), w * rx, h * ry)
    p.restore()
    # polvo / partículas de luz
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(170):
        x, y = rnd.uniform(0, w), rnd.uniform(0, h)
        r = rnd.uniform(0.5, 1.8)
        p.setBrush(QColor(255, 255, 255, rnd.randint(10, 70)))
        p.drawEllipse(QPointF(x, y), r, r)
    # halo suave detrás de la pila de pastillas
    halo = QRadialGradient(w * 0.5, h * 0.5, h * 0.55)
    halo.setColorAt(0.0, QColor(150, 170, 200, 40))
    halo.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.setBrush(QBrush(halo))
    p.drawEllipse(QPointF(w * 0.5, h * 0.5), h * 0.55, h * 0.55)
    _vignette(p, w, h, 170)
    p.end()
    return img, {}

def build_forged(w, h):
    rnd = random.Random(22)
    img, p = _new_image(w, h, QColor(6, 5, 5))
    p.setPen(Qt.PenStyle.NoPen)

    def shard(cx, cy, L, W, ang, jit):
        ca, sa = math.cos(ang), math.sin(ang)
        pts = []
        for u, v in ((-L, -W), (L, -W * 0.6), (L * 0.8, W), (-L * 0.9, W * 0.7)):
            pts.append(QPointF(cx + u * ca - v * sa + rnd.uniform(-jit, jit),
                               cy + u * sa + v * ca + rnd.uniform(-jit, jit)))
        return pts, ca, sa

    # capa 1: sombras profundas
    for _ in range(3200):
        pts, _, _ = shard(rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(10, 26),
                          rnd.uniform(4, 11), rnd.gauss(math.pi / 2, 0.8), 3)
        c = rnd.randint(0, 9)
        p.setBrush(QColor(c, c, c))
        p.drawPolygon(QPolygonF(pts))

    # capa 2: láminas de carbono con fibras
    for _ in range(8500):
        cx, cy = rnd.uniform(0, w), rnd.uniform(0, h)
        L, W = rnd.uniform(7, 24), rnd.uniform(3, 9)
        ang = rnd.gauss(math.pi / 2, 0.75)
        pts, ca, sa = shard(cx, cy, L, W, ang, 2)
        c = int(18 + 55 * (rnd.random() ** 1.6))
        p.setBrush(QColor(c, c, c + 2))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(QPolygonF(pts))
        p.setPen(QPen(QColor(min(255, c + 32), min(255, c + 32), min(255, c + 36), 95), 0.8))
        for off in (-0.5, 0.0, 0.5):
            v = W * off
            line(p, cx - L * ca - v * sa, cy - L * sa + v * ca,
                 cx + L * ca - v * sa, cy + L * sa + v * ca)

    # capa 3: brillos especulares
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(900):
        pts, _, _ = shard(rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(6, 16),
                          rnd.uniform(2, 6), rnd.gauss(math.pi / 2, 0.6), 1.5)
        c = rnd.randint(80, 135)
        p.setBrush(QColor(c, c, c, 150))
        p.drawPolygon(QPolygonF(pts))

    # Resplandor térmico tenue en el tercio inferior del metal.
    p.save()
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    heat = QLinearGradient(0, h * 0.58, 0, h)
    heat.setColorAt(0, QColor(255, 70, 18, 0))
    heat.setColorAt(1, QColor(255, 45, 8, 34))
    p.fillRect(QRectF(0, h * 0.58, w, h * 0.42), QBrush(heat))
    p.restore()

    # fragmentos rojos incandescentes (se animan en vivo)
    embers = []
    for _ in range(320):
        cx, cy = rnd.uniform(0, w), rnd.uniform(0, h)
        s = rnd.uniform(4, 13)
        poly = QPolygonF([QPointF(cx + rnd.uniform(-s, s), cy + rnd.uniform(-s, s)) for _ in range(3)])
        p.setBrush(QColor(140, 16, 8))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(poly)
        embers.append((poly, cx, cy, rnd.uniform(0, 6.28), rnd.uniform(0.8, 2.6), s, rnd.random() < 0.28))

    sparks = [(rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(18, 70), rnd.uniform(0, 6.28), rnd.uniform(1.0, 2.6))
              for _ in range(44)]
    _vignette(p, w, h, 215)
    p.end()
    return img, {"embers": embers, "sparks": sparks}

# ---------- MEGACIUDAD NEÓN (tema cyberpunk) ----------
# Estética de megaciudad lluviosa: torres en capas con bruma atmosférica, pilares de luz
# hacia el cielo, hologramas gigantes, rótulos verticales de neón, cables, una pasarela
# metálica en primer plano y suelo mojado que refleja la ciudad. Todo es procedural;
# los rótulos y marcas son inventados.
CJK_FONT = "Microsoft YaHei"
SIGN_FONT = "Bahnschrift"
NEON = [(0, 238, 255), (255, 46, 200), (255, 64, 96), (255, 172, 44), (150, 96, 255),
        (64, 255, 176), (255, 236, 120)]
CJK_WORDS = ["酒場", "夜市", "電脳", "未来", "拉麺", "薬局", "旅館", "電気街", "天空",
             "龍門", "光速", "居酒屋", "ネオン", "カラオケ", "寿司", "中華", "質屋", "珈琲"]
SMALL_SIGNS = ["BAR", "24H", "RAMEN", "HOTEL", "OPEN", "CLUB", "SUSHI", "NOODLE", "ARCADE",
               "クラブ", "寿司", "薬", "酒", "OK", "LIVE"]
BOARD_LABELS = ["NEON KAI", "SYNTH//WAVE", "KUROI DYNAMICS", "ZERO-9", "HOLONET",
                "AKARI LABS", "OKAMI NOODLE", "DATA HAVEN", "TETSU MOTORS"]


def _px_font(family, px, bold=True):
    f = QFont(family)
    f.setPixelSize(max(6, int(px)))
    f.setBold(bold)
    return f


def _neon_frame(p, rect, color, radius=4.0, fill_alpha=225):
    """Caja de rótulo: fondo oscuro y tubo de neón con resplandor."""
    r, g, b = color
    path = rounded_path(rect, radius)
    p.setPen(Qt.PenStyle.NoPen)
    p.fillPath(path, QColor(8, 6, 16, fill_alpha))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for wd, al in ((7, 28), (3.5, 70), (1.3, 235)):
        c = QColor(r, g, b, al) if wd > 2 else QColor(min(255, r + 90), min(255, g + 90), min(255, b + 90), al)
        p.setPen(QPen(c, wd))
        p.drawPath(path)


def _neon_text(p, rect, text, color, px, family):
    """Texto de neón: halo de color + núcleo casi blanco, centrado en rect."""
    r, g, b = color
    p.setFont(_px_font(family, px))
    for al, off in ((34, 2.6), (70, 1.3)):
        p.setPen(QColor(r, g, b, al))
        for dx, dy in ((-off, 0), (off, 0), (0, -off), (0, off)):
            p.drawText(rect.translated(dx, dy), Qt.AlignmentFlag.AlignCenter, text)
    p.setPen(QColor(min(255, r + 130), min(255, g + 130), min(255, b + 130)))
    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


def _vertical_sign(p, cx, top, chars, color, px):
    """Rótulo vertical con caracteres apilados (estética de calle asiática nocturna)."""
    step = px * 1.18
    sw = px * 1.55
    rect = QRectF(cx - sw / 2, top, sw, step * len(chars) + px * 0.5)
    _neon_frame(p, rect, color, 4)
    for i, ch in enumerate(chars):
        _neon_text(p, QRectF(rect.left(), top + px * 0.25 + i * step, sw, step), ch, color, px, CJK_FONT)
    return rect


def _horizontal_sign(p, x, y, text, color, px):
    p.setFont(_px_font(SIGN_FONT, px))
    tw = QFontMetricsF(p.font()).horizontalAdvance(text)
    rect = QRectF(x, y, tw + px * 1.2, px * 1.7)
    _neon_frame(p, rect, color, 3)
    _neon_text(p, rect, text, color, px, CJK_FONT if any(ord(c) > 0x2E80 for c in text) else SIGN_FONT)
    return rect


def _holo_board(p, x, y, bw, bh, kind, label, rnd):
    """Valla holográfica gigante con contenido abstracto (sin personas ni marcas reales)."""
    c1, c2 = rnd.sample(NEON, 2)
    g = QLinearGradient(x, y, x + bw, y + bh)
    g.setColorAt(0.0, QColor(c1[0] // 3, c1[1] // 3, c1[2] // 3, 235))
    g.setColorAt(1.0, QColor(c2[0] // 3, c2[1] // 3, c2[2] // 3, 235))
    rect = QRectF(x, y, bw, bh)
    p.fillRect(rect, QBrush(g))
    cx, cy = x + bw / 2, y + bh * 0.44
    p.save()
    p.setClipRect(rect)
    if kind == "rings":
        for k, rr in enumerate((0.36, 0.26, 0.16)):
            col_ = NEON[(k * 2 + rnd.randint(0, 6)) % len(NEON)]
            p.setPen(QPen(QColor(*col_, 220), 2.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), bw * rr, bw * rr)
        p.setPen(QPen(QColor(255, 255, 255, 120), 1))
        for a in range(0, 360, 15):
            ang = math.radians(a)
            line(p, cx + math.cos(ang) * bw * 0.38, cy + math.sin(ang) * bw * 0.38,
                 cx + math.cos(ang) * bw * 0.44, cy + math.sin(ang) * bw * 0.44)
    elif kind == "wave":
        n = 22
        bwid = bw / n
        for i in range(n):
            hh = bh * (0.12 + 0.5 * abs(math.sin(i * 0.55 + rnd.random())))
            col_ = c1 if i % 2 else c2
            p.fillRect(QRectF(x + i * bwid + 1, cy + bh * 0.25 - hh, bwid - 2, hh), QColor(*col_, 210))
    elif kind == "kanji":
        word = rnd.choice(CJK_WORDS)
        _neon_text(p, QRectF(x, y + bh * 0.06, bw, bh * 0.66), word, c1, min(bw / max(1, len(word)) * 0.8, bh * 0.5), CJK_FONT)
    else:  # "hex"
        hs = max(8.0, bw / 9)
        p.setPen(QPen(QColor(*c1, 150), 1.1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(int(bw / (hs * 1.5)) + 2):
            for j in range(int(bh * 0.7 / (hs * 1.73)) + 2):
                hx = x + i * hs * 1.5
                hy = y + j * hs * 1.73 + (i % 2) * hs * 0.866
                p.drawPolygon(QPolygonF([QPointF(hx + hs * 0.55 * math.cos(math.radians(a)),
                                                 hy + hs * 0.55 * math.sin(math.radians(a)))
                                         for a in range(0, 360, 60)]))
    p.setPen(QPen(QColor(0, 0, 0, 60), 1))                       # textura LED
    for ly in range(int(y), int(y + bh), 3):
        line(p, x, ly, x + bw, ly)
    p.restore()
    lab = QRectF(x, y + bh * 0.76, bw, bh * 0.2)
    _neon_text(p, lab, label, (240, 240, 255), max(9, min(bh * 0.11, bw / max(6, len(label)) * 1.5)), SIGN_FONT)
    p.setPen(QPen(QColor(*c1, 160), 1.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(rect.adjusted(-3, -3, 3, 3))
    p.save()                                                       # halo sobre la bruma
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    hg = QRadialGradient(QPointF(cx, cy), max(bw, bh) * 1.05)
    hg.setColorAt(0.0, QColor(*c1, 60))
    hg.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(hg))
    p.drawEllipse(QPointF(cx, cy), max(bw, bh) * 1.05, max(bw, bh) * 1.05)
    p.restore()


def _fog_band(p, w, y, height, color, alpha):
    g = QLinearGradient(0, y - height / 2, 0, y + height / 2)
    g.setColorAt(0.0, QColor(*color, 0))
    g.setColorAt(0.5, QColor(*color, alpha))
    g.setColorAt(1.0, QColor(*color, 0))
    p.fillRect(QRectF(0, y - height / 2, w, height), QBrush(g))


def build_cyber(w, h):
    rnd = random.Random(33)
    img, p = _new_image(w, h)
    hz = int(h * 0.84)                      # pie de la ciudad / comienzo de la pasarela
    flick, beams, beacons, boards, signs, search = [], [], [], [], [], []

    # 1) cielo nocturno con contaminación lumínica
    sky = QLinearGradient(0, 0, 0, hz)
    sky.setColorAt(0.0, QColor(3, 4, 16))
    sky.setColorAt(0.45, QColor(14, 10, 44))
    sky.setColorAt(0.78, QColor(56, 18, 92))
    sky.setColorAt(1.0, QColor(112, 32, 118))
    p.fillRect(QRectF(0, 0, w, hz), QBrush(sky))
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(12):
        gx, gy, gr = rnd.uniform(0, w), hz * rnd.uniform(0.45, 0.95), rnd.uniform(220, 520)
        rg = QRadialGradient(QPointF(gx, gy), gr)
        c = rnd.choice([(255, 40, 170), (40, 90, 255), (120, 40, 255), (0, 170, 255)])
        rg.setColorAt(0.0, QColor(*c, 55))
        rg.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setBrush(QBrush(rg))
        p.drawEllipse(QPointF(gx, gy), gr, gr * 0.55)

    palette_win = [(255, 214, 140), (120, 220, 255), (255, 120, 200), (255, 255, 255), (255, 170, 80)]

    def skyline(body, edge, hmin, hmax, wmin, wmax, density, dim, flick_ratio, spires=0.0):
        x = -rnd.randint(0, 40)
        while x < w:
            bw = rnd.randint(wmin, wmax)
            bh = int(rnd.uniform(hmin, hmax) * hz)
            by = hz - bh
            p.setPen(QPen(edge, 1))
            p.setBrush(body)
            p.drawRect(QRectF(x, by, bw, bh))
            if rnd.random() < spires:
                p.drawPolygon(QPolygonF([QPointF(x + bw * 0.3, by), QPointF(x + bw * 0.5, by - bh * 0.12),
                                         QPointF(x + bw * 0.7, by)]))
            p.setPen(Qt.PenStyle.NoPen)
            for wy in range(by + 6, hz - 4, 9):
                for wx in range(x + 4, x + bw - 4, 6):
                    if rnd.random() < density:
                        r_, g_, b_ = rnd.choice(palette_win)
                        if rnd.random() < flick_ratio:
                            flick.append((wx, wy, QColor(r_, g_, b_, int(200 * dim)), rnd.uniform(0, 6.28), rnd.uniform(0.3, 2.2)))
                        else:
                            p.fillRect(QRectF(wx, wy, 2, 4), QColor(r_, g_, b_, int(150 * dim)))
            x += bw + rnd.randint(-5, 8)

    # 2) capas lejanas con perspectiva atmosférica (más lejos = más claras y azuladas)
    skyline(QColor(38, 30, 86), QColor(90, 80, 170, 40), 0.30, 0.62, 26, 60, 0.10, 0.35, 0.0, 0.25)
    _fog_band(p, w, hz * 0.78, hz * 0.5, (110, 50, 150), 70)
    skyline(QColor(20, 18, 56), QColor(60, 110, 220, 50), 0.38, 0.78, 34, 80, 0.16, 0.55, 0.02, 0.2)
    _fog_band(p, w, hz * 0.86, hz * 0.4, (90, 40, 140), 60)

    # 3) megatorres con coronas, franjas LED, pilares de luz y hologramas gigantes
    labels = rnd.sample(BOARD_LABELS, len(BOARD_LABELS))
    kinds = ["kanji", "rings", "wave", "hex", "kanji", "rings", "wave"]
    for i, (fx, hf) in enumerate([(0.05, 0.92), (0.19, 0.80), (0.33, 1.04), (0.50, 0.74),
                                  (0.64, 0.98), (0.79, 0.84), (0.94, 1.0)]):
        bw = rnd.randint(int(w * 0.055), int(w * 0.09))
        x = int(w * fx - bw / 2)
        bh = hz * hf * rnd.uniform(0.92, 1.04)
        top = hz - bh
        body = QLinearGradient(x, 0, x + bw, 0)
        body.setColorAt(0.0, QColor(10, 26, 52))
        body.setColorAt(0.18, QColor(6, 8, 24))
        body.setColorAt(0.82, QColor(5, 6, 20))
        body.setColorAt(1.0, QColor(42, 10, 52))
        crown = rnd.choice(("taper", "step", "flat"))
        if crown == "taper":
            pts = [(x, hz), (x, top + bh * 0.07), (x + bw * 0.2, top), (x + bw * 0.8, top), (x + bw, top + bh * 0.07), (x + bw, hz)]
        elif crown == "step":
            pts = [(x, hz), (x, top + bh * 0.08), (x + bw * 0.15, top + bh * 0.08), (x + bw * 0.15, top + bh * 0.03),
                   (x + bw * 0.3, top + bh * 0.03), (x + bw * 0.3, top), (x + bw * 0.7, top), (x + bw * 0.7, top + bh * 0.03),
                   (x + bw * 0.85, top + bh * 0.03), (x + bw * 0.85, top + bh * 0.08), (x + bw, top + bh * 0.08), (x + bw, hz)]
        else:
            pts = [(x, hz), (x, top), (x + bw, top), (x + bw, hz)]
        poly = QPolygonF([QPointF(a, b) for a, b in pts])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(body))
        p.drawPolygon(poly)
        p.setPen(QPen(QColor(0, 220, 255, 120), 1.5))                 # filos de luz
        line(p, x, hz, x, top + bh * 0.08)
        p.setPen(QPen(QColor(255, 50, 190, 110), 1.5))
        line(p, x + bw, hz, x + bw, top + bh * 0.08)
        p.setPen(QPen(QColor(120, 160, 255, 16), 1))                  # plantas
        for fy in range(int(top + bh * 0.1), hz, 14):
            line(p, x + 2, fy, x + bw - 2, fy)
        sx = x + bw * rnd.choice((0.25, 0.5, 0.75))                    # franja LED vertical
        sc = rnd.choice(NEON)
        for wd, al in ((8, 26), (3.5, 80), (1.4, 230)):
            p.setPen(QPen(QColor(*sc, al), wd))
            line(p, sx, top + bh * 0.1, sx, hz)
        p.setPen(Qt.PenStyle.NoPen)
        for wy in range(int(top + bh * 0.55), hz - 6, 10):              # ventanas bajas
            for wx in range(x + 6, x + bw - 6, 7):
                if rnd.random() < 0.3:
                    r_, g_, b_ = rnd.choice(palette_win)
                    if rnd.random() < 0.12:
                        flick.append((wx, wy, QColor(r_, g_, b_, 210), rnd.uniform(0, 6.28), rnd.uniform(0.3, 2.2)))
                    else:
                        p.fillRect(QRectF(wx, wy, 3, 5), QColor(r_, g_, b_, 170))
        ax = x + bw / 2                                                # antena + baliza
        ant = rnd.uniform(18, 70)
        p.setPen(QPen(QColor(30, 34, 60), 2))
        line(p, ax, top, ax, top - ant)
        beacons.append((ax, top - ant, rnd.uniform(0, 6.28)))
        if i % 2 == 0:                                                 # pilar de luz al cielo
            beams.append((ax, top - ant, rnd.choice([(80, 170, 255), (255, 70, 200), (140, 110, 255)]),
                          bw * rnd.uniform(0.25, 0.45), rnd.uniform(0, 6.28)))
        if i in (1, 4):                                                # reflectores
            search.append((ax, top, rnd.uniform(0, 6.28), rnd.choice([(170, 210, 255), (255, 170, 230)])))
        if i != 3:                                                     # valla holográfica
            bbw, bbh = bw - 16, bh * rnd.uniform(0.2, 0.28)
            bby = top + bh * rnd.uniform(0.12, 0.26)
            _holo_board(p, x + 8, bby, bbw, bbh, kinds[i], labels[i % len(labels)], rnd)
            boards.append((x + 8, bby, bbw, bbh, rnd.uniform(0, 6.28)))
        if rnd.random() < 0.7:                                         # rótulo vertical colgante
            chars = list(rnd.choice(CJK_WORDS))[:4]
            col_ = rnd.choice(NEON)
            px = max(12.0, bw * 0.16)
            side = x - px * 0.7 if rnd.random() < 0.5 else x + bw + px * 0.7
            rect = _vertical_sign(p, side, top + bh * rnd.uniform(0.5, 0.62), chars, col_, px)
            signs.append((rect.x(), rect.y(), rect.width(), rect.height(), col_, rnd.uniform(0, 6.28), rnd.random() < 0.45))

    _fog_band(p, w, hz * 0.9, hz * 0.32, (120, 50, 160), 70)

    # 4) distrito bajo: edificios oscuros llenos de rótulos de neón
    x = -rnd.randint(0, 30)
    while x < w:
        bw = rnd.randint(int(w * 0.035), int(w * 0.08))
        bh = int(hz * rnd.uniform(0.14, 0.36))
        by = hz - bh
        p.setPen(QPen(QColor(40, 60, 140, 60), 1))
        p.setBrush(QColor(5, 6, 16))
        p.drawRect(QRectF(x, by, bw, bh))
        p.setPen(Qt.PenStyle.NoPen)
        for wy in range(by + 8, hz - 6, 12):
            for wx in range(x + 5, x + bw - 6, 9):
                if rnd.random() < 0.22:
                    r_, g_, b_ = rnd.choice(palette_win)
                    p.fillRect(QRectF(wx, wy, 4, 6), QColor(r_, g_, b_, 120))
        for _ in range(rnd.randint(1, 3)):
            col_ = rnd.choice(NEON)
            if rnd.random() < 0.45:
                chars = list(rnd.choice(CJK_WORDS))[:4]
                rect = _vertical_sign(p, x + rnd.uniform(0.15, 0.85) * bw, by + rnd.uniform(0.05, 0.45) * bh,
                                      chars, col_, rnd.uniform(10, 15))
            else:
                rect = _horizontal_sign(p, x + rnd.uniform(0, 0.4) * bw, by + rnd.uniform(0.05, 0.7) * bh,
                                        rnd.choice(SMALL_SIGNS), col_, rnd.uniform(9, 14))
            if rnd.random() < 0.35:
                signs.append((rect.x(), rect.y(), rect.width(), rect.height(), col_, rnd.uniform(0, 6.28), rnd.random() < 0.5))
        x += bw + rnd.randint(2, 10)

    # 5) cables colgantes que cruzan la escena
    p.setBrush(Qt.BrushStyle.NoBrush)
    for _ in range(7):
        x0, x1 = rnd.uniform(-0.1, 0.6) * w, rnd.uniform(0.4, 1.1) * w
        y0, y1 = hz * rnd.uniform(0.5, 0.85), hz * rnd.uniform(0.5, 0.85)
        sag = rnd.uniform(20, 70)
        path = QPainterPath()
        path.moveTo(x0, y0)
        path.quadTo((x0 + x1) / 2, max(y0, y1) + sag, x1, y1)
        p.setPen(QPen(QColor(4, 4, 10, 200), rnd.uniform(1.0, 2.0)))
        p.drawPath(path)

    # 6) suelo mojado de la pasarela: reflejo de la ciudad
    hr = h - hz
    floor = QLinearGradient(0, hz, 0, h)
    floor.setColorAt(0.0, QColor(10, 8, 24))
    floor.setColorAt(1.0, QColor(2, 2, 6))
    p.fillRect(QRectF(0, hz, w, hr), QBrush(floor))
    snap = img.copy(0, max(0, hz - hr), w, hr).mirrored(False, True)
    p.setOpacity(0.46)
    p.drawImage(0, hz, snap)
    p.setOpacity(1.0)
    p.save()
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
    sheen = QLinearGradient(0, hz, 0, h)
    sheen.setColorAt(0.0, QColor(60, 200, 255, 46))
    sheen.setColorAt(0.2, QColor(140, 60, 200, 18))
    sheen.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.fillRect(QRectF(0, hz, w, hr), QBrush(sheen))
    p.restore()
    fade = QLinearGradient(0, hz, 0, h)
    fade.setColorAt(0.0, QColor(0, 0, 10, 50))
    fade.setColorAt(1.0, QColor(0, 0, 4, 230))
    p.fillRect(QRectF(0, hz, w, hr), QBrush(fade))
    p.setPen(QPen(QColor(0, 0, 0, 90), 1))                             # tablones en perspectiva
    vx = w * 0.5
    for k in range(-9, 10):
        line(p, vx + k * w * 0.012, hz, vx + k * w * 0.16, h)
    ripples = []
    for _ in range(150):                                               # reflejos rotos
        sx, sy = rnd.uniform(0, w), rnd.uniform(hz + 4, h)
        length = rnd.uniform(8, 95) * (0.55 + (sy - hz) / max(1, hr))
        hue = rnd.choice([QColor(0, 255, 255, 70), QColor(255, 0, 160, 62), QColor(90, 130, 255, 70), QColor(255, 170, 60, 50)])
        p.setPen(QPen(hue, rnd.choice([0.8, 1.0, 1.4])))
        line(p, sx, sy, sx + length, sy)
        ripples.append((sx, sy, length, rnd.uniform(0, 6.28), hue))

    # 7) barandilla metálica en primer plano, con filo de neón reflejado
    rail_y = hz - h * 0.055
    post_bottom = hz + hr * 0.3
    p.setPen(QPen(QColor(12, 12, 20), 3))
    for k in range(-1, 14):
        px_ = w * (k / 12.0) + w * 0.02
        line(p, px_, rail_y, px_, post_bottom)
    for y_, wd in ((rail_y, 5), (hz - h * 0.025, 3), (hz + hr * 0.02, 2.5)):
        p.setPen(QPen(QColor(14, 14, 22), wd))
        line(p, 0, y_, w, y_)
    p.setPen(QPen(QColor(255, 60, 190, 90), 1))
    line(p, 0, rail_y - 2, w * 0.55, rail_y - 2)
    p.setPen(QPen(QColor(0, 220, 255, 90), 1))
    line(p, w * 0.45, rail_y - 2, w, rail_y - 2)

    # 8) líneas CRT muy tenues + viñeta
    p.setPen(QPen(QColor(0, 0, 0, 30), 1))
    for y in range(0, h, 3):
        line(p, 0, y, w, y)
    _vignette(p, w, h, 200)
    p.end()
    return img, {"flick": flick, "boards": boards, "hz": hz, "ripples": ripples, "beams": beams,
                 "beacons": beacons, "signs": signs, "search": search}

def build_neural(w, h):
    """Segunda piel: membrana negra, densa y brillante con pliegues, surcos y película líquida.
    La parte estática se genera aquí; la que respira y fluye la anima NeuralScene."""
    rnd = random.Random(44)
    img, p = _new_image(w, h, QColor(2, 2, 5))
    p.setPen(Qt.PenStyle.NoPen)

    def curve():
        x0, y0 = rnd.uniform(-0.1, 1.1) * w, rnd.uniform(-0.1, 1.1) * h
        ang = rnd.uniform(0, math.tau)
        ln = rnd.uniform(0.25, 0.7) * max(w, h)
        x3, y3 = x0 + math.cos(ang) * ln, y0 + math.sin(ang) * ln
        bend = rnd.uniform(-0.35, 0.35) * ln
        nx, ny = -math.sin(ang), math.cos(ang)
        return ((x0, y0),
                (x0 + (x3 - x0) * 0.33 + nx * bend, y0 + (y3 - y0) * 0.33 + ny * bend),
                (x0 + (x3 - x0) * 0.66 - nx * bend * 0.6, y0 + (y3 - y0) * 0.66 - ny * bend * 0.6),
                (x3, y3))

    def path_of(pts, dx=0.0, dy=0.0):
        path = QPainterPath()
        path.moveTo(pts[0][0] + dx, pts[0][1] + dy)
        path.cubicTo(pts[1][0] + dx, pts[1][1] + dy, pts[2][0] + dx, pts[2][1] + dy,
                     pts[3][0] + dx, pts[3][1] + dy)
        return path

    # 1) pliegues amplios: bultos con el foco de luz desplazado (volumen brillante)
    for _ in range(48):
        x, y, r = rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(160, 520)
        g = QRadialGradient(QPointF(x, y), r, QPointF(x - r * 0.28, y - r * 0.32))
        lum = rnd.randint(9, 22)
        g.setColorAt(0.0, QColor(lum, lum - 3, lum + 9, 125))
        g.setColorAt(0.55, QColor(5, 4, 10, 70))
        g.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(x, y), r, r)

    # 2) surcos: sombra profunda + filo de luz desplazado (la piel se pliega)
    p.setBrush(Qt.BrushStyle.NoBrush)
    for _ in range(90):
        pts = curve()
        p.setPen(QPen(QColor(0, 0, 0, 115), rnd.uniform(6, 18), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawPath(path_of(pts))
        p.setPen(QPen(QColor(160, 140, 215, rnd.randint(10, 22)), 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawPath(path_of(pts, -2.0, -2.5))

    # 3) vasos bajo la superficie (violeta casi negro)
    for _ in range(60):
        p.setPen(QPen(QColor(62, 30, 112, 24), rnd.uniform(2, 4), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawPath(path_of(curve()))

    # 4) película líquida estática: brillos especulares finos
    p.save()
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
    for _ in range(30):
        pts = curve()
        p.setPen(QPen(QColor(255, 255, 255, rnd.randint(8, 24)), rnd.uniform(0.8, 2.4),
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawPath(path_of(pts))
    p.restore()
    _vignette(p, w, h, 205)
    p.end()

    # Datos para la animación: corrientes de reflejo líquido y zonas que respiran.
    flows = [(curve(), rnd.uniform(0.035, 0.08), rnd.uniform(0, 1.3), rnd.uniform(0.12, 0.22))
             for _ in range(11)]
    cells = [(rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(70, 190), rnd.uniform(0, math.tau),
              rnd.uniform(0.45, 1.1), rnd.uniform(14, 46), rnd.uniform(14, 46)) for _ in range(16)]
    return img, {"flows": flows, "cells": cells}

BUILDERS = {"glass": build_glass, "forged": build_forged, "led": build_cyber, "neural": build_neural}

class BackgroundManager:
    """Genera los fondos pesados en un hilo para no congelar la interfaz."""
    def __init__(self):
        self.lock = threading.Lock()
        self.results = {}
        self.requested = set()
        self.q = queue.Queue()
        threading.Thread(target=self._worker, daemon=True).start()

    def request(self, style, w, h):
        key = (style, w, h)
        with self.lock:
            if key in self.requested:
                return
            self.requested.add(key)
        self.q.put(key)

    def _worker(self):
        while True:
            style, w, h = self.q.get()
            key = (style, w, h)
            try:
                res = BUILDERS[style](w, h)
            except Exception:
                LOGGER.exception("Falló la generación del fondo %s (%sx%s)", style, w, h)
            else:
                with self.lock:
                    self.results[key] = res
            finally:
                with self.lock:
                    self.requested.discard(key)
                self.q.task_done()

    def get(self, style, w, h):
        with self.lock:
            return self.results.get((style, w, h))

    def forget_other_sizes(self, w, h):
        with self.lock:
            for k in [k for k in self.results if k[1:] != (w, h)]:
                del self.results[k]

BG = BackgroundManager()

# ==================== CAPAS ANIMADAS (SE DIBUJAN CADA FRAME) ====================
PLUS = QPainter.CompositionMode.CompositionMode_Plus
OVER = QPainter.CompositionMode.CompositionMode_SourceOver

class GlassScene:
    """Pila de pastillas de cristal flotando con reflejos que barren la superficie."""
    def __init__(self, data, w, h):
        pass

    def draw(self, p, w, h, t, dt, core):
        s = h * 0.9 / 870.0
        ph, step = 170 * s, 140 * s
        top = h * 0.5 - (5 * step + ph) / 2
        for i in range(6):
            pw = 415 * s * (1 - 0.0178 * i)
            cx = w * 0.5 + math.sin(t * 0.45 + i * 0.9) * 9
            cy = top + ph / 2 + i * step + math.sin(t * 0.6 + i * 1.1) * 4
            r = QRectF(cx - pw / 2, cy - ph / 2, pw, ph)
            path = rounded_path(r, ph / 2)
            k = 0.5 + 0.5 * math.sin(t * 0.5 + i * 0.7)

            # sombra proyectada sobre la pastilla anterior
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 150))
            p.drawRoundedRect(r.translated(0, 7), ph / 2, ph / 2)

            g = QLinearGradient(r.left(), 0, r.right(), 0)
            g.setColorAt(0.0, QColor(238, 241, 245))
            g.setColorAt(0.22 + 0.06 * k, QColor(170, 174, 180))
            g.setColorAt(0.55 + 0.05 * k, QColor(34, 35, 38))
            g.setColorAt(0.85, QColor(2, 2, 3))
            g.setColorAt(1.0, QColor(0, 0, 0))
            p.fillPath(path, QBrush(g))

            # borde con halo
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 38), 7))
            p.drawPath(path)
            p.setPen(QPen(QColor(236, 240, 246, 235), 1.6))
            p.drawPath(path)

            # labio reflectante inferior
            p.save()
            p.setClipRect(QRectF(r.left(), cy + ph * 0.18, pw, ph))
            p.setPen(QPen(QColor(255, 255, 255, 150), 1.4))
            p.drawPath(rounded_path(r.adjusted(ph * 0.08, ph * 0.08, -ph * 0.08, -ph * 0.08), ph * 0.42))
            p.restore()

            # barrido de luz
            p.save()
            p.setClipPath(path)
            bx = r.left() + ((t * 0.16 + i * 0.11) % 1.5 - 0.25) * pw
            sg = QLinearGradient(bx - 90, 0, bx + 90, 0)
            sg.setColorAt(0.0, QColor(255, 255, 255, 0))
            sg.setColorAt(0.5, QColor(255, 255, 255, 72))
            sg.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.fillRect(r, QBrush(sg))
            p.restore()

        # destello anamórfico horizontal (look cinematográfico)
        p.save()
        p.setCompositionMode(PLUS)
        fl = QLinearGradient(0, 0, w, 0)
        fl.setColorAt(0.0, QColor(190, 210, 255, 0))
        fl.setColorAt(0.5, QColor(190, 210, 255, int(34 + 14 * math.sin(t * 1.3))))
        fl.setColorAt(1.0, QColor(190, 210, 255, 0))
        p.fillRect(QRectF(0, h * 0.472 - 1, w, 2), QBrush(fl))
        p.restore()

class ForgedScene:
    """Ascuas que respiran, chispas ascendentes y un destello diagonal sobre el carbono.

    Las 320 ascuas se pre-dibujan una vez en un atlas y cada fotograma se pintan con UNA llamada
    (drawPixmapFragments), igual que sus halos: antes eran ~400 llamadas de dibujo por fotograma."""
    CELL = 28

    def __init__(self, data, w, h):
        self.embers = data.get("embers", [])
        self.sparks = data.get("sparks", [])
        self._atlas = None
        n = len(self.embers)
        if n:
            self.ph = np.array([e[3] for e in self.embers])
            self.sp = np.array([e[4] for e in self.embers])
            self.glow = np.array([bool(e[6]) for e in self.embers])
            self.size = np.array([e[5] for e in self.embers])
        self._build_atlas()

    def _build_atlas(self):
        n = len(self.embers)
        if not n:
            return
        cols = int(math.ceil(math.sqrt(n)))
        rows = int(math.ceil(n / cols))
        c, ss = self.CELL, 2
        self._cells = []
        atlases = []
        for color in ((255, 60, 20), (255, 140, 45)):          # apagada → encendida
            img = QImage(cols * c * ss, rows * c * ss, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(QColor(0, 0, 0, 0))
            q = QPainter(img)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.scale(ss, ss)
            q.setPen(Qt.PenStyle.NoPen)
            q.setBrush(QColor(*color))
            cells = []
            for i, (poly, cx, cy, *_rest) in enumerate(self.embers):
                ox, oy = (i % cols) * c, (i // cols) * c
                q.drawPolygon(poly.translated(ox + c / 2 - cx, oy + c / 2 - cy))
                cells.append(QRectF(ox, oy, c, c))
            q.end()
            pm = QPixmap.fromImage(img)
            pm.setDevicePixelRatio(ss)
            atlases.append(pm)
            self._cells = cells
        self._atlas = atlases
        rg = QImage(64, 64, QImage.Format.Format_ARGB32_Premultiplied)
        rg.fill(QColor(0, 0, 0, 0))
        q = QPainter(rg)
        g = QRadialGradient(32, 32, 32)
        g.setColorAt(0.0, QColor(255, 90, 30, 255))
        g.setColorAt(1.0, QColor(255, 40, 0, 0))
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QBrush(g))
        q.drawEllipse(QPointF(32, 32), 32, 32)
        q.end()
        self._halo = QPixmap.fromImage(rg)
        dot = QImage(16, 16, QImage.Format.Format_ARGB32_Premultiplied)
        dot.fill(QColor(0, 0, 0, 0))
        q = QPainter(dot)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QColor(255, 190, 90))
        q.drawEllipse(QPointF(8, 8), 7.5, 7.5)
        q.end()
        self._dot = QPixmap.fromImage(dot)

    def draw(self, p, w, h, t, dt, core):
        p.save()
        p.setCompositionMode(PLUS)
        p.setPen(Qt.PenStyle.NoPen)
        Frag = QPainter.PixmapFragment
        if self._atlas:
            k = 0.5 + 0.5 * np.sin(t * self.sp + self.ph)
            k = k * k
            alpha = (30 + 215 * k) / 255.0
            dim, lit = (alpha * (1 - k)).tolist(), (alpha * k).tolist()
            cells = self._cells
            centers = [QPointF(e[1], e[2]) for e in self.embers]
            p.drawPixmapFragments([Frag.create(centers[i], cells[i], 1, 1, 0, dim[i]) for i in range(len(cells))],
                                  self._atlas[0])
            p.drawPixmapFragments([Frag.create(centers[i], cells[i], 1, 1, 0, lit[i]) for i in range(len(cells))
                                   if lit[i] > 0.01], self._atlas[1])
            sel = np.nonzero(self.glow & (k > 0.35))[0].tolist()
            if sel:
                src = QRectF(0, 0, 64, 64)
                kk, ss = k.tolist(), (self.size * 6.4 / 64.0).tolist()
                p.drawPixmapFragments([Frag.create(centers[i], src, ss[i], ss[i], 0, 110 * kk[i] / 255.0)
                                       for i in sel], self._halo)
        # chispas que suben
        dots = []
        for x0, y0, spd, ph, sz in self.sparks:
            yy = (y0 - t * spd) % h
            xx = x0 + math.sin(t * 0.7 + ph) * 28
            fade = 0.5 + 0.5 * math.sin(t * 2.0 + ph)
            p.setPen(QPen(QColor(255, 140, 50, int(70 * fade)), sz * 0.8))
            line(p, xx, yy, xx - 1.5, yy + sz * 7)
            dots.append(Frag.create(QPointF(xx, yy), QRectF(0, 0, 16, 16), sz / 7.5, sz / 7.5, 0, 230 * fade / 255.0))
        if dots:
            p.drawPixmapFragments(dots, self._dot)
        p.restore()
        # destello diagonal lento
        p.save()
        p.setCompositionMode(PLUS)
        cxg = (t * 90) % (w + 700) - 350
        p.translate(cxg, h * 0.5)
        p.rotate(20)
        gg = QLinearGradient(-170, 0, 170, 0)
        gg.setColorAt(0.0, QColor(255, 255, 255, 0))
        gg.setColorAt(0.5, QColor(255, 215, 190, 20))
        gg.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(QRectF(-170, -h, 340, 2 * h), QBrush(gg))
        p.restore()

class CyberScene:
    """Megaciudad viva: pilares de luz que laten, reflectores que barren la bruma, hologramas
    que cambian, rótulos de neón que zumban y fallan, spinners con estelas, peces holográficos
    flotando entre las torres, niebla que se desplaza, lluvia en dos capas y salpicaduras."""

    def __init__(self, data, w, h):
        self.flick = data.get("flick", [])
        self.boards = data.get("boards", [])
        self.ripples = data.get("ripples", [])
        self.beams = data.get("beams", [])
        self.beacons = data.get("beacons", [])
        self.signs = data.get("signs", [])
        self.search = data.get("search", [])
        self.hz = data.get("hz", int(h * 0.84))
        rnd = random.Random(7)
        self.rain_far = [(rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(8, 16), rnd.uniform(520, 720))
                         for _ in range(150)]
        self.rain_near = [(rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(24, 44), rnd.uniform(950, 1350))
                          for _ in range(60)]
        self._rain = [np.array(self.rain_far, dtype=float).reshape(-1, 4),
                      np.array(self.rain_near, dtype=float).reshape(-1, 4)]
        self._fog_sprites = {}
        self.cars = []
        for _ in range(14):
            depth = rnd.uniform(0.35, 1.0)
            self.cars.append((rnd.uniform(0, w), self.hz * rnd.uniform(0.18, 0.68), depth,
                              rnd.choice([-1, 1]) * rnd.uniform(60, 190) * depth, rnd.uniform(0, 6.28)))
        self.koi = [(rnd.uniform(0, w), self.hz * rnd.uniform(0.22, 0.52), rnd.uniform(16, 32),
                     rnd.uniform(0.55, 1.0), rnd.choice([(255, 110, 190), (255, 150, 90), (90, 220, 255)]),
                     rnd.uniform(0, 6.28), rnd.choice([-1, 1])) for _ in range(3)]
        self.splashes = [(rnd.uniform(0, w), rnd.uniform(self.hz + 10, h - 6), rnd.uniform(0, 1), rnd.uniform(0.6, 1.4))
                         for _ in range(28)]
        self.fog = [(self.hz * rnd.uniform(0.55, 0.95), rnd.uniform(60, 140), rnd.uniform(8, 22),
                     rnd.choice([(150, 70, 200), (60, 110, 220)]), rnd.uniform(0, w)) for _ in range(3)]

    @staticmethod
    def _koi(p, x, y, s, ang, t, color):
        """Pez holográfico translúcido (forma genérica) que nada despacio."""
        r, g, b = color
        p.save()
        p.translate(x, y)
        p.rotate(ang)
        p.scale(s, s)
        wag = math.sin(t * 4.2) * 9
        body = QPainterPath()
        body.moveTo(58, 0)
        body.cubicTo(40, -21, -18, -19, -44, 0)
        body.cubicTo(-18, 19, 40, 21, 58, 0)
        tail = QPainterPath()
        tail.moveTo(-40, 0)
        tail.cubicTo(-60, -6, -74, -22 + wag, -86, -18 + wag)
        tail.cubicTo(-74, -4 + wag * 0.4, -74, 4 + wag * 0.4, -86, 18 + wag)
        tail.cubicTo(-74, 22 + wag, -60, 6, -40, 0)
        fins = QPainterPath()
        fins.addEllipse(QRectF(8, -26 - wag * 0.2, 22, 12))
        fins.addEllipse(QRectF(8, 14 + wag * 0.2, 22, 12))
        p.setPen(Qt.PenStyle.NoPen)
        for path, al in ((tail, 70), (fins, 60), (body, 105)):
            gr = QLinearGradient(-60, 0, 60, 0)
            gr.setColorAt(0.0, QColor(r, g, b, al // 2))
            gr.setColorAt(1.0, QColor(min(255, r + 60), min(255, g + 60), min(255, b + 60), al))
            p.fillPath(path, QBrush(gr))
        p.save()
        p.setClipPath(body)                                   # líneas de holograma
        p.setPen(QPen(QColor(255, 255, 255, 34), 1))
        for ly in range(-22, 23, 4):
            line(p, -50, ly, 60, ly)
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        for wd, al in ((7, 26), (1.4, 120)):
            p.setPen(QPen(QColor(r, g, b, al), wd))
            p.drawPath(body)
            p.drawPath(tail)
        p.restore()

    def _fog_sprite(self, c, ratio):
        """La bruma es un degradado radial de radio R visto a través de una elipse R×hh.
        Se pre-renderiza una vez con la misma proporción y se escala (resultado idéntico)."""
        key = (tuple(c), round(ratio, 3))
        spr = self._fog_sprites.get(key)
        if spr is None:
            n = 512
            m = max(2, int(round(n * ratio)))
            img = QImage(n, m, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(QColor(0, 0, 0, 0))
            q = QPainter(img)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            g = QRadialGradient(QPointF(n / 2, m / 2), n / 2)
            g.setColorAt(0.0, QColor(*c, 30))
            g.setColorAt(1.0, QColor(*c, 0))
            q.setPen(Qt.PenStyle.NoPen)
            q.setBrush(QBrush(g))
            q.drawEllipse(QPointF(n / 2, m / 2), n / 2, m / 2)
            q.end()
            spr = self._fog_sprites[key] = img          # QImage: se dibuja también desde el hilo de fondo
        return spr

    def draw(self, p, w, h, t, dt, core):
        calm = not fx_on()
        hz = self.hz
        p.save()
        p.setCompositionMode(PLUS)
        p.setPen(Qt.PenStyle.NoPen)

        # pilares de luz que suben al cielo, con pulsos de energía
        for x, top, c, bw, ph in self.beams:
            k = 0.65 + 0.35 * math.sin(t * 0.8 + ph)
            g = QLinearGradient(x - bw / 2, 0, x + bw / 2, 0)
            g.setColorAt(0.0, QColor(*c, 0))
            g.setColorAt(0.5, QColor(*c, int(46 * k)))
            g.setColorAt(1.0, QColor(*c, 0))
            p.fillRect(QRectF(x - bw / 2, 0, bw, top), QBrush(g))
            p.fillRect(QRectF(x - 1.2, 0, 2.4, top), QColor(min(255, c[0] + 80), min(255, c[1] + 80), 255, int(90 * k)))
            py_ = top - ((t * 260 + ph * 100) % max(1.0, top))
            pg = QLinearGradient(0, py_ - 60, 0, py_ + 10)
            pg.setColorAt(0.0, QColor(*c, 0))
            pg.setColorAt(1.0, QColor(255, 255, 255, 120))
            p.fillRect(QRectF(x - 2.5, py_ - 60, 5, 70), QBrush(pg))

        # reflectores que barren la bruma
        for x, y, ph, c in self.search:
            ang = math.radians(-90 + 38 * math.sin(t * 0.22 + ph))
            ln = h * 0.95
            spread = math.radians(5.5)
            far1 = QPointF(x + math.cos(ang - spread) * ln, y + math.sin(ang - spread) * ln)
            far2 = QPointF(x + math.cos(ang + spread) * ln, y + math.sin(ang + spread) * ln)
            g = QLinearGradient(QPointF(x, y), QPointF(x + math.cos(ang) * ln, y + math.sin(ang) * ln))
            g.setColorAt(0.0, QColor(*c, 30 if calm else 46))
            g.setColorAt(1.0, QColor(*c, 0))
            p.setBrush(QBrush(g))
            p.drawPolygon(QPolygonF([QPointF(x, y), far1, far2]))

        # vallas holográficas: color que deriva, barra de escaneo y parpadeo de señal
        for x, y, bw, bh, ph in self.boards:
            hue = (0.78 + 0.12 * math.sin(t * 0.45 + ph)) % 1.0
            c = QColor.fromHsvF(hue, 0.8, 1.0, 0.13 + 0.05 * math.sin(t * 6 + ph * 3))
            p.fillRect(QRectF(x, y, bw, bh), c)
            sy = y + ((t * 50 + ph * 120) % max(1.0, bh))
            p.fillRect(QRectF(x, sy, bw, 3), QColor(170, 225, 255, 70))
            p.fillRect(QRectF(x, sy - 4, bw, 11), QColor(60, 210, 255, 16))
            if not calm and math.sin(t * 1.7 + ph * 5) > 0.985:
                p.fillRect(QRectF(x + bw * 0.1, y + bh * 0.3, bw * 0.8, 3), QColor(255, 255, 255, 140))

        # ventanas que parpadean (agrupadas por color: una llamada por color) y balizas rojas
        lit = {}
        for x, y, c, ph, sp in self.flick:
            if math.sin(t * sp + ph) > 0.15:
                key = (c.red() >> 4, c.green() >> 4, c.blue() >> 4, c.alpha() >> 4)   # colores casi iguales
                lit.setdefault(key, (c, []))[1].append(QRectF(x, y, 3, 5))
        for c, rects in lit.values():
            p.setBrush(c)
            p.drawRects(rects)
        for x, y, ph in self.beacons:
            k = max(0.0, math.sin(t * 2.4 + ph)) ** 6
            if k > 0.02:
                rg = QRadialGradient(QPointF(x, y), 14)
                rg.setColorAt(0.0, QColor(255, 60, 60, int(230 * k)))
                rg.setColorAt(1.0, QColor(255, 0, 0, 0))
                p.setBrush(QBrush(rg))
                p.drawEllipse(QPointF(x, y), 14, 14)
        p.restore()

        # rótulos de neón: zumbido (brillo) y fallos breves (se apagan un instante)
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        limit = 0.97 if calm else 0.86
        for x, y, sw, sh, c, ph, faulty in self.signs:
            rect = QRectF(x, y, sw, sh)
            v = math.sin(t * 11.3 + ph * 7) * math.sin(t * 2.7 + ph)
            if faulty and v > limit:
                p.fillRect(rect.adjusted(-2, -2, 2, 2), QColor(6, 5, 12, 205))
            else:
                buzz = 0.5 + 0.5 * math.sin(t * 3.0 + ph)
                p.setCompositionMode(PLUS)
                p.fillRect(rect, QColor(*c, int(10 + 16 * buzz)))
                p.setCompositionMode(OVER)
        p.restore()

        # peces holográficos flotando entre las torres
        for x0, y0, v, s, c, ph, d in self.koi:
            x = (x0 + d * v * t) % (w + 320) - 160
            y = y0 + math.sin(t * 0.5 + ph) * 22
            tilt = math.degrees(math.atan2(math.cos(t * 0.5 + ph) * 11, v)) * 0.6
            self._koi(p, x, y, s, (0 if d > 0 else 180) + (tilt if d > 0 else -tilt), t + ph, c)

        # spinners: faros, luces traseras y estela
        p.save()
        p.setCompositionMode(PLUS)
        for x0, y0, depth, v, ph in self.cars:
            x = (x0 + v * t) % (w + 260) - 130
            y = y0 + math.sin(t * 0.9 + ph) * 4 * depth
            d = 1 if v > 0 else -1
            ln = 70 * depth
            tg = QLinearGradient(x, 0, x - d * ln, 0)
            tg.setColorAt(0.0, QColor(255, 60, 70, int(170 * depth)))
            tg.setColorAt(1.0, QColor(255, 60, 70, 0))
            p.fillRect(QRectF(min(x, x - d * ln), y - 1, ln, 2.2 * depth), QBrush(tg))
            hg = QRadialGradient(QPointF(x + d * 4 * depth, y), 16 * depth)
            hg.setColorAt(0.0, QColor(255, 250, 230, int(220 * depth)))
            hg.setColorAt(1.0, QColor(160, 210, 255, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(hg))
            p.drawEllipse(QPointF(x + d * 4 * depth, y), 16 * depth, 16 * depth)
        p.restore()

        # niebla que se desplaza lentamente entre las capas
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for y, hh, sp, c, x0 in self.fog:
            x = (x0 + t * sp) % (w * 1.6) - w * 0.3
            # misma bruma (degradado radial recortado en elipse), pre-renderizada una vez
            rx = w * 0.45
            spr = self._fog_sprite(c, hh / rx)
            p.drawImage(QRectF(x - rx, y - hh, rx * 2, hh * 2), spr, QRectF(0, 0, spr.width(), spr.height()))
        p.restore()

        # reflejos del suelo mojado que ondulan
        p.save()
        p.setCompositionMode(PLUS)
        buckets = {}                                     # misma ondulación ≈ mismo lápiz: una llamada
        for x, y, length, ph, color in self.ripples:
            wave = 0.45 + 0.55 * math.sin(t * 1.7 + ph)
            wq = round(wave * 6) / 6
            drift = math.sin(t * 0.55 + ph) * 22
            x1 = (x + drift) % w
            x2 = x1 + length * (0.78 + wave * 0.35)
            seg = buckets.setdefault((QColor(color).rgba(), wq), [])
            if x2 <= w:
                seg.append(QLineF(x1, y, x2, y))
            else:
                seg.append(QLineF(x1, y, w, y))
                seg.append(QLineF(0, y, x2 - w, y))
        for (rgba, wq), segs in buckets.items():
            c = QColor.fromRgba(rgba)
            c.setAlpha(int(c.alpha() * wq))
            p.setPen(QPen(c, 0.8 + wq * 0.8))
            p.drawLines(segs)
        # salpicaduras de lluvia sobre la pasarela
        p.setBrush(Qt.BrushStyle.NoBrush)
        for x, y, ph, per in self.splashes:
            age = ((t / per) + ph) % 1.0
            if age < 0.45:
                k = age / 0.45
                p.setPen(QPen(QColor(170, 220, 255, int(110 * (1 - k))), 1))
                p.drawEllipse(QPointF(x, y), 2 + 10 * k, (2 + 10 * k) * 0.3)
        p.restore()

        # lluvia en dos capas (lejana fina, cercana gruesa)
        p.save()
        # (vectorizada: una sola llamada de dibujo por capa en vez de una por gota)
        for arr, slope, pen in ((self._rain[0], 0.1, QPen(QColor(150, 200, 255, 34), 1)),
                                (self._rain[1], 0.16, QPen(QColor(185, 220, 255, 58), 1.4))):
            if not len(arr):
                continue
            yy = (arr[:, 1] + t * arr[:, 3]) % h
            xx = (arr[:, 0] - yy * slope) % w
            x2, y2 = xx - arr[:, 2] * slope, yy + arr[:, 2]
            p.setPen(pen)
            p.drawLines([QLineF(a, b, c, d) for a, b, c, d in zip(xx.tolist(), yy.tolist(), x2.tolist(), y2.tolist())])
        p.restore()

        # ráfagas de glitch (cada ~2.8 s, duran 0.18 s) — desactivadas en vista cómoda
        gt = t % 2.8
        if gt < 0.18 and not calm:
            p.save()
            p.setCompositionMode(PLUS)
            rr = random.Random(int(t / 2.8))
            for _ in range(8):
                gy = rr.uniform(0, h)
                gh = rr.uniform(3, 26)
                gw = rr.uniform(0.2, 1.0) * w
                gx0 = rr.uniform(0, w - gw * 0.5)
                p.fillRect(QRectF(gx0, gy, gw, gh), QColor(30, 70, 255, 70))
                p.fillRect(QRectF(rr.uniform(0, w), gy + gh * 0.4, rr.uniform(60, 420), 2),
                           rr.choice([QColor(0, 255, 255, 190), QColor(255, 0, 170, 190)]))
            p.restore()

class NeuralScene:
    """Segunda piel viva: zonas que respiran bajo la capa, reflejos líquidos que corren,
    ondas suaves al cambiar de estado y tensión de la superficie cuando el núcleo gira."""

    def __init__(self, data, w, h):
        self.cells = data.get("cells", [])
        self.flows = []
        for pts, speed, phase, length in data.get("flows", []):
            path = QPainterPath()
            path.moveTo(*pts[0])
            path.cubicTo(QPointF(*pts[1]), QPointF(*pts[2]), QPointF(*pts[3]))
            self.flows.append((path, speed, phase, length))

    def draw(self, p, w, h, t, dt, core):
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        # 1) zonas que respiran o se desplazan bajo la capa exterior
        for x, y, r, ph, sp, ax, ay in self.cells:
            k = 0.5 + 0.5 * math.sin(t * sp + ph)
            cx = x + math.sin(t * 0.13 + ph) * ax
            cy = y + math.cos(t * 0.11 + ph * 1.3) * ay
            rr = r * (0.9 + 0.12 * k)
            g = QRadialGradient(QPointF(cx, cy), rr, QPointF(cx - rr * 0.3, cy - rr * 0.35))
            g.setColorAt(0.0, QColor(74, 62, 104, int(14 + 30 * k)))
            g.setColorAt(0.5, QColor(22, 16, 36, int(10 + 16 * k)))
            g.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setBrush(QBrush(g))
            p.drawEllipse(QPointF(cx, cy), rr, rr)

        # 2) ondas de la piel cuando TARS cambia de estado (nacen en el núcleo)
        ccx, ccy = core.core_center
        p.setBrush(Qt.BrushStyle.NoBrush)
        for t0 in core.ripples:
            age = t - t0
            if age < 0:
                continue
            fade = max(0.0, 1.0 - age / 2.4)
            r = core.core_radius * 0.92 + age * 240
            p.setPen(QPen(QColor(0, 0, 0, int(125 * fade)), 16))
            p.drawEllipse(QPointF(ccx, ccy), r, r)
            p.setPen(QPen(QColor(205, 190, 255, int(60 * fade)), 1.4))
            p.drawEllipse(QPointF(ccx, ccy), r - 7, r - 7)

        # 3) tensión: la membrana se estira alrededor del núcleo al girar
        ten = core.tension
        if ten > 0.03:
            for i in range(6):
                rad = core.core_radius * (1.16 + i * 0.065)
                base = -math.degrees(core.angle_y) * (1.0 + i * 0.15) + i * 61
                span = 24 + 100 * ten
                p.setPen(QPen(QColor(0, 0, 0, int(120 * ten)), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                arc(p, ccx, ccy, rad + 3, base, span)
                p.setPen(QPen(QColor(222, 212, 255, int(70 * ten)), 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                arc(p, ccx, ccy, rad, base, span)

        # 4) reflejos líquidos que corren por la superficie
        p.setCompositionMode(PLUS)
        for path, sp, ph, ln in self.flows:
            head = (t * sp + ph) % 1.4 - 0.2
            prev = None
            n = 10
            for i in range(n + 1):
                s = head - ln * (1 - i / n)
                if s < 0.0 or s > 1.0:
                    prev = None
                    continue
                pt = path.pointAtPercent(s)
                if prev is not None:
                    a = i / n
                    p.setPen(QPen(QColor(232, 226, 255, int(64 * a * a)), 0.8 + 2.4 * a,
                                  Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    p.drawLine(prev, pt)
                prev = pt
        p.restore()

SCENES = {"glass": GlassScene, "forged": ForgedScene, "led": CyberScene, "neural": NeuralScene}
