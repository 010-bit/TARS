"""Perfil de pintado: cuánto cuesta cada fotograma por tema y capa (sin abrir ventanas).

    python tests/perfil_render.py [ancho alto] [fotogramas]

No es una prueba (no empieza por test_): es una herramienta para medir antes de optimizar.
Usa el mismo entorno aislado que las pruebas (no toca tus datos ni tu servidor).
"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _apoyo  # noqa: E402,F401

from PyQt6.QtWidgets import QApplication  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith("-")]
W, H = (int(args[0]), int(args[1])) if len(args) >= 2 else (1920, 1080)
N = int(args[2]) if len(args) >= 3 else 40

import tars_interface as ui  # noqa: E402

ui.TarsWindow.open_settings = lambda self, *a, **k: None      # sin el diálogo de primer arranque encima
if "--captura" in sys.argv:
    ui.sistema.exclude_from_capture = lambda hwnd: False        # que TARS salga en la captura

app = QApplication.instance() or QApplication([])
win = ui.TarsWindow()
if "--captura" in sys.argv or "--pantalla" in sys.argv:
    from PyQt6.QtCore import Qt as _Qt
    win.setWindowFlag(_Qt.WindowType.WindowStaysOnTopHint, True)   # delante de todo mientras se mide
if "--pantalla" in sys.argv:                          # en tu monitor real, a pantalla completa (con tu escala)
    win.showFullScreen()
else:
    win.showNormal()
    win.resize(W, H)
for i in range(30):                                   # llenar el chat como en uso real
    win._write_cmd(None, f"pregunta de prueba número {i} con algo de texto")
    win._write_local_reply("Respuesta de TARS con varias frases para que el chat tenga contenido real. " * 3)
if "--sin-paneles" in sys.argv:
    for name in ("panel_stats", "panel_config", "panel_chat"):
        getattr(win, name).hide()
if "--sin-chat" in sys.argv:
    win.panel_chat.hide()
for _ in range(20):                                   # esperar a que los fondos se generen
    app.processEvents()
    win.update_logic()
    time.sleep(0.1)


def measure_real(label, n=N * 3):
    """Como en pantalla: lógica + bucle de eventos (repinta solo lo marcado como sucio)."""
    for _ in range(5):
        win.update_logic()
        app.processEvents()
    a, c0 = time.perf_counter(), time.process_time()
    for _ in range(n):
        win.update_logic()
        app.processEvents()
    wall = (time.perf_counter() - a) / n * 1000
    cpu = (time.process_time() - c0) / n * 1000
    print(f"{label:40} {wall:6.1f} ms/fotograma ({1000 / max(wall, 0.01):5.0f} FPS posibles) · CPU {cpu:5.1f} ms")


def measure(label, n=N):
    app.processEvents()
    win.update_logic()
    win.core_widget.perf_ms = {k: 0.0 for k in win.core_widget.perf_ms}
    t_logic = t_paint = 0.0
    layers = {k: 0.0 for k in win.core_widget.perf_ms}
    for _ in range(n):
        a = time.perf_counter()
        win.update_logic()
        b = time.perf_counter()
        win.grab()                                    # repinta la ventana entera con sus hijos
        c = time.perf_counter()
        t_logic += b - a
        t_paint += c - b
        for k, v in win.core_widget.perf_ms.items():
            layers[k] += v
    core = win.core_widget.grab
    a = time.perf_counter()
    for _ in range(10):
        core()
    only_core = (time.perf_counter() - a) / 10
    panels = {}
    for name in ("panel_stats", "panel_config", "panel_chat"):
        wdg = getattr(win, name, None)
        if wdg is None:
            continue
        a = time.perf_counter()
        for _ in range(10):
            wdg.grab()
        panels[name] = (time.perf_counter() - a) / 10 * 1000
    ms = t_paint / n * 1000
    print(f"{label:34} total {ms:6.1f} ms/f ({1000 / max(ms, 0.01):5.0f} FPS máx) · lógica {t_logic / n * 1000:4.1f} ms"
          f" · solo núcleo {only_core * 1000:5.1f} ms · capas " +
          " ".join(f"{k} {v / n:4.1f}" for k, v in layers.items()) +
          " · paneles " + " ".join(f"{k[6:]} {v:4.1f}" for k, v in panels.items()))


app.processEvents()
print(f"Ventana {win.width()}×{win.height()} lógicos · escala {win.devicePixelRatioF():.2f} · "
      f"plataforma {app.platformName()} · núcleo {'GPU (OpenGL)' if win.core_widget.gl else 'software'}")
print("GPU:", getattr(win.core_widget, "gl_info", "") or "—")
print(f"Resolución {W}×{H}, {N} fotogramas por caso · hilo escena {os.getenv('TARSPERF_SCENE_THREAD', '1')} · "
      f"formato {os.getenv('TARSPERF_SCENE_FORMAT', 'rgb32')} · switch {sys.getswitchinterval()}\n")
if "--cprofile" in sys.argv and "--real" not in sys.argv and "--ritmo" not in sys.argv:
    import cProfile
    import pstats
    combo = win.theme_combo
    for i in range(combo.count()):
        combo.setCurrentIndex(i)
        for _ in range(15):
            app.processEvents()
            win.update_logic()
            time.sleep(0.05)
        pr = cProfile.Profile()
        pr.enable()
        for _ in range(N):
            win.update_logic()
            win.grab()
        pr.disable()
        print("=" * 30, combo.itemText(i))
        st = pstats.Stats(pr)
        st.sort_stats("tottime").print_stats(18)
    sys.stdout.flush()
    os._exit(0)
if "--desglose" in sys.argv:
    # ¿Dónde va cada milisegundo de un fotograma? Se envuelven los paintEvent y la lógica.
    import tars_hud
    acc = {"lógica": 0.0, "núcleo.paint": 0.0, "widgets.paint": 0.0, "texto (chat)": 0.0, "total": 0.0}

    def wrap(cls, name, key):
        orig = getattr(cls, name)

        def f(self, *a):
            t0 = time.perf_counter()
            try:
                return orig(self, *a)
            finally:
                acc[key] += time.perf_counter() - t0
        setattr(cls, name, f)
    wrap(tars_hud._CoreBase, "_paint_frame", "núcleo.paint")
    counts = {"rehechos": 0, "copias": 0}
    for cls in (tars_hud.HUDPanel, tars_hud.HUDBar, tars_hud.HUDButton, tars_hud.InputFrame):
        orig_pc = cls._paint_chrome

        def pc(self, *a, _o=orig_pc):
            counts["rehechos"] += 1
            return _o(self, *a)
        cls._paint_chrome = pc
    orig_pe = tars_hud.CachedChrome.paintEvent

    def pe(self, *a):
        counts["copias"] += 1
        return orig_pe(self, *a)
    tars_hud.CachedChrome.paintEvent = pe
    wrap(tars_hud.CachedChrome, "paintEvent", "widgets.paint")
    from PyQt6.QtWidgets import QTextBrowser
    win.show()
    pf = ui.section("performance")
    pf["adaptive"] = False
    pf["bg_fps"] = 60
    combo = win.theme_combo
    for i in range(combo.count()):
        combo.setCurrentIndex(i)
        for _ in range(30):
            win.update_logic()
            app.processEvents()
        for k in acc:
            acc[k] = 0.0
        counts["rehechos"] = counts["copias"] = 0
        layers = {k: 0.0 for k in win.core_widget.perf_ms}
        n = 120
        for _ in range(n):
            t0 = time.perf_counter()
            win.update_logic()
            t1 = time.perf_counter()
            app.processEvents()
            t2 = time.perf_counter()
            acc["lógica"] += t1 - t0
            acc["total"] += t2 - t0
            for k, v in win.core_widget.perf_ms.items():
                layers[k] += v
        other = acc["total"] - acc["lógica"] - acc["núcleo.paint"] - acc["widgets.paint"]
        print(f"{combo.itemText(i):38} " + " · ".join(f"{k} {v / n * 1000:5.1f}" for k, v in acc.items() if k != "texto (chat)")
              + f" · Qt/resto {other / n * 1000:5.1f} ms   | capas núcleo: " +
              " ".join(f"{k} {v / n:4.1f}" for k, v in layers.items()) + " | dentro del núcleo: " +
              " ".join(f"{k} {v:4.1f}" for k, v in win.core_widget.core_ms.items()) +
              f" | widgets por fotograma: {counts['copias'] / n:.1f} pintados, {counts['rehechos'] / n:.1f} rehechos")
        if "--captura" in sys.argv:
            shot = win.screen().grabWindow(0)
            out = Path(__file__).resolve().parent / f"captura_{i + 1}_{'gpu' if win.core_widget.gl else 'cpu'}.png"
            shot.save(str(out))
    sys.stdout.flush()
    os._exit(0)
if "--ritmo" in sys.argv:
    # Como en uso real: el temporizador de TARS marca el ritmo; se mide FPS y % de CPU.
    from PyQt6.QtCore import QEventLoop, QTimer
    win.show()
    pf = ui.section("performance")
    pf["adaptive"] = False
    pf["bg_fps"] = 60
    combo = win.theme_combo

    import psutil
    import threading as _th

    def thread_cpu():
        return {t.id: t.user_time + t.system_time for t in psutil.Process().threads()}

    def names():
        return {t.native_id: t.name for t in _th.enumerate()}

    def run(seconds=4.0):
        before = thread_cpu()
        loop = QEventLoop()
        f0, c0, w0, m0 = win.frame, time.process_time(), time.perf_counter(), time.thread_time()
        QTimer.singleShot(int(seconds * 1000), loop.quit)
        loop.exec()
        wall = time.perf_counter() - w0
        run.main = (time.thread_time() - m0) / wall * 100
        after, nm = thread_cpu(), names()
        run.threads = sorted(((after[k] - before.get(k, 0)) / wall * 100, nm.get(k, f"nativo-{k}"))
                             for k in after)[::-1][:6]
        return (win.frame - f0) / wall, (time.process_time() - c0) / wall * 100

    if "--cprofile" in sys.argv:
        import cProfile
        import pstats
        _l, fps, scene, panels = ui.estado.QUALITY_PRESETS["equilibrada"]
        pf["fps"] = fps
        win.apply_performance()
        temas = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--temas=")), "1,4")
        for i in [int(x) - 1 for x in temas.split(",")]:
            combo.setCurrentIndex(i)
            run(1.0)
            pr = cProfile.Profile()
            pr.enable()
            got, cpu = run(4.0)
            pr.disable()
            print(f"=== {combo.itemText(i)}: {got:.1f} FPS, CPU {cpu:.0f} %, fotogramas {int(got * 4)}")
            pstats.Stats(pr).sort_stats("tottime").print_stats(25)
        sys.stdout.flush()
        os._exit(0)
    for preset in [x for x in ("maxima", "equilibrada", "ligera") if not [a for a in sys.argv if a.startswith("--solo=")]
                   or f"--solo={x}" in sys.argv]:
        _l, fps, scene, panels = ui.estado.QUALITY_PRESETS[preset]
        pf["fps"] = fps
        ui.estado.set_vis("scene_fps", scene)
        ui.estado.set_vis("panel_fps", panels)
        win.apply_performance()
        print(f"--- Calidad {preset}: núcleo {fps}, escena {scene}, paneles {panels} FPS")
        for i in range(combo.count()):
            combo.setCurrentIndex(i)
            run(1.0)
            got, cpu = run(4.0)
            print(f"   {combo.itemText(i):40} {got:5.1f} FPS reales · CPU total {cpu:5.1f} % · hilo de la "
                  f"interfaz {run.main:5.1f} % de un núcleo")
            print("        hilos: " + ", ".join(f"{n} {v:.0f}%" for v, n in run.threads if v > 1))
    print("GPU usada:", getattr(win.core_widget, "gl_info", "") or "software")
    sys.stdout.flush()
    os._exit(0)
if "--real" in sys.argv:
    win.show()
    combo = win.theme_combo
    for i in range(combo.count()):
        combo.setCurrentIndex(i)
        for _ in range(15):
            app.processEvents()
            win.update_logic()
            time.sleep(0.05)
        win.core_widget.lite = False
        if "--cprofile" in sys.argv:
            import cProfile
            import pstats
            pr = cProfile.Profile()
            pr.enable()
            measure_real(combo.itemText(i))
            pr.disable()
            pstats.Stats(pr).sort_stats("tottime").print_stats(22)
            continue
        measure_real(combo.itemText(i))
        win.core_widget.lite = True
        measure_real(combo.itemText(i) + " · modo juego")
        win.core_widget.lite = False
    sys.stdout.flush()
    os._exit(0)
combo = win.theme_combo
for i in range(combo.count()):
    combo.setCurrentIndex(i)
    for _ in range(15):
        app.processEvents()
        win.update_logic()
        time.sleep(0.05)
    name = combo.itemText(i)
    for comfort in (False, True):
        ui.tars_config["comfort"] = comfort
        win.core_widget.lite = False
        measure(f"{name} · {'cómoda' if comfort else 'cine'}")
    win.core_widget.lite = True
    measure(f"{name} · modo juego")
    win.core_widget.lite = False
sys.stdout.flush()
os._exit(0)
