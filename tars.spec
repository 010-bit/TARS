# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller: genera dist\\TARS\\TARS.exe (carpeta, arranque rápido, sin consola).

No lo uses directamente: ejecuta  .\\build_exe.ps1  (o  .\\build_exe.ps1 -Completa  para incluir
la voz local Kokoro y el micrófono, que pesan varios GB por PyTorch).
Nunca se empaqueta config.local.json ni nada de ~/.tars: tus datos privados no entran en el .exe.
"""
import os

COMPLETA = os.environ.get("TARS_BUILD_COMPLETA") == "1"
# Rutas relativas a ESTE archivo (SPECPATH lo define PyInstaller): funciona se lance desde donde se lance.
ROOT = os.path.abspath(globals().get("SPECPATH") or os.getcwd())
ICON = os.path.join(ROOT, "assets", "tars.ico")
if not os.path.isfile(ICON):
    raise SystemExit(f"Falta {ICON}: genera el icono con  python assets/generar_icono.py")
NOTICES = [(os.path.join(ROOT, f), ".") for f in ("LICENSE", "LICENSE-GPL3.txt", "THIRD_PARTY_NOTICES.md")
           if os.path.isfile(os.path.join(ROOT, f))]

# Lo pesado y opcional queda fuera de la versión normal (la voz por servidor sí funciona).
EXCLUDES = ["tkinter", "matplotlib", "IPython", "jupyter", "notebook", "pytest", "PyQt5", "PySide2", "PySide6"]
if not COMPLETA:
    EXCLUDES += ["torch", "torchaudio", "torchvision", "kokoro", "misaki", "spacy", "transformers",
                 "faster_whisper", "ctranslate2", "onnxruntime", "scipy", "pandas", "librosa", "numba"]

HIDDEN = ["keyring.backends.Windows", "win32timezone", "PyQt6.QtNetwork", "PyQt6.QtOpenGL", "PyQt6.QtOpenGLWidgets", "mss", "mss.windows",
          "edge_tts", "aiohttp", "certifi", "zoneinfo", "tzdata"]
if COMPLETA:
    HIDDEN += ["kokoro", "faster_whisper", "sounddevice", "soundfile"]

a = Analysis(
    [os.path.join(ROOT, "tars.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[(ICON, "assets")] + NOTICES,
    hiddenimports=HIDDEN,
    hookspath=[],
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="TARS",
    icon=ICON,
    console=False,
    upx=False,
    version=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="TARS")
