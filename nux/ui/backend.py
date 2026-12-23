import threading

from PySide6.QtCore import Property, QObject, Signal, Slot

from nux.core.chat import Chat
from nux.llm import client


class Backend(QObject):
    piece = Signal(str)
    busyChanged = Signal()
    statusChanged = Signal()
    modelsChanged = Signal()

    def __init__(self):
        super().__init__()
        self._chat, self._busy, self._status, self._models = Chat(), False, "", []
        try:
            self._models = client.list_models()
            if not self._models:
                self._status = "Nessun modello installato"
        except Exception as e:
            self._status = f"Ollama non risponde: {e}"

    busy = Property(bool, lambda self: self._busy, notify=busyChanged)
    status = Property(str, lambda self: self._status, notify=statusChanged)
    models = Property(list, lambda self: self._models, notify=modelsChanged)

    def _set_busy(self, value):
        self._busy = value
        self.busyChanged.emit()

    def _set_status(self, value):
        self._status = value
        self.statusChanged.emit()

    @Slot(str, str)
    def send(self, model, text):
        if self._busy or not model or not text.strip():
            return
        self._set_busy(True)
        self.piece.emit(f"Tu: {text.strip()}\n\nNux: ")
        threading.Thread(target=self._run, args=(model, text.strip()),
                         daemon=True).start()

    def _run(self, model, text):
        try:
            for part in self._chat.ask(model, text):
                self.piece.emit(part)
            pct = client.gpu_percent(model)
            self._set_status("" if pct is None else f"GPU {pct}%")
        except Exception as e:
            self.piece.emit(f"[Errore: {e}]")
        self.piece.emit("\n\n")
        self._set_busy(False)

    @Slot()
    def reset(self):
        self._chat.reset()
