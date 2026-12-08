"""Voz y micrófono de la ventana principal: motor de voz, perfiles, pulsar para hablar.
"""

import tars_cerebro as cerebro
from tars_conversacion import background
from tars_voz import (VoiceEngine, voice_settings_from_env, config_problem, SpeechInput, mic_problem,
                      kokoro_installed, eleven_voices, EDGE_VOICES, edge_installed)
from tars_estado import (
    response_queue,
    section,
    tars_config,
)


class VozMixin:
    """Voz y micrófono de la ventana principal: motor de voz, perfiles, pulsar para hablar.

    Mezcla de TarsWindow: usa self.* de la ventana."""

    # ---------- voz ----------
    def _create_voice_engine(self, reuse_from=None):
        self.voice_engine = None
        self.voice_status = ""
        self.voice_state = None            # (ok, mensaje) más reciente del motor (p. ej. Kokoro cargado)
        tts = voice_settings_from_env(tars_config)
        tts_check = dict(tts, base_url_ok=bool(cerebro.API_BASE_URL))
        problem = config_problem(tts_check)
        if problem and tts["engine"] == "elevenlabs" and (edge_installed() or kokoro_installed()):
            # ElevenLabs aún sin clave: mientras tanto habla Edge (gratis y ligera) o, si no, Kokoro
            alt = "edge" if edge_installed() else "kokoro"
            self.voice_state = (False, problem + (" Mientras tanto hablo con la voz gratis de Edge." if alt == "edge"
                                                  else " Mientras tanto hablo con Kokoro."))
            tts = dict(tts, engine=alt)
            problem = None
        if problem:
            self.voice_status = problem
            return
        try:
            self.voice_engine = VoiceEngine(base_url=cerebro.API_BASE_URL, api_key=cerebro.API_KEY,
                                            event_sink=self._voice_event, reuse_from=reuse_from,
                                            prewarm_when=self._voice_prewarm_ok, **tts)
        except ValueError as e:
            self.voice_status = str(e)
            return
        self.apply_profile_voice()

    def _voice_prewarm_ok(self):
        """(Hilo de voz) ¿Se puede cargar ya el motor local? No con la voz apagada ni jugando."""
        return bool(tars_config.get("voice", True)) and not getattr(self, "game_active", None)

    def _rebuild_voice(self):
        self.stop_voice()
        old = self.voice_engine
        if old is not None:
            old.shutdown(wait=0)
        self._create_voice_engine(reuse_from=old)
        self._refresh_voice_button()

    def save_voice(self, values):
        tars_config.update(values)
        cerebro.save_settings(tars_config)
        self._rebuild_voice()
        dlg = self.settings_dialog
        if self.voice_engine is None:
            if dlg is not None:
                dlg.set_voice_status(False, self.voice_status)
            return
        self.voice_tag = "test"
        self.voice_error_tag = None
        self.voice_engine.submit("Hola. Soy TARS. Honestidad al noventa por ciento, humor al sesenta.", tag="test")
        if dlg is not None:
            dlg.set_voice_status(True, "Sintetizando la prueba…" + (" (la primera vez Kokoro tarda en cargar)"
                                                                    if self.voice_engine.engine == "kokoro" else ""))

    def apply_profile_voice(self):
        """Cada perfil habla con su voz y velocidad (si está activado y el motor lo permite)."""
        name, prof = cerebro.active_profile(tars_config)
        eng = self.voice_engine
        if eng is not None and eng.engine == "elevenlabs":
            eng.set_voice(None, prof["speed"] if tars_config.get("profile_voice", True) else 1.0)
        elif eng is not None and eng.engine == "edge":
            on = tars_config.get("profile_voice", True)
            eng.set_voice(prof["voice"] if on else None, prof["speed"] if on else 1.0)
        elif eng is not None and eng.engine == "kokoro":
            if tars_config.get("profile_voice", True):
                eng.set_voice(prof["voice"], prof["speed"])
            else:
                vs = voice_settings_from_env(tars_config)
                eng.set_voice(vs["kokoro_voice"], vs["kokoro_speed"])
        voice = eng.voice if eng is not None else "sin voz"
        if eng is not None and eng.engine == "elevenlabs":
            voice = (tars_config.get("eleven_voice_name") or "George").upper()
        elif eng is not None and eng.engine == "edge":
            voice = EDGE_VOICES.get(eng.voice, eng.voice).split(" · ")[0].upper()
        self.core_widget.profile_label = f"PERFIL {name.upper()} · VOZ {voice}"

    def load_eleven_voices(self, key):
        background("eleven_voices", eleven_voices, key)

    def _ev_eleven_voices(self, voices):
        if self.settings_dialog is not None:
            self.settings_dialog.set_eleven_voices(voices)

    def _ev_eleven_voices_error(self, msg):
        if self.settings_dialog is not None:
            self.settings_dialog.set_eleven_voices([], msg)

    def reload_profiles(self):
        profiles = cerebro.all_profiles(tars_config)
        current = tars_config.get("profile") if tars_config.get("profile") in profiles else "TARS"
        self.voice_combo.blockSignals(True)
        self.voice_combo.clear()
        for name, prof in profiles.items():
            self.voice_combo.addItem(f"{name} · {prof['style'][:28]}", name)
        self.voice_combo.setCurrentIndex(max(0, self.voice_combo.findData(current)))
        self.voice_combo.blockSignals(False)
        tars_config["profile"] = current
        self.lbl_prof.setText(f"Perfil: {current}")
        self.apply_profile_voice()

    @staticmethod
    def _voice_event(kind, payload, tag):
        """Llamado desde hilos de fondo: solo encola; la UI lo procesa en update_logic."""
        response_queue.put((kind, tag, payload))

    _bg_event = _voice_event

    def _voice_on(self):
        return self.voice_engine is not None and tars_config.get("voice", True)

    def _refresh_voice_button(self):
        if self.voice_engine is None:
            self.voice_button.setText("VOZ: —")
            self.voice_button.setToolTip(self.voice_status)
        else:
            self.voice_button.setText("VOZ: ON" if tars_config.get("voice", True) else "VOZ: OFF")
            self.voice_button.setToolTip("Activa o silencia la voz de TARS")
        if hasattr(self, "settings_dialog"):
            self._refresh_settings()

    def toggle_voice(self):
        if self.voice_engine is None:
            self._system_line(self.voice_status, "#ffaa33")
            return
        tars_config["voice"] = not tars_config.get("voice", True)
        if not tars_config["voice"]:
            self.stop_voice()
        self._refresh_voice_button()
        self.config_save_timer.start()

    def stop_voice(self):
        self.voice_tag = None
        if self.voice_engine is not None:
            self.voice_engine.cancel()
        self.audio.stop()

    def speak(self, text, tag):
        if self._voice_on() and text.strip():
            self.voice_tag = tag
            self.voice_error_tag = None
            self.voice_engine.submit(text, tag=tag)

    def _audio_error(self, msg):
        self._system_line(f"VOZ: {msg}", "#ff3333")

    # ---------- micrófono: pulsar para hablar ----------
    def rebuild_mic(self, silent=False):
        m = section("mic")
        if self.mic is not None:
            self.mic.close()                       # termina su hilo y suelta el modelo
        self.mic = None
        self.mic_state = None
        if not m.get("enabled", True):
            return
        problem = mic_problem()
        if problem:
            self.mic_state = (False, problem)
            return
        self.mic = SpeechInput(m.get("model", "small"), m.get("language", "es"), self._voice_event)
        self.mic.preload()

    def mic_start(self):
        if self.mic is None:
            self._system_line(self.mic_state[1] if self.mic_state else
                              "Micrófono desactivado: actívalo en ⚙ AJUSTES → VOZ.", "#ffaa33")
            return
        if self.request_active or self.mic.recording:
            return
        self.stop_voice()                                    # hablar interrumpe a TARS
        if self.mic.start():
            self.state.set("listening", "micrófono")

    def mic_stop(self):
        if self.mic is None or not self.mic.recording:
            return
        seconds = self.mic.stop()
        if seconds >= 0.35:
            self.state.set("thinking", "transcribiendo")
        else:
            self.state.set("idle", "grabación muy corta")

    # ---------- personalidad ----------
    def change_voice_profile(self, index):
        tars_config["profile"] = self.voice_combo.itemData(index)
        self.lbl_prof.setText(f"Perfil: {tars_config['profile']}")
        self.apply_profile_voice()
        self.config_save_timer.start()
