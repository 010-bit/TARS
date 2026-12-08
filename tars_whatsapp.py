"""TARS · WhatsApp (API oficial de Meta, «Cloud API»): hablar con TARS desde el celular.

Cómo llega un mensaje:  tu celular → WhatsApp → Meta → (túnel HTTPS público, p. ej. ngrok) →
servidor local de TARS en 127.0.0.1:<puerto> → TARS responde con la API de Meta.

Seguridad:
  • Solo se aceptan peticiones firmadas por Meta (cabecera X-Hub-Signature-256 con el «App secret»).
  • Solo se atiende a TU número (el «dueño»); el resto se ignora sin responder.
  • Por WhatsApp TARS conversa, pero NO ejecuta acciones en el PC (abrir, borrar, comandos…).
  • El servidor local escucha solo en 127.0.0.1: desde fuera solo se llega por el túnel.
Límites de WhatsApp: TARS solo puede contestar dentro de las 24 h siguientes a tu último mensaje.
Política de Meta (2026): los asistentes de IA de propósito general no están permitidos en la API;
úsalo a tu riesgo (el número podría ser bloqueado).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOGGER = logging.getLogger("tars.whatsapp")
GRAPH = "https://graph.facebook.com"
DEFAULTS = {"enabled": False, "phone_number_id": "", "owner": "", "port": 8787, "verify_token": "",
            "graph_version": "v23.0", "ngrok_domain": ""}
MAX_BODY = 1_000_000
MAX_TEXT = 4000                   # WhatsApp admite 4096 caracteres por mensaje
HISTORY_TURNS = 8                 # contexto de la charla por WhatsApp (en memoria, no se guarda)
IS_WINDOWS = sys.platform.startswith("win")


def digits(number):
    """«+57 300 123 4567» → «573001234567» (WhatsApp identifica a cada persona así)."""
    return re.sub(r"\D", "", str(number or ""))


def new_verify_token():
    return "tars-" + secrets.token_urlsafe(18)


def cfg_of(settings):
    c = settings.get("whatsapp") if isinstance(settings.get("whatsapp"), dict) else {}
    out = dict(DEFAULTS, **{k: v for k, v in c.items() if k in DEFAULTS})
    try:
        out["port"] = max(1024, min(65535, int(out["port"])))
    except (TypeError, ValueError):
        out["port"] = DEFAULTS["port"]
    return out


def problem(cfg, token, app_secret):
    """Qué falta para que funcione (texto legible) o None."""
    if not cfg.get("phone_number_id"):
        return "Falta el «Phone number ID» (developers.facebook.com → tu app → WhatsApp → API Setup)."
    if len(digits(cfg.get("owner"))) < 8:
        return "Falta tu número personal (con código de país, p. ej. +57…): es el único al que TARS responderá."
    if not token:
        return "Falta el token de acceso (usuario del sistema con permiso whatsapp_business_messaging)."
    if not app_secret:
        return "Falta el «App secret» (tu app → Configuración → Básica): sin él no se pueden verificar los mensajes."
    return None


def check_signature(app_secret, body, header):
    """True si la petición la firmó Meta con tu App secret."""
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[7:].strip())


def parse_messages(payload):
    """[(id, remitente, tipo, texto)] de un aviso de Meta. Ignora estados (entregado, leído…)."""
    out = []
    for entry in (payload or {}).get("entry", []) or []:
        for ch in entry.get("changes", []) or []:
            val = ch.get("value") or {}
            for m in val.get("messages", []) or []:
                kind = m.get("type", "")
                text = ""
                if kind == "text":
                    text = (m.get("text") or {}).get("body", "")
                elif kind == "button":
                    text = (m.get("button") or {}).get("text", "")
                elif kind == "interactive":
                    it = m.get("interactive") or {}
                    text = ((it.get("button_reply") or it.get("list_reply") or {}).get("title", ""))
                out.append((str(m.get("id", "")), digits(m.get("from")), kind, str(text or "")))
    return out


def split_text(text, limit=MAX_TEXT):
    text = str(text or "").strip()
    parts = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        cut = cut if cut > limit // 2 else text.rfind(" ", 0, limit)
        cut = cut if cut > 0 else limit
        parts.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        parts.append(text)
    return parts


def api_error(exc):
    """Error de la API de Meta → frase legible."""
    body = ""
    try:
        body = exc.read().decode("utf-8", "replace") if hasattr(exc, "read") else ""
    except Exception:
        pass
    msg, code = "", getattr(exc, "code", None)
    try:
        err = json.loads(body).get("error", {})
        msg, sub = err.get("message", ""), err.get("code")
        if sub == 131047 or "24 hours" in msg or "re-engagement" in msg.lower():
            return "Han pasado más de 24 h desde tu último mensaje: WhatsApp no deja que TARS escriba primero."
        if sub in (190,) or code == 401:
            return "Meta rechazó el token (caducado o sin permiso whatsapp_business_messaging)."
        if sub == 131030:
            return "Tu número no está en la lista de destinatarios permitidos del número de prueba de Meta."
    except (ValueError, AttributeError):
        pass
    if isinstance(exc, urllib.error.URLError) and not code:
        return "Sin conexión con Meta (WhatsApp)."
    return f"WhatsApp respondió con un error{f' (HTTP {code})' if code else ''}: {msg[:160] or type(exc).__name__}"


def find_ngrok():
    """ngrok en el PATH o donde lo deja winget (aunque TARS se abriera antes de instalarlo)."""
    exe = shutil.which("ngrok")
    if exe:
        return exe
    import glob
    import os
    local = os.environ.get("LOCALAPPDATA", "")
    for pattern in (os.path.join(local, "Microsoft", "WinGet", "Links", "ngrok.exe"),
                    os.path.join(local, "Microsoft", "WinGet", "Packages", "Ngrok.Ngrok*", "ngrok.exe")):
        hits = glob.glob(pattern)
        if hits:
            return hits[0]
    return None


class WhatsAppBridge:
    """Servidor local que recibe los avisos de Meta y envía respuestas. on_message(texto) se llama desde
    un hilo del servidor (solo con mensajes válidos de tu número)."""

    def __init__(self, cfg, token, app_secret, on_message, on_status=None, opener=None):
        self.cfg = dict(cfg)
        self.token = token
        self.app_secret = app_secret
        self.on_message = on_message
        self.on_status = on_status or (lambda ok, msg: None)
        self.opener = opener or urllib.request.urlopen
        self.owner = digits(cfg.get("owner"))
        self._seen = deque(maxlen=300)          # Meta reintenta: no contestar dos veces
        self._seen_lock = threading.Lock()
        self.server = None
        self.thread = None
        self.tunnel = None
        self.last_inbound = 0.0
        self.stats = {"recibidos": 0, "ignorados": 0, "rechazados": 0, "enviados": 0, "errores": 0}

    # ----- servidor -----
    def start(self):
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "TARS"
            sys_version = ""

            def log_message(self, *a):          # sin ruido (y sin datos) en la consola
                pass

            def _send(self, code, body=b"", ctype="text/plain"):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def do_GET(self):
                q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                mode, tok = q.get("hub.mode", [""])[0], q.get("hub.verify_token", [""])[0]
                challenge = q.get("hub.challenge", [""])[0]
                if mode == "subscribe" and tok and hmac.compare_digest(tok, bridge.cfg.get("verify_token", "")):
                    bridge.on_status(True, "Meta verificó el enlace de WhatsApp.")
                    self._send(200, challenge.encode()[:200])
                else:
                    self._send(403)

            def do_POST(self):
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    n = 0
                if n <= 0 or n > MAX_BODY:
                    self._send(413 if n > MAX_BODY else 400)
                    return
                body = self.rfile.read(n)
                if not check_signature(bridge.app_secret, body, self.headers.get("X-Hub-Signature-256", "")):
                    bridge.stats["rechazados"] += 1
                    LOGGER.warning("WhatsApp: petición sin firma válida de Meta (rechazada)")
                    self._send(401)
                    return
                self._send(200)                  # Meta quiere un 200 rápido; el trabajo va después
                try:
                    bridge._handle(json.loads(body.decode("utf-8")))
                except Exception:
                    LOGGER.exception("WhatsApp: aviso de Meta no válido")

        self.server = ThreadingHTTPServer(("127.0.0.1", int(self.cfg.get("port", 8787))), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, name="tars-whatsapp", daemon=True)
        self.thread.start()
        self._start_tunnel()
        return True

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        if self.tunnel is not None:
            try:
                self.tunnel.terminate()
                self.tunnel.wait(timeout=3)
            except Exception:
                try:
                    self.tunnel.kill()
                except Exception:
                    pass
            self.tunnel = None

    def _start_tunnel(self):
        """Si configuraste un dominio fijo de ngrok y ngrok está instalado, TARS lo arranca y lo cierra."""
        dom = str(self.cfg.get("ngrok_domain") or "").strip().removeprefix("https://").strip("/")
        if not dom:
            return
        exe = find_ngrok()
        if not exe:
            self.on_status(False, "No encuentro ngrok: instálalo (winget install ngrok.ngrok) o arranca tú el túnel.")
            return
        try:
            kw = {"creationflags": 0x08000000} if IS_WINDOWS else {}
            self.tunnel = subprocess.Popen([exe, "http", f"--url={dom}", str(self.cfg.get("port", 8787)),
                                            "--log=false"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
            time.sleep(1.5)
            if self.tunnel.poll() is not None:
                self.on_status(False, "ngrok se cerró al arrancar: ¿hiciste «ngrok config add-authtoken …»?")
                self.tunnel = None
            else:
                self.on_status(True, f"Túnel abierto: https://{dom}/  (pon esa dirección en Meta → Webhooks)")
        except OSError as exc:
            self.on_status(False, f"No se pudo abrir ngrok: {exc}")

    def _handle(self, payload):
        for mid, sender, kind, text in parse_messages(payload):
            with self._seen_lock:
                if mid and mid in self._seen:
                    continue
                self._seen.append(mid)
            if sender != self.owner:             # solo tú
                self.stats["ignorados"] += 1
                LOGGER.info("WhatsApp: mensaje de un número que no es el tuyo (ignorado)")
                continue
            self.stats["recibidos"] += 1
            self.last_inbound = time.time()
            if kind not in ("text", "button", "interactive") or not text.strip():
                self.send_text("Por ahora solo entiendo texto por aquí. Escríbemelo y te contesto.")
                continue
            self.on_message(text.strip()[:4000])

    # ----- envío -----
    def send_text(self, text, to=None):
        """Envía texto a tu número. Devuelve (ok, mensaje)."""
        import tars_salidas
        tars_salidas.note("whatsapp")
        url = f"{GRAPH}/{self.cfg.get('graph_version', 'v23.0')}/{self.cfg.get('phone_number_id')}/messages"
        for part in split_text(text) or ["…"]:
            data = json.dumps({"messaging_product": "whatsapp", "recipient_type": "individual",
                               "to": to or self.owner, "type": "text",
                               "text": {"preview_url": False, "body": part}}).encode()
            req = urllib.request.Request(url, data=data, method="POST",
                                         headers={"Authorization": f"Bearer {self.token}",
                                                  "Content-Type": "application/json"})
            try:
                with self.opener(req, timeout=20) as resp:
                    resp.read()
                self.stats["enviados"] += 1
            except Exception as exc:
                self.stats["errores"] += 1
                msg = api_error(exc)
                LOGGER.warning("WhatsApp: %s", msg)
                return False, msg
        return True, "Enviado."


SYSTEM_NOTE = ("Estás hablando con el usuario por WhatsApp desde su celular (no está delante del PC). "
               "Responde breve, en texto plano (sin tablas ni markdown pesado). Por este canal NO puedes "
               "ejecutar acciones en el PC: si pide alguna, dile que la confirme en el PC.")
