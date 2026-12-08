"""Estadísticas de partidas: historial, importación de CSV antiguos, comparación y página (sin Qt)."""
import csv
import json
from datetime import datetime

from _apoyo import fresh_dir

import tars_estadisticas as S
import tars_juegos as J
import tars_salidas as O


def summary(mins, deaths=0, wins=0, losses=0, fps=None, temp=None, juego="Halo Infinite"):
    return {"juego": juego, "minutos": mins, "muertes": deaths, "victorias": wins, "derrotas": losses,
            "logros": wins, "avisos": 3, "fps_juego": fps, "gpu_temp_max": temp, "cpu_tars_media": 2.0,
            "ram_tars_mb": 400}


def test_historial_comparacion_y_partidas_cortas():
    d = fresh_dir()
    assert S.record(d, summary(0.4), "halo") is None                 # falso positivo: no cuenta
    assert S.load(d) == []
    e1 = S.record(d, summary(30, deaths=10, wins=1, fps=90, temp=80), "halo", datetime(2026, 12, 1, 20, 0))
    e2 = S.record(d, summary(40, deaths=6, wins=2, fps=100, temp=76), "halo", datetime(2026, 12, 2, 20, 0))
    assert e1["muertes_h"] == 20.0 and e2["fecha"] == "2026-12-02 20:00"
    hist = S.load(d)
    assert len(hist) == 2
    e3 = S.entry(summary(30, deaths=3, wins=3, fps=120, temp=70), "halo")
    lines = S.compare(e3, hist)
    text = "\n".join(lines)
    assert lines[0].startswith("3.ª partida") and "muertes por hora" in text and "mejor que tu media" in text
    assert "FPS del juego: 120" in text and "¡récord!" in text and "temperatura" in text
    assert S.compare(S.entry(summary(20), "minecraft"), hist) == ["Primera partida registrada de Halo Infinite"]
    tg = S.telegram_text(e3, lines)
    assert tg.startswith("🎮 Halo Infinite · 30 min") and "3 muertes" in tg and "3V/0D" in tg
    # una línea rota no tumba el historial
    with (d / S.HISTORY_FILE).open("a", encoding="utf-8") as f:
        f.write("{roto\n")
    assert len(S.load(d)) == 2
    ov = S.overview_text(S.load(d))
    assert "2 partidas" in ov and "Halo Infinite: 2 partidas" in ov and "3V/0D" in ov
    page = S.build_page(d)
    html = page.read_text(encoding="utf-8")
    assert "ESTADÍSTICAS DE PARTIDAS" in html and "<svg" in html and "Halo Infinite" in html
    assert "<script" not in html and "cdn" not in html                    # sin internet ni scripts


def test_importa_los_csv_de_versiones_anteriores():
    d = fresh_dir()
    with (d / "20261109-0013-halo.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["t", "juego", "cpu_tars", "ram_tars_mb"])
        w.writeheader()
        for i in range(0, 1800, 2):
            w.writerow({"t": i, "juego": "Halo Infinite", "cpu_tars": 2.5, "ram_tars_mb": 500})
    (d / "20261111-0003-generic.csv").write_text("t,juego,cpu_tars,ram_tars_mb\n0.5,un juego,1,400\n",
                                                 encoding="utf-8")            # 0 min: no cuenta
    hist = S.load(d)
    assert len(hist) == 1 and hist[0]["clave"] == "halo" and hist[0]["minutos"] == 30.0
    assert hist[0]["fecha"] == "2026-11-09 00:13"
    assert json.loads((d / S.HISTORY_FILE).read_text(encoding="utf-8").splitlines()[0])["juego"] == "Halo Infinite"


def test_informe_con_rendimiento_del_juego():
    s = J.SessionLog("halo", "Halo Infinite")
    for fps in (90, 100, 110):
        s.sample({"proc_cpu": 2, "cpu": 40, "proc_mb": 400, "gpu": {"util": 95, "temp": 78, "vram_used": 3000},
                  "frame_stats": {"fps": fps, "low1": fps - 30}})
    sm = s.summary()
    assert sm["fps_juego"] == 100 and sm["fps_low1"] == 70 and sm["gpu_temp_max"] == 78 and sm["clave"] == "halo"
    text = "\n".join(J.SessionLog.describe(sm))
    assert "100 FPS medios (1 % bajo 70)" in text and "máx. 78 °C" in text
    assert "fps_juego" in J.SessionLog.FIELDS and "gpu_temp" in J.SessionLog.FIELDS


def test_registro_de_salidas():
    O.LAST.clear()
    assert O.ago("voz") == "nunca desde que abriste TARS"
    O.note("voz")
    assert O.ago("voz").startswith("hace ") and O.COUNT["voz"] >= 1
    assert O.ago("voz", now=O.LAST["voz"] + 130) == "hace 2 min"
    img = [{"role": "user", "content": [{"type": "text", "text": "x"}, {"type": "image_url", "image_url": {}}]}]
    assert O.has_image(img) and not O.has_image([{"role": "user", "content": "hola"}])
