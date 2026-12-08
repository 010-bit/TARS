"""TARS · arrancar con Windows (clave «Run» del usuario, sin permisos de administrador).

Si TARS está empaquetado (TARS.exe) se registra el .exe; si no, pythonw.exe + tars.py
(sin ventana de consola). Se puede activar en ⚙ AJUSTES → ASISTENTE → INICIO.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

LOGGER = logging.getLogger("tars.inicio")
IS_WINDOWS = sys.platform.startswith("win")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "TARS OS"
HERE = Path(__file__).resolve().parent


def launch_command(extra="--inicio"):
    """Cómo se abre TARS al iniciar sesión."""
    if getattr(sys, "frozen", False):                     # TARS.exe (PyInstaller)
        return f'"{sys.executable}" {extra}'.strip()
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    runner = pyw if pyw.exists() else exe
    return f'"{runner}" "{HERE / "tars.py"}" {extra}'.strip()


def is_enabled():
    if not IS_WINDOWS:
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, VALUE)
            return True
    except OSError:
        return False


def set_enabled(on):
    """Devuelve (ok, mensaje)."""
    if not IS_WINDOWS:
        return False, "Arrancar con el sistema solo está disponible en Windows."
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, VALUE, 0, winreg.REG_SZ, launch_command())
            else:
                try:
                    winreg.DeleteValue(k, VALUE)
                except FileNotFoundError:
                    pass
        return True, ("TARS se abrirá al iniciar Windows." if on else "TARS ya no se abrirá al iniciar Windows.")
    except OSError as exc:
        LOGGER.exception("Inicio con Windows")
        return False, f"No pude cambiar el inicio automático: {exc}"


def started_at_login(argv=None):
    return "--inicio" in (sys.argv if argv is None else argv) or bool(os.getenv("TARS_INICIO"))


def refresh():
    """Si el inicio automático está activo pero apunta a otra copia (p. ej. antes era tars.py y
    ahora usas TARS.exe, o moviste la carpeta), se actualiza para abrir ESTA copia."""
    if not IS_WINDOWS or not getattr(sys, "frozen", False) or not is_enabled():
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            current, _ = winreg.QueryValueEx(k, VALUE)
        if current != launch_command():
            return set_enabled(True)[0]
    except OSError:
        pass
    return False
