"""Reproductor de audio de la voz (QtMultimedia con respaldo winsound).
"""
import threading
import os
from collections import deque
from PyQt6.QtCore import QTimer, QUrl

from tars_voz import VoiceEngine
from tars_estado import (
    LOGGER,
)


try:                                    # reproductor de audio de Qt (incluido en PyQt6)
    from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
except ImportError:
    QMediaPlayer = QAudioOutput = None
try:                                    # respaldo en Windows para archivos WAV
    import winsound
except ImportError:
    winsound = None

# ==================== REPRODUCTOR DE VOZ ====================
class AudioPlayer:
    """Reproduce los fragmentos de voz en orden y borra cada temporal al terminar."""
    def __init__(self, parent, on_error=None):
        self.on_error = on_error or (lambda msg: None)
        self.pending = deque()
        self.current = None
        self.fallback = None
        self.player = None
        self.output = None
        if QMediaPlayer is not None:
            try:
                self.output = QAudioOutput(parent)
                self.output.setVolume(1.0)
                self.player = QMediaPlayer(parent)
                self.player.setAudioOutput(self.output)
                self.player.mediaStatusChanged.connect(self._on_status)
                self.player.errorOccurred.connect(self._on_player_error)
            except Exception:
                LOGGER.exception("QtMultimedia no disponible; se usará el respaldo")
                self.player = None

    @property
    def busy(self):
        return self.current is not None or bool(self.pending)

    def enqueue(self, paths):
        self.pending.extend(paths)
        if self.current is None:
            self._play_next()

    def stop(self):
        leftovers = list(self.pending)
        self.pending.clear()
        self._release_current()
        VoiceEngine.remove_files(leftovers)

    def poll(self):
        """Llamado cada frame: detecta el fin del respaldo winsound."""
        if self.fallback is not None and not self.fallback.is_alive():
            self.fallback = None
            self._play_next()

    def _release_current(self):
        path, self.current = self.current, None
        if self.player is not None:
            self.player.stop()
            self.player.setSource(QUrl())        # suelta el archivo antes de borrarlo (Windows)
        if self.fallback is not None and winsound is not None:
            try:
                winsound.PlaySound(None, 0)
            except RuntimeError:
                pass
        if path:
            VoiceEngine.remove_files([path])

    def _play_next(self):
        self._release_current()
        while self.pending:
            path = self.pending.popleft()
            if not os.path.exists(path):
                continue
            if self.player is not None:
                self.current = path
                self.player.setSource(QUrl.fromLocalFile(path))
                self.player.play()
                return
            if winsound is not None and path.lower().endswith(".wav"):
                self.current = path
                self.fallback = threading.Thread(target=self._play_winsound, args=(path,), daemon=True)
                self.fallback.start()
                return
            VoiceEngine.remove_files([path])
            self.on_error("No hay reproductor de audio disponible (QtMultimedia) para este formato.")

    @staticmethod
    def _play_winsound(path):
        try:
            winsound.PlaySound(path, winsound.SND_FILENAME)
        except RuntimeError:
            LOGGER.exception("winsound no pudo reproducir %s", path)

    def _advance_from(self, path):
        if path is not None and self.current == path:
            self._play_next()

    def _schedule_advance(self):
        path = self.current
        QTimer.singleShot(0, lambda: self._advance_from(path))

    def _on_status(self, status):
        if status in (QMediaPlayer.MediaStatus.EndOfMedia, QMediaPlayer.MediaStatus.InvalidMedia):
            self._schedule_advance()

    def _on_player_error(self, error, message=""):
        if error == QMediaPlayer.Error.NoError or self.current is None:
            return
        LOGGER.warning("Error de reproducción: %s", message)
        self.on_error(f"No se pudo reproducir el audio: {message or error}")
        self._schedule_advance()
