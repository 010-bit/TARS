"""Perfil de MEMORIA de TARS: mide la RAM (RSS) del proceso tras cada tipo de trabajo, para saber qué
la hace crecer. Usa el entorno aislado de las pruebas (no toca tus datos ni tu servidor).

    python -X utf8 tests/perfil_memoria.py          (con ventana real: capturas de pantalla reales)

Escribe una tabla «paso · MB · +MB» y tests/perfil_memoria_resultado.json.
"""
import gc
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform.startswith("win") else "offscreen")
from _apoyo import LLM, base_config, install_fake_llm, wait_until  # noqa: E402

import psutil  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

base_config(watch={"enabled": False, "consent": True, "vision_ok": True})
import tars_interface as ui  # noqa: E402

PROC = psutil.Process()
ROWS = []


def mb():
    gc.collect()
    return PROC.memory_info().rss / 2**20


def step(name, fn, n=1):
    before = mb()
    t0 = time.perf_counter()
    for _ in range(n):
        fn()
        pump()
    after = mb()
    ROWS.append({"paso": name, "veces": n, "mb": round(after, 1), "delta_mb": round(after - before, 1),
                 "s": round(time.perf_counter() - t0, 2)})
    print(f"{name:<46} x{n:<4} {after:8.1f} MB  {after - before:+8.1f} MB  {time.perf_counter() - t0:6.2f} s",
          flush=True)


install_fake_llm(ui.cerebro)
APP = QApplication.instance() or QApplication([])
base = mb()
ROWS.append({"paso": "Python + Qt + módulos de TARS importados", "veces": 1, "mb": round(base, 1), "delta_mb": 0,
             "s": 0})
print(f"{'Python + Qt + módulos importados':<46}       {base:8.1f} MB")
WIN = ui.TarsWindow()


def pump():
    for _ in range(5):
        APP.processEvents()
        WIN.update_logic()


def wait(cond, timeout=8.0):
    return wait_until(cond, timeout, pump=pump)


step("Ventana creada (núcleo 3D, HUD)", lambda: None)
WIN.save_connection("http://127.0.0.1:1/v1", "modelo-x", "clave-x")


def chat():
    WIN.send_command(f"hola, cuéntame algo número {time.perf_counter()}")
    wait(lambda: not WIN.request_active)


step("Mensajes de chat (modelo falso)", chat, 60)


def settings():
    WIN.open_settings("ASISTENTE")
    pump()
    WIN.settings_dialog.close()


step("Abrir/cerrar Ajustes", settings, 6)


def sala():
    WIN.open_control_room()
    pump()
    WIN.control_room.close()


step("Abrir/cerrar Sala de control", sala, 6)


def watch_capture():
    WIN.watch_capture_b64(fresh=True)


step("Captura de vigilancia (Qt, JPEG base64)", watch_capture, 40)

try:
    import tars_captura
    rect = (0, 0, 1920, 1080)
    step("Captura de partida (mss + numpy + JPEG)", lambda: tars_captura.capture_job(rect, 960, 72, True), 80)
except Exception as exc:                       # sin mss
    print("captura mss omitida:", exc)


def vision_chat():
    WIN.watch_cfg().update(enabled=True, consent=True, attach=True, vision_ok=True)
    WIN.send_command("¿qué ves en mi pantalla?")
    wait(lambda: not WIN.request_active)


step("Mensajes con captura adjunta", vision_chat, 30)
WIN.watch_cfg().update(enabled=False, attach=False)


def edge():
    try:
        import tars_voz
        tars_voz.EdgeBackend().synthesize("Esto es una prueba de memoria de la voz de TARS.")
    except Exception as exc:
        print("  (voz Edge no disponible:", type(exc).__name__, ")")


step("Voz Edge (síntesis por internet)", edge, 5)
step("Reposo 20 s", lambda: time.sleep(0.2), 100)

heavy = sorted(m for m in ("torch", "kokoro", "faster_whisper", "ctranslate2", "onnxruntime", "transformers",
                           "PyQt6.QtWebEngineWidgets", "cv2", "scipy", "pandas") if m in sys.modules)
print("Módulos pesados cargados:", heavy or "ninguno")
out = Path(__file__).with_name("perfil_memoria_resultado.json")
out.write_text(json.dumps({"filas": ROWS, "pesados": heavy}, ensure_ascii=False, indent=1), encoding="utf-8")
print("Guardado en", out)
WIN.close()
pump()
