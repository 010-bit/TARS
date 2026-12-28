"""Ningún módulo usa un nombre global que no existe (el fallo típico al mover código entre mezclas)."""
import builtins
import dis
import importlib
import sys
from pathlib import Path

import _apoyo  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent


def codes(code):
    yield code
    for c in code.co_consts:
        if hasattr(c, "co_code"):
            yield from codes(c)


def test_sin_nombres_globales_perdidos():
    lost = []
    for path in sorted(ROOT.glob("tars_*.py")):
        mod = importlib.import_module(path.stem)
        top = compile(path.read_text(encoding="utf-8-sig"), path.name, "exec")
        assigned = {i.argval for c in codes(top) for i in dis.get_instructions(c) if i.opname == "STORE_GLOBAL"}
        if not sys.platform.startswith("win"):           # lo que el módulo solo define dentro de «if IS_WINDOWS»
            assigned |= {i.argval for i in dis.get_instructions(top) if i.opname == "STORE_NAME"}
        for code in codes(top):
            for ins in dis.get_instructions(code):
                if ins.opname == "LOAD_GLOBAL" and ins.argval not in assigned and \
                        not hasattr(mod, ins.argval) and not hasattr(builtins, ins.argval):
                    lost.append(f"{path.name} · {code.co_name}: {ins.argval}")
    assert not lost, sorted(set(lost))
