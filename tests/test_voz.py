"""Voz con ElevenLabs (sin red: servidor simulado), clave protegida y respaldo con Kokoro."""
import io
import json
import time
import urllib.error
import wave

from _apoyo import KEYRING_ON, keyring, base_config

import tars_cerebro as c
import tars_voz as V


class _Resp:
    def __init__(self, body):
        self.body = body

    def read(self, n=-1):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeEleven:
    """Imita la API: guarda cada petición y responde PCM, JSON o errores."""
    def __init__(self, fail=None, reject_language=False):
        self.requests = []
        self.fail = fail
        self.reject_language = reject_language

    def open(self, req, timeout=30):
        body = json.loads(req.data.decode()) if req.data else None
        self.requests.append((req.full_url, dict(req.header_items()), body))
        if self.fail:
            code, status = self.fail
            raise urllib.error.HTTPError(req.full_url, code, "x", {},
                                         io.BytesIO(json.dumps({"detail": {"status": status}}).encode()))
        if body and self.reject_language and "language_code" in body:
            raise urllib.error.HTTPError(req.full_url, 422, "x", {}, io.BytesIO(b"{}"))
        if "/v2/voices" in req.full_url:
            if "next_page_token" not in req.full_url:
                return _Resp(json.dumps({"voices": [{"voice_id": "abc123XYZ", "name": "Mateo",
                                                     "labels": {"gender": "male", "accent": "spanish"},
                                                     "verified_languages": [{"language": "es", "model_id": "m"}]}],
                                         "has_more": True, "next_page_token": "p2"}).encode())
            return _Resp(json.dumps({"voices": [{"voice_id": "zzz999AAA", "name": "Rachel", "labels": {}}],
                                     "has_more": False}).encode())
        return _Resp(b"\x01\x00" * 2400)                  # 0,1 s de PCM 16 bits


def test_sintesis_pide_pcm_y_entrega_wav():
    fake = FakeEleven()
    b = V.ElevenLabsBackend("sk_prueba_123", "abc123XYZ", "eleven_flash_v2_5",
                            {"stability": 0.3, "similarity_boost": 0.9, "style": 0.2, "speed": 1.0}, opener=fake)
    b.set_voice("em_alex", 1.5)                           # voz de Kokoro ignorada; velocidad acotada
    wav = b.synthesize("Hola, humano.", previous_text="Antes.", next_text="Después.")
    url, headers, body = fake.requests[-1]
    assert url.endswith("/v1/text-to-speech/abc123XYZ?output_format=pcm_24000")
    assert headers.get("Xi-api-key") == "sk_prueba_123"
    assert body["model_id"] == "eleven_flash_v2_5" and body["language_code"] == "es"
    assert body["voice_settings"]["speed"] == 1.2 and body["voice_settings"]["stability"] == 0.3
    assert body["previous_text"] == "Antes." and body["next_text"] == "Después."
    with wave.open(io.BytesIO(wav)) as wf:
        assert wf.getframerate() == 24000 and wf.getnframes() == 2400


def test_modelo_sin_idioma_y_errores_claros():
    fake = FakeEleven(reject_language=True)
    b = V.ElevenLabsBackend("sk_x", "abc123XYZ", "eleven_v3", opener=fake)
    assert b.synthesize("Hola")[:4] == b"RIFF"            # reintenta sin language_code
    assert "language_code" not in fake.requests[-1][2]
    multi = V.ElevenLabsBackend("sk_x", "abc123XYZ", "eleven_multilingual_v2", opener=FakeEleven())
    multi.synthesize("Hola")
    for (code, status), words in (((401, "quota_exceeded"), "créditos"), ((401, "invalid_api_key"), "clave"),
                                  ((404, "voice_not_found"), "voz"), ((500, ""), "HTTP 500")):
        b = V.ElevenLabsBackend("sk_secreta_999", "abc123XYZ", opener=FakeEleven(fail=(code, status)))
        try:
            b.synthesize("Hola")
            raise AssertionError("debía fallar")
        except RuntimeError as exc:
            assert words in str(exc) and "sk_secreta_999" not in str(exc)


def test_lista_de_voces_con_paginas():
    voices = V.eleven_voices("sk_x", opener=FakeEleven())
    assert [v[0] for v in voices] == ["abc123XYZ", "zzz999AAA"]
    assert "habla español" in voices[0][2] and "spanish" in voices[0][2]


def test_configuracion_y_respaldo_con_kokoro():
    cfg = V.voice_settings_from_env({"tts_engine": "elevenlabs"})
    assert cfg["engine"] == "elevenlabs" and cfg["eleven_voice"] == V.ELEVEN_DEFAULT_VOICE
    assert "clave de ElevenLabs" in V.config_problem(cfg)
    assert V.config_problem(dict(cfg, eleven_api_key="sk_x")) is None
    events = []

    class Local(V.TTSBackend):
        name = "kokoro"

        def synthesize(self, text):
            return V.pcm_to_wav([0.0] * 240)

    eng = V.VoiceEngine(base_url="", api_key="", engine="elevenlabs", eleven_api_key="sk_x",
                        event_sink=lambda k, p, t: events.append((k, p)))
    eng.backend.opener = FakeEleven(fail=(401, "quota_exceeded"))
    eng._fallback = Local                                 # Kokoro simulado
    assert eng.submit("Una frase. Otra frase.")
    deadline = time.time() + 5
    while time.time() < deadline and not any(k == "voice_done" for k, _ in events):
        time.sleep(0.02)
    kinds = [k for k, _ in events]
    assert "voice_ready" in kinds and "voice_error" not in kinds and eng.engine == "kokoro"
    assert any(k == "voice_status" and "Kokoro" in p[1] for k, p in events)
    for k, p in events:
        if k == "voice_ready":
            V.VoiceEngine.remove_files(p)
    eng.shutdown(wait=0.5)


def test_clave_de_elevenlabs_protegida():
    KEYRING_ON["value"] = True
    keyring.STORE.clear()
    c._secret_cache.clear()
    c._secret_cache["value"] = None
    s = c.load_settings()
    s.update(eleven_api_key="sk_eleven_abc", key_storage="auto", eleven_model="eleven_v3", eleven_speed=5)
    c.save_settings(s)
    raw = c.SETTINGS_FILE.read_text(encoding="utf-8")
    assert "sk_eleven_abc" not in raw and json.loads(raw)["eleven_api_key_store"] == "keyring"
    back = c.load_settings()
    assert back["eleven_api_key"] == "sk_eleven_abc" and back["eleven_model"] == "eleven_v3"
    assert back["eleven_speed"] == 1.2                    # acotada al rango de ElevenLabs
    assert "sk_eleven_abc" not in c.redact("clave sk_eleven_abc en un error")
    keyring.STORE.clear()
    c._secret_cache.clear()
    c._secret_cache["value"] = None
    base_config()


# ---------------------------------------------------------------- Edge (gratis, sin red en las pruebas)
SILENT_MP3 = (b"\xff\xfb\x90\x64" + b"\x00" * 413) * 8          # 8 tramas MP3 de silencio válidas


class FakeEdge:
    """Imita edge_tts.Communicate: guarda las llamadas y entrega audio MP3 o lanza un error."""
    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail

    def __call__(self, text, voice, rate=None, pitch=None, **kw):
        self.calls.append((text, voice, rate, pitch, kw))
        outer = self

        class Com:
            async def stream(self):
                if outer.fail is not None:
                    raise outer.fail
                yield {"type": "WordBoundary", "offset": 0}
                yield {"type": "audio", "data": SILENT_MP3}
        return Com()


def test_edge_gratis_voz_velocidad_tono_y_perfiles():
    cfg = V.voice_settings_from_env({})
    assert cfg["engine"] == "edge" and cfg["edge_voice"] == "es-CO-GonzaloNeural"   # gratis por defecto
    assert V.config_problem(dict(cfg, edge_voice="no-vale")) and "edge" in V.ENGINES
    assert V.config_problem(cfg) is None or "edge-tts" in V.config_problem(cfg)
    fake = FakeEdge()
    b = V.EdgeBackend("es-MX-JorgeNeural", speed=1.1, pitch=-12, communicate=fake)
    assert b.synthesize("Hola, humano.") == SILENT_MP3 and b.output_format == "mp3"
    text, voice, rate, pitch, kw = fake.calls[-1]
    assert (voice, rate, pitch) == ("es-MX-JorgeNeural", "+10%", "-12Hz") and kw.get("connect_timeout") == 8
    b.set_voice("em_alex", 0.9)                      # voz de Kokoro del perfil: se queda la de Edge
    b.synthesize("x")
    assert fake.calls[-1][1] == "es-MX-JorgeNeural" and fake.calls[-1][2] == "-1%"
    b.set_voice("es-ES-AlvaroNeural", None)          # perfil con voz de Edge: se usa
    b.synthesize("x")
    assert fake.calls[-1][1] == "es-ES-AlvaroNeural"
    assert V.EdgeBackend("cualquier cosa").voice == V.EDGE_DEFAULT_VOICE
    assert "Jorge" in V.EdgeBackend("es-MX-JorgeNeural").describe()


def test_edge_sin_internet_falla_rapido_y_sin_kokoro():
    offline = FakeEdge(fail=OSError("Cannot connect to host"))
    b = V.EdgeBackend(communicate=offline)
    for _ in range(2):
        try:
            b.synthesize("Hola")
            raise AssertionError("debía fallar")
        except RuntimeError as exc:
            assert "Sin conexión" in str(exc) and "solo escribe" in str(exc)
    assert len(offline.calls) == 2                   # 1 intento + 1 reintento; luego no espera 30 s otra vez
    no_audio = FakeEdge(fail=type("NoAudioReceived", (Exception,), {})("No audio was received."))
    b = V.EdgeBackend(communicate=no_audio)
    for _ in range(2):
        try:
            b.synthesize("Hola")
        except RuntimeError as exc:
            assert "no devolvió audio" in str(exc)
    assert len(no_audio.calls) == 4                  # no es la red: no se bloquea
    events = []
    eng = V.VoiceEngine(base_url="", api_key="", engine="edge", event_sink=lambda k, p, t: events.append((k, p)))
    assert eng._fallback is None                     # elección del usuario: sin internet, solo texto
    eng.backend._communicate = FakeEdge(fail=OSError("Cannot connect to host"))
    assert eng.submit("Una frase.")
    deadline = time.time() + 5
    while time.time() < deadline and not any(k == "voice_done" for k, _ in events):
        time.sleep(0.02)
    assert eng.engine == "edge" and any(k == "voice_error" and "Sin conexión" in p for k, p in events)
    eng.backend._communicate, eng.backend._down_until = FakeEdge(), 0.0
    events.clear()
    assert eng.submit("Ya hay red.")
    deadline = time.time() + 5
    while time.time() < deadline and not any(k == "voice_done" for k, _ in events):
        time.sleep(0.02)
    paths = [p for k, ps in events if k == "voice_ready" for p in ps]
    assert paths and paths[0].endswith(".mp3")
    V.VoiceEngine.remove_files(paths)
    eng.shutdown(wait=0.5)


def test_edge_primera_frase_sola_para_sonar_antes():
    eng = V.VoiceEngine(base_url="", api_key="", engine="edge")
    parts = eng._split("Escudo enemigo roto a tu izquierda. Es tu momento de empujar, o de rezar, tú decides. "
                       "Honestidad al noventa por ciento. Humor al sesenta.")
    assert parts[0] == "Escudo enemigo roto a tu izquierda." and len(parts) == 2, parts
    assert all(len(p) <= V.EDGE_CHUNK for p in parts)
    eng.shutdown(wait=0)


def test_elevenlabs_sin_creditos_sigue_con_edge():
    events = []
    eng = V.VoiceEngine(base_url="", api_key="", engine="elevenlabs", eleven_api_key="sk_x",
                        event_sink=lambda k, p, t: events.append((k, p)))
    eng.backend.opener = FakeEleven(fail=(401, "quota_exceeded"))
    eng._fallback = lambda: V.EdgeBackend(communicate=FakeEdge())       # Edge simulado (sin red)
    assert eng.submit("Te bajaron otra vez. El suelo agradece la visita.")
    deadline = time.time() + 5
    while time.time() < deadline and not any(k == "voice_done" for k, _ in events):
        time.sleep(0.02)
    assert eng.engine == "edge" and any(k == "voice_status" and "Edge" in p[1] for k, p in events)
    paths = [p for k, ps in events if k == "voice_ready" for p in ps]
    assert paths and paths[0].endswith(".mp3")
    V.VoiceEngine.remove_files(paths)
    eng.shutdown(wait=0.5)


def test_sin_hilos_huerfanos_al_cambiar_de_voz_o_de_microfono():
    import threading

    before = set(threading.enumerate())              # los de pruebas anteriores no cuentan: acaban cuando les toca

    def alive(prefix):
        return [t for t in threading.enumerate() if t.name.startswith(prefix) and t not in before]
    engines = [V.VoiceEngine(base_url="", api_key="", engine="edge") for _ in range(4)]
    assert len(alive("tars-tts")) == 4
    for e in engines:
        e.shutdown(wait=0)                           # como al guardar los ajustes de voz
    deadline = time.time() + 15                      # tarda ~0,5 s; de más por si el equipo va cargado
    while time.time() < deadline and alive("tars-tts"):
        time.sleep(0.05)
    assert not alive("tars-tts"), "quedaron hilos de voz vivos"
    mics = [V.SpeechInput(event_sink=lambda *a: None) for _ in range(3)]
    for m in mics:
        m.close()
    deadline = time.time() + 15
    while time.time() < deadline and alive("tars-mic"):
        time.sleep(0.05)
    assert not alive("tars-mic"), "quedaron hilos de micrófono vivos"
