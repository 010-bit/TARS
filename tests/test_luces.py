"""Luces: órdenes por chat, Bluetooth (tiras simuladas), red local (servidores falsos en
127.0.0.1), sincronía con estados y cierre ordenado."""
import asyncio
import json
import socket
import threading
import time

from _apoyo import bleak, skip, wait_until

import tars_luces as L


def test_ordenes_por_chat():
    sc = L.DEFAULT_SCENES
    assert L.parse_light_command("TARS, activa el modo noche", sc) == ("scene", "Noche")
    assert L.parse_light_command("pon la escena concentracion", sc) == ("scene", "Concentración")
    assert L.parse_light_command("apaga las luces", sc) == ("off",)
    assert L.parse_light_command("enciende la luz por favor", sc) == ("on",)
    assert L.parse_light_command("activa el modo batman", sc) == ("unknown_scene", "batman")
    assert L.parse_light_command("¿qué es la luz?", sc) is None


def _manager(cfg):
    ev = []
    m = L.LightsManager(lambda: cfg, lambda k, p, t: ev.append((k, p)))
    return m, ev


def _count(ev, kind="lights_status"):
    return sum(1 for k, _ in ev if k == kind)


def test_bluetooth_led_lamp_color_al_final():
    bleak.WRITES.clear()
    bleak.CONNECTS.clear()
    cfg = {"enabled": True, "devices": [L.LightsManager.new_device("ble_auto", "AA:01", "Mi tira")]}
    m, ev = _manager(cfg)
    try:
        m.apply_scene("Noche")
        assert wait_until(lambda: _count(ev) >= 1, 8)
        assert ev[-1] == ("lights_status", (True, "Escena «Noche» activada.")), ev
        col = L.BLE_PROFILES["ble_ledlamp"]["color"](0x06, 0x0A, 0x1B).hex()      # #1A2A6C al 25 %
        assert bleak.WRITES == [("AA:01", "ffe1", "7eff0401ffffffffef"), ("AA:01", "ffe1", col),
                                ("AA:01", "ffe1", col)], bleak.WRITES
        m.power(False)
        assert wait_until(lambda: _count(ev) >= 2, 5)
        assert bleak.WRITES[-1][2] == "7eff0400ffffffffef" and bleak.CONNECTS.count("AA:01") == 1
        m.ble_pool["AA:01"][0].is_connected = False                 # se cae: reconecta solo
        m.power(True)
        assert wait_until(lambda: _count(ev) >= 3, 5) and bleak.CONNECTS.count("AA:01") == 2
    finally:
        m.shutdown()
    assert not m.ble_pool


def test_bluetooth_otros_protocolos_y_errores():
    cfg = {"enabled": True, "devices": []}
    m, ev = _manager(cfg)
    try:
        for addr, char in (("AA:02", "fff3"), ("AA:03", "ffd9")):
            cfg["devices"] = [L.LightsManager.new_device("ble_auto", addr)]
            n = _count(ev)
            m.apply_scene("Neón")
            assert wait_until(lambda: _count(ev) > n, 8)
            assert bleak.WRITES[-1][1] == char
        cfg["devices"] = [L.LightsManager.new_device("ble_auto", "AA:FF", "Ocupada")]
        n = _count(ev)
        m.power(True)
        assert wait_until(lambda: _count(ev) > n, 5)
        assert ev[-1][1][0] is False and "app del móvil" in ev[-1][1][1]
        cfg["devices"] = [L.LightsManager.new_device("ble_auto", "AA:09")]
        n = _count(ev)
        m.power(True)
        assert wait_until(lambda: _count(ev) > n, 5) and "no reconozco" in ev[-1][1][1]
    finally:
        m.shutdown()
    found = {f["name"]: f["type"] for f in asyncio.run(L._discover_ble())}
    assert found == {"LEDBLE-01-9201": "ble_ledlamp", "ELK-BLEDOM": "ble_elk", "Triones-1": "ble_triones",
                     "QHM-0A2B": "ble_auto"}


def test_sincronia_vuelve_a_tu_escena_y_respeta_apagado():
    cfg = {"enabled": True, "sync_states": True, "base_scene": "",
           "devices": [L.LightsManager.new_device("ble_auto", "AA:01")]}
    m, ev = _manager(cfg)
    try:
        m.apply_scene("Neón")
        assert wait_until(lambda: _count(ev) >= 1, 8)
        mark = len(bleak.WRITES)
        m.state_effect("thinking")
        m.state_effect("speaking")
        m.state_effect("idle")
        time.sleep(5)
        neon = next(s for s in m.scenes() if s["name"] == "Neón")
        k = max(0.05, int(neon.get("brightness", 80)) / 100)
        want = L.BLE_PROFILES["ble_ledlamp"]["color"](*[int(v * k) for v in L.hex_to_rgb(neon["color"])]).hex()
        cols = [w[2] for w in bleak.WRITES[mark:] if w[2].startswith("7eff0503")]
        assert cols and cols[-1] == want and len(cols) <= 4, cols
        m.power(False)
        time.sleep(1.5)
        mark = len(bleak.WRITES)
        m.state_effect("thinking")
        time.sleep(1.5)
        assert len(bleak.WRITES) == mark
    finally:
        m.shutdown()


def _udp(port, key, got, reply=None):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", port))
    s.settimeout(4)

    def run():
        try:
            while True:
                data, addr = s.recvfrom(4096)
                got.setdefault(key, []).append(json.loads(data))
                if reply:
                    s.sendto(reply, addr)
        except Exception:
            pass
        finally:
            s.close()
    threading.Thread(target=run, daemon=True).start()


def test_luces_de_red_wiz_govee_yeelight_hue():
    from http.server import BaseHTTPRequestHandler, HTTPServer
    got = {}
    try:
        _udp(38899, "wiz", got, b'{"result":{"success":true}}')
        _udp(4003, "govee", got)
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 55443))
    except OSError as exc:
        skip(f"puertos de luces ocupados en este equipo ({exc})")
    srv.listen(5)
    srv.settimeout(4)

    def tcp():
        try:
            while True:
                conn, _ = srv.accept()
                got.setdefault("yee", []).append(json.loads(conn.recv(4096)))
                conn.sendall(b'{"id":1,"result":["ok"]}\r\n')
                conn.close()
        except Exception:
            pass
        finally:
            srv.close()
    threading.Thread(target=tcp, daemon=True).start()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_PUT(self):
            got.setdefault("hue", []).append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"[]")
    hs = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=hs.serve_forever, daemon=True).start()
    devs = [L.LightsManager.new_device("wiz", "127.0.0.1", "Lámpara"), L.LightsManager.new_device("govee", "127.0.0.1"),
            L.LightsManager.new_device("yeelight", "127.0.0.1"),
            L.LightsManager.new_device("hue", f"127.0.0.1:{hs.server_port}", hue_user="u1", hue_light="3")]
    m, ev = _manager({"enabled": True, "devices": devs, "sync_states": True, "base_scene": "Noche"})
    try:
        assert m.apply_scene("noche")
        assert wait_until(lambda: _count(ev) >= 1, 8)
        assert ev[-1] == ("lights_status", (True, "Escena «Noche» activada.")), ev
        assert got["wiz"][0]["params"]["dimming"] == 25 and got["wiz"][0]["params"]["b"] == 0x6C
        assert {x["msg"]["cmd"] for x in got["govee"]} == {"turn", "colorwc", "brightness"}
        assert [x["method"] for x in got["yee"]] == ["set_power", "set_rgb", "set_bright"]
        assert got["hue"][0][0] == "/api/u1/lights/3/state" and got["hue"][0][1]["bri"] == 63
        assert not m.apply_scene("inexistente")
    finally:
        m.shutdown()
        hs.shutdown()
