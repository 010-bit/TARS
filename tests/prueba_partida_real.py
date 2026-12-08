"""Prueba REAL del modo partida en este PC (Windows, pantalla y GPU de verdad).

Lanza una carga 3D pesada a pantalla completa sin bordes (tests/carga_gpu.py, hace de juego) y mide:
  A) la carga sola,
  B) la carga + TARS en modo partida (círculo flotante y copiloto mirando la partida),
  C) la carga + TARS como antes (ventana grande detrás, sin círculo ni copiloto).
De cada fase: FPS de la carga (media y 1 % más lento), CPU y RAM de TARS, uso de la GPU (nvidia-smi)
y lo que TARS registró (captura, respuesta del modelo, avisos, imagen negra…).

TARS usa una copia de tus ajustes en una carpeta temporal (no toca tu historial) con la voz apagada.

    python tests/prueba_partida_real.py [--segundos 45] [--iter 110]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import psutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PY = sys.executable
TEST_GAME = {}                 # p. ej. {"check_s": 5} para probar otros ajustes
TARS_CMD = [PY, str(ROOT / "tars.py")]   # o TARS.exe con --exe


def gpu_sampler(stop, out):
    try:
        p = subprocess.Popen(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader,nounits",
                              "-lms", "1000"], stdout=subprocess.PIPE, text=True, creationflags=0x08000000)
    except OSError:
        return
    while not stop.is_set():
        line = p.stdout.readline()
        if not line:
            break
        try:
            u, m = [float(x) for x in line.strip().split(",")]
            out.append((u, m))
        except ValueError:
            pass
    p.kill()


def run_load(seconds, iters, tag, tmp):
    out = tmp / f"carga_{tag}.json"
    p = subprocess.Popen([PY, str(HERE / "carga_gpu.py"), "--segundos", str(seconds), "--salida", str(out),
                          "--iter", str(iters)])
    return p, out


def prepare_data(tmp, game_cfg):
    data = tmp / "datos"
    data.mkdir(parents=True, exist_ok=True)
    src = Path.home() / ".tars" / "config.json"
    cfg = json.loads(src.read_text(encoding="utf-8")) if src.exists() else {}
    cfg.update(voice=False)
    cfg["mic"] = dict(cfg.get("mic") or {}, enabled=False)   # sin cargar el reconocimiento de voz
    cfg["greeting"] = {"enabled": False}
    cfg["watch"] = dict(cfg.get("watch") or {}, enabled=False)
    cfg["game"] = dict(game_cfg, consent=True)      # esta prueba la lanzas tú: permiso dado
    cfg.setdefault("performance", {})["game_mode"] = "auto"
    (data / "config.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    return data


def phase(name, seconds, iters, tmp, tars_cfg=None):
    print(f"\n=== {name}", flush=True)
    tars = None
    data = None
    if tars_cfg is not None:
        data = prepare_data(tmp / name.split(")")[0], dict(tars_cfg, **TEST_GAME))
        env = dict(os.environ, TARS_DATA_DIR=str(data))
        env.pop("QT_QPA_PLATFORM", None)
        tars = subprocess.Popen(TARS_CMD, env=env, cwd=str(ROOT),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(14)                                   # que arranque, cargue fondos y se asiente
        if tars.poll() is not None:
            print("TARS no arrancó (¿ya hay otro TARS abierto?)", flush=True)
            return None
    stop, gpu = threading.Event(), []
    th = threading.Thread(target=gpu_sampler, args=(stop, gpu), daemon=True)
    th.start()
    load, out = run_load(seconds, iters, name[0], tmp)
    proc = psutil.Process(tars.pid) if tars else None
    cpu, ram = [], []
    if proc:
        proc.cpu_percent(None)
    ncpu = psutil.cpu_count() or 1
    t0 = time.time()
    while load.poll() is None and time.time() - t0 < seconds + 40:
        time.sleep(1.0)
        if proc and time.time() - t0 > 6:                # fuera el arranque de la carga
            try:
                cpu.append(proc.cpu_percent(None) / ncpu)
                ram.append(proc.memory_info().rss / 2**20)
            except psutil.Error:
                pass
    stop.set()
    res = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    report = {"carga": res,
              "gpu_util": round(sum(u for u, _ in gpu[5:]) / max(1, len(gpu[5:])), 1) if gpu else None,
              "vram_mb": round(max((m for _, m in gpu), default=0))}
    if proc:
        time.sleep(7)                                    # TARS cierra la partida y guarda su informe
        report["tars_cpu_media"] = round(sum(cpu) / max(1, len(cpu)), 2)
        report["tars_cpu_max"] = round(max(cpu, default=0), 2)
        report["tars_ram_mb"] = round(max(ram, default=0))
        log = (data / "tars.log").read_text(encoding="utf-8", errors="replace") if (data / "tars.log").exists() else ""
        keys = ("Modo juego", "Partida", "Núcleo con GPU", "Captura", "negra", "game_tip", "ERROR")
        report["log"] = [l[11:200] for l in log.splitlines() if any(k in l for k in keys)][-14:]
        csvs = sorted((data / "partidas").glob("*.csv")) if (data / "partidas").exists() else []
        report["informe_csv"] = str(csvs[-1]) if csvs else None
        for p in [proc] + proc.children(recursive=True):
            try:
                p.kill()
            except psutil.Error:
                pass
    print(json.dumps(report, ensure_ascii=False, indent=1), flush=True)
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--segundos", type=float, default=45)
    ap.add_argument("--iter", type=int, default=110)
    ap.add_argument("--fases", default="A,B,C", help="A,B,C y variantes: B1 (solo círculo), B2 (solo copiloto)")
    ap.add_argument("--exe", default="", help="medir TARS.exe en vez de tars.py")
    a = ap.parse_args()
    global TARS_CMD
    if a.exe:
        TARS_CMD = [str(Path(a.exe).resolve())]
    fases = [x.strip().upper() for x in a.fases.split(",")]
    if any((p.info.get("name") or "").lower() == "tars.exe" for p in psutil.process_iter(["name"])):
        print("Cierra TARS antes de la prueba (solo puede haber uno abierto).")
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="tars-prueba-partida-"))
    results = {}
    try:
        plan = {"A": ("A) carga sola", None),
                "B": ("B) carga + TARS en modo partida", {}),
                "B1": ("B1) carga + solo el círculo", {"coach": False}),
                "B2": ("B2) carga + solo el copiloto", {"overlay": False}),
                "C": ("C) carga + TARS como antes (ventana detrás)", {"overlay": False, "coach": False,
                                                                     "hide_main": False})}
        for f in fases:
            name, cfg = plan[f]
            results[f] = phase(name, a.segundos + (15 if cfg is not None else 0), a.iter, tmp, cfg)
    finally:
        keep = HERE / "prueba_partida_resultado.json"
        keep.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
        for r in results.values():
            if r and r.get("informe_csv"):
                try:
                    shutil.copy(r["informe_csv"], HERE / ("prueba_partida_" + Path(r["informe_csv"]).name))
                except OSError:
                    pass
        shutil.rmtree(tmp, ignore_errors=True)
    print("\nResumen:")
    for k, r in results.items():
        if not r:
            continue
        c = r["carga"]
        print(f"  {k}: carga {c.get('fps')} FPS (1 % low {c.get('low1')}), GPU {r.get('gpu_util')} %"
              + (f", TARS CPU {r['tars_cpu_media']} % (máx {r['tars_cpu_max']}), RAM {r['tars_ram_mb']} MB"
                 if "tars_cpu_media" in r else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
