"""Prueba REAL: cuánto molesta al «juego» cada forma de capturar la pantalla.

Con la carga 3D (tests/carga_gpu.py) a pantalla completa, captura la pantalla cada segundo con cada
método y mide el tiempo de captura y los FPS / 1 % low / tirones de la carga.

    python tests/prueba_captura_real.py [--segundos 25] [--metodos ninguno,qt,mss,tars]
"""
import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
_APP = None
sys.path.insert(0, str(HERE.parent))


def capturer(method):
    if method == "qt":
        from PyQt6.QtWidgets import QApplication
        global _APP
        _APP = QApplication.instance() or QApplication([])
        sc = _APP.primaryScreen()

        def grab():
            pix = sc.grabWindow(0)
            img = pix.toImage().scaled(960, 540)
            return img.width()
        return grab
    if method == "mss":
        import mss
        s = mss.mss()
        mon = s.monitors[1]

        def grab():
            shot = s.grab(mon)
            return shot.width
        return grab
    if method == "tars":                       # lo que hace TARS: mss + miniatura + JPEG en un hilo
        import tars_captura
        import tars_sistema
        mon = next((m for m in tars_sistema.list_monitors() if m["primary"]), None)
        rect = mon["rect"] if mon else (0, 0, 1920, 1080)

        def grab():
            return tars_captura.capture_job(rect, 960, 72, True)["size"][0]
        return grab
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--segundos", type=float, default=25)
    ap.add_argument("--metodos", default="ninguno,qt,mss,tars")
    ap.add_argument("--cada", type=float, default=1.0)
    ap.add_argument("--iter", type=int, default=110)
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="tars-captura-"))
    out = {}
    for m in a.metodos.split(","):
        try:
            grab = capturer(m)
        except Exception as exc:
            print(f"{m}: no disponible ({type(exc).__name__}: {exc})", flush=True)
            continue
        res_file = tmp / f"{m}.json"
        load = subprocess.Popen([sys.executable, str(HERE / "carga_gpu.py"), "--segundos", str(a.segundos),
                                 "--salida", str(res_file), "--iter", str(a.iter)])
        time.sleep(5)
        times, sizes = [], []
        while load.poll() is None:
            if grab is not None:
                t0 = time.perf_counter()
                try:
                    sizes.append(grab())
                except Exception as exc:
                    sizes.append(f"error {type(exc).__name__}")
                times.append((time.perf_counter() - t0) * 1000)
            time.sleep(a.cada)
        r = json.loads(res_file.read_text()) if res_file.exists() else {}
        times.sort()
        out[m] = {"fps": r.get("fps"), "low1": r.get("low1"), "tirones": r.get("stutters"),
                  "captura_ms_media": round(sum(times) / len(times), 1) if times else None,
                  "captura_ms_p95": round(times[int(0.95 * (len(times) - 1))], 1) if times else None,
                  "ancho": sizes[-1] if sizes else None}
        print(m, json.dumps(out[m], ensure_ascii=False), flush=True)
    (HERE / "prueba_captura_resultado.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
