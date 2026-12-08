"""Genera el icono de TARS: un agujero negro con su disco de acreción, calculado con física real
(trayectorias de la luz alrededor de un agujero negro de Schwarzschild), no dibujado a mano.

    python assets/generar_icono.py [--estilo calido|tars] [--salida assets/tars.ico] [--png vista.png]

Unidades: radio de Schwarzschild = 1. El disco va del radio 3 (última órbita estable) al 9,5 y se ve
casi de canto, así la luz de la parte de atrás se curva por encima y por debajo de la sombra.
"""
import argparse
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

R_IN, R_OUT = 3.0, 9.5


def trace(n=640, fov=21.0, dist=60.0, incl_deg=80.0):
    """Lanza un rayo por píxel desde la cámara y devuelve, para cada uno, la luz del disco que
    recoge (intensidad, temperatura relativa) y si cae dentro del horizonte."""
    incl = math.radians(incl_deg)
    # cámara mirando al origen desde (0, dist·cos i, -dist·sin i): el disco es el plano y = 0
    cam = np.array([0.0, dist * math.cos(incl), -dist * math.sin(incl)])
    fwd = -cam / np.linalg.norm(cam)
    up0 = np.array([0.0, 1.0, 0.0])
    right = np.cross(fwd, up0)
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    half = fov / 2.0
    xs = np.linspace(-half, half, n)
    px, py = np.meshgrid(xs, -xs)
    d = fwd[None, None, :] * dist + px[..., None] * right + py[..., None] * up
    d = d.reshape(-1, 3)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    pos = np.repeat(cam[None, :], len(d), axis=0)
    vel = d.copy()
    h2 = np.sum(np.cross(pos, vel) ** 2, axis=1)            # momento angular² (se conserva)
    alive = np.ones(len(d), bool)
    captured = np.zeros(len(d), bool)
    light = np.zeros(len(d))
    temp = np.zeros(len(d))
    hits = np.zeros(len(d), int)
    for _ in range(1400):
        idx = np.nonzero(alive)[0]
        if not len(idx):
            break
        p, v = pos[idx], vel[idx]
        r = np.linalg.norm(p, axis=1)
        dt = np.clip(0.06 * r, 0.02, 1.5)[:, None]
        # aceleración efectiva que reproduce la curvatura de la luz en Schwarzschild (rs = 1)
        acc = -1.5 * h2[idx][:, None] * p / (r[:, None] ** 5)
        v2 = v + acc * dt
        p2 = p + v2 * dt
        # ¿cruza el plano del disco en este paso?
        cross = (p[:, 1] * p2[:, 1]) < 0
        if cross.any():
            ci = np.nonzero(cross)[0]
            f = p[ci, 1] / (p[ci, 1] - p2[ci, 1])
            hp = p[ci] + (p2[ci] - p[ci]) * f[:, None]
            hr = np.hypot(hp[:, 0], hp[:, 2])
            ok = (hr > R_IN) & (hr < R_OUT)
            if ok.any():
                g = idx[ci[ok]]
                rr = hr[ok]
                # emisión de un disco fino: más caliente y brillante cerca del centro
                t = (R_IN / rr) ** 0.75 * (1 - np.sqrt(R_IN / rr)) ** 0.25 / 0.4
                edge = np.clip((R_OUT - rr) / 3.0, 0, 1)            # borde exterior difuso
                edge = edge * edge * (3 - 2 * edge)
                # efecto Doppler: el lado que se acerca brilla más (órbita kepleriana)
                phi = np.arctan2(hp[ok, 2], hp[ok, 0])
                vorb = np.sqrt(0.5 / (rr - 1.0))
                vdir = np.stack([-np.sin(phi), np.zeros_like(phi), np.cos(phi)], 1) * vorb[:, None]
                dop = 1.0 / (1.0 - np.sum(vdir * -v2[ci[ok]] / np.linalg.norm(v2[ci[ok]], axis=1)[:, None], 1))
                grav = np.sqrt(np.clip(1 - 1.0 / rr, 0.05, 1))
                gfac = dop * grav
                w = (0.62 ** hits[g])                       # las imágenes de órdenes altos, más tenues
                light[g] += w * t ** 4 * gfac ** 2.6 * edge
                temp[g] = np.where(temp[g] > 0, temp[g], t * gfac)
                hits[g] += 1
        pos[idx], vel[idx] = p2, v2
        rn = np.linalg.norm(p2, axis=1)
        fell = rn < 1.0
        gone = (rn > dist * 1.3) & (np.sum(p2 * v2, 1) > 0)
        captured[idx[fell]] = True
        alive[idx[fell | gone]] = False
    return light.reshape(n, n), temp.reshape(n, n), captured.reshape(n, n)


def colorize(light, temp, captured, style):
    L = light / np.percentile(light[light > 0], 97.5)
    L = np.clip(L, 0, None)
    L = 1 - np.exp(-1.8 * L)                                # tono suave, sin quemar
    if style == "tars":                                    # paleta de la interfaz: cian y blanco
        hot = np.array([0.90, 1.0, 1.0])
        mid = np.array([0.10, 0.78, 1.0])
        cold = np.array([0.01, 0.16, 0.42])
    else:                                                  # cálido: blanco, oro y naranja
        hot = np.array([1.0, 0.95, 0.82])
        mid = np.array([1.0, 0.55, 0.12])
        cold = np.array([0.50, 0.09, 0.02])
    tt = np.clip(temp / 1.55, 0, 1)[..., None]
    col = np.where(tt > 0.5, mid + (hot - mid) * (tt - 0.5) * 2, cold + (mid - cold) * tt * 2)
    img = col * L[..., None]
    # anillo de fotones: la luz que da vueltas al agujero antes de escapar dibuja un borde fino y
    # brillante justo en el filo de la sombra (también hace que el icono se lea a 16 px)
    from PIL import ImageFilter as _F
    m = Image.fromarray((captured * 255).astype(np.uint8))
    grow = np.asarray(m.filter(_F.MaxFilter(5)), np.float32) / 255
    ring = np.asarray(Image.fromarray(((grow - captured) * 255).astype(np.uint8)).filter(
        _F.GaussianBlur(1.2)), np.float32) / 255
    img = img + ring[..., None] * (0.55 * hot + 0.45 * mid)[None, None, :] * 0.9
    img[captured] = 0
    return np.clip(img, 0, 1)


def compose(rgb, captured, size=1024, style="calido", seed=7):
    """Lo mete en el marco redondeado del icono actual, con estrellas tenues y un brillo suave."""
    n = rgb.shape[0]
    disk = Image.fromarray((rgb * 255).astype(np.uint8)).resize((size, size), Image.LANCZOS)
    glow = disk.filter(ImageFilter.GaussianBlur(size * 0.022))
    base = Image.new("RGB", (size, size), (6, 9, 15))
    rng = np.random.default_rng(seed)
    stars = ImageDraw.Draw(base)
    for _ in range(140):
        x, y = rng.uniform(0, size, 2)
        b = int(rng.uniform(60, 170))
        rad = rng.choice([1, 1, 1, 2]) * size / 1024
        stars.ellipse([x - rad, y - rad, x + rad, y + rad], fill=(b, b, min(255, b + 20)))
    hole = Image.fromarray((captured * 255).astype(np.uint8)).resize((size, size), Image.LANCZOS)
    # sin estrellas dentro de la sombra ni encima del disco (el disco las tapa)
    lum = np.asarray(glow.convert("L"), np.float32) / 255
    out = np.asarray(base, np.float32) / 255 * (1 - np.asarray(hole, np.float32)[..., None] / 255)
    out = out * np.clip(1 - lum * 3, 0, 1)[..., None] + np.array([6, 9, 15]) / 255 * np.clip(lum * 3, 0, 1)[..., None]
    out = 1 - (1 - out) * (1 - np.asarray(glow, np.float32) / 255 * 0.85)
    out = 1 - (1 - out) * (1 - np.asarray(disk, np.float32) / 255)
    img = Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8)).convert("RGBA")
    # marco: mismo cuadrado redondeado y borde que el icono anterior
    mask = Image.new("L", (size, size), 0)
    rad = int(size * 0.2)
    m = int(size * 0.03)
    ImageDraw.Draw(mask).rounded_rectangle([m, m, size - m, size - m], rad, fill=255)
    framed = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    framed.paste(img, (0, 0), mask)
    border = (60, 210, 230, 255) if style == "tars" else (70, 82, 100, 255)
    ImageDraw.Draw(framed).rounded_rectangle([m, m, size - m, size - m], rad, outline=border,
                                             width=max(2, size // 90))
    return framed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--estilo", default="calido", choices=("calido", "tars"))
    ap.add_argument("--salida", default="")
    ap.add_argument("--png", default="")
    ap.add_argument("--n", type=int, default=640)
    a = ap.parse_args()
    light, temp, cap = trace(a.n)
    icon = compose(colorize(light, temp, cap, a.estilo), cap, style=a.estilo)
    if a.png:
        icon.save(a.png)
    if a.salida:
        icon.save(a.salida, sizes=[(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)])


if __name__ == "__main__":
    main()
