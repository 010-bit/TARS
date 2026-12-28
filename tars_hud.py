"""Núcleo 3D del HUD (escenas, sprites, hilos de pintado). Los paneles, barras, botones y el marco de
entrada están en tars_hud_controles.py; se reexportan aquí para no romper importaciones antiguas.
"""
import math
import time
import random
import datetime
import threading
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout,
                             QLineEdit, QPushButton)
from PyQt6.QtCore import Qt, QPoint, QPointF, QRectF, QLineF, QTimer
from PyQt6.QtGui import (QPainter, QColor, QPen, QBrush, QPolygonF, QPixmap, QRadialGradient, QLinearGradient, QConicalGradient, QPainterPath,
                         QFontMetricsF, QRegion, QImage)
import numpy as np

from tars_estado import (
    VERSION,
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
from tars_hud_controles import (  # noqa: F401  (reexportados)
    CachedChrome,
    HUDBar,
    HUDButton,
    HUDPanel,
    InputFrame,
    bg_dim,
    theme_signature,
)


# ==================== SPRITES DE BRILLO (más rápidos que degradados en cada fotograma) ====================
GLOW_SIZE = 256
_glow_cache = {}


def _radial_sprite(key, stops):
    pm = _glow_cache.get(key)
    if pm is None:
        img = QImage(GLOW_SIZE, GLOW_SIZE, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor(0, 0, 0, 0))
        q = QPainter(img)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = QRadialGradient(GLOW_SIZE / 2, GLOW_SIZE / 2, GLOW_SIZE / 2)
        for pos, c in stops:
            g.setColorAt(pos, c)
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QBrush(g))
        q.drawEllipse(QPointF(GLOW_SIZE / 2, GLOW_SIZE / 2), GLOW_SIZE / 2, GLOW_SIZE / 2)
        q.end()
        if len(_glow_cache) > 32:
            _glow_cache.clear()
        pm = _glow_cache[key] = QPixmap.fromImage(img)
    return pm


def glow_sprite(color_hex):
    """Halo radial del color pedido a opacidad completa (la opacidad real se aplica al dibujar)."""
    c = QColor(color_hex)
    return _radial_sprite(("glow", color_hex), ((0.0, c), (1.0, QColor(0, 0, 0, 0))))


def flash_sprite(primary_hex):
    return _radial_sprite(("flash", primary_hex), ((0.0, QColor(255, 255, 255, 150)),
                                                   (0.4, hexa(primary_hex, 90)), (1.0, QColor(0, 0, 0, 0))))


_FRAGMENTS_OK = [True]
_dot_cache = {}
_SS = 2.0                      # los sprites se dibujan al doble y se reducen: bordes nítidos


def _dot_sprite(r, g, b, a, diameter):
    d = round(diameter * 2) / 2                      # medio píxel de precisión
    key = (r, g, b, a, d)
    pm = _dot_cache.get(key)
    if pm is None:
        n = int(math.ceil(d * _SS)) + 4
        img = QImage(n, n, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor(0, 0, 0, 0))
        q = QPainter(img)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QColor(r, g, b, a))
        q.drawEllipse(QPointF(n / 2, n / 2), d * _SS / 2, d * _SS / 2)
        q.end()
        if len(_dot_cache) > 400:
            _dot_cache.clear()
        pm = _dot_cache[key] = QPixmap.fromImage(img)
    return pm


def _stamp(p, pts, r, g, b, a, diameter):
    """Dibuja muchos círculos iguales de una vez (equivale a drawPoints con pluma redonda)."""
    if not pts:
        return
    spr = _dot_sprite(r, g, b, a, diameter)
    src = QRectF(0, 0, spr.width(), spr.height())
    if _FRAGMENTS_OK[0]:
        try:
            Frag = QPainter.PixmapFragment
            k = 1.0 / _SS
            p.drawPixmapFragments([Frag.create(QPointF(x, y), src, k, k, 0, 1) for x, y in pts], spr)
            return
        except Exception:
            _FRAGMENTS_OK[0] = False
    p.setPen(QPen(QColor(r, g, b, a), diameter, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawPoints(QPolygonF([QPointF(x, y) for x, y in pts]))


def _draw_beads(p, sx, sy, sizes, alphas, tone, accn, rim):
    """Gotas del tema Simbionte. Se agrupan por sprite (tamaño redondeado a medio píxel y color)
    y cada grupo va en UNA llamada (drawPixmapFragments); los grupos se dibujan de lejos a
    cerca según su profundidad media. Antes iba casi gota a gota (cientos de llamadas)."""
    n = len(sx)
    if not n:
        return
    xs, ys, al = sx.tolist(), sy.tolist(), alphas.tolist()
    q = np.round(np.asarray(sizes, dtype=float) * 2.0) / 2.0
    acc_mask = (np.asarray(tone) < 0.16).tolist()
    groups = {}
    for i, (sz, is_acc) in enumerate(zip(q.tolist(), acc_mask)):
        groups.setdefault((sz, is_acc), []).append(i)
    Frag = QPainter.PixmapFragment
    for (sz, is_acc), idx in sorted(groups.items(), key=lambda kv: sum(kv[1]) / len(kv[1])):
        spr = bead_sprite(sz, accn if is_acc else rim)
        src = QRectF(0, 0, spr.width() / spr.devicePixelRatio(), spr.height() / spr.devicePixelRatio())
        if _FRAGMENTS_OK[0]:
            try:
                p.drawPixmapFragments([Frag.create(QPointF(xs[k], ys[k]), src, 1, 1, 0, al[k]) for k in idx], spr)
                continue
            except Exception:
                _FRAGMENTS_OK[0] = False
        for k in idx:
            p.setOpacity(al[k])
            p.drawPixmap(QPointF(xs[k] - src.width() / 2, ys[k] - src.height() / 2), spr)
        p.setOpacity(1.0)


# ==================== ESCENA EN SEGUNDO PLANO ====================
import os as _os
_EMPTY_PAINT = _os.getenv("TARSPERF_EMPTY") == "1"
GL_CACHE = _os.getenv("TARSPERF_GL_CACHE", "1") == "1"        # con OpenGL: escena en textura a sus FPS
GL_DIRECT = _os.getenv("TARSPERF_GL_DIRECT", "1") == "1"      # con OpenGL: escena directa en la GPU
GL_SAMPLES = int(_os.getenv("TARSPERF_GL_SAMPLES", "4"))
# Medido en un PC real: con un hilo aparte el GIL de Python hace que núcleo y escena se esperen
# y va PEOR (23 frente a 44 FPS). Por defecto la escena se dibuja en el hilo de la interfaz,
# pero solo a «FPS de la escena» y en su propia capa.
SCENE_THREAD = _os.getenv("TARSPERF_SCENE_THREAD", "0") == "1"
SCENE_FORMAT = {"rgb32": QImage.Format.Format_RGB32, "argb": QImage.Format.Format_ARGB32_Premultiplied}.get(
    _os.getenv("TARSPERF_SCENE_FORMAT", "rgb32"), QImage.Format.Format_RGB32)
if _os.getenv("TARSPERF_SWITCH"):
    import sys as _sys
    _sys.setswitchinterval(float(_os.getenv("TARSPERF_SWITCH")))


class SceneWorker:
    """Dibuja «fondo + escena animada» en un QImage desde un hilo propio. PyQt suelta el GIL
    mientras Qt pinta, así que esto corre en paralelo con el núcleo y los paneles. La interfaz
    solo copia la última imagen terminada (QPainter sobre QImage es seguro entre hilos)."""

    def __init__(self):
        self.cv = threading.Condition()
        self.job = None
        self.result = None
        self.busy = False
        self.ms = 0.0
        if SCENE_THREAD:
            threading.Thread(target=self._run, name="tars-escena", daemon=True).start()

    def idle(self):
        with self.cv:
            return not self.busy and self.job is None

    def submit(self, *job):
        with self.cv:
            self.job = job
            self.cv.notify()

    def ready(self):
        with self.cv:
            return self.result is not None

    def take(self):
        with self.cv:
            res, self.result = self.result, None
            return res

    def _run(self):
        while True:
            with self.cv:
                while self.job is None:
                    self.cv.wait()
                job, self.job = self.job, None
                self.busy = True
            try:
                img = self._render(*job)
            except Exception:
                LOGGER.exception("Fallo dibujando la escena de fondo")
                img = None
            with self.cv:
                self.busy = False
                if img is not None:
                    self.result = img

    def _render(self, bg, scene, w, h, dpr, ox, oy, t, dt, dim, core):
        if bg is None:
            return None
        t0 = time.perf_counter()
        img = QImage(int(w * dpr), int(h * dpr), QImage.Format.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(dpr)
        q = QPainter(img)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        q.drawImage(QPointF(ox, oy), bg)
        if scene is not None:
            scene.draw(q, w, h, t, dt, core)
        if dim:
            q.fillRect(QRectF(0, 0, w, h), QColor(0, 0, 0, int(dim * 2.55)))
        q.end()
        out = img.convertToFormat(SCENE_FORMAT) if SCENE_FORMAT != img.format() else img
        out.setDevicePixelRatio(dpr)
        self.ms += ((time.perf_counter() - t0) * 1000.0 - self.ms) * 0.2
        return out


# ==================== NÚCLEO VIVO + HUD CENTRAL ====================
class _CoreBase:
    """Núcleo 3D + HUD central. Se puede girar arrastrando con el ratón (con inercia),
    acercar/alejar con la rueda y restablecer con doble clic, en todos los temas."""
    DRAG_GAIN = 0.0085            # radianes por píxel arrastrado

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.points = []
        self.angle_x = 0.0
        self.angle_y = 0.0
        self.time_elapsed = 0.0
        self.tars_state = "idle"

        # fondos
        self.size_key = (0, 0)
        self.pix_cache = {}
        self.scenes = {}
        self.dt = 0.016
        self.transition = 0.0          # destello al cambiar de tema

        self.mouse_x = 0.0
        self.mouse_y = 0.0
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.bg_offset_x = 0.0
        self.bg_offset_y = 0.0
        self.breath = 0.0
        self.ring_a = 0.0              # ángulo de los anillos HUD
        self.boost_until = 0.0         # giro rápido momentáneo (easter eggs, código Konami)
        self.voice = 0.0               # envolvente de voz suavizada
        self.voice_target = 0.0
        self.voice_clock = 0.0
        self.hex_txt = "0x3F2A"
        self.hex_clock = 0.0
        self.fps_smooth = 60.0

        # giro manual con inercia, zoom y respuesta de la piel
        self.dragging = False
        self.drag_last = None
        self.drag_time = 0.0
        self.spin_x = 0.0              # velocidad angular aportada por el usuario (rad/s)
        self.spin_y = 0.0
        self.zoom = 1.0
        self.tension = 0.0             # 0..1: cuánto se estira la piel al girar
        self.last_state = "idle"
        self.ripples = []              # instantes en que cambió el estado (ondas de la piel)
        self.ripple_energy = 0.0
        self.core_center = (0.0, 0.0)
        self.core_radius = 100.0
        self._hand = False
        # límites para que las lecturas no queden debajo de los paneles (los fija la ventana)
        self.safe_left = 0.0
        self.safe_right = 1e9
        self.clock_right = None

        for i in range(7):
            r = 115 + i * 26
            tilt_x = random.uniform(0, math.pi)
            tilt_y = random.uniform(0, math.pi)
            for a in range(0, 360, 7):
                rad = math.radians(a)
                x = r * math.cos(rad)
                y = r * math.sin(rad)
                z = random.uniform(-10, 10)
                cx, sx = math.cos(tilt_x), math.sin(tilt_x)
                y1 = y * cx - z * sx
                z1 = y * sx + z * cx
                cy, sy = math.cos(tilt_y), math.sin(tilt_y)
                rx = x * cy + z1 * sy
                rz = -x * sy + z1 * cy
                self.points.append({"ox": rx, "oy": y1, "oz": rz, "x": rx, "y": y1, "z": rz,
                                    "phase": random.uniform(0, 20), "jitter": random.uniform(0.7, 1.2),
                                    "tone": random.random(), "kind": "ring"})

        for _ in range(450):
            theta = random.uniform(0, math.pi * 2)
            phi = math.acos(random.uniform(-1, 1))
            r = random.uniform(25, 210)
            px = r * math.sin(phi) * math.cos(theta)
            py = r * math.sin(phi) * math.sin(theta)
            pz = r * math.cos(phi)
            self.points.append({"ox": px, "oy": py, "oz": pz, "x": px, "y": py, "z": pz,
                                "phase": random.uniform(0, 20), "jitter": random.uniform(0.8, 1.2),
                                "tone": random.random(), "kind": "sphere"})

        # Partículas en NumPy: posición base, actual y atributos (cálculo vectorizado).
        self.P0 = np.array([[q["ox"], q["oy"], q["oz"]] for q in self.points], dtype=np.float64)
        self.P = self.P0.copy()
        self.phase = np.array([q["phase"] for q in self.points])
        self.jitter = np.array([q["jitter"] for q in self.points])
        self.tone = np.array([q["tone"] for q in self.points])
        is_ring = np.array([q["kind"] == "ring" for q in self.points])
        self.kind_mask = {"full": np.ones(len(self.points), bool), "rings": is_ring, "sphere": ~is_ring}
        self.lite_mask = np.arange(len(self.points)) % 2 == 0
        self.points = []                           # ya no se usa la lista de diccionarios

        # modo juego / pausa / indicadores del HUD (los fija la ventana)
        self.lite = False              # modo juego: menos partículas, sin escena animada
        self.paused = False            # ventana minimizada: no se anima nada
        self.link = ("unset", 0)       # estado del enlace con el servidor de modelos
        self.profile_label = ""
        self.game_label = ""
        self.watch_label = ""          # «◉ VIENDO TU PANTALLA» cuando la vigilancia está activa
        self.mode_label = ""           # modo de actividad activo («◇ MODO ESTUDIO»)
        self.mic_level = 0.0
        self.show_perf = False
        self.perf_lines = []
        self.perf_ms = {"fondo": 0.0, "escena": 0.0, "núcleo": 0.0, "hud": 0.0}
        self.core_ms = {"halo": 0.0, "retícula": 0.0, "proyección": 0.0, "enlaces": 0.0, "partículas": 0.0}
        # pintado por capas: el fondo + escena se dibujan en un pixmap a «FPS de la escena» y
        # las zonas tapadas por paneles se repintan a «FPS de los paneles» (ver _request_paint)
        self.cover_rects = []          # rectángulos de los paneles (los fija la ventana)
        self.img_cache = {}            # fondos como QImage (los usa el hilo que dibuja la escena)
        self._scene_worker = SceneWorker()
        self._layer_img = None
        self._layer = None
        self._layer_dirty = True
        self._layer_clock = 0.0
        self._layer_dt = 0.0
        self._full_clock = 0.0
        self.scene_time = 0.0
        self.rank = np.random.default_rng(7).permutation(len(self.P0)) / max(1, len(self.P0))

    # ---------- interacción: girar, acercar, restablecer ----------
    def _over_core(self, pos):
        cx, cy = self.core_center
        return math.hypot(pos.x() - cx, pos.y() - cy) <= self.core_radius * 1.12

    def _set_hand(self, on):
        if on != self._hand:
            self._hand = on
            if on:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.unsetCursor()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._over_core(event.position()):
            self.dragging = True
            self.drag_last = event.position()
            self.drag_time = time.perf_counter()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        pos = event.position()
        self.mouse_x = pos.x()
        self.mouse_y = pos.y()
        if self.dragging and self.drag_last is not None:
            now = time.perf_counter()
            dt = max(1e-3, now - self.drag_time)
            ay = (pos.x() - self.drag_last.x()) * self.DRAG_GAIN
            ax = (pos.y() - self.drag_last.y()) * self.DRAG_GAIN
            self.angle_y += ay
            self.angle_x += ax
            self.spin_y = max(-12.0, min(12.0, 0.6 * self.spin_y + 0.4 * ay / dt))
            self.spin_x = max(-12.0, min(12.0, 0.6 * self.spin_x + 0.4 * ax / dt))
            self.drag_last = pos
            self.drag_time = now
        else:
            self._set_hand(self._over_core(pos))

    def mouseReleaseEvent(self, event):
        if self.dragging:
            self.dragging = False
            if time.perf_counter() - self.drag_time > 0.12:      # soltó quieto: sin inercia
                self.spin_x = self.spin_y = 0.0
            self._hand = False
            self._set_hand(self._over_core(event.position()))
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self._over_core(event.position()):
            self.reset_orientation()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event):
        if self._over_core(event.position()) and event.angleDelta().y():
            self.zoom = max(0.6, min(1.6, self.zoom * (1.1 if event.angleDelta().y() > 0 else 1 / 1.1)))
            event.accept()
            return
        super().wheelEvent(event)

    @property
    def ez(self):
        """Zoom efectivo: rueda del ratón × «Tamaño del núcleo»."""
        return self.zoom * vis("core_size") / 100.0

    def reset_orientation(self):
        self.angle_x = self.angle_y = 0.0
        self.spin_x = self.spin_y = 0.0
        self.zoom = 1.0

    def on_theme_changed(self):
        self.transition = 1.0

    # ---------- fondos: pedir, recibir y convertir ----------
    def _ensure_backgrounds(self, w, h):
        if self.size_key != (w, h):
            self.size_key = (w, h)
            self.pix_cache.clear()
            self.scenes.clear()
            BG.forget_other_sizes(w, h)
            order = [theme["style"]] + [s for s in BUILDERS if s != theme["style"]]
            for s in order:
                BG.request(s, w, h)
        for s in BUILDERS:
            if s not in self.pix_cache:
                res = BG.get(s, w, h)
                if res:
                    img, data = res
                    self.pix_cache[s] = QPixmap.fromImage(img)
                    self.img_cache[s] = img
                    self.scenes[s] = SCENES[s](data, w, h)

    # ---------- animación ----------
    def update_animation(self, dt):
        w, h = self.width(), self.height()
        if w < 120 or self.paused:
            return
        self.dt = dt
        self._ensure_backgrounds(w, h)

        self.time_elapsed += dt
        self.breath += dt * 0.75
        self.fps_smooth += (1.0 / max(dt, 1e-4) - self.fps_smooth) * 0.05
        self.transition = max(0.0, self.transition - dt * 1.4)

        cx = w / 2
        cy = h / 2 - h * 0.028
        max_off = 22
        if not self.dragging:                      # al arrastrar, el núcleo no se desplaza
            tx = max(-max_off, min(max_off, ((self.mouse_x - cx) / max(cx, 1)) * max_off))
            ty = max(-max_off, min(max_off, ((self.mouse_y - cy) / max(cy, 1)) * max_off))
            self.offset_x += (tx - self.offset_x) * 0.05
            self.offset_y += (ty - self.offset_y) * 0.05
            self.bg_offset_x += (-tx * 0.28 - self.bg_offset_x) * 0.025
            self.bg_offset_y += (-ty * 0.28 - self.bg_offset_y) * 0.025
        self.core_center = (cx + self.offset_x, cy + self.offset_y)
        self.core_radius = min(w, h) * 0.36 * self.ez

        if self.tars_state == "thinking":
            speed, ring_speed = 0.35, 150.0
        elif self.tars_state == "speaking":
            speed, ring_speed = 0.55, 60.0
        elif self.tars_state == "listening":
            speed, ring_speed = 0.18, 40.0
        else:
            speed, ring_speed = 0.09, 18.0
        speed *= spin_factor()
        if self.boost_until and time.monotonic() < self.boost_until:
            speed = max(speed, 0.09) * 14.0
            ring_speed *= 8.0
        self.angle_x += speed * dt
        self.angle_y += speed * 0.7 * dt
        if not self.dragging:                      # inercia del giro manual
            self.angle_x += self.spin_x * dt
            self.angle_y += self.spin_y * dt
            decay = math.exp(-dt * 1.6)
            self.spin_x *= decay
            self.spin_y *= decay
        self.ring_a = (self.ring_a + ring_speed * dt) % 3600.0

        # la piel se tensa con el giro y ondula al cambiar de estado
        target = min(1.0, (abs(self.spin_x) + abs(self.spin_y)) / 5.0)
        self.tension += (target - self.tension) * min(1.0, dt * 5.0)
        if self.tars_state != self.last_state:
            self.last_state = self.tars_state
            self.ripples = (self.ripples + [self.time_elapsed])[-4:]
            self.ripple_energy = 1.0
        self.ripple_energy = max(0.0, self.ripple_energy - dt * 0.7)
        self.ripples = [r for r in self.ripples if self.time_elapsed - r < 2.4]

        # voz: envolvente aleatoria mientras habla
        self.voice_clock -= dt
        if self.voice_clock <= 0:
            self.voice_clock = 0.07
            if self.tars_state == "speaking":
                self.voice_target = random.uniform(0.35, 1.0)
            elif self.tars_state == "listening":          # el núcleo responde a tu voz
                self.voice_target = min(1.0, self.mic_level * 1.4)
            else:
                self.voice_target = 0.0
        self.voice += (self.voice_target - self.voice) * min(1.0, dt * 14.0)

        self.hex_clock -= dt
        if self.hex_clock <= 0:
            self.hex_clock = 0.6
            self.hex_txt = "0x%04X" % random.randint(0, 0xFFFF)

        breath_scale = 1.0 + math.sin(self.breath) * 0.025
        t = self.time_elapsed
        P0, P = self.P0, self.P
        if theme["style"] in ("neural", "forged"):             # movimiento orgánico
            wave = np.sin(t * 2.0 + self.phase) * 10.0 * self.jitter
            P[:, 0] = P0[:, 0] * breath_scale + wave * 0.5
            P[:, 1] = P0[:, 1] * breath_scale + wave
            P[:, 2] = P0[:, 2] * breath_scale + wave * 0.3
        else:
            scale = (0.75 if self.tars_state == "thinking" else 1.0) * breath_scale
            k = min(1.0, dt * 3.5)
            P[:, 0] += (P0[:, 0] * scale + np.sin(t * 1.2 + self.phase) * 2.0 * self.jitter - P[:, 0]) * k
            P[:, 1] += (P0[:, 1] * scale + np.cos(t * 1.4 + self.phase) * 2.0 * self.jitter - P[:, 1]) * k
            P[:, 2] += (P0[:, 2] * scale - P[:, 2]) * k
        self._request_paint(dt)

    def _request_paint(self, dt):
        """Repinta lo necesario: el núcleo a FPS completos; lo que hay bajo los paneles, a
        «FPS de los paneles». El fondo animado se recalcula a «FPS de la escena»."""
        self._layer_clock += dt
        self._layer_dt += dt
        self._full_clock += dt
        self.scene_time += dt * vis("bg_speed") / 100.0
        if self._layer_clock >= 1.0 / max(1, vis("scene_fps")):
            self._layer_clock = 0.0
            self._layer_dirty = True
        w, h = self.width(), self.height()
        if self._full_clock >= 1.0 / max(1, vis("panel_fps")) or self.transition > 0 or self.show_perf:
            self._full_clock = 0.0
            self.update()                              # todo, también lo de debajo de los paneles
            return
        if self._scene_worker.ready() or self._layer_img is None:
            region = QRegion(0, 0, w, h)               # llegó un fondo nuevo: toda la pantalla
        else:
            # Entre fotogramas del fondo solo cambia el núcleo, la cabecera y el pie: repintar
            # solo eso ahorra la mayor parte del trabajo de píxeles a 1080p.
            cx, cy = self.core_center
            base_r = min(w, h) * 0.36 * self.ez
            hw = base_r * 1.17 + 260
            hh = max(base_r * 1.25, 315 * self.ez) + 40
            region = QRegion(int(cx - hw), int(cy - hh), int(2 * hw), int(2 * hh))
            region = region.united(QRegion(0, 0, w, int(h * 0.068) + 16))
            region = region.united(QRegion(0, int(h * 0.95) - 6, w, h - int(h * 0.95) + 6))
        for r in self.cover_rects:
            region = region.subtracted(QRegion(r))
        self.update(region)

    # ---------- dibujo ----------
    gl = False

    def _paint_frame(self):
        if _EMPTY_PAINT:                                   # experimento: coste mínimo de componer
            p = QPainter(self)
            p.fillRect(QRectF(0, 0, self.width(), self.height()), QColor(10, 10, 14))
            p.end()
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        w, h = self.width(), self.height()
        t = self.time_elapsed
        style = theme["style"]

        t0 = time.perf_counter()
        pm = self.pix_cache.get(style)
        t1 = t0
        if pm is not None:
            dpr = self.devicePixelRatioF()
            need = (int(w * dpr), int(h * dpr))
            worker = self._scene_worker
            if self.gl and getattr(self, "_scene_tex", None):
                # Con OpenGL el fondo animado se dibuja en una textura a «FPS de la escena» (ver
                # Core3DGL._gl_update_scene) y aquí solo se copia: un rectángulo para la GPU.
                p.beginNativePainting()
                try:
                    self._gl_blit_scene()
                finally:
                    p.endNativePainting()
                t1 = time.perf_counter()
            elif self.gl and GL_DIRECT:
                # Con OpenGL el fondo y la escena se dibujan directamente en la GPU cada fotograma
                p.drawPixmap(QPointF(self.bg_offset_x, self.bg_offset_y), pm)
                scene = None if self.lite else self.scenes.get(style)
                if scene is not None:
                    dts = self._layer_dt * vis("bg_speed") / 100.0
                    self._layer_dt = 0.0
                    scene.draw(p, w, h, self.scene_time, dts, self)
                dim = bg_dim()
                if dim:
                    p.fillRect(QRectF(0, 0, w, h), QColor(0, 0, 0, int(dim * 2.55)))
                self._layer_dirty = False
                t1 = time.perf_counter()
            else:
                if self._layer_dirty and worker.idle():
                    # la escena animada se dibuja en otro hilo (no frena la interfaz ni el núcleo)
                    self._layer_dirty = False
                    job = (self.img_cache.get(style), None if self.lite else self.scenes.get(style), w, h,
                           dpr, self.bg_offset_x, self.bg_offset_y, self.scene_time,
                           self._layer_dt * vis("bg_speed") / 100.0, bg_dim(), self)
                    if SCENE_THREAD:
                        worker.submit(*job)
                    else:
                        worker.result = worker._render(*job)
                    self._layer_dt = 0.0
                fresh = worker.take()
                if fresh is not None:
                    self._layer_img = fresh
                t1 = time.perf_counter()
                img = self._layer_img
                if img is not None and (img.width(), img.height()) == need:
                    p.drawImage(0, 0, img)
                else:
                    p.drawPixmap(QPointF(self.bg_offset_x, self.bg_offset_y), pm)
        else:
            p.fillRect(QRectF(0, 0, w, h), QColor(3, 3, 6))
            p.setPen(QColor(theme["primary"]))
            p.setFont(make_font(theme["font_mono"], 11, True, 3))
            p.drawText(QPointF(w / 2 - 150, h * 0.9), "SINCRONIZANDO ENTORNO...")
        t2 = time.perf_counter()
        cx, cy = self.core_center
        self._draw_core(p, w, h, cx, cy, t)
        t3 = time.perf_counter()
        if vis("header"):
            self._draw_header_footer(p, w, h, t)
        self._draw_transition(p, w, h)
        if self.show_perf:
            self._draw_perf(p, w, h)
        t4 = time.perf_counter()
        for key, val in (("fondo", t1 - t0), ("escena", t2 - t1), ("núcleo", t3 - t2), ("hud", t4 - t3)):
            self.perf_ms[key] += (val * 1000.0 - self.perf_ms[key]) * 0.1

    def _point_color(self, pt, depth):
        prim, acc = QColor(theme["primary"]), QColor(theme["accent"])
        base = acc if pt["tone"] < 0.16 else prim
        if theme["style"] == "forged" and pt["tone"] < 0.5:
            base = QColor(255, 120, 40)
        return col(base.red() * depth, base.green() * depth, base.blue() * depth)

    def _draw_core(self, p, w, h, cx, cy, t):
        prim = QColor(theme["primary"])
        acc = QColor(theme["accent"])
        speaking = self.tars_state in ("speaking", "error")
        tint = acc if speaking else prim
        pulse = 1.0 + self.voice * 0.35
        zoom = self.ez
        skin = theme["style"] == "neural"
        T = self.core_ms
        c0 = time.perf_counter()

        if core_style() == "avatar":               # cara robótica en lugar de la nube de partículas
            if vis("reticle"):
                self._draw_reticle(p, cx, cy, t, tint)
            self._draw_avatar(p, cx, cy, t, prim, acc, zoom)
            return

        if skin:
            self._draw_skin_membrane(p, cx, cy, t, pulse)
        else:
            # halo + núcleo luminoso que reacciona a la voz
            p.save()
            p.setCompositionMode(PLUS)
            gk = vis("glow") / 100.0
            for rad, a in ((230 * pulse * zoom, 40), (130 * pulse * zoom, 70), (56 * pulse * zoom, 130)):
                if gk > 0:
                    p.setOpacity(min(1.0, a * gk / 255.0))
                    p.drawPixmap(QRectF(cx - rad, cy - rad, rad * 2, rad * 2), glow_sprite(tint.name()),
                                 QRectF(0, 0, GLOW_SIZE, GLOW_SIZE))
            p.restore()

        c1 = time.perf_counter()
        if vis("reticle"):
            self._draw_reticle(p, cx, cy, t, tint)
        c2 = time.perf_counter()

        # nube de partículas: proyección vectorizada (NumPy) y dibujo por lotes
        FOV = 530.0
        cosx, sinx = math.cos(self.angle_x), math.sin(self.angle_x)
        cosy, siny = math.cos(self.angle_y), math.sin(self.angle_y)
        mask = self.kind_mask.get(core_style(), self.kind_mask["full"])
        dens = vis("particles") / 100.0
        if dens < 0.999:
            mask = mask & (self.rank < dens)
        if self.lite:
            mask = mask & self.lite_mask
        P = self.P[mask]
        tone = self.tone[mask]
        x, y, z = P[:, 0], P[:, 1], P[:, 2]
        y1 = y * cosx - z * sinx
        z1 = y * sinx + z * cosx
        rx = x * cosy + z1 * siny
        rz = -x * siny + z1 * cosy
        denom = FOV + rz
        denom = np.where(np.abs(denom) < 1e-6, 1e-6, denom)
        zf = FOV / denom * zoom
        order = np.argsort(-rz)                            # lejanos primero
        sx, sy = (cx + rx * zf)[order], (cy + y1 * zf)[order]
        depth = np.clip((rz + 260.0) / 520.0, 0.05, 1.0)[order]
        tone = tone[order]
        n = len(sx)

        c3 = time.perf_counter()
        if n and not self.lite and vis("links"):           # enlaces entre partículas cercanas
            p.setBrush(Qt.BrushStyle.NoBrush)
            if skin:                                       # tendones oscuros con un leve brillo
                lc = lerp_col(QColor(0, 0, 0), prim, 0.28)
                lc.setAlpha(120)
                p.setPen(QPen(lc, 1.5))
            else:
                lc = QColor(tint)
                lc.setAlpha(55)
                p.setPen(QPen(lc, 0.85))
            link = 50 * zoom
            idx = np.arange(0, n, 4)
            lines = []
            for off in (1, 5):
                j = idx + off
                ok = j < n
                i2, j2 = idx[ok], j[ok]
                near = np.hypot(sx[i2] - sx[j2], sy[i2] - sy[j2]) < link
                lines.extend(QLineF(float(sx[a]), float(sy[a]), float(sx[b]), float(sy[b]))
                             for a, b in zip(i2[near], j2[near]))
            if lines:
                p.drawLines(lines)

        c4 = time.perf_counter()
        p.setBrush(Qt.BrushStyle.NoBrush)
        if skin:
            # cada partícula es una gota negra brillante (misma posición y forma de siempre)
            rim, accn = theme["primary"], acc.name()
            sizes = np.round(np.maximum(1.6, 4.6 * depth * math.sqrt(zoom)) * 2) / 2
            alphas = np.round((0.35 + 0.65 * depth) * 10) / 10
            _draw_beads(p, sx, sy, sizes, alphas, tone, accn, rim)
        elif n:
            # Agrupadas por profundidad y color; cada grupo es UNA llamada que estampa un sprite
            # redondo pre-renderizado (igual que un punto redondo, pero mucho más barato).
            bases = [prim, acc, QColor(255, 120, 40)]
            cls = np.where(tone < 0.16, 1, 0)
            if theme["style"] == "forged":
                cls = np.where(tone < 0.16, 1, np.where(tone < 0.5, 2, 0))
            bucket = np.clip(np.rint(depth * 10).astype(int), 0, 10)
            xs, ys = sx.tolist(), sy.tolist()
            for bkt in range(10, -1, -1):
                in_b = bucket == bkt
                if not in_b.any():
                    continue
                dv = max(0.05, bkt / 10.0)
                size = max(1.2, 4.0 * dv)
                for k in (0, 1, 2):
                    sel = np.nonzero(in_b & (cls == k))[0]
                    if not len(sel):
                        continue
                    base = bases[k]
                    c = col(base.red() * dv, base.green() * dv, base.blue() * dv)
                    pts = [(xs[i], ys[i]) for i in sel.tolist()]
                    if dv > 0.7 and not self.lite:     # halo suave en las partículas cercanas
                        _stamp(p, pts, c.red(), c.green(), c.blue(), 34, size * 4.8)
                    _stamp(p, pts, c.red(), c.green(), c.blue(), 255, size * 2.0)
            p.setPen(Qt.PenStyle.NoPen)

        c5 = time.perf_counter()
        for k, v in (("halo", c1 - c0), ("retícula", c2 - c1), ("proyección", c3 - c2), ("enlaces", c4 - c3),
                     ("partículas", c5 - c4)):
            T[k] += (v * 1000.0 - T[k]) * 0.1
        if skin:
            self._draw_skin_heart(p, cx, cy, t, pulse)
        else:
            # destello del centro
            p.save()
            p.setCompositionMode(PLUS)
            rc = 34 * pulse * zoom
            p.setOpacity(min(1.0, vis("glow") / 100.0))
            p.drawPixmap(QRectF(cx - rc, cy - rc, rc * 2, rc * 2), flash_sprite(theme["primary"]),
                         QRectF(0, 0, GLOW_SIZE, GLOW_SIZE))
            p.restore()

    # ---------- avatar: cara robótica que reacciona al estado ----------
    def _draw_avatar(self, p, cx, cy, t, prim, acc, zoom):
        """Visor con dos ojos y una boca de LED. Reposo: parpadea y respira. Escuchando: abre los ojos y
        sigue tu voz. Pensando: entorna los ojos y mira de lado a lado. Hablando: la boca es la onda de
        la voz. Error: ojos en aspa y boca caída. Usa los colores del tema."""
        from PyQt6.QtGui import QPainterPath, QPen
        state = self.tars_state
        err = state == "error"
        main = QColor(acc if state in ("speaking", "error") else prim)
        s = 150.0 * zoom                                   # media anchura del visor
        breath = 1.0 + 0.012 * math.sin(t * 1.6)
        w, h = s * 2.0 * breath, s * 1.36 * breath
        tilt = {"thinking": -3.0, "listening": 2.0}.get(state, 0.0) + 1.2 * math.sin(t * 0.7)
        p.save()
        p.translate(cx, cy)
        p.rotate(tilt)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # halo
        gk = vis("glow") / 100.0
        if gk > 0:
            p.save()
            p.setCompositionMode(PLUS)
            rad = s * (1.75 + 0.25 * self.voice)
            p.setOpacity(min(1.0, 0.42 * gk))
            p.drawPixmap(QRectF(-rad, -rad, rad * 2, rad * 2), glow_sprite(main.name()),
                         QRectF(0, 0, GLOW_SIZE, GLOW_SIZE))
            p.restore()
        # visor
        body = QRectF(-w / 2, -h / 2, w, h)
        fill = QColor(6, 9, 14, 222)
        p.setBrush(fill)
        edge = QColor(main)
        edge.setAlpha(210)
        p.setPen(QPen(edge, max(1.5, 2.6 * zoom)))
        p.drawRoundedRect(body, h * 0.30, h * 0.30)
        inner = QColor(main)
        inner.setAlpha(46)
        p.setPen(QPen(inner, max(1.0, 1.2 * zoom)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(body.adjusted(w * 0.045, h * 0.07, -w * 0.045, -h * 0.07), h * 0.24, h * 0.24)
        # antenas / orejas
        ear = QColor(main)
        ear.setAlpha(150)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ear)
        for sx in (-1, 1):
            p.drawRoundedRect(QRectF(sx * (w / 2 + w * 0.035) - w * 0.02, -h * 0.13, w * 0.04, h * 0.26), 3, 3)
        # ojos
        blink_phase = (t * 0.27 + 0.13) % 1.0
        blink = 1.0 - max(0.0, 1.0 - abs(blink_phase - 0.5) * 60.0) if state in ("idle", "speaking") else 1.0
        open_k = {"listening": 1.25 + 0.35 * min(1.0, self.mic_level * 1.5), "thinking": 0.42, "error": 1.0}.get(state, 1.0)
        eye_w, eye_h = w * 0.17, h * 0.26 * open_k * max(0.08, blink)
        look = math.sin(t * 2.4) * w * 0.045 if state == "thinking" else math.sin(t * 0.5) * w * 0.008
        ey = -h * 0.13
        glow = QColor(main)
        for sx in (-1, 1):
            ex = sx * w * 0.21 + look
            if err:
                p.setPen(QPen(glow, max(2.0, 5.0 * zoom), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                d = eye_w * 0.42
                p.drawLine(QPointF(ex - d, ey - d), QPointF(ex + d, ey + d))
                p.drawLine(QPointF(ex - d, ey + d), QPointF(ex + d, ey - d))
                continue
            p.setPen(Qt.PenStyle.NoPen)
            soft = QColor(glow)
            soft.setAlpha(60)
            p.setBrush(soft)
            p.drawRoundedRect(QRectF(ex - eye_w * 0.66, ey - eye_h * 0.66, eye_w * 1.32, eye_h * 1.32),
                              eye_w * 0.4, eye_h * 0.5)
            p.setBrush(glow)
            p.drawRoundedRect(QRectF(ex - eye_w / 2, ey - eye_h / 2, eye_w, eye_h), eye_w * 0.34, min(eye_h * 0.5, eye_w * 0.34))
            if state == "thinking":                        # ceja inclinada: concentración
                p.setPen(QPen(glow, max(1.5, 3.0 * zoom), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(ex - eye_w * 0.6, ey - h * 0.16 - sx * h * 0.02),
                           QPointF(ex + eye_w * 0.6, ey - h * 0.16 + sx * h * 0.02))
        # boca
        my = h * 0.24
        mw = w * 0.42
        pen = QPen(glow, max(1.8, 3.4 * zoom), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        if state == "speaking":                            # barras de LED que siguen la voz
            n = 9
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            bw = mw / (n * 1.6)
            for i in range(n):
                k = 1.0 - abs(i - (n - 1) / 2) / (n / 2 + 0.5)
                amp = h * (0.03 + 0.20 * self.voice * k * (0.6 + 0.4 * math.sin(t * 17.0 + i * 1.7)))
                x = -mw / 2 + mw * (i + 0.5) / n
                p.drawRoundedRect(QRectF(x - bw / 2, my - amp / 2, bw, max(amp, bw * 0.8)), bw / 2, bw / 2)
        else:
            path = QPainterPath()
            if err:
                path.moveTo(-mw / 2, my + h * 0.05)
                path.quadTo(0, my - h * 0.07, mw / 2, my + h * 0.05)
            elif state == "listening":                     # boca pequeña y atenta
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                r = w * 0.035 * (1.0 + 0.6 * min(1.0, self.mic_level * 1.5))
                p.drawEllipse(QPointF(0, my), r, r)
                path = None
            elif state == "thinking":                      # tres puntos que van pasando
                p.setPen(Qt.PenStyle.NoPen)
                for i in range(3):
                    c = QColor(glow)
                    c.setAlpha(int(70 + 185 * max(0.0, math.sin(t * 4.0 - i * 0.9))))
                    p.setBrush(c)
                    p.drawEllipse(QPointF((i - 1) * w * 0.07, my), w * 0.016, w * 0.016)
                path = None
            else:                                          # reposo: media sonrisa
                path.moveTo(-mw / 2, my - h * 0.01)
                path.quadTo(0, my + h * 0.06, mw / 2, my - h * 0.01)
            if path is not None:
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)
        p.restore()

    # ---------- piel del núcleo (tema simbionte) ----------
    def _draw_skin_membrane(self, p, cx, cy, t, pulse):
        """Membrana negra que envuelve el núcleo: volumen, zonas que respiran debajo
        y un reflejo líquido curvo que se alarga cuando la piel se tensa."""
        R = 205 * pulse * self.ez
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        g = QRadialGradient(QPointF(cx, cy), R, QPointF(cx - R * 0.22, cy - R * 0.26))
        g.setColorAt(0.0, QColor(16, 13, 24, 215))
        g.setColorAt(0.62, QColor(3, 2, 7, 200))
        g.setColorAt(0.9, QColor(0, 0, 0, 120))
        g.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), R, R)
        for i in range(3):                                   # actividad bajo la capa
            k = 0.5 + 0.5 * math.sin(t * (0.7 + i * 0.23) + i * 2.1)
            ang = t * (0.18 + i * 0.07) + i * 2.09
            bx, by = cx + math.cos(ang) * R * 0.42, cy + math.sin(ang) * R * 0.38
            br = R * (0.26 + 0.06 * k)
            bg = QRadialGradient(QPointF(bx, by), br, QPointF(bx - br * 0.3, by - br * 0.3))
            bg.setColorAt(0.0, QColor(84, 66, 122, _cl(26 + 34 * k)))
            bg.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setBrush(QBrush(bg))
            p.drawEllipse(QPointF(bx, by), br, br)
        p.setBrush(Qt.BrushStyle.NoBrush)
        rim = QColor(theme["primary"])
        rim.setAlpha(_cl(42 + 30 * self.ripple_energy))
        p.setPen(QPen(rim, 1.2))
        p.drawEllipse(QPointF(cx, cy), R * 0.88, R * 0.88)
        span = 46 + 110 * self.tension                       # reflejo líquido curvo
        start = 118 - math.degrees(self.angle_y) * 0.35 + 18 * math.sin(t * 0.4)
        p.setPen(QPen(QColor(255, 255, 255, _cl(70 + 70 * self.tension)), 3.2,
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        arc(p, cx, cy, R * 0.8, start, span)
        p.setPen(QPen(QColor(255, 255, 255, 34), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        arc(p, cx, cy, R * 0.72, start + 180, span * 0.5)
        p.restore()

    def _draw_skin_heart(self, p, cx, cy, t, pulse):
        """Centro: orbe negro y brillante con un reflejo que se desliza al girar."""
        rc = 44 * pulse * self.ez
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        g = QRadialGradient(QPointF(cx, cy), rc, QPointF(cx - rc * 0.25, cy - rc * 0.3))
        g.setColorAt(0.0, QColor(30, 26, 44, 245))
        g.setColorAt(0.75, QColor(2, 2, 5, 245))
        rim = QColor(theme["primary"])
        rim.setAlpha(110)
        g.setColorAt(0.93, rim)
        rim.setAlpha(0)
        g.setColorAt(1.0, rim)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), rc, rc)
        ang = -self.angle_y * 0.6 - 2.3
        hx, hy = cx + math.cos(ang) * rc * 0.42, cy + math.sin(ang) * rc * 0.42 - rc * 0.08
        hs = rc * (0.32 + 0.1 * self.tension)
        sp = QRadialGradient(QPointF(hx, hy), hs)
        sp.setColorAt(0.0, QColor(255, 255, 255, 200))
        sp.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(QBrush(sp))
        p.drawEllipse(QPointF(hx, hy), hs, hs)
        p.restore()

    def _draw_reticle(self, p, cx, cy, t, tint):
        style = theme["style"]
        base_r = min(self.width(), self.height()) * 0.36 * self.ez
        a = self.ring_a
        prim = QColor(theme["primary"])
        acc = QColor(theme["accent"])
        p.setBrush(Qt.BrushStyle.NoBrush)

        # barrido de radar mientras piensa
        if self.tars_state == "thinking":
            p.save()
            p.setCompositionMode(PLUS)
            cg = QConicalGradient(QPointF(cx, cy), -a * 2.0)
            c0 = QColor(tint)
            c0.setAlpha(70 if style == "neural" else 120)
            c1 = QColor(tint)
            c1.setAlpha(0)
            cg.setColorAt(0.0, c0)
            cg.setColorAt(0.22, c1)
            cg.setColorAt(1.0, c1)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(cg))
            p.drawEllipse(QPointF(cx, cy), base_r * 0.97, base_r * 0.97)
            p.restore()
            p.setBrush(Qt.BrushStyle.NoBrush)

        widths = {"glass": 1.6, "forged": 3.6, "led": 2.4, "neural": 2.0}
        wd = widths[style]

        if style == "neural":
            # el mismo anillo orgánico, ahora como una banda de piel negra: ondula más al
            # tensarse con el giro y forma ondas suaves al cambiar de estado
            amp = 1.0 + 1.6 * self.tension + 2.0 * self.ripple_energy
            # La banda ondula despacio: su forma se recalcula y se dibuja en un pixmap a 10 FPS
            # (con ondas al cambiar de estado, a FPS completos) y se reutiliza entre medias.
            busy = self.ripple_energy > 0.02 or self.tension > 0.05
            tq = t if busy else math.floor(t * 10) / 10
            pts = []
            for i in range(0, 361, 3):
                ang = math.radians(i)
                rr = base_r * (1 + amp * (0.022 * math.sin(5 * ang + tq * 1.5) + 0.014 * math.sin(9 * ang - tq * 2.1))
                               + 0.03 * self.ripple_energy * math.sin(3 * ang - tq * 6.0))
                pts.append((ang, rr))
            key = (round(base_r, 1), tq, round(amp, 3), theme["primary"], self.devicePixelRatioF())
            if key != getattr(self, "_band_key", None):
                ext = base_r * (1 + amp * 0.04 + 0.04) + 12
                dpr = self.devicePixelRatioF()
                n = int(math.ceil(ext * 2))
                pm = QPixmap(int(n * dpr), int(n * dpr))
                pm.setDevicePixelRatio(dpr)
                pm.fill(Qt.GlobalColor.transparent)
                q = QPainter(pm)
                q.setRenderHint(QPainter.RenderHint.Antialiasing)
                path = QPainterPath()
                for idx, (ang, rr) in enumerate(pts):
                    x, y = n / 2 + rr * math.cos(ang), n / 2 + rr * math.sin(ang)
                    if idx == 0:
                        path.moveTo(x, y)
                    else:
                        path.lineTo(x, y)
                q.setPen(QPen(QColor(0, 0, 0, 215), 11))
                q.drawPath(path)
                sheen = lerp_col(QColor(0, 0, 0), prim, 0.35)
                sheen.setAlpha(120)
                q.setPen(QPen(sheen, 4))
                q.drawPath(path)
                q.setPen(QPen(hexa(theme["primary"], 160), 1.2))
                q.drawPath(path)
                q.end()
                self._band_key, self._band_pix, self._band_n = key, pm, n
            n = self._band_n
            p.drawPixmap(QPointF(cx - n / 2, cy - n / 2), self._band_pix)
            # reflejos líquidos que corren por la banda (más rápidos con la tensión)
            p.save()
            p.setCompositionMode(PLUS)
            head = (t * 40 * (1 + 3 * self.tension)) % 360
            for off, length, alpha in ((0, 42, 150), (180, 22, 80)):
                prev = None
                for k in range(13):
                    deg = head + off + length * k / 12
                    ang = math.radians(deg)
                    rr = pts[int((deg % 360) // 3)][1]
                    q = QPointF(cx + rr * math.cos(ang), cy + rr * math.sin(ang))
                    if prev is not None:
                        f = k / 12
                        p.setPen(QPen(QColor(255, 255, 255, _cl(alpha * math.sin(math.pi * f))), 2.2,
                                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                        p.drawLine(prev, q)
                    prev = q
            p.restore()
        else:
            # arcos gruesos que giran
            pen = QPen(hexa(theme["primary"], 210), wd)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap if style != "led" else Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            for k in range(4):
                arc(p, cx, cy, base_r, -a + k * 90 + 8, 62)
            if style == "led":
                p.setPen(QPen(hexa(theme["accent"], 220), 2.4))
                for k in range(3):
                    arc(p, cx, cy, base_r * 0.93, a * 1.4 + k * 120, 28)
            elif style == "forged":
                p.setPen(QPen(hexa(theme["accent"], 200), 2.2))
                for k in range(2):
                    arc(p, cx, cy, base_r * 0.93, a * 1.2 + k * 180 + 30, 70)

        # anillo de marcas (ticks)
        p.setPen(QPen(hexa(theme["primary"], 125), 1.0))
        r2 = base_r * 1.07
        deg = np.arange(0, 360, 5)
        ang = np.radians(deg - a * 0.4)
        ln = np.where(deg % 30 == 0, 11.0, 4.0)
        ca, sa = np.cos(ang), np.sin(ang)
        p.drawLines([QLineF(a1, b1, a2, b2) for a1, b1, a2, b2 in zip(
            (cx + r2 * ca).tolist(), (cy + r2 * sa).tolist(), (cx + (r2 + ln) * ca).tolist(),
            (cy + (r2 + ln) * sa).tolist())])

        # anillo discontinuo que gira al revés
        dpen = QPen(hexa(theme["border"].name(), 120), 1.2)
        dpen.setDashPattern([4.0, 7.0])
        dpen.setDashOffset(a * 0.25)
        p.setPen(dpen)
        p.drawEllipse(QPointF(cx, cy), base_r * 0.86, base_r * 0.86)

        # marcadores cardinales
        p.setPen(QPen(hexa(theme["accent"], 230), 2.2))
        for i in range(4):
            ang = math.radians(i * 90)
            line(p, cx + (base_r - 9) * math.cos(ang), cy + (base_r - 9) * math.sin(ang),
                 cx + (base_r + 15) * math.cos(ang), cy + (base_r + 15) * math.sin(ang))

        # escuchando: ondas concéntricas que crecen con el nivel del micrófono
        if self.tars_state == "listening":
            lvl = min(1.0, self.mic_level * 1.5)
            for k in range(3):
                ph = (t * 0.8 + k / 3.0) % 1.0
                rr = base_r * (0.55 + 0.35 * ph) * (1 + 0.12 * lvl)
                c = hexa(theme["accent"], _cl(200 * (1 - ph) * (0.4 + 0.6 * lvl)))
                p.setPen(QPen(c, 2.0))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(cx, cy), rr, rr)

        # barras de voz radiales cuando TARS habla (o cuando escucha tu voz)
        if self.voice > 0.03:
            if style == "neural":                         # espinas oscuras de la piel
                vc = lerp_col(QColor(0, 0, 0), prim, 0.45)
                vc.setAlpha(215)
                p.setPen(QPen(vc, 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            else:
                p.setPen(QPen(hexa(theme["accent"], 190), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            r_in = base_r * 0.79
            ii = np.arange(0, 360, 4)
            ang = np.radians(ii)
            amp = self.voice * (0.35 + 0.65 * np.abs(np.sin(t * 9 + ii * 0.7) * np.cos(t * 4.3 + ii * 1.3))) * 34
            ca, sa = np.cos(ang), np.sin(ang)
            p.drawLines([QLineF(a1, b1, a2, b2) for a1, b1, a2, b2 in zip(
                (cx + r_in * ca).tolist(), (cy + r_in * sa).tolist(), (cx + (r_in + 3 + amp) * ca).tolist(),
                (cy + (r_in + 3 + amp) * sa).tolist())])

        # lecturas alrededor del retículo (nunca debajo de los paneles)
        p.setFont(make_font(theme["font_mono"], 9, True, 1.0))
        fm = QFontMetricsF(p.font())
        line_h = fm.height() + 2
        p.setPen(hexa(theme["primary"], 190))
        r_lines = ("NÚCLEO // SYNC 99.7%", f"ADDR {self.hex_txt}")
        r_w = max(fm.horizontalAdvance(s) for s in r_lines)
        lx = min(cx + base_r * 1.17, self.safe_right - r_w - 8)
        ly = cy - base_r * 0.62
        for k, s in enumerate(r_lines):
            p.drawText(QPointF(lx, ly + k * line_h), s)
        p.setPen(hexa(theme["accent"], 190))
        l_lines = (f"LAT {sys_stats['latency']} ms", f"CPU {sys_stats['cpu']:.0f}%  RAM {sys_stats['ram']:.0f}%")
        l_w = max(fm.horizontalAdvance(s) for s in l_lines)
        rx = max(cx - base_r * 1.17 - l_w, self.safe_left + 8)
        for k, s in enumerate(l_lines):
            p.drawText(QPointF(rx, cy + base_r * 0.66 + k * line_h), s)

    def _draw_header_footer(self, p, w, h, t):
        border = QColor(theme["border"])
        prim = QColor(theme["primary"])
        style = theme["style"]
        # cabecera
        yh = int(h * 0.068)
        bc = QColor(border)
        bc.setAlpha(110)
        p.setPen(QPen(bc, 1.2))
        ticks = [QLineF(w * 0.03, yh, w * 0.97, yh)]          # una sola llamada para línea y marcas
        for i in range(0, 61):
            x = w * 0.03 + (w * 0.94) * i / 60
            ticks.append(QLineF(x, yh, x, yh + (7 if i % 5 == 0 else 3)))
        p.drawLines(ticks)
        mx = w * 0.03 + ((t * 0.18) % 1.0) * w * 0.94         # segmento brillante que recorre la línea
        p.setPen(QPen(hexa(theme["accent"], 230), 2.4))
        line(p, mx, yh, min(mx + 70, w * 0.97), yh)

        # título con halo
        tf = make_font(theme["font_sys"], 17, True, 2.2)
        p.setFont(tf)
        title = "TARS // NÚCLEO " + VERSION
        tx, ty = w * 0.033, h * 0.047
        gc = QColor(prim)
        gc.setAlpha(55)
        p.setPen(gc)
        for dx, dy in ((-1.5, 0), (1.5, 0), (0, -1.5), (0, 1.5)):
            p.drawText(QPointF(tx + dx, ty + dy), title)
        p.setPen(prim)
        p.drawText(QPointF(tx, ty), title)

        # estado central
        state = self.tars_state.upper()
        sc = QColor(theme["accent"]) if self.tars_state != "idle" else prim
        p.setFont(make_font(theme["font_sys"], 10, True, 2.0))
        p.setPen(sc)
        status = f"ESTADO: {state}  /  MODO {style.upper()}"
        if self.clock_right is not None:                    # sin pisar el reloj en pantallas estrechas
            room = self.clock_right - QFontMetricsF(make_font(theme["font_mono"], 12, True, 1.5)).horizontalAdvance(
                "00:00:00") - 18 - w * 0.37
            if QFontMetricsF(p.font()).horizontalAdvance(status) > room:
                status = f"ESTADO: {state}"
                if QFontMetricsF(p.font()).horizontalAdvance(status) > room:
                    status = ""                         # en la ventana mínima manda el reloj
        p.drawText(QPointF(w * 0.37, ty - 2), status)
        status_end = w * 0.37 + QFontMetricsF(p.font()).horizontalAdvance(status)
        sub = make_font(theme["font_mono"], 8, True, 1.0)
        p.setFont(sub)
        p.setPen(hexa(theme["primary"], 165))
        sub_end = w * 0.37
        if self.profile_label:
            p.drawText(QPointF(w * 0.37, ty + 13), self.profile_label)
            sub_end += QFontMetricsF(sub).horizontalAdvance(self.profile_label)
        fm = QFontMetricsF(sub)
        gx = w * 0.37 + fm.horizontalAdvance(self.profile_label + "    ")
        for text, alpha in ((self.game_label, 230),                       # aviso de modo juego
                            (self.mode_label, 210),                       # modo de actividad
                            (self.watch_label, 200 if int(t * 1.2) % 2 else 140)):   # visión activa (parpadea)
            if text:
                p.setPen(hexa(theme["accent"], alpha))
                p.drawText(QPointF(gx, ty + 13), text)
                gx += fm.horizontalAdvance(text + "    ")

        # reloj (alineado a la izquierda de los controles superiores, sin solaparse)
        p.setFont(make_font(theme["font_mono"], 12, True, 1.5))
        p.setPen(prim)
        clock = datetime.datetime.now().strftime("%H:%M:%S")
        if self.clock_right is not None:
            cw = QFontMetricsF(p.font()).horizontalAdvance(clock)
            clock_x = self.clock_right - cw
        else:
            clock_x = w - 325 - 120
        p.drawText(QPointF(clock_x, ty - 2), clock)
        # indicador del enlace con el servidor de modelos: verde OK, ámbar lento, rojo caído
        state, latency = self.link
        colors = {"ok": QColor(60, 230, 140), "slow": QColor(255, 190, 60), "down": QColor(255, 70, 70),
                  "unset": QColor(150, 150, 160)}
        labels = {"ok": f"ENLACE {latency} ms", "slow": f"ENLACE LENTO {latency} ms",
                  "down": "SIN ENLACE", "unset": "SIN CONFIGURAR"}
        p.setFont(make_font(theme["font_mono"], 8, True, 1.0))
        lab = labels.get(state, "")
        lw = QFontMetricsF(p.font()).horizontalAdvance(lab)
        lx, ly = clock_x - lw - 34, ty - 2
        if lx - 18 < status_end + 12:
            # pantalla estrecha: el enlace baja a la segunda línea, alineado con el reloj, para
            # no pisar el estado
            clock_w = QFontMetricsF(make_font(theme["font_mono"], 12, True, 1.5)).horizontalAdvance(clock)
            lx, ly = clock_x + clock_w - lw, ty + 13
            if lx - 18 < sub_end + 12:
                lab, lx = "", clock_x + clock_w - 4          # si tampoco cabe: solo el punto de color
        dot = colors.get(state, colors["unset"])
        k = 0.65 + 0.35 * math.sin(t * 3) if state in ("down", "slow") else 1.0
        dot.setAlpha(_cl(255 * k))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dot)
        p.drawEllipse(QPointF(lx - 10, ly - 4), 4.5, 4.5)
        if lab:
            p.setPen(hexa(theme["primary"], 190))
            p.drawText(QPointF(lx, ly), lab)

        # pie
        yf = int(h * 0.955)
        p.setPen(QPen(bc, 1.2))
        line(p, w * 0.03, yf, w * 0.97, yf)
        p.setFont(make_font(theme["font_mono"], 9, True, 1.0))
        p.setPen(hexa(theme["primary"], 170))
        p.drawText(QPointF(w * 0.03, yf + 16), f"MODELO // {link_label()}")
        p.drawText(QPointF(w * 0.97 - 70, yf + 16), f"FPS {self.fps_smooth:.0f}")

    def _draw_perf(self, p, w, h):
        """Panel de rendimiento (F3): mide antes de optimizar."""
        lines = list(self.perf_lines) + [
            "PINTADO ms  " + "  ".join(f"{k} {v:.1f}" for k, v in self.perf_ms.items())]
        p.setFont(make_font(theme["font_mono"], 9, True, 0.5))
        fm = QFontMetricsF(p.font())
        lh = fm.height() + 3
        bw = max(fm.horizontalAdvance(t) for t in lines) + 24
        bh = lh * len(lines) + 16
        x0 = (w - bw) / 2
        y0 = h * 0.085
        p.setPen(QPen(hexa(theme["primary"], 150), 1))
        p.setBrush(QColor(0, 0, 0, 200))
        p.drawRoundedRect(QRectF(x0, y0, bw, bh), 8, 8)
        p.setPen(hexa(theme["text"], 235))
        for i, text in enumerate(lines):
            p.drawText(QPointF(x0 + 12, y0 + 8 + lh * (i + 0.8)), text)

    def _draw_transition(self, p, w, h):
        k = self.transition
        if k <= 0:
            return
        p.save()
        p.setCompositionMode(PLUS)
        c = QColor(theme["primary"])
        soft = 1.0 if fx_on() else 0.35               # destello de cambio de tema
        c.setAlpha(_cl(110 * k * k * soft))
        p.fillRect(QRectF(0, 0, w, h), c)
        x = (1.0 - k) * (w + 300) - 150
        g = QLinearGradient(x - 150, 0, x + 150, 0)
        g.setColorAt(0.0, QColor(255, 255, 255, 0))
        g.setColorAt(0.5, QColor(255, 255, 255, int(140 * soft)))
        g.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(QRectF(x - 150, 0, 300, h), QBrush(g))
        p.restore()


class Core3DWidget(_CoreBase, QWidget):
    """Núcleo con pintado por software (QPainter sobre la CPU)."""
    def paintEvent(self, event):
        self._paint_frame()


try:
    from PyQt6.QtOpenGLWidgets import QOpenGLWidget
    from PyQt6.QtGui import QSurfaceFormat
    from PyQt6.QtOpenGL import (QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat, QOpenGLPaintDevice,
                                QOpenGLShader, QOpenGLShaderProgram, QOpenGLTextureBlitter,
                                QOpenGLVersionFunctionsFactory, QOpenGLVersionProfile)
    from PyQt6.QtCore import QSize, QRect
except ImportError:                  # PyQt6 sin OpenGL: solo software
    QOpenGLWidget = None


if QOpenGLWidget is not None and _os.getenv("TARSPERF_SWAP0", "1") == "1":
    # Sin esperar al refresco del monitor al componer la ventana (Windows ya sincroniza con el
    # compositor del escritorio): si no, cada fotograma puede quedarse bloqueado hasta 16 ms.
    _fmt = QSurfaceFormat.defaultFormat()
    _fmt.setSwapInterval(0)
    QSurfaceFormat.setDefaultFormat(_fmt)


if QOpenGLWidget is not None:
    class Core3DGL(_CoreBase, QOpenGLWidget):
        """El mismo núcleo, pintado con la GPU (OpenGL). Los paneles encima se componen en la
        GPU, así que repintar el núcleo ya no obliga a repintar lo que tiene delante."""
        gl = True

        def __init__(self, parent=None):
            super().__init__(parent)
            fmt = QSurfaceFormat()
            fmt.setSamples(GL_SAMPLES)                 # antialiasing por hardware
            self.setFormat(fmt)
            self.gl_info = ""

        def initializeGL(self):
            self._scene_tex = 0
            self._fbo = self._fbo_ms = None
            self._fbo_key = None
            self._blitter = None
            try:
                ctx = self.context()
                try:
                    prof = QOpenGLVersionProfile()
                    prof.setVersion(2, 0)
                    f = QOpenGLVersionFunctionsFactory.get(prof, ctx)
                    renderer = f.glGetString(0x1F01) if f is not None else "?"
                except Exception:
                    renderer = "?"
                self.gl_info = (f"OpenGL {ctx.format().majorVersion()}.{ctx.format().minorVersion()} · "
                                f"{renderer} · muestras {ctx.format().samples()}")
                LOGGER.info("Núcleo con GPU: %s", self.gl_info)
            except Exception:
                LOGGER.exception("Información de OpenGL no disponible")
            if GL_CACHE:
                try:
                    self._blitter = QOpenGLTextureBlitter()
                    if not self._blitter.create():
                        self._blitter = None
                except Exception:
                    LOGGER.exception("Sin copia de texturas: la escena se dibuja directa")
                    self._blitter = None

        def paintGL(self):
            if self._blitter is not None and not _EMPTY_PAINT:
                try:
                    self._gl_update_scene()
                except Exception:
                    LOGGER.exception("Fallo de la caché de escena en la GPU; se dibuja directa")
                    self._blitter, self._scene_tex = None, 0
                    self._gl_bind_default()
            self._paint_frame()

        def _gl_bind_default(self):
            QOpenGLFramebufferObject.bindDefault()          # en QOpenGLWidget, su propio FBO

        def _gl_update_scene(self):
            """Dibuja fondo + escena animada en una textura, solo cuando toca («FPS de la escena»),
            el tema cambia o la ventana cambia de tamaño. El resto de fotogramas solo se copia."""
            style = theme["style"]
            pm = self.pix_cache.get(style)
            if pm is None:
                self._scene_tex = 0
                return
            w, h = self.width(), self.height()
            dpr = self.devicePixelRatioF()
            size = QSize(max(1, int(w * dpr)), max(1, int(h * dpr)))
            key = (size.width(), size.height(), style, self.lite)
            if key == self._fbo_key and not self._layer_dirty and self._scene_tex:
                return
            if self._fbo is None or self._fbo.size() != size:
                fmt = QOpenGLFramebufferObjectFormat()
                fmt.setAttachment(QOpenGLFramebufferObject.Attachment.CombinedDepthStencil)
                fmt.setSamples(GL_SAMPLES)
                self._fbo_ms = QOpenGLFramebufferObject(size, fmt) if GL_SAMPLES > 0 else None
                self._fbo = QOpenGLFramebufferObject(size)
            self._layer_dirty = False
            self._fbo_key = key
            target = self._fbo_ms or self._fbo
            target.bind()
            dev = QOpenGLPaintDevice(size)
            dev.setDevicePixelRatio(dpr)
            q = QPainter(dev)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            q.drawPixmap(QPointF(self.bg_offset_x, self.bg_offset_y), pm)
            scene = None if self.lite else self.scenes.get(style)
            if scene is not None:
                dts = self._layer_dt * vis("bg_speed") / 100.0
                self._layer_dt = 0.0
                scene.draw(q, w, h, self.scene_time, dts, self)
            dim = bg_dim()
            if dim:
                q.fillRect(QRectF(0, 0, w, h), QColor(0, 0, 0, int(dim * 2.55)))
            q.end()
            target.release()
            if self._fbo_ms is not None:
                QOpenGLFramebufferObject.blitFramebuffer(self._fbo, self._fbo_ms)
            self._gl_bind_default()
            self._scene_tex = self._fbo.texture()

        def _gl_blit_scene(self):
            dpr = self.devicePixelRatioF()
            vw, vh = int(self.width() * dpr), int(self.height() * dpr)
            self._blitter.bind()
            m = QOpenGLTextureBlitter.targetTransform(QRectF(0, 0, vw, vh), QRect(0, 0, vw, vh))
            self._blitter.blit(self._scene_tex, m, QOpenGLTextureBlitter.Origin.OriginBottomLeft)
            self._blitter.release()

    class OverlayGL(QOpenGLWidget):
        """Capa transparente, encima de todo, con los reflejos animados de paneles, botones y barras.

        Pintados en cada control, un reflejo de 25 px obligaba a Qt a repintar y subir a la gráfica la
        ventana ENTERA ~20 veces por segundo (si algo cambia en el mismo fotograma que el núcleo, Qt
        junta las dos zonas): un tercio de la CPU de TARS. Aquí los dibuja la GPU y los controles no se
        tocan. Hasta que la capa está lista (o si no hay OpenGL) cada control pinta los suyos.

        QPainter deja el color ya multiplicado por su opacidad, pero Qt vuelve a multiplicarlo al componer
        una capa «siempre encima» (los reflejos salían apagados). Por eso se pintan en una textura aparte
        y un sombreador mínimo deshace la primera multiplicación."""

        VERT = "void main() { gl_TexCoord[0] = gl_MultiTexCoord0; gl_Position = gl_Vertex; }"
        FRAG = ("uniform sampler2D tex; void main() { vec4 c = texture2D(tex, gl_TexCoord[0].xy);"
                " gl_FragColor = c.a > 0.0 ? vec4(c.rgb / c.a, c.a) : vec4(0.0); }")

        def __init__(self, parent, hosts):
            super().__init__(parent)
            fmt = QSurfaceFormat()
            fmt.setAlphaBufferSize(8)
            self.setFormat(fmt)
            self.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop)
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.ready = False
            self.hosts = list(hosts)
            self._clock = 0.0
            self._drawn = False
            for x in self.hosts:
                x._cc_layer = self

        def initializeGL(self):
            self._fbo = self._fbo_ms = None
            try:
                prof = QOpenGLVersionProfile()
                prof.setVersion(2, 0)
                self._f = QOpenGLVersionFunctionsFactory.get(prof, self.context())
                self._prog = QOpenGLShaderProgram(self)
                ok = (self._f is not None
                      and self._prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, self.VERT)
                      and self._prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, self.FRAG)
                      and self._prog.link())
            except Exception:
                LOGGER.exception("Capa de reflejos")
                ok = False
            if not ok:
                self._give_up()
            elif not self.ready:
                self.ready = True
                for x in self.hosts:
                    x.update()                          # que borren el reflejo que llevaban pintado

        def _give_up(self):
            """Sin capa: cada control vuelve a pintar sus reflejos."""
            LOGGER.warning("Sin capa de reflejos en la GPU; cada control pinta los suyos")
            self.ready = False
            for x in self.hosts:
                x._cc_layer = None
            QTimer.singleShot(0, self.hide)

        def tick(self, dt):
            """En cada fotograma: repinta la capa a los FPS del control que más pida."""
            if not self.ready:
                return
            self._clock += dt
            fps = max((x.overlay_fps() for x in self.hosts if x.isVisible()), default=0)
            if fps and self._clock >= 1.0 / fps:
                self._clock = 0.0
                self.update()
            elif not fps and self._drawn:
                self.update()                           # se quitaron los efectos: dejarla vacía

        def paintGL(self):
            f = getattr(self, "_f", None)
            if f is None:
                return
            f.glClearColor(0.0, 0.0, 0.0, 0.0)
            f.glClear(0x4000)                           # GL_COLOR_BUFFER_BIT
            if not self.ready:
                return
            try:
                self._paint_layer(f)
            except Exception:
                LOGGER.exception("Fallo pintando la capa de reflejos")
                QOpenGLFramebufferObject.bindDefault()
                self._give_up()

        def _paint_layer(self, f):
            dpr = self.devicePixelRatioF()
            size = QSize(max(1, int(self.width() * dpr)), max(1, int(self.height() * dpr)))
            if self._fbo is None or self._fbo.size() != size:
                fmt = QOpenGLFramebufferObjectFormat()
                fmt.setAttachment(QOpenGLFramebufferObject.Attachment.CombinedDepthStencil)
                self._fbo = QOpenGLFramebufferObject(size, fmt)
                if GL_SAMPLES > 0:
                    fmt.setSamples(GL_SAMPLES)
                    self._fbo_ms = QOpenGLFramebufferObject(size, fmt)
            target = self._fbo_ms or self._fbo
            target.bind()
            f.glClear(0x4000)
            dev = QOpenGLPaintDevice(size)
            dev.setDevicePixelRatio(dpr)
            p = QPainter(dev)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            self._drawn = False
            for x in self.hosts:
                if not x.isVisible() or not x.overlay_fps():
                    continue
                self._drawn = True
                p.save()
                p.translate(QPointF(x.mapTo(self.parentWidget(), QPoint(0, 0))))
                p.setOpacity(x.chrome_opacity())
                x._paint_overlay(p, ANIM["t"])
                p.restore()
            p.end()
            target.release()
            if self._fbo_ms is not None:
                QOpenGLFramebufferObject.blitFramebuffer(self._fbo, self._fbo_ms)
            QOpenGLFramebufferObject.bindDefault()
            if not self._drawn:
                return
            f.glViewport(0, 0, size.width(), size.height())
            for cap in (0x0BE2, 0x0B71, 0x0B90, 0x0C11):   # mezcla, profundidad, plantilla y recorte: fuera
                f.glDisable(cap)
            f.glActiveTexture(0x84C0)
            f.glBindTexture(0x0DE1, self._fbo.texture())
            self._prog.bind()
            self._prog.setUniformValue("tex", 0)
            f.glBegin(0x0007)                              # un rectángulo que cubre la ventana
            for x, y in ((0, 0), (1, 0), (1, 1), (0, 1)):
                f.glTexCoord2f(x, y)
                f.glVertex2f(2.0 * x - 1.0, 2.0 * y - 1.0)
            f.glEnd()
            self._prog.release()
            f.glBindTexture(0x0DE1, 0)
else:
    Core3DGL = OverlayGL = None


def make_overlay(core, parent, hosts):
    """Capa de reflejos en la GPU; None si el núcleo va por software."""
    if OverlayGL is None or not getattr(core, "gl", False) or _os.getenv("TARSPERF_CAPA", "1") != "1":
        return None
    try:
        layer = OverlayGL(parent, hosts)
        layer.setGeometry(parent.rect())
        layer.raise_()
        return layer
    except Exception:
        LOGGER.exception("Sin capa de reflejos en la GPU; cada control pinta los suyos")
        for x in hosts:
            x._cc_layer = None
        return None


def make_core(parent=None, gpu=None):
    """Crea el núcleo con GPU (OpenGL) si se puede y está activado; si no, por software."""
    env = _os.getenv("TARSPERF_GL")
    if env is not None:                     # para medir: TARSPERF_GL=0/1 manda sobre el ajuste
        gpu = env == "1"
    elif gpu is None:
        gpu = True
    if gpu and Core3DGL is not None and _os.getenv("QT_QPA_PLATFORM") != "offscreen":
        try:
            return Core3DGL(parent)
        except Exception:
            LOGGER.exception("No se pudo crear el núcleo con OpenGL; se usa software")
    return Core3DWidget(parent)
