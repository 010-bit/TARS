"""Cerebro: finales de respuesta, reintentos, cancelación, historial (migración, daños,
importación con límites), almacenamiento de la clave y redacción de secretos."""
import json
import threading
import time

from _apoyo import LLM, Status, KEYRING_ON, keyring, fresh_dir, install_fake_llm, base_config

import tars_cerebro as c

install_fake_llm(c)


def configure():
    c.API_BASE_URL, c.MODEL_NAME, c.API_KEY = "http://127.0.0.1:1/v1", "modelo-x", "k"
    LLM.reset()


# ---------------------------------------------------------------- respuestas
def test_solo_se_guardan_finales_confirmados():
    assert c.is_complete_reply("Hola", "stop") and c.is_complete_reply("Hola", "end_turn")
    for finish in (None, "", "length", "content_filter", "cancelled", "error", "raro"):
        assert not c.is_complete_reply("Hola", finish), finish
        assert c.finish_note(finish), finish
    assert c.finish_note("stop") is None
    assert not c.is_complete_reply("   ", "stop")


def test_flujo_sin_finish_reason_no_es_completo():
    configure()
    LLM.finish = None
    reply, finish = c.stream_reply(c.create_client(), [{"role": "user", "content": "x"}])
    assert reply == "Hola, soy TARS." and not c.is_complete_reply(reply, finish)


def test_reintenta_solo_antes_del_primer_fragmento_y_nunca_4xx():
    configure()
    LLM.fail_create = [ConnectionError("caído"), TimeoutError("lento")]
    retries = []
    reply, finish = c.stream_reply(c.create_client(), [], retries=(0, 0, 0),
                                   on_retry=lambda a, d: retries.append(a))
    assert reply == "Hola, soy TARS." and finish == "stop" and retries == [1, 2]
    LLM.fail_create = [Status(401)]
    try:
        c.stream_reply(c.create_client(), [], retries=(0, 0))
        raise AssertionError("debió fallar")
    except Status:
        pass
    assert not LLM.fail_create
    LLM.fail_after = 1                      # se corta a mitad: no se reintenta (duplicaría texto)
    n = len(LLM.calls)
    try:
        c.stream_reply(c.create_client(), [], retries=(0, 0))
        raise AssertionError("debió fallar")
    except ConnectionError:
        pass
    assert len(LLM.calls) == n + 1


def test_enlace_distingue_clave_mala_de_cuenta_caducada_en_el_servidor():
    # OmniRoute real: /models pide clave aunque el chat no; y si la sesión de un proveedor vence,
    # el chat da 401 con «[proveedor] … expired — please reconnect». Eso NO es la clave de TARS.
    expired = Status(401)
    expired.args = ("Error code: 401 - {'error': {'message': '[grok-cli] All 1 connection(s) abc expired "
                    "— please reconnect in the dashboard', 'type': 'auth', 'code': 'x'}}",)
    kind, hint = c.auth_hint(f"AuthenticationError: {expired}")
    assert kind == "account" and "«grok-cli»" in hint and "No es la clave" in hint
    assert c.auth_hint("AuthenticationError: Error code: 401 - {'error': {'message': 'Invalid API key'}}")[0] == "key"
    assert c.auth_hint("HTTP 401")[0] == "key"

    configure()
    c._CHAT_OK.clear()
    LLM.bad_keys = {"k"}                        # /models rechaza la clave…
    client, ok, msg, new_key, _ = c.auto_connect()
    assert ok and new_key is None, msg          # …pero el chat responde: enlace OK
    n = len(LLM.calls)
    assert c.auto_connect()[1] and len(LLM.calls) == n      # el éxito se recuerda: no gasta otra consulta

    configure()
    c._CHAT_OK.clear()
    LLM.bad_keys = {"k"}
    LLM.fail_create = [expired]
    client, ok, msg, new_key, _ = c.auto_connect()
    assert not ok and "caducado" in msg and "grok-cli" in msg and "Revisa la clave" not in msg, msg

    configure()
    c._CHAT_OK.clear()
    LLM.bad_keys = {"k"}
    bad = Status(401)
    bad.args = ("Error code: 401 - {'error': {'message': 'Invalid API key'}}",)
    LLM.fail_create = [bad]
    client, ok, msg, new_key, _ = c.auto_connect()
    assert not ok and "rechazó la clave" in msg and "Revisa la clave" in msg, msg
    LLM.reset()


def test_cancelar_detiene_y_marca_cancelled():
    configure()
    LLM.chunks, LLM.delay = ["a"] * 50, 0.01
    ev = threading.Event()
    got = []

    def on_chunk(t):
        got.append(t)
        if len(got) == 3:
            ev.set()
    reply, finish = c.stream_reply(c.create_client(), [], on_chunk=on_chunk, cancel_event=ev)
    assert finish == "cancelled" and len(reply) < 50 and not c.is_complete_reply(reply, finish)


def test_sin_configurar_no_sale_nada():
    c.API_BASE_URL = c.MODEL_NAME = ""
    try:
        c.stream_reply(c.create_client(), [])
        raise AssertionError("debió negarse")
    except c.NotConfigured:
        pass


def test_contexto_solo_turnos_completos():
    h = [{"role": "assistant", "content": "huérfana"}, {"role": "user", "content": "a"},
         {"role": "assistant", "content": "b"}, {"role": "user", "content": "sin respuesta"},
         {"role": "user", "content": "c"}, {"role": "assistant", "content": "d"}]
    assert [m["content"] for m in c.trim_to_turns(h)] == ["a", "b", "c", "d"]
    msgs = c.build_messages(h, "hola", c.DEFAULT_SETTINGS, context_note="NOTA", image_b64="QUJD")
    assert msgs[0]["role"] == "system" and "NOTA" in msgs[0]["content"]
    assert msgs[-1]["content"][1]["image_url"]["url"].endswith("QUJD")


# ---------------------------------------------------------------- historial
def test_migracion_v1_y_archivo_danado():
    d = fresh_dir()
    (d / "h.json").write_text(json.dumps({"messages": [{"role": "user", "content": "hola"},
                                                       {"role": "assistant", "content": "hey"}]}))
    h = c.HistoryStore(d / "h.json")
    assert h.messages()[0]["content"] == "hola"
    assert json.loads((d / "h.json").read_text())["version"] == 2
    (d / "roto.json").write_text("{esto no es json")
    h2 = c.HistoryStore(d / "roto.json")
    assert h2.messages() == [] and (d / "roto.dañado.json").exists()


def test_turno_en_vuelo_no_se_guarda_si_cambias_de_conversacion():
    h = c.HistoryStore(fresh_dir() / "h.json")
    epoch = h.epoch
    h.new("otra")
    assert not h.add_turn("p", "r", epoch) and h.messages() == []
    assert h.add_turn("p", "r", h.epoch)


def _import_error(h, path, frag):
    try:
        h.import_file(path)
    except ValueError as exc:
        assert frag in str(exc), (frag, str(exc))
        return
    raise AssertionError("se aceptó: " + frag)


def test_importacion_rechaza_entradas_invalidas():
    d = fresh_dir()
    h = c.HistoryStore(d / "h.json")
    cases = [("{no es json", "no es JSON válido"), ("[1, 2]", "no es una conversación"),
             ('{"x": 1}', "no es una conversación"), ("", "vacío"),
             ('{"messages": [{"role": "system", "content": "x"}, 5, "a", {"role": "user"}]}',
              "No hay mensajes válidos"),
             ("[" * 100000 + "]" * 100000, "")]
    for i, (text, frag) in enumerate(cases):
        p = d / f"c{i}.json"
        p.write_text(text, encoding="utf-8")
        _import_error(h, p, frag)
    (d / "bin.json").write_bytes(b"\xff\xfe\x00\x81basura")
    _import_error(h, d / "bin.json", "UTF-8")
    (d / "grande.json").write_text("x" * (c.MAX_IMPORT_BYTES + 1))
    _import_error(h, d / "grande.json", "máximo")
    (d / "c.md").write_text("# hola")
    _import_error(h, d / "c.md", ".md")
    _import_error(h, d / "no-existe.json", "No se pudo abrir")


def test_importacion_aplica_limites_y_es_reversible():
    d = fresh_dir()
    h = c.HistoryStore(d / "h.json")
    big = {"title": "T\x00" + "x" * 300,
           "messages": [{"role": "user" if i % 2 == 0 else "assistant",
                         "content": "a" * 30000 if i == 399 else f"m{i}\x07"} for i in range(400)]}
    (d / "big.json").write_text(json.dumps(big))
    cid = h.import_file(d / "big.json")
    conv = h.data["conversations"][cid]
    assert len(conv["messages"]) == c.MAX_HISTORY_MESSAGES
    assert len(conv["title"]) <= 80 and "\x00" not in conv["title"]
    assert len(conv["messages"][-1]["content"]) <= c.MAX_MESSAGE_CHARS + 20
    assert "\x07" not in conv["messages"][0]["content"]
    assert h.last_import["trimmed"] == 1 and h.last_import["dropped"] == 200
    backup = {"version": 2, "conversations": {str(i): {"title": f"c{i}", "messages": [
        {"role": "user", "content": "hola"}, {"role": "assistant", "content": "hey"}]}
        for i in range(c.MAX_IMPORT_CONVERSATIONS + 7)}}
    (d / "backup.json").write_text(json.dumps(backup))
    n = len(h.data["conversations"])
    h.import_file(d / "backup.json")
    assert len(h.data["conversations"]) == n + c.MAX_IMPORT_CONVERSATIONS
    assert h.last_import["ignored_conversations"] == 7
    h.export(cid, d / "exp.json")
    cid2 = h.import_file(d / "exp.json")
    assert h.data["conversations"][cid2]["messages"] == conv["messages"]


# ---------------------------------------------------------------- clave
def _raw_settings():
    return json.loads(c.SETTINGS_FILE.read_text(encoding="utf-8"))


def test_clave_protegida_y_migracion():
    KEYRING_ON["value"] = True
    keyring.STORE.clear()
    c._secret_cache["value"] = None
    s = c.load_settings()
    s.update(api_key="secreta-123", key_storage="auto")
    c.save_settings(s)
    assert _raw_settings()["api_key"] == "" and _raw_settings()["api_key_store"] == "keyring"
    assert "secreta-123" not in c.SETTINGS_FILE.read_text(encoding="utf-8")
    assert c.load_settings()["api_key"] == "secreta-123"
    raw = _raw_settings()
    raw.update(api_key="vieja-en-claro", api_key_store=None)
    c.SETTINGS_FILE.write_text(json.dumps(raw))
    assert c.load_settings()["api_key"] == "vieja-en-claro"
    assert "vieja-en-claro" not in c.SETTINGS_FILE.read_text(encoding="utf-8")
    keyring.STORE.clear()
    base_config()


def test_sin_keyring_nunca_se_escribe_en_claro_sin_permiso():
    KEYRING_ON["value"] = False
    try:
        s = c.load_settings()
        s.update(api_key="secreta-456", key_storage="auto")
        assert c.key_storage_mode(s) == "pending"
        c.save_settings(s)
        assert "secreta-456" not in c.SETTINGS_FILE.read_text(encoding="utf-8")
        s["key_storage"] = "session"
        c.save_settings(s)
        assert "secreta-456" not in c.SETTINGS_FILE.read_text(encoding="utf-8")
        s["key_storage"] = "plain"
        c.save_settings(s)
        assert _raw_settings()["api_key"] == "secreta-456"           # elegido conscientemente
        assert "texto plano" in c.key_storage_label(s)
    finally:
        KEYRING_ON["value"] = True
        base_config()


def test_ajustes_danados_no_impiden_arrancar():
    c.SETTINGS_FILE.write_text("{roto")
    s = c.load_settings()
    assert s["humor"] == c.DEFAULT_SETTINGS["humor"]
    c.SETTINGS_FILE.write_text(json.dumps({"humor": "mucho", "theme": 5, "profiles": [], "key_storage": "xx"}))
    s = c.load_settings()
    assert s["humor"] == c.DEFAULT_SETTINGS["humor"] and s["key_storage"] == "auto"
    base_config()


# ---------------------------------------------------------------- redacción
def test_redaccion_quita_secretos():
    c.API_BASE_URL, c.API_KEY, c.MODEL_NAME = "http://10.0.0.5:20999/v1", "clave-super-secreta", "mi/modelo-privado"
    text = ("POST http://10.0.0.5:20999/v1/chat con clave-super-secreta modelo mi/modelo-privado "
            "Bearer abcdefghijk api_key=zzzzzzzz data:image/jpeg;base64,AAAABBBB sk-abcdefghijklmnop")
    out = c.redact(text)
    c.API_BASE_URL = c.API_KEY = c.MODEL_NAME = ""
    for bad in ("10.0.0.5", "super-secreta", "modelo-privado", "abcdefghijk", "zzzzzzzz", "AAAABBBB", "sk-abc"):
        assert bad not in out, (bad, out)


def teardown_module():
    c.API_BASE_URL = c.API_KEY = c.MODEL_NAME = ""


def test_ajustes_nuevos_sobreviven_al_reinicio():
    """Visión, noticias, saludo, permisos y disposición se guardan y se vuelven a leer."""
    s = c.load_settings()
    s.update({"watch": {"enabled": False, "check_s": 45}, "news": {"region": "MX", "topics": ["f1"]},
              "greeting": {"enabled": False}, "permissions": {"abrir_app": "permitir"},
              "layout": {"focus": True}, "actions_enabled": False, "start_minimized": True,
              "modes": {"active": "trabajo", "auto": False}, "local_brain": {"enabled": True, "model": "normal"}})
    c.save_settings(s)
    back = c.load_settings()
    for k in ("watch", "news", "greeting", "permissions", "layout", "actions_enabled", "start_minimized",
              "modes", "local_brain"):
        assert back[k] == s[k], k
    base_config()


def test_complete_text_pide_menos_razonamiento_y_se_adapta():
    configure()
    c._NO_EFFORT.clear()
    LLM.complete_reply = "Escudo roto: dispara."
    assert c.complete_text(c.create_client(), [{"role": "user", "content": "x"}], effort="low") == LLM.complete_reply
    LLM.fail_create = [Status(400)]                 # servidor que no conoce reasoning_effort
    assert c.complete_text(c.create_client(), [{"role": "user", "content": "x"}], effort="low") == LLM.complete_reply
    assert c._NO_EFFORT                             # se recuerda: no vuelve a pedirlo
    LLM.reset()
    c._NO_EFFORT.clear()


def test_detener_corta_aunque_la_red_este_bloqueada():
    # 1) el servidor tarda en contestar (aún no hay cabecera): DETENER responde al instante
    configure()
    ev = threading.Event()

    class Slow:
        def __init__(self):
            self.chat = type("Ch", (), {})()
            self.chat.completions = self

        def create(self, **kw):
            time.sleep(3)
            raise AssertionError("no debería esperarse")
    threading.Timer(0.2, ev.set).start()
    t0 = time.perf_counter()
    reply, finish = c.stream_reply(Slow(), [], cancel_event=ev, retries=())
    assert finish == "cancelled" and time.perf_counter() - t0 < 1.0

    # 2) el streaming empezó y el servidor se queda callado: cerrar la respuesta desbloquea la lectura
    ev2 = threading.Event()
    closed = threading.Event()

    class Hung:
        def __iter__(self):
            yield type("K", (), {"choices": [type("C", (), {"delta": type("D", (), {"content": "Hola"})(),
                                                            "finish_reason": None})()]})()
            if not closed.wait(5):                   # lectura de red bloqueada
                return
            raise ConnectionError("conexión cerrada")

        def close(self):
            closed.set()

    class Client2:
        def __init__(self):
            self.chat = type("Ch", (), {})()
            self.chat.completions = self

        def create(self, **kw):
            return Hung()
    threading.Timer(0.3, ev2.set).start()
    t0 = time.perf_counter()
    reply, finish = c.stream_reply(Client2(), [], cancel_event=ev2, retries=())
    assert finish == "cancelled" and reply == "Hola" and time.perf_counter() - t0 < 1.5, (reply, finish)


def test_un_config_perdido_no_borra_las_claves_guardadas():
    from _apoyo import keyring
    store, cache = dict(keyring.STORE), dict(c._secret_cache)
    raw = c.SETTINGS_FILE.read_bytes() if c.SETTINGS_FILE.exists() else None

    def fresh():                                 # como un proceso recién abierto
        c._secret_cache.clear()
        c._secret_cache["value"] = None
        return c.load_settings()
    try:
        for content in (None, "{esto no es json"):
            keyring.STORE.clear()
            keyring.STORE.update({(c.KEYRING_SERVICE, u): "v-" + u for u in c.SECRET_FIELDS.values()})
            c.SETTINGS_FILE.unlink(missing_ok=True)
            if content:
                c.SETTINGS_FILE.write_text(content, encoding="utf-8")
            c.save_settings(fresh())
            assert len(keyring.STORE) == len(c.SECRET_FIELDS), (content, list(keyring.STORE))
            again = fresh()                      # y a la siguiente apertura vuelven
            assert again["tg_token"] == "v-telegram_token" and again["api_key"] == "v-api_key"
        again["tg_token"] = ""                   # quitarla a propósito sí la borra
        c.save_settings(again)
        assert (c.KEYRING_SERVICE, "telegram_token") not in keyring.STORE
        assert len(keyring.STORE) == len(c.SECRET_FIELDS) - 1
    finally:
        keyring.STORE.clear()
        keyring.STORE.update(store)
        c._secret_cache.clear()
        c._secret_cache.update(cache)
        if raw is None:
            c.SETTINGS_FILE.unlink(missing_ok=True)
        else:
            c.SETTINGS_FILE.write_bytes(raw)
