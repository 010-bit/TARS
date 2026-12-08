"""Ejecuta todas las pruebas sin necesitar pytest:

    python tests/run_tests.py            todas
    python tests/run_tests.py memoria    solo los archivos que contienen «memoria»

(Con pytest instalado también vale: python -m pytest tests)
Devuelve código 0 si todo pasa. Nunca toca tus datos, tu servidor ni tus luces: ver _apoyo.py.
"""
import importlib
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import _apoyo  # noqa: E402  (prepara el entorno aislado antes de importar TARS)


def main(argv):
    filters = [a for a in argv if not a.startswith("-")]
    files = sorted(p for p in HERE.glob("test_*.py") if not filters or any(f in p.stem for f in filters))
    passed = failed = skipped = 0
    failures = []
    t0 = time.perf_counter()
    for path in files:
        try:
            mod = importlib.import_module(path.stem)
        except _apoyo.Skip as exc:
            print(f"-- {path.stem}: omitido ({exc})")
            skipped += 1
            continue
        except Exception:
            failed += 1
            failures.append((path.stem, traceback.format_exc()))
            print(f"!! {path.stem}: no se pudo importar")
            continue
        tests = [(n, f) for n, f in vars(mod).items() if n.startswith("test_") and callable(f)]
        tests.sort(key=lambda nf: nf[1].__code__.co_firstlineno)
        for name, fn in tests:
            start = time.perf_counter()
            try:
                fn()
            except _apoyo.Skip as exc:
                skipped += 1
                print(f"   -  {path.stem}::{name}  (omitida: {exc})")
                continue
            except Exception:
                failed += 1
                failures.append((f"{path.stem}::{name}", traceback.format_exc()))
                print(f"   ✗  {path.stem}::{name}")
                continue
            passed += 1
            print(f"   ✓  {path.stem}::{name}  ({(time.perf_counter() - start) * 1000:.0f} ms)")
        teardown = getattr(mod, "teardown_module", None)
        if callable(teardown):
            try:
                teardown()
            except Exception:
                traceback.print_exc()
    for name, tb in failures:
        print("\n" + "=" * 70 + f"\nFALLO: {name}\n" + tb)
    print(f"\n{passed} correctas · {failed} fallidas · {skipped} omitidas · {time.perf_counter() - t0:.1f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    code = main(sys.argv[1:])
    sys.stdout.flush()
    import os
    os._exit(code)          # no esperar a hilos de fondo (monitor, luces) al terminar
