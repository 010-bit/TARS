"""TARS · modos de actividad: Trabajo, Estudio, Juego, Descanso y Privacidad. Sin Qt.

Un modo es un conjunto de cambios sobre tus ajustes (humor, personalidad, voz, animación del núcleo,
comentarios por su cuenta, copiloto y pantalla). Al entrar se guarda cómo estaba cada cosa que el modo
toca y al salir se devuelve EXACTAMENTE eso: lo que no toca, no se mueve.

Cambio automático (si lo dejas activado):
  • Juego      al detectar un juego; al cerrarlo vuelve al modo de antes.
  • Descanso   de noche (23:00–06:00) si no estás en otro modo; por la mañana se quita solo.
  • Privacidad mientras haya una ventana privada visible (banca, contraseñas, 2FA…).
Prioridad: Privacidad > Juego > Descanso > lo que elijas tú. Lo que eliges a mano manda: si sales de un
modo automático, no vuelve a entrar solo hasta que cambie la situación.
"""
from __future__ import annotations

import copy

# Campos que un modo puede cambiar. «sección.clave» = tars_config[sección][clave].
FIELDS = {
    "humor": "humor (%)",
    "profile": "personalidad",
    "voice": "voz",
    "core_style": "animación del núcleo",
    "watch.proactive": "comentar por su cuenta",
    "game.coach": "copiloto de partida",
    "allow_screen": "ver la pantalla",
}
MODES = {
    "trabajo": {"name": "Trabajo", "icon": "▣",
                "desc": "Serio y breve. No comenta por su cuenta.",
                "set": {"humor": 35, "profile": "Control", "watch.proactive": False, "core_style": "rings"}},
    "estudio": {"name": "Estudio", "icon": "◇",
                "desc": "Callado (sin voz) y con poco humor, para no distraerte.",
                "set": {"humor": 20, "profile": "Neural", "voice": False, "watch.proactive": False,
                        "core_style": "sphere"}},
    "juego": {"name": "Juego", "icon": "◆",
              "desc": "Con chispa, en voz alta y con el copiloto.",
              "set": {"humor": 85, "profile": "TARS", "voice": True, "game.coach": True, "core_style": "full"}},
    "descanso": {"name": "Descanso", "icon": "☾",
                 "desc": "Tranquilo y cercano, sin comentarios por su cuenta.",
                 "set": {"humor": 70, "profile": "Neural", "watch.proactive": False, "core_style": "avatar"}},
    "privacidad": {"name": "Privacidad", "icon": "◌",
                   "desc": "No ve ni envía tu pantalla (visión, capturas, Telegram y copiloto) y las rutinas esperan.",
                   "set": {"allow_screen": False}},
}
ORDER = ("trabajo", "estudio", "juego", "descanso", "privacidad")
PRIORITY = {"privacidad": 3, "juego": 2, "descanso": 1}
NIGHT = (23, 6)                    # de 23:00 a 06:00
WORDS = {"trabajo": ("trabajo", "trabajar", "oficina", "productivo"),
         "estudio": ("estudio", "estudiar", "estudiando", "concentracion", "clase"),
         "juego": ("juego", "gaming", "gamer", "jugar"),
         "descanso": ("descanso", "descansar", "relajado", "dormir"),
         "privacidad": ("privacidad", "privado", "incognito", "sin pantalla")}


def cfg_of(settings):
    c = settings.get("modes") if isinstance(settings.get("modes"), dict) else {}
    out = {"active": c.get("active") if c.get("active") in MODES else None,
           "auto": bool(c.get("auto", True)),
           "reason": c.get("reason") if c.get("active") in MODES else None,
           "saved": c.get("saved") if isinstance(c.get("saved"), dict) else {},
           "before": c.get("before") if c.get("before") in MODES else None,
           "custom": c.get("custom") if isinstance(c.get("custom"), dict) else {},
           "skip": c.get("skip") if isinstance(c.get("skip"), dict) else {}}
    return out


def overrides(key, cfg=None):
    """Cambios del modo: los de fábrica + los que hayas editado en Ajustes."""
    base = dict(MODES[key]["set"])
    custom = ((cfg or {}).get("custom") or {}).get(key) or {}
    for k, v in custom.items():
        if k in FIELDS:
            if v is None:
                base.pop(k, None)              # «no tocar» este campo
            else:
                base[k] = v
    return base


def get(settings, field):
    if "." in field:
        sec, key = field.split(".", 1)
        s = settings.get(sec) if isinstance(settings.get(sec), dict) else {}
        return copy.deepcopy(s.get(key))
    if field == "core_style":
        return (settings.get("appearance") or {}).get("core_style")
    return copy.deepcopy(settings.get(field))


def describe(key, cfg=None, profiles=()):
    m = MODES[key]
    parts = []
    for k, v in overrides(key, cfg).items():
        if k == "humor":
            parts.append(f"humor {v} %")
        elif k == "profile":
            parts.append(f"personalidad {v}")
        elif isinstance(v, bool):
            parts.append(("con " if v else "sin ") + FIELDS[k])
        else:
            parts.append(f"{FIELDS[k]}: {v}")
    return f"{m['icon']} {m['name']}: {m['desc']} ({', '.join(parts)})"


def label(key):
    return f"{MODES[key]['icon']} MODO {MODES[key]['name'].upper()}" if key in MODES else ""


def is_night(hour):
    start, end = NIGHT
    return hour >= start or hour < end


def auto_target(*, game, private, hour, active, reason, skip=None):
    """Qué modo automático debería estar activo ahora mismo, o None (= ninguno automático).
    skip: {motivo: True} motivos que rechazaste a mano (no se vuelven a imponer)."""
    skip = skip or {}
    if private and not skip.get("private"):
        return "privacidad", "private"
    if game and not skip.get("game"):
        return "juego", "game"
    if is_night(hour) and not skip.get("night"):
        if active is None or reason == "night":
            return "descanso", "night"
    return None, None


def parse(t, scenes=()):
    """Orden de modo en texto ya normalizado (sin tildes, minúsculas). Devuelve (acción, clave) o None.
    acción: "set" (entrar en clave), "off" (salir), "list", "auto_on", "auto_off"."""
    import re
    if re.search(r"^(que|cuales) modos\b|\bmodos de actividad\b|^modos$|\blista de modos\b", t):
        return ("list", None)
    if re.search(r"\b(sal|salir|quita|desactiva|apaga|fuera)\b.*\bmodo\b(?!.*\b(foco|wayne|bruce|batman|partida)\b)"
                 r"|^modo normal$|\bvuelve a (lo )?normal\b|\bsin modo\b", t):
        if not re.search(r"\b(foco|wayne|bruce|batman|partida|copiloto)\b", t):
            return ("off", None)
    if re.search(r"\b(no )?cambies? de modo solo\b|\bmodos? automaticos?\b", t):
        return ("auto_off", None) if re.search(r"\b(no|desactiva|apaga|quita)\b", t) else ("auto_on", None)
    m = re.search(r"\bmodo (\w+)\b", t)
    if m and m.group(1) in {str(s).strip().lower() for s in scenes}:
        return None                                   # «modo Noche» de las luces: es una escena, no un modo
    if m and re.search(r"^(activa |pon |ponte en |entra en |cambia a |cambia al |usa |quiero |)(el )?modo \w+$", t):
        for key, words in WORDS.items():
            if m.group(1) in words:
                return ("set", key)
    return None
