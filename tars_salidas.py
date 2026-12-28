"""TARS · registro de lo que SALE del PC (solo en memoria, nunca en disco).

Cada vez que TARS manda algo fuera (al modelo, a la voz en la nube, a Telegram…) anota el canal y la
hora. El Centro de privacidad (F7) lo muestra como «última vez: hace 2 min». No guarda contenido.
"""
from __future__ import annotations

import threading
import time

_LOCK = threading.Lock()
LAST = {}                       # canal → instante (time.time())
COUNT = {}                      # canal → veces desde que se abrió TARS
CHANNELS = ("modelo", "pantalla", "voz", "telegram", "whatsapp", "noticias", "web", "calendario")


def note(channel):
    with _LOCK:
        LAST[channel] = time.time()
        COUNT[channel] = COUNT.get(channel, 0) + 1


def ago(channel, now=None):
    """«hace 2 min», «nunca desde que abriste TARS»…"""
    t = LAST.get(channel)
    if not t:
        return "nunca desde que abriste TARS"
    s = max(0, int((now or time.time()) - t))
    if s < 60:
        return f"hace {s} s"
    if s < 3600:
        return f"hace {s // 60} min"
    return f"hace {s // 3600} h {s % 3600 // 60} min"


def has_image(messages):
    for m in messages or []:
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, list) and any(isinstance(x, dict) and x.get("type") == "image_url" for x in c):
            return True
    return False
