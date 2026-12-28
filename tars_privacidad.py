"""TARS · Centro de privacidad (F7 o «centro de privacidad»): qué sale de tu PC, a dónde, cuándo y
cuándo fue la última vez, con un interruptor para cada cosa. También dice qué se queda SIEMPRE en el PC.

flows(win) y summary_text() no dependen de Qt (se prueban y se usan desde Telegram); la ventana sí.
Nunca muestra la dirección del servidor, el modelo ni las claves: solo «LOCAL» o «REMOTO».
"""
from __future__ import annotations

import tars_modos as modos
import tars_salidas as salidas

VOICE_DEST = {"edge": ("Microsoft (voces de Edge)", True), "elevenlabs": ("ElevenLabs", True),
              "omniroute": ("Tu servidor de voz", True), "kokoro": ("Nadie: Kokoro es local", False)}
LOCAL_ONLY = [
    "Tu voz: el micrófono se transcribe en tu PC (faster-whisper). El audio no sale.",
    "Conversaciones, memorias, ajustes y registros: en ~/.tars (las claves, en el Administrador de credenciales).",
    "Partidas, estadísticas y museo de victorias: en ~/.tars/partidas y ~/.tars/museo.",
    "El círculo del modo partida mira la pantalla solo en local para colocarse; no envía nada.",
    "TARS no tiene telemetría propia ni envía nada a su autor.",
]


def _sec(settings, name):
    d = settings.get(name)
    return d if isinstance(d, dict) else {}


def link_kind(base_url):
    from urllib.parse import urlparse
    try:
        host = (urlparse(base_url or "").hostname or "").lower()
    except ValueError:
        return "sin configurar"
    if not host:
        return "sin configurar"
    local = host in ("localhost", "127.0.0.1", "::1") or host.startswith(("192.168.", "10.")) or host.endswith(".local")
    return "LOCAL (en tu PC o tu red)" if local else "REMOTO (fuera de tu red)"


def flows(settings, base_url="", watch_on=False, routines_on=0):
    """Cada cosa que puede salir del PC: dict(key, que, donde, cuando, on, toggle, canal)."""
    srv = f"Tu servidor de modelos · {link_kind(base_url)}"
    watch = _sec(settings, "watch")
    game = _sec(settings, "game")
    tg = _sec(settings, "telegram")
    wa = _sec(settings, "whatsapp")
    news = _sec(settings, "news")
    mem = _sec(settings, "memory")
    perms = _sec(settings, "permissions")
    acts = bool(settings.get("actions_enabled", True))
    screen = bool(settings.get("allow_screen", True))
    send = bool(settings.get("send_screen", True))
    engine = settings.get("tts_engine", "edge")
    vdest, vnet = VOICE_DEST.get(engine, (engine, True))
    out = [
        {"key": "modelo", "que": "Tus mensajes, los últimos 6 intercambios y un resumen del estado del PC",
         "donde": srv, "cuando": "En cada mensaje y en tareas internas (copiloto, proponer memorias)",
         "on": True, "toggle": None, "canal": "modelo"},
        {"key": "memoria", "que": "Hasta 5 memorias relevantes junto a tu mensaje", "donde": srv,
         "cuando": "En cada mensaje, si alguna encaja con lo que dices",
         "on": bool(mem.get("enabled", True)), "toggle": "memory.enabled", "canal": None},
        {"key": "pantalla", "que": "Que TARS pueda ver tu pantalla (capturas)", "donde": "Interruptor general",
         "cuando": "Apagado: ni «mira mi pantalla», ni visión continua, ni copiloto, ni capturas por Telegram",
         "on": screen, "toggle": "allow_screen", "canal": None},
        {"key": "imagenes", "que": "Imágenes de la pantalla", "donde": srv,
         "cuando": "Al pedir «mira mi pantalla» (con vista previa), con visión continua o con el copiloto",
         "on": send and screen, "toggle": "send_screen", "canal": "pantalla"},
        {"key": "vision", "que": "Visión continua (capturas periódicas)", "donde": srv,
         "cuando": "Mientras esté activa; enviar con cada mensaje y comentar por su cuenta son aparte",
         "on": bool(watch_on), "toggle": "watch", "canal": None},
        {"key": "copiloto", "que": "Capturas de tus partidas", "donde": srv,
         "cuando": f"Cada {int(game.get('check_s', 5))} s mientras juegas (si lo aceptaste)",
         "on": bool(game.get("coach", True)) and game.get("consent") is True and screen and send,
         "toggle": "game.coach", "canal": None},
        {"key": "voz", "que": "El texto de cada respuesta hablada", "donde": vdest,
         "cuando": "Cuando TARS habla" + ("" if vnet else " (no sale nada)"),
         "on": bool(settings.get("voice", True)) and vnet, "toggle": "voice", "canal": "voz"},
        {"key": "telegram", "que": "Tus mensajes por Telegram, las respuestas y los resúmenes de partida",
         "donde": "Telegram (cifrado en el viaje, pero Telegram puede leerlo)", "cuando": "Si lo activas",
         "on": bool(tg.get("enabled")), "toggle": "telegram.enabled", "canal": "telegram"},
        {"key": "telegram_acciones", "que": "Acciones en el PC y capturas pedidas desde el celular",
         "donde": "Telegram", "cuando": "Solo con tu «Sí» en botones; lo de riesgo alto, solo delante del PC",
         "on": bool(tg.get("enabled")) and bool(tg.get("actions")), "toggle": "telegram.actions", "canal": None},
        {"key": "whatsapp", "que": "Mensajes por WhatsApp (experimental)", "donde": "Meta", "cuando": "Si lo activas",
         "on": bool(wa.get("enabled")), "toggle": "whatsapp.enabled", "canal": "whatsapp"},
        {"key": "noticias", "que": "Peticiones de titulares (sin datos tuyos)", "donde": "Google Noticias y tus RSS",
         "cuando": "Al saludarte o al pedir noticias", "on": bool(news.get("enabled", True)),
         "toggle": "news.enabled", "canal": "noticias"},
        {"key": "puesto", "que": "Tu puesto y los títulos de tus recetas", "donde": srv,
         "cuando": "En cada mensaje (se editan en el centro de operaciones, F8)", "on": True, "toggle": None,
         "canal": None},
        {"key": "archivos", "que": "El texto de los archivos y carpetas que lea para ti (tapa claves y contraseñas)",
         "donde": srv, "cuando": "Cuando le pides algo que lo necesita; sin permiso «permitir», te pregunta antes",
         "on": acts and perms.get("leer_archivo") != "bloquear", "toggle": "permissions.leer_archivo", "canal": None},
        {"key": "webs", "que": "La dirección de cada página que lea", "donde": "Esa web (y su texto, a tu servidor)",
         "cuando": "Cuando le pides leer una página; nunca direcciones de tu red local",
         "on": acts and perms.get("leer_web") != "bloquear", "toggle": "permissions.leer_web", "canal": "web"},
        {"key": "calendario", "que": "Título, hora y lugar de tus eventos (nunca la descripción ni los invitados)",
         "donde": srv, "cuando": "Al preguntar por tu agenda, en el saludo y en rutinas que lo usen; se descarga del "
                                 "servidor de tu calendario",
         "on": bool(settings.get("cal_url")) and acts and perms.get("leer_calendario") != "bloquear",
         "toggle": "permissions.leer_calendario" if settings.get("cal_url") else None, "canal": "calendario"},
        {"key": "rutinas", "que": "Los encargos de tus rutinas y lo que necesiten leer", "donde": srv,
         "cuando": ("A su hora, y Windows abre TARS si está cerrado" if (settings.get("routines") or {}).get("wake") else
                    "A su hora, con TARS abierto") + f" ({routines_on} activas; se pausan en F8)",
         "on": bool(routines_on), "toggle": None, "canal": None},
    ]
    return out


def _active_routines(win):
    store = getattr(win, "routines", None)
    return sum(bool(r["activa"]) for r in store.items()) if store is not None else 0


def summary_text(settings, win=None):
    """Resumen en texto (para Telegram o el chat)."""
    from tars_cerebro import API_BASE_URL
    watch_on = bool(win.watch_on()) if win is not None and hasattr(win, "watch_on") else False
    lines = ["Lo que sale de tu PC ahora:"]
    for f in flows(settings, API_BASE_URL, watch_on, _active_routines(win)):
        mark = "●" if f["on"] else "○"
        last = f" · última vez {salidas.ago(f['canal'])}" if f["canal"] and f["on"] else ""
        lines.append(f"{mark} {f['que']} → {f['donde']}{last}")
    active = modos.cfg_of(settings)["active"]
    if active:
        lines.append(f"Modo activo: {modos.MODES[active]['name']}")
    return "\n".join(lines)


# ---------------------------------------------------------------- ventana (Qt)
def _dialog_class():
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtWidgets import (QCheckBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                                 QVBoxLayout, QWidget)

    from tars_estado import tars_config, theme

    class PrivacyCenter(QDialog):
        """Tabla «qué · a dónde · cuándo · última vez · interruptor». Solo se refresca abierta."""

        def __init__(self, win):
            super().__init__(win)
            self.win = win
            self.setObjectName("tarsSettings")          # mismo aspecto que ⚙ AJUSTES (sin estilos nuevos)
            self.setWindowTitle("TARS · Centro de privacidad")
            self.setModal(False)
            self.resize(980, 640)
            self.setMinimumSize(700, 460)
            self._rows = {}
            self._filling = False
            lay = QVBoxLayout(self)
            lay.setContentsMargins(20, 16, 20, 16)
            lay.setSpacing(10)
            head = QHBoxLayout()
            self.title = QLabel("CENTRO DE PRIVACIDAD")
            self.mode_btn = QPushButton("")
            self.mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.mode_btn.clicked.connect(self._toggle_privacy_mode)
            head.addWidget(self.title)
            head.addStretch(1)
            head.addWidget(self.mode_btn)
            lay.addLayout(head)
            self.sub = QLabel("Qué sale de tu PC, a dónde y cuándo. Los interruptores cambian el ajuste real al "
                              "momento. Nunca se muestran la dirección del servidor, el modelo ni las claves.")
            self.sub.setWordWrap(True)
            lay.addWidget(self.sub)
            area = QScrollArea()
            area.setWidgetResizable(True)
            body = QWidget()
            self.grid = QGridLayout(body)
            self.grid.setHorizontalSpacing(14)
            self.grid.setVerticalSpacing(8)
            for col, text in enumerate(("", "QUÉ SALE", "A DÓNDE", "CUÁNDO", "ÚLTIMA VEZ")):
                h = QLabel(text)
                h.setObjectName("privHead")
                self.grid.addWidget(h, 0, col)
            self.grid.setColumnStretch(1, 3)
            self.grid.setColumnStretch(2, 2)
            self.grid.setColumnStretch(3, 3)
            area.setWidget(body)
            lay.addWidget(area, 1)
            self.local = QLabel("")
            self.local.setWordWrap(True)
            lay.addWidget(self.local)
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.refresh)
            self._style()

        def _style(self):
            acc = theme["accent"]
            self.setStyleSheet(
                f"QLabel#privTitle {{ color: {acc}; }}"
                f"QLabel#privHead {{ color: {acc}; font-weight: bold; letter-spacing: 1px; }}"
                f"QLabel#privOff {{ color: rgba(200,200,200,110); }}"
                f"QPushButton {{ padding: 6px 12px; border: 1px solid {acc}; border-radius: 6px; }}")
            self.title.setObjectName("privTitle")
            f = self.title.font()
            f.setBold(True)
            f.setPointSize(f.pointSize() + 4)
            f.setLetterSpacing(f.SpacingType.AbsoluteSpacing, 3)
            self.title.setFont(f)

        def showEvent(self, e):
            self.refresh()
            self.timer.start(2000)
            super().showEvent(e)

        def hideEvent(self, e):
            self.timer.stop()
            super().hideEvent(e)

        def keyPressEvent(self, e):
            if e.key() in (Qt.Key.Key_Escape, Qt.Key.Key_F7):
                self.close()
            else:
                super().keyPressEvent(e)

        def refresh(self):
            import tars_cerebro as cerebro
            self._filling = True
            try:
                for r, f in enumerate(flows(tars_config, cerebro.API_BASE_URL, self.win.watch_on(),
                                               _active_routines(self.win)), start=1):
                    row = self._rows.get(f["key"])
                    if row is None:
                        box = QCheckBox()
                        box.setToolTip("Se cambia donde indica la columna «Cuándo»" if not f["toggle"] and f["key"] != "modelo"
                                       else "Siempre activo: es el chat" if not f["toggle"] else "Activar / desactivar")
                        box.toggled.connect(lambda on, k=f["key"]: self._toggle(k, on))
                        labels = [QLabel() for _ in range(4)]
                        for lb in labels:
                            lb.setWordWrap(True)
                            lb.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                        self.grid.addWidget(box, r, 0, Qt.AlignmentFlag.AlignTop)
                        for c, lb in enumerate(labels, start=1):
                            self.grid.addWidget(lb, r, c, Qt.AlignmentFlag.AlignTop)
                        row = self._rows[f["key"]] = (box, labels)
                    box, labels = row
                    box.setChecked(bool(f["on"]))
                    box.setEnabled(bool(f["toggle"]))
                    last = salidas.ago(f["canal"]) if f["canal"] else "—"
                    for lb, text in zip(labels, (f["que"], f["donde"], f["cuando"], last)):
                        lb.setText(text)
                        lb.setObjectName("" if f["on"] else "privOff")
                        lb.setStyleSheet("" if f["on"] else "color: rgba(200,200,200,110);")
                active = modos.cfg_of(tars_config)["active"]
                self.mode_btn.setText("SALIR DEL MODO PRIVACIDAD" if active == "privacidad"
                                      else "◌ ACTIVAR MODO PRIVACIDAD")
                self.local.setText("SIEMPRE EN TU PC:\n" + "\n".join("· " + x for x in LOCAL_ONLY) +
                                   (f"\n\nModo activo: {modos.MODES[active]['name']}" if active else ""))
            finally:
                self._filling = False

        def _toggle(self, key, on):
            if self._filling:
                return
            w = self.win
            if key == "memoria":
                d = tars_config.setdefault("memory", {})
                d["enabled"] = bool(on)
            elif key == "pantalla":
                tars_config["allow_screen"] = bool(on)
                w.apply_watch()
                w._refresh_watch_button()
            elif key == "imagenes":
                tars_config["send_screen"] = bool(on)
                w.apply_watch()
                w._refresh_watch_button()
            elif key == "vision":
                w.set_watch(bool(on))                   # encender pide consentimiento en el chat
            elif key == "copiloto":
                w.set_game_coach(bool(on))
            elif key == "voz":
                if not on:
                    w.stop_voice()
                tars_config["voice"] = bool(on)
                w._refresh_voice_button()
            elif key == "telegram":
                w.tg_cfg()["enabled"] = bool(on)
                w.start_telegram() if on else (w.stop_telegram(), w._tg_status(False, "Desactivado", quiet=True))
            elif key == "telegram_acciones":
                w.tg_cfg()["actions"] = bool(on)
            elif key == "whatsapp":
                w.wa_cfg()["enabled"] = bool(on)
                w.start_whatsapp() if on else w.stop_whatsapp()
            elif key == "noticias":
                tars_config.setdefault("news", {})["enabled"] = bool(on)
            elif key in ("archivos", "webs", "calendario"):   # encender vuelve a «preguntar», nunca a «permitir»
                w.set_permission({"archivos": "leer_archivo", "webs": "leer_web"}.get(key, "leer_calendario"),
                                 "preguntar" if on else "bloquear")
            w.config_save_timer.start()
            w._refresh_settings()
            self.refresh()

        def _toggle_privacy_mode(self):
            active = modos.cfg_of(tars_config)["active"]
            self.win.set_mode(None if active == "privacidad" else "privacidad")
            self.refresh()

    return PrivacyCenter


_CLASS = []


def PrivacyCenter(win):  # noqa: N802 (se usa como clase)
    if not _CLASS:
        _CLASS.append(_dialog_class())
    return _CLASS[0](win)
