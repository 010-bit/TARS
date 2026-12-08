"""TARS · estadísticas de partidas: historial comparable entre sesiones, análisis por juego y una página
con gráficas. Sin Qt (se prueba sin ventanas).

Solo usa lo que TARS ya mide sin tocar el juego: duración, lo que el copiloto vio pasar (muertes,
logros, victorias, derrotas), FPS del juego si tienes PresentMon, uso y temperatura de la GPU, y lo
que costó TARS. Todo se queda en ~/.tars/partidas/ (nada sale del PC salvo el resumen que TÚ pidas
por Telegram).
"""
from __future__ import annotations

import csv
import html
import json
import statistics
import time
from datetime import datetime
from pathlib import Path

HISTORY_FILE = "historial.jsonl"
PAGE_FILE = "estadisticas.html"
MIN_MINUTES = 1.0                 # sesiones más cortas (falsos positivos, menús) no cuentan
MAX_SESSIONS = 2000
# métrica: (etiqueta, mejor si es "más" o "menos", formato)
METRICS = {
    "minutos": ("duración", None, "{:.0f} min"),
    "muertes_h": ("muertes por hora", "menos", "{:.1f}"),
    "victorias": ("victorias", "más", "{:.0f}"),
    "fps_juego": ("FPS del juego", "más", "{:.0f}"),
    "fps_low1": ("1 % bajo", "más", "{:.0f} FPS"),
    "gpu_temp_max": ("temperatura máx. de la GPU", "menos", "{:.0f} °C"),
    "cpu_tars_media": ("CPU que usó TARS", "menos", "{:.1f} %"),
}


def _num(x, default=0.0):
    try:
        v = float(x)
        return v if v == v else default          # NaN fuera
    except (TypeError, ValueError):
        return default


def entry(summary, key, started_at=None):
    """Línea del historial a partir del resumen de SessionLog.summary()."""
    mins = _num(summary.get("minutos"))
    deaths = int(_num(summary.get("muertes")))
    out = {"fecha": (started_at or datetime.now()).strftime("%Y-%m-%d %H:%M"), "clave": str(key or "generic"),
           "juego": str(summary.get("juego") or key or "un juego"), "minutos": round(mins, 1),
           "muertes": deaths, "muertes_h": round(deaths / (mins / 60.0), 2) if mins >= 1 else 0.0,
           "logros": int(_num(summary.get("logros"))), "victorias": int(_num(summary.get("victorias"))),
           "derrotas": int(_num(summary.get("derrotas"))), "avisos": int(_num(summary.get("avisos")))}
    for k in ("fps_juego", "fps_low1", "gpu_util", "gpu_temp_max", "cpu_sistema", "cpu_tars_media",
              "ram_tars_mb"):
        v = summary.get(k)
        if v not in (None, "") and _num(v, -1) > 0:
            out[k] = round(_num(v), 1)
    return out


def record(folder, summary, key, started_at=None):
    """Añade la partida al historial. Devuelve la entrada, o None si fue demasiado corta."""
    if _num(summary.get("minutos")) < MIN_MINUTES:
        return None
    e = entry(summary, key, started_at)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    load(folder)                                  # crea el historial desde los CSV antiguos si no existe
    with (folder / HISTORY_FILE).open("a", encoding="utf-8") as f:
        f.write(json.dumps(e, ensure_ascii=False) + "\n")
    return e


def _from_csv(path):
    """Reconstruye una entrada a partir de un CSV de versiones anteriores (sin eventos del copiloto)."""
    try:
        with path.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
    except (OSError, csv.Error):
        return None
    if not rows:
        return None
    mins = _num(rows[-1].get("t")) / 60.0
    cpu = [_num(r.get("cpu_tars")) for r in rows]
    fps = [_num(r.get("fps_juego")) for r in rows if _num(r.get("fps_juego")) > 0]
    temps = [_num(r.get("gpu_temp")) for r in rows if _num(r.get("gpu_temp")) > 0]
    key = path.stem.split("-", 2)[-1] if path.stem.count("-") >= 2 else "generic"
    try:
        when = datetime.strptime(path.stem[:13], "%Y%m%d-%H%M")
    except ValueError:
        when = datetime.fromtimestamp(path.stat().st_mtime)
    summary = {"juego": rows[0].get("juego") or key, "minutos": mins, "cpu_tars_media": statistics.mean(cpu),
               "ram_tars_mb": max(_num(r.get("ram_tars_mb")) for r in rows),
               "fps_juego": statistics.mean(fps) if fps else None, "gpu_temp_max": max(temps) if temps else None}
    return entry(summary, key, when) if mins >= MIN_MINUTES else None


def load(folder):
    """Todas las partidas, de la más antigua a la más nueva. La primera vez importa los CSV antiguos."""
    folder = Path(folder)
    hist = folder / HISTORY_FILE
    if not hist.exists():
        old = [e for e in (_from_csv(p) for p in sorted(folder.glob("*.csv"))) if e] if folder.exists() else []
        if not folder.exists():
            return []
        try:
            hist.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in old), encoding="utf-8")
        except OSError:
            return old
    out = []
    try:
        for line in hist.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue                              # una línea rota no tumba el historial
            if isinstance(e, dict) and e.get("clave"):
                out.append(e)
    except OSError:
        return []
    return out[-MAX_SESSIONS:]


def by_game(history):
    games = {}
    for e in history:
        games.setdefault(e["clave"], []).append(e)
    return games


def _vals(sessions, k):
    return [_num(e[k]) for e in sessions if e.get(k) not in (None, "")]


def game_stats(sessions):
    """Totales y medias de un juego."""
    mins = _vals(sessions, "minutos")
    out = {"juego": sessions[-1]["juego"], "partidas": len(sessions), "horas": sum(mins) / 60.0,
           "media_min": statistics.mean(mins) if mins else 0.0,
           "muertes": int(sum(_vals(sessions, "muertes"))), "victorias": int(sum(_vals(sessions, "victorias"))),
           "derrotas": int(sum(_vals(sessions, "derrotas"))), "ultima": sessions[-1]["fecha"]}
    for k in ("fps_juego", "fps_low1", "gpu_temp_max", "muertes_h", "cpu_tars_media"):
        v = _vals(sessions, k)
        if v:
            out[k] = statistics.mean(v)
    played = out["victorias"] + out["derrotas"]
    out["ratio"] = out["victorias"] / played if played else None
    return out


def compare(e, history):
    """Frases cortas comparando esta partida con tus anteriores del MISMO juego."""
    prev = [x for x in history if x.get("clave") == e["clave"] and x is not e and x != e]
    n = len(prev) + 1
    lines = [f"{n}.ª partida registrada de {e['juego']}" if n > 1 else f"Primera partida registrada de {e['juego']}"]
    if not prev:
        return lines
    for k, (label, better, fmt) in METRICS.items():
        if e.get(k) in (None, "") or (k == "muertes_h" and not e.get("muertes")):
            continue
        vals = _vals(prev, k)
        if len(vals) < 1:
            continue
        mean = statistics.mean(vals)
        cur = _num(e[k])
        if mean <= 0 and cur <= 0:
            continue
        diff = (cur - mean) / mean if mean else 1.0
        if abs(diff) < 0.08:
            verdict = "en tu media"
        elif better is None:
            verdict = "más larga que tu media" if diff > 0 else "más corta que tu media"
        else:
            good = (diff > 0) == (better == "más")
            verdict = ("mejor" if good else "peor") + f" que tu media ({fmt.format(mean)})"
        record_best = (better == "más" and cur > max(vals)) or (better == "menos" and cur < min(vals) and
                                                                k != "muertes_h")
        lines.append(f"{label}: {fmt.format(cur)} · {verdict}" + (" · ¡récord!" if record_best else ""))
    return lines


def telegram_text(e, lines):
    head = f"🎮 {e['juego']} · {e['minutos']:.0f} min"
    ev = []
    if e.get("muertes"):
        ev.append(f"{e['muertes']} muertes")
    if e.get("victorias") or e.get("derrotas"):
        ev.append(f"{e.get('victorias', 0)}V/{e.get('derrotas', 0)}D")
    if e.get("fps_juego"):
        ev.append(f"{e['fps_juego']:.0f} FPS")
    return "\n".join([head + (" · " + " · ".join(ev) if ev else "")] + ["· " + x for x in lines[1:]] +
                     [lines[0] + "."])


def overview_text(history, limit=6):
    """Resumen corto para el chat o Telegram («mis estadísticas»)."""
    if not history:
        return "Aún no tengo partidas registradas (cuentan las de más de 1 minuto)."
    games = sorted(by_game(history).values(), key=lambda s: -sum(_vals(s, "minutos")))
    out = [f"{len(history)} partidas · {sum(_vals(history, 'minutos')) / 60:.1f} h en total"]
    for sessions in games[:limit]:
        g = game_stats(sessions)
        extra = []
        if g.get("ratio") is not None:
            extra.append(f"{g['victorias']}V/{g['derrotas']}D")
        if g.get("muertes_h"):
            extra.append(f"{g['muertes_h']:.1f} muertes/h")
        if g.get("fps_juego"):
            extra.append(f"{g['fps_juego']:.0f} FPS")
        out.append(f"{g['juego']}: {g['partidas']} partidas · {g['horas']:.1f} h" +
                   (" · " + " · ".join(extra) if extra else ""))
    return "\n".join(out)


# ---------------------------------------------------------------- página
def _spark(values, w=320, h=70, color="#e8b04a"):
    """Gráfica de línea en SVG (sin librerías ni internet)."""
    vals = [v for v in values if v is not None]
    if len(vals) < 2:
        return '<div class="empty">Hacen falta 2 partidas</div>'
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    pts = []
    for i, v in enumerate(vals):
        x = 6 + i * (w - 12) / (len(vals) - 1)
        y = h - 8 - (v - lo) * (h - 18) / span
        pts.append(f"{x:.1f},{y:.1f}")
    mean = statistics.mean(vals)
    my = h - 8 - (mean - lo) * (h - 18) / span
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" height="{h}" role="img">'
            f'<line x1="6" x2="{w - 6}" y1="{my:.1f}" y2="{my:.1f}" class="mean"/>'
            f'<polyline points="{" ".join(pts)}" fill="none" stroke="{color}" stroke-width="2"/>'
            f'<circle cx="{pts[-1].split(",")[0]}" cy="{pts[-1].split(",")[1]}" r="3.5" fill="{color}"/>'
            f'<text x="{w - 6}" y="12" text-anchor="end">{vals[-1]:.0f}</text></svg>')


def build_page(folder, history=None):
    """Escribe ~/.tars/partidas/estadisticas.html y devuelve su ruta."""
    folder = Path(folder)
    history = load(folder) if history is None else history
    e = html.escape
    cards = []
    for key, sessions in sorted(by_game(history).items(), key=lambda kv: -sum(_vals(kv[1], "minutos"))):
        g = game_stats(sessions)
        last = sessions[-30:]
        charts = [("Duración (min)", [x.get("minutos") for x in last], "#e8b04a")]
        if any(x.get("muertes") for x in last):
            charts.append(("Muertes por hora", [x.get("muertes_h") for x in last], "#ff6b6b"))
        if any(x.get("fps_juego") for x in last):
            charts.append(("FPS del juego", [x.get("fps_juego") for x in last], "#7fd6ff"))
        if any(x.get("gpu_temp_max") for x in last):
            charts.append(("Temp. máx. GPU (°C)", [x.get("gpu_temp_max") for x in last], "#ff9f43"))
        kpis = [("Partidas", str(g["partidas"])), ("Horas", f"{g['horas']:.1f}"),
                ("Media", f"{g['media_min']:.0f} min")]
        if g.get("ratio") is not None:
            kpis.append(("Victorias", f"{g['victorias']}/{g['victorias'] + g['derrotas']}"))
        if g.get("muertes_h"):
            kpis.append(("Muertes/h", f"{g['muertes_h']:.1f}"))
        if g.get("fps_juego"):
            kpis.append(("FPS medio", f"{g['fps_juego']:.0f}"))
        rows = "".join(
            f"<tr><td>{e(x['fecha'])}</td><td>{x['minutos']:.0f}</td><td>{x.get('muertes', 0)}</td>"
            f"<td>{x.get('victorias', 0)}/{x.get('derrotas', 0)}</td>"
            f"<td>{(str(round(x['fps_juego'])) if x.get('fps_juego') else '—')}</td>"
            f"<td>{(str(round(x['gpu_temp_max'])) + ' °C' if x.get('gpu_temp_max') else '—')}</td></tr>"
            for x in reversed(sessions[-15:]))
        cards.append(
            f'<section class="card"><h2>{e(g["juego"])}</h2><p class="sub">Última partida: {e(g["ultima"])}</p>'
            '<div class="kpis">' + "".join(f'<div><b>{e(v)}</b><span>{e(k)}</span></div>' for k, v in kpis) +
            '</div><div class="charts">' +
            "".join(f'<figure><figcaption>{e(t)}</figcaption>{_spark(v, color=c)}</figure>' for t, v, c in charts) +
            '</div><table><thead><tr><th>Fecha</th><th>Min</th><th>Muertes</th><th>V/D</th><th>FPS</th>'
            f'<th>GPU</th></tr></thead><tbody>{rows}</tbody></table></section>')
    total = f"{len(history)} partidas · {sum(_vals(history, 'minutos')) / 60:.1f} h"
    body = "".join(cards) or '<p class="empty">Aún no hay partidas de más de 1 minuto.</p>'
    page = f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>TARS · Estadísticas de partidas</title>
<style>
:root{{--bg:#0b0d10;--card:#14181d;--line:#262c33;--txt:#e9e6df;--dim:#8d9299;--acc:#e8b04a}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--txt);font:15px/1.45 "Segoe UI",system-ui,sans-serif}}
header{{padding:28px 20px 8px;max-width:1100px;margin:auto}}h1{{margin:0;font-size:22px;letter-spacing:.12em;color:var(--acc)}}
header p{{margin:6px 0 0;color:var(--dim)}}main{{max-width:1100px;margin:auto;padding:12px 16px 40px;display:grid;gap:16px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px}}
h2{{margin:0;font-size:18px}}.sub{{margin:2px 0 12px;color:var(--dim);font-size:13px}}
.kpis{{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:12px}}.kpis div{{background:#0f1216;border:1px solid var(--line);border-radius:8px;padding:8px 12px;min-width:92px}}
.kpis b{{display:block;font-size:20px;color:var(--acc)}}.kpis span{{color:var(--dim);font-size:12px}}
.charts{{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px}}
figure{{margin:0;background:#0f1216;border:1px solid var(--line);border-radius:8px;padding:8px}}
figcaption{{color:var(--dim);font-size:12px;margin-bottom:2px}}svg text{{fill:var(--dim);font-size:11px}}
svg .mean{{stroke:#3a414a;stroke-dasharray:4 4}}table{{width:100%;border-collapse:collapse;margin-top:12px;font-size:13px}}
th,td{{text-align:left;padding:5px 6px;border-bottom:1px solid var(--line)}}th{{color:var(--dim);font-weight:500}}
.empty{{color:var(--dim);padding:20px 0}}footer{{color:var(--dim);font-size:12px;text-align:center;padding-bottom:24px}}
</style></head><body><header><h1>ESTADÍSTICAS DE PARTIDAS</h1><p>{e(total)} · generado {time.strftime('%Y-%m-%d %H:%M')}</p></header>
<main>{body}</main><footer>Datos medidos en tu PC por TARS (sin tocar los juegos). La línea discontinua es tu media.</footer>
</body></html>"""
    path = folder / PAGE_FILE
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf-8")
    return path
