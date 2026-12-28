"""TARS · rutinas: tareas que se lanzan solas a su hora mientras TARS está abierto (o, si se activa en F8,
también cerrado: Windows lo abre; ver tars_inicio).

La receta dice CÓMO se hace algo; la rutina dice CUÁNDO. Si a su hora el PC estaba apagado o dormido, la
rutina no se hace a destiempo: pasado su margen queda anotada como «se me pasó» y espera a la siguiente.
Se guardan en ~/.tars/rutinas.json, y lo que hizo cada una en ~/.tars/rutinas-registro.jsonl.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import tars_memoria as memoria
from tars_memoria import normalize

LOGGER = logging.getLogger("tars.rutinas")
MAX_ROUTINES = 30
MIN_EVERY = 15                       # minutos: cada vuelta gasta modelo
DEFAULT_MARGIN = 120                 # minutos de retraso con los que aún tiene sentido hacerla
MAX_LOG_BYTES = 1_000_000
DAYS = ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo")
DAY_NAMES = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
EXAM = "@examen"                     # encargo especial: pasar el examen semanal


def data_dir():
    return Path(os.getenv("TARS_DATA_DIR", str(Path.home() / ".tars")))


# ---------------------------------------------------------------- entender «cada lunes a las 7:30 …»
_D = r"(?:lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bados?|domingos?)"
_HOUR = (r"(?:a|sobre)\s+las?\s+(?P<h>\d{1,2})(?:[:.h](?P<m>\d{2}))?\s*(?:h\b|horas?\b)?\s*"
         r"(?P<ap>a\.?\s?m\.?(?!\w)|p\.?\s?m\.?(?!\w)|de\s+la\s+(?:ma[ñn]ana|tarde|noche|madrugada))?")
_DAYS = (
    rf"(?:(?P<todos>(?:todos\s+los\s+d[ií]as|cada\s+d[ií]a|a\s+diario|diariamente))|"
    rf"(?P<lab>(?:de\s+lunes\s+a\s+viernes|(?:cada|todos\s+los|los)\s+d[ií]as?\s+(?:laborables?|h[aá]biles?)|"
    rf"entre\s+semana))|"
    rf"(?P<fin>(?:los\s+|cada\s+)?fin(?:es)?\s+de\s+semana)|"
    rf"(?:cada|todas\s+las)\s+(?P<parte>ma[ñn]ana|tarde|noche)s?|"
    rf"(?P<art>cada|todos\s+los|los|el)\s+(?P<dias>{_D}(?:\s*(?:,|y|e)\s*{_D})*))")
_WHEN = re.compile(rf"{_DAYS}\s*,?\s*{_HOUR}", re.I)
_WHEN_BACK = re.compile(rf"\b{_HOUR}\s*,?\s*{_DAYS}\b", re.I)          # «a las 9 de la noche todos los días»
_EVERY = re.compile(r"cada\s+(?:(?P<n>\d{1,4})\s+)?(?P<u>minutos?|horas?|h|min)\b", re.I)
_LEAD = re.compile(r"^\s*(?:tars,?\s+)?(?P<p>(?:prog?r[aá]ma(?:me)?|crea(?:me)?|a[ñn]ade|nueva|pon(?:me)?)?\s*"
                   r"(?:una\s+|la\s+)?(?:rutina|tarea)?\s*:?)\s*", re.I)
_VERBS = {"dame", "haz", "hazme", "revisa", "manda", "mandame", "dime", "avisame", "pasa", "busca", "lee", "resume",
          "resumeme", "abre", "crea", "usa", "recuerdame", "mira", "comprueba", "escribe", "pon", "ponme", "lanza",
          "ejecuta", "cuentame", "prepara", "preparame", "apaga", "enciende", "cierra", "copia", "ordena", "organiza",
          "analiza", "vigila", "enviame", "envia", "sigue", "repasa", "muestrame", "genera", "saludame", "borra",
          "actualiza", "guarda", "consulta", "leeme", "buscame", "quiero"}


def _find_when(text):
    return _WHEN.search(text) or _WHEN_BACK.search(text)


def parse_when(text):
    """(horario, resto del texto) o (None, texto). Horario: {"tipo", "hora", "dias"} o {"tipo", "cada"}."""
    text = str(text or "")
    m = _find_when(text)
    if m:
        h, mi = int(m.group("h")), int(m.group("m") or 0)
        ap = normalize(m.group("ap") or m.group("parte") or "").replace(" ", "")
        if h < 12 and (ap == "pm" or ap.endswith(("tarde", "noche"))):
            h += 12
        elif h == 12 and (ap == "am" or ap.endswith("madrugada") or ap.endswith("noche")):
            h = 0
        if h == 24:
            h = 0
        if h > 23 or mi > 59:
            return None, text
        if m.group("todos") or m.group("parte"):
            days = list(range(7))
        elif m.group("lab"):
            days = list(range(5))
        elif m.group("fin"):
            days = [5, 6]
        else:
            words = normalize(m.group("dias")).split()
            days = sorted({i for i, d in enumerate(DAYS) for w in words if w.rstrip("s") == d.rstrip("s")})
        when = {"tipo": "dias", "hora": f"{h:02d}:{mi:02d}", "dias": days}
    else:
        m = _EVERY.search(text)
        if not m:
            return None, text
        n = int(m.group("n") or 1) * (60 if m.group("u").lower().startswith("h") else 1)
        when = {"tipo": "cada", "cada": max(MIN_EVERY, min(7 * 24 * 60, n))}
    rest = (text[:m.start()] + " " + text[m.end():]).strip()
    return when, re.sub(r"\s+", " ", rest).strip(" ,.:;-")


def parse_request(text):
    """Una frase del chat que pide una rutina → {"cuando", "encargo"}; None si es otra cosa.
    «los lunes a las 8 tengo clase» NO es una rutina: tras el horario tiene que venir una orden."""
    raw = str(text or "").strip()
    if len(raw) > 1500:
        return None
    when, rest = parse_when(raw)
    if not when:
        return None
    m = _LEAD.match(rest)
    asked = bool(m and re.search(r"prog?r[aá]ma|rutina|tarea", m.group("p"), re.I))
    if m:
        rest = rest[m.end():].strip() if m.group("p").strip() and asked else rest
    if asked:                                    # «una rutina para que revises…» → «Quiero que revises…»
        rest = re.sub(r"^(?:para\s+)?que\s+(?=\w)", "Quiero que ", rest, count=1, flags=re.I)
        rest = re.sub(r"^para\s+(?=\w)", "", rest, count=1, flags=re.I)
    if not rest:
        return None
    first = normalize(rest).split()[:1]
    imperative = bool(first) and (first[0] in _VERBS or re.search(r"(ame|eme|melo|mela|melos|melas)$", first[0]))
    if not (asked or imperative or rest.startswith("/")) or "?" in raw:
        return None
    m = _find_when(raw)
    if m and not asked and (m.group("art") or "").lower() == "el":
        return None                              # «el lunes a las 7 recuérdame…» es una vez, no cada semana
    if re.fullmatch(r"(pasa|haz|hazte|lanza)( tu| el)? examen", normalize(rest)):
        return {"cuando": when, "encargo": EXAM}
    return {"cuando": when, "encargo": rest[0].upper() + rest[1:]}


def task_text(encargo):
    return "Pasar mi examen y avisar solo si empeoro" if str(encargo).strip() == EXAM else str(encargo)


def when_text(when):
    if when.get("tipo") == "cada":
        n = int(when["cada"])
        return f"cada {n // 60} h" if n % 60 == 0 and n >= 60 else f"cada {n} min"
    d = when["dias"]
    if len(d) == 7:
        name = "todos los días"
    elif d == [0, 1, 2, 3, 4]:
        name = "de lunes a viernes"
    elif d == [5, 6]:
        name = "los fines de semana"
    else:
        names = [DAY_NAMES[i] for i in d]
        name = "cada " + (", ".join(names[:-1]) + " y " + names[-1] if len(names) > 1 else names[0])
    return f"{name} a las {when['hora']}"


def valid_when(when):
    if not isinstance(when, dict):
        return False
    if when.get("tipo") == "cada":
        return isinstance(when.get("cada"), int) and MIN_EVERY <= when["cada"] <= 7 * 24 * 60
    return (when.get("tipo") == "dias" and bool(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(when.get("hora"))))
            and isinstance(when.get("dias"), list) and bool(when["dias"])
            and all(isinstance(d, int) and 0 <= d <= 6 for d in when["dias"]))


# ---------------------------------------------------------------- cuándo toca
def _at(day, hora):
    h, m = hora.split(":")
    return day.replace(hour=int(h), minute=int(m), second=0, microsecond=0)


def last_due(when, now):
    """La vez más reciente que tocaba (≤ now) en una rutina de días."""
    for back in range(8):
        t = _at(now - timedelta(days=back), when["hora"])
        if t <= now and t.weekday() in when["dias"]:
            return t
    return None


def next_due(r, now=None):
    now = now or datetime.now()
    when = r["cuando"]
    if when["tipo"] == "cada":
        return max(now, _iso(r.get("vista") or r["creada"], now) + timedelta(minutes=when["cada"]))
    for ahead in range(8):
        t = _at(now + timedelta(days=ahead), when["hora"])
        if t > now and t.weekday() in when["dias"]:
            return t
    return None


def _iso(value, default):
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return default


def _clean(r):
    """Rutina leída del disco, validada; None si no sirve."""
    if not isinstance(r, dict) or not valid_when(r.get("cuando")) or not str(r.get("encargo") or "").strip():
        return None
    now = datetime.now().isoformat(timespec="seconds")
    grants = r.get("permisos") if isinstance(r.get("permisos"), list) else []
    return {"id": str(r.get("id") or uuid.uuid4().hex[:8]), "nombre": str(r.get("nombre") or "Rutina")[:60],
            "encargo": str(r["encargo"])[:3000], "cuando": r["cuando"], "activa": bool(r.get("activa", True)),
            "telegram": bool(r.get("telegram", False)), "permisos": [str(g) for g in grants],
            "margen": int(r["margen"]) if isinstance(r.get("margen"), int) and r["margen"] > 0 else DEFAULT_MARGIN,
            "creada": str(r.get("creada") or now), "vista": r.get("vista"), "ultima": r.get("ultima"),
            "ultimo_ok": r.get("ultimo_ok"), "resumen": str(r.get("resumen") or "")[:2000]}


class RoutineStore:
    def __init__(self, folder=None):
        self.folder = Path(folder) if folder else data_dir()
        self.path = self.folder / "rutinas.json"
        self.log_path = self.folder / "rutinas-registro.jsonl"
        self.lock = threading.RLock()
        self.on_change = None                    # aviso tras guardar (la ventana ajusta la tarea de Windows)
        self._items = self._load()

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError):
            LOGGER.warning("rutinas.json no se pudo leer; se aparta y se empieza de cero")
            try:
                self.path.replace(self.path.with_suffix(".dañado.json"))
            except OSError:
                pass
            return []
        rows = data.get("rutinas") if isinstance(data, dict) else None
        return [c for c in map(_clean, rows if isinstance(rows, list) else []) if c][:MAX_ROUTINES]

    def save(self):
        with self.lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"version": 1, "rutinas": self._items}, ensure_ascii=False, indent=2),
                           encoding="utf-8")
            tmp.replace(self.path)
        if self.on_change is not None:
            self.on_change()

    def items(self):
        with self.lock:
            return [dict(r) for r in self._items]

    def get(self, rid):
        with self.lock:
            return next((dict(r) for r in self._items if r["id"] == rid), None)

    def find(self, name):
        """Por nombre, completo o por un trozo si solo encaja una."""
        want = normalize(name)
        rows = self.items()
        exact = [r for r in rows if normalize(r["nombre"]) == want]
        some = exact or [r for r in rows if want and want in normalize(r["nombre"])]
        return some[0] if len(some) == 1 else None

    def add(self, nombre, cuando, encargo, telegram=False):
        encargo = str(encargo or "").strip()
        self._check(cuando, encargo)
        with self.lock:
            if len(self._items) >= MAX_ROUTINES:
                raise ValueError(f"ya hay {MAX_ROUTINES} rutinas: borra alguna")
            base = name = " ".join(str(nombre or "").split())[:60] or (
                "Examen semanal" if encargo == EXAM else " ".join(encargo.split()[:6])[:60])
            k = 2
            while any(normalize(r["nombre"]) == normalize(name) for r in self._items):
                name, k = f"{base[:54]} ({k})", k + 1
            r = _clean({"nombre": name, "cuando": cuando, "encargo": encargo, "telegram": telegram})
            self._items.append(r)
            self.save()
            return dict(r)

    def edit(self, rid, nombre, cuando, encargo, telegram):
        """Cambia una rutina con las mismas comprobaciones que al crearla. Un encargo o un horario nuevos
        empiezan a contar desde ahora, y un encargo distinto pierde los permisos que tenía el anterior."""
        old = self.get(rid)
        if old is None:
            raise ValueError("esa rutina ya no existe")
        encargo = str(encargo or "").strip()
        self._check(cuando, encargo)
        name = " ".join(str(nombre or "").split())[:60] or old["nombre"]
        if any(r["id"] != rid and normalize(r["nombre"]) == normalize(name) for r in self.items()):
            raise ValueError("ya hay otra rutina con ese nombre")
        fields = {"nombre": name, "cuando": cuando, "encargo": encargo, "telegram": bool(telegram)}
        if cuando != old["cuando"]:
            fields["vista"] = datetime.now().isoformat(timespec="seconds")
        if encargo != old["encargo"]:
            fields["permisos"] = []
        return self.update(rid, **fields)

    @staticmethod
    def _check(cuando, encargo):
        if not valid_when(cuando):
            raise ValueError("no entiendo cuándo: prueba «cada lunes a las 7:30» o «cada 2 horas»")
        if len(encargo) < 4:
            raise ValueError("falta el encargo")
        if len(encargo) > 3000:
            raise ValueError("el encargo es demasiado largo: guárdalo como receta y que la rutina la use")
        if memoria.contains_secret(encargo):
            raise ValueError("el encargo parece llevar una contraseña o una clave")

    def update(self, rid, **fields):
        with self.lock:
            for i, r in enumerate(self._items):
                if r["id"] == rid:
                    new = _clean(dict(r, **fields))
                    if new is None:
                        raise ValueError("la rutina quedaría sin horario o sin encargo")
                    self._items[i] = new
                    self.save()
                    return dict(new)
        return None

    def delete(self, rid):
        with self.lock:
            n = len(self._items)
            self._items = [r for r in self._items if r["id"] != rid]
            if len(self._items) != n:
                self.save()
            return len(self._items) != n

    @staticmethod
    def _when_due(r, now):
        """Cuándo tocaba, si está pendiente ahora; si no, None."""
        seen = _iso(r["vista"] or r["creada"], now)
        if r["cuando"]["tipo"] == "cada":
            return now if now - seen >= timedelta(minutes=r["cuando"]["cada"]) else None
        t = last_due(r["cuando"], now)
        return t if t is not None and t > seen else None

    def worth_opening(self, now=None):
        """¿Hay ahora mismo alguna rutina de día y hora, aún en su margen? (Si no, Windows no debe abrir TARS.)"""
        now = now or datetime.now()
        for r in self.items():
            t = self._when_due(r, now) if r["activa"] and r["cuando"]["tipo"] == "dias" else None
            if t is not None and now - t <= timedelta(minutes=r["margen"]):
                return True
        return False

    def due(self, now=None):
        """Lo que toca ahora: [(rutina, "lanzar" | "tarde", cuándo tocaba)]. Cada vez se entrega UNA vez."""
        now = now or datetime.now()
        out = []
        with self.lock:
            for r in self._items:
                if not r["activa"]:
                    continue
                seen = _iso(r["vista"] or r["creada"], now)
                if seen > now:                       # el reloj se movió hacia atrás
                    r["vista"] = now.isoformat(timespec="seconds")
                    continue
                t = self._when_due(r, now)
                if t is None:
                    continue
                r["vista"] = now.isoformat(timespec="seconds")
                late = now - t > timedelta(minutes=r["margen"])
                out.append((dict(r), "tarde" if late else "lanzar", t))
            if out:
                self.save()
        return out

    def record(self, rid, ok, summary, estado=None):
        """Apunta cómo acabó. estado: "hecha", "falló", "tarde"."""
        now = datetime.now().isoformat(timespec="seconds")
        summary = str(summary or "").strip()[:2000]
        with self.lock:
            r = next((x for x in self._items if x["id"] == rid), None)
            if r is not None:
                r.update(ultima=now, ultimo_ok=bool(ok), resumen=summary)
                self.save()
            line = {"hora": now, "rutina": r["nombre"] if r else rid, "estado": estado or ("hecha" if ok else "falló"),
                    "resumen": summary}
            try:
                if self.log_path.exists() and self.log_path.stat().st_size > MAX_LOG_BYTES:
                    self.log_path.replace(self.log_path.with_name("rutinas-registro.1.jsonl"))
                with open(self.log_path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(line, ensure_ascii=False) + "\n")
            except OSError:
                LOGGER.exception("Registro de rutinas")

    def history(self, limit=50):
        try:
            lines = self.log_path.read_text(encoding="utf-8").splitlines()[-limit:]
        except OSError:
            return []
        out = []
        for ln in lines:
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if isinstance(d, dict):
                out.append(d)
        return out[::-1]


def list_text(rows, now=None):
    if not rows:
        return "No tengo rutinas. Escribe, por ejemplo: «cada lunes a las 7:30 dame el resumen de la mañana»."
    now = now or datetime.now()
    out = []
    for r in rows:
        nxt = next_due(r, now)
        state = f"próxima {DAY_NAMES[nxt.weekday()]} {nxt:%d/%m %H:%M}" if r["activa"] and nxt else "en pausa"
        last = "" if r["ultimo_ok"] is None else (" · la última fue bien" if r["ultimo_ok"] else " · la última falló")
        out.append(f"• {r['nombre']}: {when_text(r['cuando'])} · {state}{last}")
    return "Mis rutinas:\n" + "\n".join(out)
