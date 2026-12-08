"""TARS · memoria que pide permiso.

Principios:
  • TARS NUNCA guarda nada por su cuenta: propone y el usuario decide (Guardar / Editar /
    Ahora no / Nunca preguntar esto).
  • Todo se puede revisar, editar y borrar (⚙ AJUSTES → MEMORIA).
  • Lo sensible (salud, dinero, documentos, contraseñas, datos de terceros) se marca y se
    puede excluir por completo de las propuestas.
  • Las memorias viejas se reconfirman: «¿Esta preferencia sigue siendo válida?».
  • Solo las memorias relevantes para la pregunta actual (máx. 5) se envían al modelo.
Se guarda en ~/.tars/memoria.json, solo en tu equipo.
"""
from __future__ import annotations

import difflib
import json
import logging
import re
import threading
import unicodedata
import uuid
from datetime import datetime, timedelta
from pathlib import Path

LOGGER = logging.getLogger("tars.memoria")

CATEGORIES = {"preferencia": "Preferencia", "proyecto": "Proyecto", "dato": "Dato personal",
              "rutina": "Rutina", "otro": "Otro"}
STALE_DAYS = 90
MAX_RELEVANT = 5
SENSITIVE_PATTERNS = [
    r"\bsalud\b", r"\bm[eé]dic", r"\bdiagn[oó]stic", r"\benfermedad", r"\bmedicamento", r"\bterapia",
    r"\bansiedad\b", r"\bdepresi[oó]n", r"\bsueldo\b", r"\bsalario\b", r"\bdeuda", r"\bbanco\b",
    r"\btarjeta\b", r"\bcuenta bancaria", r"\bcontraseñ", r"\bpassword", r"\bpin\b", r"\bdni\b",
    r"\bpasaporte", r"\bc[eé]dula", r"\bdirecci[oó]n\b", r"\btel[eé]fono", r"\breligi[oó]n",
    r"\bpol[ií]tic", r"\bsexual", r"\b(mi|mis|su|sus) (novia|novio|esposa|esposo|pareja|madre|padre|hij[oa]s?)\b",
    # salud (más formas)
    r"\balergi", r"\bal[eé]rgic", r"\bembaraz", r"\bpsic[oó]log", r"\bpsiquiatr", r"\bmedicaci",
    r"\bpastillas?\b", r"\bhospital", r"\boperaci[oó]n (de|del)\b", r"\btdah\b", r"\bautis", r"\bdiabet",
    r"\bc[aá]ncer", r"\btrastorno", r"\bdiscapacidad", r"\bdolor cr[oó]nic", r"\bduerm[eo] mal\b",
    # dinero
    r"\bgan[oa]\b\s+\d", r"\bgan[oa] (unos|m[aá]s|menos)\b", r"\bingresos?\b", r"\bhipoteca", r"\bpr[eé]stamo", r"\bahorros?\b", r"\biban\b",
    r"\bcr[eé]dito\b", r"\bnómina", r"\bnomina\b", r"\bpaypal\b", r"\bcripto",
    # identidad, ubicación y terceros
    r"\bviv[eo] en\b", r"\b(mi|su) casa est", r"\bcalle\b", r"\bcódigo postal", r"\bcodigo postal",
    r"\bcorreo\b", r"\bemail\b", r"\be-mail\b", r"\bwhatsapp\b", r"\bsindica", r"\betnia", r"\braza\b",
    r"\bvisa\b", r"\bpermiso de residencia", r"\babogad", r"\bjuicio\b", r"\bdenuncia", r"\bgay\b",
    r"\blesbiana", r"\bbisexual", r"\btrans\b", r"\b(mi|su) (ex|jefe|jefa|hermano|hermana|amig[oa])\b",
    r"\bcre[eo] en dios\b", r"\bateo\b", r"\bcat[oó]lic", r"\bmusulm", r"\bevang[eé]lic",
]
# Lo que TARS no guarda NUNCA, aunque el usuario lo apruebe: secretos y números de documentos.
SECRET_PATTERNS = [
    re.compile(r"\b(contraseña|password|clave|pin|token|api[ _-]?key)\b\s*(es|:|=|era)?\s*\S{3,}", re.I),
    re.compile(r"\b(?:\d[ -]?){13,19}\b"),                        # tarjetas
    re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}\b"),        # IBAN
    re.compile(r"\b\d{7,8}[-\s]?[A-HJ-NP-TV-Z]\b", re.I),            # DNI/NIE
    re.compile(r"\b[XYZ]\d{7}[A-Z]\b", re.I),
    re.compile(r"\b(sk|pk|ghp|gho|xox[bap])[-_][A-Za-z0-9_\-]{10,}"),   # claves de API
]
CONTACT_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\+?\d[\d\s().-]{7,}\d")
FIRST_PERSON = re.compile(r"\b(yo|mi|mis|me|prefiero|siempre|nunca|uso|trabajo|estoy|tengo|quiero|"
                          r"suelo|odio|me gusta|me encanta|mi proyecto|llamo)\b", re.I)
PROJECT_RE = re.compile(r"\b(?:proyecto|app|repo|repositorio|juego|bot)\s+[«\"']?([A-ZÁÉÍÓÚÑ0-9][\w\-\.]{2,30})", re.U)
STOPWORDS = set("""a al algo algun alguna como con contra cual cuando de del desde donde dos el ella ellos en entre
era es esa ese eso esta este esto estos fue ha hay la las le lo los mas me mi mis muy no nos o para pero por
que se si sin sobre su sus te tu tus un una uno y ya the and for you your""".split())

EXTRACT_PROMPT = (
    "Eres el módulo de memoria de un asistente. Lee el mensaje del usuario y propone como MÁXIMO 2 "
    "datos que valga la pena recordar a largo plazo: preferencias estables, proyectos activos, "
    "configuraciones, rutinas o datos que el usuario dijo explícitamente sobre sí mismo. "
    "NO propongas: cosas que dijo el asistente, datos de un solo uso, opiniones pasajeras, "
    "información obvia o que ya esté en la lista de memorias guardadas. "
    "Escribe cada dato en una frase corta en tercera persona («Prefiere…», «Trabaja en…»). "
    "Responde SOLO con JSON válido: una lista de objetos con las claves "
    "\"texto\", \"categoria\" (preferencia|proyecto|dato|rutina|otro), \"sensible\" (true/false: "
    "salud, dinero, documentos, contraseñas, datos de terceros, ideología) y \"motivo\" (por qué "
    "sería útil, máx. 12 palabras). Si no hay nada que valga la pena, responde []."
)


def _now():
    return datetime.now().isoformat(timespec="seconds")


def normalize(text):
    t = unicodedata.normalize("NFKD", (text or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]", " ", t).split())


def tokens(text):
    return {w for w in normalize(text).split() if len(w) > 3 and w not in STOPWORDS}


def looks_sensitive(text):
    low = (text or "").lower()
    return (any(re.search(p, low) for p in SENSITIVE_PATTERNS) or bool(CONTACT_RE.search(text or ""))
            or contains_secret(text))


def contains_secret(text):
    """Contraseñas, tarjetas, IBAN, documentos o claves: no se guardan jamás."""
    return any(p.search(text or "") for p in SECRET_PATTERNS)


NEGATION = re.compile(r"\b(no|nunca|sin|ya no|jam[aá]s|odia|detesta|dej[oó] de)\b")


def _lead(text):
    """Verbo/idea con que empieza la memoria («prefiere», «trabaja», «usa»…)."""
    words = [w for w in normalize(text).split() if w not in ("no", "ya", "nunca")]
    return words[0] if words else ""


class MemoryStore:
    SCHEMA = 1

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.data = {"version": self.SCHEMA, "items": [], "never": [], "mentions": {}}
        self.load()

    # ----- persistencia -----
    def load(self):
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            LOGGER.exception("memoria.json dañado; se conserva una copia")
            try:
                self.path.replace(self.path.with_suffix(".dañado.json"))
            except OSError:
                pass
            return
        if isinstance(raw, dict):
            items = [i for i in raw.get("items", []) if isinstance(i, dict) and isinstance(i.get("text"), str)]
            for i in items:
                i.setdefault("id", uuid.uuid4().hex[:8])
                i.setdefault("category", "otro")
                i.setdefault("sensitive", looks_sensitive(i["text"]))
                i.setdefault("created", _now())
                i.setdefault("confirmed", i["created"])
                i.setdefault("last_used", None)
                i.setdefault("uses", 0)
            self.data["items"] = items
            self.data["never"] = [n for n in raw.get("never", []) if isinstance(n, str)]
            self.data["mentions"] = raw.get("mentions", {}) if isinstance(raw.get("mentions"), dict) else {}

    def save(self):
        with self.lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
                tmp.replace(self.path)
            except OSError:
                LOGGER.exception("No se pudo guardar la memoria")

    # ----- operaciones -----
    def items(self):
        with self.lock:
            return [dict(i) for i in self.data["items"]]

    def get(self, mid):
        with self.lock:
            return next((i for i in self.data["items"] if i["id"] == mid), None)

    def add(self, text, category="otro", sensitive=None, replace_id=None, force_new=False):
        text = " ".join((text or "").split())[:240]
        if not text:
            raise ValueError("La memoria está vacía.")
        if contains_secret(text):
            raise ValueError("No guardo contraseñas, claves, números de tarjeta, IBAN ni de documentos.")
        if replace_id and self.get(replace_id):
            item = self.update(replace_id, text, category)
            if sensitive:
                item["sensitive"] = True
                self.save()
            return item
        with self.lock:
            dup = None if force_new else self.find_similar(text)
            if dup:
                dup["text"], dup["confirmed"] = text, _now()
                self.save()
                return dup
            item = {"id": uuid.uuid4().hex[:8], "text": text,
                    "category": category if category in CATEGORIES else "otro",
                    "sensitive": looks_sensitive(text) if sensitive is None else bool(sensitive),
                    "created": _now(), "confirmed": _now(), "last_used": None, "uses": 0}
            self.data["items"].append(item)
        self.save()
        return item

    def update(self, mid, text=None, category=None):
        with self.lock:
            item = self.get(mid)
            if not item:
                return None
            if text is not None and text.strip():
                if contains_secret(text):
                    raise ValueError("No guardo contraseñas, claves, números de tarjeta, IBAN ni de documentos.")
                item["text"] = " ".join(text.split())[:240]
                item["sensitive"] = item["sensitive"] or looks_sensitive(item["text"])
            if category in CATEGORIES:
                item["category"] = category
            item["confirmed"] = _now()
        self.save()
        return item

    def confirm(self, mid):
        return self.update(mid)

    def delete(self, mid):
        """Borrado efectivo: el dato sale del archivo (escritura atómica) y también se
        olvidan las menciones de proyecto que contenía, para que no se vuelva a proponer."""
        with self.lock:
            item = self.get(mid)
            self.data["items"] = [i for i in self.data["items"] if i["id"] != mid]
            if item:
                words = set(normalize(item["text"]).split())
                for key in [k for k in self.data["mentions"] if set(k.split()) <= words]:
                    del self.data["mentions"][key]
        self.save()
        return item is not None

    def clear(self, everything=False):
        """Borra todas las memorias. everything=True también la lista «nunca preguntar» y las
        copias de archivos dañados, que podrían contener datos antiguos."""
        with self.lock:
            self.data["items"] = []
            self.data["mentions"] = {}
            if everything:
                self.data["never"] = []
        self.save()
        if everything:
            for extra in (self.path.with_suffix(".dañado.json"), self.path.with_suffix(".tmp")):
                try:
                    extra.unlink()
                except OSError:
                    pass

    def never_ask(self, text):
        with self.lock:
            n = normalize(text)
            if n and n not in self.data["never"]:
                self.data["never"].append(n)
        self.save()

    def is_never(self, text):
        n = normalize(text)
        return any(difflib.SequenceMatcher(None, n, x).ratio() >= 0.8 for x in self.data["never"])

    def find_similar(self, text, threshold=0.82):
        """El MISMO dato dicho de otra forma (no cambia su contenido). Si se parece pero cambia
        algo («modo oscuro» → «modo claro», «usa» → «no usa»), es una contradicción: find_conflict."""
        n = normalize(text)
        t = tokens(text)
        neg = bool(NEGATION.search(n))
        for i in self.data["items"]:
            ni = normalize(i["text"])
            if n == ni:
                return i
            ti = tokens(i["text"])
            if (difflib.SequenceMatcher(None, n, ni).ratio() >= threshold
                    and (t <= ti or ti <= t) and neg == bool(NEGATION.search(ni))):
                return i
        return None

    def find_conflict(self, text):
        """Memoria guardada sobre lo mismo pero con otro valor («usa Linux» → «usa Windows») o el
        sentido contrario («usa» → «no usa»). Los proyectos no chocan: se puede tener varios."""
        if self.find_similar(text):
            return None
        n, lead = normalize(text), _lead(text)
        t = tokens(text) - {lead}
        neg = bool(NEGATION.search(n))
        best, best_score = None, 0.0
        for i in self.data["items"]:
            ni = normalize(i["text"])
            if "proyecto" in n.split() and "proyecto" in ni.split():
                continue
            li = _lead(i["text"])
            ti = tokens(i["text"]) - {li}
            shared = t & ti
            if not shared:
                continue
            flipped = neg != bool(NEGATION.search(ni))
            changed = len(t - ti) <= 2 and len(ti - t) <= 2
            if lead == li and (flipped or (changed and (t - ti or ti - t))):
                score = len(shared) / len(t | ti)
                if score > best_score:
                    best, best_score = i, score
        return dict(best) if best else None

    # ----- uso en el prompt -----
    def relevant(self, query, k=MAX_RELEVANT, include_sensitive=True):
        q = tokens(query)
        scored = []
        with self.lock:
            for i in self.data["items"]:
                if i.get("sensitive") and not include_sensitive:
                    continue
                overlap = len(q & tokens(i["text"]))
                score = overlap * 2 + (1 if i["category"] == "preferencia" else 0)
                if overlap or (i["category"] == "preferencia" and len(self.data["items"]) <= 8):
                    scored.append((score, i))
            scored.sort(key=lambda s: s[0], reverse=True)
            chosen = [i for _, i in scored[:k]]
            for i in chosen:
                i["last_used"] = _now()
                i["uses"] = i.get("uses", 0) + 1
        if chosen:
            self.save()
        return [i["text"] for i in chosen]

    def stale(self, days=STALE_DAYS, now=None):
        now = now or datetime.now()
        out = []
        with self.lock:
            for i in self.data["items"]:
                try:
                    when = datetime.fromisoformat(i.get("confirmed") or i["created"])
                except ValueError:
                    continue
                if now - when > timedelta(days=days):
                    out.append(dict(i))
        return out

    # ----- menciones repetidas de proyectos -----
    def note_mentions(self, text, threshold=3):
        """Cuenta proyectos mencionados; al llegar a `threshold` devuelve el nombre (una vez)."""
        found = None
        with self.lock:
            for name in {m.group(1) for m in PROJECT_RE.finditer(text or "")}:
                key = normalize(name)
                if not key:
                    continue
                count = self.data["mentions"].get(key, 0) + 1
                self.data["mentions"][key] = count
                already = self.find_similar(f"Trabaja en el proyecto {name}", 0.7)
                if count == threshold and not already and not self.is_never(f"proyecto {name}"):
                    found = name
        self.save()
        return found


def worth_checking(user_text):
    """Filtro local barato: solo se consulta al modelo si el mensaje parece contener algo sobre
    el usuario (primera persona) y no es trivial. Ahorra tokens."""
    words = (user_text or "").split()
    return len(words) >= 6 and bool(FIRST_PERSON.search(user_text))


def parse_candidates(raw):
    """Extrae la lista JSON de la respuesta del modelo, tolerando texto alrededor."""
    m = re.search(r"\[.*\]", raw or "", re.S)
    if not m:
        return []
    try:
        data = json.loads(m.group(0))
    except ValueError:
        return []
    out = []
    for c in data if isinstance(data, list) else []:
        if not isinstance(c, dict):
            continue
        text = " ".join(str(c.get("texto") or "").split())
        if not 8 <= len(text) <= 200:
            continue
        cat = str(c.get("categoria") or "otro").lower()
        out.append({"text": text, "category": cat if cat in CATEGORIES else "otro",
                    "sensitive": bool(c.get("sensible")) or looks_sensitive(text),
                    "reason": " ".join(str(c.get("motivo") or "").split())[:100]})
    return out


def extract_candidates(complete_fn, user_text, reply_text, store, allow_sensitive=True, limit=2):
    """Pide al modelo propuestas de memoria y las filtra (duplicados, 'nunca', sensibles)."""
    saved = "\n".join(f"- {i['text']}" for i in store.items()[-30:]) or "(ninguna)"
    messages = [{"role": "system", "content": EXTRACT_PROMPT},
                {"role": "user", "content": f"Mensaje del usuario:\n{user_text[:1500]}\n\n"
                                            f"Respuesta del asistente (solo contexto):\n{reply_text[:600]}\n\n"
                                            f"Memorias ya guardadas:\n{saved}"}]
    out = []
    for c in parse_candidates(complete_fn(messages)):
        if store.find_similar(c["text"]) or store.is_never(c["text"]) or contains_secret(c["text"]):
            continue
        conflict = store.find_conflict(c["text"])
        if conflict:
            c["replaces"] = {"id": conflict["id"], "text": conflict["text"]}
        if c["sensitive"] and not allow_sensitive:
            continue
        out.append(c)
        if len(out) >= limit:
            break
    return out
