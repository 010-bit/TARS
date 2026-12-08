"""TARS · captura de la pantalla del juego para el modo partida, FUERA del hilo de la interfaz.

Medido en tu portátil (RTX 3050 + Intel, carga 3D a ~134 FPS, una captura por segundo):
  • captura de Qt en el hilo de la interfaz: 40–100 ms en los que TARS se congela;
  • mss (GDI) en un hilo aparte: ~26 ms, sin congelar a TARS y sin bajar los FPS de la carga
    (132 frente a 134, dentro del ruido; 0 tirones de más);
  • DXGI (dxcam) no sirve aquí: en portátiles con dos gráficas Windows lo bloquea si el programa usa
    la NVIDIA, que es justo lo que TARS pide para dibujar.
Por eso se usa mss en un hilo; si no está instalado, se vuelve a la captura de Qt.

    python -m pip install mss
"""
from __future__ import annotations

import base64
import logging
import math
import time

import numpy as np

LOGGER = logging.getLogger("tars.captura")


def available():
    try:
        import importlib.util
        return importlib.util.find_spec("mss") is not None
    except (ImportError, ValueError):
        return False


def grab_monitor(rect, max_side=960):
    """Captura el rectángulo (izq, arriba, der, abajo) en píxeles reales. Devuelve un array RGB
    reducido a `max_side` como mucho (reducción instantánea por saltos de píxel)."""
    import mss
    left, top, right, bottom = rect
    ctor = getattr(mss, "MSS", None) or mss.mss            # mss ≥ 10 se llama MSS
    with ctor() as sct:
        shot = sct.grab({"left": int(left), "top": int(top), "width": int(right - left),
                         "height": int(bottom - top)})
    arr = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(shot.height, shot.width, 4)
    h, w = arr.shape[:2]
    step = max(1, int(math.ceil(max(w, h) / float(max_side))))
    if step > 1:
        arr = arr[::step, ::step]
    return np.ascontiguousarray(arr[..., 2::-1])            # BGRA → RGB


def gray_thumb(arr, w=64, h=36):
    """Miniatura en grises 64×36 (0..1) directamente desde el array."""
    H, W = arr.shape[:2]
    ys = (np.arange(h) * H // h).clip(0, H - 1)
    xs = (np.arange(w) * W // w).clip(0, W - 1)
    small = arr[ys][:, xs].astype(np.float32)
    return (small[..., 0] * 0.299 + small[..., 1] * 0.587 + small[..., 2] * 0.114) / 255.0


def jpeg_b64(arr, quality=72):
    """Array RGB → JPEG en base64 (QImage es seguro fuera del hilo de la interfaz)."""
    from PyQt6.QtCore import QBuffer, QIODevice
    from PyQt6.QtGui import QImage
    h, w = arr.shape[:2]
    img = QImage(arr.data, w, h, 3 * w, QImage.Format.Format_RGB888)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "JPG", int(quality))
    return base64.b64encode(bytes(buf.data())).decode("ascii")


def capture_job(rect, max_side=960, quality=72, encode=True):
    """Trabajo completo para un hilo: captura, miniatura y (si hace falta) JPEG, con tiempos."""
    t0 = time.perf_counter()
    arr = grab_monitor(rect, max_side)
    t1 = time.perf_counter()
    thumb = gray_thumb(arr)
    b64 = jpeg_b64(arr, quality) if encode else None
    t2 = time.perf_counter()
    return {"thumb": thumb, "b64": b64, "cap_ms": (t1 - t0) * 1000, "enc_ms": (t2 - t1) * 1000,
            "size": (arr.shape[1], arr.shape[0])}
