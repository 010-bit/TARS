"""WhatsApp: firma de Meta, solo tu número, sin repetir, verificación del webhook y envío (sin red)."""
import hashlib
import hmac
import json
import time
import urllib.error
import urllib.request

import tars_whatsapp as W

SECRET = "secreto-de-la-app"
OWNER = "573001234567"


def payload(sender, text, mid="wamid.1", kind="text"):
    msg = {"from": sender, "id": mid, "timestamp": "1", "type": kind}
    if kind == "text":
        msg["text"] = {"body": text}
    return {"object": "whatsapp_business_account",
            "entry": [{"changes": [{"field": "messages", "value": {"messages": [msg]}}]}]}


class Opener:
    def __init__(self):
        self.sent = []

    def __call__(self, req, timeout=None):
        self.sent.append((req.full_url, req.headers, json.loads(req.data)))

        class R:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b'{"messages":[{"id":"x"}]}'
        return R()


def bridge(got, opener=None, port=0):
    cfg = dict(W.DEFAULTS, enabled=True, phone_number_id="111", owner="+57 300 123 4567",
               verify_token="tars-abc", port=port or 18000 + int(time.time() * 1000) % 2000)
    return W.WhatsAppBridge(cfg, "tok", SECRET, on_message=got.append, opener=opener or Opener())


def post(b, body, sign=True):
    raw = json.dumps(body).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest() if sign else "sha256=00"
    req = urllib.request.Request(f"http://127.0.0.1:{b.cfg['port']}/", data=raw, method="POST",
                                 headers={"Content-Type": "application/json", "X-Hub-Signature-256": sig})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_utilidades():
    assert W.digits("+57 300-123 4567") == OWNER
    assert W.problem(dict(W.DEFAULTS), "t", "s").startswith("Falta el «Phone number ID»")
    assert "número personal" in W.problem(dict(W.DEFAULTS, phone_number_id="1"), "t", "s")
    assert W.problem(dict(W.DEFAULTS, phone_number_id="1", owner=OWNER), "t", "s") is None
    parts = W.split_text("palabra " * 1200)
    assert len(parts) == 3 and all(len(p) <= W.MAX_TEXT for p in parts)
    assert W.parse_messages(payload(OWNER, "hola")) == [("wamid.1", OWNER, "text", "hola")]
    assert W.parse_messages({"entry": [{"changes": [{"value": {"statuses": [{"id": "s"}]}}]}]}) == []
    assert W.new_verify_token() != W.new_verify_token()


def test_servidor_solo_mensajes_firmados_de_tu_numero_y_sin_repetir():
    import urllib.error  # noqa: F401
    got, op = [], Opener()
    b = bridge(got, op)
    b.start()
    try:
        base = f"http://127.0.0.1:{b.cfg['port']}/"
        ok = urllib.request.urlopen(base + "?hub.mode=subscribe&hub.verify_token=tars-abc&hub.challenge=987", timeout=5)
        assert ok.status == 200 and ok.read() == b"987"                 # Meta verifica el enlace
        try:
            urllib.request.urlopen(base + "?hub.mode=subscribe&hub.verify_token=otro&hub.challenge=1", timeout=5)
            raise AssertionError("debía rechazar")
        except urllib.error.HTTPError as e:
            assert e.code == 403
        assert post(b, payload(OWNER, "hola TARS"), sign=False) == 401   # sin firma de Meta: fuera
        assert post(b, payload("15550001111", "soy otro", "wamid.2")) == 200
        assert post(b, payload(OWNER, "hola TARS", "wamid.3")) == 200
        assert post(b, payload(OWNER, "hola TARS", "wamid.3")) == 200    # reintento de Meta: no se repite
        assert post(b, payload(OWNER, "", "wamid.4", kind="image")) == 200
        deadline = time.time() + 3
        while time.time() < deadline and len(op.sent) < 1:
            time.sleep(0.02)
        assert got == ["hola TARS"]
        assert b.stats["rechazados"] == 1 and b.stats["ignorados"] == 1 and b.stats["recibidos"] == 2
        assert op.sent and "solo entiendo texto" in op.sent[-1][2]["text"]["body"]   # la imagen
    finally:
        b.stop()


def test_envio_y_errores_claros():
    op = Opener()
    b = bridge([], op)
    ok, _ = b.send_text("x" * 9000)
    assert ok and len(op.sent) == 3
    url, headers, body = op.sent[0]
    assert url.endswith("/111/messages") and headers["Authorization"] == "Bearer tok"
    assert body["to"] == OWNER and body["type"] == "text"

    class E(urllib.error.HTTPError):
        def __init__(self, code, data):
            super().__init__("u", code, "x", {}, None)
            self._d = data

        def read(self):
            return self._d

    def fail(code, sub):
        def opener(req, timeout=None):
            raise E(code, json.dumps({"error": {"message": "m", "code": sub}}).encode())
        return opener
    assert "24 h" in W.WhatsAppBridge(b.cfg, "t", SECRET, print, opener=fail(400, 131047)).send_text("x")[1]
    assert "token" in W.WhatsAppBridge(b.cfg, "t", SECRET, print, opener=fail(401, 190)).send_text("x")[1]
    assert "lista de destinatarios" in W.WhatsAppBridge(b.cfg, "t", SECRET, print, opener=fail(400, 131030)).send_text("x")[1]
