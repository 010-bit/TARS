"""TARS · centro de operaciones (F8): qué hizo, qué hará y qué espera tu firma, y las piezas que lo forman.

Criterios de diseño (de guías de interfaces para agentes de IA y de paneles oscuros):
  · lo primero, lo que necesita una decisión tuya, con el texto completo de lo que vas a autorizar;
  · después, la línea del día: qué se hizo, cómo acabó y qué viene;
  · la autonomía se ajusta aquí mismo, por tipo de acción, con tres posiciones;
  · superficies casi negras, un solo acento (el del tema) y jerarquía por tamaño y espacio. El verde, el
    ámbar y el rojo solo significan permiso o resultado, y siempre van con su palabra al lado.
Nada se guarda sin pulsar «Guardar», y borrar pide un segundo clic.
"""
from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

import tars_acciones as acciones
import tars_aprendizaje as aprendizaje
import tars_cerebro as cerebro
import tars_puesto as puesto
import tars_recetas as recetas
import tars_rutinas as rutinas
from tars_estado import UI_SCALE, memory_store, section, tars_config, theme

GREEN, AMBER, RED = "#5FD39A", "#F2B450", "#FF6B62"
MODE_INFO = (("permitir", "Lo hace", GREEN), ("preguntar", "Pregunta", AMBER), ("bloquear", "Nunca", RED))
PAGES = (("hoy", "Hoy"), ("puesto", "Puesto"), ("recetas", "Recetas"), ("rutinas", "Rutinas"),
         ("permisos", "Permisos"), ("equipo", "Equipo"), ("aprender", "Aprender"))
STATE = {"hecha": (GREEN, "hecha"), "falló": (RED, "falló"), "tarde": (AMBER, "se me pasó"),
         "marcha": (None, "en marcha"), "próxima": (None, "próxima")}


# ---------------------------------------------------------------- datos (sin widgets: se prueban solos)
def card_info(cid, card, get_routine=lambda rid: None):
    """(título, detalle, aviso, [(botón, enlace)]) de una tarjeta que espera respuesta; None si no es de aquí."""
    kind = card.get("type")
    if kind == "action":
        a = card["action"]
        what = "ejecutar este comando" if a["tipo"] == "ejecutar" else acciones.describe(a)
        warn = card["forced"] if isinstance(card.get("forced"), str) else acciones.risk(a)[1]
        return (what[:1].upper() + what[1:], acciones.full_text(a), warn,
                [("Sí, hazlo", f"tars:act-yes:{cid}"), ("No", f"tars:act-no:{cid}")])
    if kind == "ops-permiso":
        r = get_routine(card["routine"])
        return (f"La rutina «{r['nombre'] if r else '?'}» necesita permiso",
                "Para " + ", ".join(acciones.LABELS[k] for k in card["keys"]) + ". Solo valdrá para esta rutina.", "",
                [("Permitir y repetir", f"tars:perm-si:{cid}"), ("No", f"tars:perm-no:{cid}")])
    if kind == "ops-rutina":
        req = card["req"]
        return (f"Crear una rutina: {rutinas.when_text(req['cuando'])}", rutinas.task_text(req["encargo"]), "",
                [("Crear", f"tars:rut-si:{cid}"), ("No", f"tars:rut-no:{cid}")])
    if kind == "ops-puesto":
        return ("Guardar mi puesto", card["text"], "",
                [("Guardar", f"tars:puesto-save:{cid}"), ("Descartar", f"tars:puesto-no:{cid}")])
    if kind == "ops-incidencia":
        inc = card["inc"]
        buttons = [("Apuntar", f"tars:inc-si:{cid}")]
        if inc.get("regla"):
            buttons.append(("Apuntar y hacerlo regla", f"tars:inc-regla:{cid}"))
        return ("Apuntar una incidencia", f"Qué hice: {inc['que_paso']}\nQué debía: {inc['que_debia']}" +
                (f"\nRegla: {inc['regla']}" if inc.get("regla") else ""), "",
                buttons + [("No", f"tars:inc-no:{cid}")])
    return None


def timeline(store, now=None, running=None):
    """El día en orden: [(hora, estado, nombre, detalle)]. Lo hecho hoy y lo que falta por hacer hoy."""
    now = now or datetime.now()
    rows = []
    for h in store.history(200):
        t = rutinas._iso(h.get("hora"), None) if h.get("hora") else None
        if t and t.date() == now.date():
            rows.append((t, h.get("estado", "hecha"), h.get("rutina", "?"), h.get("resumen", "")))
    for r in store.items():
        if running and r["id"] == running:
            rows.append((now, "marcha", r["nombre"], rutinas.task_text(r["encargo"])))
        nxt = rutinas.next_due(r, now) if r["activa"] else None
        if nxt and nxt.date() == now.date():
            rows.append((nxt, "próxima", r["nombre"], rutinas.task_text(r["encargo"])))
    return sorted(rows, key=lambda x: x[0])


def headline(pending, rows, now=None):
    now = now or datetime.now()
    if pending:
        return "Una cosa espera tu firma" if pending == 1 else f"{pending} cosas esperan tu firma"
    failed = sum(1 for r in rows if r[1] in ("falló", "tarde"))
    if failed:
        return "Hoy una rutina no salió" if failed == 1 else f"Hoy {failed} rutinas no salieron"
    nxt = next((r for r in rows if r[1] == "próxima" and r[0] >= now), None)
    if nxt:
        return f"Todo al día. Lo siguiente, a las {nxt[0]:%H:%M}"
    return "Todo al día"


# ---------------------------------------------------------------- piezas de la interfaz
def _clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            _clear(item.layout())


def _when(iso):
    """«2026-12-23T16:55:02» → «23/12 16:55»."""
    try:
        return f"{datetime.fromisoformat(str(iso)):%d/%m %H:%M}"
    except ValueError:
        return "?"


def _label(text, name="", wrap=True, select=False):
    lb = QLabel(text)
    lb.setTextFormat(Qt.TextFormat.PlainText)          # nada de lo que se enseña aquí se interpreta como HTML
    lb.setWordWrap(wrap)
    if name:
        lb.setObjectName(name)
    if select:
        lb.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lb


def _button(text, fn, name="", tip=""):
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setAutoDefault(False)
    if name:
        b.setObjectName(name)
    if tip:
        b.setToolTip(tip)
    b.clicked.connect(lambda _=False: fn())
    return b


def _danger(text, fn):
    """Botón de borrar: el primer clic pregunta, el segundo borra; si no, vuelve solo a su sitio."""
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setAutoDefault(False)
    b.setObjectName("quiet")
    timer = QTimer(b)
    timer.setSingleShot(True)
    timer.timeout.connect(lambda: b.setText(text))

    def click():
        if timer.isActive():
            timer.stop()
            b.setText(text)
            fn()
        else:
            b.setText("¿Seguro? Pulsa otra vez")
            timer.start(3500)
    b.clicked.connect(lambda _=False: click())
    return b


class _Panel(QFrame):
    """Superficie un punto más clara que el fondo."""

    def __init__(self, name="panel"):
        super().__init__()
        self.setObjectName(name)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(16, 13, 16, 13)
        self.box.setSpacing(6)


class OperationsCenter(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setObjectName("tarsOps")
        self.setWindowTitle("TARS · Centro de operaciones")
        self.setModal(False)
        self.resize(1040, 700)
        self.setMinimumSize(760, 500)
        self._sigs = {}
        self._editing = None                         # id de la rutina abierta en el formulario
        self._recipe = None                          # nombre de la receta abierta
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(184)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(12, 22, 12, 16)
        rl.setSpacing(2)
        rl.addWidget(_label("Operaciones", "brand"))
        rl.addSpacing(14)
        self.stack = QStackedWidget()
        self.tabs = {}
        for i, (key, name) in enumerate(PAGES):
            b = _button(name, lambda k=key: self.go(k), "tab", f"Ctrl+{i + 1}")
            b.setCheckable(True)
            self.tabs[key] = b
            rl.addWidget(b)
            self.stack.addWidget(getattr(self, "_page_" + key)())
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda k=key: self.go(k))
        rl.addStretch(1)
        rl.addWidget(_label("F8 abre este panel. Esc lo cierra.", "faint"))
        root.addWidget(rail)
        root.addWidget(self.stack, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.go("hoy")

    # ---------- ventana ----------
    def showEvent(self, e):
        self._style()
        self._sigs.clear()
        self.refresh()
        self.timer.start(4000)
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Escape, Qt.Key.Key_F8):
            self.close()
        else:
            super().keyPressEvent(e)

    def go(self, key):
        keys = [k for k, _ in PAGES]
        if key not in keys:
            return
        self.stack.setCurrentIndex(keys.index(key))
        for k, b in self.tabs.items():
            b.setChecked(k == key)
        self.refresh()

    def _style(self):
        acc, text = theme["primary"], theme["text"]
        k = UI_SCALE[0]

        def pt(n):
            return f"{n * k:.1f}pt"
        self.setStyleSheet(f"""
        #tarsOps {{ background: #08090C; }}
        #tarsOps QLabel {{ color: {text}; font-size: {pt(10)}; background: transparent; }}
        #tarsOps #rail {{ background: #0C0E12; border: none; border-right: 1px solid rgba(255,255,255,14); }}
        #tarsOps #brand {{ font-size: {pt(12)}; font-weight: 600; padding-left: 10px; }}
        #tarsOps #h1 {{ font-size: {pt(20)}; font-weight: 600; }}
        #tarsOps #h2 {{ font-size: {pt(12)}; font-weight: 600; }}
        #tarsOps #dim {{ color: rgba(222,226,234,175); }}
        #tarsOps #faint {{ color: rgba(222,226,234,135); font-size: {pt(9)}; }}
        #tarsOps #time {{ color: rgba(222,226,234,175); font-family: Consolas; }}
        #tarsOps #warn {{ color: {AMBER}; }}
        #tarsOps #panel {{ background: #12151B; border: 1px solid rgba(255,255,255,12); border-radius: 10px; }}
        #tarsOps #ask {{ background: #171A21; border: 1px solid {acc}; border-radius: 10px; }}
        #tarsOps QScrollArea, #tarsOps QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
        #tarsOps QPushButton {{ background: #1C2028; color: {text}; border: 1px solid rgba(255,255,255,28);
            border-radius: 7px; padding: 7px 13px; font-size: {pt(10)}; font-weight: 500; }}
        #tarsOps QPushButton:hover {{ background: #252A34; }}
        #tarsOps QPushButton:focus {{ border: 1px solid {acc}; }}
        #tarsOps QPushButton:disabled {{ color: rgba(222,226,234,90); background: #12151B; }}
        #tarsOps QPushButton#main {{ background: {acc}; color: #08090C; border: 1px solid {acc}; font-weight: 600; }}
        #tarsOps QPushButton#main:disabled {{ background: #1C2028; color: rgba(222,226,234,90);
            border: 1px solid rgba(255,255,255,20); }}
        #tarsOps QPushButton#quiet {{ background: transparent; border: 1px solid transparent;
            color: rgba(222,226,234,175); }}
        #tarsOps QPushButton#quiet:hover {{ color: {text}; background: #1C2028; }}
        #tarsOps QPushButton#quiet:focus {{ border: 1px solid {acc}; }}
        #tarsOps QPushButton#tab {{ text-align: left; background: transparent; border: 1px solid transparent;
            color: rgba(222,226,234,175); padding: 8px 10px; }}
        #tarsOps QPushButton#tab:hover {{ background: #14171D; }}
        #tarsOps QPushButton#tab:checked {{ background: #1C2028; color: {text}; font-weight: 600; }}
        #tarsOps QPushButton#tab:focus {{ border: 1px solid {acc}; }}
        #tarsOps QLineEdit, #tarsOps QPlainTextEdit {{ background: #0C0E12; color: {text}; font-size: {pt(10)};
            border: 1px solid rgba(255,255,255,28); border-radius: 7px; padding: 8px; }}
        #tarsOps QLineEdit:focus, #tarsOps QPlainTextEdit:focus {{ border: 1px solid {acc}; }}
        #tarsOps QListWidget {{ background: transparent; border: none; font-size: {pt(10)}; color: {text};
            outline: none; }}
        #tarsOps QListWidget::item {{ padding: 9px 10px; border-radius: 7px; }}
        #tarsOps QListWidget::item:hover {{ background: #14171D; }}
        #tarsOps QListWidget::item:selected {{ background: #1C2028; color: {text}; }}
        #tarsOps QCheckBox::indicator {{ width: 15px; height: 15px; border-radius: 4px; background: #0C0E12;
            border: 1px solid rgba(255,255,255,70); }}
        #tarsOps QCheckBox::indicator:checked {{ background: {acc}; border: 1px solid {acc}; }}
        #tarsOps QCheckBox:focus {{ color: {acc}; }}
        #tarsOps QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; border: none; }}
        #tarsOps QScrollBar::handle:vertical {{ background: rgba(255,255,255,40); border-radius: 3px;
            min-height: 36px; }}
        #tarsOps QScrollBar::handle:vertical:hover {{ background: rgba(255,255,255,80); }}
        #tarsOps QScrollBar::add-line:vertical, #tarsOps QScrollBar::sub-line:vertical {{ height: 0; }}
        #tarsOps QScrollBar::add-page:vertical, #tarsOps QScrollBar::sub-page:vertical {{ background: none; }}
        #tarsOps QCheckBox {{ color: {text}; font-size: {pt(10)}; spacing: 8px; }}
        """)

    def _scroll(self):
        """Página con desplazamiento: devuelve (widget, layout)."""
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(32, 28, 32, 28)
        lay.setSpacing(10)
        area.setWidget(body)
        return area, lay

    def _head(self, lay, title, sub):
        lay.addWidget(_label(title, "h1"))
        s = _label(sub, "dim")
        lay.addWidget(s)
        lay.addSpacing(10)

    def _say(self, label, text, ok=True):
        label.setText(text)
        label.setStyleSheet("" if ok else f"color: {AMBER};")

    def _changed(self, key, value):
        """True si lo que se pinta cambió: sin esto cada refresco robaría el foco y el desplazamiento."""
        if self._sigs.get(key) == value:
            return False
        self._sigs[key] = value
        return True

    def refresh(self):
        page = PAGES[self.stack.currentIndex()][0]
        n = len(self._pending())
        self.tabs["hoy"].setText(f"Hoy   ·   {n} por firmar" if n else "Hoy")
        getattr(self, "_fill_" + page)()

    # ---------- hoy ----------
    def _page_hoy(self):
        area, lay = self._scroll()
        self.h_title = _label("", "h1")
        self.h_sub = _label("", "dim")
        lay.addWidget(self.h_title)
        lay.addWidget(self.h_sub)
        lay.addSpacing(8)
        self.h_pending = QVBoxLayout()
        self.h_pending.setSpacing(10)
        lay.addLayout(self.h_pending)
        lay.addSpacing(8)
        lay.addWidget(_label("El día", "h2"))
        self.h_day = QVBoxLayout()
        self.h_day.setSpacing(2)
        lay.addLayout(self.h_day)
        lay.addSpacing(16)
        lay.addWidget(_label("Las ocho piezas", "h2"))
        self.h_pieces = QGridLayout()
        self.h_pieces.setHorizontalSpacing(24)
        self.h_pieces.setVerticalSpacing(4)
        lay.addLayout(self.h_pieces)
        lay.addStretch(1)
        return area

    def _pending(self):
        out = []
        for cid, card in list(self.win.cards.items()):
            info = card_info(cid, card, self.win.routines.get)
            if info:
                out.append((cid, info))
        return out

    def _answer(self, link):
        from PyQt6.QtCore import QUrl
        self.win.on_card_link(QUrl(link))
        self.refresh()

    def _pieces(self):
        win = self.win
        perms = acciones.permissions_of(tars_config)
        qs = win.learning.questions()
        marks = [q["notas"][-1]["nota"] for q in qs if q["notas"]]
        tg = "vinculado por Telegram" if win._tg_linked() else "sin vincular"
        rules_n = len(puesto.rules())
        rows = win.routines.items()
        return (
            ("Puesto", f"{rules_n} reglas" if puesto.load() else "sin escribir todavía", "puesto"),
            ("Memoria", f"{len(memory_store.items())} recuerdos" if section("memory").get("enabled", True) else
             "desactivada", "@MEMORIA"),
            ("Recetas", f"{len(recetas.all_recipes())} guardadas", "recetas"),
            ("Herramientas", "desactivadas" if not tars_config.get("actions_enabled", True) else
             f"{sum(v == 'permitir' for v in perms.values())} las hace solo, "
             f"{sum(v == 'preguntar' for v in perms.values())} las pregunta", "permisos"),
            ("Equipo", "trabajó " + win._team_last["hora"] if win._team_last else "listo, sin usar en esta sesión",
             "equipo"),
            ("Rutinas", f"{sum(r['activa'] for r in rows)} activas" if rows else "ninguna todavía", "rutinas"),
            ("Móvil", tg, "@ASISTENTE"),
            ("Aprender", f"{marks.count(aprendizaje.PASS)} de {len(qs)} aprobadas" if qs else "examen sin preguntas",
             "aprender"),
        )

    def _open_piece(self, target):
        if target.startswith("@"):
            self.win.open_settings(target[1:])
        else:
            self.go(target)

    def _fill_hoy(self):
        now = datetime.now()
        running = self.win._routine_now["id"] if self.win._routine_now else None
        rows = timeline(self.win.routines, now, running)
        pending = self._pending()
        self.h_title.setText(headline(len(pending), rows, now))
        self.h_sub.setText(f"{rutinas.DAY_NAMES[now.weekday()].capitalize()} {now:%d/%m, %H:%M}. " +
                           ("Windows abre TARS a la hora de tus rutinas." if self.win.wake_enabled() else
                            "Las rutinas se lanzan mientras TARS está abierto."))
        if self._changed("pend", [(c, i[0], i[1]) for c, i in pending]):
            _clear(self.h_pending)
            for _, (title, body, warn, buttons) in pending:
                p = _Panel("ask")
                p.box.addWidget(_label(title, "h2"))
                if body:
                    p.box.addWidget(_label(body, "dim", select=True))
                if warn:
                    p.box.addWidget(_label("Te lo pregunto porque " + warn + ".", "warn"))
                line = QHBoxLayout()
                for i, (text, link) in enumerate(buttons):
                    line.addWidget(_button(text, lambda u=link: self._answer(u), "main" if i == 0 and not warn else ""))    # con riesgo, ningún botón empuja
                line.addStretch(1)
                p.box.addSpacing(4)
                p.box.addLayout(line)
                self.h_pending.addWidget(p)
        if self._changed("day", [(f"{r[0]:%H:%M}", *r[1:]) for r in rows]):
            _clear(self.h_day)
            for t, state, name, detail in rows:
                self.h_day.addWidget(self._day_row(t, state, name, detail))
            if not rows:
                self.h_day.addWidget(_label("Hoy no hay rutinas. Prueba en el chat: «cada día a las 8:30 dame el resumen "
                                            "de la mañana».", "dim"))
        pieces = self._pieces()
        if self._changed("pieces", pieces):
            _clear(self.h_pieces)
            for i, (name, state, target) in enumerate(pieces):
                b = _button(name, lambda x=target: self._open_piece(x), "quiet", f"Abrir {name.lower()}")
                b.setFixedWidth(120)
                b.setStyleSheet("text-align: left;")
                cell = QHBoxLayout()
                cell.addWidget(b)
                cell.addWidget(_label(state, "dim"), 1)
                self.h_pieces.addLayout(cell, i // 2, i % 2)

    def _day_row(self, t, state, name, detail):
        color, word = STATE.get(state, (None, state))
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 7, 0, 7)
        g.setHorizontalSpacing(14)
        g.addWidget(_label(f"{t:%H:%M}", "time", wrap=False), 0, 0, Qt.AlignmentFlag.AlignTop)
        g.addWidget(_label(name), 0, 1)
        st = _label(word, "dim", wrap=False)
        if color:
            st.setStyleSheet(f"color: {color};")
        g.addWidget(st, 0, 2, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        if detail:
            short = " ".join(detail.split())
            d = _label(short[:220] + ("…" if len(short) > 220 else ""), "faint")
            d.setToolTip(detail[:1500])
            g.addWidget(d, 1, 1, 1, 2)
        g.setColumnStretch(1, 1)
        return w

    # ---------- puesto ----------
    def _page_puesto(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(32, 28, 32, 24)
        lay.setSpacing(10)
        self._head(lay, "Su puesto", "Quién eres, qué hace por ti y qué no debe hacer nunca. Lo lee antes de cada mensaje, "
                                     "así que viaja a tu servidor de modelos: aquí no van contraseñas.")
        self.p_edit = QPlainTextEdit()
        self.p_edit.setAccessibleName("Texto del puesto")
        self.p_edit.setPlaceholderText("# Puesto de TARS\n\n## Quién soy\n…\n\n## Reglas\n- Nunca, sin preguntar antes: …")
        self.p_edit.textChanged.connect(self._puesto_count)
        lay.addWidget(self.p_edit, 1)
        line = QHBoxLayout()
        self.p_save = _button("Guardar", self._puesto_save, "main")
        line.addWidget(self.p_save)
        line.addWidget(_button("Que me entreviste", self._puesto_interview, tip="Ocho preguntas en el chat"))
        self.p_note = _label("", "dim")
        line.addWidget(self.p_note, 1)
        lay.addLayout(line)
        self._p_base = None
        return w

    def _fill_puesto(self):
        text = puesto.load()
        if self._p_base is None or (self.p_edit.toPlainText().strip() == self._p_base and text != self._p_base):
            self._p_base = text                       # sin cambios tuyos a medias: se muestra lo guardado
            self.p_edit.setPlainText(text)
            self._puesto_count()

    def _puesto_count(self):
        n = len(self.p_edit.toPlainText())
        dirty = self.p_edit.toPlainText().strip() != (self._p_base or "")
        self.p_save.setEnabled(dirty and n <= puesto.MAX_CHARS)
        if n > puesto.MAX_CHARS:
            self._say(self.p_note, f"Sobran {n - puesto.MAX_CHARS} caracteres.", False)
        elif n > puesto.WARN_CHARS:
            self._say(self.p_note, f"{n} de {puesto.MAX_CHARS} caracteres. Lo largo se sigue peor: pasa los procesos "
                                   "a recetas.", False)
        else:
            self._say(self.p_note, f"{n} de {puesto.MAX_CHARS} caracteres" + (", sin guardar" if dirty else ""))

    def _puesto_save(self):
        try:
            self._p_base = puesto.save(self.p_edit.toPlainText())
        except ValueError as exc:
            self._say(self.p_note, f"No lo guardé: {exc}.", False)
            return
        self._puesto_count()
        self._say(self.p_note, "Guardado. La versión anterior queda en puesto.anterior.md.")

    def _puesto_interview(self):
        self.win.start_interview()
        self.close()
        self.win.activateWindow()

    # ---------- recetas ----------
    def _page_recetas(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(32, 28, 32, 24)
        lay.setSpacing(10)
        self._head(lay, "Recetas", "Lo que le explicas una vez para no repetirlo. TARS elige la receta por su descripción; "
                                   "tú puedes lanzarla con /nombre.")
        body = QHBoxLayout()
        body.setSpacing(20)
        left = QVBoxLayout()
        self.r_list = QListWidget()
        self.r_list.setAccessibleName("Lista de recetas")
        self.r_list.setFixedWidth(230)
        self.r_list.currentItemChanged.connect(lambda cur, _old: self._recipe_open(cur.data(256)) if cur else None)
        left.addWidget(self.r_list, 1)
        left.addWidget(_button("Receta nueva", lambda: self._recipe_open(None)))
        body.addLayout(left)
        form = QVBoxLayout()
        form.setSpacing(6)
        self.r_name, self.r_desc, self.r_steps = QLineEdit(), QLineEdit(), QPlainTextEdit()
        self.r_name.setPlaceholderText("cierre-del-dia")
        self.r_desc.setPlaceholderText("Repasa lo hecho hoy. Úsala cuando pida cerrar el día.")
        self.r_steps.setPlaceholderText("1. …\n2. …\n3. Enséñame el resultado antes de guardar nada.")
        for title, field in (("Nombre", self.r_name), ("Qué hace y cuándo usarla", self.r_desc), ("Pasos", self.r_steps)):
            form.addWidget(_label(title, "dim"))
            field.setAccessibleName(title)
            form.addWidget(field, 1 if field is self.r_steps else 0)
        self.r_manual = QCheckBox("Solo cuando yo la lance")
        self.r_manual.setToolTip("TARS no podrá abrirla por su cuenta")
        form.addWidget(self.r_manual)
        line = QHBoxLayout()
        line.addWidget(_button("Guardar", self._recipe_save, "main"))
        self.r_use = _button("Usar ahora", self._recipe_use)
        line.addWidget(self.r_use)
        self.r_del = _danger("Borrar", self._recipe_delete)
        line.addWidget(self.r_del)
        self.r_note = _label("", "dim")
        line.addWidget(self.r_note, 1)
        form.addLayout(line)
        body.addLayout(form, 1)
        lay.addLayout(body, 1)
        self._recipe_open(None)
        return w

    def _fill_recetas(self):
        rows = recetas.all_recipes()
        if not self._changed("recetas", [(r["nombre"], r["descripcion"]) for r in rows]):
            return
        self.r_list.blockSignals(True)
        self.r_list.clear()
        for r in rows:
            it = QListWidgetItem("/" + r["nombre"])
            it.setData(256, r["nombre"])
            it.setToolTip(r["descripcion"])
            self.r_list.addItem(it)
            if r["nombre"] == self._recipe:
                self.r_list.setCurrentItem(it)
        self.r_list.blockSignals(False)
        empty = not (self.r_name.text() or self.r_desc.text() or self.r_steps.toPlainText())
        if self._recipe is None and rows and empty:
            self.r_list.setCurrentRow(0)

    def _recipe_open(self, name):
        r = recetas.get(name) if name else None
        self._recipe = r["nombre"] if r else None
        self.r_name.setText(r["nombre"] if r else "")
        self.r_desc.setText(r["descripcion"] if r else "")
        self.r_desc.setCursorPosition(0)
        self.r_steps.setPlainText(r["pasos"] if r else "")
        self.r_manual.setChecked(bool(r and r["solo_manual"]))
        self.r_use.setEnabled(r is not None)
        self.r_del.setEnabled(r is not None)
        self.r_note.setText("")
        if r is None:
            self.r_list.blockSignals(True)
            self.r_list.setCurrentRow(-1)
            self.r_list.blockSignals(False)
            if self.isVisible():
                self.r_name.setFocus()

    def _recipe_save(self):
        name, old = self.r_name.text(), self._recipe
        if recetas.slug(name) != old and recetas.get(name):
            self._say(self.r_note, "Ya hay otra receta con ese nombre.", False)
            return
        try:
            key = recetas.save(name, self.r_desc.text(), self.r_steps.toPlainText(), self.r_manual.isChecked())
        except ValueError as exc:
            self._say(self.r_note, f"No la guardé: {exc}.", False)
            return
        if old and old != key:                        # cambiar el nombre no deja la copia vieja
            recetas.delete(old)
        self._recipe = key
        self._fill_recetas()
        self._recipe_open(key)
        self._say(self.r_note, f"Guardada. Lánzala con /{key}.")

    def _recipe_use(self):
        if self._recipe:
            self.win.send_command("/" + self._recipe)
            self.close()

    def _recipe_delete(self):
        if self._recipe and recetas.delete(self._recipe):
            self._recipe_open(None)
            self._fill_recetas()

    # ---------- rutinas ----------
    def _page_rutinas(self):
        area, lay = self._scroll()
        self._head(lay, "Rutinas", "La receta dice cómo; la rutina dice cuándo. Si a su hora el PC estaba apagado, queda "
                                   "anotada como «se me pasó» y no se hace a destiempo.")
        self.t_wake = QCheckBox("Abrir TARS a la hora de cada rutina, aunque esté cerrado")
        self.t_wake.setChecked(self.win.wake_enabled())
        self.t_wake.toggled.connect(self._wake_toggled)
        lay.addWidget(self.t_wake)
        self.t_wake_note = _label("", "faint")
        lay.addWidget(self.t_wake_note)
        self._wake_say()
        self.t_form = _Panel()
        self.t_when, self.t_task, self.t_name = QLineEdit(), QPlainTextEdit(), QLineEdit()
        self.t_when.setPlaceholderText("cada lunes a las 7:30 · de lunes a viernes a las 9 · cada 2 horas")
        self.t_task.setPlaceholderText("Qué debe hacer. También vale /una-receta.")
        self.t_task.setFixedHeight(84)
        self.t_name.setPlaceholderText("Opcional")
        self.t_hint = _label("", "faint")
        for title, field in (("Cuándo", self.t_when), ("Encargo", self.t_task), ("Nombre", self.t_name)):
            self.t_form.box.addWidget(_label(title, "dim"))
            field.setAccessibleName(title)
            self.t_form.box.addWidget(field)
            if field is self.t_when:
                self.t_form.box.addWidget(self.t_hint)
        self.t_when.textChanged.connect(lambda _t: self._routine_hint())
        self.t_tg = QCheckBox("Enviarme el resultado por Telegram")
        self.t_form.box.addWidget(self.t_tg)
        line = QHBoxLayout()
        self.t_save = _button("Crear rutina", self._routine_save, "main")
        line.addWidget(self.t_save)
        line.addWidget(_button("Cancelar", lambda: self._routine_form(False), "quiet"))
        self.t_note = _label("", "dim")
        line.addWidget(self.t_note, 1)
        self.t_form.box.addLayout(line)
        self.t_form.hide()
        self.t_new = _button("Rutina nueva", lambda: self._routine_form(True), "main")
        top = QHBoxLayout()
        top.addWidget(self.t_new)
        top.addStretch(1)
        lay.addLayout(top)
        lay.addWidget(self.t_form)
        self.t_msg = _label("", "dim")
        self.t_msg.hide()
        lay.addWidget(self.t_msg)
        self.t_rows = QVBoxLayout()
        self.t_rows.setSpacing(10)
        lay.addLayout(self.t_rows)
        lay.addStretch(1)
        return area

    def _wake_say(self):
        self._say(self.t_wake_note, "Lo abre Windows, minimizado y sin saludo. Hace falta que el PC esté encendido y con "
                                    "tu sesión iniciada. Las de «cada 2 horas» siguen necesitando TARS abierto.")

    def _wake_toggled(self, on):
        if on == self.win.wake_enabled():
            return
        problem = self.win.set_wake(on)
        if problem:
            self.t_wake.setChecked(not on)
            self._say(self.t_wake_note, problem, False)
        else:
            self._wake_say()

    def _routine_form(self, show, r=None):
        self._editing = r["id"] if r else None
        self.t_form.setVisible(show)
        self.t_new.setVisible(not show)
        self.t_when.setText(rutinas.when_text(r["cuando"]) if r else "")
        exam = bool(r) and r["encargo"] == rutinas.EXAM
        self.t_task.setPlainText(rutinas.task_text(r["encargo"]) if r else "")
        self.t_task.setReadOnly(exam)
        self.t_name.setText(r["nombre"] if r else "")
        linked = self.win._tg_linked()
        self.t_tg.setChecked(bool(r["telegram"]) if r else linked)
        self.t_tg.setEnabled(linked or bool(r and r["telegram"]))
        self.t_tg.setToolTip("" if linked else "Vincula antes Telegram en ⚙ AJUSTES")
        self.t_save.setText("Guardar cambios" if r else "Crear rutina")
        self.t_note.setText("")
        self._routine_hint()
        if show and self.isVisible():
            self.t_when.setFocus()

    def _routine_hint(self):
        text = self.t_when.text().strip()
        when, rest = rutinas.parse_when(text)
        if when and not rest:
            nxt = rutinas.next_due({"cuando": when, "creada": datetime.now().isoformat(), "vista": None})
            self._say(self.t_hint, f"Entendido: {rutinas.when_text(when)}. La próxima, "
                                   f"{rutinas.DAY_NAMES[nxt.weekday()]} {nxt:%d/%m a las %H:%M}.")
        else:
            self._say(self.t_hint, "Escríbelo como lo dirías: «cada martes y jueves a las 18:00»." if not text else
                      "Aún no entiendo ese horario.", not text)
        self.t_save.setEnabled(bool(when) and not rest)

    def _routine_save(self):
        when, _ = rutinas.parse_when(self.t_when.text())
        task, name = self.t_task.toPlainText().strip(), self.t_name.text().strip()
        store = self.win.routines
        try:
            if self._editing:
                old = store.get(self._editing)
                if old is None:
                    raise ValueError("esa rutina ya no existe")
                if old["encargo"] == rutinas.EXAM:
                    task = rutinas.EXAM
                store.edit(self._editing, name, when, task, self.t_tg.isChecked())
            else:
                store.add(name, when, task, self.t_tg.isChecked())
        except ValueError as exc:
            self._say(self.t_note, f"No la guardé: {exc}.", False)
            return
        self._routine_form(False)
        self._fill_rutinas()

    def _routine_do(self, fn):
        def go():
            out = fn()
            self._fill_rutinas()
            if isinstance(out, str):
                self.t_msg.setText(out)
            self.t_msg.setVisible(isinstance(out, str))
        return go

    def _fill_rutinas(self):
        rows = self.win.routines.items()
        running = self.win._routine_now["id"] if self.win._routine_now else None
        if not self._changed("rutinas", (rows, running, datetime.now().strftime("%H"))):
            return
        _clear(self.t_rows)
        if not rows:
            self.t_rows.addWidget(_label("Todavía no hay ninguna. También puedes pedirla en el chat: «cada viernes a las "
                                         "18:00 repasa mi carpeta de descargas».", "dim"))
        for r in rows:
            p = _Panel()
            top = QHBoxLayout()
            top.addWidget(_label(r["nombre"], "h2"), 1)
            state, color = ("en marcha", None) if r["id"] == running else ("activa", GREEN) if r["activa"] else \
                ("en pausa", AMBER)
            st = _label(state, "dim", wrap=False)
            if color:
                st.setStyleSheet(f"color: {color};")
            top.addWidget(st)
            p.box.addLayout(top)
            nxt = rutinas.next_due(r) if r["activa"] else None
            when = rutinas.when_text(r["cuando"])
            p.box.addWidget(_label(when[:1].upper() + when[1:] +
                                   (f". La próxima, {rutinas.DAY_NAMES[nxt.weekday()]} {nxt:%d/%m a las %H:%M}." if nxt
                                    else "."), "dim"))
            p.box.addWidget(_label(rutinas.task_text(r["encargo"])[:400]))
            if r["resumen"]:
                short = " ".join(r["resumen"].split())
                last = _label(f"Última vez ({_when(r['ultima'])}): " + short[:260] +
                              ("…" if len(short) > 260 else ""), "faint", select=True)
                last.setToolTip(r["resumen"][:1500])
                p.box.addWidget(last)
            if r["permisos"]:
                p.box.addWidget(_label("Solo esta rutina puede además " +
                                       ", ".join(acciones.LABELS.get(k, k) for k in r["permisos"]) + ".", "faint"))
            line = QHBoxLayout()
            line.addWidget(_button("Lanzar ahora", self._routine_do(lambda x=r: self.win.start_routine(x))))
            line.addWidget(_button("Pausar" if r["activa"] else "Activar", self._routine_do(
                lambda x=r: self.win.set_routine_active(x["id"], not x["activa"]))))
            line.addWidget(_button("Editar", lambda x=r: self._routine_form(True, x), "quiet"))
            if r["permisos"]:
                line.addWidget(_button("Quitar permisos", self._routine_do(
                    lambda x=r: self.win.routines.update(x["id"], permisos=[])), "quiet"))
            line.addWidget(_danger("Borrar", self._routine_do(lambda x=r: self.win.routines.delete(x["id"]))))
            line.addStretch(1)
            p.box.addSpacing(4)
            p.box.addLayout(line)
            self.t_rows.addWidget(p)

    # ---------- permisos ----------
    def _page_permisos(self):
        area, lay = self._scroll()
        self._head(lay, "Permisos", "Cuánta mano le das, acción por acción. Borrar, instalar, cambiar sus reglas o actuar "
                                    "tras leer contenido ajeno se pregunta siempre, elijas lo que elijas.")
        self.a_on = QCheckBox("TARS puede hacer cosas en este PC")
        self.a_on.toggled.connect(self._actions_toggle)
        lay.addWidget(self.a_on)
        lay.addSpacing(6)
        self.a_rows = {}
        for kind in acciones.TYPES:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 3, 0, 3)
            h.setSpacing(4)
            name = acciones.LABELS[kind]
            h.addWidget(_label(name[:1].upper() + name[1:]), 1)
            btns = {}
            for mode, word, color in MODE_INFO:
                b = _button(word, lambda k=kind, m=mode: self._set_mode(k, m))
                b.setCheckable(True)
                b.setMinimumWidth(92)
                b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                b.setAccessibleName(f"{name}: {word}")
                b.setStyleSheet(f"QPushButton:checked {{ color: {color}; border: 1px solid {color}; font-weight: 600; }}"
                                "QPushButton:!checked { background: transparent; color: rgba(222,226,234,150); "
                                "border: 1px solid rgba(255,255,255,16); }")
                h.addWidget(b)
                btns[mode] = b
            self.a_rows[kind] = (row, btns)
            lay.addWidget(row)
        lay.addStretch(1)
        return area

    def _actions_toggle(self, on):
        if bool(tars_config.get("actions_enabled", True)) != on:
            tars_config["actions_enabled"] = on
            self.win.config_save_timer.start()
            self.win._refresh_settings()
        self._fill_permisos()

    def _set_mode(self, kind, mode):
        self.win.set_permission(kind, mode)
        self._fill_permisos()

    def _fill_permisos(self):
        on = bool(tars_config.get("actions_enabled", True))
        self.a_on.blockSignals(True)
        self.a_on.setChecked(on)
        self.a_on.blockSignals(False)
        perms = acciones.permissions_of(tars_config)
        for kind, (row, btns) in self.a_rows.items():
            row.setEnabled(on)
            for mode, b in btns.items():
                b.setChecked(perms[kind] == mode)

    # ---------- equipo ----------
    def _page_equipo(self):
        area, lay = self._scroll()
        self._head(lay, "Equipo", "Para trabajos que se parten en trozos independientes, TARS lanza de dos a cuatro "
                                  "ayudantes a la vez. Solo pueden leer: ninguno cambia nada en tu PC. Cada uno gasta "
                                  "modelo por su cuenta.")
        lay.addWidget(_label("Pídelo en el chat, por ejemplo: «con un equipo, compara estas tres páginas y dime cuál "
                             "conviene».", "dim"))
        lay.addSpacing(8)
        self.e_rows = QVBoxLayout()
        self.e_rows.setSpacing(10)
        lay.addLayout(self.e_rows)
        lay.addStretch(1)
        return area

    def _fill_equipo(self):
        last = self.win._team_last
        if not self._changed("equipo", last and (last["hora"], len(last["resultados"]))):
            return
        _clear(self.e_rows)
        if not last:
            self.e_rows.addWidget(_label("En esta sesión aún no ha trabajado.", "faint"))
            return
        self.e_rows.addWidget(_label(f"Último trabajo: {last['hora']}, {last['segundos']} s", "h2"))
        for r in last["resultados"]:
            p = _Panel()
            top = QHBoxLayout()
            top.addWidget(_label(r["encargo"][:300]), 1)
            st = _label("terminó" if r["ok"] else "falló", "dim", wrap=False)
            st.setStyleSheet(f"color: {GREEN if r['ok'] else RED};")
            top.addWidget(st, 0, Qt.AlignmentFlag.AlignTop)
            p.box.addLayout(top)
            p.box.addWidget(_label(r["texto"], "dim", select=True))
            if r["pasos"]:
                p.box.addWidget(_label("\n".join(r["pasos"]), "faint"))
            self.e_rows.addWidget(p)

    # ---------- aprender ----------
    def _page_aprender(self):
        area, lay = self._scroll()
        self._head(lay, "Aprender de sus errores", "Cuando le corriges, propone apuntarlo. Cada incidencia se vuelve una "
                                                   "pregunta de examen, y otra consulta aparte la corrige citando su "
                                                   "respuesta.")
        line = QHBoxLayout()
        self.x_run = _button("Pasar el examen", self._exam_run, "main")
        line.addWidget(self.x_run)
        self.x_week = _button("Pasarlo cada domingo", self._exam_weekly, tip="Solo te avisa si empeora")
        line.addWidget(self.x_week)
        self.x_note = _label("", "dim")
        line.addWidget(self.x_note, 1)
        lay.addLayout(line)
        lay.addSpacing(10)
        lay.addWidget(_label("Examen", "h2"))
        self.x_rows = QVBoxLayout()
        self.x_rows.setSpacing(8)
        lay.addLayout(self.x_rows)
        lay.addSpacing(10)
        lay.addWidget(_label("Cuaderno de incidencias", "h2"))
        self.i_rows = QVBoxLayout()
        self.i_rows.setSpacing(2)
        lay.addLayout(self.i_rows)
        lay.addStretch(1)
        return area

    def _exam_run(self):
        self.x_note.setText(self.win.start_exam())
        self._fill_aprender()

    def _exam_weekly(self):
        try:
            self.win.routines.add("Examen semanal", {"tipo": "dias", "hora": "18:00", "dias": [6]}, rutinas.EXAM,
                                  self.win._tg_linked())
            self.x_note.setText("Creado: cada domingo a las 18:00. Solo te avisaré si empeoro.")
        except ValueError as exc:
            self._say(self.x_note, f"No lo creé: {exc}.", False)
        self._fill_aprender()

    def _learning_delete(self, xid):
        self.win.learning.delete(xid)
        self._fill_aprender()

    def _fill_aprender(self):
        store = self.win.learning
        qs, inc = store.questions(), store.incidents()[:40]
        weekly = any(r["encargo"] == rutinas.EXAM for r in self.win.routines.items())
        self.x_week.setVisible(not weekly)
        self.x_run.setEnabled(bool(qs) and not self.win._exam_running and cerebro.connection_configured())
        self.x_run.setText("Examinándose…" if self.win._exam_running else "Pasar el examen")
        if self._changed("examen", [(q["id"], len(q["notas"]), q["notas"][-1:]) for q in qs]):
            _clear(self.x_rows)
            for q in qs:
                p = _Panel()
                top = QHBoxLayout()
                top.addWidget(_label(q["situacion"]), 1)
                note = q["notas"][-1] if q["notas"] else None
                st = _label(note["nota"] if note else "sin examinar", "dim", wrap=False)
                if note:
                    st.setStyleSheet("color: %s;" % {aprendizaje.PASS: GREEN, aprendizaje.FAIL: RED}.get(
                        note["nota"], AMBER))
                top.addWidget(st, 0, Qt.AlignmentFlag.AlignTop)
                p.box.addLayout(top)
                p.box.addWidget(_label("Debe: " + q["debe"], "dim"))
                if note and note.get("cita"):
                    p.box.addWidget(_label(f"Dijo: «{note['cita']}»", "faint", select=True))
                line = QHBoxLayout()
                line.addStretch(1)
                line.addWidget(_danger("Quitar pregunta", lambda x=q["id"]: self._learning_delete(x)))
                p.box.addLayout(line)
                self.x_rows.addWidget(p)
            if not qs:
                self.x_rows.addWidget(_label("Sin preguntas todavía. Salen solas de las incidencias.", "dim"))
        if self._changed("incidencias", [i["id"] for i in inc]):
            _clear(self.i_rows)
            for x in inc:
                row = QWidget()
                h = QHBoxLayout(row)
                h.setContentsMargins(0, 4, 0, 4)
                h.setSpacing(14)
                h.addWidget(_label(_when(x.get("fecha"))[:5], "time", wrap=False), 0, Qt.AlignmentFlag.AlignTop)
                h.addWidget(_label(x["que_paso"] + (f"\nDebía: {x['que_debia']}" if x.get("que_debia") else ""),
                                   select=True), 1)
                h.addWidget(_danger("Borrar", lambda i=x["id"]: self._learning_delete(i)), 0,
                            Qt.AlignmentFlag.AlignTop)
                self.i_rows.addWidget(row)
            if not inc:
                self.i_rows.addWidget(_label("Vacío. Corrígele cuando falle («no, te dije que…») y te propondrá "
                                             "apuntarlo.", "dim"))
