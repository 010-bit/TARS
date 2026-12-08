"""TARS · sistema: telemetría, modo juego, rendimiento de juegos y recordatorios de autocuidado.

Todo corre en UN hilo de fondo que publica una "foto" del estado cada segundo; la interfaz
solo la lee (sin bloquear). Nada de esto toca los juegos: solo se leen datos del sistema.

Opcionales:
  • GPU NVIDIA:  python -m pip install nvidia-ml-py
  • FPS de juegos: PresentMon (https://github.com/GameTechDev/PresentMon). Indica la ruta del
    .exe en ⚙ AJUSTES → RENDIMIENTO. Necesita permisos de administrador o pertenecer al grupo
    "Usuarios del registro de rendimiento" de Windows.
"""
from __future__ import annotations

import collections
import csv
import json
import logging
import os
import random
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta

import psutil

LOGGER = logging.getLogger("tars.sistema")
IS_WINDOWS = sys.platform.startswith("win")

DEFAULT_GAME_PROCESSES = [
    # Lista orientativa; se puede editar en ⚙ AJUSTES → RENDIMIENTO.
    "valorant-win64-shipping.exe", "cs2.exe", "fortnite*.exe", "r5apex.exe", "overwatch.exe",
    "leagueoflegends.exe", "dota2.exe", "gta5.exe", "rdr2.exe", "eldenring.exe",
    "cyberpunk2077.exe", "minecraft*.exe", "rocketleague.exe", "witcher3.exe",
]
SHELL_PROCESSES = {"explorer.exe", "searchhost.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe",
                   "lockapp.exe", "textinputhost.exe", "applicationframehost.exe", "dwm.exe"}
# Apps que se ponen a pantalla completa un momento y NO son juegos (capturas, recortes, superposiciones).
NOT_GAMES = {"sleekshot.exe", "snippingtool.exe", "screenclippinghost.exe", "sharex.exe", "lightshot.exe",
             "greenshot.exe", "screensketch.exe", "obs64.exe", "tars.exe", "python.exe", "pythonw.exe",
             "powertoys.screenruler.exe", "powertoys.colorpickerui.exe", "flameshot.exe", "picpick.exe"}
FULLSCREEN_GRACE_S = 6.0           # «pantalla completa» solo cuenta como juego si dura esto


# ==================== VENTANA EN PRIMER PLANO / INACTIVIDAD (Windows) ====================
if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _kernel32 = ctypes.windll.kernel32

    class _LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    class _MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    def idle_seconds():
        """Segundos desde la última pulsación de tecla o movimiento de ratón."""
        info = _LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        if not _user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        return max(0.0, (_kernel32.GetTickCount() - info.dwTime) / 1000.0)

    def foreground_fullscreen():
        """(pid, es_pantalla_completa) de la ventana activa."""
        hwnd = _user32.GetForegroundWindow()
        if not hwnd or hwnd in (_user32.GetDesktopWindow(), _user32.GetShellWindow()):
            return None, False
        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        rect = wintypes.RECT()
        if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return pid.value, False
        mon = _user32.MonitorFromWindow(hwnd, 2)          # MONITOR_DEFAULTTONEAREST
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(_MONITORINFO)
        if not _user32.GetMonitorInfoW(mon, ctypes.byref(mi)):
            return pid.value, False
        m = mi.rcMonitor
        full = rect.left <= m.left and rect.top <= m.top and rect.right >= m.right and rect.bottom >= m.bottom
        if full:
            # Una ventana MAXIMIZADA (navegador, VS Code…) también ocupa el monitor, pero no es
            # un juego: los juegos en pantalla completa no están «maximizados» ni tienen barra
            # de título. Antes esto ponía TARS en modo juego sin motivo y apagaba los fondos.
            WS_CAPTION = 0x00C00000
            style = _user32.GetWindowLongW(hwnd, -16)
            if _user32.IsZoomed(hwnd) or (style & WS_CAPTION) == WS_CAPTION:
                full = False
        return pid.value, full
    def foreground_window():
        """Ventana activa: pid, título, rectángulo, monitor y si ocupa la pantalla completa
        (sin barra de título ni maximizada). None si no hay ninguna útil."""
        hwnd = _user32.GetForegroundWindow()
        if not hwnd or hwnd in (_user32.GetDesktopWindow(), _user32.GetShellWindow()):
            return None
        pid, full = foreground_fullscreen()
        rect = wintypes.RECT()
        _user32.GetWindowRect(hwnd, ctypes.byref(rect))
        info = _monitor_info(_user32.MonitorFromWindow(hwnd, 2)) or {}
        n = _user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        _user32.GetWindowTextW(hwnd, buf, n + 1)
        return {"hwnd": int(hwnd), "pid": pid, "title": buf.value, "full": full,
                "rect": (rect.left, rect.top, rect.right, rect.bottom),
                "monitor": info.get("device"), "monitor_rect": info.get("rect")}

    def keep_on_top(hwnd):
        """Vuelve a poner una ventana encima de todo SIN activarla (los juegos en «ventana sin
        bordes» a veces se colocan por encima de las demás ventanas «siempre visibles»)."""
        try:
            HWND_TOPMOST, flags = -1, 0x0001 | 0x0002 | 0x0010 | 0x0200   # NOSIZE|NOMOVE|NOACTIVATE|NOOWNERZORDER
            return bool(_user32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(HWND_TOPMOST), 0, 0, 0, 0, flags))
        except Exception:
            return False

    def foreground_title():
        """Título de la ventana activa (por ejemplo «Documento - Word»)."""
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return ""
        n = _user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        _user32.GetWindowTextW(hwnd, buf, n + 1)
        return buf.value
    class _MONITORINFOEX(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD), ("szDevice", wintypes.WCHAR * 32)]

    _WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _MONENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                      ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    try:
        _dwmapi = ctypes.windll.dwmapi
    except OSError:
        _dwmapi = None

    def _monitor_info(hmon):
        mi = _MONITORINFOEX()
        mi.cbSize = ctypes.sizeof(_MONITORINFOEX)
        if not _user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            return None
        r = mi.rcMonitor
        return {"device": mi.szDevice, "rect": (r.left, r.top, r.right, r.bottom), "primary": bool(mi.dwFlags & 1)}

    def list_monitors():
        """Monitores con su nombre de dispositivo (\\.\\DISPLAY1) y su rectángulo en píxeles reales."""
        out = []

        def cb(hmon, _hdc, _rect, _lp):
            info = _monitor_info(hmon)
            if info:
                out.append(info)
            return True
        _user32.EnumDisplayMonitors(None, None, _MONENUMPROC(cb), 0)
        return out

    def list_windows(exclude_pid=None, limit=30):
        """Ventanas visibles con título, de la más cercana a la más lejana (orden Z).
        Solo lee títulos y posiciones; no toca las ventanas."""
        out = []

        def cb(hwnd, _lp):
            if len(out) >= limit:
                return False
            if not _user32.IsWindowVisible(hwnd) or _user32.IsIconic(hwnd):
                return True
            n = _user32.GetWindowTextLengthW(hwnd)
            if n <= 0:
                return True
            buf = ctypes.create_unicode_buffer(n + 1)
            _user32.GetWindowTextW(hwnd, buf, n + 1)
            title = buf.value.strip()
            pid = wintypes.DWORD()
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if not title or (exclude_pid and pid.value == exclude_pid) or title == "Program Manager":
                return True
            if _dwmapi is not None:
                cloaked = ctypes.c_int(0)
                _dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
                if cloaked.value:                      # ventanas UWP ocultas («fantasma»)
                    return True
            rect = wintypes.RECT()
            ok = _dwmapi is not None and _dwmapi.DwmGetWindowAttribute(
                hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)) == 0    # borde visible real
            if not ok and not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                return True
            if rect.right - rect.left < 120 or rect.bottom - rect.top < 80:
                return True
            try:
                pname = psutil.Process(pid.value).name()
            except (psutil.Error, OSError):
                pname = ""
            if pname.lower() in SHELL_PROCESSES or pname.lower() in OVERLAY_PROCESSES:
                return True
            mon = _monitor_info(_user32.MonitorFromWindow(hwnd, 2)) or {}
            out.append({"hwnd": int(hwnd or 0), "title": title, "process": pname,
                        "rect": (rect.left, rect.top, rect.right, rect.bottom),
                        "monitor": mon.get("device", ""), "monitor_rect": mon.get("rect")})
            return True
        _user32.EnumWindows(_WNDENUMPROC(cb), 0)
        return out
else:
    def idle_seconds():
        return 0.0

    def foreground_fullscreen():
        return None, False

    def foreground_title():
        return ""

    def foreground_window():
        return None

    def keep_on_top(hwnd):
        return False

    def list_monitors():
        return []

    def list_windows(exclude_pid=None, limit=30):
        return []


OVERLAY_PROCESSES = {"nvidia overlay.exe", "nvidia share.exe", "gamebar.exe", "gamebarftserver.exe",
                     "radeonsoftware.exe", "steamwebhelper.exe", "discordoverlay.exe"}


def match_screen(screens, device, mon_rect):
    """Índice de la pantalla de Qt que corresponde a un monitor de Windows.
    screens: [(nombre, (x, y, ancho, alto) lógicos, escala)]. Qt no siempre usa el nombre de
    dispositivo (p. ej. «LG TV» en vez de \\.\\DISPLAY2), así que si el nombre no coincide se
    elige por posición y tamaño reales."""
    for i, (name, _g, _d) in enumerate(screens):
        if device and name == device:
            return i
    if not mon_rect:
        return None
    ml, mt, mr, mb = mon_rect
    best, best_err = None, None
    for i, (_n, (x, y, w, h), dpr) in enumerate(screens):
        err = abs(x - ml) + abs(y - mt) + abs(w * dpr - (mr - ml)) + abs(h * dpr - (mb - mt))
        if best_err is None or err < best_err:
            best, best_err = i, err
    return best if best_err is not None and best_err < 64 else None


GPU_PREF_KEY = r"Software\Microsoft\DirectX\UserGpuPreferences"


def gpu_preference(exe=None):
    """¿Windows abre este programa con la tarjeta gráfica dedicada? (Configuración → Pantalla →
    Gráficos). Devuelve True, False o None si no se puede saber."""
    if not IS_WINDOWS:
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, GPU_PREF_KEY) as k:
            value, _ = winreg.QueryValueEx(k, exe or sys.executable)
        return "GpuPreference=2" in str(value)
    except OSError:
        return False


def set_gpu_preference(on, exe=None):
    """Pide a Windows la GPU dedicada (NVIDIA/AMD) para TARS en portátiles con dos gráficas.
    Es lo mismo que elegir «Alto rendimiento» en la configuración de gráficos. Se aplica al
    volver a abrir el programa. Devuelve True si se pudo guardar."""
    if not IS_WINDOWS:
        return False
    exe = exe or sys.executable
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, GPU_PREF_KEY) as k:
            if on:
                winreg.SetValueEx(k, exe, 0, winreg.REG_SZ, "GpuPreference=2;")
            else:
                try:
                    winreg.DeleteValue(k, exe)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        LOGGER.exception("No se pudo cambiar la preferencia de GPU")
        return False


def exclude_from_capture(hwnd):
    """Hace que la ventana de TARS NO salga en las capturas (Windows 10 2004 o posterior):
    así TARS puede mirar tu pantalla sin ocultarse ni parpadear. Devuelve True si funcionó."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        import ctypes
        WDA_EXCLUDEFROMCAPTURE = 0x11
        return bool(ctypes.windll.user32.SetWindowDisplayAffinity(ctypes.c_void_p(int(hwnd)), WDA_EXCLUDEFROMCAPTURE))
    except Exception:
        return False


WATCH_PRIVATE = ("keepass", "1password", "bitwarden", "lastpass", "dashlane", "contraseña", "password",
                 "banco", "bank", "banca", "paypal", "incógnito", "incognito", "inprivate", "privada",
                 "private browsing", "metamask", "wallet",
                 # reforzado en 1.8.1: más gestores, banca, 2FA, cripto e inicios de sesión
                 "proton pass", "nordpass", "enpass", "roboform", "keeper", "authenticator", "autenticador",
                 "2fa", "código de verificación", "verification code", "bancolombia", "davivienda", "nequi",
                 "daviplata", "bbva", "santander", "credenciales", "credential", "tarjeta de crédito",
                 "credit card", "seed phrase", "frase semilla", "recovery phrase", "ledger", "binance",
                 "coinbase", "tor browser", "iniciar sesión", "inicia sesión", "sign in", "log in", "login")


def is_private_window(win, extra=()):
    """Ventanas que TARS nunca mira (gestores de contraseñas, bancos, navegación privada…)."""
    text = f"{win.get('title', '')} {win.get('process', '')}".lower()
    return any(k.strip().lower() in text for k in (*WATCH_PRIVATE, *extra) if k.strip())


def crop_box(win_rect, mon_rect, pix_w, pix_h):
    """Recorte (x, y, ancho, alto) de una ventana dentro de la captura de SU monitor.
    win_rect y mon_rect van en píxeles reales del sistema; la captura puede tener otra escala.
    Devuelve None si la ventana no queda dentro de la imagen."""
    if not (win_rect and mon_rect) or pix_w <= 0 or pix_h <= 0:
        return None
    ml, mt, mr, mb = mon_rect
    if mr <= ml or mb <= mt:
        return None
    sx, sy = pix_w / (mr - ml), pix_h / (mb - mt)
    l, t, r, b = win_rect
    x0, y0 = max(0, int(round((l - ml) * sx))), max(0, int(round((t - mt) * sy)))
    x1, y1 = min(pix_w, int(round((r - ml) * sx))), min(pix_h, int(round((b - mt) * sy)))
    if x1 - x0 < 16 or y1 - y0 < 16:
        return None
    return x0, y0, x1 - x0, y1 - y0


def _match(name, patterns):
    import fnmatch
    n = (name or "").lower()
    return any(fnmatch.fnmatch(n, p.lower().strip()) for p in patterns if p.strip())


# ==================== GPU ====================
class GPUMonitor:
    """NVIDIA vía NVML (paquete nvidia-ml-py). Si no está disponible, devuelve None."""

    def __init__(self):
        self.ok = False
        self.name = ""
        try:
            import pynvml
            pynvml.nvmlInit()
            self._nv = pynvml
            self._h = pynvml.nvmlDeviceGetHandleByIndex(0)
            name = pynvml.nvmlDeviceGetName(self._h)
            self.name = name.decode() if isinstance(name, bytes) else str(name)
            self.ok = True
        except Exception:
            self._nv = None

    def read(self):
        if not self.ok:
            return None
        try:
            nv, h = self._nv, self._h
            util = nv.nvmlDeviceGetUtilizationRates(h).gpu
            mem = nv.nvmlDeviceGetMemoryInfo(h)
            temp = nv.nvmlDeviceGetTemperature(h, 0)
            return {"util": float(util), "vram_used": mem.used / 2**20, "vram_total": mem.total / 2**20,
                    "vram_pct": 100.0 * mem.used / max(1, mem.total), "temp": float(temp),
                    "name": self.name}
        except Exception:
            return None


# ==================== FPS DE JUEGOS (PresentMon) ====================
class FrameTelemetry:
    """Lee tiempos de fotograma con PresentMon (proceso externo, no toca el juego).

    Compatible con PresentMon 1.x (-flag, columna MsBetweenPresents) y 2.x (--flag, FrameTime)."""

    def __init__(self, exe_path):
        self.exe = exe_path
        self.proc = None
        self.samples = collections.deque()       # (instante, ms_por_fotograma)
        self.lock = threading.Lock()
        self.error = ""
        self.process_name = ""

    @staticmethod
    def available(exe_path):
        return bool(exe_path) and os.path.isfile(exe_path)

    def start(self, process_name):
        self.stop()
        self.process_name = process_name
        self.error = ""
        for flags in (["--process_name", process_name, "--output_stdout", "--stop_existing_session",
                       "--terminate_on_proc_exit", "--session_name", "TARS"],
                      ["-process_name", process_name, "-output_stdout", "-stop_existing_session",
                       "-terminate_on_proc_exit", "-session_name", "TARS"]):
            try:
                kw = {"creationflags": 0x08000000} if IS_WINDOWS else {}      # sin ventana de consola
                proc = subprocess.Popen([self.exe] + flags, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        text=True, bufsize=1, **kw)
            except OSError as exc:
                self.error = f"No se pudo iniciar PresentMon: {exc}"
                return False
            time.sleep(0.8)
            if proc.poll() is None:
                self.proc = proc
                threading.Thread(target=self._reader, args=(proc,), name="tars-presentmon", daemon=True).start()
                return True
            err = (proc.stderr.read() or "").strip().splitlines()
            self.error = err[-1] if err else "PresentMon terminó al iniciar (¿falta permiso de administrador?)"
        return False

    def _reader(self, proc):
        reader = csv.reader(proc.stdout)
        col = None
        for row in reader:
            if col is None:
                for name in ("MsBetweenPresents", "FrameTime", "MsBetweenDisplayChange"):
                    if name in row:
                        col = row.index(name)
                        break
                continue
            try:
                ms = float(row[col])
            except (ValueError, IndexError):
                continue
            if 0.2 < ms < 2000:
                with self.lock:
                    self.samples.append((time.monotonic(), ms))
                    cutoff = time.monotonic() - 60
                    while self.samples and self.samples[0][0] < cutoff:
                        self.samples.popleft()

    def stats(self, window=10.0):
        with self.lock:
            now = time.monotonic()
            ms = [m for t, m in self.samples if now - t <= window]
        if len(ms) < 10:
            return None
        ms_sorted = sorted(ms)
        p99 = ms_sorted[min(len(ms_sorted) - 1, int(len(ms_sorted) * 0.99))]
        med = statistics.median(ms)
        return {"fps": 1000.0 / (sum(ms) / len(ms)), "low1": 1000.0 / p99,
                "stutters": sum(1 for m in ms if m > med * 2.5), "frames": len(ms)}

    def stop(self):
        if self.proc is not None:
            try:
                self.proc.terminate()
            except OSError:
                pass
            self.proc = None
        with self.lock:
            self.samples.clear()


class PerformanceAnalyzer:
    """Detecta caídas de FPS respecto a la línea base y sugiere la causa probable."""
    COOLDOWN = 120.0

    def __init__(self):
        self.reset()

    def reset(self):
        self.history = collections.deque(maxlen=120)        # fps medio cada segundo
        self.last_alert = 0.0

    def feed(self, stats, snap, now=None):
        now = now or time.monotonic()
        if not stats:
            return None
        self.history.append(stats["fps"])
        if len(self.history) < 30:
            return None
        baseline = statistics.median(self.history)
        recent = list(self.history)[-5:]
        if baseline < 20 or statistics.mean(recent) > baseline * 0.75 or now - self.last_alert < self.COOLDOWN:
            return None
        self.last_alert = now
        return {"fps": statistics.mean(recent), "baseline": baseline, "low1": stats["low1"],
                "cause": probable_cause(snap)}


def probable_cause(snap):
    gpu = snap.get("gpu") or {}
    if gpu.get("temp", 0) >= 85:
        return f"la GPU está a {gpu['temp']:.0f} °C y puede estar bajando su frecuencia por temperatura"
    if gpu.get("vram_pct", 0) >= 93:
        return f"la memoria de vídeo está casi llena ({gpu['vram_pct']:.0f} %); baja la calidad de texturas"
    if snap.get("cpu", 0) >= 90:
        return f"la CPU está al {snap['cpu']:.0f} %: cuello de botella de procesador o procesos de fondo"
    if gpu.get("util", 0) >= 97:
        return "la GPU va al límite; baja la resolución o la calidad gráfica"
    if snap.get("ram", 0) >= 90:
        return f"la RAM está al {snap['ram']:.0f} %; cierra programas en segundo plano"
    return "no veo un componente saturado: puede ser una carga del juego, el disco o la red"


# ==================== MONITOR CENTRAL ====================
class SystemMonitor:
    """Un único hilo de telemetría. La UI llama a snapshot() cuando quiera (es barato)."""

    def __init__(self, get_config=lambda: {}):
        self.get_config = get_config
        self.lock = threading.Lock()
        self.proc = psutil.Process()
        self.proc.cpu_percent(None)
        self.ncpu = psutil.cpu_count() or 1
        self.gpu = GPUMonitor()
        self.frames = None
        self.analyzer = PerformanceAnalyzer()
        self.events = collections.deque(maxlen=50)   # alertas para la UI (acotadas)
        self._snap = {"cpu": 0.0, "ram": 0.0, "proc_cpu": 0.0, "proc_mb": 0.0, "proc_threads": 0,
                      "gpu": None, "game": None, "fullscreen": False, "idle": 0.0, "frame_stats": None}
        self._stop = threading.Event()
        self._game_scan = 0.0
        self._game_proc = None
        threading.Thread(target=self._run, name="tars-sistema", daemon=True).start()

    def snapshot(self):
        with self.lock:
            return dict(self._snap)

    def pop_events(self):
        out = []
        while self.events:
            out.append(self.events.popleft())
        return out

    def stop(self):
        self._stop.set()
        if self.frames:
            self.frames.stop()

    def _detect_game(self, cfg, now):
        """(juego, pantalla completa, info de la ventana si el juego está EN PRIMER PLANO)."""
        import tars_juegos
        names = list(cfg.get("game_processes") or DEFAULT_GAME_PROCESSES) + tars_juegos.KNOWN_PROCESSES
        fg = foreground_window()
        pid, full = (fg["pid"], fg["full"]) if fg else (None, False)
        game, info = None, None
        if pid and pid != os.getpid():
            try:
                pname = psutil.Process(pid).name()
            except (psutil.Error, OSError):
                pname = ""
            low = pname.lower()
            known = tars_juegos.identify(low, fg.get("title", "")) != "generic"
            # Pantalla completa sin ser un juego conocido: solo si dura unos segundos (una captura de
            # pantalla o un recorte no activan el modo juego) y no es una app de las que no son juegos.
            full_game = False
            if cfg.get("detect_fullscreen", True) and full and low not in SHELL_PROCESSES and low not in NOT_GAMES:
                since = getattr(self, "_full_since", None)
                if not since or since[0] != pid:
                    self._full_since = (pid, now)
                full_game = now - self._full_since[1] >= FULLSCREEN_GRACE_S
            else:
                self._full_since = None
            if known or _match(low, names) or full_game:
                game = pname
                info = dict(fg, process=pname, profile=tars_juegos.identify(low, fg.get("title", "")))
        if game is None and now - self._game_scan > 10:          # juegos sin foco (cada 10 s)
            self._game_scan = now
            self._game_proc = None
            for p in psutil.process_iter(["name"]):
                if _match(p.info.get("name"), names):
                    self._game_proc = p.info["name"]
                    break
        return game or self._game_proc, full, info

    def _run(self):
        tick = 0
        while not self._stop.wait(1.0):
            tick += 1
            cfg = self.get_config() or {}
            now = time.monotonic()
            t_wall, t_cpu = time.perf_counter(), time.thread_time()
            try:
                snap = {"cpu": psutil.cpu_percent(None), "ram": psutil.virtual_memory().percent}
                with self.proc.oneshot():
                    snap["proc_cpu"] = self.proc.cpu_percent(None) / self.ncpu
                    snap["proc_mb"] = self.proc.memory_info().rss / 2**20
                    snap["proc_threads"] = self.proc.num_threads()
                snap["gpu"] = self.gpu.read() if tick % 2 == 0 else self._snap.get("gpu")
                if cfg.get("game_mode", "auto") != "off":
                    # la ventana activa se mira cada segundo (barato); los procesos, cada 10 s
                    game, full, info = self._detect_game(cfg, now)
                    snap["game"], snap["fullscreen"], snap["game_fg"] = game, full, info
                else:
                    snap["game"], snap["fullscreen"], snap["game_fg"] = None, False, None
                if cfg.get("game_mode") == "on":
                    snap["game"] = snap["game"] or "manual"
                snap["idle"] = idle_seconds()
                self._update_frames(cfg, snap)
                # lo que cuesta la PROPIA telemetría (para comprobar que no molesta en partida)
                snap["telemetry_ms"] = (time.perf_counter() - t_wall) * 1000.0
                snap["telemetry_cpu_ms"] = (time.thread_time() - t_cpu) * 1000.0
            except Exception:
                LOGGER.exception("Fallo leyendo la telemetría")
                continue
            with self.lock:
                self._snap.update(snap)

    def _update_frames(self, cfg, snap):
        exe = cfg.get("presentmon_path", "")
        game = snap.get("game")
        if not (game and game != "manual" and FrameTelemetry.available(exe)):
            if self.frames:
                self.frames.stop()
                self.frames = None
                self.analyzer.reset()
            snap["frame_stats"] = None
            return
        if self.frames is None or self.frames.process_name != game:
            self.frames = FrameTelemetry(exe)
            if not self.frames.start(game):
                self.events.append(("perf_error", self.frames.error))
                self.frames = None
                return
        stats = self.frames.stats()
        snap["frame_stats"] = stats
        alert = self.analyzer.feed(stats, snap)
        if alert:
            self.events.append(("perf_drop", dict(alert, game=game)))


# ==================== DIAGNÓSTICO EXPORTABLE ====================
DIAG_PACKAGES = ("PyQt6", "openai", "psutil", "numpy", "keyring", "kokoro", "faster-whisper",
                 "sounddevice", "bleak", "nvidia-ml-py", "torch")


def _pkg_version(name):
    try:
        from importlib import metadata
        return metadata.version(name)
    except Exception:
        return None


def diagnostic_report(settings=None, extra_lines=None):
    """Informe para reportar fallos. INCLUYE versiones, hardware y qué funciones están activas.
    NO incluye: clave, URL ni modelo del servidor, conversaciones, memorias, capturas ni
    direcciones de las luces. Todo pasa además por tars_cerebro.redact()."""
    import platform
    import tars_cerebro as cerebro
    settings = settings if isinstance(settings, dict) else cerebro.load_settings()
    sec = lambda k: settings.get(k) if isinstance(settings.get(k), dict) else {}
    L = [f"TARS OS {cerebro.VERSION} — diagnóstico {datetime.now():%Y-%m-%d %H:%M}",
         "(sin claves, sin dirección del servidor, sin conversaciones ni capturas)", "",
         "[Sistema]",
         f"  SO: {platform.platform()}",
         f"  Python: {sys.version.split()[0]} ({platform.architecture()[0]}) {'venv' if sys.prefix != sys.base_prefix else 'sistema'}"]
    try:
        vm = psutil.virtual_memory()
        L.append(f"  CPU: {platform.processor() or '?'} · {psutil.cpu_count(logical=False)} núcleos / "
                 f"{psutil.cpu_count()} hilos · RAM {vm.total / 2**30:.1f} GB")
    except Exception:
        pass
    gpu = GPUMonitor()
    if gpu.ok:
        drv = ""
        try:
            d = gpu._nv.nvmlSystemGetDriverVersion()
            drv = f" · driver {d.decode() if isinstance(d, bytes) else d}"
        except Exception:
            pass
        L.append(f"  GPU: {gpu.name}{drv}")
    else:
        L.append("  GPU: sin lectura (solo NVIDIA con nvidia-ml-py)")
    L += ["", "[Paquetes]"]
    for name in DIAG_PACKAGES:
        v = _pkg_version(name)
        L.append(f"  {name:<15} {v or '— no instalado'}")
    L += ["", "[TARS]",
          f"  Conexión configurada: {'sí' if cerebro.connection_configured() else 'no'}"
          f" · clave {'presente' if cerebro.API_KEY else 'vacía'} ({cerebro.key_storage_label()})",
          f"  Perfil: {settings.get('profile')} · tema: {settings.get('theme')} · vista cómoda: {settings.get('comfort')}",
          f"  Voz: {'sí' if settings.get('voice') else 'no'} · motor {settings.get('tts_engine')} · "
          f"voz {settings.get('kokoro_voice')}",
          f"  Micrófono: {'sí' if sec('mic').get('enabled', True) else 'no'} · modelo {sec('mic').get('model', 'small')}",
          f"  Pantalla: {'permitida' if settings.get('allow_screen', True) else 'desactivada'}",
          f"  Rendimiento: {sec('performance').get('fps', 60)} FPS · modo juego {sec('performance').get('game_mode', 'auto')}"
          f" · PresentMon {'configurado' if sec('performance').get('presentmon_path') else 'no'}"]
    devs = [d for d in sec("lights").get("devices", []) if isinstance(d, dict)]
    kinds = collections.Counter(d.get("type", "?") for d in devs)
    L.append(f"  Luces: {'activadas' if sec('lights').get('enabled') else 'desactivadas'} · "
             + (", ".join(f"{k}×{n}" for k, n in kinds.items()) or "sin dispositivos"))
    try:
        hist = json.loads(cerebro.HISTORY_FILE.read_text(encoding="utf-8"))
        convs = hist.get("conversations", {}) if isinstance(hist, dict) else {}
        L.append(f"  Conversaciones guardadas: {len(convs)} (contenido no incluido)")
    except Exception:
        pass
    if extra_lines:
        L += ["", "[Interfaz]"] + [f"  {x}" for x in extra_lines]
    errors = []
    try:
        for line in (cerebro.DATA_DIR / "tars.log").read_text(encoding="utf-8", errors="replace").splitlines()[-400:]:
            if " ERROR " in line or " CRITICAL " in line:
                errors.append("  " + line[:200])
    except OSError:
        pass
    L += ["", "[Últimos errores del registro]"] + (errors[-15:] or ["  (ninguno)"])
    return cerebro.redact("\n".join(L))


def export_diagnostic(settings=None, extra_lines=None):
    """Escribe el informe en ~/.tars/diagnostico-FECHA.txt. Devuelve (ruta o None, texto)."""
    import tars_cerebro as cerebro
    text = diagnostic_report(settings, extra_lines)
    try:
        cerebro.DATA_DIR.mkdir(parents=True, exist_ok=True)
        path = cerebro.DATA_DIR / f"diagnostico-{datetime.now():%Y%m%d-%H%M%S}.txt"
        path.write_text(text, encoding="utf-8")
        return path, text
    except OSError:
        return None, text


# ==================== MEDICIÓN DE RENDIMIENTO (Ctrl+F3) ====================
class PerfRecorder:
    """Graba una muestra por segundo y la etiqueta con el modo (reposo, conversación, voz,
    juego…). Al parar, guarda un CSV en ~/.tars/ y devuelve un resumen por modo: así se ve
    con datos si TARS, su telemetría o la voz consumen algo apreciable durante una partida."""
    FIELDS = ("t", "modo", "cpu_tars", "ram_tars_mb", "hilos", "cpu_sistema", "ram_sistema",
              "gpu", "fps_tars", "pintado_ms", "telemetria_ms", "telemetria_cpu_ms", "latencia_ms",
              "fps_juego")

    def __init__(self, folder):
        self.folder = folder
        self.rows = []
        self.started = None
        self.path = None

    @property
    def active(self):
        return self.started is not None

    def start(self):
        self.rows = []
        self.started = time.time()
        return True

    @staticmethod
    def mode_for(state, game, voice_busy, request_active):
        base = "juego" if game else ("conversación" if request_active or state in ("thinking", "listening")
                                     else "reposo")
        return base + (" + voz" if voice_busy else "")

    def sample(self, snap, mode, fps_tars=0.0, paint_ms=0.0, latency=0):
        if not self.active:
            return
        if self.rows and time.time() - self.rows[-1]["t"] < 0.95:      # una por segundo
            return
        g = snap.get("gpu") or {}
        fs = snap.get("frame_stats") or {}
        self.rows.append({"t": time.time(), "modo": mode, "cpu_tars": snap.get("proc_cpu", 0.0),
                          "ram_tars_mb": snap.get("proc_mb", 0.0), "hilos": snap.get("proc_threads", 0),
                          "cpu_sistema": snap.get("cpu", 0.0), "ram_sistema": snap.get("ram", 0.0),
                          "gpu": g.get("util", ""), "fps_tars": fps_tars, "pintado_ms": paint_ms,
                          "telemetria_ms": snap.get("telemetry_ms", 0.0),
                          "telemetria_cpu_ms": snap.get("telemetry_cpu_ms", 0.0),
                          "latencia_ms": latency, "fps_juego": fs.get("fps", "")})

    def stop(self):
        """Devuelve (ruta_csv, resumen) y deja de grabar."""
        rows, self.started = self.rows, None
        if not rows:
            return None, {}
        path = None
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            path = self.folder / f"rendimiento-{datetime.now():%Y%m%d-%H%M%S}.csv"
            with open(path, "w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=self.FIELDS)
                w.writeheader()
                for r in rows:
                    w.writerow(dict(r, t=datetime.fromtimestamp(r["t"]).isoformat(timespec="seconds")))
        except OSError:
            LOGGER.exception("No se pudo guardar el CSV de rendimiento")
            path = None
        self.path = path
        return path, self.summary(rows)

    @staticmethod
    def summary(rows):
        out = {}
        for mode in dict.fromkeys(r["modo"] for r in rows):
            rs = [r for r in rows if r["modo"] == mode]
            avg = lambda k: statistics.fmean(float(r[k]) for r in rs)
            out[mode] = {"segundos": len(rs), "cpu_tars": avg("cpu_tars"),
                         "cpu_tars_max": max(float(r["cpu_tars"]) for r in rs),
                         "ram_tars_mb": avg("ram_tars_mb"), "telemetria_cpu_ms": avg("telemetria_cpu_ms"),
                         "pintado_ms": avg("pintado_ms"), "fps_tars": avg("fps_tars"),
                         "latencia_ms": max(int(r["latencia_ms"] or 0) for r in rs)}
        return out

    @staticmethod
    def describe(summary):
        lines = []
        for mode, v in summary.items():
            lines.append(f"{mode} ({v['segundos']} s): CPU de TARS {v['cpu_tars']:.1f} % (máx. {v['cpu_tars_max']:.1f} %), "
                         f"RAM {v['ram_tars_mb']:.0f} MB, {v['fps_tars']:.0f} FPS de animación, "
                         f"pintado {v['pintado_ms']:.1f} ms, telemetría {v['telemetria_cpu_ms']:.1f} ms de CPU/s, "
                         f"latencia del modelo {v['latencia_ms']} ms")
        return lines


# ==================== CONTEXTO PARA EL MODELO ====================
import re as _re

SYSTEM_WORDS = _re.compile(
    r"\b(cpu|procesador|ram|memoria ram|gpu|gr[aá]fica|vram|temperatura|fps|rendimiento|lento|lag|"
    r"tirones?|disco|almacenamiento|bater[ií]a|procesos?|programas?|consum\w*|uso|pc|equipo|"
    r"ordenador|computadora|sistema|ventana|abierto|juego|jugando)\b", _re.I)
SCREEN_WORDS = _re.compile(
    r"\b(mira|mirar|ve|ves|ver|lee|leer|analiza|analizar|revisa|revisar|qu[eé] hay|describe|captura)\b"
    r".{0,40}\b(pantalla|ventana|monitor|escritorio)\b|\bpantallazo\b|\bcaptura de pantalla\b", _re.I)


def wants_system_detail(text):
    return bool(SYSTEM_WORDS.search(text or ""))


def wants_screen(text):
    return bool(SCREEN_WORDS.search(text or ""))


def _fmt_gb(b):
    return f"{b / 2**30:.1f} GB"


def top_processes(n=6, sample=0.4):
    """Procesos que más CPU y RAM usan ahora mismo (muestra de ~0,4 s)."""
    procs = []
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            p.cpu_percent(None)
            procs.append(p)
        except (psutil.Error, OSError):
            pass
    time.sleep(sample)
    ncpu = psutil.cpu_count() or 1
    rows = {}
    for p in procs:
        try:
            name = p.info.get("name") or "?"
            if name.lower() in ("system idle process", "idle"):
                continue
            cpu = p.cpu_percent(None) / ncpu
            mem = (p.info.get("memory_info").rss if p.info.get("memory_info") else 0)
        except (psutil.Error, OSError):
            continue
        r = rows.setdefault(name, [0.0, 0, 0])          # agrupar por nombre (chrome.exe ×20)
        r[0] += cpu
        r[1] += mem
        r[2] += 1
    by_cpu = sorted(rows.items(), key=lambda kv: kv[1][0], reverse=True)[:n]
    by_ram = sorted(rows.items(), key=lambda kv: kv[1][1], reverse=True)[:n]
    fmt = lambda name, r: f"{name}{f' ×{r[2]}' if r[2] > 1 else ''}"
    return ([f"{fmt(k, r)} {r[0]:.0f}%" for k, r in by_cpu],
            [f"{fmt(k, r)} {r[1] / 2**20:.0f} MB" for k, r in by_ram])


def system_context(snap, detailed=False, lights=None, screen_attached=False, screen_allowed=False,
                   screen_declined=False, watching=False):
    """Texto que se añade al prompt de sistema en CADA mensaje: qué puede hacer TARS en este
    PC y la telemetría en vivo. Sin esto el modelo responde «no tengo acceso a tu equipo»."""
    snap = snap or {}
    now = datetime.now()
    L = ["CONTEXTO DEL EQUIPO (datos reales leídos ahora mismo por TARS OS en el PC del usuario; "
         "tú formas parte de esa aplicación):",
         f"- Fecha y hora local: {('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')[now.weekday()]} "
         f"{now:%d/%m/%Y %H:%M}."]
    try:
        vm = psutil.virtual_memory()
        L.append(f"- CPU total {snap.get('cpu', psutil.cpu_percent(None)):.0f}% "
                 f"({psutil.cpu_count(logical=False) or '?'} núcleos / {psutil.cpu_count() or '?'} hilos). "
                 f"RAM {vm.percent:.0f}% ({_fmt_gb(vm.used)} de {_fmt_gb(vm.total)}).")
    except Exception:
        pass
    g = snap.get("gpu")
    if g:
        L.append(f"- GPU {g.get('name', '')}: {g['util']:.0f}% de uso, {g['temp']:.0f} °C, "
                 f"VRAM {g['vram_used'] / 1024:.1f}/{g['vram_total'] / 1024:.1f} GB.".replace("GPU :", "GPU:"))
    else:
        L.append("- GPU: sin lectura (solo NVIDIA con nvidia-ml-py instalado).")
    L.append(f"- TARS OS usa {snap.get('proc_cpu', 0):.1f}% de CPU y {snap.get('proc_mb', 0):.0f} MB de RAM.")
    if snap.get("game"):
        fs = snap.get("frame_stats")
        extra = (f" — {fs['fps']:.0f} FPS medios, 1% bajo {fs['low1']:.0f}, {fs['stutters']} tirones"
                 if fs else " (FPS no disponibles: requiere PresentMon)")
        L.append(f"- Juego detectado: {snap['game']}{extra}.")
    idle = snap.get("idle") or 0
    if idle > 120:
        L.append(f"- El usuario lleva {idle / 60:.0f} min sin tocar teclado ni ratón.")
    if detailed:
        try:
            title = foreground_title()
            if title:
                L.append(f"- Ventana activa: «{title[:120]}».")
        except Exception:
            pass
        try:
            by_cpu, by_ram = top_processes()
            L.append("- Procesos con más CPU: " + ", ".join(by_cpu) + ".")
            L.append("- Procesos con más RAM: " + ", ".join(by_ram) + ".")
        except Exception:
            LOGGER.info("No se pudieron listar los procesos", exc_info=True)
        try:
            disks = []
            for part in psutil.disk_partitions(all=False):
                if "cdrom" in part.opts or not part.fstype:
                    continue
                u = psutil.disk_usage(part.mountpoint)
                disks.append(f"{part.mountpoint} {u.percent:.0f}% usado ({_fmt_gb(u.free)} libres)")
            if disks:
                L.append("- Discos: " + "; ".join(disks[:4]) + ".")
        except Exception:
            pass
        try:
            bat = psutil.sensors_battery()
            if bat:
                L.append(f"- Batería {bat.percent:.0f}%{' (cargando)' if bat.power_plugged else ''}.")
        except Exception:
            pass
        try:
            up = time.time() - psutil.boot_time()
            L.append(f"- Encendido desde hace {up / 3600:.1f} h.")
        except Exception:
            pass
    if lights is not None:
        L.append("- Luces: " + (("control activo. Escenas: " + ", ".join(lights) +
                                 ". El usuario las cambia escribiendo «activa el modo <escena>», "
                                 "«enciende/apaga las luces»; TARS OS lo ejecuta sin pasar por ti.")
                                if lights else "control desactivado (⚙ AJUSTES → LUCES)."))
    if watching and screen_attached:
        L.append("- VES LA PANTALLA DEL USUARIO de forma continua (él lo activó); se adjunta la de ahora mismo. "
                 "Úsala con naturalidad, como alguien que está a su lado: coméntala solo si viene al caso "
                 "y no la describas si no te lo piden. Tú (TARS) no sales en la imagen.")
    elif screen_declined:
        L.append("- El usuario pidió que miraras la pantalla pero decidió NO enviar la captura: responde sin "
                 "ella y no insistas en pedirla.")
    elif screen_attached:
        L.append("- Se adjunta una CAPTURA DE PANTALLA tomada ahora mismo (TARS se ocultó para no salir). "
                 "Descríbela o analízala según lo que pida el usuario.")
    elif screen_allowed:
        L.append("- Puedes ver la pantalla solo cuando el usuario lo pide explícitamente "
                 "(«mira mi pantalla», «analiza esta ventana»); en este mensaje no hay captura.")
    else:
        L.append("- Ver la pantalla está desactivado; si lo pide, dile que lo active en ⚙ AJUSTES → CONEXIÓN.")
    L.append("REGLAS: estás conectado y funcionando. Usa estos datos cuando vengan al caso y nunca digas "
             "que no tienes acceso al equipo, a la CPU o a la RAM, ni que no estás conectado, aunque lo "
             "hayas dicho antes en esta conversación (entonces no tenías los datos). Si te piden algo que "
             "no está en esta lista (por ejemplo, abrir programas o cerrar procesos), di que todavía no "
             "puedes hacerlo, sin inventar resultados.")
    return "\n".join(L)


# ==================== RECORDATORIOS DE AUTOCUIDADO ====================
REMINDER_TYPES = {         # "default": activado si el usuario aún no lo configuró
    "agua": {"label": "Beber agua", "minutes": 60, "default": True},
    "vista": {"label": "Descansar la vista (20-20-20)", "minutes": 20, "default": False},
    "moverse": {"label": "Levantarse y moverse", "minutes": 60, "default": True},
    "dormir": {"label": "Hora de dejar el PC", "time": "23:30", "default": False},
}

TEMPLATES = {
    "TARS": {
        "agua": ["Recordatorio de hidratación. Los humanos son 60 % agua; tú vas por debajo del objetivo.",
                 "Bebe agua. Mis sensores no lo miden, pero la estadística no te favorece."],
        "vista": ["Mira algo a seis metros durante veinte segundos. La pantalla no se va a ir a ninguna parte.",
                  "Descanso visual: veinte segundos lejos de la pantalla. Tus ojos no traen repuestos."],
        "moverse": ["Llevas {horas} sentado. El ordenador puede seguir funcionando; tu espalda no es un periférico reemplazable.",
                    "Hora de levantarse. Dos minutos de movimiento; la misión puede esperar."],
        "dormir": ["Son las {hora}. Recomiendo dejar el PC; mañana rendirás mejor. Honestidad al noventa por ciento.",
                   "Hora de cerrar sesión. Ni siquiera yo funciono bien sin mantenimiento."],
    },
    "Control": {
        "agua": ["Hidratación pendiente. Bebe agua."],
        "vista": ["Pausa visual: 20 segundos mirando a 6 metros."],
        "moverse": ["{horas} sentado. Levántate dos minutos."],
        "dormir": ["Son las {hora}. Cierra la sesión."],
    },
    "Neural": {
        "agua": ["Oye, ¿qué tal un vaso de agua? Te vendrá bien."],
        "vista": ["Dale un respiro a tus ojos: mira algo lejos unos segundos."],
        "moverse": ["Llevas {horas} con el PC. ¿Te levantas un momento a estirar?"],
        "dormir": ["Ya son las {hora}. Quizá sea buen momento para descansar."],
    },
}


class ReminderScheduler:
    """Lógica pura (sin Qt): decide qué recordatorio toca. La UI llama a tick() cada ~30 s.

    - Una pausa real (sin usar teclado/ratón ≥ 5 min) reinicia los contadores.
    - En modo juego los avisos se aplazan y salen cuando terminas de jugar.
    - Si un aviso se ignora varias veces seguidas, se espacia en vez de insistir."""
    BREAK_SECONDS = 300

    def __init__(self, get_config, now=None):
        self.get_config = get_config
        start = now or datetime.now()
        self.last = {k: start for k in REMINDER_TYPES}
        self.ignored = {k: 0 for k in REMINDER_TYPES}
        self.snoozed = {}
        self.pending = []
        self.session_start = start
        self.bed_done_on = None

    def _cfg(self, kind):
        cfg = (self.get_config() or {}).get(kind, {})
        base = REMINDER_TYPES[kind]
        return {"enabled": cfg.get("enabled", base.get("default", False)),
                "minutes": max(5, int(cfg.get("minutes", base.get("minutes", 60)))),
                "time": cfg.get("time", base.get("time", "23:30"))}

    def _quiet(self, now):
        g = self.get_config() or {}
        q = g.get("quiet", {})
        if not q.get("enabled"):
            return False
        try:
            a = datetime.strptime(q.get("from", "00:00"), "%H:%M").time()
            b = datetime.strptime(q.get("to", "08:00"), "%H:%M").time()
        except ValueError:
            return False
        t = now.time()
        return (a <= t < b) if a <= b else (t >= a or t < b)

    def tick(self, now=None, idle_s=0.0, game_active=False):
        now = now or datetime.now()
        g = self.get_config() or {}
        if not g.get("enabled", True):
            return []
        if idle_s >= self.BREAK_SECONDS:                    # hizo una pausa de verdad
            for k in ("agua", "vista", "moverse"):
                self.last[k] = now
            self.session_start = now
        due = []
        for kind in ("agua", "vista", "moverse"):
            c = self._cfg(kind)
            if not c["enabled"]:
                continue
            interval = c["minutes"] * (1.5 ** min(self.ignored[kind], 3))
            if now >= self.snoozed.get(kind, now) and now - self.last[kind] >= timedelta(minutes=interval):
                self.last[kind] = now
                due.append(kind)
        c = self._cfg("dormir")
        if c["enabled"]:
            try:
                bed = datetime.strptime(c["time"], "%H:%M").time()
            except ValueError:
                bed = None
            if bed is not None:
                # La "noche" va desde la hora configurada hasta las 5:00 del día siguiente.
                night = (now - timedelta(days=1)).date() if now.hour < 5 else now.date()
                if bed.hour < 5:                       # hora configurada pasada la medianoche
                    late = bed <= now.time() and now.hour < 5
                else:
                    late = now.time() >= bed or now.hour < 5
                if late and self.bed_done_on != night and now >= self.snoozed.get("dormir", now):
                    due.append("dormir")
                    self.bed_done_on = night
        if self._quiet(now):
            due = [d for d in due if d == "dormir"]
        if game_active:
            self.pending.extend(d for d in due if d not in self.pending)
            return []
        if self.pending:
            due = self.pending + [d for d in due if d not in self.pending]
            self.pending = []
        return due

    def message(self, kind, profile="TARS", now=None):
        now = now or datetime.now()
        mins = int((now - self.session_start).total_seconds() // 60)
        horas = f"{mins // 60} h {mins % 60} min" if mins >= 60 else f"{mins} minutos"
        pool = TEMPLATES.get(profile, TEMPLATES["TARS"]).get(kind) or TEMPLATES["TARS"][kind]
        return random.choice(pool).format(horas=horas, hora=now.strftime("%H:%M"))

    def done(self, kind):
        self.ignored[kind] = 0

    def snooze(self, kind, minutes=10, now=None):
        self.snoozed[kind] = (now or datetime.now()) + timedelta(minutes=minutes)
        self.last[kind] = (now or datetime.now()) - timedelta(minutes=self._cfg(kind)["minutes"])

    def ignored_once(self, kind):
        self.ignored[kind] = self.ignored.get(kind, 0) + 1
