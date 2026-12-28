"""TARS OS — lanzador oficial (único punto de entrada).

    python tars.py                  interfaz completa
    python tars.py --consola        chat en la terminal (mismo cerebro y ajustes)
    python tars.py --voz "texto"    prueba rápida de la voz
    python tars.py --diagnostico    informe del equipo para reportar fallos (sin claves ni chats)
    python tars.py --version
    python tars.py --inicio         (lo usa el arranque con Windows; respeta «iniciar minimizado»)
    python tars.py --rutinas        (lo usa Windows a la hora de una rutina; si no toca nada, no abre nada)
    python tars.py --datos CARPETA  usa otra carpeta de datos en vez de ~/.tars

Empaquetado como TARS.exe (ver build_exe.ps1) funciona igual: TARS.exe --consola, etc.

Antes de abrir nada comprueba la versión de Python y las dependencias, y explica qué instalar
si falta algo. El prototipo de consola que hubo antes en este archivo ya no existe: TARS no
trae ninguna URL, modelo ni clave en el código (se configuran en ⚙ AJUSTES → CONEXIÓN).
"""
import importlib.util
import os
import sys

FROZEN = getattr(sys, "frozen", False)                       # TARS.exe (PyInstaller)
HERE = os.path.dirname(sys.executable if FROZEN else os.path.abspath(__file__))
if sys.stdout is None or sys.stderr is None:                 # .exe sin consola / pythonw: sin salida estándar
    _null = open(os.devnull, "w", encoding="utf-8")
    sys.stdout = sys.stdout or _null
    sys.stderr = sys.stderr or _null
if HERE not in sys.path:
    sys.path.insert(0, HERE)

REQUIRED = {"PyQt6": "PyQt6", "openai": "openai", "psutil": "psutil", "numpy": "numpy"}
OPTIONAL = {
    "keyring": ("keyring", "guardar la clave protegida", "requirements.txt"),
    "kokoro": ("kokoro", "voz local Kokoro", "requirements-voz.txt"),
    "faster_whisper": ("faster-whisper", "micrófono", "requirements-microfono.txt"),
    "bleak": ("bleak", "luces Bluetooth", "requirements-extras.txt"),
    "pynvml": ("nvidia-ml-py", "lectura de GPU NVIDIA", "requirements-extras.txt"),
}


def _has(module):
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def check_environment(strict=True):
    """Devuelve una lista de problemas que impiden arrancar (vacía si todo está bien)."""
    problems = []
    if sys.version_info < (3, 10):
        problems.append(f"TARS necesita Python 3.10, 3.11 o 3.12 (tienes {sys.version.split()[0]}).")
    missing = [pip for mod, pip in REQUIRED.items() if not _has(mod)]
    if missing:
        problems.append("Faltan dependencias: " + ", ".join(missing) +
                        ".\n  Instálalas con:  python -m pip install -r requirements.txt")
    return problems


def optional_report():
    lines = []
    for mod, (pip, what, req) in OPTIONAL.items():
        ok = _has(mod)
        lines.append(f"  {'✓' if ok else '·'} {what:<28} {'instalado' if ok else 'pip install -r ' + req}")
    if sys.version_info >= (3, 13):
        lines.append("  ! Python 3.13+: Kokoro y faster-whisper aún no son compatibles; usa 3.10–3.12 para voz.")
    return lines


def _show_problems(problems):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, "TARS no puede arrancar todavía:\n\n" + "\n".join(problems),
                                         "TARS OS", 0x10)
    except Exception:
        pass


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--datos" in argv[:-1]:                                # antes de importar nada que lea los datos
        os.environ["TARS_DATA_DIR"] = argv[argv.index("--datos") + 1]
    if "--version" in argv:
        import tars_cerebro
        print(f"TARS OS {tars_cerebro.VERSION}")
        return 0
    problems = [] if FROZEN else check_environment()          # el .exe ya trae sus dependencias
    if problems and "--diagnostico" not in argv:
        if not sys.stdin or not sys.stdin.isatty():           # abierto con doble clic (pythonw)
            _show_problems(problems)
        print("TARS no puede arrancar todavía:\n")
        for p in problems:
            print("  • " + p)
        print("\nOpcionales:")
        print("\n".join(optional_report()))
        return 1
    if "--diagnostico" in argv:
        import tars_sistema
        path, text = tars_sistema.export_diagnostic()
        print(text)
        print(f"\nGuardado en: {path}" if path else "")
        return 0
    if "--consola" in argv:
        import tars_cerebro
        return tars_cerebro.main() or 0
    if "--voz" in argv:
        import tars_voz
        i = argv.index("--voz")
        return tars_voz.main(argv[i + 1:]) or 0
    import tars_interface
    return tars_interface.main()


if __name__ == "__main__":
    sys.exit(main())
