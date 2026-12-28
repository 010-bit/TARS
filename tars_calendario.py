"""TARS · tu calendario, solo para leerlo.

Se conecta con el enlace privado en formato iCal que dan Google, Outlook, iCloud y casi todos (acaba en .ics).
No hace falta iniciar sesión y no permite cambiar nada. Quien tenga ese enlace puede ver tu calendario, así que
se guarda como una clave: protegido por Windows, nunca en config.json ni en los registros.

Al modelo solo le llegan título, hora y lugar. La descripción y los invitados no: ahí suelen ir contraseñas de
reuniones y correos de otras personas. Lo leído se guarda unos minutos en memoria, nunca en disco.
"""
from __future__ import annotations

import http.client
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import tars_lectura as lectura
import tars_salidas as salidas
from tars_memoria import normalize

LOGGER = logging.getLogger("tars.calendario")
MAX_LINKS = 4
MAX_LINKS_CHARS = 1100            # el Administrador de credenciales de Windows no admite más de 2.560 bytes
MAX_BYTES = 15 * 2**20
MAX_EVENTS = 40
MAX_DAYS = 31
TIMEOUT = 15
CACHE_S = 600
STALE_S = 12 * 3600               # sin conexión, una copia de hace unas horas vale más que nada (y se dice)
DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre")
HOW_TO = ("En Google Calendar, desde el ordenador: Configuración → tu calendario → Integrar el calendario → "
          "«Dirección secreta en formato iCal».")
_LINK = re.compile(r"(?:https?|webcals?)://[^\s<>\"']+", re.I)
_cache = {}                       # enlace → (instante, texto)
_lock = threading.Lock()


class CalendarError(Exception):
    """Problema explicado para el usuario. Nunca lleva el enlace dentro."""


# ---------------------------------------------------------------- enlaces
def links_of(value):
    return _LINK.findall(str(value or ""))


def private_link(text):
    """¿El texto lleva un enlace de calendario? (para no mandárselo al modelo si lo pegas en el chat)."""
    return any(re.search(r"^webcal|\.ics\b|/ical/|/private-", u, re.I) for u in links_of(text))


def hide_links(text):
    return _LINK.sub("(enlace privado)", str(text or ""))


def clean_links(value):
    """Lo que pegaste → enlaces listos para usar. Lanza CalendarError si no sirven."""
    found = list(dict.fromkeys(links_of(value)))
    if not found:
        raise CalendarError("Ahí no hay ningún enlace. " + HOW_TO)
    if len(found) > MAX_LINKS:
        raise CalendarError(f"Como mucho {MAX_LINKS} calendarios a la vez.")
    out = []
    for u in found:
        u = re.sub(r"^webcals?://", "https://", u, flags=re.I)
        p = urllib.parse.urlsplit(u)
        if p.scheme.lower() != "https":
            raise CalendarError("El enlace tiene que empezar por https:// (o webcal://): si no, viajaría sin cifrar.")
        if (p.hostname or "").endswith("google.com") and "/ical/" not in p.path:
            raise CalendarError("Ese es el enlace para abrir el calendario en el navegador, no el que necesito. " + HOW_TO)
        out.append(u)
    if len(" ".join(out)) > MAX_LINKS_CHARS:
        raise CalendarError("Son demasiados enlaces o demasiado largos para guardarlos protegidos.")
    return out


# ---------------------------------------------------------------- descargar
class _OnlyHttps(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise urllib.error.URLError("redirección sin cifrar")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download(url):
    """Texto .ics. Mismas barreras que al leer una web: direcciones públicas y certificado válido."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), lectura._HTTPHandler, lectura._HTTPSHandler,
                                         _OnlyHttps)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; lector-de-calendario)",
                                               "Accept": "text/calendar,*/*;q=0.5"})
    salidas.note("calendario")
    try:
        with opener.open(req, timeout=TIMEOUT) as resp:
            data = resp.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 404, 410):
            raise CalendarError("el enlace ya no vale. Copia otra vez la dirección secreta.") from None
        raise CalendarError(f"el servidor del calendario respondió con el error {exc.code}.") from None
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as exc:
        LOGGER.info("Calendario sin respuesta: %s", type(exc).__name__)
        if isinstance(getattr(exc, "reason", exc), lectura.NotPublic):
            raise CalendarError("esa dirección es de tu red local o de tu PC.") from None
        raise CalendarError("no pude conectar con el servidor del calendario.") from None
    if len(data) > MAX_BYTES:
        raise CalendarError("el calendario es demasiado grande.")
    text = data.decode("utf-8-sig", errors="replace")
    if "BEGIN:VCALENDAR" not in text[:2000].upper():
        raise CalendarError("ese enlace no devuelve un calendario. " + HOW_TO)
    return text


def _get(url, fresh=False):
    """(texto, hora de la copia si es vieja)."""
    with _lock:
        at, text = _cache.get(url, (0.0, None))
    age = time.time() - at
    if text is not None and age < CACHE_S and not fresh:
        return text, None
    try:
        new = _download(url)
    except CalendarError:
        if text is not None and age < STALE_S and not fresh:
            return text, datetime.fromtimestamp(at)
        raise
    with _lock:
        _cache[url] = (time.time(), new)
    return new, None


def forget():
    with _lock:
        _cache.clear()


# ---------------------------------------------------------------- entender el formato iCal
def _lines(text):
    return re.sub(r"\r?\n[ \t]", "", text).splitlines()


def _prop(line):
    """«DTSTART;TZID=Europe/Madrid:2026…» → (nombre, parámetros, valor). Los dos puntos pueden ir entre comillas."""
    m = re.match(r"([A-Za-z0-9-]+)((?:;[^\s=;:]+=(?:\"[^\"]*\"|[^\";:,]*)(?:,(?:\"[^\"]*\"|[^\";:,]*))*)*):(.*)$", line, re.S)
    if not m:
        return None
    params = {k.upper(): v.strip('"') for k, v in re.findall(r";([^=;:]+)=(\"[^\"]*\"|[^;]*)", m.group(2))}
    return m.group(1).upper(), params, m.group(3)


def _text(v):
    v = re.sub(r"\\([nN,;\\])", lambda m: " " if m.group(1) in "nN" else m.group(1), v)
    return " ".join("".join(ch if ch.isprintable() else " " for ch in v).split())


def _duration(v):
    m = re.fullmatch(r"([+-]?)P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", v.strip())
    if not m:
        return timedelta(0)
    w, d, h, mi, s = (int(x or 0) for x in m.groups()[1:])
    return timedelta(0) if m.group(1) == "-" else timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)


class _Zones:
    """TZID → zona horaria. Outlook usa los nombres de Windows («Romance Standard Time»)."""

    def __init__(self):
        self.seen = {}

    def get(self, name):
        if name not in self.seen:
            self.seen[name] = self._find(name.strip().lstrip("/"))
        return self.seen[name]

    @staticmethod
    def _find(name):
        for turn in range(2):
            try:
                return ZoneInfo(name)
            except Exception:                     # no existe, o es un nombre imposible
                if turn:
                    break
            try:
                from PyQt6.QtCore import QTimeZone
                name = bytes(QTimeZone.windowsIdToDefaultIanaId(name.encode())).decode() or "?"
            except Exception:
                break
        LOGGER.info("Zona horaria desconocida en el calendario; se toma como hora local")
        return None


def _when(params, value, zones):
    """(fecha u hora tal cual está escrita, su zona). Zona None: hora local."""
    value = value.strip()
    if params.get("VALUE", "").upper() == "DATE" or re.fullmatch(r"\d{8}", value):
        return datetime.strptime(value[:8], "%Y%m%d").date(), None
    t = datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        return t, timezone.utc
    return t, zones.get(params["TZID"]) if params.get("TZID") else None


def _local(t, tz):
    """A la hora de este PC, sin zona."""
    if tz is None:
        return t
    return t.replace(tzinfo=tz).astimezone().replace(tzinfo=None)


def _parse(text):
    """Eventos sin desplegar las repeticiones, y el nombre del calendario."""
    zones, events, cur, depth, name = _Zones(), [], None, 0, ""
    for line in _lines(text):
        up = line.strip().upper()
        if up == "BEGIN:VEVENT":
            cur, depth = {"exdate": [], "rdate": [], "declined": set()}, 0
            continue
        if cur is None:
            if up.startswith("X-WR-CALNAME"):
                p = _prop(line)
                name = _text(p[2])[:60] if p else ""
            continue
        if up.startswith("BEGIN:"):               # avisos dentro del evento (VALARM): traen sus propias fechas
            depth += 1
            continue
        if up.startswith("END:"):
            if depth:
                depth -= 1
            elif up == "END:VEVENT":
                if "start" in cur:
                    events.append(cur)
                cur = None
            continue
        p = _prop(line) if not depth else None
        if p is None:
            continue
        key, params, value = p
        try:
            if key == "DTSTART":
                cur["start"] = _when(params, value, zones)
            elif key == "DTEND":
                cur["end"] = _when(params, value, zones)
            elif key == "DURATION":
                cur["duration"] = _duration(value)
            elif key == "RECURRENCE-ID":
                cur["rid"] = _when(params, value, zones)
            elif key in ("EXDATE", "RDATE"):
                cur[key.lower()] += [_when(params, v.split("/")[0], zones) for v in value.split(",") if v.strip()]
            elif key == "RRULE":
                cur["rrule"] = value.strip()
            elif key in ("SUMMARY", "LOCATION", "UID", "STATUS"):
                cur[key.lower()] = value
            elif key == "ATTENDEE" and params.get("PARTSTAT", "").upper() == "DECLINED":
                cur["declined"].add(value.lower().removeprefix("mailto:").strip())
        except (ValueError, OverflowError):
            LOGGER.info("Fecha ilegible en un evento del calendario (%s)", key)
    return events, name


_WD = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
_RULE_KEYS = {"FREQ", "INTERVAL", "COUNT", "UNTIL", "BYDAY", "BYMONTH", "BYMONTHDAY", "BYSETPOS", "WKST"}


def _month_days(year, month):
    return ((date(year + month // 12, month % 12 + 1, 1) if (year, month) != (9999, 12) else date.max) -
            date(year, month, 1)).days


def _rule(text):
    """RRULE → dict, o None si pide algo que no se usa en calendarios de personas (o no tiene sentido)."""
    raw = dict(x.split("=", 1) for x in text.upper().split(";") if "=" in x)
    if set(raw) - _RULE_KEYS or raw.get("FREQ") not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY"):
        return None
    nums = {k: [int(x) for x in raw[k].split(",")] for k in ("BYMONTH", "BYMONTHDAY", "BYSETPOS") if raw.get(k)}
    days = []
    for x in filter(None, raw.get("BYDAY", "").split(",")):
        m = re.fullmatch(r"([+-]?\d{1,2})?(MO|TU|WE|TH|FR|SA|SU)", x)
        if not m:
            return None
        days.append((int(m.group(1) or 0), _WD.index(m.group(2))))
    every = int(raw.get("INTERVAL", 1))
    if every < 1:
        return None
    return {"freq": raw["FREQ"], "every": every, "count": int(raw["COUNT"]) if raw.get("COUNT") else None,
            "days": days, "months": nums.get("BYMONTH", []), "mdays": nums.get("BYMONTHDAY", []),
            "pos": nums.get("BYSETPOS", []), "week": _WD.index(raw.get("WKST", "MO")), "until": raw.get("UNTIL")}


def _span_days(first, n, r, base):
    """Días de un tramo (un mes o un año) que cumplen la regla. «2MO» cuenta dentro del tramo."""
    out = []
    by_nth = {}
    for i in range(n):
        d = first + timedelta(days=i)
        by_nth.setdefault(d.weekday(), []).append(d)
    nth = {by_nth[w][k - 1 if k > 0 else k] for k, w in r["days"] if k and abs(k) <= len(by_nth.get(w, ()))}
    plain = {w for k, w in r["days"] if not k}
    for i in range(n):
        d = first + timedelta(days=i)
        if r["months"] and d.month not in r["months"]:
            continue
        if r["mdays"] and d.day not in r["mdays"] and d.day - _month_days(d.year, d.month) - 1 not in r["mdays"]:
            continue
        if r["days"] and d.weekday() not in plain and d not in nth:
            continue
        if not r["days"] and not r["mdays"] and (d.day != base.day or (
                r["freq"] == "YEARLY" and not r["months"] and d.month != base.month)):
            continue
        out.append(d)
    return out


def _repeat(r, base, lo, hi):
    """Repeticiones entre lo y hi. Avanza tramo a tramo y para en `hi`: ninguna regla puede dejarlo buscando
    sin fin (las invitaciones de desconocidos también entran en tu calendario)."""
    first, last, freq = base.date(), hi.date(), r["freq"]
    k = 0
    if not r["count"]:                            # sin contar repeticiones se puede empezar cerca
        gap = (lo.date() - first).days - 1
        size = {"DAILY": 1, "WEEKLY": 7, "MONTHLY": 31, "YEARLY": 366}[freq] * r["every"]
        k = max(0, gap // size - 1)
    out, done = [], 0
    week = first - timedelta(days=(first.weekday() - r["week"]) % 7)
    while True:
        step = k * r["every"]
        k += 1
        if freq == "DAILY":
            d = first + timedelta(days=step)
            start = d
            ok = (not r["months"] or d.month in r["months"]) and (not r["days"] or d.weekday() in {w for _, w in r["days"]}) and \
                (not r["mdays"] or d.day in r["mdays"] or d.day - _month_days(d.year, d.month) - 1 in r["mdays"])
            days = [d] if ok else []
        elif freq == "WEEKLY":
            start = week + timedelta(days=7 * step)
            want = {w for _, w in r["days"]} or {first.weekday()}
            days = [d for d in (start + timedelta(days=i) for i in range(7)) if d.weekday() in want and
                    (not r["months"] or d.month in r["months"])]
        elif freq == "MONTHLY":
            y, m = divmod(first.year * 12 + first.month - 1 + step, 12)
            start = date(y, m + 1, 1)
            days = _span_days(start, _month_days(y, m + 1), r, first) if start <= last else []
        else:
            y = first.year + step
            start = date(y, 1, 1)
            days = []
            if start <= last and r["months"] and any(n for n, _ in r["days"]):
                for m in sorted(set(r["months"])):               # «el 4.º jueves de noviembre»: dentro del mes
                    days += _span_days(date(y, m, 1), _month_days(y, m), r, first)
            elif start <= last:
                days = _span_days(start, 366 if _month_days(y, 2) == 29 else 365, r, first)
        if start > last:
            return out
        if r["pos"]:
            days = sorted({days[p - 1 if p > 0 else p] for p in r["pos"] if p and abs(p) <= len(days)})
        for d in days:
            t = datetime.combine(d, base.time())
            if t < base:
                continue
            done += 1
            if t > hi or (r["count"] and done > r["count"]):
                return out
            if t >= lo:
                out.append(t)


def _starts(ev, lo, hi):
    """Comienzos (como están escritos) que caen entre lo y hi, en hora local con un día de margen."""
    first, tz = ev["start"]
    base = first if isinstance(first, datetime) else datetime(first.year, first.month, first.day)
    lo, hi = lo - timedelta(days=1), hi + timedelta(days=1)
    out = [base] if lo <= base <= hi else []
    r = _rule(ev["rrule"]) if ev.get("rrule") else None
    if r:
        end = hi
        if r["until"]:                            # la regla va en la hora del evento: el fin, también
            u, uz = _when({}, r["until"], None)
            if not isinstance(u, datetime):
                u = datetime(u.year, u.month, u.day, 23, 59, 59)
            elif uz is not None:
                u = u.replace(tzinfo=uz).astimezone(tz).replace(tzinfo=None)
            end = min(end, u)
        if end >= base:
            out += _repeat(r, base, lo, end)
    for t, z in ev["rdate"]:
        t = t if isinstance(t, datetime) else datetime(t.year, t.month, t.day)
        out.append(t if z is tz or z is None or tz is None else t.replace(tzinfo=z).astimezone(tz).replace(tzinfo=None))
    return sorted(set(out))


def events_of(text, start, end):
    """Eventos entre dos momentos (hora local), con las repeticiones desplegadas y sin cancelados ni rechazados."""
    rows, name = _parse(text)

    def instant(t, tz):
        return _local(t, tz) if isinstance(t, datetime) else datetime(t.year, t.month, t.day)
    moved = {(e.get("uid"), instant(*e["rid"])) for e in rows if "rid" in e}
    out = []
    for e in rows:
        if e.get("status", "").strip().upper() == "CANCELLED" or name.lower() in e["declined"]:
            continue
        first, tz = e["start"]
        all_day = not isinstance(first, datetime)
        if "end" in e:
            length = instant(*e["end"]) - instant(first, tz)
        else:
            length = e.get("duration", timedelta(days=1) if all_day else timedelta(0))
        length = max(length, timedelta(0))
        try:
            starts = _starts(e, start - length, end)
        except Exception as exc:                  # una repetición rara no deja fuera el resto del calendario
            LOGGER.info("Repetición que no entiendo: %s", type(exc).__name__)
            starts = [first if not all_day else datetime(first.year, first.month, first.day)]
        skip = {instant(*x) for x in e["exdate"]}
        for t in starts:
            a = t if all_day else _local(t, tz)
            if a in skip or (all_day and a.date() in {s.date() for s in skip}) or \
                    ("rid" not in e and (e.get("uid"), a) in moved):
                continue
            b = a + length
            if a < end and (b > start or (b == a and a >= start)):
                out.append({"inicio": a, "fin": b, "todo_el_dia": all_day, "calendario": name,
                            "titulo": _text(e.get("summary", ""))[:120] or "(sin título)",
                            "lugar": _place(e.get("location", ""))})
    return out


def _place(value):
    """El lugar, sin direcciones web: el enlace de una videollamada suele llevar la contraseña."""
    def site(m):
        return f"videollamada en {urllib.parse.urlsplit(m.group(0)).hostname or 'internet'}"
    return re.sub(r"https?://\S+", site, _text(value))[:100]


# ---------------------------------------------------------------- lo que usa el resto de TARS
def connected(settings):
    return bool(str(settings.get("cal_url") or "").strip())


def parse_day(value, today=None):
    """«hoy», «mañana», «viernes», «2026-12-31» → fecha. None si no se entiende."""
    today = today or date.today()
    if value in (None, ""):
        return today
    text = normalize(value)
    known = {"hoy": 0, "today": 0, "manana": 1, "tomorrow": 1, "pasado manana": 2, "ayer": -1}
    if text in known:
        return today + timedelta(days=known[text])
    for i, d in enumerate(DAYS):
        if text.removeprefix("el ").split(" ")[0] == normalize(d):
            return today + timedelta(days=(i - today.weekday()) % 7)
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def get_events(settings, day, days=1, fresh=False):
    """(eventos ordenados, avisos). Lanza CalendarError si no se pudo leer ninguno."""
    links = links_of(settings.get("cal_url"))
    if not links:
        raise CalendarError("No hay ningún calendario conectado (⚙ AJUSTES → ASISTENTE → CALENDARIO).")
    start = datetime(day.year, day.month, day.day)
    end = start + timedelta(days=max(1, min(MAX_DAYS, days)))

    def one(url):
        try:
            text, old = _get(url, fresh)
            return events_of(text, start, end), f"sin conexión: es la copia de las {old:%H:%M}" if old else None, None
        except CalendarError as exc:
            return [], None, str(exc)
    with ThreadPoolExecutor(max_workers=len(links)) as ex:
        res = list(ex.map(one, links))
    errors = [e for _r, _n, e in res if e]
    if len(errors) == len(links):
        raise CalendarError(errors[0][0].upper() + errors[0][1:])
    notes = [n for _r, n, _e in res if n] + [f"un calendario no se pudo leer: {e}" for e in errors]
    # el mismo evento puede estar en dos calendarios (te invitaste a ti mismo)
    rows = {(e["inicio"], e["fin"], e["titulo"]): e for evs, _n, _e in reversed(res) for e in evs}
    return sorted(rows.values(), key=lambda e: (e["inicio"].date(), not e["todo_el_dia"], e["inicio"])), notes


def day_name(d, today=None):
    diff = (d - (today or date.today())).days
    base = f"{DAYS[d.weekday()]} {d.day} de {MONTHS[d.month - 1]}"
    return {0: "hoy, ", 1: "mañana, "}.get(diff, "") + base


def _line(e, d):
    if e["todo_el_dia"]:
        when = "todo el día"
    else:
        a = f"{e['inicio']:%H:%M}" if e["inicio"].date() == d else "sigue desde ayer"
        ends = e["fin"].date()
        b = "" if e["fin"] == e["inicio"] else f"–{e['fin']:%H:%M}" if ends == d else " en adelante"
        when = a + (b if a[0].isdigit() else f", hasta las {e['fin']:%H:%M}" if ends == d else "")
    return f"- {when}: {e['titulo']}" + (f" ({e['lugar']})" if e["lugar"] else "")


def agenda_text(rows, day, days=1, now=None, notes=()):
    """La agenda en texto, por días. Los días vacíos se dicen solo si se pidió uno."""
    now = now or datetime.now()
    out, shown = [], 0
    for i in range(max(1, min(MAX_DAYS, days))):
        d = day + timedelta(days=i)
        a, b = datetime(d.year, d.month, d.day), datetime(d.year, d.month, d.day) + timedelta(days=1)
        here = [e for e in rows if e["inicio"] < b and (e["fin"] > a or e["inicio"] >= a)]
        if not here:
            if days == 1:
                out.append(f"{day_name(d, now.date()).capitalize()}: nada en el calendario.")
            continue
        out.append(day_name(d, now.date()).capitalize() + ":")
        for e in here:
            if shown == MAX_EVENTS:
                out.append("- … y más: pregunta por menos días.")
                break
            shown += 1
            out.append(_line(e, d) + (" · ya pasó" if e["fin"] <= now and e["inicio"] < now else ""))
        if shown == MAX_EVENTS:
            break
    if not out:
        out.append(f"Nada en el calendario del {day.day}/{day.month} al {(day + timedelta(days=days - 1)):%d/%m}.")
    return "\n".join(out + [f"({n})" for n in notes])


def read(settings, day=None, days=1):
    """Lo que hace la acción «leer_calendario»: (ok, texto)."""
    d = parse_day(day)
    if d is None:
        return False, "No entiendo qué día: usa «hoy», «mañana», un día de la semana o AAAA-MM-DD."
    try:
        days = max(1, min(MAX_DAYS, int(float(days or 1))))
    except (TypeError, ValueError):
        days = 1
    try:
        rows, notes = get_events(settings, d, days)
    except CalendarError as exc:
        return False, str(exc)
    return True, agenda_text(rows, d, days, notes=notes)


def left_today(settings, now=None):
    """Lo que queda hoy, para el saludo. Lista de líneas (vacía si nada o si falla)."""
    now = now or datetime.now()
    try:
        rows, _notes = get_events(settings, now.date())
    except CalendarError as exc:
        LOGGER.info("Saludo sin calendario: %s", exc)
        return []
    return [_line(e, now.date())[2:] for e in rows if e["todo_el_dia"] or e["fin"] > now or e["inicio"] >= now]


_ASK = re.compile(r"^(?:dime |muestra(?:me)? |ver |abre |cual es |lee )?(?:mi |la )?(?:agenda|calendario)"
                  r"(?: de| para| del)?(?P<a> hoy| manana| pasado manana| (?:la |esta )?semana)?$|"
                  r"^(?:dime )?que (?:eventos |citas |reuniones )?(?:tengo|hay)(?P<c> en (?:la |mi )?(?:agenda|calendario))?"
                  r"(?: para)?(?P<b> hoy| manana| pasado manana| (?:la |esta )semana)$")


def parse_question(t):
    """Orden del chat ya normalizada → (día, días), o None."""
    m = _ASK.match(t)
    if not m:
        return None
    word = (m.group("a") or m.group("b") or " hoy").strip()
    return ("hoy", 7) if "semana" in word else (word, 1)
