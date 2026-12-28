"""Ejecuta todas las pruebas sin necesitar pytest:

    python tests/run_tests.py            todas: cada archivo en su propio proceso, varios a la vez
    python tests/run_tests.py memoria    solo los archivos que contienen «memoria»
    python tests/run_tests.py --uno      todo en un solo proceso (más lento; útil para depurar)

(Con pytest instalado también vale: python -m pytest tests)
Devuelve código 0 si todo pasa. Nunca toca tus datos, tu servidor ni tus luces: ver _apoyo.py.
"""
import importlib
import os
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))



def parallel(files):
    """Un proceso por archivo (cada uno con su carpeta de datos): más rápido y sin restos entre pruebas."""
    import re
    import subprocess
    from concurrent.futures import ThreadPoolExecutor
    t0 = time.perf_counter()

    def one(path):
        r = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "run_tests.py"), "--uno", "=" + path.stem],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        return path, r
    totals, bad = [0, 0, 0], []
    with ThreadPoolExecutor(max_workers=max(2, min(6, (os.cpu_count() or 4) // 2))) as ex:
        # los archivos grandes primero: así el final no espera por uno solo
        for path, r in ex.map(one, sorted(files, key=lambda p: -p.stat().st_size)):
            print(r.stdout.rstrip())
            m = re.search(r"(\d+) correctas · (\d+) fallidas · (\d+) omitidas", r.stdout)
            if m:
                totals = [a + int(b) for a, b in zip(totals, m.groups())]
            if r.returncode or not m:
                bad.append(path.stem)
                if not m:                                # se cayó sin llegar a contar
                    totals[1] += 1
                    print(r.stderr[-3000:])
    print(f"\nTOTAL: {totals[0]} correctas · {totals[1]} fallidas · {totals[2]} omitidas · "
          f"{time.perf_counter() - t0:.1f} s" + (f"\nCon fallos: {', '.join(bad)}" if bad else ""))
    return 1 if bad else 0


def main(argv):
    if "--uno" not in argv:
        words = [a for a in argv if not a.startswith("-")]
        files = [p for p in HERE.glob("test_*.py") if not words or any(w in p.stem for w in words)]
        if len(files) > 1:
            return parallel(files)
    import _apoyo                    # prepara el entorno aislado antes de importar TARS
    filters = [a for a in argv if not a.startswith("-")]
    files = sorted(p for p in HERE.glob("test_*.py") if not filters or any(
        p.stem == f[1:] if f.startswith("=") else f in p.stem for f in filters))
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
        if os.getenv("GITHUB_ACTIONS"):                  # el motivo, a la vista en la página de la ejecución
            brief = tb[-1500:].replace("%", "%25").replace("\r", "").replace("\n", "%0A")
            print(f"::error title={name.replace('::', ' · ')}::{brief}")
    print(f"\n{passed} correctas · {failed} fallidas · {skipped} omitidas · {time.perf_counter() - t0:.1f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    code = main(sys.argv[1:])
    sys.stdout.flush()
    os._exit(code)          # no esperar a hilos de fondo (monitor, luces) al terminar
