"""Calendario: leer enlaces .ics, zonas horarias, repeticiones y lo que se le enseña al modelo."""
import time
from datetime import date, datetime, timedelta, timezone

import _apoyo  # noqa: F401  (entorno aislado)

import tars_acciones as A
import tars_calendario as C
import tars_cerebro as cerebro

LINK = "https://calendar.google.com/calendar/ical/yo%40example.com/private-0123456789abcdef/basic.ics"


def ics(*events, name="yo@example.com"):
    body = "\r\n".join("BEGIN:VEVENT\r\n" + e.strip().replace("\n", "\r\n") + "\r\nEND:VEVENT" for e in events)
    return f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nX-WR-CALNAME:{name}\r\n{body}\r\nEND:VCALENDAR\r\n"


def got(text, day, days=1):
    a = datetime(*day)
    return [(f"{e['inicio']:%d %H:%M}", e["titulo"]) for e in sorted(C.events_of(text, a, a + timedelta(days=days)),
                                                                    key=lambda e: e["inicio"])]


def local(y, mo, d, h, mi, tz):
    return f"{datetime(y, mo, d, h, mi, tzinfo=tz).astimezone():%d %H:%M}"


def fails(fn, word):
    try:
        fn()
    except C.CalendarError as exc:
        assert word in str(exc) and "private-" not in str(exc), exc
        return
    raise AssertionError("debía fallar")


def test_enlaces():
    assert C.clean_links(f"  {LINK}\n webcal://p1.example.com/a.ics ") == [LINK, "https://p1.example.com/a.ics"]
    fails(lambda: C.clean_links("hola"), "ningún enlace")
    fails(lambda: C.clean_links("http://example.com/a.ics"), "sin cifrar")
    fails(lambda: C.clean_links("https://calendar.google.com/calendar/u/0/r"), "Dirección secreta")
    assert C.private_link("mira " + LINK) and C.private_link("webcal://x.example/y")
    assert not C.private_link("lee https://example.com/noticia") and "private" not in C.hide_links("a " + LINK)


def test_horas_zonas_y_texto():
    madrid = C._Zones().get("Europe/Madrid")
    assert madrid is not None and C._Zones().get("Romance Standard Time") is not None      # nombre de Windows
    assert C._Zones().get("../../nada") is None
    text = ics("""UID:1
DTSTART;TZID=Europe/Madrid:20260715T100000
DTEND;TZID=Europe/Madrid:20260715T113000
SUMMARY:Reunión con Ana\\, y
  equipo
LOCATION:https://zoom.us/j/123?pwd=SECRETA
DESCRIPTION:clave 9999
BEGIN:VALARM
TRIGGER:-PT10M
DESCRIPTION:aviso
END:VALARM""", """UID:2
DTSTART:20260715T120000Z
DURATION:PT45M
SUMMARY:Llamada""", """UID:3
DTSTART;VALUE=DATE:20260715
DTEND;VALUE=DATE:20260716
SUMMARY:Cumpleaños""", """UID:4
DTSTART:20260715T090000
SUMMARY:Cancelada
STATUS:CANCELLED""", """UID:5
DTSTART:20260715T093000
SUMMARY:Rechazada
ATTENDEE;CN="Yo: el mismo";PARTSTAT=DECLINED:mailto:yo@example.com""", """UID:6
DTSTART:esto-no-es-una-fecha
SUMMARY:Rota""")
    rows = got(text, (2026, 7, 14), 3)
    assert sorted(rows) == sorted([("15 00:00", "Cumpleaños"), (local(2026, 7, 15, 10, 0, madrid), "Reunión con Ana, y equipo"),
                                   (local(2026, 7, 15, 12, 0, timezone.utc), "Llamada")]), rows
    e = [x for x in C.events_of(text, datetime(2026, 7, 14), datetime(2026, 7, 17)) if "Ana" in x["titulo"]][0]
    assert e["lugar"] == "videollamada en zoom.us" and e["fin"] - e["inicio"] == timedelta(minutes=90)
    assert "SECRETA" not in str(e) and "9999" not in str(e)


def test_repeticiones_excepciones_y_cambios():
    text = ics("""UID:r
DTSTART:20260105T090000
DTEND:20260105T093000
RRULE:FREQ=WEEKLY;BYDAY=MO,WE;UNTIL=20260131T235959
EXDATE:20260112T090000
SUMMARY:Clase""", """UID:r
RECURRENCE-ID:20260114T090000
DTSTART:20260114T170000
DTEND:20260114T173000
SUMMARY:Clase movida""", """UID:c
DTSTART;VALUE=DATE:20200120
RRULE:FREQ=YEARLY
SUMMARY:Aniversario""", """UID:x
DTSTART:20260119T100000
RRULE:FREQ=SECONDLY
SUMMARY:Regla absurda""")
    assert got(text, (2026, 1, 12), 9) == [("14 17:00", "Clase movida"), ("19 09:00", "Clase"),
                                           ("19 10:00", "Regla absurda"), ("20 00:00", "Aniversario")]
    assert got(text, (2026, 2, 2), 7) == []


def test_una_regla_maliciosa_no_cuelga():
    t0 = time.monotonic()
    for rule in ("FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30", "FREQ=DAILY;INTERVAL=0", "FREQ=DAILY;COUNT=999999999",
                 "FREQ=MONTHLY;BYDAY=5MO;BYMONTHDAY=1", "FREQ=DAILY;INTERVAL=99999999999", "FREQ=YEARLY;BYMONTH=99",
                 "FREQ=WEEKLY;BYSETPOS=900", "FREQ=DAILY;BYMONTHDAY=x"):
        C.events_of(ics(f"UID:1\nDTSTART:19000101T000000\nRRULE:{rule}\nSUMMARY:x"), datetime(2026, 1, 1), datetime(2026, 1, 2))
    assert time.monotonic() - t0 < 3


def test_agenda_dias_copia_y_errores():
    today = date(2026, 3, 4)                                              # miércoles
    assert [C.parse_day(x, today) for x in ("hoy", "Mañana", "viernes", "el lunes", "2026-12-31", "algún día")] == [
        today, date(2026, 3, 5), date(2026, 3, 6), date(2026, 3, 9), date(2026, 12, 31), None]
    assert C.parse_question("que tengo manana") == ("manana", 1) and C.parse_question("agenda de la semana") == ("hoy", 7)
    assert C.parse_question("mi agenda") == ("hoy", 1) and C.parse_question("que tengo que hacer") is None

    n = datetime.now()
    text = ics(f"UID:1\nDTSTART:{n:%Y%m%d}T000000\nDTEND:{n:%Y%m%d}T000100\nSUMMARY:Temprano",
               f"UID:2\nDTSTART:{n:%Y%m%d}T235900\nDTEND:{n:%Y%m%d}T235959\nSUMMARY:Tarde")
    real, settings, calls = C._download, {"cal_url": LINK}, []

    def down(url):
        calls.append(url)
        if len(calls) > 1:
            raise C.CalendarError("no pude conectar con el servidor del calendario.")
        return text
    try:
        C.forget()
        C._download = down
        ok, out = C.read(settings, "hoy")
        assert ok and out.startswith("Hoy, ") and "23:59–23:59: Tarde" in out, out
        if n.hour or n.minute > 1:
            assert "Temprano · ya pasó" in out and C.left_today(settings) == ["23:59–23:59: Tarde"]
        assert len(calls) == 1                                            # lo recuerda unos minutos
        C._cache[LINK] = (time.time() - 3600, text)
        assert "copia de las" in C.read(settings, "hoy")[1]               # sin conexión: la copia, y lo dice
        C.forget()
        ok, out = C.read(settings, "hoy")
        assert not ok and out.startswith("No pude conectar") and C.left_today(settings) == []
        assert C.read(settings, "algún día")[0] is False and C.read({}, "hoy")[0] is False
    finally:
        C._download = real
        C.forget()


def test_accion_y_permiso():
    assert "leer_calendario" not in A.system_note({}) and "leer_calendario" in A.system_note({"cal_url": LINK})
    assert LINK not in A.system_note({"cal_url": LINK})
    a = {"tipo": "leer_calendario", "dia": "hoy"}
    assert A.decide(a, {})[0] == "preguntar" and A.decide(a, {"permissions": {"leer_calendario": "permitir"}})[0] == "hacer"
    assert "leer_calendario" in A.FEEDBACK                                # lo leído cuenta como contenido ajeno
    assert cerebro.SECRET_FIELDS["cal_url"] == "calendario"               # se guarda como una clave
