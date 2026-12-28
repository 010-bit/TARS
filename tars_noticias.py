"""TARS · noticias del día por RSS (gratis, sin claves) y saludo al iniciar.

Fuentes configurables en ⚙ AJUSTES → ASISTENTE:
  • temas (palabras clave): se buscan en Google Noticias para tu región,
  • titulares generales de tu región,
  • cualquier feed RSS/Atom que quieras (prensa, blogs, videojuegos, ciencia…).
Los titulares se guardan 30 minutos en ~/.tars/noticias.json para no descargarlos a cada rato.
"""
from __future__ import annotations

import difflib
import email.utils
import html
import json
import logging
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

LOGGER = logging.getLogger("tars.noticias")

REGIONS = {      # clave: (nombre, hl, gl, ceid)
    "LATAM": ("Latinoamérica", "es-419", "US", "US:es-419"),
    "ES": ("España", "es", "ES", "ES:es"),
    "MX": ("México", "es-419", "MX", "MX:es-419"),
    "AR": ("Argentina", "es-419", "AR", "AR:es-419"),
    "CO": ("Colombia", "es-419", "CO", "CO:es-419"),
    "CL": ("Chile", "es-419", "CL", "CL:es-419"),
    "PE": ("Perú", "es-419", "PE", "PE:es-419"),
    "VE": ("Venezuela", "es-419", "VE", "VE:es-419"),
    "US": ("Estados Unidos (inglés)", "en-US", "US", "US:en"),
}
SUGGESTED_FEEDS = [       # se ofrecen en ajustes; el usuario elige
    ("BBC Mundo", "https://feeds.bbci.co.uk/mundo/rss.xml"),
    ("Xataka (tecnología)", "https://feeds.weblogssl.com/xataka2"),
    ("Genbeta (software)", "https://feeds.weblogssl.com/genbeta"),
    ("Vida Extra (videojuegos)", "https://feeds.weblogssl.com/vidaextra"),
]
DEFAULTS = {
    "enabled": True,
    "region": "LATAM",
    "general": True,               # titulares generales de la región
    "topics": ["tecnología", "videojuegos", "inteligencia artificial"],
    "feeds": [],                   # URLs RSS/Atom propias
    "count": 6,                    # titulares por resumen
    "exclude": [],                 # palabras que no quieres ver (p. ej. «fútbol»)
}
GREET_DEFAULTS = {"enabled": True, "news": True, "calendar": True, "once_per_day": False}
MAX_BYTES = 2 * 2**20
CACHE_MIN = 30


def cfg_of(settings):
    n = settings.get("news") if isinstance(settings.get("news"), dict) else {}
    out = dict(DEFAULTS)
    out.update({k: v for k, v in n.items() if k in DEFAULTS})
    if out["region"] not in REGIONS:
        out["region"] = "LATAM"
    return out


def google_news_url(region, query=None):
    _name, hl, gl, ceid = REGIONS.get(region, REGIONS["LATAM"])
    base = "https://news.google.com/rss"
    q = {"hl": hl, "gl": gl, "ceid": ceid}
    if query:
        q["q"] = f"{query} when:1d"
        return f"{base}/search?{urllib.parse.urlencode(q)}"
    return f"{base}?{urllib.parse.urlencode(q)}"


def _text(el, *names):
    for n in names:
        found = el.find(n)
        if found is not None and (found.text or "").strip():
            return found.text.strip()
    return ""


def _date(s):
    if not s:
        return 0.0
    try:
        return email.utils.parsedate_to_datetime(s).timestamp()
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def parse_feed(data, topic=None):
    """RSS 2.0 o Atom → [{title, source, link, ts, topic}]. Tolera feeds raros."""
    if len(data) > MAX_BYTES or b"<!ENTITY" in data[:4096]:
        return []
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return []
    atom = "{http://www.w3.org/2005/Atom}"
    items = root.findall(".//item") or root.findall(f".//{atom}entry")
    chan_title = _text(root, "channel/title", f"{atom}title")
    out = []
    for it in items[:40]:
        title = html.unescape(_text(it, "title", f"{atom}title"))
        link = _text(it, "link")
        if not link:
            le = it.find(f"{atom}link")
            link = le.get("href", "") if le is not None else ""
        source = _text(it, "source") or chan_title
        # Google Noticias pone «Titular - Medio»
        m = re.match(r"^(.*)\s+-\s+([^-]{2,40})$", title)
        if m and "news.google" in link:
            title, source = m.group(1), m.group(2)
        ts = _date(_text(it, "pubDate", f"{atom}updated", f"{atom}published"))
        if title:
            out.append({"title": " ".join(title.split()), "source": source.strip(), "link": link.strip(),
                        "ts": ts, "topic": topic})
    return out


def _fetch(url, timeout=6):
    if not url.lower().startswith(("http://", "https://")):
        return b""
    import tars_salidas
    tars_salidas.note("noticias")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (TARS OS lector RSS)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(MAX_BYTES + 1)


def sources(cfg, topic=None):
    """Lista de (url, tema) a consultar."""
    if topic:
        return [(google_news_url(cfg["region"], topic), topic)]
    out = []
    if cfg["general"]:
        out.append((google_news_url(cfg["region"]), None))
    for t in cfg["topics"][:8]:
        if str(t).strip():
            out.append((google_news_url(cfg["region"], str(t).strip()), str(t).strip()))
    for u in cfg["feeds"][:12]:
        if str(u).strip():
            out.append((str(u).strip(), None))
    return out


def dedupe(items):
    seen, out = [], []
    for it in sorted(items, key=lambda x: x["ts"], reverse=True):
        key = re.sub(r"\W+", " ", it["title"].lower())
        if any(difflib.SequenceMatcher(None, key, k).ratio() > 0.72 for k in seen):
            continue
        seen.append(key)
        out.append(it)
    return out


def get_news(settings, topic=None, cache_path=None, fetch=_fetch, now=None):
    """Titulares mezclados de todas las fuentes, sin repetidos ni palabras excluidas."""
    cfg = cfg_of(settings)
    now = now or time.time()
    key = json.dumps([cfg["region"], cfg["general"], cfg["topics"], cfg["feeds"], topic], ensure_ascii=False)
    if cache_path:
        try:
            c = json.loads(cache_path.read_text(encoding="utf-8"))
            if c.get("key") == key and now - c.get("at", 0) < CACHE_MIN * 60:
                return c["items"]
        except (OSError, ValueError, KeyError):
            pass
    srcs = sources(cfg, topic)
    items = []

    def one(src):
        url, tp = src
        try:
            return parse_feed(fetch(url), tp)
        except Exception as exc:
            LOGGER.info("Fuente de noticias sin respuesta (%s): %s", type(exc).__name__, url[:60])
            return []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for res in ex.map(one, srcs):
            items.extend(res)
    excl = [e.lower() for e in cfg["exclude"] if str(e).strip()]
    items = [i for i in items if not any(e in i["title"].lower() for e in excl)]
    day = now - 36 * 3600
    fresh = [i for i in items if not i["ts"] or i["ts"] >= day]
    items = dedupe(fresh or items)
    # repartir: que no salgan 6 titulares del mismo tema
    by_topic, mixed = {}, []
    for it in items:
        by_topic.setdefault(it["topic"], []).append(it)
    while any(by_topic.values()) and len(mixed) < 40:
        for k in list(by_topic):
            if by_topic[k]:
                mixed.append(by_topic[k].pop(0))
    if cache_path:
        try:
            cache_path.write_text(json.dumps({"key": key, "at": now, "items": mixed}, ensure_ascii=False),
                                  encoding="utf-8")
        except OSError:
            pass
    return mixed


def headlines_text(items, count):
    return "\n".join(f"- {i['title']} ({i['source']})" + (f" [tema: {i['topic']}]" if i.get("topic") else "")
                     for i in items[:count])


NEWS_PROMPT = ("Resume estos titulares de hoy para el usuario en tu estilo (TARS): de {n} a {m} frases cortas, "
               "agrupando lo relacionado, sin inventar nada que no esté en los titulares, sin enlaces ni "
               "listas largas. Si algo es especialmente relevante para sus intereses ({temas}), dilo primero.\n\n{lista}")
GREET_PROMPT = ("Acabas de arrancar. Saluda al usuario en personaje (TARS), en 2 o 3 frases como mucho: ten en "
                "cuenta la hora ({hora}) y lo que sabes de él. {extra}No preguntes «¿en qué puedo ayudarte?».")


def time_greeting(now=None):
    h = (now or datetime.now()).hour
    return "Buenos días" if 5 <= h < 13 else "Buenas tardes" if 13 <= h < 20 else "Buenas noches"


def local_greeting(name=None, now=None):
    now = now or datetime.now()
    base = time_greeting(now)
    who = f", {name}" if name else ""
    tail = {0: "Lunes. Mantengamos las expectativas bajo control.", 4: "Viernes. Casi lo logramos.",
            5: "Sábado. Nada de reuniones, en teoría.", 6: "Domingo. Sistemas en modo descanso."}.get(
        now.weekday(), "Todos los sistemas operativos.")
    return f"{base}{who}. {tail}"


def utc_iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat() if ts else ""
