"""Sistema: contexto para el modelo, captura (recorte), recordatorios, análisis de
rendimiento, medición Ctrl+F3 y diagnóstico sin datos privados."""
import time
from datetime import datetime, timedelta

from _apoyo import fresh_dir

import tars_cerebro as cerebro
import tars_sistema as S


def test_contexto_del_equipo():
    note = S.system_context({"cpu": 40, "proc_cpu": 1.5, "proc_mb": 210, "game": "cs2.exe",
                             "frame_stats": {"fps": 140, "low1": 90, "stutters": 2}},
                            detailed=True, lights=["Noche"], screen_allowed=True)
    for frag in ("CPU total 40%", "TARS OS usa", "cs2.exe", "140 FPS", "Procesos con más CPU", "Noche",
                 "nunca digas", "no hay captura"):
        assert frag in note, frag
    assert "CAPTURA DE PANTALLA" in S.system_context({}, screen_attached=True)
    assert "NO enviar la captura" in S.system_context({}, screen_declined=True)
    assert "desactivado" in S.system_context({}, screen_allowed=False)


def test_deteccion_de_peticiones():
    for t in ("mira mi pantalla", "qué hay en la pantalla?", "analiza esta ventana", "hazme una captura de pantalla"):
        assert S.wants_screen(t), t
    for t in ("hola", "cuánta cpu uso", "la ventana de mi casa es azul"):
        assert not S.wants_screen(t), t
    assert S.wants_system_detail("¿cómo va el pc?") and not S.wants_system_detail("cuéntame un chiste")


def test_recorte_de_ventana_con_escala():
    assert S.crop_box((100, 50, 1100, 850), (0, 0, 1920, 1080), 1920, 1080) == (100, 50, 1000, 800)
    assert S.crop_box((2000, 0, 2500, 500), (1920, 0, 3840, 1080), 2880, 1620) == (120, 0, 750, 750)
    assert S.crop_box((-50, -50, 30, 30), (0, 0, 100, 100), 100, 100) == (0, 0, 30, 30)
    assert S.crop_box((5000, 5000, 5100, 5100), (0, 0, 100, 100), 100, 100) is None
    assert S.crop_box(None, (0, 0, 1, 1), 1, 1) is None


def test_pantalla_de_qt_para_cada_monitor():
    # datos reales de un equipo con dos monitores al 125 %: Qt llama «LG TV» al segundo
    qt = [("\\\\.\\DISPLAY1", (0, 0, 1536, 864), 1.25), ("LG TV", (-1360, 143, 1088, 614), 1.25)]
    assert S.match_screen(qt, "\\\\.\\DISPLAY1", (0, 0, 1920, 1080)) == 0
    assert S.match_screen(qt, "\\\\.\\DISPLAY2", (-1360, 143, 0, 911)) == 1
    assert S.match_screen(qt, "", (5000, 0, 6920, 1080)) is None
    assert S.match_screen(qt, "", None) is None


def test_recordatorios():
    cfg = {"enabled": True, "agua": {"minutes": 60}, "vista": {"minutes": 20, "enabled": True},
           "moverse": {"minutes": 60}, "dormir": {"enabled": True, "time": "23:30"}}
    t0 = datetime(2026, 10, 26, 18, 0)
    r = S.ReminderScheduler(lambda: cfg, now=t0)
    assert r.tick(t0 + timedelta(minutes=10)) == []
    assert r.tick(t0 + timedelta(minutes=21)) == ["vista"]
    assert r.tick(t0 + timedelta(minutes=61), game_active=True) == []
    assert set(r.tick(t0 + timedelta(minutes=62))) >= {"agua", "moverse"}
    r.tick(t0 + timedelta(minutes=63), idle_s=400)
    assert r.tick(t0 + timedelta(minutes=80)) == []
    assert "dormir" in r.tick(datetime(2026, 10, 26, 23, 31))
    assert "dormir" not in r.tick(datetime(2026, 10, 27, 0, 30))
    cfg["quiet"] = {"enabled": True, "from": "22:00", "to": "08:00"}
    r2 = S.ReminderScheduler(lambda: cfg, now=datetime(2026, 10, 27, 2, 0))
    assert r2.tick(datetime(2026, 10, 27, 3, 30)) == ["dormir"]
    assert r.message("moverse", "TARS", now=r.session_start + timedelta(hours=4))


def test_analisis_de_caidas_y_fps():
    an = S.PerformanceAnalyzer()
    for i in range(40):
        an.feed({"fps": 120, "low1": 90}, {}, now=1000 + i)
    alert = None
    for i in range(6):
        alert = an.feed({"fps": 60, "low1": 40}, {"cpu": 97}, now=1100 + i) or alert
    assert alert and "CPU" in alert["cause"]
    ft = S.FrameTelemetry("x")
    now = time.monotonic()
    ft.samples.extend((now, 16.6) for _ in range(200))
    ft.samples.extend((now, 50.0) for _ in range(3))
    st = ft.stats()
    assert 55 < st["fps"] < 62 and st["stutters"] == 3


def test_monitor_y_su_propio_coste():
    m = S.SystemMonitor(lambda: {"game_mode": "auto"})      # también ejercita la detección de juegos
    time.sleep(3.4)
    snap = m.snapshot()
    m.stop()
    assert snap["proc_mb"] > 5 and "telemetry_cpu_ms" in snap and snap["telemetry_cpu_ms"] < 500


def test_medicion_por_modos():
    r = S.PerfRecorder(fresh_dir())
    r.start()
    for i, mode in enumerate(["reposo"] * 3 + ["juego + voz"] * 2):
        r.rows.append({"t": time.time() - 10 + i, "modo": mode, "cpu_tars": 1.0 + i, "ram_tars_mb": 200,
                       "hilos": 20, "cpu_sistema": 30, "ram_sistema": 50, "gpu": "",
                       "fps_tars": 60 if mode == "reposo" else 12, "pintado_ms": 3.0, "telemetria_ms": 2.0,
                       "telemetria_cpu_ms": 0.8, "latencia_ms": 400, "fps_juego": ""})
    path, summary = r.stop()
    assert path.exists() and set(summary) == {"reposo", "juego + voz"}
    assert summary["juego + voz"]["fps_tars"] == 12 and S.PerfRecorder.describe(summary)
    assert S.PerfRecorder.mode_for("idle", "cs2.exe", True, False) == "juego + voz"
    assert S.PerfRecorder.mode_for("thinking", None, False, True) == "conversación"


def test_diagnostico_sin_datos_privados():
    cerebro.API_BASE_URL, cerebro.MODEL_NAME, cerebro.API_KEY = "http://192.168.1.50:20999/v1", "privado/mod", "clave-xyz-123"
    settings = cerebro.load_settings()
    settings["lights"] = {"enabled": True, "devices": [{"type": "ble_ledlamp", "address": "AA:BB:CC:DD:EE:FF"}]}
    path, text = S.export_diagnostic(settings, extra_lines=["Pantallas: 1"])
    try:
        for bad in ("192.168.1.50", "privado/mod", "clave-xyz-123", "AA:BB:CC"):
            assert bad not in text, bad
        assert "ble_ledlamp×1" in text and "Python" in text and "[Paquetes]" in text
        assert path is None or path.read_text(encoding="utf-8") == text
    finally:
        cerebro.API_BASE_URL = cerebro.MODEL_NAME = cerebro.API_KEY = ""
        if path:
            path.unlink()
