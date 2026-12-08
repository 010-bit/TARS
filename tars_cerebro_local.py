"""TARS · cerebro local: un modelo de IA que corre en TU PC, sin claves, sin cuentas y sin internet (después de
descargarlo una vez). Sin Qt (se prueba sin ventanas).

Cómo funciona:
  1. Descarga (una sola vez) llama.cpp —el motor, de ggml-org, licencia MIT— y un modelo Qwen3.5 (Apache 2.0)
     desde sus sitios oficiales, comprobando la huella SHA-256 de cada archivo. Todo queda en ~/.tars/cerebro.
  2. Arranca «llama-server» en 127.0.0.1 (nadie de fuera puede conectarse) con una API compatible con OpenAI,
     así que el resto de TARS lo usa igual que cualquier otro servidor.
  3. Usa la gráfica dedicada si la hay (Vulkan: NVIDIA, AMD o Intel Arc); si no, el procesador.

Medido en un MSI GF63 (RTX 3050 4 GB, i5-11400H): con la gráfica ~25-37 palabras/s y 18 s de arranque; solo con
el procesador ~8 palabras/s; con la gráfica integrada Intel, 3 (por eso se evita).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

LOGGER = logging.getLogger("tars.cerebro_local")
IS_WINDOWS = sys.platform.startswith("win")
BUILD = "b13056"                       # versión de llama.cpp fijada (probada); se cambia a mano, no sola
ENGINE = {
    "url": f"https://github.com/ggml-org/llama.cpp/releases/download/{BUILD}/llama-{BUILD}-bin-win-vulkan-x64.zip",
    "sha256": "c969971b327c8d7b64f28a7d685fda22a94edaeb67e2710d5ff70937adcb20c5",
    "size": 38_797_312,                # aproximado, solo para la barra de progreso
}
MODELS = {
    "normal": {"name": "Qwen3.5 4B", "file": "Qwen3.5-4B-Q4_K_M.gguf",
               "url": "https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main/Qwen3.5-4B-Q4_K_M.gguf",
               "sha256": "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4",
               "size": 2_740_937_888, "min_ram_gb": 7.0},
    "ligero": {"name": "Qwen3.5 2B", "file": "Qwen3.5-2B-Q4_K_M.gguf",
               "url": "https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/main/Qwen3.5-2B-Q4_K_M.gguf",
               "sha256": "aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223",
               "size": 1_280_835_840, "min_ram_gb": 0.0},
}
ALIAS = "tars-local"
PORT = 18765
CTX = 8192
_WEAK_GPU = re.compile(r"intel\(r\) (uhd|hd|iris)|\buhd graphics\b|iris xe|radeon\(tm\) graphics|"
                       r"radeon graphics|microsoft basic|llvmpipe|swiftshader", re.I)


def folder():
    return Path(os.getenv("TARS_DATA_DIR", str(Path.home() / ".tars"))) / "cerebro"


def server_exe(base=None):
    return (base or folder()) / "llama" / ("llama-server.exe" if IS_WINDOWS else "llama-server")


def choose_model(ram_gb=None):
    """El 4B si hay RAM para él; si no, el 2B (más tonto pero cabe)."""
    if ram_gb is None:
        try:
            import psutil
            ram_gb = psutil.virtual_memory().total / 2**30
        except Exception:
            ram_gb = 8.0
    return "normal" if ram_gb >= MODELS["normal"]["min_ram_gb"] else "ligero"


def installed(key=None, base=None):
    """¿Está todo descargado y verificado? Devuelve la clave del modelo instalado o None."""
    base = base or folder()
    if not server_exe(base).exists():
        return None
    for k in ([key] if key else ["normal", "ligero"]):
        if k in MODELS and (base / (MODELS[k]["file"] + ".ok")).exists() and (base / MODELS[k]["file"]).exists():
            return k
    return None


def download_size(key):
    return ENGINE["size"] + MODELS[key]["size"]


# ---------------------------------------------------------------- descarga
class Cancelled(Exception):
    pass


def _sha256(path, cancel=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            chunk = f.read(4 << 20)
            if not chunk:
                return h.hexdigest()
            h.update(chunk)


def fetch(url, dest, sha256, on_bytes=None, cancel=None, opener=urllib.request.urlopen, chunk=1 << 20):
    """Descarga con reanudación (si se cortó, sigue donde iba) y comprueba la huella. Deja «dest.ok»."""
    dest = Path(dest)
    ok_mark = dest.with_name(dest.name + ".ok")
    if ok_mark.exists() and dest.exists():
        return dest
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    req = urllib.request.Request(url, headers={"User-Agent": "TARS-OS", **({"Range": f"bytes={have}-"} if have else {})})
    with opener(req, timeout=30) as resp:
        if have and getattr(resp, "status", 200) != 206:     # el servidor no reanuda: desde cero
            have = 0
        with open(part, "ab" if have else "wb") as f:
            if on_bytes:
                on_bytes(have)
            while True:
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                block = resp.read(chunk)
                if not block:
                    break
                f.write(block)
                if on_bytes:
                    on_bytes(len(block))
    got = _sha256(part, cancel)
    if got != sha256:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"La descarga de {dest.name} llegó dañada (huella distinta). Vuelve a intentarlo.")
    part.replace(dest)
    ok_mark.write_text(sha256, encoding="utf-8")
    return dest


def install(key=None, on_progress=None, cancel=None, base=None, opener=urllib.request.urlopen):
    """Descarga motor + modelo. on_progress(bytes_hechos, bytes_totales, texto). Devuelve la clave del modelo."""
    base = base or folder()
    base.mkdir(parents=True, exist_ok=True)
    key = key or choose_model()
    total = download_size(key)
    done = [0]
    last = [0.0]

    def bump(n, what):
        done[0] += n
        now = time.monotonic()
        if on_progress and (now - last[0] > 0.25 or done[0] >= total):
            last[0] = now
            on_progress(min(done[0], total), total, what)
    if not server_exe(base).exists():
        z = fetch(ENGINE["url"], base / "llama-vulkan.zip", ENGINE["sha256"],
                  lambda n: bump(n, "motor (llama.cpp)"), cancel, opener)
        tmp = base / "llama.tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        with zipfile.ZipFile(z) as zf:
            for m in zf.infolist():                      # nada fuera de la carpeta (rutas con «..»)
                target = (tmp / m.filename).resolve()
                if not str(target).startswith(str(tmp.resolve())):
                    raise RuntimeError("El motor descargado tiene rutas extrañas; no lo instalo.")
            zf.extractall(tmp)
        inner = next((p.parent for p in tmp.rglob("llama-server*") if p.is_file()), tmp)
        shutil.rmtree(base / "llama", ignore_errors=True)
        shutil.move(str(inner), str(base / "llama"))
        shutil.rmtree(tmp, ignore_errors=True)
        z.unlink(missing_ok=True)
    else:
        done[0] += ENGINE["size"]
    m = MODELS[key]
    fetch(m["url"], base / m["file"], m["sha256"], lambda n: bump(n, f"modelo {m['name']}"), cancel, opener)
    if on_progress:
        on_progress(total, total, "listo")
    return key


def uninstall(base=None):
    shutil.rmtree(base or folder(), ignore_errors=True)


# ---------------------------------------------------------------- servidor
def pick_device(listing):
    """De la salida de «llama-server --list-devices», la gráfica dedicada con más memoria (≥3,5 GB), o None
    (= usar el procesador). Las integradas (Intel UHD/Iris, Radeon integradas) van más lentas que la CPU."""
    best, best_mb = None, 0
    for line in str(listing or "").splitlines():
        m = re.match(r"\s*(Vulkan\d+|CUDA\d+|ROCm\d+):\s*(.+?)\s*\((\d+)\s*MiB", line)
        if not m or _WEAK_GPU.search(m.group(2)):
            continue
        mb = int(m.group(3))
        if mb >= 3500 and mb > best_mb:
            best, best_mb = m.group(1), mb
    return best


def server_args(model_path, port, device):
    args = [str(server_exe()), "-m", str(model_path), "--host", "127.0.0.1", "--port", str(port), "-a", ALIAS,
            "--reasoning", "off", "--no-webui", "-c", str(CTX), "-np", "1"]
    args += ["-dev", device, "-ngl", "99"] if device else ["-dev", "none", "-ngl", "0"]
    return args


def free_port(preferred=PORT):
    for port in (preferred, 0):
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", port))
            return s.getsockname()[1]
        except OSError:
            continue
        finally:
            s.close()
    return preferred


def kill_stale(base=None):
    """Si TARS se cerró de golpe, su llama-server pudo quedar vivo (~3 GB de RAM). Cierra solo los de NUESTRA
    carpeta (nunca un llama.cpp tuyo de otro sitio). Devuelve cuántos cerró."""
    try:
        import psutil
    except Exception:
        return 0
    exe = str(server_exe(base).resolve()).lower()
    n = 0
    for p in psutil.process_iter(["exe", "name"]):
        try:
            if (p.info.get("exe") or "").lower() == exe:
                p.terminate()
                p.wait(5)
                n += 1
        except Exception:
            continue
    if n:
        LOGGER.info("Cerebro local: cerrados %s servidores que quedaron de antes", n)
    return n


class LocalServer:
    """El proceso llama-server. start() bloquea hasta que responde (o falla): llámalo en un hilo."""

    def __init__(self, key, base=None, popen=subprocess.Popen, run=subprocess.run):
        self.key, self.base = key, base or folder()
        self.popen, self.run = popen, run
        self.proc = None
        self.port = None
        self.device = None
        self.log_path = self.base / "servidor.log"
        self._lock = threading.Lock()

    @property
    def base_url(self):
        return f"http://127.0.0.1:{self.port}/v1" if self.port else ""

    def _flags(self):
        return {"creationflags": 0x08000000} if IS_WINDOWS else {}     # sin ventana de consola

    def detect_device(self):
        try:
            out = self.run([str(server_exe(self.base)), "--list-devices"], capture_output=True, text=True,
                           timeout=30, errors="replace", **self._flags())
            return pick_device((out.stdout or "") + (out.stderr or ""))
        except Exception:
            LOGGER.exception("No pude listar las gráficas; uso el procesador")
            return None

    def start(self, timeout=180, on_status=None):
        """Devuelve (ok, mensaje)."""
        with self._lock:
            if self.proc is not None and self.proc.poll() is None:
                return True, "ya estaba en marcha"
            model = self.base / MODELS[self.key]["file"]
            if not installed(self.key, self.base):
                return False, "El cerebro local no está descargado."
            kill_stale(self.base)
            self.device = self.detect_device()
            for device in ([self.device, None] if self.device else [None]):   # si la gráfica falla, CPU
                self.port = free_port()
                if on_status:
                    on_status(f"Arrancando el cerebro local ({'gráfica' if device else 'procesador'})…")
                with open(self.log_path, "w", encoding="utf-8", errors="replace") as log:   # el hijo tiene su copia
                    self.proc = self.popen(server_args(model, self.port, device), stdout=log,
                                           stderr=subprocess.STDOUT, cwd=str(server_exe(self.base).parent),
                                           **self._flags())
                t0 = time.monotonic()
                while time.monotonic() - t0 < timeout:
                    if self.proc.poll() is not None:
                        break
                    if self.healthy():
                        self.device = device
                        return True, ("listo en la gráfica" if device else "listo en el procesador")
                    time.sleep(0.4)
                self.stop()
            return False, "El cerebro local no arrancó (mira ~/.tars/cerebro/servidor.log)."

    def healthy(self):
        if not self.port:
            return False
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2) as r:
                return json.loads(r.read().decode() or "{}").get("status") == "ok"
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def stop(self):
        p, self.proc = self.proc, None
        if p is None:
            return
        try:
            p.terminate()
            p.wait(timeout=8)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass
