"""Ponte tra l'interfaccia desktop e il nucleo: una riga JSON per messaggio.

L'interfaccia scrive i comandi su stdin e legge gli eventi da stdout.
"""
import json
import sys
import threading
import time

from nux.core.chat import Chat
from nux.llm import adapter, capabilities, client

RETRY_SECONDS = 2  # attesa tra un tentativo e l'altro se Ollama è spento
FLUSH_SECONDS = 0.05  # i pezzi di risposta si mandano a gruppi


class Bridge:
    def __init__(self, emit):
        self._emit = emit
        self._chats = {}
        self._answering = threading.Lock()
        self._managing = threading.Lock()  # un download o una rimozione per volta
        self._stop = threading.Event()

    def handle(self, request):
        """Esegue un comando senza bloccare: Ferma deve poter arrivare subito."""
        command = request.pop("cmd")
        if command == "stop":
            self._stop.set()
        elif command == "forget":
            self._chats.pop(request["chat"], None)
        elif command == "send":
            if self._answering.acquire(blocking=False):
                self._stop.clear()
                self._start(self._send, request)
        elif command in ("pull", "remove"):
            if self._managing.acquire(blocking=False):
                self._start(getattr(self, f"_{command}"), request)
        elif command == "connect":
            self._start(self._connect, request)
        elif command == "note":
            self._start(self._note, request)
        else:
            raise ValueError(f"comando sconosciuto: {command}")

    def _start(self, task, request):
        threading.Thread(target=task, kwargs=request, daemon=True).start()

    def _connect(self):
        """Manda l'elenco dei modelli, aspettando Ollama se è spento."""
        while True:
            try:
                self._emit(event="models", models=client.installed())
                return
            except Exception as e:
                self._emit(event="offline", text=f"Ollama non risponde: {e}")
                time.sleep(RETRY_SECONDS)

    def _note(self, model, thinking):
        try:
            caps = capabilities.detect(model)
            approximate = adapter.build(caps, thinking, "standard").approximate
        except Exception:
            approximate = False
        self._emit(event="note", model=model, thinking=thinking,
                   approximate=approximate)

    def _send(self, chat, model, text, thinking, length):
        buffer, last, finished = {}, time.monotonic(), False

        def flush():
            for kind, piece in buffer.items():
                self._emit(event="delta", chat=chat, kind=kind, text=piece)
            buffer.clear()

        try:
            pieces = self._chats.setdefault(chat, Chat()).ask(
                model, text, thinking, length, self._stop)
            for kind, piece in pieces:
                finished = finished or kind == "info"
                buffer[kind] = buffer.get(kind, "") + piece
                if time.monotonic() - last > FLUSH_SECONDS:
                    flush()
                    last = time.monotonic()
            if self._stop.is_set() and not finished:
                buffer["info"] = "Interrotta"
        except Exception as e:
            buffer["error"] = str(e) or type(e).__name__
        flush()
        self._answering.release()
        self._emit(event="done", chat=chat)
        self._report_gpu(model)

    def _report_gpu(self, model):
        try:
            self._emit(event="gpu", percent=client.gpu_percent(model))
        except Exception:
            self._emit(event="gpu", percent=None)

    def _pull(self, name):
        try:
            for line in client.pull(name):
                self._emit(event="task", text=line, active=True)
            text = f"{name} installato"
        except Exception as e:
            text = f"Download fallito: {e}"
        self._managed(text)

    def _remove(self, name):
        try:
            self._emit(event="task", text=f"Rimuovo {name}…", active=True)
            client.remove(name)
            text = f"{name} rimosso"
        except Exception as e:
            text = f"Rimozione fallita: {e}"
        self._managed(text)

    def _managed(self, text):
        """Chiude un download o una rimozione e aggiorna l'elenco."""
        capabilities.detect.cache_clear()
        try:
            self._emit(event="models", models=client.installed())
        except Exception as e:
            text = f"{text}. Elenco non aggiornato: {e}"
        self._managing.release()
        self._emit(event="task", text=text, active=False)


def main():
    # su Windows la codifica predefinita non è UTF-8
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    lock = threading.Lock()

    def emit(**event):
        with lock:
            print(json.dumps(event, ensure_ascii=False), flush=True)

    bridge = Bridge(emit)
    for line in sys.stdin:  # finisce quando l'interfaccia si chiude
        bridge.handle(json.loads(line))


if __name__ == "__main__":
    main()
