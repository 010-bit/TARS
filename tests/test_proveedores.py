"""Conexión rápida: elegir el mejor modelo de cada servicio y reconocer sus direcciones (sin red)."""
import tars_proveedores as P


def test_elige_el_mejor_modelo_de_cada_servicio():
    gem = ["models/text-embedding-004", "models/gemini-2.5-flash-lite", "models/gemini-2.5-flash",
           "models/gemini-2.5-pro", "models/gemini-2.5-flash-preview-tts", "models/imagen-4.0"]
    assert P.pick_model("gemini", gem) == "gemini-2.5-flash-lite"                          # rápido en el plan gratis
    assert P.pick_model("gemini", gem + ["models/gemini-flash-lite-latest"]) == "gemini-flash-lite-latest"
    assert P.pick_model("gemini", ["models/gemini-9-flash", "models/gemini-9-pro"]) == "gemini-9-flash"   # nombres futuros
    assert P.pick_model("gemini", gem, current="gemini-2.5-pro") == "gemini-2.5-pro"            # se respeta el tuyo
    assert P.pick_model("groq", ["whisper-large-v3", "llama-3.1-8b-instant", "llama-3.3-70b-versatile",
                                 "meta-llama/llama-guard-4-12b"]) == "llama-3.3-70b-versatile"
    assert P.pick_model("openrouter", ["openai/gpt-5", "meta-llama/llama-3.3-70b-instruct:free",
                                       "deepseek/deepseek-chat:free"]).endswith(":free")
    assert P.pick_model("ollama", ["nomic-embed-text", "llama3.2:latest"]) == "llama3.2:latest"
    assert P.pick_model("lmstudio", []) == ""
    assert P.pick_model("groq", []) == "llama-3.3-70b-versatile"                               # sin lista: el de fábrica


def test_reconoce_las_direcciones_y_tiene_todo_lo_necesario():
    assert P.preset_for_url("https://generativelanguage.googleapis.com/v1beta/openai") == "gemini"
    assert P.preset_for_url("HTTP://localhost:11434/v1/") == "ollama"
    assert P.preset_for_url("http://localhost:9999/v1") is None                                 # un servidor propio: no es un preset
    for key in P.ORDER:
        p = P.PRESETS[key]
        assert p["url"].startswith("http") and p["key_url"].startswith("https://") and p["note"]
    assert P.chat_models(["models/a", "models/a", "b-embedding"]) == ["a"]
