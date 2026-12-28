"""TARS · arrancar con Windows (clave «Run» del usuario, sin permisos de administrador).

Si TARS está empaquetado (TARS.exe) se registra el .exe; si no, pythonw.exe + tars.py
(sin ventana de consola). Se puede activar en ⚙ AJUSTES → ASISTENTE → INICIO.

También abre TARS a la hora de una rutina: una sola tarea del Programador de tareas de Windows, del usuario y
sin permisos de administrador, con las horas de las rutinas activas. Se activa en F8 → Rutinas.
"""
from __future__ import annotations

import hashlib
import logging
import os
import subprocess
import sys
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

import tars_rutinas as rutinas

LOGGER = logging.getLogger("tars.inicio")
IS_WINDOWS = sys.platform.startswith("win")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "TARS OS"
HERE = Path(__file__).resolve().parent


def _runner():
    """(programa, script): TARS.exe solo, o pythonw.exe con tars.py."""
    if getattr(sys, "frozen", False):                     # TARS.exe (PyInstaller)
        return sys.executable, None
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    return str(pyw if pyw.exists() else exe), str(HERE / "tars.py")


def launch_command(extra="--inicio"):
    """Cómo se abre TARS al iniciar sesión."""
    exe, script = _runner()
    return (f'"{exe}" ' + (f'"{script}" ' if script else "") + extra).strip()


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


# ---------------------------------------------------------------- abrir TARS a la hora de una rutina
WAKE_ARG = "--rutinas"
_XML_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_wake_lock = threading.Lock()
_wake_done = None                    # lo último que se dejó programado: (orden, horas); None = no se sabe


def started_for_routines(argv=None):
    return WAKE_ARG in (sys.argv if argv is None else argv)


def _custom_data():
    """La carpeta de datos, solo si no es la normal: la tarea tiene que abrir TARS con esa misma."""
    return os.getenv("TARS_DATA_DIR") or None


def wake_task_name():
    user = "".join(ch for ch in (os.getenv("USERNAME") or "usuario") if ch.isalnum())
    data = _custom_data()
    return f"TARS OS rutinas {user}" + (" " + hashlib.sha256(data.encode()).hexdigest()[:8] if data else "")


def wake_slots(rows):
    """Horas a las que hay que abrir TARS: [("07:30", (0, 1))…]. Las de «cada N horas» no cuentan: harían
    que TARS se volviera a abrir todo el día después de cerrarlo."""
    slots = {}
    for r in rows:
        if r["activa"] and r["cuando"]["tipo"] == "dias":
            slots.setdefault(r["cuando"]["hora"], set()).update(r["cuando"]["dias"])
    return [(h, tuple(sorted(d))) for h, d in sorted(slots.items())]


def _wake_command():
    exe, script = _runner()
    data = _custom_data()
    args = ([script] if script else []) + [WAKE_ARG] + (["--datos", data] if data else [])
    return exe, subprocess.list2cmdline(args)


def wake_xml(slots, now=None):
    now = now or datetime.now()
    exe, args = _wake_command()
    triggers = ""
    for hour, days in slots:
        # empieza en la próxima vez: con una fecha pasada, Windows la daría por perdida y abriría TARS ya
        start = rutinas.next_due({"cuando": {"tipo": "dias", "hora": hour, "dias": list(days)}}, now)
        triggers += (f"<CalendarTrigger><StartBoundary>{start:%Y-%m-%dT%H:%M:%S}</StartBoundary><Enabled>true</Enabled>"
                     "<ScheduleByWeek><DaysOfWeek>" + "".join(f"<{_XML_DAYS[d]} />" for d in days) +
                     "</DaysOfWeek><WeeksInterval>1</WeeksInterval></ScheduleByWeek></CalendarTrigger>")
    return ('<?xml version="1.0" encoding="UTF-16"?>\n'
            '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">'
            "<RegistrationInfo><Description>Abre TARS a la hora de tus rutinas. Se quita en TARS: F8, Rutinas."
            f"</Description></RegistrationInfo><Triggers>{triggers}</Triggers>"
            '<Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType>'
            "<RunLevel>LeastPrivilege</RunLevel></Principal></Principals>"
            # con batería también; sin límite de tiempo (por defecto Windows cerraría TARS a los 3 días);
            # prioridad normal (la de fábrica de las tareas es más baja y TARS iría a tirones)
            "<Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>"
            "<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>"
            "<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><StartWhenAvailable>true</StartWhenAvailable>"
            "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit><Priority>5</Priority></Settings>"
            f'<Actions Context="Author"><Exec><Command>{escape(exe)}</Command><Arguments>{escape(args)}</Arguments>'
            f"<WorkingDirectory>{escape(str(Path(exe).parent))}</WorkingDirectory></Exec></Actions></Task>")


def _schtasks(*args):
    """(ok, salida) de schtasks.exe, sin ventana de consola."""
    r = subprocess.run(["schtasks.exe", *args], capture_output=True, timeout=10, stdin=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode == 0, (r.stdout + r.stderr).decode("mbcs" if IS_WINDOWS else "utf-8", "replace").strip()


def wake_stale(rows):
    """¿Lo programado en Windows ya no coincide con las rutinas?"""
    return _wake_done != (_wake_command(), wake_slots(rows))


def sync_wake(get_rows):
    """Deja en Windows las horas de las rutinas activas (o ninguna). Lanza OSError si Windows no quiere."""
    global _wake_done
    if not IS_WINDOWS:
        raise OSError("solo está disponible en Windows")
    with _wake_lock:                                      # las rutinas se leen aquí: manda siempre lo último
        want = (_wake_command(), wake_slots(get_rows()))
        if want == _wake_done:
            return
        if not want[1]:
            _remove()
        else:
            fd, path = tempfile.mkstemp(suffix=".xml", prefix="tars-rutinas-")
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(wake_xml(want[1]).encode("utf-16"))
                try:
                    ok, out = _schtasks("/Create", "/TN", wake_task_name(), "/XML", path, "/F")
                except subprocess.TimeoutExpired:
                    ok, out = False, "Windows no contestó"
            finally:
                os.unlink(path)
            if not ok:
                raise OSError(out[:200] or "Windows no aceptó la tarea")
        _wake_done = want


def _remove():
    try:
        if not _schtasks("/Query", "/TN", wake_task_name())[0]:
            return                                        # no había
        ok, out = _schtasks("/Delete", "/TN", wake_task_name(), "/F")
    except subprocess.TimeoutExpired:
        ok, out = False, "Windows no contestó"
    if not ok:
        raise OSError(out[:200] or "Windows no quiso quitar la tarea")


def remove_wake():
    global _wake_done
    if not IS_WINDOWS:
        return
    with _wake_lock:
        _remove()
        _wake_done = None
