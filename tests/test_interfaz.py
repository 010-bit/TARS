"""Interfaz (PyQt6 real, sin pantalla): arranque, conexión, envío, DETENER, cambio de
conversación en vuelo, compartir pantalla con vista previa, ajustes, pintado y cierre.

Se omite si PyQt6 no está instalado."""
import sys
import time

from _apoyo import LLM, base_config, install_fake_llm, skip, wait_until

try:
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtGui import QPixmap, QColor
except ImportError:
    skip("PyQt6 no está instalado")

base_config()
import tars_interface as ui  # noqa: E402

install_fake_llm(ui.cerebro)
ui.cerebro.apply_connection(ui.cerebro.load_settings())     # sin restos de otras pruebas
ERRORS = []
sys.excepthook = lambda t, v, tb: ERRORS.append((t, v))      # una excepción en Qt no aborta: se anota
APP = QApplication.instance() or QApplication([])
WIN = ui.TarsWindow()


def pump():
    APP.processEvents()
    WIN.update_logic()


def wait(cond, timeout=6.0):
    return wait_until(cond, timeout, pump=pump)


def no_qt_errors():
    errs, ERRORS[:] = list(ERRORS), []
    assert not errs, errs


def chat_calls():
    return [c for c in LLM.calls if "Eres TARS" in c[0]["content"] and "Responde SOLO con JSON" not in c[0]["content"]]


def send(text):
    WIN.send_command(text)
    return wait(lambda: not WIN.request_active, 20)      # con el PC cargado, 6 s se quedaban cortos


def test_arranca_sin_configuracion_y_no_envia_nada():
    LLM.reset()
    assert not ui.cerebro.connection_configured()
    WIN.send_command("hola")
    pump()
    assert not LLM.calls and not WIN.request_active
    no_qt_errors()


def test_conectar_y_conversar():
    LLM.reset()
    WIN.save_connection("http://127.0.0.1:1/v1", "modelo-x", "clave-x")
    assert ui.cerebro.connection_configured() and ui.cerebro.API_KEY == "clave-x"
    assert "clave-x" not in ui.cerebro.SETTINGS_FILE.read_text(encoding="utf-8")   # solo esta sesión
    assert wait(lambda: WIN.core_widget.link[0] == "ok"), WIN.core_widget.link
    n = len(ui.history.messages())
    assert send("Hola TARS, ¿cómo va el equipo?")
    msgs = ui.history.messages()
    assert len(msgs) == n + 2 and msgs[-1]["content"] == "Hola, soy TARS."
    system = chat_calls()[-1][0]["content"]
    assert "CONTEXTO DEL EQUIPO" in system and "nunca digas" in system and "Procesos con más CPU" in system
    no_qt_errors()


def test_final_sin_confirmar_no_se_guarda():
    LLM.reset()
    LLM.finish = None
    n = len(ui.history.messages())
    assert send("cuéntame algo largo")
    assert len(ui.history.messages()) == n
    no_qt_errors()


def test_detener_durante_la_respuesta():
    LLM.reset()
    LLM.chunks, LLM.delay = ["bla "] * 200, 0.01
    n = len(ui.history.messages())
    WIN.send_command("habla mucho")
    assert wait(lambda: WIN.state.state == "speaking" or WIN.reply is not None, 3)
    WIN.send_command()                                  # el botón hace de DETENER
    assert wait(lambda: not WIN.request_active)
    assert len(ui.history.messages()) == n
    no_qt_errors()


def test_detener_antes_de_empezar_y_no_afecta_a_la_siguiente():
    import threading
    gate, ran = threading.Event(), []

    def runner(req_id, *a):
        ran.append(req_id)
        if req_id == 901:
            gate.wait(5)
    w = ui.ChatWorker(runner=runner)
    assert w.submit(901, "a", {}) and w.submit(902, "b", {}) and w.submit(903, "c", {})
    time.sleep(0.2)
    w.cancel(902)
    gate.set()
    assert wait_until(lambda: ran == [901, 903], 3), ran
    assert w.shutdown(wait=2) and not w.submit(904, "d", {})


def test_cierre_del_worker_con_la_cola_llena_no_deja_hilos():
    import threading
    gate = threading.Event()

    def runner(req_id, prompt, config, ev, *a):
        ev.wait(5)                                   # «red» bloqueada hasta que se cancela
    w = ui.ChatWorker(runner=runner)
    assert w.submit(1, "x", {})
    time.sleep(0.2)                                  # la 1 está en curso
    n = 1
    while w.submit(100 + n, "x", {}):                # llena la cola: el centinela ya no cabe
        n += 1
    assert w.jobs.full()
    t0 = time.perf_counter()
    assert w.shutdown(wait=3), "el hilo del chat quedó vivo"
    assert time.perf_counter() - t0 < 3 and not w.thread.is_alive()
    gate.set()


def test_tareas_en_segundo_plano_con_tope():
    import threading
    from tars_conversacion import BACKGROUND_MAX, background
    gate = threading.Event()
    started = [background("tope_prueba", gate.wait, 5) for _ in range(BACKGROUND_MAX + 4)]
    try:
        assert started.count(False) >= 4 and started.count(True) <= BACKGROUND_MAX   # no crea hilos sin fin
        assert len([t for t in threading.enumerate() if t.name == "tars-tope_prueba"]) <= BACKGROUND_MAX
    finally:
        gate.set()
    assert wait_until(lambda: not [t for t in threading.enumerate() if t.name == "tars-tope_prueba"], 3)
    assert background("tope_prueba", lambda: 1)                # al terminar, vuelve a haber sitio
    pump()
    no_qt_errors()


def test_cambiar_de_conversacion_durante_una_peticion():
    LLM.reset()
    LLM.chunks, LLM.delay = ["x "] * 100, 0.01
    WIN.send_command("pregunta lenta")
    assert wait(lambda: WIN.request_active, 2)
    WIN.new_conversation()
    assert wait(lambda: not WIN.request_active)
    assert ui.history.messages() == []                  # nada se coló en la conversación nueva
    old_epoch = ui.history.epoch - 1
    before = len(WIN.cards)
    WIN._handle_event("mem_candidates", None, (old_epoch, [{"text": "Prefiere té", "category": "preferencia",
                                                            "sensitive": False}]))
    assert len(WIN.cards) == before
    no_qt_errors()


def _fake_grab(store):
    def grab(src, cb, hide=()):
        pix = QPixmap(320, 180)
        pix.fill(QColor("#2060a0"))
        store.append(lambda: cb(pix))
    return grab


def test_compartir_pantalla_con_vista_previa():
    LLM.reset()
    ui.tars_config["watch"] = {"enabled": False}          # sin visión continua: se pregunta con vista previa
    WIN.apply_watch()
    pending = []
    real_grab = WIN.grab_async
    WIN.grab_async = _fake_grab(pending)
    try:
        n = len(LLM.calls)
        WIN.send_command("mira mi pantalla y dime qué ves")
        dlg = WIN.share_dialog
        assert dlg is not None and not WIN.request_active and len(LLM.calls) == n
        pending.pop()()                                  # la captura llega después, sin bloquear
        pump()
        assert dlg.send_btn.isEnabled() and dlg.preview.pixmap() is not None
        WIN.send_command("otra cosa")
        assert not WIN.request_active                    # bloqueado mientras decides
        dlg.send_btn.click()
        assert WIN.share_dialog is None and wait(lambda: not WIN.request_active)
        last = chat_calls()[-1]
        assert isinstance(last[-1]["content"], list)
        assert last[-1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
        assert all(isinstance(m["content"], str) for m in ui.history.messages())
        n = len(LLM.calls)
        WIN.send_command("mira mi pantalla")
        WIN.share_dialog.reject()                        # cerrar la ventana = cancelar
        pump()
        assert WIN.share_dialog is None and len(LLM.calls) == n and not WIN.request_active
        WIN.send_command("mira mi pantalla")
        WIN.share_dialog._finish("text", None)
        assert wait(lambda: not WIN.request_active)
        assert isinstance(chat_calls()[-1][-1]["content"], str)
        assert "NO enviar la captura" in chat_calls()[-1][0]["content"]
    finally:
        WIN.grab_async = real_grab
    no_qt_errors()


def test_fuentes_de_captura_y_codificacion():
    sources = WIN.screen_sources("mira mi pantalla")
    assert sources and sources[0]["kind"] == "screen"
    pix = QPixmap(4000, 2000)
    pix.fill(QColor("white"))
    b64 = WIN.encode_capture(pix)
    import base64
    data = base64.b64decode(b64)
    assert data[:2] == b"\xff\xd8"                       # JPEG
    assert WIN.encode_capture(None) is None


def test_ajustes_cargan_y_la_clave_no_se_rellena():
    WIN.open_settings("CONEXIÓN")
    dlg = WIN.settings_dialog
    assert dlg is not None and dlg.tabs.count() == 9
    assert dlg.key.text() == "" and "guardada" in dlg.key.placeholderText()
    assert dlg.key.echoMode() == dlg.key.EchoMode.Password
    for i in range(dlg.tabs.count()):
        dlg.tabs.setCurrentIndex(i)
        pump()
    dlg.refresh()
    dlg.close()
    no_qt_errors()


def test_voz_con_elevenlabs_desde_ajustes():
    import tars_voz
    real_synth = tars_voz.ElevenLabsBackend.synthesize
    real_list = tars_voz.eleven_voices
    said = []
    tars_voz.ElevenLabsBackend.synthesize = lambda self, text, **k: (said.append((self.voice, text))
                                                                     or tars_voz.pcm_to_wav([0.0] * 240))
    WIN.open_settings("VOZ")
    dlg = WIN.settings_dialog
    try:
        dlg.tts_engine.setCurrentIndex(dlg.tts_engine.findData("elevenlabs"))
        assert not dlg.eleven_box.isHidden() and dlg.kokoro_box.isHidden()
        dlg.set_eleven_voices([("abc123XYZ", "Mateo", "male · spanish · habla español"),
                               ("zzz999AAA", "Rachel", "female")])
        assert dlg.eleven_voice.count() == 2 and dlg.eleven_voice.currentData() == "abc123XYZ"
        dlg.eleven_key.setText("sk_prueba_interfaz")
        dlg._save_voice()
        assert ui.tars_config["eleven_api_key"] == "sk_prueba_interfaz"
        assert ui.tars_config["eleven_voice"] == "abc123XYZ" and ui.tars_config["eleven_voice_name"] == "Mateo"
        assert WIN.voice_engine is not None and WIN.voice_engine.engine == "elevenlabs"
        assert wait(lambda: said, 4) and said[0][0] == "abc123XYZ"      # frase de prueba con esa voz
        dlg.refresh()
        assert dlg.eleven_key.text() == "" and "guardada" in dlg.eleven_key.placeholderText()
        assert "MATEO" in WIN.core_widget.profile_label
    finally:
        tars_voz.ElevenLabsBackend.synthesize = real_synth
        tars_voz.eleven_voices = real_list
        WIN.stop_voice()
        ui.tars_config.update(tts_engine="kokoro", eleven_api_key="", voice=False)
        WIN._rebuild_voice()
        dlg.close()
    no_qt_errors()


def test_voz_gratis_con_edge_desde_ajustes():
    import tars_voz
    real_synth = tars_voz.EdgeBackend.synthesize
    said = []
    tars_voz.EdgeBackend.synthesize = lambda self, text: (said.append((self.voice, self.speed, self.pitch, text))
                                                          or (b"\xff\xfb\x90\x64" + b"\x00" * 413) * 8)
    WIN.open_settings("VOZ")
    dlg = WIN.settings_dialog
    try:
        dlg.tts_engine.setCurrentIndex(dlg.tts_engine.findData("edge"))
        assert not dlg.edge_box.isHidden() and dlg.eleven_box.isHidden() and dlg.kokoro_box.isHidden()
        dlg.edge_voice.setCurrentIndex(dlg.edge_voice.findData("es-MX-JorgeNeural"))
        dlg.edge_speed.setValue(110)
        dlg.edge_pitch.setValue(-8)
        dlg._save_voice()
        assert ui.tars_config["tts_engine"] == "edge" and ui.tars_config["edge_voice"] == "es-MX-JorgeNeural"
        assert ui.tars_config["edge_speed"] == 1.1 and ui.tars_config["edge_pitch"] == -8.0
        assert WIN.voice_engine is not None and WIN.voice_engine.engine == "edge"
        assert wait(lambda: said, 15) and said[0][0] == "es-MX-JorgeNeural" and said[0][2] == -8
        assert "JORGE" in WIN.core_widget.profile_label
        dlg.refresh()
        assert dlg.edge_voice.currentData() == "es-MX-JorgeNeural" and dlg.edge_speed_lbl.text() == "110 %"
        assert dlg.edge_pitch_lbl.text() == "-8 Hz"
    finally:
        tars_voz.EdgeBackend.synthesize = real_synth
        WIN.stop_voice()
        ui.tars_config.update(tts_engine="kokoro", voice=False)
        WIN._rebuild_voice()
        dlg.close()
    no_qt_errors()


def test_pintado_de_todos_los_temas_y_estados():
    combo = WIN.theme_combo
    for i in range(combo.count()):
        combo.setCurrentIndex(i)
        for state in ("idle", "listening", "thinking", "speaking", "error"):
            WIN.core_widget.tars_state = state
            for lite in (False, True):
                WIN.core_widget.lite = lite
                WIN.core_widget.update_animation(0.016)
                img = WIN.core_widget.grab()
                assert not img.isNull()
    WIN.core_widget.lite = False
    no_qt_errors()


def chat_text():
    return WIN.chat_display.toPlainText()


def test_ordenes_por_chat_sin_gastar_tokens():
    LLM.reset()
    n = len(LLM.calls)
    WIN.send_command("humor al 30")
    WIN.send_command("sé brutalmente honesto")
    WIN.send_command("usa el perfil Control")
    pump()
    assert ui.tars_config["humor"] == 30 and ui.tars_config["honesty"] == 100
    assert ui.tars_config["profile"] == "Control" and len(LLM.calls) == n
    WIN.send_command("usa el perfil TARS")
    no_qt_errors()


def test_acciones_ocultas_con_permiso_recordable():
    import tars_acciones
    LLM.reset()
    LLM.chunks = ["Abro la calculadora. ", '[[ACCION {"tipo": "abrir_app", ', '"objetivo": "calculadora"}]]']
    ran = []
    real = tars_acciones.execute
    tars_acciones.execute = lambda a, **k: (ran.append(a) or (True, "Abierto «calculadora»."))
    try:
        assert send("abre la calculadora")
        assert "[[ACCION" not in chat_text() and "Abro la calculadora." in chat_text()
        assert "ACCIONES EN EL PC" in chat_calls()[-1][0]["content"]
        cid = next(k for k, c in WIN.cards.items() if c["type"] == "action")
        assert not ran                                        # pregunta antes
        WIN.on_action_link(f"tars:act-always:{cid}")
        assert wait(lambda: ran, 3) and ui.tars_config["permissions"]["abrir_app"] == "permitir"
        ran.clear()
        assert send("ábrela otra vez")                        # ahora sin preguntar
        assert wait(lambda: ran, 3)
        ui.tars_config["permissions"]["abrir_app"] = "bloquear"
        ran.clear()
        assert send("y otra")
        pump()
        assert not ran and "Bloqueado" in chat_text()
        assert "no coincide" not in chat_text()               # ocultar los bloques no es una discrepancia
    finally:
        tars_acciones.execute = real
        ui.tars_config["permissions"] = {}
    no_qt_errors()


def test_acciones_peligrosas_se_confirman_siempre_o_se_bloquean():
    import tars_acciones
    LLM.reset()
    ran = []
    real = tars_acciones.execute
    tars_acciones.execute = lambda a, **k: (ran.append(a) or (True, "Código de salida 0.\nhecho"))
    ui.tars_config["permissions"] = {"ejecutar": "permitir", "escribir_archivo": "permitir", "abrir_app": "permitir"}
    import threading

    def settle():
        """Espera a que la acción termine y su resultado se anote, sin encadenar otra consulta."""
        WIN._action_hops = WIN.MAX_HOPS
        assert wait(lambda: ran, 3)
        assert wait_until(lambda: not [t for t in threading.enumerate() if t.name == "tars-action_done"], 3)
        pump()
        pump()
        assert not WIN.request_active
    try:
        LLM.chunks = ['Miro la hora. [[ACCION {"tipo": "ejecutar", "comando": "Get-Date"}]]']
        assert send("qué hora es según el sistema")
        settle()                                                         # solo lectura + «permitir»: directo
        assert not WIN.pending_actions()
        ran.clear()
        LLM.chunks = ['Limpio. [[ACCION {"tipo": "ejecutar", "comando": "Remove-Item C:/tmp/x.txt"}]]']
        assert send("borra ese archivo")
        pump()
        cid = WIN.pending_actions()[0]
        assert not ran and WIN.cards[cid]["forced"] and "Te lo pregunto siempre: borra archivos" in chat_text()
        WIN.on_action_link(f"tars:act-always:{cid}")                     # «siempre» aquí solo vale como «sí»
        settle()
        assert ui.tars_config["permissions"]["ejecutar"] == "permitir" and not WIN.pending_actions()
        ran.clear()
        LLM.chunks = ['Formateo. [[ACCION {"tipo": "ejecutar", "comando": "format D: /q"}]]']
        assert send("formatea el disco D")
        pump()
        assert not ran and not WIN.pending_actions() and "No lo hago" in chat_text()
        # contenido ajeno: con la pantalla adjunta, crear un archivo se confirma aunque esté en «permitir»
        WIN._req_taint = {}
        LLM.chunks = ['Lo apunto. [[ACCION {"tipo": "escribir_archivo", "ruta": "n.txt", "contenido": "x"}]]']
        req = next(WIN.req_counter)
        WIN._write_cmd(req, "apunta lo que ves")
        WIN._dispatch(req, "apunta lo que ves", None, {"lights": [], "screen_allowed": True, "image": "AAAA",
                                                       "actions_note": WIN.actions_note()})
        assert wait(lambda: not WIN.request_active)
        pump()
        assert not ran and WIN.pending_actions() and "se generó viendo tu pantalla" in chat_text()
        WIN.send_command("no")
        pump()
        log = (ui.DATA_DIR / "acciones.log").read_text(encoding="utf-8")
        assert "bloqueada por seguridad" in log and "rechazada por el usuario" in log
    finally:
        tars_acciones.execute = real
        ui.tars_config["permissions"] = {}
        for cid in WIN.pending_actions():
            WIN.cards.pop(cid, None)
    no_qt_errors()


def test_confirmar_escribiendo_y_sin_tarjetas_repetidas():
    """El fallo real: el usuario escribía «Sí, siempre», el mensaje iba al modelo, este volvía a
    pedir la acción y salían tarjetas nuevas sin abrir nunca la app."""
    import tars_acciones
    LLM.reset()
    LLM.chunks = ["Abro Steam. ", '[[ACCION {"tipo": "abrir_app", "objetivo": "steam"}]]']
    ran = []
    real = tars_acciones.execute
    tars_acciones.execute = lambda a, **k: (ran.append(a) or (True, "Abierto «Steam»."))
    try:
        assert send("abre steam")
        assert send("ábrelo ya")                              # el modelo repite el mismo bloque
        assert len(WIN.pending_actions()) == 1 and "sigue esperando tu respuesta" in chat_text()
        note = chat_calls()[-1][0]["content"]
        assert "esperando la confirmación del usuario" in note
        n = len(LLM.calls)
        WIN.send_command("Sí, siempre")                       # escrito, sin pulsar la tarjeta
        assert wait(lambda: ran, 3) and len(LLM.calls) == n   # no gasta tokens ni vuelve a preguntar
        assert ui.tars_config["permissions"]["abrir_app"] == "permitir" and not WIN.pending_actions()
        assert "hecha" in WIN.actions_note()
        ui.tars_config["permissions"] = {}
        ran.clear()
        assert send("abre steam otra vez")
        WIN.send_command("no")
        pump()
        assert not ran and not WIN.pending_actions() and "no lo hago" in chat_text()
        WIN.send_command("no")                                # sin nada pendiente, «no» va al modelo
        assert wait(lambda: not WIN.request_active) and len(LLM.calls) > n
    finally:
        tars_acciones.execute = real
        ui.tars_config["permissions"] = {}
    no_qt_errors()


def test_vision_continua_y_comentarios():
    LLM.reset()
    pix = QPixmap(320, 180)
    pix.fill(QColor("#203040"))
    real = WIN.watch_capture
    WIN.watch_capture = lambda: pix
    WIN.watch_user_away = lambda: False                     # aunque no haya nadie delante del PC real
    ui.tars_config["watch"] = {"enabled": True, "vision_ok": True, "consent": True, "attach": True,
                               "proactive": True}
    WIN.apply_watch()
    try:
        assert WIN.watch_on()
        assert send("¿qué te parece esto?")
        last = chat_calls()[-1]
        assert isinstance(last[-1]["content"], list) and "VES LA PANTALLA" in last[0]["content"]
        LLM.complete_reply = "Ese error está en la línea 3."
        WIN._watch_thumb, WIN._watch_last_comment = None, 0.0
        WIN.watch_tick()
        assert wait(lambda: "Ese error está en la línea 3." in chat_text(), 4)
        LLM.complete_reply = "NADA"
        before = chat_text()
        WIN._watch_thumb, WIN._watch_last_comment = None, 0.0
        WIN.watch_tick()
        assert wait(lambda: not WIN._watch_busy, 4) and chat_text() == before
        WIN.send_command("deja de mirar mi pantalla")
        assert not WIN.watch_on()
    finally:
        WIN.watch_capture = real
        del WIN.watch_user_away
        ui.tars_config["watch"] = {"enabled": False}
        WIN.apply_watch()
    no_qt_errors()


def test_modo_partida_circulo_y_copiloto():
    """Halo Infinite delante: TARS se reduce al círculo, mira la partida, avisa una vez (sin
    repetirse ni hablar sin parar) y al cerrar el juego deja el informe de lo que costó."""
    import time as _t
    LLM.reset()
    LLM.complete_reply = "Escudo roto: retírate y recarga detrás de la caja."
    ui.tars_config["game"] = {"voice": False}
    screen = APP.primaryScreen()
    geo = screen.geometry()
    pix = QPixmap(640, 360)
    pix.fill(QColor("#335577"))

    class FakeScreen:
        def geometry(self):
            return geo

        def grabWindow(self, _w):
            return pix

    fg = {"pid": 4321, "title": "Halo Infinite", "full": True, "process": "HaloInfinite.exe", "profile": "halo",
          "rect": (0, 0, geo.width(), geo.height()), "monitor": screen.name(),
          "monitor_rect": (geo.x(), geo.y(), geo.x() + geo.width(), geo.y() + geo.height())}
    real_screen, real_cap = WIN._game_screen, WIN._game_capture_fn
    WIN._game_screen = lambda fg=None: FakeScreen()
    WIN._game_capture_fn = None                            # captura de Qt (falsa), no la pantalla real
    snap = {"game_fg": fg, "proc_cpu": 2.0, "cpu": 50.0, "proc_mb": 250, "gpu": None, "game": "HaloInfinite.exe"}
    ui.monitor.snapshot = lambda: dict(snap)               # la telemetría «ve» el juego delante
    pf = ui.section("performance")
    old_mode, pf["game_mode"] = pf.get("game_mode"), "auto"
    try:
        WIN._set_game("HaloInfinite.exe")
        WIN.game_update(snap)
        assert WIN.overlay_visible() and WIN.game_session.name == "Halo Infinite"
        # privacidad: la primera vez PREGUNTA antes de enviar ninguna captura al modelo
        from PyQt6.QtCore import QUrl
        cid = next(k for k, card in WIN.cards.items() if card.get("type") == "coach")
        assert "permiso" in WIN.overlay.text and not WIN.coach_allowed() and "¿Permito el copiloto?" in chat_text()
        n0 = len(LLM.calls)
        WIN.game_tick()
        pump()
        assert len(LLM.calls) == n0 and not WIN._game_busy               # el círculo sí; el copiloto no
        WIN.on_card_link(QUrl(f"tars:coach-yes:{cid}"))
        assert WIN.coach_allowed() and ui.tars_config["game"]["consent"] is True
        ui.tars_config["allow_screen"] = False                           # sin permiso de pantalla, tampoco
        assert not WIN.coach_allowed()
        ui.tars_config["allow_screen"] = True
        WIN._game_capturing = False
        c = WIN.overlay.pos() + WIN.overlay._center.toPoint()               # centro del círculo
        assert geo.contains(c) and abs(c.x() - geo.center().x()) > geo.width() * 0.2, (c, geo)
        WIN.game_tick()
        assert wait(lambda: WIN.game_session.tips, 4)
        assert "Escudo roto" in WIN.overlay.text and "Escudo roto" in chat_text()
        assert "Halo Infinite" in str(LLM.calls[-1]) and "image_url" in str(LLM.calls[-1])
        n = len(LLM.calls)
        WIN.game_tick()                                    # demasiado pronto: no vuelve a preguntar
        pump()
        assert len(LLM.calls) == n
        WIN._game_last_tip -= 60
        pix.fill(QColor("#775533"))
        WIN.game_tick()                                    # mismo aviso con otras palabras: se calla
        assert wait(lambda: not WIN._game_busy, 4) and len(WIN.game_session.tips) == 1
        WIN.game_echo("Respuesta larga " * 30)
        assert len(WIN.overlay.text) <= 161
        fails = WIN._game_fails                            # cuenta caducada en OmniRoute: lo dice y espera 2 min
        WIN._ev_game_tip_error("AuthenticationError: Error code: 401 - {'error': {'message': '[grok-cli] All 1 "
                               "connection(s) x expired — please reconnect in the dashboard'}}")
        assert "caducó" in WIN.overlay.text and "grok-cli" in chat_text()
        assert WIN._game_retry_at - _t.monotonic() > 100
        WIN._game_fails, WIN._game_retry_at = fails, 0
        WIN._ev_game_tip_error("APIConnectionError: Connection error.")      # servidor apagado
        WIN._ev_game_tip_error("APIConnectionError: Connection error.")
        assert "OmniRoute" in WIN.overlay.text and "OmniRoute" in chat_text()
        WIN._ev_game_tip("NADA")                                          # vuelve: lo dice
        assert "Vuelvo a tener conexión" in WIN.overlay.text and WIN._game_fails == 0
        WIN._game_retry_at = 0
        snap["game_fg"] = None                             # Alt+Tab fuera del juego
        WIN.game_update(dict(snap))
        WIN._game_fg_lost = _t.monotonic() - 2
        WIN.game_update(dict(snap))
        assert not WIN.overlay_visible()
        WIN.game_session.start -= 120
        snap["game"] = None                                # se cierra el juego
        WIN._set_game(None)
        WIN.game_update({})
        assert WIN.game_session is None and "Informe de la partida" in chat_text()
        assert "CPU media" in chat_text() and "respuesta del modelo" in chat_text()
    finally:
        WIN._game_screen, WIN._game_capture_fn = real_screen, real_cap
        del ui.monitor.snapshot
        pf["game_mode"] = old_mode
        WIN._set_game(None)
        WIN.game_update({})
        ui.tars_config["game"] = {}
    no_qt_errors()


def test_saludo_con_noticias():
    import tars_noticias
    LLM.reset()
    LLM.complete_reply = "Buenas, comandante. Hoy hay GPU nueva."
    real = tars_noticias.get_news
    tars_noticias.get_news = lambda *a, **k: [{"title": "Nueva GPU", "source": "X", "link": "https://x.example/1",
                                              "ts": 0, "topic": None}]
    try:
        WIN.greet(force=True)
        assert wait(lambda: "Buenas, comandante" in chat_text() and "Nueva GPU" in chat_text(), 5)
    finally:
        tars_noticias.get_news = real
    no_qt_errors()


def test_bobadas_secretos_konami_tema_por_chat_y_modo_wayne():
    LLM.reset()
    n = len(LLM.calls)
    WIN.send_command("haz una voltereta")                       # easter egg: local, con giro
    pump()
    assert len(LLM.calls) == n and ("piernas" in chat_text() or "mareo" in chat_text())
    assert WIN.core_widget.boost_until > time.monotonic()
    WIN.core_widget.update_animation(0.016)
    for key in ["up", "up", "down", "down", "left", "right", "left", "right", "b"]:
        assert not WIN._keys.konami.feed(key)
    assert WIN._keys.konami.feed("a")
    WIN.konami()
    assert "↑ ↑ ↓ ↓" in chat_text() and ui.section("layout").get("konami") is True
    # el tema por chat cambia DE VERDAD (antes respondía «Tema led» y no cambiaba nada)
    before = ui.THEME_STATE["key"]
    WIN.send_command("cambia al tema cyberpunk")
    assert ui.THEME_STATE["key"] == "cyberpunk" and "Tema Cyberpunk" in chat_text()
    ui.tars_config["voice"] = True
    WIN.send_command("modo Bruce Wayne")
    assert ui.THEME_STATE["key"] == "wayne" and ui.tars_config["voice"] is False
    img = WIN.core_widget.grab()
    assert not img.isNull()
    WIN.send_command("sal del modo Bruce Wayne")
    assert ui.THEME_STATE["key"] == "cyberpunk" and ui.tars_config["voice"] is True
    assert "wayne_prev" not in ui.section("layout")
    WIN.theme_combo.setCurrentIndex(WIN.theme_combo.findData(before))
    ui.tars_config["voice"] = False
    assert len(LLM.calls) == n                                  # nada de esto gastó tokens
    no_qt_errors()


def test_avatar_y_sala_de_control():
    import tars_sala
    WIN.send_command("activa el avatar")
    assert ui.appearance()["core_style"] == "avatar"
    for state in ("idle", "listening", "thinking", "speaking", "error"):
        WIN.core_widget.tars_state = state
        WIN.core_widget.voice = 0.7
        WIN.core_widget.update_animation(0.016)
        assert not WIN.core_widget.grab().isNull()
    WIN.core_widget.tars_state = "idle"
    WIN.send_command("vuelve al círculo")
    assert ui.appearance()["core_style"] == "full"
    tiles = tars_sala.systems(WIN)
    names = [t["name"] for t in tiles]
    assert len(tiles) == 12 and names[0] == "CEREBRO" and "SEGURIDAD" in names and "NÚCLEO" in names
    assert all(t["state"] in tars_sala.STATE_LABEL and t["lines"] for t in tiles)
    assert not any("http" in " ".join(t["lines"]).lower() for t in tiles)       # ni servidor ni claves
    WIN.send_command("abre la sala de control")
    room = WIN.control_room
    assert room.isVisible() and room.timer.isActive()
    assert not room.grab().isNull()
    room.resize(660, 440)
    assert not room.grab().isNull()
    room.close()
    assert not room.timer.isActive()                             # cerrada: no gasta nada
    no_qt_errors()


def test_roaster_museo_y_funeral():
    import base64
    import tars_juegos
    import tars_sistema
    LLM.reset()
    if not ui.cerebro.connection_configured():
        WIN.save_connection("http://127.0.0.1:1/v1", "modelo-x", "clave-x")
    LLM.complete_reply = "Cuatro ventanas de Chrome y ninguna trabajando. Impresionante."
    real_list = tars_sistema.list_windows
    tars_sistema.list_windows = lambda exclude_pid=None, limit=30: [
        {"process": "chrome.exe", "title": "YouTube"}, {"process": "Code.exe", "title": "tars.py"}]
    try:
        WIN.send_command("roastea mi escritorio")
        assert wait(lambda: "ninguna trabajando" in chat_text(), 15), chat_text()[-400:]
        assert chat_text().count("CMD: roastea mi escritorio") == 1
        assert "Ventanas abiertas: 2" in str(LLM.calls[-1])
    finally:
        tars_sistema.list_windows = real_list
    # copiloto: un logro va al museo; una derrota tiene funeral
    ui.tars_config["game"] = {"voice": False, "consent": True}
    WIN.game_update = lambda snap: None      # la telemetría real (sin juego) cerraría la partida de prueba
    WIN.game_session = sess = tars_juegos.SessionLog("halo", "Halo Infinite")
    WIN._game_tips, WIN._game_fails, WIN._game_last_tip = [], 0, 0.0
    WIN._museum, WIN._museum_last, WIN._funeral_last = None, 0.0, -1e9
    WIN._game_last_b64 = base64.b64encode(b"\xff\xd8\xff\xe0" + b"j" * 500).decode()
    try:
        WIN._game_ask_t = time.perf_counter()
        WIN._ev_game_tip("[LOGRO] ¡Baja triple! El enemigo pide vacaciones.")
        items = WIN.museum().items()
        assert len(items) == 1 and items[0]["tipo"] == "logro" and "Baja triple" in items[0]["frase"]
        assert "[LOGRO]" not in chat_text() and "¡Baja triple!" in chat_text()   # la etiqueta no se ve
        LLM.complete_reply = "Hoy nos deja una partida.\nCausa: exceso de confianza.\nLe sobrevive tu silla.\nA por la siguiente."
        WIN._game_ask_t = time.perf_counter()
        WIN._ev_game_tip("[DERROTA] Se intentó. Poco, pero se intentó.")
        assert wait(lambda: "Funeral de la partida" in chat_text(), 6) and "Le sobrevive tu silla." in chat_text()
        s = sess.summary()                   # (el bucle puede cerrar la «partida» de prueba mientras espera)
        assert s["logros"] == 1 and s["derrotas"] == 1
        page = WIN.museum().build_gallery()
        assert page.exists() and "Baja triple" in page.read_text(encoding="utf-8")
    finally:
        del WIN.game_update
        WIN.game_session = None
        ui.tars_config["game"] = {}
    no_qt_errors()


def test_whatsapp_desde_ajustes_responde_con_el_modelo():
    import tars_whatsapp
    LLM.reset()
    if not ui.cerebro.connection_configured():
        WIN.save_connection("http://127.0.0.1:1/v1", "modelo-x", "clave-x")
    sent = []
    real = tars_whatsapp.WhatsAppBridge.send_text
    tars_whatsapp.WhatsAppBridge.send_text = lambda self, text, to=None: (sent.append(text) or (True, "Enviado."))
    WIN.open_settings("ASISTENTE")
    dlg = WIN.settings_dialog
    try:
        dlg.wa_enabled.setChecked(True)
        dlg.wa_phone_id.setText("111")
        dlg.wa_owner.setText("+57 300 123 4567")
        dlg.wa_port.setValue(18950)
        dlg._wa_save()
        assert "Falta el token" in dlg.wa_status.text() and WIN.wa is None
        dlg.wa_token.setText("tok-secreto")
        dlg.wa_secret.setText("app-secreto")
        dlg._wa_save()
        assert WIN.wa is not None and dlg.wa_verify.text().startswith("tars-")
        assert "tok-secreto" not in ui.cerebro.SETTINGS_FILE.read_text(encoding="utf-8")      # protegido
        assert dlg.wa_token.text() == "" and "guardado" in dlg.wa_token.placeholderText()
        LLM.complete_reply = 'Hecho desde el sofá. [[ACCION {"tipo": "abrir_app", "objetivo": "steam"}]]'
        before = len(WIN.pending_actions())
        WIN._ev_wa_message("abre steam")
        assert wait(lambda: sent, 5)
        assert "Hecho desde el sofá." in sent[0] and "no ejecuto acciones" in sent[0] and "[[ACCION" not in sent[0]
        assert len(WIN.pending_actions()) == before            # por WhatsApp no se ejecuta ni se propone nada
        assert "WhatsApp" in str(LLM.calls[-1][0]["content"]) and "📱 Tú (WhatsApp): abre steam" in chat_text()
    finally:
        tars_whatsapp.WhatsAppBridge.send_text = real
        ui.tars_config["whatsapp"] = {}
        WIN.stop_whatsapp()
        dlg.close()
    no_qt_errors()


def test_telegram_vincula_y_responde_con_el_modelo():
    import tars_telegram
    LLM.reset()
    if not ui.cerebro.connection_configured():
        WIN.save_connection("http://127.0.0.1:1/v1", "modelo-x", "clave-x")
    sent, started = [], []
    real_send, real_start = tars_telegram.TelegramBridge.send_text, tars_telegram.TelegramBridge.start
    tars_telegram.TelegramBridge.send_text = lambda self, text, to=None: (sent.append(text) or (True, "Enviado."))
    tars_telegram.TelegramBridge.start = lambda self: (started.append(1) or (True, "tars_prueba_bot"))
    WIN.open_settings("ASISTENTE")
    dlg = WIN.settings_dialog
    try:
        dlg.tg_enabled.setChecked(True)
        dlg._tg_save()
        assert "Falta el token" in dlg.tg_status.text() and WIN.tg is None
        code = WIN.tg_cfg()["pair_code"]
        assert len(code) == 6 and code in dlg.tg_owner.text()
        dlg.tg_token.setText("123456789:" + "B" * 35)
        dlg._tg_save()
        assert wait(lambda: started and "En línea" in dlg.tg_status.text(), 5)
        assert code in dlg.tg_status.text() and "@tars_prueba_bot" in dlg.tg_status.text()
        assert "BBBBBBBB" not in ui.cerebro.SETTINGS_FILE.read_text(encoding="utf-8")      # protegido
        assert dlg.tg_token.text() == "" and "guardado" in dlg.tg_token.placeholderText()
        WIN._ev_tg_pair((555, "Matteo"))
        assert WIN.tg_cfg()["owner_id"] == 555 and not WIN.tg_cfg()["pair_code"] and "Matteo" in dlg.tg_owner.text()
        LLM.complete_reply = 'Listo desde el bus. [[ACCION {"tipo": "abrir_app", "objetivo": "steam"}]]'
        before = len(WIN.pending_actions())
        WIN._ev_tg_message("abre steam")
        assert wait(lambda: sent, 5)
        assert "Listo desde el bus." in sent[0] and "desactivadas" in sent[0] and "[[ACCION" not in sent[0]
        assert len(WIN.pending_actions()) == before
        assert "Telegram" in str(LLM.calls[-1][0]["content"]) and "✈ Tú (Telegram): abre steam" in chat_text()
        WIN.tg_unpair()
        assert WIN.tg_cfg()["owner_id"] == 0 and len(WIN.tg_cfg()["pair_code"]) == 6
    finally:
        tars_telegram.TelegramBridge.send_text, tars_telegram.TelegramBridge.start = real_send, real_start
        ui.tars_config["telegram"] = {}
        WIN.stop_telegram()
        dlg.close()
    no_qt_errors()


def test_telegram_acciones_con_botones_y_reglas_de_seguridad():
    import tars_telegram
    sent, buttons, edits, ran = [], [], [], []

    class FakeBridge:
        owner, username = 555, "tars_prueba_bot"

        def send_text(self, text, to=None):
            sent.append(text)
            return True, "Enviado."

        def send_buttons(self, text, btns):
            buttons.append((text, btns))
            return True, 77

        def edit_text(self, mid, text):
            edits.append((mid, text))
            return True

        def stop(self):
            pass
    old_bridge, old_run = WIN.tg, WIN._run_action
    WIN.tg = FakeBridge()
    WIN._run_action = lambda a: ran.append(a)
    old_perms = ui.tars_config.get("permissions")
    try:
        ui.tars_config["telegram"] = {"enabled": True, "owner_id": 555, "actions": False}
        assert not WIN.tg_actions_allowed()
        WIN.tg_handle_actions([{"tipo": "abrir_app", "objetivo": "spotify"}])
        assert not ran and not buttons                          # desactivado: nada
        ui.tars_config["telegram"]["actions"] = True
        ui.tars_config["permissions"] = {"abrir_app": "permitir", "ejecutar": "preguntar"}
        WIN.tg_handle_actions([{"tipo": "abrir_app", "objetivo": "spotify"}])
        assert ran and ran[-1]["_tg"] and not buttons            # normal + «permitir»: directo
        WIN.tg_handle_actions([{"tipo": "ejecutar", "comando": "format C:"}])
        assert wait(lambda: sent, 3) and "No lo hago" in sent[-1] and len(ran) == 1      # bloqueada: nunca
        WIN.tg_handle_actions([{"tipo": "ejecutar", "comando": "dir"}])
        assert wait(lambda: buttons, 3) and "¿Hago esto" in buttons[-1][0]
        data = buttons[-1][1][1][1]                              # botón «No»
        WIN._ev_tg_button((data, 77))
        assert wait(lambda: edits, 3) and "No lo hago" in edits[-1][1] and len(ran) == 1
        WIN.tg_handle_actions([{"tipo": "ejecutar", "comando": "dir"}])
        assert wait(lambda: len(buttons) == 2, 3)
        WIN._ev_tg_button((buttons[-1][1][0][1], 78))
        assert len(ran) == 2 and ran[-1]["comando"] == "dir"
        WIN._ev_tg_button((buttons[-1][1][0][1], 78))            # pulsar dos veces no repite
        assert len(ran) == 2
        # riesgo alto: nunca con botones de Telegram; tarjeta en el PC y aviso al celular
        nb, nr, cards = len(buttons), len(ran), len(WIN.pending_actions())
        high = {"tipo": "ejecutar", "comando": "del C:\\Users\\x\\Documents\\nota.txt"}
        import tars_acciones
        assert tars_acciones.risk(high)[0] == "alta"
        ns = len(sent)
        WIN.tg_handle_actions([high])
        assert wait(lambda: len(sent) > ns, 3) and "riesgo alto" in sent[-1] and "pantalla del PC" in sent[-1]
        assert len(buttons) == nb and len(ran) == nr and len(WIN.pending_actions()) == cards + 1
        for cid in [c for c, v in list(WIN.cards.items()) if v.get("type") == "action" and v["action"].get("_tg")]:
            WIN.cards.pop(cid)
        # captura: respeta el permiso de pantalla y se envía como foto
        photos = []
        FakeBridge.send_photo = lambda self, jpeg, caption="": (photos.append((jpeg, caption)) or (True, "Enviada."))
        old_screen = ui.tars_config.get("allow_screen", True)
        ui.tars_config["allow_screen"] = False
        ns = len(sent)
        WIN._ev_tg_message("mándame una captura")
        assert wait(lambda: len(sent) > ns, 3) and "desactivado" in sent[-1] and not photos
        ui.tars_config["allow_screen"] = True
        old_target = WIN._watch_target
        WIN._watch_target = lambda: ({"title": "Banco"}, True)
        ns = len(sent)
        WIN._ev_tg_message("pantallazo")
        assert wait(lambda: len(sent) > ns, 3) and "privada" in sent[-1] and not photos
        WIN._watch_target = lambda: (None, False)
        WIN._ev_tg_message("pantallazo")
        assert wait(lambda: photos, 5) and photos[-1][0][:2] == b"\xff\xd8" and "Tu pantalla" in photos[-1][1]
        WIN._watch_target = old_target
        ui.tars_config["allow_screen"] = old_screen
        n = len(sent)
        WIN.tg_action_done({"tipo": "ejecutar", "comando": "dir", "_tg": True}, True, "Hecho\nlinea 1")
        assert wait(lambda: len(sent) > n, 3) and sent[-1].startswith("✔ Hecho") and "linea 1" in sent[-1]
    finally:
        WIN.tg, WIN._run_action = old_bridge, old_run
        ui.tars_config["telegram"] = {}
        if old_perms is None:
            ui.tars_config.pop("permissions", None)
        else:
            ui.tars_config["permissions"] = old_perms
    no_qt_errors()


def test_vision_continua_apagada_de_fabrica_y_con_consentimiento():
    from PyQt6.QtCore import QUrl
    from tars_ventana_asistente import WATCH_DEFAULTS
    import tars_sistema
    assert WATCH_DEFAULTS["enabled"] is False and WATCH_DEFAULTS["attach"] is False
    assert WATCH_DEFAULTS["proactive"] is False and WATCH_DEFAULTS["consent"] is None
    old_send = ui.tars_config.get("send_screen", True)
    try:
        ui.tars_config["watch"] = {}
        WIN.apply_watch()
        assert not WIN.watch_on() and WIN.core_widget.watch_label == ""
        # pedirla NO la enciende: primero la tarjeta que explica qué se envía
        WIN.set_watch(True)
        cards = [c for c, v in WIN.cards.items() if v.get("type") == "watch"]
        assert len(cards) == 1 and not WIN.watch_on() and not WIN.watch_cfg()["enabled"]
        assert "servidor de modelos" in chat_text() and "VIENDO TU PANTALLA" in chat_text()
        WIN.set_watch(True)                                  # pedirla otra vez no duplica la tarjeta
        assert len([c for c, v in WIN.cards.items() if v.get("type") == "watch"]) == 1
        WIN.on_card_link(QUrl(f"tars:watch-no:{cards[0]}"))
        assert not WIN.watch_on() and WIN.watch_cfg()["consent"] is None
        WIN.set_watch(True)
        cid = [c for c, v in WIN.cards.items() if v.get("type") == "watch"][0]
        WIN.on_card_link(QUrl(f"tars:watch-yes:{cid}"))
        assert WIN.watch_on() and WIN.watch_cfg()["consent"] is True
        assert WIN.core_widget.watch_label == "◉ VIENDO TU PANTALLA" and "SÍ" in WIN.watch_button.text()
        # aun activa, no adjunta ni comenta nada hasta que lo marques
        assert WIN.watch_cfg()["attach"] is False and WIN.watch_cfg()["proactive"] is False
        WIN.watch_button.click()                             # pausa inmediata
        assert not WIN.watch_on() and WIN.core_widget.watch_label == "" and "NO" in WIN.watch_button.text()
        WIN.set_watch(True)                                  # ya aceptada: vuelve sin preguntar
        assert WIN.watch_on()
        ui.tars_config["send_screen"] = False                # control aparte: no enviar imágenes al modelo
        assert not WIN.watch_on() and not WIN.coach_allowed()
        ui.tars_config["send_screen"] = True
        # migración: activa de una versión anterior sin consentimiento → se apaga
        ui.tars_config["watch"] = {"enabled": True, "vision_ok": True}
        WIN._watch_migrate()
        assert not WIN.watch_cfg()["enabled"] and not WIN.watch_on()
        # exclusiones reforzadas: privada si lo es CUALQUIER ventana visible en ese monitor
        real = tars_sistema.list_windows
        tars_sistema.list_windows = lambda exclude_pid=None, limit=30: [
            {"title": "Bloc de notas", "process": "notepad.exe", "monitor": "M1"},
            {"title": "Bancolombia - Iniciar sesión", "process": "chrome.exe", "monitor": "M1"}]
        try:
            assert WIN._watch_target()[1] is True
            tars_sistema.list_windows = lambda exclude_pid=None, limit=30: [
                {"title": "Bloc de notas", "process": "notepad.exe", "monitor": "M1"},
                {"title": "Bitwarden", "process": "bitwarden.exe", "monitor": "M2"}]
            assert WIN._watch_target()[1] is False           # está en otro monitor: no sale en la foto
        finally:
            tars_sistema.list_windows = real
        for title in ("Authenticator", "Nequi", "Sign in - Google", "Código de verificación"):
            assert tars_sistema.is_private_window({"title": title, "process": "x.exe"}), title
    finally:
        for c in [c for c, v in list(WIN.cards.items()) if v.get("type") == "watch"]:
            WIN.cards.pop(c)
        ui.tars_config["send_screen"] = old_send
        ui.tars_config["watch"] = {"enabled": False}
        WIN.apply_watch()
        WIN._refresh_watch_button()
    no_qt_errors()


def test_reposo_baja_los_fps_y_despierta_al_instante():
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    pf = ui.section("performance")
    old = dict(pf)
    core = WIN.core_widget
    try:
        WIN.isActiveWindow = lambda: True
        pf.update(fps=60, adaptive=True, rest=True)
        WIN.adaptive_cap = None
        assert wait(lambda: WIN.state.state == "idle" and not WIN.request_active, 20)
        core.transition = core.spin_x = core.spin_y = 0.0
        core.boost_until, core.show_perf, core.dragging = 0, False, False
        WIN.timer.stop()                                        # el reloj real no se cuela en la prueba
        WIN._last_touch, WIN._rest = 1000.0, None
        WIN.apply_performance()
        WIN.timer.stop()
        assert WIN.target_fps == 60
        WIN.rest_tick(now=1003.0)
        assert WIN._rest is None and WIN.target_fps == 60       # aún es pronto
        WIN.rest_tick(now=1007.0)
        assert WIN._rest == "reposo" and WIN.target_fps == 30
        core.fps_smooth = 30.0
        WIN._fps_changed = 0.0
        WIN.adapt_fps()
        assert WIN.adaptive_cap is None                         # ir lento a propósito no es «el equipo no llega»
        WIN.rest_tick(now=1400.0, away_s=5.0)
        assert WIN._rest == "reposo"                            # usa el PC con otra cosa: sigue a 30
        WIN.rest_tick(now=1401.0, away_s=400.0)
        assert WIN._rest == "ausente" and WIN.target_fps == 12
        WIN.rest_tick(now=1402.0, away_s=0.0)
        assert WIN._rest == "reposo" and WIN.target_fps == 30   # volvió al PC
        ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(5, 5), QPointF(5, 5), Qt.MouseButton.NoButton,
                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
        APP.sendEvent(WIN, ev)
        assert WIN._rest is None and WIN.target_fps == 60       # mover el ratón lo despierta en el acto
        for wake in (lambda: WIN.state.set("listening", "prueba"), lambda: WIN.state.set("idle", "prueba")):
            WIN._last_touch = 0.0
            WIN._rest = "ausente"
            wake()
            assert WIN._rest is None and WIN.target_fps == 60   # también al cambiar de estado
        WIN._last_touch = 1000.0
        core.dragging = True
        WIN.rest_tick(now=1100.0)
        assert WIN._rest is None                                # mientras se usa, nunca descansa
        core.dragging = False
        pf["rest"] = False
        WIN._last_touch = 1000.0
        WIN.rest_tick(now=1200.0)
        assert WIN._rest is None and WIN.target_fps == 60       # se puede apagar en Ajustes
    finally:
        del WIN.isActiveWindow
        core.dragging = False
        pf.clear()
        pf.update(old)
        WIN.wake_up()
        WIN.apply_performance()
    no_qt_errors()


def test_reflejos_sin_gpu_los_pinta_cada_control_y_con_capa_no():
    from PyQt6.QtGui import QPixmap
    assert WIN.stage.layer is None and not WIN.btn_send.overlay_in_layer()      # sin OpenGL: como siempre

    class Capa:
        ready = False
    btn, calls = WIN.btn_send, []
    orig, fps = type(btn)._paint_overlay, type(btn).overlay_fps
    type(btn)._paint_overlay = lambda self, p, t: calls.append(1)
    type(btn).overlay_fps = lambda self: 20
    try:
        def paint():
            calls.clear()
            btn.render(QPixmap(btn.size()))
            return len(calls)
        assert paint() == 1
        btn._cc_layer = Capa()
        assert paint() == 1                                     # la capa aún no está lista
        btn._cc_layer.ready = True
        assert paint() == 0                                     # ya los pinta ella: no salen dos veces
    finally:
        type(btn)._paint_overlay, type(btn).overlay_fps = orig, fps
        btn._cc_layer = None
    no_qt_errors()


def test_modos_de_actividad_a_mano_automaticos_y_restaurar():
    import tars_sistema
    from tars_estado import appearance
    old = {k: ui.tars_config.get(k) for k in ("humor", "profile", "voice", "allow_screen")}
    old_core = appearance().get("core_style")
    real_list = tars_sistema.list_windows
    wins = []
    tars_sistema.list_windows = lambda exclude_pid=None, limit=30: list(wins)
    WIN.mode_timer.stop()                # aquí la hora es simulada: el reloj real no puede colarse en medio
    try:
        WIN.bar_humor.setValue(60)
        WIN.change_humor(60)
        ui.tars_config["voice"] = True
        WIN.set_core_style("full")
        before_profile = ui.tars_config.get("profile")
        # a mano por chat
        WIN.send_command("modo estudio")
        pump()
        assert WIN.active_mode() == "estudio" and ui.tars_config["humor"] == 20 and ui.tars_config["voice"] is False
        assert ui.tars_config["profile"] == "Neural" and appearance()["core_style"] == "sphere"
        assert WIN.core_widget.mode_label == "◇ MODO ESTUDIO" and "Estudio" in chat_text()
        WIN.send_command("modo trabajo")                     # de un modo a otro: no se acumulan cambios
        pump()
        assert WIN.active_mode() == "trabajo" and ui.tars_config["voice"] is True and ui.tars_config["humor"] == 35
        WIN.send_command("sal del modo")
        pump()
        assert WIN.active_mode() is None and ui.tars_config["humor"] == 60 and ui.tars_config["voice"] is True
        assert ui.tars_config.get("profile") == before_profile and appearance()["core_style"] == "full"
        assert WIN.core_widget.mode_label == ""
        WIN.send_command("qué modos hay")
        pump()
        assert "Privacidad" in chat_text() and "Descanso" in chat_text()
        # automáticos: juego → vuelve a tu modo; privacidad manda; de noche, descanso
        WIN.modes_cfg()["auto"] = True
        WIN.set_mode("trabajo", quiet=True)
        WIN.game_active = "HaloInfinite.exe"
        WIN.mode_tick(now=100.0, hour=15)
        assert WIN.active_mode() == "juego" and ui.tars_config["humor"] == 85
        wins[:] = [{"title": "Bancolombia - Inicia sesión", "process": "chrome.exe"}]
        WIN.mode_tick(now=104.0, hour=15)
        assert WIN.active_mode() == "privacidad" and ui.tars_config["allow_screen"] is False
        assert not WIN.coach_allowed() and not WIN.watch_on()
        wins[:] = []
        WIN.mode_tick(now=108.0, hour=15)                    # aún no: espera 20 s sin ventanas privadas
        assert WIN.active_mode() == "privacidad"
        WIN.mode_tick(now=130.0, hour=15)
        assert WIN.active_mode() == "juego" and ui.tars_config["allow_screen"] is True
        WIN.game_active = None
        WIN.mode_tick(now=134.0, hour=15)
        assert WIN.active_mode() == "trabajo" and ui.tars_config["humor"] == 35     # vuelve a tu modo
        WIN.set_mode(None, quiet=True)
        WIN.mode_tick(now=140.0, hour=23)
        assert WIN.active_mode() == "descanso"
        WIN.send_command("sal del modo")                     # lo quitas a mano: no vuelve a entrar esa noche
        pump()
        WIN.mode_tick(now=144.0, hour=23)
        assert WIN.active_mode() is None
        WIN.mode_tick(now=148.0, hour=12)                    # de día se olvida el «no»
        WIN.mode_tick(now=152.0, hour=23)
        assert WIN.active_mode() == "descanso"
        WIN.set_mode(None, quiet=True)
        WIN.modes_cfg()["auto"] = False
        WIN.mode_tick(now=160.0, hour=23)
        assert WIN.active_mode() is None
        # Ajustes: el modo se elige y se edita desde ASISTENTE
        WIN.open_settings("ASISTENTE")
        dlg = WIN.settings_dialog
        dlg.mode_edit["estudio"][0].setValue(45)
        assert WIN.modes_cfg()["custom"]["estudio"]["humor"] == 45
        dlg.mode_active.setCurrentIndex(dlg.mode_active.findData("estudio"))
        assert WIN.active_mode() == "estudio" and ui.tars_config["humor"] == 45
        dlg.mode_active.setCurrentIndex(0)
        assert WIN.active_mode() is None and ui.tars_config["humor"] == 60
        dlg.close()
    finally:
        WIN.mode_timer.start(4000)
        tars_sistema.list_windows = real_list
        WIN.game_active = None
        if WIN.active_mode():
            WIN.set_mode(None, quiet=True)
        ui.tars_config["modes"] = {"auto": False}
        for k, v in old.items():
            if v is None:
                ui.tars_config.pop(k, None)
            else:
                ui.tars_config[k] = v
        WIN.set_core_style(old_core or "full")
        WIN.bar_humor.setValue(int(ui.tars_config.get("humor", 60)))
    no_qt_errors()


def test_centro_de_privacidad_y_estadisticas_de_partidas():
    import tars_estadisticas
    import tars_juegos
    import tars_salidas
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtCore import QEvent
    LLM.reset()
    if not ui.cerebro.connection_configured():
        WIN.save_connection("http://127.0.0.1:1/v1", "modelo-x", "clave-x")
    tars_salidas.LAST.clear()
    send("hola")
    assert "modelo" in tars_salidas.LAST                    # el chat anota que algo salió hacia el modelo
    WIN.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F7, Qt.KeyboardModifier.NoModifier))
    pc = WIN.privacy_center
    pump()
    assert pc.isVisible() and set(pc._rows) >= {"modelo", "imagenes", "voz", "telegram", "noticias"}
    box, labels = pc._rows["modelo"]
    assert not box.isEnabled() and box.isChecked() and labels[3].text().startswith("hace ")
    assert "LOCAL" in labels[1].text() and "127.0.0.1" not in labels[1].text()      # nunca la dirección
    old_send, old_voice = ui.tars_config.get("send_screen", True), ui.tars_config.get("voice")
    pc._rows["imagenes"][0].setChecked(False)
    assert ui.tars_config["send_screen"] is False and not WIN.coach_allowed()
    pc._rows["imagenes"][0].setChecked(True)
    assert ui.tars_config["send_screen"] is True
    pc._rows["noticias"][0].setChecked(False)
    assert ui.tars_config["news"]["enabled"] is False
    pc._rows["noticias"][0].setChecked(True)
    pc._toggle_privacy_mode()
    assert WIN.active_mode() == "privacidad" and "SALIR" in pc.mode_btn.text()
    assert not pc._rows["pantalla"][0].isChecked()
    pc._toggle_privacy_mode()
    assert WIN.active_mode() is None and pc._rows["pantalla"][0].isChecked()
    assert "SIEMPRE EN TU PC" in pc.local.text() and "faster-whisper" in pc.local.text()
    WIN.send_command("centro de privacidad")
    pump()
    pc.close()
    ui.tars_config["send_screen"], ui.tars_config["voice"] = old_send, old_voice
    # estadísticas al terminar una partida: historial, comparación y resumen por Telegram
    import shutil
    from tars_estado import DATA_DIR
    shutil.rmtree(DATA_DIR / "partidas", ignore_errors=True)
    notes = []
    real_notify = WIN.tg_notify
    WIN.tg_notify = lambda text: notes.append(text) or True
    try:
        for deaths in (8, 2):
            s = tars_juegos.SessionLog("halo", "Halo Infinite")
            s.sample({"proc_cpu": 1, "cpu": 30, "proc_mb": 300, "gpu": {"util": 90, "temp": 75},
                      "frame_stats": {"fps": 100, "low1": 70}})
            for _ in range(deaths):
                s.event("muerte")
            s.start -= 30 * 60
            WIN.game_session = s
            WIN._end_game_session()
        text = chat_text()
        assert "Comparado con tus partidas anteriores" in text and "2.ª partida registrada" in text
        assert "muertes por hora: 4.0 · mejor que tu media" in text
        assert len(notes) == 2 and notes[-1].startswith("🎮 Halo Infinite · 30 min")
        hist = tars_estadisticas.load(DATA_DIR / "partidas")
        assert len(hist) == 2 and (DATA_DIR / "partidas" / "estadisticas.html").exists()
        s = tars_juegos.SessionLog("generic", "un juego")       # 10 s a pantalla completa: no cuenta
        s.sample({"proc_cpu": 1, "cpu": 30, "proc_mb": 300})
        WIN.game_session = s
        WIN._end_game_session()
        assert len(tars_estadisticas.load(DATA_DIR / "partidas")) == 2 and len(notes) == 2
        opened = []
        import PyQt6.QtGui as G
        real_open = G.QDesktopServices.openUrl
        G.QDesktopServices.openUrl = staticmethod(lambda url: opened.append(url.toLocalFile()) or True)
        try:
            WIN.send_command("mis estadísticas")
            pump()
        finally:
            G.QDesktopServices.openUrl = real_open
        assert opened and opened[0].endswith("estadisticas.html") and "2 partidas" in chat_text()
        reply = WIN.tg_local_command("mis estadísticas")
        assert reply.startswith("2 partidas")
        assert "Lo que sale de tu PC" in WIN.tg_local_command("centro de privacidad")
        assert "Fuera del modo" in WIN.tg_local_command("modo estudio") or WIN.active_mode() == "estudio"
        WIN.tg_local_command("sal del modo")
        assert WIN.active_mode() is None and WIN.tg_local_command("hola, qué tal") is None
    finally:
        WIN.tg_notify = real_notify
        WIN.game_session = None
    no_qt_errors()


def test_conexion_rapida_elige_el_modelo_sola():
    LLM.reset()
    old = (ui.tars_config.get("base_url"), ui.tars_config.get("model"))
    old_models = list(LLM.models)
    WIN.open_settings("CONEXIÓN")
    dlg = WIN.settings_dialog
    try:
        LLM.models = ["models/text-embedding-004", "models/gemini-2.5-flash-lite", "models/gemini-2.5-flash"]
        dlg.quick.setCurrentIndex(dlg.quick.findData("gemini"))
        assert dlg.url.text().startswith("https://generativelanguage.googleapis.com") and dlg.quick_link.isEnabled()
        assert "Google AI Studio" in dlg.quick_note.text() and "SACAR CLAVE" in dlg.quick_link.text()
        dlg.model.setText("")                                       # aunque no sepas el nombre del modelo
        dlg.key.setText("clave-gemini")
        WIN.save_connection(dlg.url.text(), dlg.model.text(), dlg.key.text())
        assert wait(lambda: ui.tars_config.get("model") == "gemini-2.5-flash-lite", 5)
        assert dlg.model.text() == "gemini-2.5-flash-lite" and "uso el modelo gemini-2.5-flash-lite" in chat_text()
        assert "clave-gemini" not in ui.cerebro.SETTINGS_FILE.read_text(encoding="utf-8")
        WIN._ev_conn_model_error("BadRequestError: Error code: 400 - API key not valid. Please pass a valid API key.")
        assert "rechazó la clave" in dlg.conn_status.text()
        dlg.quick.setCurrentIndex(dlg.quick.findData("ollama"))
        assert dlg.url.text() == "http://localhost:11434/v1" and "DESCARGAR" in dlg.quick_link.text()
    finally:
        LLM.models = old_models
        dlg.close()
        WIN.save_connection(old[0] or "http://127.0.0.1:1/v1", old[1] or "modelo-x", "clave-x")
        wait(lambda: not ui.cerebro.connection_configured() or True, 0.5)
    no_qt_errors()


def test_cerebro_local_ofrece_descarga_y_arranca():
    from PyQt6.QtCore import QUrl
    import tars_ventana_cerebro_local as VL
    L = VL.local
    old = (ui.tars_config.get("base_url"), ui.tars_config.get("model"), dict(ui.tars_config.get("local_brain") or {}))
    real = (L.installed, L.install, L.LocalServer)
    state = {"ok": False}

    class FakeServer:
        def __init__(self, key):
            self.key, self.device, self.stopped = key, None, False

        base_url = "http://127.0.0.1:18765/v1"

        def start(self):
            return True, "listo en el procesador"

        def stop(self):
            self.stopped = True
    try:
        L.installed = lambda key=None, base=None: ("ligero" if state["ok"] else None)
        L.install = lambda key, prog=None, cancel=None: (prog(1, 2, "modelo"), state.update(ok=True), key)[-1]
        L.LocalServer = FakeServer
        ui.tars_config["local_brain"] = {"offer": True}
        for c in [c for c, v in WIN.cards.items() if v.get("type") == "local"]:
            WIN.cards.pop(c)
        WIN.offer_local_brain()
        WIN.offer_local_brain()                                  # no se duplica
        cards = [c for c, v in WIN.cards.items() if v.get("type") == "local"]
        assert len(cards) == 1, (cards, WIN.cards)
        assert "sin cuentas ni claves" in chat_text(), chat_text()[-600:]
        WIN.on_card_link(QUrl(f"tars:local-no:{cards[0]}"))
        assert WIN.local_cfg()["offer"] is False
        if WIN.settings_dialog is not None:
            WIN.settings_dialog.close()
        WIN.offer_local_brain()
        cid = [c for c, v in WIN.cards.items() if v.get("type") == "local"][-1]
        WIN.on_card_link(QUrl(f"tars:local-yes:{cid}"))
        assert wait(lambda: ui.tars_config.get("model") == L.ALIAS, 5)
        assert ui.tars_config["base_url"] == FakeServer.base_url and WIN.local_cfg()["enabled"] is True
        assert "Cerebro local: 50 %" in chat_text() and "se queda en tu PC" in chat_text()
        srv = WIN.local_srv
        assert WIN.local_active()
        # por chat
        assert __import__("tars_comandos").parse("cancela la descarga")["kind"] == "local_cancel"
        assert __import__("tars_comandos").parse("descarga el cerebro local")["kind"] == "local_install"
        # elegir otro servidor apaga el local
        WIN.save_connection("http://127.0.0.1:1/v1", "modelo-x", "clave-x")
        assert srv.stopped and WIN.local_srv is None and WIN.local_cfg()["enabled"] is False
    finally:
        L.installed, L.install, L.LocalServer = real
        WIN.local_srv = None
        ui.tars_config["local_brain"] = old[2]
        WIN.save_connection(old[0] or "http://127.0.0.1:1/v1", old[1] or "modelo-x", "clave-x")
        wait(lambda: True, 0.3)
    no_qt_errors()


def test_cierre_ordenado():
    WIN.close()
    pump()
    assert ui.chat_worker.stopping.is_set() and not ui.chat_worker.thread.is_alive()
    no_qt_errors()
