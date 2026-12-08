"""TARS · copiloto de partida: qué juego es, qué mirar, dónde ponerse y el informe final.

Sin Qt: aquí solo hay datos y cálculos (se prueban sin ventanas). La ventana flotante está en
tars_overlay.py y la lógica que lo une todo en tars_ventana_juego.py.

TARS NO toca el juego: no lee su memoria ni inyecta nada. Solo mira la pantalla (como OBS o
Discord) y habla, así que es compatible con los anti-trampas.
"""
from __future__ import annotations

import csv
import fnmatch
import math
import re
import time
from datetime import datetime

import numpy as np

# ---------------------------------------------------------------- perfiles de juego
# Rectángulos normalizados (x, y, ancho, alto) sobre la pantalla del juego.
#   hud:  zonas del HUD por defecto que el círculo nunca debe tapar.
#   pref: posiciones preferidas para el círculo (centro normalizado), de mejor a peor.
#   look: qué buscar en la imagen para dar avisos útiles.
PROFILES = {
    "halo": {
        "name": "Halo Infinite",
        "processes": ["haloinfinite.exe"],
        "hud": [(0.00, 0.00, 0.30, 0.16),       # marcador y objetivo (arriba izquierda)
                (0.33, 0.00, 0.34, 0.12),       # escudo y tiempo (arriba centro)
                (0.00, 0.66, 0.30, 0.34),       # rastreador de movimiento, granadas y equipo
                (0.70, 0.70, 0.30, 0.30),       # arma y munición (abajo derecha)
                (0.00, 0.40, 0.28, 0.24)],      # feed de bajas y medallas (izquierda)
        "pref": [(0.955, 0.36), (0.955, 0.52), (0.80, 0.07), (0.045, 0.30)],
        "look": ("multijugador competitivo de Halo Infinite. Fíjate en: escudo bajo o roto (retirarse a "
                 "recargar), munición baja (recargar o cambiar de arma ANTES de asomarse), puntos rojos en "
                 "el rastreador de movimiento (por dónde viene el enemigo), granadas disponibles, armas de "
                 "poder o equipo en el mapa, el marcador y el tiempo (si van perdiendo, jugar el objetivo), "
                 "compañeros caídos (no pelear solo) y posiciones de altura o coberturas cerca."),
    },
    "cyberpunk": {
        "name": "Cyberpunk 2077",
        "processes": ["cyberpunk2077.exe"],
        "hud": [(0.00, 0.00, 0.34, 0.14),       # vida, nivel y efectos
                (0.70, 0.00, 0.30, 0.50),       # minimapa y misiones
                (0.70, 0.74, 0.30, 0.26),       # arma, munición y RAM
                (0.00, 0.76, 0.30, 0.24),       # mensajes y botín
                (0.55, 0.38, 0.25, 0.30)],      # opciones de diálogo
        "pref": [(0.045, 0.40), (0.045, 0.55), (0.42, 0.065), (0.62, 0.065)],
        "look": ("Cyberpunk 2077 (con mods). Fíjate en: vida baja (curarse con el inhalador o el MaxDoc), "
                 "RAM disponible y enemigos marcables (hackeos rápidos: reiniciar óptica, sobrecalentar, "
                 "cortocircuito), oportunidades de sigilo (enemigos de espaldas, cámaras, rutas por "
                 "conductos o puertas de Técnica/Cuerpo), botín o contenedores cercanos, objetivo de la "
                 "misión, nivel de búsqueda policial, diálogos con opciones especiales y combustible o daño "
                 "del vehículo."),
    },
    "minecraft": {
        "name": "Minecraft",
        "processes": ["javaw.exe", "java.exe", "minecraft*.exe"],
        "title": r"^minecraft",
        "hud": [(0.28, 0.80, 0.44, 0.20),       # barra rápida, corazones, hambre y experiencia
                (0.00, 0.62, 0.40, 0.30),       # chat
                (0.30, 0.00, 0.40, 0.10),       # barra de jefe
                (0.00, 0.00, 0.36, 0.45)],      # pantalla F3 (si está abierta)
        "pref": [(0.955, 0.12), (0.955, 0.30), (0.045, 0.52), (0.955, 0.52)],
        "look": ("Minecraft Java (Prism Launcher, quizá con mods). Fíjate en: corazones y hambre (comer o "
                 "retirarse), si se hace de noche o hay tormenta (refugio, cama), mobs peligrosos cerca "
                 "(creepers, esqueletos, endermen: no mirarlos), lava o caídas, minerales visibles "
                 "(diamante, hierro, oro, redstone), herramientas o armadura que se van a romper, inventario "
                 "lleno, y aldeas, estructuras o recursos interesantes a la vista."),
    },
}
GENERIC = {
    "name": "un juego",
    "processes": [],
    "hud": [(0.00, 0.00, 0.30, 0.12), (0.70, 0.00, 0.30, 0.30), (0.00, 0.75, 0.30, 0.25),
            (0.70, 0.75, 0.30, 0.25), (0.30, 0.85, 0.40, 0.15)],
    "pref": [(0.955, 0.42), (0.045, 0.42), (0.50, 0.06)],
    "look": ("Fíjate en la vida o los recursos bajos, enemigos o peligros, objetivos, objetos útiles cerca y "
             "cualquier oportunidad clara para el jugador."),
}
KNOWN_PROCESSES = sorted({p for prof in PROFILES.values() for p in prof["processes"] if "*" not in p and
                          p not in ("javaw.exe", "java.exe")} | {"haloinfinite.exe", "cyberpunk2077.exe"})

# Candidatos para el círculo (centro normalizado). Nunca en el centro: ahí está la mira.
CANDIDATES = [(0.045, 0.30), (0.045, 0.42), (0.045, 0.55), (0.045, 0.68),
              (0.955, 0.12), (0.955, 0.30), (0.955, 0.42), (0.955, 0.55), (0.955, 0.68),
              (0.30, 0.065), (0.42, 0.065), (0.58, 0.065), (0.70, 0.065), (0.80, 0.07)]


def identify(process, title=""):
    """Clave del perfil («halo», «cyberpunk», «minecraft») o «generic»."""
    p = (process or "").lower()
    t = (title or "").strip().lower()
    for key, prof in PROFILES.items():
        if any(fnmatch.fnmatch(p, pat) for pat in prof["processes"]):
            rx = prof.get("title")
            if rx and not re.search(rx, t):
                continue                       # java.exe que no es Minecraft
            return key
    return "generic"


def profile(key):
    return PROFILES.get(key, GENERIC)


# ---------------------------------------------------------------- avisos
TIP_PROMPT = (
    "MODO PARTIDA. El usuario está jugando a {game} AHORA MISMO y esta es su pantalla (tú no sales en "
    "ella). Eres su copiloto y su compañero de vicio: {look}\n"
    "Llevas {mins} de partida. Tus últimos comentarios fueron: {last}.\n"
    "Mira la imagen y elige UNA de estas reacciones. Empieza SIEMPRE con su etiqueta entre corchetes y "
    "sigue con UNA frase de como mucho 16 palabras (ejemplo: «[MUERTE] El suelo te echaba de menos.»):\n"
    "1) [MUERTE] Si el jugador acaba de MORIR (pantalla de muerte, killcam, «reapareciendo», «has muerto», "
    "«flatline», cámara del que lo mató): búrlate con cariño, con un chiste bueno y fresco, como un "
    "amigo que se ríe contigo, no de ti. Puedes añadir un consejo de 3-4 palabras para la próxima.\n"
    "2) [LOGRO] Si acaba de lograr algo (baja, medalla, racha, varias bajas seguidas, un objetivo): "
    "celébralo con humor exagerado o un piropo sarcástico.\n"
    "3) [VICTORIA] Si la pantalla dice que GANÓ la partida: celébralo a lo grande.\n"
    "4) [DERROTA] Si la pantalla dice que PERDIÓ la partida: consuelo con humor, nunca cruel.\n"
    "5) [AVISO] Si ves una oportunidad o un peligro CONCRETO para los próximos segundos: díselo directo y "
    "accionable, con un toque de gracia.\n"
    "Aquí morir NO es un tema serio: es un videojuego y el humor está al {humor} %, así que sí bromeas. "
    "Varía los chistes (nada de repetir la estructura de tus últimos comentarios), sin insultos de "
    "verdad, sin describir la imagen y sin inventar lo que no se ve. Si es un menú, una pantalla de "
    "carga o no pasa nada interesante, responde exactamente: NADA")


def tip_prompt(key, minutes, last_tips, humor):
    prof = profile(key)
    last = "; ".join(f"«{t}»" for t in last_tips[-3:]) or "ninguno"
    mins = f"{int(minutes)} min" if minutes >= 1 else "menos de un minuto"
    return TIP_PROMPT.format(game=prof["name"], look=prof["look"], mins=mins, last=last, humor=int(humor))


def clean_tip(text, max_words=22):
    """Deja una frase corta y limpia; None si el modelo dijo NADA o no sirve."""
    t = " ".join(str(text or "").replace("\n", " ").split()).strip().strip('"«»').strip()
    t = re.sub(r"^[\[(<]\s*(MUERTE|LOGRO|VICTORIA|DERROTA|AVISO)\s*[\])>]\s*[:\-—]?\s*", "", t, flags=re.I)
    if not t or t.upper().startswith("NADA") or len(t) < 4:
        return None
    t = re.sub(r"^(TARS|Aviso|Consejo)\s*[:\-—]\s*", "", t, flags=re.I).strip().strip('"«»').strip()
    if not t or t.upper().startswith("NADA"):
        return None
    words = t.split()
    if len(words) > max_words:
        t = " ".join(words[:max_words]).rstrip(",;:") + "…"
    return t


def too_similar(tip, previous, threshold=0.6):
    """Evita repetir el mismo aviso con otras palabras."""
    import difflib
    a = re.sub(r"\W+", " ", tip.lower())
    return any(difflib.SequenceMatcher(None, a, re.sub(r"\W+", " ", p.lower())).ratio() > threshold
               for p in previous[-4:])


# ---------------------------------------------------------------- posición inteligente
def edge_map(gray):
    """Bordes de una miniatura en grises (0..1). Los HUD tienen muchos bordes fijos."""
    g = np.asarray(gray, dtype=np.float32)
    gx = np.abs(np.diff(g, axis=1, prepend=g[:, :1]))
    gy = np.abs(np.diff(g, axis=0, prepend=g[:1, :]))
    return gx + gy


class Placer:
    """Elige dónde poner el círculo: evita el HUD conocido del juego y lo que en la pantalla se
    comporta como HUD (bordes que no se mueven), y se aleja del centro (la mira). Cambia de sitio
    como mucho cada `min_move_s` y solo si el nuevo sitio es claramente mejor."""

    def __init__(self, key="generic", min_move_s=25.0):
        self.key = key
        self.min_move_s = min_move_s
        self.static = None              # bordes persistentes (media exponencial)
        self.prev = None
        self.current = None
        self.moved_at = -1e9
        self.scores = {}

    def set_game(self, key):
        if key != self.key:
            self.key, self.static, self.prev, self.current = key, None, None, None

    def feed(self, gray):
        """Añade una miniatura (p. ej. 64×36 en grises)."""
        e = edge_map(gray)
        if self.prev is not None and self.prev.shape == e.shape:
            still = np.minimum(e, self.prev)            # borde en los dos fotogramas = no se mueve
            self.static = still if self.static is None or self.static.shape != e.shape else \
                self.static * 0.7 + still * 0.3
        self.prev = e

    @staticmethod
    def _inside(cx, cy, rect, pad=0.0):
        x, y, w, h = rect
        return x - pad <= cx <= x + w + pad and y - pad <= cy <= y + h + pad

    def score(self, cand):
        """Más bajo = mejor sitio."""
        cx, cy = cand
        prof = profile(self.key)
        s = 0.0
        if any(self._inside(cx, cy, r, 0.03) for r in prof["hud"]):
            s += 5.0                                    # tapa el HUD conocido
        pref = prof["pref"]
        if cand in pref:
            s -= 0.6 * (len(pref) - pref.index(cand)) / len(pref)
        d = math.hypot(cx - 0.5, (cy - 0.5) * 0.6)
        s += max(0.0, 0.42 - d) * 6.0                   # cerca de la mira
        if self.static is not None:
            h, w = self.static.shape
            x0, x1 = int(max(0, (cx - 0.05) * w)), int(min(w, (cx + 0.05) * w + 1))
            y0, y1 = int(max(0, (cy - 0.08) * h)), int(min(h, (cy + 0.08) * h + 1))
            patch = self.static[y0:y1, x0:x1]
            if patch.size:
                ref = float(self.static.mean()) + 1e-3
                s += min(3.0, float(patch.mean()) / ref) * 0.8      # parece HUD (bordes fijos)
        return s

    def choose(self, now=None):
        """Centro normalizado (x, y) donde debe estar el círculo."""
        now = time.monotonic() if now is None else now
        self.scores = {c: self.score(c) for c in CANDIDATES}
        best = min(self.scores, key=self.scores.get)
        if self.current is None:
            self.current, self.moved_at = best, now
        elif best != self.current and now - self.moved_at >= self.min_move_s and \
                self.scores[best] < self.scores.get(self.current, 99) - 0.5:
            self.current, self.moved_at = best, now
        return self.current


def bubble_side(cx):
    """La burbuja de texto se abre hacia el centro de la pantalla."""
    return "right" if cx < 0.5 else "left"


# ---------------------------------------------------------------- informe de partida
class SessionLog:
    """Registro REAL de la partida: coste de TARS y del copiloto, segundo a segundo. Se guarda en
    ~/.tars/partidas/AAAAMMDD-HHMM-juego.csv y deja un resumen para el chat."""
    FIELDS = ["t", "juego", "cpu_tars", "cpu_sistema", "ram_tars_mb", "gpu", "vram_mb", "gpu_temp", "fps_juego",
              "fps_low1", "fps_circulo", "captura_ms", "codificar_ms", "modelo_ms", "aviso"]

    def __init__(self, game_key, game_name):
        self.key, self.name = game_key, game_name
        self.start = time.monotonic()
        self.started_at = datetime.now()
        self.rows = []
        self.tips = []
        self.silent = 0
        self.errors = 0
        self.model_ms = []
        self.capture_ms = []
        self.encode_ms = []

    def sample(self, snap, fps_circle=0.0):
        gpu = snap.get("gpu") or {}
        fs = snap.get("frame_stats") or {}
        self.rows.append({"t": round(time.monotonic() - self.start, 1), "juego": self.name,
                          "cpu_tars": round(snap.get("proc_cpu", 0.0), 2), "cpu_sistema": round(snap.get("cpu", 0.0), 1),
                          "ram_tars_mb": round(snap.get("proc_mb", 0.0)), "gpu": gpu.get("util", ""),
                          "vram_mb": gpu.get("vram_used", ""), "gpu_temp": gpu.get("temp", ""),
                          "fps_juego": round(fs["fps"], 1) if fs.get("fps") else "",
                          "fps_low1": round(fs["low1"], 1) if fs.get("low1") else "",
                          "fps_circulo": round(fps_circle, 1),
                          "captura_ms": "", "codificar_ms": "", "modelo_ms": "", "aviso": ""})

    def capture(self, cap_ms, enc_ms):
        self.capture_ms.append(cap_ms)
        self.encode_ms.append(enc_ms)
        if self.rows:
            self.rows[-1]["captura_ms"] = round(cap_ms, 1)
            self.rows[-1]["codificar_ms"] = round(enc_ms, 1)

    def event(self, kind):
        """Cuenta lo que el copiloto vio pasar: muerte, logro, victoria, derrota."""
        if not hasattr(self, "events"):
            self.events = {}
        self.events[kind] = self.events.get(kind, 0) + 1

    def answer(self, ms, tip):
        self.model_ms.append(ms)
        if tip:
            self.tips.append(tip)
        else:
            self.silent += 1
        if self.rows:
            self.rows[-1]["modelo_ms"] = round(ms)
            self.rows[-1]["aviso"] = tip or "NADA"

    @staticmethod
    def _avg(xs):
        return sum(xs) / len(xs) if xs else 0.0

    @staticmethod
    def _p95(xs):
        if not xs:
            return 0.0
        s = sorted(xs)
        return s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))]

    def summary(self):
        mins = (time.monotonic() - self.start) / 60.0
        cpu = [r["cpu_tars"] for r in self.rows]
        fps = [r["fps_circulo"] for r in self.rows if r["fps_circulo"]]
        ev = getattr(self, "events", {})

        def nums(k):
            out = []
            for r in self.rows:
                try:
                    out.append(float(r.get(k)))
                except (TypeError, ValueError):
                    pass
            return out
        fps_game, low1, temps, gpu_u = nums("fps_juego"), nums("fps_low1"), nums("gpu_temp"), nums("gpu")
        return {"juego": self.name, "clave": self.key,
                "fps_juego": self._avg(fps_game) or None, "fps_low1": self._avg(low1) or None,
                "gpu_temp_max": max(temps) if temps else None, "gpu_util": self._avg(gpu_u) or None,
                "cpu_sistema": self._avg(nums("cpu_sistema")), "minutos": mins, "avisos": len(self.tips), "silencios": self.silent,
                "muertes": ev.get("muerte", 0), "logros": ev.get("logro", 0) + ev.get("victoria", 0),
                "victorias": ev.get("victoria", 0), "derrotas": ev.get("derrota", 0),
                "errores": self.errors, "cpu_tars_media": self._avg(cpu), "cpu_tars_max": max(cpu) if cpu else 0.0,
                "ram_tars_mb": max((r["ram_tars_mb"] for r in self.rows), default=0),
                "fps_circulo": self._avg(fps), "captura_ms": self._avg(self.capture_ms),
                "codificar_ms": self._avg(self.encode_ms), "modelo_ms": self._avg(self.model_ms),
                "modelo_p95_ms": self._p95(self.model_ms)}

    @staticmethod
    def describe(s):
        lines = [f"{s['juego']}: {s['minutos']:.0f} min · {s['avisos']} avisos ({s['silencios']} veces no había "
                 f"nada útil{', ' + str(s['errores']) + ' errores' if s['errores'] else ''})",
                 f"Coste de TARS: CPU media {s['cpu_tars_media']:.1f} % (máx. {s['cpu_tars_max']:.1f} %) · "
                 f"RAM {s['ram_tars_mb']:.0f} MB · círculo a {s['fps_circulo']:.0f} FPS",
                 f"Captura {s['captura_ms']:.0f} ms + JPEG {s['codificar_ms']:.0f} ms cada análisis · "
                 f"respuesta del modelo {s['modelo_ms'] / 1000:.1f} s de media "
                 f"(95 %: {s['modelo_p95_ms'] / 1000:.1f} s)"]
        if s.get("fps_juego") or s.get("gpu_temp_max"):
            perf = []
            if s.get("fps_juego"):
                perf.append(f"{s['fps_juego']:.0f} FPS medios" + (f" (1 % bajo {s['fps_low1']:.0f})"
                                                                   if s.get("fps_low1") else ""))
            if s.get("gpu_util"):
                perf.append(f"GPU al {s['gpu_util']:.0f} %")
            if s.get("gpu_temp_max"):
                perf.append(f"máx. {s['gpu_temp_max']:.0f} °C")
            lines.insert(1, "Rendimiento del juego: " + " · ".join(perf))
        if s.get("muertes") or s.get("logros") or s.get("derrotas"):
            lines.insert(1, f"Lo que vio el copiloto: {s.get('muertes', 0)} muertes · {s.get('logros', 0)} momentos "
                            f"de gloria · {s.get('victorias', 0)} victorias · {s.get('derrotas', 0)} derrotas")
        return lines

    def save(self, folder):
        if not self.rows:
            return None
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{self.started_at:%Y%m%d-%H%M}-{self.key}.csv"
            with path.open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=self.FIELDS)
                w.writeheader()
                w.writerows(self.rows)
            return path
        except OSError:
            return None
