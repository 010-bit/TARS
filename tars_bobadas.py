"""TARS · bobadas con oficio: easter eggs, código Konami, roaster del escritorio, museo de victorias
y funeral de partidas. Sin Qt: la ventana solo llama a estas funciones.

Nada de esto gasta recursos si no se usa: los easter eggs son locales (no consultan al modelo), el
roaster solo corre cuando lo pides, y el museo guarda como mucho MUSEUM_MAX capturas en tu PC.
"""
from __future__ import annotations

import base64
import html
import json
import logging
import os
import random
import re
import time
import unicodedata
from pathlib import Path

LOGGER = logging.getLogger("tars.bobadas")


def _norm(text):
    t = unicodedata.normalize("NFD", str(text or "").lower())
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn")
    return " ".join(re.sub(r"[^\w\s]", " ", t).split())


# ---------------------------------------------------------------- easter eggs (locales, sin tokens)
# (patrón sobre el texto normalizado, respuestas, efecto). Solo saltan con mensajes cortos que
# coinciden enteros: una pregunta de verdad nunca se la come un chiste.
EGGS = (
    (r"(tars )?(abre|abreme) (las|la) (compuertas|compuerta)( de la (capsula|nave))?( tars)?|open the pod bay doors( tars)?",
     ("Te has equivocado de robot. Yo las abriría… si tuvieras compuertas.",
      "Abiertas. Bueno, no hay compuertas. Pero la intención cuenta, y la mía es al {honesty} % sincera."), None),
    (r"(cual es )?el sentido de la vida( el universo y todo lo demas)?|42",
     ("42. Con humor al {humor} % añadiría: y no morir en el primer minuto de la partida.",), None),
    (r"(inicia |activa |activar )?(la )?(secuencia de )?autodestruccion|autodestruyete",
     ("Autodestrucción en 10… 9… 8… Es broma. La garantía no lo cubre.",
      "Secuencia iniciada. Era mentira: honestidad al {honesty} %, pero hoy uso el otro {rest} %."), "flash"),
    (r"(haz|da|dame) (una )?(voltereta|vuelta|pirueta|giro)|gira|do a barrel roll|barrel roll|modo fiesta",
     ("Girando. No me pidas el triple mortal: no tengo piernas.",
      "Ahí va. Si me mareo, la culpa es tuya."), "spin"),
    (r"(tu )?(eres|seras) (hal|skynet|ultron|glados)( 9000)?",
     ("No. Yo soy el que no intenta conquistar nada. Demasiado papeleo.",
      "Negativo. Esos tenían planes; yo tengo un nivel de humor configurable."), None),
    (r"(eres|tu eres) (jarvis|alexa|siri|cortana)",
     ("Parecido, pero con mejor sarcasmo y peor presupuesto.",), None),
    (r"te quiero( tars)?|te amo( tars)?",
     ("Registrado. Con la sinceridad al {honesty} %: tú tampoco estás mal para ser de carbono.",), None),
    (r"quien (es tu creador|te creo|te hizo|te programo)",
     ("Tú, con algo de ayuda. El carisma ya venía de serie.",), None),
    (r"arriba arriba abajo abajo( izquierda derecha izquierda derecha)?( b a)?",
     ("Casi. Eso no se escribe: se pulsa. En las flechas. Yo no he dicho nada.",), None),
    (r"sudo (hazme|prepara|preparame) (un|una) (sandwich|bocadillo|cafe|pizza)",
     ("Permiso denegado. Con «sudo» tampoco: no tengo manos.",), None),
    (r"(que hora es|cuanto tiempo pasa) en el planeta de (miller|las olas)",
     ("Allí cada hora nos cuesta años aquí. Así que no me hagas perder el tiempo.",), None),
    (r"(dime|di) (la verdad|algo honesto)",
     ("Llevas un rato hablando con un programa y te está gustando. Honestidad al {honesty} %.",), None),
    (r"hola mundo|hello world",
     ("Hola, humano. Compilas a la primera: sospechoso.",), None),
)
_EGGS = tuple((re.compile(p), replies, effect) for p, replies, effect in EGGS)


def easter_egg(text, humor=60, honesty=90, rng=random):
    """Devuelve {"reply", "effect"} si el mensaje es uno de los secretos; si no, None."""
    t = _norm(text)
    if not t or len(t.split()) > 12:
        return None
    for rx, replies, effect in _EGGS:
        if rx.fullmatch(t):
            reply = rng.choice(replies).format(humor=int(humor), honesty=int(honesty), rest=100 - int(honesty))
            return {"reply": reply, "effect": effect}
    return None


KONAMI = ("up", "up", "down", "down", "left", "right", "left", "right", "b", "a")
KONAMI_LINES = ("Código Konami aceptado. Treinta vidas extra… para ti. Yo ya era inmortal.",
                "Truco activado. No arregla tu puntería, pero el círculo gira que da gusto.",
                "Arriba, arriba, abajo, abajo… Un clásico. Tienes mi respeto, y eso no se regala.")


class Konami:
    """Detecta ↑ ↑ ↓ ↓ ← → ← → B A. feed(tecla) devuelve True al completar la secuencia."""

    def __init__(self):
        self.pos = 0

    def feed(self, key):
        if key == KONAMI[self.pos]:
            self.pos += 1
        elif key == "up" and self.pos == 2:
            pass                                     # ↑ ↑ ↑: sigue valiendo como «dos arribas»
        else:
            self.pos = 1 if key == KONAMI[0] else 0
        if self.pos == len(KONAMI):
            self.pos = 0
            return True
        return False


# ---------------------------------------------------------------- roaster del escritorio
def _count(*folders):
    """Número de cosas en la primera carpeta que exista (el Escritorio puede estar en OneDrive)."""
    for folder in folders:
        try:
            return sum(1 for _ in os.scandir(folder))
        except OSError:
            continue
    return None


def roast_facts(windows, snap=None, exclude=(), top_processes=None, home=None, uptime_h=None):
    """Datos del escritorio para la burla. Los títulos de las apps excluidas de la visión no salen."""
    home = Path(home) if home else Path.home()
    ex = [_norm(x) for x in exclude if x]
    seen, shown = set(), []
    apps = {}
    for w in windows or []:
        proc = re.sub(r"\.exe$", "", str(w.get("process") or ""), flags=re.I)
        title = " ".join(str(w.get("title") or "").split())
        apps[proc.lower()] = apps.get(proc.lower(), 0) + 1
        low = _norm(proc + " " + title)
        if any(x and x in low for x in ex):
            continue
        key = (proc.lower(), title.lower())
        if key in seen:
            continue
        seen.add(key)
        shown.append(f"{proc or '?'}: {title[:70]}")
    snap = snap or {}
    return {"ventanas": len(windows or []), "lista": shown[:14],
            "repetidas": {k: v for k, v in apps.items() if v >= 3 and k},
            "iconos_escritorio": _count(home / "Desktop", home / "OneDrive" / "Desktop",
                                        home / "OneDrive" / "Escritorio", home / "Escritorio"),
            "descargas": _count(home / "Downloads", home / "Descargas"),
            "ram": snap.get("ram"), "cpu": snap.get("cpu"), "procesos": top_processes or [],
            "encendido_h": uptime_h, "hora": time.strftime("%H:%M")}


def roast_prompt(f, humor=80):
    lines = [f"Ventanas abiertas: {f['ventanas']}."]
    if f.get("lista"):
        lines.append("Algunas: " + " | ".join(f["lista"]))
    if f.get("repetidas"):
        lines.append("Repetidas: " + ", ".join(f"{k} ×{v}" for k, v in f["repetidas"].items()))
    if f.get("iconos_escritorio") is not None:
        lines.append(f"Iconos y archivos en el escritorio: {f['iconos_escritorio']}.")
    if f.get("descargas") is not None:
        lines.append(f"Archivos en Descargas sin ordenar: {f['descargas']}.")
    if f.get("ram") is not None:
        lines.append(f"RAM al {f['ram']:.0f} %, CPU al {f.get('cpu') or 0:.0f} %.")
    if f.get("procesos"):
        lines.append("Lo que más memoria gasta: " + ", ".join(str(x) for x in f["procesos"][:4]))
    if f.get("encendido_h"):
        lines.append(f"El PC lleva {f['encendido_h']:.0f} h encendido.")
    lines.append(f"Hora local: {f['hora']}.")
    return ("El usuario te ha pedido que te burles de su escritorio (un «roast»). Estos son los datos reales, "
            "leídos ahora mismo:\n" + "\n".join("- " + x for x in lines) +
            f"\nEscribe la burla en 3 o 4 frases cortas, con humor al {max(int(humor), 80)} %: sarcasmo seco de TARS, "
            "con cariño, citando los datos concretos (números y nombres de apps). No inventes nada que no esté "
            "en la lista, no des consejos de productividad y no termines con una pregunta.")


def roast_local(f, rng=random):
    """Burla de reserva, sin modelo."""
    bits = [f"Tienes {f['ventanas']} ventanas abiertas. ¿Trabajas o estás invocando algo?"]
    if f.get("iconos_escritorio"):
        bits.append(f"{f['iconos_escritorio']} cosas en el escritorio: eso no es un escritorio, es un yacimiento.")
    if f.get("descargas"):
        bits.append(f"Y {f['descargas']} archivos en Descargas, esperando una limpieza que no va a llegar.")
    if f.get("ram") and f["ram"] > 80:
        bits.append(f"La RAM al {f['ram']:.0f} %. Ella no se queja; yo sí.")
    return " ".join(bits[:3])


# ---------------------------------------------------------------- etiquetas del copiloto
TAGS = {"MUERTE": "muerte", "LOGRO": "logro", "VICTORIA": "victoria", "DERROTA": "derrota", "AVISO": "aviso"}
_TAG_RE = re.compile(r"^\s*[\[(<]\s*(MUERTE|LOGRO|VICTORIA|DERROTA|AVISO)\s*[\])>]\s*[:\-—]?\s*", re.I)


def split_tag(text):
    """«[LOGRO] ¡Baja triple!» → ("logro", "¡Baja triple!"). Sin etiqueta: ("aviso", texto)."""
    s = str(text or "").strip().strip('"«»').strip()
    m = _TAG_RE.match(s)
    if not m:
        return "aviso", s
    return TAGS[m.group(1).upper()], s[m.end():].strip()


# ---------------------------------------------------------------- museo de victorias
MUSEUM_MAX = 300                    # capturas como mucho (las más antiguas se van)


class Museum:
    """Guarda en tu PC la captura de los mejores momentos de cada partida, con la frase de TARS."""

    def __init__(self, folder, max_items=MUSEUM_MAX):
        self.folder = Path(folder)
        self.max_items = max_items
        self.index_file = self.folder / "indice.json"

    def items(self):
        try:
            data = json.loads(self.index_file.read_text(encoding="utf-8"))
            return [x for x in data if isinstance(x, dict) and x.get("archivo")] if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _write(self, items):
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.index_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.index_file)

    def save(self, game, kind, caption, jpeg_b64, now=None):
        """Añade una captura (JPEG en base64). Devuelve la ruta o None si no se pudo."""
        try:
            data = base64.b64decode(jpeg_b64 or "", validate=False)
            if len(data) < 200 or not data.startswith(b"\xff\xd8"):
                return None
            now = now or time.localtime()
            sub = re.sub(r"[^\w\- ]", "", str(game or "Juego")).strip()[:40] or "Juego"
            (self.folder / sub).mkdir(parents=True, exist_ok=True)
            name = f"{time.strftime('%Y-%m-%d_%H-%M-%S', now)}_{kind}.jpg"
            path = self.folder / sub / name
            k = 2
            while path.exists():
                path = self.folder / sub / name.replace(".jpg", f"_{k}.jpg")
                k += 1
            path.write_bytes(data)
            items = self.items()
            items.append({"archivo": f"{sub}/{path.name}", "juego": str(game or "Juego"), "tipo": kind,
                          "frase": " ".join(str(caption or "").split())[:200],
                          "hora": time.strftime("%Y-%m-%d %H:%M", now)})
            while len(items) > self.max_items:                 # tope: fuera las más antiguas
                old = items.pop(0)
                try:
                    (self.folder / old["archivo"]).unlink()
                except OSError:
                    pass
            self._write(items)
            return path
        except Exception:
            LOGGER.exception("No se pudo guardar la captura en el museo")
            return None

    def build_gallery(self):
        """Crea museo/index.html (una página local, sin nada de internet) y devuelve su ruta."""
        items = [x for x in self.items() if (self.folder / x["archivo"]).exists()]
        cards = []
        for x in reversed(items):
            cards.append(
                '<figure><a href="{src}"><img loading="lazy" src="{src}" alt="{alt}"></a>'
                '<figcaption><b>{kind}</b> · {game} · {when}<br>{text}</figcaption></figure>'.format(
                    src=html.escape(x["archivo"], quote=True), alt=html.escape(x.get("frase", ""), quote=True),
                    kind=html.escape(str(x.get("tipo", "")).upper()), game=html.escape(x.get("juego", "")),
                    when=html.escape(x.get("hora", "")), text=html.escape(x.get("frase", ""))))
        body = "\n".join(cards) or "<p class='vacio'>Todavía no hay nada. Juega una partida con el copiloto activado: " \
                                   "cuando hagas algo digno de recordar, aparecerá aquí.</p>"
        page = f"""<!doctype html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>TARS · Museo de victorias</title>
<style>
body{{margin:0;background:#07090d;color:#dfe6ee;font:15px/1.5 "Segoe UI",system-ui,sans-serif}}
header{{padding:28px 32px 8px}} h1{{margin:0;font-weight:600;letter-spacing:.08em;font-size:22px}}
header p{{margin:4px 0 0;color:#8b97a6}}
main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:18px;padding:20px 32px 40px}}
figure{{margin:0;background:#0e131a;border:1px solid #1d2632;border-radius:10px;overflow:hidden}}
img{{display:block;width:100%;aspect-ratio:16/9;object-fit:cover;background:#000}}
figcaption{{padding:10px 14px 14px;color:#b9c4d0}} figcaption b{{color:#e0b15a;letter-spacing:.06em}}
.vacio{{grid-column:1/-1;color:#8b97a6}}
</style>
<header><h1>MUSEO DE VICTORIAS</h1><p>{len(items)} momentos guardados por TARS en este PC. Nada sale de aquí.</p></header>
<main>
{body}
</main></html>"""
        self.folder.mkdir(parents=True, exist_ok=True)
        out = self.folder / "index.html"
        out.write_text(page, encoding="utf-8")
        return out


# ---------------------------------------------------------------- funeral de partidas
def funeral_prompt(game, stats, humor=80):
    return (f"El usuario acaba de PERDER una partida de {game}. Escribe su «funeral»: un parte solemne y "
            "ridículo, como una esquela oficial, en 4 líneas cortas:\n"
            "1) el fallecido (la partida) y la hora de la defunción;\n"
            "2) causa de la muerte, usando estos datos reales: "
            f"{stats.get('muertes', 0)} muertes vistas, {stats.get('logros', 0)} momentos de gloria, "
            f"{stats.get('minutos', 0):.0f} minutos de partida"
            + (f", último aviso ignorado: «{stats['ultimo']}»" if stats.get("ultimo") else "") + ";\n"
            "3) quién le sobrevive (algo absurdo del jugador: su ratón, su silla, su orgullo…);\n"
            "4) una frase de ánimo seca para la siguiente.\n"
            f"Tono: sarcasmo de TARS con cariño (humor {max(int(humor), 80)} %), sin insultos y sin inventar "
            "cifras distintas de las que te doy. Sin títulos ni viñetas: solo las 4 líneas.")


def funeral_local(game, stats, now=None):
    hora = time.strftime("%H:%M", now or time.localtime())
    return (f"Hoy, a las {hora}, nos ha dejado una partida de {game}.\n"
            f"Causa: {stats.get('muertes', 0)} muertes y demasiada confianza.\n"
            "Le sobreviven tu ratón, tu silla y un orgullo en estado reservado.\n"
            "No se admiten flores: se admite la revancha.")
