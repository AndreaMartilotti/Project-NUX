"""Unico punto del progetto che parla con Ollama.

La libreria ollama si importa solo quando serve: è lenta da caricare, e
all'avvio farebbe aspettare le chat salvate.
"""
import tempfile
import time
from functools import lru_cache
from pathlib import Path

UNLOAD_SECONDS = 10  # attesa massima perché un modello lasci la memoria
POLL_SECONDS = 0.05  # ogni quanto si controlla se l'utente ha premuto Ferma


@lru_cache
def _quick():
    """Per le richieste brevi: se Ollama è bloccato, l'app non resta in attesa."""
    import ollama
    return ollama.Client(timeout=5)


def installed():
    """I modelli installati con le informazioni utili per gestirli."""
    return [{"name": m.model, "size": int(m.size or 0),
             "parameters": (m.details and m.details.parameter_size) or "",
             "quantization": (m.details and m.details.quantization_level) or ""}
            for m in _quick().list().models]


def show(model):
    return _quick().show(model)


def _chunks(request, stop):
    """Legge la risposta e chiude la connessione appena stop è attivo.

    Così Ferma agisce anche mentre il modello si carica, prima del primo pezzo.
    """
    import asyncio

    import ollama
    loop = asyncio.new_event_loop()
    connection = ollama.AsyncClient()
    stream = task = None
    try:
        stream = loop.run_until_complete(connection.chat(stream=True, **request))
        while not stop.is_set():
            task = task or loop.create_task(anext(stream, None))
            loop.run_until_complete(asyncio.wait({task}, timeout=POLL_SECONDS))
            if task.done():
                chunk, task = task.result(), None
                if chunk is None:
                    return
                yield chunk
    finally:
        if task:
            task.cancel()
            loop.run_until_complete(asyncio.wait({task}))
        if stream:
            loop.run_until_complete(stream.aclose())
        loop.run_until_complete(connection.close())
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.close()


def stream_chat(model, messages, think, stop, context, most=-1):
    """context: token in tutto; most: token della risposta, -1 senza limite."""
    request = {"model": model, "messages": messages, "think": think,
               "options": {"num_ctx": context, "num_predict": most}}
    answered = False
    for chunk in _chunks(request, stop):
        if chunk.message.thinking:
            yield "thought", chunk.message.thinking
        if chunk.message.content:
            answered = True
            yield "body", chunk.message.content
        if most > 0 and chunk.done and chunk.done_reason == "length":
            yield "cut", ""  # serviva più spazio di quello concesso
        if most < 0 and chunk.done and (chunk.done_reason == "length" or not answered):
            # avviso per l'utente: non fa parte della risposta del modello
            yield "notice", ("\n\n**Risposta incompleta: lo spazio è finito, "
                             "probabilmente nel ragionamento. Abbassalo e riprova.**")
        if chunk.done and chunk.eval_duration:
            speed = chunk.eval_count / (chunk.eval_duration / 1e9)
            seconds = (chunk.total_duration or 0) / 1e9
            yield "info", (f"{chunk.eval_count} token, {seconds:.1f} s, "
                           f"{speed:.0f} token/s")


def add_file(digest, content):
    """Consegna a Ollama un file di un modello, che così non lo scarica."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "file"
        path.write_bytes(content)
        if _quick().create_blob(path) != digest:
            raise ValueError("il file scaricato non è quello atteso")


def pull(name):
    """Scarica un modello e descrive l'avanzamento con frasi per l'utente."""
    import ollama
    done, total = {}, {}  # byte per ogni parte del modello
    try:
        for p in ollama.pull(name, stream=True):
            if p.total:
                total[p.digest] = p.total
                done[p.digest] = p.completed or 0
                percent = 100 * sum(done.values()) // sum(total.values())
                yield f"Scarico {name}: {percent}%"
            elif (p.status or "").startswith("verifying"):
                yield "Verifico il download…"
    except ollama.ResponseError as e:
        if "file does not exist" in e.error:
            raise LookupError("modello non trovato, controlla il nome") from e
        if "no Location header" in e.error:
            raise RuntimeError("Ollama non riesce a scaricare uno dei file di "
                               "questo modello, provane un altro") from e
        raise


def _loaded():
    return [m.model for m in _quick().ps().models]


def _unload(name):
    _quick().generate(model=name, keep_alive=0)
    end = time.monotonic() + UNLOAD_SECONDS
    while name in _loaded() and time.monotonic() < end:
        time.sleep(POLL_SECONDS)


def unload_all():
    """Toglie i modelli dalla memoria, con le conversazioni che contengono.

    Restituisce i modelli rimasti.
    """
    try:
        names = _loaded()
    except ConnectionError:  # Ollama è spento: non c'è niente in memoria
        return []
    for name in names:
        _unload(name)
    return _loaded()


def remove(name):
    """Elimina un modello dal disco, togliendolo prima dalla memoria."""
    if name in _loaded():  # Windows non elimina i file ancora in uso
        _unload(name)
    import ollama
    ollama.delete(name)


def usage(model):
    """Memoria usata da un modello caricato: byte e percentuale in GPU."""
    for m in _quick().ps().models:
        if m.model == model and m.size:
            return int(m.size), round(100 * (m.size_vram or 0) / m.size)
    return 0, None
