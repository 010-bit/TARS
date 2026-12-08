"""Modo partida sin ventanas: reconocer el juego, avisos, sitio del círculo e informe."""
import time

import numpy as np

from _apoyo import fresh_dir

import tars_juegos as J


def test_reconoce_los_juegos_del_usuario():
    assert J.identify("HaloInfinite.exe", "Halo Infinite") == "halo"
    assert J.identify("Cyberpunk2077.exe", "Cyberpunk 2077 (C) 2020 by CD Projekt RED") == "cyberpunk"
    assert J.identify("javaw.exe", "Minecraft* 1.20.1 - Singleplayer") == "minecraft"
    assert J.identify("javaw.exe", "IntelliJ IDEA") == "generic"            # otro programa en Java
    assert J.identify("cs2.exe", "Counter-Strike 2") == "generic"
    assert "haloinfinite.exe" in J.KNOWN_PROCESSES and "javaw.exe" not in J.KNOWN_PROCESSES


def test_avisos_cortos_y_sin_repetir():
    p = J.tip_prompt("halo", 3.2, ["Recarga antes de asomarte"], 70)
    assert "Halo Infinite" in p and "3 min" in p and "Recarga antes" in p and "NADA" in p and "70 %" in p
    assert "MORIR" in p and "búrlate con cariño" in p and "NO es un tema serio" in p
    assert J.clean_tip("NADA") is None and J.clean_tip("  nada.") is None and J.clean_tip("") is None
    assert J.clean_tip('TARS: "Escudo roto, a cubierto."') == "Escudo roto, a cubierto."
    long = J.clean_tip(" ".join(["palabra"] * 40))
    assert long.endswith("…") and len(long.split()) <= 22
    assert J.too_similar("Escudo roto: retírate a cubierto", ["Escudo roto, retírate a cubierto ya"])
    assert not J.too_similar("Hay un sniper en la torre", ["Escudo roto, retírate a cubierto"])


def test_el_circulo_evita_el_hud_y_el_centro():
    pl = J.Placer("halo", min_move_s=0)
    pos = pl.choose(now=0)
    prof = J.profile("halo")
    assert not any(J.Placer._inside(pos[0], pos[1], r) for r in prof["hud"])
    assert abs(pos[0] - 0.5) > 0.3 or abs(pos[1] - 0.5) > 0.35                 # lejos de la mira
    # un HUD fijo que aparece donde estaba el círculo hace que se mueva a otro sitio
    h, w = 36, 64
    for i in range(6):
        g = np.random.default_rng(i).random((h, w)).astype(np.float32) * 0.2   # partida que se mueve
        x0, y0 = int(pos[0] * w) - 4, int(pos[1] * h) - 4
        g[max(0, y0):y0 + 9, max(0, x0):x0 + 9] = np.tile([0.0, 1.0], (9, 5))[:, :9][:max(0, y0 + 9) - max(0, y0),
                                                                                    :max(0, x0 + 9) - max(0, x0)]
        pl.feed(g)
    new = pl.choose(now=100)
    assert new != pos and pl.scores[new] < pl.scores[pos]
    assert J.bubble_side(0.95) == "left" and J.bubble_side(0.05) == "right"


def test_minecraft_prefiere_las_esquinas_de_arriba():
    pos = J.Placer("minecraft").choose(now=0)
    assert pos[1] < 0.6 and not (0.28 <= pos[0] <= 0.72 and pos[1] > 0.8)    # nunca sobre la barra rápida


def test_informe_de_partida_real():
    s = J.SessionLog("cyberpunk", "Cyberpunk 2077")
    for i in range(5):
        s.sample({"proc_cpu": 1.0 + i, "cpu": 40, "proc_mb": 300, "gpu": {"util": 90, "vram_used": 3000}}, 24.0)
    s.capture(12.0, 9.0)
    s.answer(2400, "Tienes RAM para un sobrecalentamiento: úsalo.")
    s.answer(1800, None)
    s.start -= 120
    sm = s.summary()
    assert sm["avisos"] == 1 and sm["silencios"] == 1 and round(sm["minutos"]) == 2
    assert sm["cpu_tars_max"] == 5.0 and sm["fps_circulo"] == 24.0 and sm["modelo_ms"] == 2100
    text = " ".join(J.SessionLog.describe(sm))
    assert "Cyberpunk 2077" in text and "CPU media 3.0 %" in text and "2.1 s" in text
    path = s.save(fresh_dir() / "partidas")
    assert path and path.read_text(encoding="utf-8").startswith("t,juego,cpu_tars")
