"""Ponte tra l'interfaccia desktop e il nucleo: una riga JSON per messaggio.

L'interfaccia scrive i comandi su stdin e legge gli eventi da stdout.
"""
import json
import sqlite3
import sys
import threading
import time

from nux.core import hardware
from nux.core.chat import Chat
from nux.llm import adapter, capabilities, catalog, client
from nux.storage import history, profile, traces

RETRY_SECONDS = 2  # attesa tra un tentativo e l'altro se Ollama è spento
STOP_SECONDS = 5  # attesa massima perché una risposta si interrompa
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
            self._store(history.delete, **request)
        elif command == "rename":
            self._store(history.rename, **request)
        elif command == "profile":  # senza thread: conta l'ultimo salvataggio
            self._save_profile(request)
        elif command == "send":
            if self._answering.acquire(blocking=False):
                self._stop.clear()
                self._start(self._send, request)
        elif command in ("pull", "remove"):
            if self._managing.acquire(blocking=False):
                self._start(getattr(self, f"_{command}"), request)
        elif command in ("connect", "open", "note", "search", "versions", "recommended",
                         "wipe"):
            self._start(getattr(self, f"_{command}"), request)
        else:
            raise ValueError(f"comando sconosciuto: {command}")

    def _start(self, task, request):
        threading.Thread(target=task, kwargs=request, daemon=True).start()

    def _wipe(self, profile_too):
        """Cancella le tracce delle conversazioni e dice che cosa è rimasto."""
        failed = []
        self._stop.set()
        if self._answering.acquire(timeout=STOP_SECONDS):
            self._answering.release()
        else:
            failed.append("la risposta in corso")
        self._chats.clear()
        try:
            history.erase()
        except OSError:
            failed.append("le chat salvate")
        try:
            failed += [f"{name} in memoria" for name in client.unload_all()]
        except Exception:
            failed.append("i modelli in memoria")
        failed += traces.erase()  # per ultimi i log: Ollama ci scrive ancora
        if profile_too:
            try:
                profile.erase()
            except OSError:
                failed.append("il profilo")
        self._emit(event="wiped", failed=failed)

    def _store(self, action, *args, **values):
        """Usa le chat salvate: se non si può, lo dice e la chat continua."""
        try:
            return action(*args, **values)
        except (OSError, sqlite3.Error) as e:
            self._emit(event="unsaved",
                       text=f"Non riesco a usare le chat salvate: {e}")

    def _open(self, chat):
        self._emit(event="turns", chat=chat,
                   turns=self._store(history.turns, chat) or [])

    def _show_profile(self):
        try:
            self._emit(event="profile", **profile.load(), error="")
        except (OSError, ValueError) as e:
            self._emit(event="profile", name="", job="", preferences="",
                       error=f"Non riesco a leggere il profilo: {e}")

    def _save_profile(self, values):
        try:
            profile.save(**values)
            error = ""
        except OSError as e:
            error = f"Non riesco a salvare il profilo: {e}"
        self._emit(event="profile_saved", error=error)

    def _connect(self):
        """Manda l'elenco dei modelli, aspettando Ollama se è spento."""
        self._show_profile()
        chats = self._store(history.chats)
        if chats is not None:
            self._emit(event="chats", chats=chats)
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

    def _recommended(self):
        self._emit(event="recommended", models=self._fitted(catalog.RECOMMENDED))

    def _search(self, text):
        """L'evento riporta text: una risposta in ritardo si riconosce."""
        try:
            self._emit(event="results", text=text, models=catalog.search(text),
                       error="")
        except Exception as e:
            self._emit(event="results", text=text, models=[], error=_hub(e))

    def _versions(self, model):
        try:
            versions, template = catalog.versions(model)
            self._emit(event="versions", model=model, template=template,
                       versions=self._fitted(versions), error="")
        except Exception as e:
            self._emit(event="versions", model=model, template=True,
                       versions=[], error=_hub(e))

    def _fitted(self, models):
        """Aggiunge la memoria necessaria e se il PC basta."""
        try:
            gpu, memory = hardware.gpu_memory(), hardware.ram()
        except OSError:
            gpu = memory = 0
        return [{**m, "memory": hardware.estimate(m["size"]),
                 "fit": hardware.fit(m["size"], gpu, memory)} for m in models]

    def _send(self, chat, title, model, text, thinking, length):
        buffer, last, finished = {}, time.monotonic(), False
        answer = {}  # la risposta intera, da salvare

        def flush():
            for kind, piece in buffer.items():
                self._emit(event="delta", chat=chat, kind=kind, text=piece)
                answer[kind] = answer.get(kind, "") + piece
            buffer.clear()

        conversation = self._chats.get(chat)
        if conversation is None:
            conversation = Chat(self._store(history.messages, chat) or [])
            self._chats[chat] = conversation
        turn = self._store(history.ask, chat, title, model, text)
        try:
            about = _about()
            pieces = conversation.ask(
                model, text, thinking, length, self._stop, about)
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
        if turn is not None:
            self._store(history.answer, turn, answer)
        self._answering.release()
        self._emit(event="done", chat=chat)
        self._report_gpu(model)

    def _report_gpu(self, model):
        try:
            memory, percent = client.usage(model)
        except Exception:
            memory, percent = 0, None
        self._emit(event="gpu", model=model, memory=memory, percent=percent)

    def _pull(self, name):
        try:
            self._add_licenses(name)
            for line in client.pull(name):
                self._emit(event="task", text=line, active=True)
            text = f"{name} installato"
        except Exception as e:
            text = f"Download fallito: {e}"
        self._managed(text)

    def _add_licenses(self, name):
        try:
            for digest, content in catalog.licenses(name):
                client.add_file(digest, content)
        except Exception:
            pass  # se serve davvero, l'errore lo dà il download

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


def _about():
    """Il profilo da dare al modello: se non si legge, la chat funziona lo stesso."""
    try:
        return profile.prompt(profile.load())
    except (OSError, ValueError):
        return ""


def _hub(error):
    """Un errore di Hugging Face, spiegato all'utente."""
    status = getattr(getattr(error, "response", None), "status_code", None)
    if status == 429:
        return "Troppe ricerche in poco tempo: riprova tra qualche minuto."
    if status:
        return f"Hugging Face ha risposto con l'errore {status}."
    return "Hugging Face non risponde: controlla la connessione a Internet."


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
