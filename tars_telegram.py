"""TARS · Telegram: hablar con TARS desde el celular con un bot propio (gratis, sin empresa ni túnel).

Cómo llega un mensaje:  tu celular → Telegram → TARS pregunta a Telegram cada pocos segundos
(«long polling» con getUpdates) → TARS responde con sendMessage. No hace falta abrir puertos ni ngrok.

Seguridad:
  • El token del bot se guarda protegido (Administrador de credenciales), nunca en el JSON.
  • Vinculación: el primer chat que envíe el código de 6 cifras que muestra TARS queda como «dueño».
    Tras 8 códigos fallidos se deja de aceptar vinculaciones hasta reiniciar el puente.
  • Solo se atiende al dueño y en chat privado; el resto se ignora sin responder.
  • Acciones en el PC solo si las activas en Ajustes; aun así, cada una se confirma con botones
    (salvo las normales que ya tengas en «permitir») y las bloqueadas por seguridad nunca se hacen.
"""
from __future__ import annotations

import json
import logging
import re
import secrets
import threading
import time
import urllib.error
import urllib.request

import tars_salidas as _salidas

LOGGER = logging.getLogger("tars.telegram")
API = "https://api.telegram.org"
DEFAULTS = {"enabled": False, "owner_id": 0, "owner_name": "", "pair_code": "", "actions": False}
MAX_TEXT = 4000                   # Telegram admite 4096 caracteres por mensaje
HISTORY_TURNS = 8
POLL_TIMEOUT = 20                 # segundos que Telegram mantiene abierta cada consulta
MAX_PAIR_FAILS = 8
STALE_S = 600                     # mensajes de hace más de 10 min (TARS apagado) no se contestan
TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")


def new_pair_code():
    return f"{secrets.randbelow(900000) + 100000}"


def cfg_of(settings):
    c = settings.get("telegram") if isinstance(settings.get("telegram"), dict) else {}
    out = dict(DEFAULTS, **{k: v for k, v in c.items() if k in DEFAULTS})
    try:
        out["owner_id"] = int(out["owner_id"] or 0)
    except (TypeError, ValueError):
        out["owner_id"] = 0
    out["actions"] = bool(out["actions"])
    out["pair_code"] = re.sub(r"\D", "", str(out["pair_code"] or ""))[:6]
    return out


def problem(cfg, token):
    """Qué falta para que funcione (texto legible) o None."""
    if not token:
        return "Falta el token del bot: pídeselo a @BotFather en Telegram (/newbot)."
    if not TOKEN_RE.match(token.strip()):
        return "Ese token no tiene el formato de @BotFather (números:letras…). Cópialo entero."
    return None


def parse_update(u):
    """(update_id, chat_id, chat_type, nombre, fecha, tipo, texto) de un update de Telegram."""
    m = (u or {}).get("message") or {}
    chat = m.get("chat") or {}
    who = m.get("from") or {}
    name = " ".join(x for x in (who.get("first_name"), who.get("last_name")) if x) or who.get("username") or ""
    kind = "text" if "text" in m else ("other" if m else "")
    return (int(u.get("update_id", 0) or 0), int(chat.get("id", 0) or 0), chat.get("type", ""), name,
            int(m.get("date", 0) or 0), kind, str(m.get("text") or ""))


def code_in(text):
    """El código de 6 cifras dentro de «123456», «/start 123456», «código: 123 456»…"""
    d = re.sub(r"\D", "", str(text or ""))
    return d if len(d) == 6 else ""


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
    """Error de la API de Telegram → frase legible."""
    code = getattr(exc, "code", None)
    desc = ""
    try:
        desc = json.loads(exc.read().decode("utf-8", "replace")).get("description", "")
    except Exception:
        pass
    if code == 401 or code == 404:
        return "Telegram rechazó el token del bot: revísalo en @BotFather (/token)."
    if code == 409:
        return "Otro programa está leyendo este bot (¿otro TARS abierto o un webhook?). Ciérralo e inténtalo de nuevo."
    if code == 403:
        return "No puedo escribirte: abre el chat con tu bot y pulsa «Iniciar» (o lo bloqueaste)."
    if code == 400 and "chat not found" in desc.lower():
        return "Telegram no encuentra tu chat: escríbele algo al bot primero."
    if isinstance(exc, urllib.error.URLError) and not code:
        return "Sin conexión con Telegram."
    return f"Telegram respondió con un error{f' (HTTP {code})' if code else ''}: {desc[:160] or type(exc).__name__}"


class TelegramBridge:
    """Consulta a Telegram en un hilo propio. on_message(texto) solo se llama con mensajes del dueño;
    on_pair(chat_id, nombre) cuando alguien envía el código correcto; on_status(ok, msg) para el estado."""

    def __init__(self, cfg, token, on_message, on_status=None, on_pair=None, opener=None, on_callback=None):
        self.cfg = dict(cfg)
        self.token = token.strip()
        self.owner = int(cfg.get("owner_id") or 0)
        self.pair_code = str(cfg.get("pair_code") or "")
        self.on_message = on_message
        self.on_status = on_status or (lambda ok, msg: None)
        self.on_pair = on_pair or (lambda chat, name: None)
        self.on_callback = on_callback or (lambda data, message_id: None)
        self.opener = opener or urllib.request.urlopen
        self.offset = 0
        self.pair_fails = 0
        self.username = ""
        self.last_inbound = 0.0
        self._stop = threading.Event()
        self.thread = None
        self.stats = {"recibidos": 0, "ignorados": 0, "enviados": 0, "errores": 0}

    # ----- API -----
    def _call(self, method, params=None, timeout=15):
        if method in ("sendMessage", "sendPhoto"):
            _salidas.note("telegram")
        req = urllib.request.Request(f"{API}/bot{self.token}/{method}",
                                     data=json.dumps(params or {}).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        with self.opener(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if not data.get("ok"):
            raise RuntimeError(data.get("description", "respuesta no válida"))
        return data.get("result")

    # ----- ciclo -----
    def start(self):
        """Comprueba el token (getMe) y arranca el hilo. Devuelve (ok, mensaje)."""
        try:
            me = self._call("getMe")
        except Exception as exc:
            return False, api_error(exc)
        self.username = (me or {}).get("username", "")
        self._stop.clear()
        self.thread = threading.Thread(target=self._loop, name="tars-telegram", daemon=True)
        self.thread.start()
        return True, self.username

    def stop(self):
        self._stop.set()
        t, self.thread = self.thread, None
        if t is not None and t is not threading.current_thread():
            t.join(timeout=1.0)              # la consulta en curso puede tardar: el hilo es daemon

    def _loop(self):
        backoff = 2
        warned = False
        while not self._stop.is_set():
            try:
                updates = self._call("getUpdates", {"offset": self.offset, "timeout": POLL_TIMEOUT,
                                                    "allowed_updates": ["message", "callback_query"]}, timeout=POLL_TIMEOUT + 10)
                backoff, warned = 2, False
            except Exception as exc:
                if self._stop.is_set():
                    break
                msg = api_error(exc)
                if not warned:
                    LOGGER.warning("Telegram: %s", msg)
                    self.on_status(False, msg)
                    warned = True
                if getattr(exc, "code", None) == 401:
                    break                        # token malo: no tiene sentido insistir
                self._stop.wait(backoff)
                backoff = min(60, backoff * 2)
                continue
            for u in updates or []:
                self.offset = max(self.offset, int(u.get("update_id", 0)) + 1)
                try:
                    self._handle(u)
                except Exception:
                    LOGGER.exception("Telegram: no pude procesar un mensaje")

    def _handle(self, u, now=None):
        if "callback_query" in (u or {}):
            self._handle_button(u["callback_query"])
            return
        _uid, chat, ctype, name, date, kind, text = parse_update(u)
        if not chat or ctype != "private":
            return
        now = time.time() if now is None else now
        if not self.owner:
            self._try_pair(chat, name, text)
            return
        if chat != self.owner:                   # solo tú
            self.stats["ignorados"] += 1
            return
        if date and now - date > STALE_S:        # llegó mientras TARS estaba apagado
            self.stats["ignorados"] += 1
            return
        self.stats["recibidos"] += 1
        self.last_inbound = now
        if text.strip().lower() in ("/start", "/help"):
            self.send_text("Aquí estoy. Escríbeme lo que quieras. Si activaste las acciones en TARS, también "
                           "puedo hacer cosas en tu PC (te pregunto con botones) y mandarte una captura.")
            return
        if kind != "text" or not text.strip():
            self.send_text("Por ahora solo entiendo texto por aquí. Escríbemelo y te contesto.")
            return
        self.typing()
        self.on_message(text.strip()[:4000])

    def _try_pair(self, chat, name, text):
        if not self.pair_code or self.pair_fails >= MAX_PAIR_FAILS:
            return                               # vinculación cerrada: silencio
        code = code_in(text)
        if code and secrets.compare_digest(code, self.pair_code):
            self.owner, self.pair_code = chat, ""
            self.on_pair(chat, name)
            self.send_text("Vinculado. A partir de ahora solo te respondo a ti. Escríbeme cuando quieras.")
            return
        if code:
            self.pair_fails += 1
        self.send_text("Este TARS es privado. Escribe aquí el código de 6 cifras que aparece en "
                       "TARS → Ajustes → Asistente → Telegram.", to=chat)

    def _handle_button(self, cq):
        """Pulsaste un botón (Sí/No de una acción). Solo cuenta si viene de tu chat privado."""
        msg = cq.get("message") or {}
        chat = (msg.get("chat") or {}).get("id")
        who = (cq.get("from") or {}).get("id")
        try:
            self._call("answerCallbackQuery", {"callback_query_id": cq.get("id", "")}, timeout=8)
        except Exception:
            pass
        if not self.owner or chat != self.owner or who != self.owner:
            self.stats["ignorados"] += 1
            return
        self.on_callback(str(cq.get("data") or "")[:64], msg.get("message_id"))

    # ----- envío -----
    def send_buttons(self, text, buttons):
        """Mensaje con botones [(texto, dato)]. Devuelve (ok, message_id | error)."""
        if not self.owner:
            return False, "Aún no hay nadie vinculado."
        try:
            res = self._call("sendMessage", {"chat_id": self.owner, "text": str(text)[:MAX_TEXT],
                                             "disable_web_page_preview": True,
                                             "reply_markup": {"inline_keyboard": [[{"text": t, "callback_data": d[:64]}
                                                                                   for t, d in buttons]]}}, timeout=20)
            self.stats["enviados"] += 1
            return True, res.get("message_id") if isinstance(res, dict) else None
        except Exception as exc:
            self.stats["errores"] += 1
            return False, api_error(exc)

    def send_photo(self, jpeg, caption=""):
        """Envía una imagen JPEG (bytes) al dueño. Devuelve (ok, mensaje)."""
        if not self.owner:
            return False, "Aún no hay nadie vinculado."
        if not jpeg:
            return False, "No hay imagen que enviar."
        bound = "tars" + secrets.token_hex(12)
        parts = []
        for name, value in (("chat_id", str(self.owner)), ("caption", str(caption)[:1000])):
            parts.append(f'--{bound}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
        parts.append(f'--{bound}\r\nContent-Disposition: form-data; name="photo"; filename="pantalla.jpg"\r\n'
                     "Content-Type: image/jpeg\r\n\r\n".encode() + bytes(jpeg) + b"\r\n")
        parts.append(f"--{bound}--\r\n".encode())
        _salidas.note("telegram")
        req = urllib.request.Request(f"{API}/bot{self.token}/sendPhoto", data=b"".join(parts), method="POST",
                                     headers={"Content-Type": f"multipart/form-data; boundary={bound}"})
        try:
            with self.opener(req, timeout=40) as resp:
                ok = json.loads(resp.read().decode("utf-8")).get("ok")
            if not ok:
                raise RuntimeError("respuesta no válida")
            self.stats["enviados"] += 1
            return True, "Enviada."
        except Exception as exc:
            self.stats["errores"] += 1
            msg = api_error(exc)
            LOGGER.warning("Telegram: %s", msg)
            return False, msg

    def edit_text(self, message_id, text):
        """Cambia el texto de un mensaje con botones (y los quita)."""
        if not message_id or not self.owner:
            return False
        try:
            self._call("editMessageText", {"chat_id": self.owner, "message_id": message_id,
                                           "text": str(text)[:MAX_TEXT]}, timeout=15)
            return True
        except Exception:
            return False

    def typing(self):
        try:
            self._call("sendChatAction", {"chat_id": self.owner, "action": "typing"}, timeout=8)
        except Exception:
            pass

    def send_text(self, text, to=None):
        """Envía texto al dueño (o a «to»). Devuelve (ok, mensaje)."""
        chat = to or self.owner
        if not chat:
            return False, "Aún no hay nadie vinculado: envía el código a tu bot desde Telegram."
        for part in split_text(text) or ["…"]:
            try:
                self._call("sendMessage", {"chat_id": chat, "text": part, "disable_web_page_preview": True},
                           timeout=20)
                self.stats["enviados"] += 1
            except Exception as exc:
                self.stats["errores"] += 1
                msg = api_error(exc)
                LOGGER.warning("Telegram: %s", msg)
                return False, msg
        return True, "Enviado."


CAPTURE_RE = re.compile(r"\b(captura|pantallazo|screenshot|foto de (la|mi) pantalla|"
                        r"qu[eé] (hay|se ve|tengo) en (la|mi) pantalla)\b", re.I)


def wants_capture(text):
    """¿El mensaje pide una captura de la pantalla? (solo frases cortas, para no confundir charlas)."""
    text = str(text or "")
    return len(text) <= 90 and bool(CAPTURE_RE.search(text))


SYSTEM_NOTE_ACTIONS = ("Estás hablando con el usuario por Telegram desde su celular (no está delante del PC). "
                       "Responde breve, en texto plano (sin tablas ni markdown pesado). Puedes pedir acciones en "
                       "su PC igual que en el chat normal: él las confirmará con botones en Telegram (las de "
                       "riesgo alto, solo delante del PC). No digas que ya está hecho: di que te confirme y que le "
                       "contarás el resultado. Si quiere ver la pantalla, dile que escriba «captura».")

SYSTEM_NOTE = ("Estás hablando con el usuario por Telegram desde su celular (no está delante del PC). "
               "Responde breve, en texto plano (sin tablas ni markdown pesado). Por este canal NO puedes "
               "ejecutar acciones en el PC: si pide alguna, dile que la confirme en el PC.")
