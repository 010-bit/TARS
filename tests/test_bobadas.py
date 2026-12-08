"""Bobadas: easter eggs, Konami, roaster, etiquetas del copiloto, museo y funeral (sin red ni Qt)."""
import base64
import random

from _apoyo import fresh_dir

import tars_bobadas as B
import tars_juegos as J


def test_easter_eggs_solo_con_el_mensaje_exacto():
    rng = random.Random(1)
    egg = B.easter_egg("TARS, abre las compuertas", 60, 90, rng)
    assert egg and "compuertas" in egg["reply"] and egg["effect"] is None
    assert B.easter_egg("haz una voltereta")["effect"] == "spin"
    assert B.easter_egg("Autodestrucción")["effect"] == "flash"
    assert "42" in B.easter_egg("¿cuál es el sentido de la vida?", 70, 90)["reply"]
    # preguntas y órdenes de verdad nunca se las come un chiste
    for text in ("abre las compuertas del garaje con el script que hicimos ayer por favor y dime si funciona bien",
                 "explícame el sentido de la vida según Aristóteles", "gira el vídeo 90 grados", "hola", ""):
        assert B.easter_egg(text) is None, text


def test_codigo_konami():
    k = B.Konami()
    seq = list(B.KONAMI)
    assert [k.feed(x) for x in seq] == [False] * 9 + [True]
    assert not any(k.feed(x) for x in ["up", "down", "b", "a"])              # incompleto
    assert [k.feed(x) for x in ["up"] + seq][-1] is True                      # un ↑ de más no lo estropea
    assert not any(k.feed(x) for x in seq[:5] + [""] + seq[5:])              # otra tecla en medio: no vale


def test_roaster_usa_datos_reales_y_respeta_exclusiones():
    wins = [{"process": "chrome.exe", "title": "YouTube - 10 horas de lluvia"},
            {"process": "chrome.exe", "title": "Banco Ejemplo - Mi cuenta"},
            {"process": "chrome.exe", "title": "Stack Overflow"},
            {"process": "Code.exe", "title": "tars_cerebro.py - TARS"}]
    home = fresh_dir()
    (home / "Desktop").mkdir()
    for i in range(7):
        (home / "Desktop" / f"cosa{i}.txt").write_text("x")
    f = B.roast_facts(wins, {"ram": 91.0, "cpu": 12.0}, exclude=["banco"], top_processes=["chrome.exe ×20 2100 MB"],
                      home=home, uptime_h=52)
    assert f["ventanas"] == 4 and f["iconos_escritorio"] == 7 and f["descargas"] is None
    assert f["repetidas"] == {"chrome": 3} and not any("Banco" in x for x in f["lista"])   # lo excluido no sale
    prompt = B.roast_prompt(f, 60)
    assert "Ventanas abiertas: 4" in prompt and "chrome ×3" in prompt and "52 h" in prompt and "80 %" in prompt
    assert "Banco" not in prompt
    local = B.roast_local(f)
    assert "4 ventanas" in local and "7 cosas" in local


def test_etiquetas_del_copiloto():
    assert B.split_tag("[LOGRO] ¡Baja triple! El enemigo pide vacaciones.") == ("logro", "¡Baja triple! El enemigo pide vacaciones.")
    assert B.split_tag("[muerte]: El suelo te echaba de menos.")[0] == "muerte"
    assert B.split_tag("(DERROTA) Se intentó.")[0] == "derrota"
    assert B.split_tag("Recarga antes de asomarte.") == ("aviso", "Recarga antes de asomarte.")
    assert J.clean_tip("[AVISO] Recarga antes de asomarte.") == "Recarga antes de asomarte."
    assert J.clean_tip("[LOGRO] NADA") is None
    p = J.tip_prompt("halo", 3, [], 75)
    assert all(t in p for t in ("[MUERTE]", "[LOGRO]", "[VICTORIA]", "[DERROTA]", "[AVISO]"))
    s = J.SessionLog("halo", "Halo Infinite")
    for kind in ("muerte", "muerte", "logro", "victoria", "derrota"):
        s.event(kind)
    summary = s.summary()
    assert (summary["muertes"], summary["logros"], summary["victorias"], summary["derrotas"]) == (2, 2, 1, 1)
    assert any("2 muertes" in line for line in J.SessionLog.describe(summary))


def test_museo_guarda_limita_y_crea_la_galeria():
    folder = fresh_dir() / "museo"
    m = B.Museum(folder, max_items=3)
    jpg = base64.b64encode(b"\xff\xd8\xff\xe0" + b"x" * 400).decode()
    assert m.save("Halo Infinite", "logro", "¡Baja triple!", "no-es-una-imagen") is None
    import time
    t0 = time.time() - 600
    paths = [m.save("Halo: Infinite", "logro", f"Momento <{i}>", jpg, now=time.localtime(t0 + i * 60)) for i in range(5)]
    assert all(paths) and len(m.items()) == 3                                # tope: se van las más antiguas
    assert not paths[0].exists() and paths[-1].exists() and paths[-1].parent.name == "Halo Infinite"
    page = m.build_gallery()
    html = page.read_text(encoding="utf-8")
    assert page.name == "index.html" and html.count("<figure>") == 3 and "Momento &lt;4&gt;" in html
    assert "http" not in html.replace("http-equiv", "")                      # página local: nada de internet
    assert "Todavía no hay nada" in B.Museum(fresh_dir() / "vacio").build_gallery().read_text(encoding="utf-8")


def test_funeral_con_los_datos_de_la_partida():
    stats = {"muertes": 9, "logros": 1, "minutos": 12.4, "ultimo": "Recarga antes de asomarte"}
    p = B.funeral_prompt("Halo Infinite", stats, 60)
    assert "9 muertes" in p and "12 minutos" in p and "Recarga antes de asomarte" in p and "80 %" in p
    local = B.funeral_local("Halo Infinite", stats)
    assert "Halo Infinite" in local and "9 muertes" in local and len(local.splitlines()) == 4
