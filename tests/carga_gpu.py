"""Carga 3D real para medir a TARS como si hubiera un juego: una ventana a pantalla completa sin
bordes (como los juegos modernos) que dibuja un sombreador pesado en la GPU sin límite de FPS y
apunta el tiempo de CADA fotograma. No es una prueba automática; la usa prueba_partida_real.py.

    python tests/carga_gpu.py --segundos 30 --salida resultado.json [--iter 64]
"""
import argparse
import ctypes
import json
import math
import sys
import time

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QGuiApplication, QSurfaceFormat
from PyQt6.QtOpenGL import (QOpenGLShader, QOpenGLShaderProgram, QOpenGLVersionFunctionsFactory,
                            QOpenGLVersionProfile, QOpenGLVertexArrayObject, QOpenGLWindow)

VS = """#version 410 core
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}"""
FS = """#version 410 core
uniform float t;
uniform vec2 res;
out vec4 o;
void main() {
    vec2 uv = (gl_FragCoord.xy * 2.0 - res) / res.y;
    vec3 col = vec3(0.0);
    float z = 0.0;
    for (int i = 0; i < ITER; i++) {
        vec3 p = vec3(uv * z, z - 2.0 + t * 0.6);
        float a = t * 0.1 + p.z * 0.2;
        p.xy = mat2(cos(a), -sin(a), sin(a), cos(a)) * p.xy;
        float d = length(cos(p) + sin(p.yzx * 1.3)) - 0.75;
        z += d * 0.55;
        col += (0.5 + 0.5 * cos(p + vec3(0.0, 2.0, 4.0))) / (1.0 + d * d * 50.0);
    }
    o = vec4(col / float(ITER) * 2.2, 1.0);
}"""


class Carga(QOpenGLWindow):
    def __init__(self, seconds, out, iters):
        super().__init__(QOpenGLWindow.UpdateBehavior.NoPartialUpdate)
        self.seconds, self.out, self.iters = seconds, out, iters
        self.frames = []
        self.start = None
        self.last = None
        self.setTitle("Carga GPU (juego de prueba)")
        self.setFlag(Qt.WindowType.FramelessWindowHint, True)

    def initializeGL(self):
        prof = QOpenGLVersionProfile(self.format())
        self.f = QOpenGLVersionFunctionsFactory.get(prof, self.context())
        self.f.initializeOpenGLFunctions()
        self.prog = QOpenGLShaderProgram(self)
        self.prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, VS)
        self.prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, FS.replace("ITER", str(self.iters)))
        if not self.prog.link():
            print("SHADER:", self.prog.log(), flush=True)
        self.vao = QOpenGLVertexArrayObject(self)
        self.vao.create()
        self.renderer = self.f.glGetString(0x1F01)

    def paintGL(self):
        now = time.perf_counter()
        if self.start is None:
            self.start = now
        elif self.last is not None:
            self.frames.append(now - self.last)
        self.last = now
        dpr = self.devicePixelRatio()
        w, h = int(self.width() * dpr), int(self.height() * dpr)
        self.f.glViewport(0, 0, w, h)
        self.prog.bind()
        self.prog.setUniformValue("t", float(now - self.start))
        self.prog.setUniformValue("res", float(w), float(h))
        self.vao.bind()
        self.f.glDrawArrays(0x0004, 0, 3)                  # GL_TRIANGLES
        self.vao.release()
        self.prog.release()
        if now - self.start >= self.seconds:
            self.finish()
            return
        self.update()                                       # sin límite: como un juego sin V-Sync

    def finish(self):
        ft = sorted(self.frames)
        n = len(ft)
        if n:
            avg = n / sum(ft)
            worst = ft[-max(1, n // 100):]                  # el 1 % de fotogramas más lentos
            low1 = 1.0 / (sum(worst) / len(worst))
            stutters = sum(1 for x in self.frames if x > 3 * (sum(ft) / n))
        else:
            avg = low1 = 0.0
            stutters = 0
        res = {"fps": round(avg, 1), "low1": round(low1, 1), "frames": n, "stutters": stutters,
               "seconds": round(time.perf_counter() - self.start, 1), "gpu": self.renderer,
               "size": [self.width(), self.height()]}
        with open(self.out, "w", encoding="utf-8") as f:
            json.dump(res, f)
        print(json.dumps(res), flush=True)
        QGuiApplication.instance().quit()


def foreground(win):
    """Pone la ventana delante (como cuando haces clic en el juego)."""
    try:
        u = ctypes.windll.user32
        hwnd = int(win.winId())
        u.keybd_event(0x12, 0, 0, 0)                         # truco de ALT: permite tomar el foco
        u.keybd_event(0x12, 0, 2, 0)
        u.SetForegroundWindow(hwnd)
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--segundos", type=float, default=30)
    ap.add_argument("--salida", default="carga.json")
    ap.add_argument("--iter", type=int, default=64)
    a = ap.parse_args()
    fmt = QSurfaceFormat()
    fmt.setVersion(4, 1)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setSwapInterval(0)
    QSurfaceFormat.setDefaultFormat(fmt)
    app = QGuiApplication(sys.argv)
    w = Carga(a.segundos, a.salida, a.iter)
    w.showFullScreen()
    for ms in (300, 1500, 4000):
        QTimer.singleShot(ms, lambda: foreground(w))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
