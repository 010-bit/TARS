"""Órdenes de configuración por chat."""
import tars_comandos as C

CTX = {"humor": 60, "honesty": 90, "profiles": ["TARS", "Control", "Neural"], "theme_names": {"cyberpunk": "Cyberpunk"}}


def test_humor_y_honestidad():
    cases = {"humor al 30": 30, "TARS, humor 75%": 75, "sube el humor": 80, "sé más serio": 35, "sin humor": 0,
             "humor al máximo": 100, "pon el humor en cuarenta": 40}
    for text, want in cases.items():
        r = C.parse(text, CTX)
        assert r and r["key"] == "humor" and r["value"] == want, (text, r)
    for text, want in {"honestidad 100": 100, "sé brutalmente honesto": 100, "más diplomático": 70,
                       "honestidad al 80": 80}.items():
        r = C.parse(text, CTX)
        assert r and r["key"] == "honesty" and r["value"] == want, (text, r)


def test_no_confunde_preguntas_normales():
    for text in ("¿qué opinas del humor británico en las películas de los 90?", "el humor de los 90 era mejor",
                 "cuál es la honestidad intelectual", "mira mi pantalla",
                 "qué es el modo foco en fotografía y cómo se usa en cámaras réflex"):
        assert C.parse(text, CTX) is None, text


def test_perfil_tema_voz_vision_foco_noticias():
    assert C.parse("usa el perfil Control", CTX)["value"] == "Control"
    assert C.parse("cambia al tema cyberpunk", CTX)["value"] == "cyberpunk"      # la clave del selector de temas
    assert C.parse("pon el tema carbono", CTX)["value"] == "carbon"
    assert C.parse("usa el tema bruce wayne", CTX) == {"kind": "theme", "value": "wayne",
                                                        "reply": "Tema wayne. Cambiando de piel."}
    assert C.parse("cállate", CTX) == {"kind": "voice", "value": False, "reply": C.parse("cállate", CTX)["reply"]}
    assert C.parse("deja de mirar mi pantalla", CTX)["value"] is False
    assert C.parse("vigila mi pantalla", CTX)["value"] is True
    assert C.parse("modo foco", CTX)["kind"] == "focus"
    assert C.parse("noticias de tecnología", CTX) == {"kind": "news", "value": "tecnologia", "reply": None}
    assert C.parse("buenos días", CTX)["kind"] == "greet"


def test_bobadas_por_chat():
    assert C.parse("modo Bruce Wayne", CTX) == {"kind": "wayne", "value": True, "reply": C.parse("modo batman", CTX)["reply"]}
    assert C.parse("sal del modo bruce wayne", CTX)["value"] is False
    assert C.parse("abre la sala de control", CTX)["kind"] == "control_room"
    assert C.parse("ponte la cara", CTX) == {"kind": "core", "value": "avatar", "reply": C.parse("activa el avatar", CTX)["reply"]}
    assert C.parse("vuelve al círculo", CTX)["value"] == "full"
    assert C.parse("roastea mi escritorio", CTX)["kind"] == "roast"
    assert C.parse("búrlate de mi pc", CTX)["kind"] == "roast"
    assert C.parse("abre el museo", CTX)["kind"] == "museum" and C.parse("enséñame mis mejores jugadas", CTX)["kind"] == "museum"
    assert C.parse("qué es un museo", CTX) is None                    # una pregunta de verdad va al modelo
