"""Telegram: vinculación con código, solo el dueño, mensajes viejos, errores claros y troceo (sin red)."""
import io
import json
import time
import urllib.error

import tars_telegram as T

TOKEN = "123456789:" + "A" * 35


class FakeAPI:
    """Imita api.telegram.org: guarda lo enviado y responde a getMe / getUpdates."""

    def __init__(self, updates=None, fail=None):
        self.calls = []
        self.updates = list(updates or [])
        self.fail = fail

    def __call__(self, req, timeout=None):
        method = req.full_url.rsplit("/", 1)[-1]
        try:
            body = json.loads(req.data or b"{}")
        except ValueError:                       # multipart (foto)
            body = {"raw": req.data, "ctype": req.headers.get("Content-type", "")}
        self.calls.append((method, body))
        if self.fail:
            raise urllib.error.HTTPError(req.full_url, self.fail, "x", {},
                                         io.BytesIO(b'{"ok":false,"description":"Unauthorized"}'))
        result = True
        if method == "getMe":
            result = {"id": 1, "username": "tars_prueba_bot"}
        elif method == "getUpdates":
            result, self.updates = self.updates, []
            if not result:
                time.sleep(0.05)

        class R:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps({"ok": True, "result": result}).encode()
        return R()

    def sent(self):
        return [b for m, b in self.calls if m == "sendMessage"]


def upd(uid, chat, text, date=None, ctype="private", name="Matteo"):
    return {"update_id": uid, "message": {"message_id": uid, "date": int(date or time.time()), "text": text,
                                          "chat": {"id": chat, "type": ctype}, "from": {"first_name": name}}}


def make(api, owner=0, code="482913"):
    got, pairs = [], []
    cfg = dict(T.DEFAULTS, enabled=True, owner_id=owner, pair_code="" if owner else code)
    b = T.TelegramBridge(cfg, TOKEN, on_message=got.append, on_pair=lambda c, n: pairs.append((c, n)), opener=api)
    return b, got, pairs


def test_utilidades():
    assert T.problem({}, "") and T.problem({}, "abc") and T.problem({}, TOKEN) is None
    assert T.code_in("/start 482913") == "482913" and T.code_in("482 913") == "482913" and T.code_in("12") == ""
    assert len(T.new_pair_code()) == 6 and T.new_pair_code().isdigit()
    c = T.cfg_of({"telegram": {"owner_id": "77", "pair_code": "12-34-56", "raro": 1}})
    assert c["owner_id"] == 77 and c["pair_code"] == "123456" and "raro" not in c
    assert T.cfg_of({"telegram": "basura"})["owner_id"] == 0
    parts = T.split_text("palabra " * 1200)
    assert len(parts) > 1 and all(len(p) <= T.MAX_TEXT for p in parts)
    assert T.parse_update({"update_id": 3})[1] == 0


def test_vinculacion_solo_con_el_codigo_y_luego_solo_el_dueno():
    api = FakeAPI()
    b, got, pairs = make(api)
    b._handle(upd(1, 555, "hola"))                     # sin código: no se vincula y no llega al modelo
    assert not pairs and not got and "privado" in api.sent()[-1]["text"]
    b._handle(upd(2, 555, "111111"))                   # código malo
    assert not pairs and b.pair_fails == 1
    b._handle(upd(3, 555, "/start 482913"))
    assert pairs == [(555, "Matteo")] and b.owner == 555 and b.pair_code == ""
    assert "Vinculado" in api.sent()[-1]["text"] and api.sent()[-1]["chat_id"] == 555
    n = len(api.sent())
    b._handle(upd(4, 999, "482913"))                   # otro chat, incluso con el código viejo: silencio
    b._handle(upd(5, 555, "hola", ctype="group"))      # grupos: nunca
    assert len(api.sent()) == n and not got and b.stats["ignorados"] == 1
    b._handle(upd(6, 555, "  ¿qué tal?  "))
    assert got == ["¿qué tal?"]
    b._handle(upd(7, 555, "viejo", date=time.time() - T.STALE_S - 5))
    assert got == ["¿qué tal?"]                        # llegó con TARS apagado: no se contesta tarde


def test_fuerza_bruta_cierra_la_vinculacion():
    api = FakeAPI()
    b, got, pairs = make(api)
    for i in range(T.MAX_PAIR_FAILS):
        b._handle(upd(i + 1, 700 + i, f"{100000 + i}"))
    n = len(api.sent())
    b._handle(upd(99, 555, "482913"))                  # ya ni el bueno: hay que reiniciar el puente
    assert not pairs and len(api.sent()) == n


def test_bucle_real_con_hilo_y_parada():
    api = FakeAPI(updates=[upd(10, 555, "hola TARS")])
    b, got, _ = make(api, owner=555)
    ok, user = b.start()
    assert ok and user == "tars_prueba_bot"
    t0 = time.time()
    while not got and time.time() - t0 < 3:
        time.sleep(0.02)
    assert got == ["hola TARS"] and b.offset == 11
    assert any(m == "sendChatAction" for m, _ in api.calls)
    b.stop()
    assert b.thread is None


def test_errores_claros():
    b, _, _ = make(FakeAPI(fail=401), owner=555)
    ok, msg = b.start()
    assert not ok and "token" in msg
    ok, msg = b.send_text("x")
    assert not ok and "token" in msg and b.stats["errores"] == 1
    b, _, _ = make(FakeAPI(fail=409), owner=555)
    assert "Otro programa" in b.send_text("x")[1]
    b, _, _ = make(FakeAPI(), owner=0)
    assert b.send_text("x")[0] is False                 # sin dueño no se envía a nadie


def test_botones_solo_del_dueno():
    api = FakeAPI()
    pressed = []
    b, _, _ = make(api, owner=555)
    b.on_callback = lambda data, mid: pressed.append((data, mid))
    cq = {"id": "q1", "data": "act:yes:abcd", "from": {"id": 555}, "message": {"message_id": 9, "chat": {"id": 555}}}
    b._handle({"update_id": 1, "callback_query": cq})
    assert pressed == [("act:yes:abcd", 9)] and any(m == "answerCallbackQuery" for m, _ in api.calls)
    b._handle({"update_id": 2, "callback_query": dict(cq, **{"from": {"id": 999}})})
    assert len(pressed) == 1                            # otro usuario pulsando (p. ej. en un grupo): nada
    ok, mid = b.send_buttons("¿Lo hago?", [("Sí", "act:yes:abcd"), ("No", "act:no:abcd")])
    sent = api.sent()[-1]
    assert ok and sent["reply_markup"]["inline_keyboard"][0][1]["callback_data"] == "act:no:abcd"
    assert b.edit_text(9, "hecho") and api.calls[-1][0] == "editMessageText"


def test_foto_multipart_y_peticion_de_captura():
    api = FakeAPI()
    b, _, _ = make(api, owner=555)
    ok, _msg = b.send_photo(b"\xff\xd8JPEGDATA\xff\xd9", "Tu pantalla ahora")
    method, body = api.calls[-1]
    assert ok and method == "sendPhoto" and body["ctype"].startswith("multipart/form-data; boundary=")
    raw = body["raw"]
    assert b'name="chat_id"\r\n\r\n555' in raw and b"JPEGDATA" in raw and b'filename="pantalla.jpg"' in raw
    assert raw.rstrip().endswith(b"--")
    assert b.send_photo(b"", "x")[0] is False
    b2, _, _ = make(FakeAPI(), owner=0)
    assert b2.send_photo(b"x")[0] is False                 # sin dueño no se envía a nadie
    for yes in ("mándame una captura", "pantallazo porfa", "Screenshot", "¿qué hay en mi pantalla?"):
        assert T.wants_capture(yes), yes
    for no in ("hola", "abre steam", "ayer la captura salió rara y quería contarte con calma por qué creo que "
               "pasó, porque fue justo cuando estaba jugando"):
        assert not T.wants_capture(no), no
