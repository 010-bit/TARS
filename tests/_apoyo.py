"""Apoyo común de las pruebas automáticas de TARS.

Se importa ANTES que cualquier módulo de TARS y deja un entorno aislado:
  • datos en una carpeta temporal (nunca toca tu ~/.tars),
  • ignora config.local.json y las variables TARS_* (nunca llama a tu servidor),
  • sustituye «keyring» por uno en memoria (nunca toca el Administrador de credenciales),
  • sustituye el Programador de tareas de Windows por uno en memoria,
  • sustituye «bleak» por tiras Bluetooth simuladas,
  • Qt en modo «offscreen» (sin ventanas en pantalla),
  • voz y micrófono desactivados (no se descargan ni cargan modelos).

Funciona con pytest y con el ejecutor propio (python tests/run_tests.py), que no necesita
instalar nada más.
"""
import json
import os
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class Skip(Exception):
    """La prueba no aplica en este entorno (p. ej. sin PyQt6)."""


def skip(reason):
    try:
        import pytest
        pytest.skip(reason)
    except ImportError:
        raise Skip(reason)


# ---------------------------------------------------------------- entorno aislado
DATA = Path(tempfile.mkdtemp(prefix="tars-pruebas-"))
for name in list(os.environ):
    if name.startswith("TARS_"):
        del os.environ[name]
os.environ["TARS_DATA_DIR"] = str(DATA)
os.environ["TARS_IGNORE_LOCAL_CONFIG"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
BASE_CONFIG = {
    "voice": False, "tts_engine": "omniroute", "tts_model": "", "tts_voice": "",
    "mic": {"enabled": False}, "privacy_seen": True, "key_storage": "session",
    "performance": {"game_mode": "off", "fps": 30},
    "watch": {"enabled": False},
    "greeting": {"enabled": False},
    "modes": {"auto": False},
    "local_brain": {"offer": False},   # sin ofrecer la descarga del cerebro local (la prueba la activa)          # sin cambios de modo automáticos (la prueba de modos los activa)
}


def base_config(**extra):
    """Ajustes de prueba: voz y micrófono apagados, sin modo juego, clave solo en memoria."""
    (DATA / "config.json").write_text(json.dumps(dict(BASE_CONFIG, **extra)), encoding="utf-8")


base_config()
import logging  # noqa: E402
_log = logging.getLogger("tars")
_log.addHandler(logging.NullHandler())      # sin ruido en la salida de las pruebas
_log.propagate = False


# ---------------------------------------------------------------- Programador de tareas simulado
import tars_inicio  # noqa: E402
SCHED = {"tasks": {}, "calls": [], "error": None}       # nunca se toca el de Windows


def _fake_schtasks(*args):
    SCHED["calls"].append(args[0])
    name = args[args.index("/TN") + 1]
    if SCHED["error"]:
        return False, SCHED["error"]
    if args[0] == "/Create":
        SCHED["tasks"][name] = Path(args[args.index("/XML") + 1]).read_bytes().decode("utf-16")
    elif args[0] == "/Delete":
        SCHED["tasks"].pop(name)
    return args[0] != "/Query" or name in SCHED["tasks"], ""


tars_inicio._schtasks = _fake_schtasks


# ---------------------------------------------------------------- keyring en memoria
keyring = types.ModuleType("keyring")
keyring.STORE = {}
keyring.get_keyring = lambda: object()
keyring.get_password = lambda s, u: keyring.STORE.get((s, u))
keyring.set_password = lambda s, u, v: keyring.STORE.__setitem__((s, u), v)
keyring.delete_password = lambda s, u: keyring.STORE.pop((s, u), None)
_backends = types.ModuleType("keyring.backends")
_fail = types.ModuleType("keyring.backends.fail")


class _FailKeyring:
    pass


_fail.Keyring = _FailKeyring
_backends.fail = _fail
keyring.backends = _backends
sys.modules.update({"keyring": keyring, "keyring.backends": _backends, "keyring.backends.fail": _fail})
KEYRING_ON = {"value": True}
keyring.get_keyring = lambda: object() if KEYRING_ON["value"] else _FailKeyring()


# ---------------------------------------------------------------- bleak simulado
bleak = types.ModuleType("bleak")
bleak.WRITES, bleak.CONNECTS = [], []
BLE_DEVICES = {"AA:01": "ffe1", "AA:02": "fff3", "AA:03": "ffd9"}     # dirección → característica
BLE_NAMES = [("LEDBLE-01-9201", "AA:01"), ("ELK-BLEDOM", "AA:02"), ("Triones-1", "AA:03"),
             ("QHM-0A2B", "AA:04"), ("Auriculares", "AA:05")]


class _Char:
    def __init__(self, short):
        self.uuid = f"0000{short}-0000-1000-8000-00805f9b34fb"


class _Svc:
    def __init__(self, chars):
        self.characteristics = chars


class BleakClient:
    def __init__(self, address, timeout=10.0):
        self.address, self.is_connected = address, False
        self.services = []

    async def connect(self):
        if self.address == "AA:FF":
            raise OSError("device busy")
        bleak.CONNECTS.append(self.address)
        self.is_connected = True
        short = BLE_DEVICES.get(self.address)
        self.services = [_Svc([_Char(short)] if short else [_Char("2a00")])]

    async def disconnect(self):
        self.is_connected = False

    async def write_gatt_char(self, char, data, response=False):
        bleak.WRITES.append((self.address, str(char)[4:8], bytes(data).hex()))


class BleakScanner:
    @staticmethod
    async def discover(timeout=5.0):
        return [types.SimpleNamespace(name=n, address=a) for n, a in BLE_NAMES]


bleak.BleakClient, bleak.BleakScanner = BleakClient, BleakScanner
sys.modules["bleak"] = bleak


# ---------------------------------------------------------------- cliente OpenAI falso
class _NS(types.SimpleNamespace):
    pass


class _Status(Exception):
    def __init__(self, code):
        super().__init__(f"HTTP {code}")
        self.status_code = code


class FakeLLM:
    """Sustituye al servidor de modelos. SCRIPT controla lo que responde; CALLS guarda lo que
    TARS envió (para comprobar el contexto, las imágenes, etc.)."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.chunks = ["Hola, ", "soy TARS."]
        self.finish = "stop"
        self.fail_create = []           # excepciones a lanzar en las próximas llamadas
        self.fail_after = None          # cortar el flujo tras N fragmentos
        self.delay = 0.0                # pausa entre fragmentos
        self.models = ["modelo-x"]
        self.bad_keys = set()
        self.complete_reply = "[]"
        self.calls = []

    def client(self, api_key="k"):
        llm = self

        class Completions:
            def create(self, model, messages, stream=False, **kw):
                llm.calls.append(messages)
                if llm.fail_create:
                    raise llm.fail_create.pop(0)
                if not stream:
                    return _NS(choices=[_NS(message=_NS(content=llm.complete_reply))])
                return llm._stream()

        class Models:
            def list(self):
                if api_key in llm.bad_keys:
                    raise _Status(401)
                return [_NS(id=m) for m in llm.models]

        class Client:
            chat = _NS(completions=Completions())
            models = Models()

            def with_options(self, **kw):
                return self
        return Client()

    def _stream(self):
        for i, c in enumerate(self.chunks):
            if self.fail_after is not None and i >= self.fail_after:
                raise ConnectionError("flujo cortado")
            if self.delay:
                time.sleep(self.delay)
            yield _NS(choices=[_NS(delta=_NS(content=c), finish_reason=None)])
        yield _NS(choices=[_NS(delta=_NS(content=None), finish_reason=self.finish)])


LLM = FakeLLM()
Status = _Status


def install_fake_llm(cerebro):
    """Todas las conexiones de TARS van al servidor falso."""
    cerebro.create_client = lambda api_key=None, base_url=None: LLM.client(api_key or cerebro.API_KEY or "k")


def wait_until(cond, timeout=5.0, step=0.02, pump=None):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pump:
            pump()
        if cond():
            return True
        time.sleep(step)
    return cond()


def fresh_dir():
    return Path(tempfile.mkdtemp(dir=DATA))


__all__ = ["base_config", "DATA", "LLM", "Status", "Skip", "skip", "install_fake_llm", "wait_until", "fresh_dir", "bleak",
           "keyring", "KEYRING_ON", "threading"]
