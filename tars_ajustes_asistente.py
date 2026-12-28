"""⚙ AJUSTES · pestaña ASISTENTE: visión, modos, Telegram, WhatsApp, saludo, noticias, acciones e inicio.

Mezcla de SettingsDialog (tars_ajustes.py): usa self.* del diálogo y sus utilidades (_form, _note…).
Separada del archivo principal en la 1.9.0 sin cambiar el aspecto ni el comportamiento."""
import sys
import os
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                             QLabel, QLineEdit, QPushButton, QComboBox, QDialog,
                             QTabWidget, QFormLayout, QSlider, QCheckBox, QColorDialog, QFontComboBox,
                             QScrollArea, QListWidget, QListWidgetItem, QInputDialog, QFileDialog,
                             QMessageBox, QSpinBox, QTimeEdit, QPlainTextEdit)
from PyQt6.QtCore import Qt, QTime
from PyQt6.QtGui import QColor, QBrush, QFont

import tars_calendario as calendario
import tars_cerebro as cerebro
import tars_memoria as memoria
import tars_luces as luces
import tars_sistema as sistema
import tars_acciones as acciones
import tars_noticias as noticias
import tars_modos as modos
from tars_voz import (voice_settings_from_env, ENGINES, ELEVEN_DEFAULT_MODEL, ELEVEN_DEFAULT_VOICE, ELEVEN_MODELS,
                     KOKORO_VOICES, KOKORO_LANGS, mic_problem, MIC_MODELS, EDGE_VOICES, EDGE_DEFAULT_VOICE)
from tars_estado import (
    QUALITY_PRESETS,
    VISUAL_LOOK,
    VISUAL_OPTIONS,
    VISUAL_PERF,
    appearance,
    set_vis,
    vis,
    COLOR_KEYS,
    CORE_STYLES,
    THEMES,
    THEME_STATE,
    VERSION,
    comfort_on,
    core_style,
    font_scale,
    history,
    memory_store,
    section,
    spin_factor,
    tars_config,
    theme,
)
from tars_ajustes_comun import PRIVACY_SUMMARY, link_label  # noqa: F401


class AsistenteTabMixin:
    # ---------- ASISTENTE: visión, saludo, noticias, acciones, inicio ----------
    def _assistant_tab(self):
        page, form = self._form()
        self.as_widgets = {}

        def chk(key, label, section_name, default=True, cb=None):
            w = QCheckBox(label)
            w.toggled.connect(lambda on, k=key, sec=section_name: self._as_set(sec, k, on, cb))
            form.addRow("", w)
            self.as_widgets[(section_name, key)] = (w, default)
            return w

        def spin(key, label, section_name, lo, hi, default, suffix, cb=None):
            w = QSpinBox()
            w.setRange(lo, hi)
            w.setSuffix(suffix)
            w.valueChanged.connect(lambda v, k=key, sec=section_name: self._as_set(sec, k, v, cb))
            form.addRow(label, w)
            self.as_widgets[(section_name, key)] = (w, default)
            return w

        form.addRow(self._title("VISIÓN DE PANTALLA"))
        w = chk("enabled", "TARS ve tu pantalla de forma continua (apagado de fábrica; pide permiso)", "watch", False)
        w.toggled.disconnect()
        w.toggled.connect(lambda on: (not self._filling) and self.win.set_watch(on))
        chk("attach", "Enviar la pantalla actual con cada mensaje (solo con la visión continua activa)", "watch", False)
        chk("proactive", "Comentar por su cuenta si ve algo útil o gracioso", "watch", False)
        chk("pause_in_games", "No mirar mientras juegas", "watch", True)
        spin("check_s", "Mirar cada", "watch", 5, 300, 20, " s", lambda: self.win.apply_watch())
        spin("comment_min", "Como mucho un comentario cada", "watch", 1, 120, 5, " min")
        self.as_exclude = QLineEdit()
        self.as_exclude.setPlaceholderText("palabras de ventanas que nunca mira, separadas por comas")
        self.as_exclude.editingFinished.connect(lambda: self._as_set(
            "watch", "exclude", [x.strip() for x in self.as_exclude.text().split(",") if x.strip()]))
        form.addRow("No mirar", self.as_exclude)
        form.addRow("", self._note("TARS no sale en sus propias capturas y nunca mira gestores de contraseñas, "
                                   "bancos ni ventanas privadas. Las capturas no se guardan. Necesita un modelo "
                                   "con visión; si el tuyo no la tiene, se apaga sola. Por chat: «deja de mirar "
                                   "mi pantalla» / «vigila mi pantalla»."))

        form.addRow(self._title("MODO PARTIDA (HALO INFINITE, CYBERPUNK 2077, MINECRAFT…)"))
        chk("overlay", "Al jugar, reducir TARS a un círculo flotante encima del juego", "game", True)
        chk("coach", "Copiloto: mirar la partida y avisar de oportunidades y peligros", "game", True)
        chk("voice", "Decir los avisos en voz alta (además de la burbuja)", "game", True)
        chk("hide_main", "Minimizar la ventana grande mientras juegas (si está en el mismo monitor)", "game", True)
        chk("exclude_capture", "Que el círculo no salga en capturas ni directos", "game", True)
        chk("museum", "Museo de victorias: guardar en tu PC la captura de tus mejores momentos", "game", True)
        chk("funeral", "Funeral de partidas: un parte solemne y ridículo cuando pierdes", "game", True)
        chk("telegram_summary", "Al terminar, mandarme por Telegram el resumen comparado con mi media", "game", True)
        spin("check_s", "Mirar la partida cada", "game", 2, 60, 5, " s")
        spin("tip_min_s", "Como mucho un aviso cada", "game", 4, 300, 10, " s")
        spin("size", "Tamaño del círculo", "game", 70, 220, 120, " px")
        self.as_game_model = QLineEdit()
        self.as_game_model.setPlaceholderText("vacío = el mismo modelo del chat")
        self.as_game_model.editingFinished.connect(lambda: self._as_set(
            "game", "model", self.as_game_model.text().strip()))
        form.addRow("Modelo del copiloto", self.as_game_model)
        form.addRow("", self._note("El círculo no recibe clics (pasan al juego), se coloca solo donde no tapa el HUD "
                                   "y se aparta del centro. Para el copiloto conviene un modelo rápido que vea "
                                   "imágenes por sí mismo (si el del chat no tiene visión, el servidor tiene que "
                                   "describirle cada captura y los avisos llegan tarde). Necesita el juego en "
                                   "«pantalla completa sin bordes» o "
                                   "ventana. Pregúntale lo que quieras con Ctrl+Alt+T. Al cerrar el juego verás "
                                   "un informe de lo que costó TARS (en ~/.tars/partidas)."))

        form.addRow(self._title("MODOS DE ACTIVIDAD"))
        self.mode_active = QComboBox()
        self.mode_active.addItem("Ninguno (tus ajustes de siempre)", None)
        for key in modos.ORDER:
            self.mode_active.addItem(f"{modos.MODES[key]['icon']} {modos.MODES[key]['name']}", key)
        self.mode_active.currentIndexChanged.connect(
            lambda i: (not self._filling) and self.win.set_mode(self.mode_active.itemData(i)))
        form.addRow("Modo activo", self.mode_active)
        self.mode_auto = QCheckBox("Cambiar de modo solo: Juego al jugar, Descanso de noche (23–6 h) y Privacidad "
                                   "con ventanas privadas")
        self.mode_auto.toggled.connect(lambda on: (not self._filling) and self.win.mode_command(
            ("auto_on" if on else "auto_off", None)))
        form.addRow("", self.mode_auto)
        self.mode_edit = {}
        for key in modos.ORDER:
            if key == "privacidad":
                continue
            humor = QSpinBox()
            humor.setRange(0, 100)
            humor.setSuffix(" % humor")
            prof = QComboBox()
            voice = QComboBox()
            voice.addItem("voz: igual", None)
            voice.addItem("voz: sí", True)
            voice.addItem("voz: no", False)
            for w in (humor, prof, voice):
                w.setToolTip(modos.MODES[key]["desc"])
            humor.valueChanged.connect(lambda v, k=key: self._mode_custom(k, "humor", int(v)))
            prof.currentIndexChanged.connect(lambda i, k=key, w=prof: self._mode_custom(k, "profile", w.itemData(i)))
            voice.currentIndexChanged.connect(lambda i, k=key, w=voice: self._mode_custom(k, "voice", w.itemData(i)))
            self.mode_edit[key] = (humor, prof, voice)
            form.addRow(f"{modos.MODES[key]['icon']} {modos.MODES[key]['name']}", self._row(humor, prof, voice))
        form.addRow("", self._note("Cada modo cambia humor, personalidad, voz, animación del núcleo y comentarios; "
                                   "al salir, todo vuelve a como estaba. Privacidad deja a TARS sin ver ni enviar tu "
                                   "pantalla. También por chat, voz o Telegram: «modo estudio», «sal del modo», "
                                   "«qué modos hay». Los cambios se notan la próxima vez que entres en ese modo."))

        form.addRow(self._title("TELEGRAM"))
        self.tg_enabled = QCheckBox("Hablar con TARS por Telegram desde el celular")
        form.addRow("", self.tg_enabled)
        self.tg_actions = QCheckBox("Dejar que haga cosas en el PC desde Telegram (te pregunta con botones)")
        self.tg_actions.toggled.connect(lambda on: self._as_set("telegram", "actions", bool(on)))
        form.addRow("", self.tg_actions)
        self.tg_token = QLineEdit()
        self.tg_token.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Token del bot", self.tg_token)
        self.tg_owner = self._note("")
        form.addRow("Vinculado a", self.tg_owner)
        btns = QHBoxLayout()
        btns.addWidget(self._button("GUARDAR Y CONECTAR", self._tg_save))
        btns.addWidget(self._button("ENVIARME UNA PRUEBA", lambda: self.win.tg_test()))
        btns.addWidget(self._button("DESVINCULAR", lambda: (self.win.tg_unpair(), self._tg_refresh())))
        form.addRow("", btns)
        self.tg_status = self._note("")
        form.addRow("Estado", self.tg_status)
        form.addRow("", self._note("En Telegram habla con @BotFather, envía /newbot, ponle nombre y copia aquí el token "
                                   "que te da. Luego abre tu bot y envíale el código de 6 cifras de arriba: desde ese "
                                   "momento solo te responde a ti. No necesita túnel ni puertos, el token se guarda "
                                   "protegido. Las acciones en el PC siguen los mismos permisos que en el PC: las de riesgo alto o en «preguntar» te "
                                   "llegan con botones Sí/No y las bloqueadas por seguridad nunca se hacen."))

        form.addRow(self._title("WHATSAPP (PRUEBA)"))
        self.wa_enabled = QCheckBox("Hablar con TARS por WhatsApp desde el celular")
        form.addRow("", self.wa_enabled)
        self.wa_phone_id = QLineEdit()
        self.wa_phone_id.setPlaceholderText("Phone number ID (Meta → tu app → WhatsApp → API Setup)")
        form.addRow("Phone number ID", self.wa_phone_id)
        self.wa_owner = QLineEdit()
        self.wa_owner.setPlaceholderText("tu número personal con código de país: +57…")
        form.addRow("Mi número", self.wa_owner)
        self.wa_token = QLineEdit()
        self.wa_token.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Token de acceso", self.wa_token)
        self.wa_secret = QLineEdit()
        self.wa_secret.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("App secret", self.wa_secret)
        self.wa_ngrok = QLineEdit()
        self.wa_ngrok.setPlaceholderText("opcional: tu dominio fijo de ngrok (algo.ngrok-free.app)")
        form.addRow("Túnel (ngrok)", self.wa_ngrok)
        self.wa_port = QSpinBox()
        self.wa_port.setRange(1024, 65535)
        form.addRow("Puerto local", self.wa_port)
        self.wa_verify = QLineEdit()
        self.wa_verify.setReadOnly(True)
        form.addRow("Verify token", self.wa_verify)
        btns = QHBoxLayout()
        btns.addWidget(self._button("GUARDAR Y CONECTAR", self._wa_save))
        btns.addWidget(self._button("ENVIARME UNA PRUEBA", lambda: (self._wa_save(), self.win.wa_test())))
        form.addRow("", btns)
        self.wa_status = self._note("")
        form.addRow("Estado", self.wa_status)
        form.addRow("", self._note("En Meta → tu app → WhatsApp → Configuration → Webhook pon como «Callback URL» "
                                   "https://<tu-túnel>/ y como «Verify token» el de arriba, y suscríbete a «messages». "
                                   "Solo responde a tu número, verifica la firma de Meta y no ejecuta acciones en el PC. "
                                   "Las claves se guardan protegidas. Ojo: Meta no permite asistentes de IA generales "
                                   "en su API; el número podría ser bloqueado."))

        form.addRow(self._title("SALUDO Y NOTICIAS"))
        chk("enabled", "Saludarme al abrir TARS", "greeting", True)
        chk("news", "Incluir las noticias del día en el saludo", "greeting", True)
        chk("calendar", "Incluir lo que te queda hoy en el calendario, si está conectado", "greeting", True)
        chk("once_per_day", "Saludar solo la primera vez de cada día", "greeting", False)
        chk("enabled", "Noticias activadas (también con «noticias» o «noticias de …»)", "news", True)
        self.as_region = QComboBox()
        for key, (name, *_r) in noticias.REGIONS.items():
            self.as_region.addItem(name, key)
        self.as_region.currentIndexChanged.connect(lambda _: self._as_set("news", "region", self.as_region.currentData()))
        form.addRow("Región", self.as_region)
        chk("general", "Titulares generales de la región", "news", True)
        self.as_topics = QLineEdit()
        self.as_topics.setPlaceholderText("temas separados por comas: tecnología, videojuegos, F1…")
        self.as_topics.editingFinished.connect(lambda: self._as_set(
            "news", "topics", [x.strip() for x in self.as_topics.text().split(",") if x.strip()]))
        form.addRow("Mis temas", self.as_topics)
        self.as_feeds = QPlainTextEdit()
        self.as_feeds.setPlaceholderText("feeds RSS/Atom propios, uno por línea (https://…)")
        self.as_feeds.setMinimumHeight(80)
        self.as_feeds.textChanged.connect(lambda: self._as_set(
            "news", "feeds", [x.strip() for x in self.as_feeds.toPlainText().splitlines() if x.strip()]))
        form.addRow("Mis fuentes", self.as_feeds)
        sugg = QHBoxLayout()
        for name, url in noticias.SUGGESTED_FEEDS:
            sugg.addWidget(self._button("+ " + name.split(" (")[0], lambda _=False, u=url: self._as_add_feed(u)))
        form.addRow("Añadir", sugg)
        self.as_news_excl = QLineEdit()
        self.as_news_excl.setPlaceholderText("palabras que no quieres ver (p. ej. fútbol, farándula)")
        self.as_news_excl.editingFinished.connect(lambda: self._as_set(
            "news", "exclude", [x.strip() for x in self.as_news_excl.text().split(",") if x.strip()]))
        form.addRow("Ocultar", self.as_news_excl)
        spin("count", "Titulares por resumen", "news", 2, 15, 6, "")
        form.addRow("", self._button("PROBAR: NOTICIAS AHORA", lambda: self.win.show_news()))

        form.addRow(self._title("CALENDARIO"))
        self.cal_link = QLineEdit()
        self.cal_link.setEchoMode(QLineEdit.EchoMode.Password)
        self.cal_link.returnPressed.connect(self._cal_save)
        form.addRow("Enlace privado", self.cal_link)
        btns = QHBoxLayout()
        btns.addWidget(self._button("CONECTAR", self._cal_save))
        btns.addWidget(self._button("DESCONECTAR", lambda: self.win.cal_disconnect()))
        form.addRow("", btns)
        self.cal_status = self._note("")
        form.addRow("Estado", self.cal_status)
        form.addRow("", self._note(calendario.HOW_TO + " Outlook y iCloud también dan un enlace .ics o webcal://. Puedes "
                                   "pegar hasta cuatro, separados por espacios. TARS solo puede leer: a tu modelo le llegan "
                                   "título, hora y lugar, nunca la descripción ni los invitados. Quien tenga el enlace puede "
                                   "ver tu calendario: se guarda protegido, y en Google puedes restablecerlo cuando quieras."))

        form.addRow(self._title("ACCIONES EN EL PC"))
        self.as_actions = QCheckBox("Permitir que TARS haga cosas en el PC (abrir apps, webs, archivos, comandos…)")
        self.as_actions.toggled.connect(lambda on: self._as_root("actions_enabled", on))
        form.addRow("", self.as_actions)
        self.as_perm = {}
        for kind, label in acciones.LABELS.items():
            cb = QComboBox()
            for mode, txt in (("preguntar", "Preguntar"), ("permitir", "Sin preguntar"), ("bloquear", "Nunca")):
                cb.addItem(txt, mode)
            cb.currentIndexChanged.connect(lambda _, k=kind, c=cb: (not self._filling) and self.win.set_permission(
                k, c.currentData()))
            form.addRow(label[0].upper() + label[1:], cb)
            self.as_perm[kind] = cb
        form.addRow("", self._note("Al pedirte permiso puedes elegir «Sí, siempre» o «Nunca» y queda guardado aquí. "
                                   "También por chat: «puedes abrir apps sin preguntar», «pregúntame antes de "
                                   "ejecutar comandos». Los archivos que crea van a Documentos/TARS si no dices "
                                   "otra carpeta."))

        form.addRow(self._title("INICIO"))
        self.as_autostart = QCheckBox("Abrir TARS al iniciar Windows")
        self.as_autostart.toggled.connect(lambda on: (not self._filling) and self.win.set_autostart(on))
        form.addRow("", self.as_autostart)
        self.as_start_min = QCheckBox("Arrancar minimizado (solo saluda y queda en la barra de tareas)")
        self.as_start_min.toggled.connect(lambda on: self._as_root("start_minimized", on))
        form.addRow("", self.as_start_min)
        return page

    def _mode_custom(self, key, field, value):
        if self._filling:
            return
        c = self.win.modes_cfg()
        c.setdefault("custom", {}).setdefault(key, {})[field] = value
        self._save()

    def _modes_refresh(self):
        cfg = modos.cfg_of(tars_config)
        self.mode_active.setCurrentIndex(max(0, self.mode_active.findData(cfg["active"])))
        self.mode_auto.setChecked(cfg["auto"])
        names = list(cerebro.all_profiles(tars_config))
        for key, (humor, prof, voice) in self.mode_edit.items():
            ov = modos.overrides(key, cfg)
            humor.setValue(int(ov.get("humor", tars_config.get("humor", 60))))
            if prof.count() != len(names) + 1:
                prof.clear()
                prof.addItem("personalidad: igual", None)
                for n in names:
                    prof.addItem(f"personalidad: {n}", n)
            prof.setCurrentIndex(max(0, prof.findData(ov.get("profile"))))
            voice.setCurrentIndex(max(0, voice.findData(ov.get("voice"))) if "voice" in ov else 0)

    def _cal_save(self):
        self.win.cal_connect(self.cal_link.text())

    def set_cal_status(self, ok, text):
        self.cal_status.setText({True: "● ", False: "✖ ", None: ""}[ok] + text)
        self.cal_status.setStyleSheet("" if ok is None else f"color: {theme['accent'] if ok else '#ff6b6b'};")
        if ok:
            self.cal_link.clear()                     # nunca se queda a la vista ni se rellena
        self.cal_link.setPlaceholderText("•••••••• guardado — pega otro solo si quieres cambiarlo"
                                         if tars_config.get("cal_url") else "https://calendar.google.com/calendar/ical/…/basic.ics")

    def _tg_save(self):
        c = self.win.tg_cfg()
        c.update(enabled=self.tg_enabled.isChecked())
        if self.tg_token.text().strip():
            tars_config["tg_token"] = self.tg_token.text().strip()
        self.tg_token.clear()
        self._save()
        self.win.start_telegram()
        self._tg_refresh()

    def _tg_refresh(self):
        c = self.win.tg_cfg()
        self.tg_enabled.setChecked(bool(c.get("enabled")))
        filling, self._filling = self._filling, True
        self.tg_actions.setChecked(bool(c.get("actions")))
        self._filling = filling
        self.tg_token.clear()                         # nunca se rellena con el token guardado
        self.tg_token.setPlaceholderText("•••••••• guardado — escribe otro solo si quieres cambiarlo"
                                         if tars_config.get("tg_token") else "pega aquí el token de @BotFather")
        if c.get("owner_id"):
            self.tg_owner.setText(str(c.get("owner_name") or "tu chat") + " · solo responde a ese chat")
        else:
            self.tg_owner.setText(f"nadie todavía · envíale al bot el código {c.get('pair_code', '')}")
        self.set_tg_status(*getattr(self.win, "tg_state", (False, "Desactivado")))

    def set_tg_status(self, ok, text):
        self.tg_status.setText(("● " if ok else "✖ ") + text)
        self.tg_status.setStyleSheet(f"color: {theme['accent'] if ok else '#ff6b6b'};")

    def _wa_save(self):
        c = self.win.wa_cfg()
        c.update(enabled=self.wa_enabled.isChecked(), phone_number_id=self.wa_phone_id.text().strip(),
                 owner=self.wa_owner.text().strip(), ngrok_domain=self.wa_ngrok.text().strip(),
                 port=int(self.wa_port.value()))
        for wdg, field in ((self.wa_token, "wa_token"), (self.wa_secret, "wa_app_secret")):
            if wdg.text().strip():
                tars_config[field] = wdg.text().strip()
            wdg.clear()
        self._save()
        self.win.start_whatsapp()
        self._wa_refresh()

    def _wa_refresh(self):
        c = self.win.wa_cfg()
        self.wa_enabled.setChecked(bool(c.get("enabled")))
        self.wa_phone_id.setText(str(c.get("phone_number_id") or ""))
        self.wa_owner.setText(str(c.get("owner") or ""))
        self.wa_ngrok.setText(str(c.get("ngrok_domain") or ""))
        self.wa_port.setValue(int(c.get("port") or 8787))
        self.wa_verify.setText(str(c.get("verify_token") or ""))
        for wdg, field in ((self.wa_token, "wa_token"), (self.wa_secret, "wa_app_secret")):
            wdg.clear()                               # nunca se rellena con la clave guardada
            wdg.setPlaceholderText("•••••••• guardado — escribe otro solo si quieres cambiarlo"
                                   if tars_config.get(field) else "pégalo aquí")
        self.set_wa_status(*getattr(self.win, "wa_state", (False, "Desactivado")))

    def set_wa_status(self, ok, text):
        self.wa_status.setText(("● " if ok else "✖ ") + text)
        self.wa_status.setStyleSheet(f"color: {theme['accent'] if ok else '#ff6b6b'};")

    def _as_set(self, section_name, key, value, cb=None):
        if self._filling:
            return
        sec = tars_config.get(section_name)
        if not isinstance(sec, dict):
            sec = tars_config[section_name] = {}
        sec[key] = value
        self._save()
        if cb:
            cb()
        if section_name == "watch":
            self.win._refresh_watch_button()

    def _as_root(self, key, value):
        if self._filling:
            return
        tars_config[key] = bool(value)
        self._save()

    def _as_add_feed(self, url):
        feeds = noticias.cfg_of(tars_config)["feeds"]
        if url not in feeds:
            self._as_set("news", "feeds", feeds + [url])
            self._as_refresh()

    def _as_refresh(self):
        self._wa_refresh()
        self._tg_refresh()
        self.set_cal_status(*getattr(self.win, "cal_state", None) or (
            (True, "Conectado") if tars_config.get("cal_url") else (False, "Sin conectar")))
        self._modes_refresh()
        watch = self.win.watch_cfg()
        greet = self.win.greet_cfg()
        news = noticias.cfg_of(tars_config)
        secs = {"watch": watch, "greeting": greet, "news": news, "game": self.win.game_cfg()}
        for (sec, key), (w, default) in self.as_widgets.items():
            w.blockSignals(True)
            val = secs[sec].get(key, default)
            if isinstance(w, QCheckBox):
                w.setChecked(bool(val))
            else:
                w.setValue(int(val))
            w.blockSignals(False)
        for wdg, text in ((self.as_exclude, ", ".join(watch.get("exclude", []))),
                          (self.as_topics, ", ".join(news["topics"])),
                          (self.as_news_excl, ", ".join(news["exclude"])),
                          (self.as_game_model, str(secs["game"].get("model") or ""))):
            wdg.blockSignals(True)
            wdg.setText(text)
            wdg.blockSignals(False)
        self.as_feeds.blockSignals(True)
        self.as_feeds.setPlainText("\n".join(news["feeds"]))
        self.as_feeds.blockSignals(False)
        self.as_region.blockSignals(True)
        self.as_region.setCurrentIndex(max(0, self.as_region.findData(news["region"])))
        self.as_region.blockSignals(False)
        perms = acciones.permissions_of(tars_config)
        for kind, cb in self.as_perm.items():
            cb.blockSignals(True)
            cb.setCurrentIndex(max(0, cb.findData(perms[kind])))
            cb.blockSignals(False)
        for wdg, val in ((self.as_actions, tars_config.get("actions_enabled", True)),
                         (self.as_autostart, self.win.autostart_enabled()),
                         (self.as_start_min, tars_config.get("start_minimized", False))):
            wdg.blockSignals(True)
            wdg.setChecked(bool(val))
            wdg.blockSignals(False)
