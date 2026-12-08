"""Cerebro local: elegir modelo y gráfica, descargar con reanudación y huella, y arrancar el servidor (sin red)."""
import hashlib
import io
import tempfile
import threading
import zipfile
from pathlib import Path

import tars_cerebro_local as L

LISTING = """Available devices:
  Vulkan0: Intel(R) UHD Graphics (8037 MiB, 7200 MiB free)
  Vulkan1: NVIDIA GeForce RTX 3050 Laptop GPU (3965 MiB, 3362 MiB free)
"""


class FakeResp(io.BytesIO):
    def __init__(self, data, status=200):
        super().__init__(data)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def opener_for(files):
    """files: {url: bytes}. Respeta «Range» como un servidor de verdad."""
    calls = []

    def op(req, timeout=30):
        data = files[req.full_url]
        rng = req.headers.get("Range")
        calls.append(rng)
        if rng:
            start = int(rng.split("=")[1].rstrip("-"))
            return FakeResp(data[start:], 206)
        return FakeResp(data)
    op.calls = calls
    return op


def test_elige_modelo_y_grafica():
    assert L.choose_model(16) == "normal" and L.choose_model(4) == "ligero"
    assert L.pick_device(LISTING) == "Vulkan1"                     # la NVIDIA, no la Intel integrada
    assert L.pick_device("  Vulkan0: Intel(R) UHD Graphics (8037 MiB, 7000 MiB free)") is None
    assert L.pick_device("  Vulkan0: AMD Radeon RX 580 (8192 MiB, 8000 MiB free)") == "Vulkan0"
    assert L.pick_device("  Vulkan0: NVIDIA GeForce MX150 (2048 MiB, 2000 MiB free)") is None    # poca memoria
    assert L.pick_device("") is None
    a = L.server_args(Path("m.gguf"), 18765, "Vulkan1")
    assert a[a.index("--host") + 1] == "127.0.0.1" and a[a.index("-dev") + 1] == "Vulkan1" and "-a" in a
    assert L.server_args(Path("m.gguf"), 1, None)[-3:] == ["none", "-ngl", "0"]


def test_descarga_reanuda_y_comprueba_la_huella():
    data = b"x" * 5000 + b"y" * 5000
    sha = hashlib.sha256(data).hexdigest()
    with tempfile.TemporaryDirectory() as d:
        dest = Path(d) / "m.gguf"
        (Path(d) / "m.gguf.part").write_bytes(data[:4000])          # se cortó a medias
        op = opener_for({"http://x/u": data})
        got = []
        L.fetch("http://x/u", dest, sha, got.append, opener=op, chunk=1000)
        assert dest.read_bytes() == data and (Path(d) / "m.gguf.ok").exists()
        assert op.calls == ["bytes=4000-"] and sum(got) == len(data)
        L.fetch("http://x/u", dest, sha, opener=op)                           # ya está: no descarga otra vez
        assert len(op.calls) == 1
        bad = Path(d) / "b.gguf"
        try:
            L.fetch("http://x/u", bad, "0" * 64, opener=op)
            raise AssertionError("debía fallar")
        except RuntimeError as exc:
            assert "dañada" in str(exc)
        assert not bad.exists() and not (Path(d) / "b.gguf.part").exists()
        stop = threading.Event()
        stop.set()
        try:
            L.fetch("http://x/u", Path(d) / "c.gguf", sha, cancel=stop, opener=op)
            raise AssertionError("debía cancelarse")
        except L.Cancelled:
            pass


def _zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, body in entries.items():
            z.writestr(name, body)
    return buf.getvalue()


def test_instala_motor_y_modelo(monkeypatch=None):
    exe = L.server_exe(Path("x")).name
    engine = _zip({f"build/bin/{exe}": b"exe", "build/bin/ggml.dll": b"dll"})
    model = b"modelo" * 100
    old_e, old_m = dict(L.ENGINE), dict(L.MODELS["ligero"])
    try:
        L.ENGINE.update(url="http://x/e", sha256=hashlib.sha256(engine).hexdigest())
        L.MODELS["ligero"].update(url="http://x/m", sha256=hashlib.sha256(model).hexdigest())
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            prog = []
            k = L.install("ligero", lambda *a: prog.append(a), base=base, opener=opener_for({"http://x/e": engine, "http://x/m": model}))
            assert k == "ligero" and L.installed(base=base) == "ligero" and L.installed("normal", base) is None
            assert (base / "llama" / exe).exists() and (base / "llama" / "ggml.dll").exists()
            assert not (base / "llama-vulkan.zip").exists() and prog[-1][2] == "listo"
            L.uninstall(base)
            assert L.installed(base=base) is None
        # Un zip con rutas «..» no se instala.
        evil = _zip({"../fuera.txt": b"no"})
        L.ENGINE.update(url="http://x/e", sha256=hashlib.sha256(evil).hexdigest())
        with tempfile.TemporaryDirectory() as d:
            try:
                L.install("ligero", base=Path(d) / "c", opener=opener_for({"http://x/e": evil, "http://x/m": model}))
                raise AssertionError("debía rechazarlo")
            except RuntimeError as exc:
                assert "rutas" in str(exc)
            assert not (Path(d) / "fuera.txt").exists()
    finally:
        L.ENGINE.clear(); L.ENGINE.update(old_e)
        L.MODELS["ligero"].clear(); L.MODELS["ligero"].update(old_m)


class FakeProc:
    def __init__(self, dies=False):
        self.dies, self.killed = dies, False

    def poll(self):
        return 1 if self.dies or self.killed else None

    def terminate(self):
        self.killed = True

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.killed = True


def test_servidor_usa_la_grafica_y_si_falla_el_procesador():
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        (base / "llama").mkdir()
        L.server_exe(base).write_bytes(b"")
        f = L.MODELS["ligero"]["file"]
        (base / f).write_bytes(b"")
        (base / (f + ".ok")).write_text("x")
        started = []

        class Run:
            stdout, stderr = LISTING, ""

        def popen(args, **kw):
            dev = args[args.index("-dev") + 1]
            started.append(dev)
            return FakeProc(dies=dev != "none")               # la gráfica «falla»
        assert L.kill_stale(base) == 0                        # nada nuestro corriendo: no toca nada
        srv = L.LocalServer("ligero", base, popen=popen, run=lambda *a, **k: Run())
        srv.healthy = lambda: srv.proc is not None and not srv.proc.dies
        ok, msg = srv.start(timeout=5)
        assert ok and started == ["Vulkan1", "none"] and "procesador" in msg
        assert srv.base_url.startswith("http://127.0.0.1:") and srv.device is None
        p = srv.proc
        srv.stop()
        assert p.killed and srv.proc is None
        assert L.LocalServer("normal", base).start()[0] is False      # el 4B no está descargado
