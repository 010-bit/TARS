"""TARS · control de luces: escenas, órdenes por chat y sincronización con el núcleo.

Protocolos locales (sin nube):
  • WiZ                 UDP 38899 (documentado por el fabricante / comunidad)
  • Yeelight            TCP 55443 (activa "Control LAN" en la app de Yeelight)
  • Govee               API LAN oficial, UDP 4003 (activa "LAN Control" en la app de Govee)
  • Philips Hue         API local del Bridge (necesita un usuario del bridge)
  • Tiras Bluetooth (pip install bleak): app «LED LAMP» / LEDBLE, ELK-BLEDOM («Lotus Lantern»)
    y Triones. Con "detectar automáticamente" TARS mira qué tiene la tira y elige el protocolo.
    Cierra la app del móvil antes: estas tiras solo aceptan UNA conexión a la vez.

Seguridad: TARS solo envía órdenes a dispositivos que TÚ añadiste en ⚙ AJUSTES → LUCES.
"Buscar" solo lista lo que responde en tu red/Bluetooth; no controla nada hasta que lo guardas.
"""
from __future__ import annotations

import asyncio
import json
import logging
import queue
import re
import socket
import threading
import time
import unicodedata
import urllib.request
import uuid

LOGGER = logging.getLogger("tars.luces")

DEVICE_TYPES = {
    "wiz": "WiZ (Wi-Fi)",
    "yeelight": "Yeelight (Wi-Fi, LAN)",
    "govee": "Govee (Wi-Fi, API LAN)",
    "hue": "Philips Hue (Bridge)",
    "ble_auto": "Tira Bluetooth · detectar protocolo automáticamente",
    "ble_ledlamp": "Tira Bluetooth app «LED LAMP» / LEDBLE",
    "ble_elk": "Tira Bluetooth ELK-BLEDOM / «Lotus Lantern»",
    "ble_triones": "Tira Bluetooth Triones / «Happy Lighting»",
}
DEFAULT_SCENES = [
    {"name": "Noche", "color": "#1A2A6C", "brightness": 25},
    {"name": "Concentración", "color": "#E8F0FF", "brightness": 90},
    {"name": "Cine", "color": "#3A1050", "brightness": 15},
    {"name": "Neón", "color": "#FF2FB3", "brightness": 70},
    {"name": "Alerta", "color": "#FF2A2A", "brightness": 100},
]
STATE_EFFECTS = {             # color por estado del núcleo (si se activa la sincronización)
    "listening": ("#FFFFFF", 45),
    "thinking": (None, 40),    # None = color principal del tema
    "speaking": (None, 65),
    "error": ("#FF2A2A", 100),
}


def hex_to_rgb(h):
    h = (h or "#FFFFFF").lstrip("#")
    if len(h) != 6:
        return 255, 255, 255
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _norm(text):
    t = unicodedata.normalize("NFKD", (text or "").lower())
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).split())


def parse_light_command(text, scenes):
    """Detecta órdenes de luces en el chat (local, sin gastar tokens).

    Devuelve ("scene", nombre) | ("on",) | ("off",) | None."""
    t = _norm(text).strip(" .!¡?¿")
    t = re.sub(r"^(tars|oye tars|hey tars)[, ]+", "", t)
    if re.fullmatch(r"(apaga|apagar)( (las|la|todas las))? (luz|luces)( por favor)?", t):
        return ("off",)
    if re.fullmatch(r"(enciende|prende|encender|prender)( (las|la|todas las))? (luz|luces)( por favor)?", t):
        return ("on",)
    m = re.fullmatch(r"(activa|pon|cambia a|pasa a|usa|aplica)( el| la)? (modo|escena|ambiente) (.+?)( por favor)?", t)
    if m:
        wanted = m.group(4).strip()
        for s in scenes:
            if _norm(s["name"]) == wanted:
                return ("scene", s["name"])
        return ("unknown_scene", wanted)
    return None


# ==================== MOTORES POR TIPO DE DISPOSITIVO ====================
class WizLight:
    def __init__(self, address, **_):
        self.addr = (address, 38899)

    def _send(self, payload):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(1.5)
            s.sendto(json.dumps(payload).encode(), self.addr)
            try:
                s.recvfrom(1024)
            except socket.timeout:
                pass

    def power(self, on):
        self._send({"method": "setState", "params": {"state": bool(on)}})

    def color(self, rgb, brightness):
        r, g, b = rgb
        self._send({"method": "setPilot", "params": {"r": r, "g": g, "b": b, "dimming": max(10, min(100, brightness))}})


class YeelightLight:
    def __init__(self, address, **_):
        self.addr = (address, 55443)

    def _send(self, method, params):
        with socket.create_connection(self.addr, timeout=2.0) as s:
            s.sendall((json.dumps({"id": 1, "method": method, "params": params}) + "\r\n").encode())
            try:
                s.recv(1024)
            except socket.timeout:
                pass

    def power(self, on):
        self._send("set_power", ["on" if on else "off", "smooth", 300])

    def color(self, rgb, brightness):
        r, g, b = rgb
        self._send("set_power", ["on", "smooth", 300])
        self._send("set_rgb", [(r << 16) + (g << 8) + b, "smooth", 300])
        self._send("set_bright", [max(1, min(100, brightness)), "smooth", 300])


class GoveeLight:
    def __init__(self, address, **_):
        self.addr = (address, 4003)

    def _send(self, cmd, data):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(json.dumps({"msg": {"cmd": cmd, "data": data}}).encode(), self.addr)

    def power(self, on):
        self._send("turn", {"value": 1 if on else 0})

    def color(self, rgb, brightness):
        r, g, b = rgb
        self._send("turn", {"value": 1})
        self._send("colorwc", {"color": {"r": r, "g": g, "b": b}, "colorTemInKelvin": 0})
        self._send("brightness", {"value": max(1, min(100, brightness))})


class HueLight:
    def __init__(self, address, hue_user="", hue_light="1", **_):
        if not hue_user:
            raise ValueError("Hue necesita el usuario del bridge (pulsa el botón del bridge y créalo).")
        self.url = f"http://{address}/api/{hue_user}/lights/{hue_light}/state"

    def _put(self, body):
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), method="PUT",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=2.5) as r:
            r.read()

    @staticmethod
    def rgb_to_xy(rgb):
        def lin(c):
            c /= 255.0
            return ((c + 0.055) / 1.055) ** 2.4 if c > 0.04045 else c / 12.92
        r, g, b = (lin(c) for c in rgb)
        X = r * 0.664511 + g * 0.154324 + b * 0.162028
        Y = r * 0.283881 + g * 0.668433 + b * 0.047685
        Z = r * 0.000088 + g * 0.072310 + b * 0.986039
        s = X + Y + Z
        return [round(X / s, 4), round(Y / s, 4)] if s else [0.3227, 0.329]

    def power(self, on):
        self._put({"on": bool(on)})

    def color(self, rgb, brightness):
        self._put({"on": True, "xy": self.rgb_to_xy(rgb), "bri": max(1, min(254, int(brightness * 2.54)))})


def _uuid16(short):
    return f"0000{short}-0000-1000-8000-00805f9b34fb"


# Comandos documentados por la comunidad para cada familia de controlador Bluetooth.
BLE_PROFILES = {
    # App «LED LAMP» (com.ledlamp), nombres tipo LEDBLE-xxxx. Ref.: github.com/8none1/ledble-ledlamp
    "ble_ledlamp": {"char": _uuid16("ffe1"),
                    "on": bytes.fromhex("7eff0401ffffffffef"), "off": bytes.fromhex("7eff0400ffffffffef"),
                    "color": lambda r, g, b: bytes([0x7E, 0xFF, 0x05, 0x03, r, g, b, 0xFF, 0xEF]),
                    "bright": lambda v: bytes([0x7E, 0xFF, 0x01, v, 0x00, 0xFF, 0xFF, 0xFF, 0xEF])},
    # ELK-BLEDOM / «Lotus Lantern» / «duoCo Strip», característica FFF3
    "ble_elk": {"char": _uuid16("fff3"),
                "on": bytes.fromhex("7e0404f00001ff00ef"), "off": bytes.fromhex("7e0404000000ff00ef"),
                "color": lambda r, g, b: bytes([0x7E, 0x07, 0x05, 0x03, r, g, b, 0x10, 0xEF]),
                "bright": lambda v: bytes([0x7E, 0x04, 0x01, v, 0x01, 0xFF, 0xFF, 0x00, 0xEF])},
    # Triones / «Happy Lighting», característica FFD9 (el brillo va dentro del color)
    "ble_triones": {"char": _uuid16("ffd9"),
                    "on": bytes.fromhex("cc2333"), "off": bytes.fromhex("cc2433"),
                    "color": lambda r, g, b: bytes([0x56, r, g, b, 0x00, 0xF0, 0xAA]),
                    "bright": None},
}
CHAR_TO_PROFILE = {BLE_PROFILES[k]["char"]: k for k in ("ble_ledlamp", "ble_elk", "ble_triones")}


class BleLight:
    """Tiras LED Bluetooth. La conexión se mantiene abierta (pool compartido) para que los
    cambios sean instantáneos; si se cae, se reconecta sola en la siguiente orden."""

    def __init__(self, address, kind="ble_auto", loop=None, pool=None, **_):
        self.address = address
        self.kind = kind
        self.loop = loop
        self.pool = pool if pool is not None else {}

    async def _client(self):
        from bleak import BleakClient
        cached = self.pool.get(self.address)
        if cached and cached[0].is_connected:
            return cached
        client = BleakClient(self.address, timeout=10.0)
        try:
            await client.connect()
        except Exception as exc:
            raise RuntimeError(f"no se pudo conectar ({exc}). ¿Está cerrada la app del móvil? "
                               "Estas tiras solo aceptan una conexión a la vez.") from None
        kind = self.kind
        if kind == "ble_auto":                      # detectar por la característica que expone
            chars = {str(c.uuid).lower() for svc in client.services for c in svc.characteristics}
            kind = next((CHAR_TO_PROFILE[u] for u in CHAR_TO_PROFILE if u in chars), None)
            if kind is None:
                await client.disconnect()
                raise RuntimeError("no reconozco el protocolo de esta tira (no tiene FFE1, FFF3 ni FFD9)")
            LOGGER.info("Tira %s detectada como %s", self.address, kind)
        self.pool[self.address] = (client, kind)
        return client, kind

    async def _write(self, build):
        """build(perfil) devuelve una lista de pasos: bytes, o un número = segundos de pausa."""
        client, kind = await self._client()
        prof = BLE_PROFILES[kind]
        for step in build(prof):
            if isinstance(step, (int, float)):
                await asyncio.sleep(step)
                continue
            try:
                await client.write_gatt_char(prof["char"], step, response=False)
            except Exception:
                await client.write_gatt_char(prof["char"], step, response=True)
            await asyncio.sleep(0.06)
        return kind

    def _run(self, build):
        fut = asyncio.run_coroutine_threadsafe(self._write(build), self.loop)
        try:
            return fut.result(timeout=20)
        except Exception:
            self.pool.pop(self.address, None)        # forzar reconexión la próxima vez
            raise

    def power(self, on):
        self._run(lambda p: [p["on"] if on else p["off"]])

    def color(self, rgb, brightness):
        """Orden importante: encender → esperar → (brillo) → COLOR AL FINAL → repetir el color.
        Muchos controladores, al recibir «encender», restauran su color guardado unos
        cientos de ms después; si el color va antes, la tira vuelve a su color de siempre."""
        r, g, b = rgb
        bright = max(1, min(100, int(brightness)))

        def build(p):
            steps = [p["on"], 0.45]
            if p["bright"] is None or p["char"] == BLE_PROFILES["ble_ledlamp"]["char"]:
                # Triones y LED LAMP: el brillo se aplica escalando el color (el comando de
                # brillo de LED LAMP cambia de modo en algunos firmwares y deshace el color)
                k = max(0.05, bright / 100.0)
                col = p["color"](int(r * k), int(g * k), int(b * k))
            else:
                steps += [p["bright"](bright), 0.1]
                col = p["color"](r, g, b)
            return steps + [col, 0.6, col]
        self._run(build)


DRIVERS = {"wiz": WizLight, "yeelight": YeelightLight, "govee": GoveeLight, "hue": HueLight,
           "ble_auto": BleLight, "ble_ledlamp": BleLight, "ble_elk": BleLight, "ble_triones": BleLight}
BLE_NAME_HINTS = (("ledble", "ble_ledlamp"), ("elk-bledom", "ble_elk"), ("bledom", "ble_elk"), ("melk", "ble_elk"),
                  ("triones", "ble_triones"), ("qhm", "ble_auto"), ("led", "ble_auto"), ("lamp", "ble_auto"))


# ==================== DESCUBRIMIENTO ====================
def discover_wifi(timeout=2.0):
    """Busca luces WiZ, Govee y Yeelight en la red local. Solo LISTA; no controla nada."""
    found = []
    # WiZ: difusión de getPilot
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.settimeout(0.3)
            s.sendto(json.dumps({"method": "getPilot", "params": {}}).encode(), ("255.255.255.255", 38899))
            end = time.monotonic() + timeout
            while time.monotonic() < end:
                try:
                    data, (ip, _) = s.recvfrom(2048)
                    if b"result" in data and not any(f["address"] == ip for f in found):
                        found.append({"type": "wiz", "address": ip, "name": f"WiZ {ip}"})
                except socket.timeout:
                    continue
    except OSError:
        LOGGER.info("Búsqueda WiZ no disponible")
    # Govee: escaneo multicast (responden al puerto 4002)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as rx, \
                socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as tx:
            rx.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            rx.bind(("", 4002))
            rx.settimeout(0.3)
            tx.sendto(json.dumps({"msg": {"cmd": "scan", "data": {"account_topic": "reserve"}}}).encode(),
                      ("239.255.255.250", 4001))
            end = time.monotonic() + timeout
            while time.monotonic() < end:
                try:
                    data, (ip, _) = rx.recvfrom(4096)
                    info = json.loads(data).get("msg", {}).get("data", {})
                    found.append({"type": "govee", "address": info.get("ip", ip),
                                  "name": f"Govee {info.get('sku', '')} {info.get('ip', ip)}".strip()})
                except (socket.timeout, ValueError):
                    continue
    except OSError:
        LOGGER.info("Búsqueda Govee no disponible (puerto 4002 ocupado o bloqueado)")
    # Yeelight: SSDP
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(0.3)
            msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1982\r\nMAN: \"ssdp:discover\"\r\n"
                   "ST: wifi_bulb\r\n\r\n").encode()
            s.sendto(msg, ("239.255.255.250", 1982))
            end = time.monotonic() + timeout
            while time.monotonic() < end:
                try:
                    data, (ip, _) = s.recvfrom(4096)
                    if b"yeelight" in data.lower() and not any(f["address"] == ip for f in found):
                        found.append({"type": "yeelight", "address": ip, "name": f"Yeelight {ip}"})
                except socket.timeout:
                    continue
    except OSError:
        LOGGER.info("Búsqueda Yeelight no disponible")
    return found


async def _discover_ble(timeout=6.0):
    from bleak import BleakScanner
    devices = await BleakScanner.discover(timeout=timeout)
    out = []
    for d in devices:
        name = (d.name or "").strip()
        low = name.lower()
        kind = next((k for hint, k in BLE_NAME_HINTS if hint in low), None)
        if kind:
            out.append({"type": kind, "address": d.address, "name": name})
    return out


# ==================== GESTOR ====================
class LightsManager:
    """Hilo propio (con bucle asyncio para Bluetooth). La UI llama a métodos no bloqueantes;
    los resultados llegan por event_sink("lights_status", (ok, mensaje), None)."""
    MIN_INTERVAL = 0.6          # entre órdenes al mismo dispositivo (no saturar luces baratas)

    def __init__(self, get_config, event_sink=None):
        self.get_config = get_config
        self.event_sink = event_sink or (lambda *_: None)
        self.jobs = queue.Queue()
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, name="tars-luces-ble", daemon=True).start()
        threading.Thread(target=self._run, name="tars-luces", daemon=True).start()
        self._last = {}
        self.ble_pool = {}             # conexiones Bluetooth abiertas (dirección → cliente)
        self.last_state_effect = None
        self.user_scene = None          # última escena que eligió el usuario (chat o ajustes)
        self.user_off = False           # el usuario apagó las luces: no tocarlas con efectos

    # ----- configuración -----
    def devices(self):
        return [d for d in (self.get_config() or {}).get("devices", []) if isinstance(d, dict)]

    def scenes(self):
        s = (self.get_config() or {}).get("scenes")
        return s if isinstance(s, list) and s else [dict(x) for x in DEFAULT_SCENES]

    def enabled(self):
        cfg = self.get_config() or {}
        return bool(cfg.get("enabled")) and bool(self.devices())

    @staticmethod
    def new_device(kind, address, name="", **extra):
        return {"id": uuid.uuid4().hex[:8], "type": kind, "address": address.strip(),
                "name": name.strip() or f"{DEVICE_TYPES.get(kind, kind)} {address}", **extra}

    # ----- órdenes (no bloquean) -----
    def apply_scene(self, name, by_user=True):
        scene = next((s for s in self.scenes() if _norm(s["name"]) == _norm(name)), None)
        if scene is None:
            self.event_sink("lights_status", (False, f"No existe la escena «{name}»."), None)
            return False
        if by_user:
            self.user_scene = scene["name"]
            self.user_off = False
        self.jobs.put(("color", None, hex_to_rgb(scene["color"]), int(scene.get("brightness", 80)),
                       f"Escena «{scene['name']}» activada." if by_user else None))
        return True

    def power(self, on):
        self.user_off = not on
        self.jobs.put(("power", None, bool(on), None, "Luces encendidas." if on else "Luces apagadas."))

    def test_device(self, device):
        self.jobs.put(("color", [device], (0, 200, 255), 80, f"Prueba enviada a {device['name']}."))

    def state_effect(self, state, theme_primary="#00E5FF"):
        """Sincroniza la luz con el estado del núcleo (si está activado)."""
        cfg = self.get_config() or {}
        if not (cfg.get("sync_states") and self.enabled()) or state == self.last_state_effect:
            return
        if self.user_off:                       # apagadas por el usuario: no encenderlas solas
            return
        self.last_state_effect = state
        if state == "idle":                     # volver a TU escena (o a la base configurada)
            back = self.user_scene or cfg.get("base_scene")
            if back:
                self.apply_scene(back, by_user=False)
            return
        color, bright = STATE_EFFECTS.get(state, (None, None))
        if bright is None:
            return
        self.jobs.put(("color", None, hex_to_rgb(color or theme_primary), bright, None))

    def discover(self):
        self.jobs.put(("discover", None, None, None, None))

    def shutdown(self, wait=3.0):
        """Cierra las conexiones Bluetooth (si no, la tira queda «ocupada» unos segundos y la
        app del móvil no puede conectarse) y detiene el bucle asyncio."""
        async def close_all():
            for client, _ in list(self.ble_pool.values()):
                try:
                    await client.disconnect()
                except Exception:
                    pass
            self.ble_pool.clear()
        try:
            if self.ble_pool:
                asyncio.run_coroutine_threadsafe(close_all(), self.loop).result(timeout=wait)
        except Exception:
            LOGGER.info("No se pudieron cerrar todas las conexiones BLE", exc_info=True)
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)

    # ----- hilo de trabajo -----
    def _driver(self, d):
        cls = DRIVERS[d["type"]]
        extra = {k: v for k, v in d.items() if k not in ("id", "type", "address", "name")}
        if cls is BleLight:
            return BleLight(d["address"], kind=d["type"], loop=self.loop, pool=self.ble_pool)
        return cls(d["address"], **extra)

    def _superseded(self, kind, targets, done_msg):
        """Efectos automáticos encolados que ya no importan (llegó otro después): se saltan,
        para que la luz no vaya «por detrás» de TARS ni pise una orden tuya."""
        if kind not in ("color", "power") or targets is not None or done_msg:
            return False
        with self.jobs.mutex:
            return any(j[0] in ("color", "power") and j[1] is None for j in self.jobs.queue)

    def _run(self):
        while True:
            kind, targets, a, b, done_msg = self.jobs.get()
            if self._superseded(kind, targets, done_msg):
                continue
            try:
                if kind == "discover":
                    found = discover_wifi()
                    try:
                        import bleak  # noqa: F401
                        found += asyncio.run_coroutine_threadsafe(_discover_ble(), self.loop).result(timeout=15)
                    except ImportError:
                        pass
                    except Exception as exc:
                        LOGGER.info("Búsqueda BLE falló: %s", exc)
                    self.event_sink("lights_found", found, None)
                    continue
                devs = targets if targets is not None else self.devices()
                if not devs:
                    self.event_sink("lights_status", (False, "No hay luces añadidas: ⚙ AJUSTES → LUCES."), None)
                    continue
                errors = []
                for d in devs:
                    wait = self.MIN_INTERVAL - (time.monotonic() - self._last.get(d["id"], 0))
                    if wait > 0:
                        time.sleep(wait)
                    try:
                        drv = self._driver(d)
                        if kind == "power":
                            drv.power(a)
                        else:
                            drv.color(a, b)
                    except Exception as exc:
                        errors.append(f"{d.get('name', d['address'])}: {str(exc)[:80]}")
                    self._last[d["id"]] = time.monotonic()
                if errors:
                    self.event_sink("lights_status", (False, "Fallo en " + "; ".join(errors)), None)
                elif done_msg:
                    self.event_sink("lights_status", (True, done_msg), None)
            except Exception as exc:
                LOGGER.exception("Error en el control de luces")
                self.event_sink("lights_status", (False, str(exc)[:160]), None)
