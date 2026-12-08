"""Modos de actividad sin ventanas: órdenes, prioridades del cambio automático y ediciones."""
import tars_comandos as C
import tars_modos as M


def test_ordenes_de_modo():
    p = lambda t: M.parse(C.norm(t))  # noqa: E731
    assert p("modo estudio") == ("set", "estudio") and p("activa el modo trabajo") == ("set", "trabajo")
    assert p("pon el modo descanso") == ("set", "descanso") and p("modo privado") == ("set", "privacidad")
    assert p("modo juego") == ("set", "juego") and p("entra en modo gaming") == ("set", "juego")
    assert p("sal del modo") == ("off", None) and p("modo normal") == ("off", None)
    assert p("qué modos hay") == ("list", None)
    assert p("no cambies de modo solo") == ("auto_off", None) and p("activa los modos automáticos") == ("auto_on", None)
    for t in ("sal del modo foco", "modo foco", "quita el modo bruce wayne", "me gusta estudiar historia",
              "desactiva el modo partida"):
        assert p(t) in (None,) or p(t)[0] not in ("set", "off"), t
    assert C.parse("modo estudio", {})["kind"] == "mode"
    assert C.parse("activa el modo noche", {}) is None or C.parse("activa el modo noche", {})["kind"] != "mode"
    assert M.parse("activa el modo estudio", ["estudio"]) is None             # si es una escena de luces, manda la escena
    assert C.parse("modo foco", {})["kind"] == "focus"                       # lo de antes sigue igual
    assert C.parse("mis estadísticas", {})["kind"] == "game_stats"
    assert C.parse("centro de privacidad", {})["kind"] == "privacy_center"
    assert C.parse("estadísticas del pc", {}) is None or C.parse("estadísticas del pc", {})["kind"] != "game_stats"


def test_prioridad_del_cambio_automatico():
    t = lambda **k: M.auto_target(**dict(dict(game=False, private=False, hour=15, active=None, reason=None), **k))  # noqa: E731
    assert t() == (None, None)
    assert t(game=True) == ("juego", "game")
    assert t(game=True, private=True) == ("privacidad", "private")           # privacidad manda
    assert t(hour=23) == ("descanso", "night") and t(hour=3) == ("descanso", "night")
    assert t(hour=23, active="trabajo") == (None, None)                     # de noche no pisa tu modo
    assert t(hour=23, game=True) == ("juego", "game")
    assert t(game=True, skip={"game": True}) == (None, None)                 # lo quitaste a mano
    assert M.is_night(23) and M.is_night(5) and not M.is_night(6) and not M.is_night(22)


def test_ediciones_y_descripcion():
    cfg = {"custom": {"estudio": {"humor": 50, "voice": None, "raro": 1}}}
    ov = M.overrides("estudio", cfg)
    assert ov["humor"] == 50 and "voice" not in ov and "raro" not in ov and ov["profile"] == "Neural"
    assert M.overrides("privacidad") == {"allow_screen": False}
    assert "sin ver la pantalla" in M.describe("privacidad") and "humor 50 %" in M.describe("estudio", cfg)
    assert M.label("estudio") == "◇ MODO ESTUDIO" and M.label(None) == ""
    c = M.cfg_of({"modes": {"active": "inventado", "auto": False}})
    assert c["active"] is None and c["auto"] is False
    s = {"humor": 40, "appearance": {"core_style": "rings"}, "watch": {"proactive": True}}
    assert M.get(s, "humor") == 40 and M.get(s, "core_style") == "rings" and M.get(s, "watch.proactive") is True
    assert M.get(s, "game.coach") is None
