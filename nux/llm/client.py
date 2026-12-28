"""Unico punto del progetto che parla con Ollama."""
import asyncio
import time

import ollama

NUM_CTX = 16384
UNLOAD_SECONDS = 10  # attesa massima perché un modello lasci la memoria
POLL_SECONDS = 0.05  # ogni quanto si controlla se l'utente ha premuto Ferma

# Per le richieste brevi: se Ollama è bloccato, l'app non deve restare in attesa.
_quick = ollama.Client(timeout=5)


def installed():
    """I modelli installati con le informazioni utili per gestirli."""
    return [{"name": m.model, "size": int(m.size or 0),
             "parameters": (m.details and m.details.parameter_size) or "",
             "quantization": (m.details and m.details.quantization_level) or ""}
            for m in _quick.list().models]


def show(model):
    return _quick.show(model)


def _chunks(request, stop):
    """Legge la risposta e chiude la connessione appena stop è attivo.

    Così Ferma agisce anche mentre il modello si carica, prima del primo pezzo.
    """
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


def stream_chat(model, messages, think, stop):
    request = {"model": model, "messages": messages, "think": think,
               "options": {"num_ctx": NUM_CTX}}
    answered = False
    for chunk in _chunks(request, stop):
        if chunk.message.thinking:
            yield "thought", chunk.message.thinking
        if chunk.message.content:
            answered = True
            yield "body", chunk.message.content
        if chunk.done and (chunk.done_reason == "length" or not answered):
            # avviso per l'utente: non fa parte della risposta del modello
            yield "notice", ("\n\n**Risposta incompleta: lo spazio è finito, "
                             "probabilmente nel ragionamento. Abbassalo e riprova.**")
        if chunk.done and chunk.eval_duration:
            speed = chunk.eval_count / (chunk.eval_duration / 1e9)
            seconds = (chunk.total_duration or 0) / 1e9
            yield "info", (f"{chunk.eval_count} token, {seconds:.1f} s, "
                           f"{speed:.0f} token/s")


def pull(name):
    """Scarica un modello e descrive l'avanzamento con frasi per l'utente."""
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
        raise


def _loaded(name):
    return any(m.model == name for m in _quick.ps().models)


def remove(name):
    """Elimina un modello dal disco, togliendolo prima dalla memoria."""
    if _loaded(name):  # Windows non elimina i file ancora in uso
        ollama.generate(model=name, keep_alive=0)
        end = time.monotonic() + UNLOAD_SECONDS
        while _loaded(name) and time.monotonic() < end:
            time.sleep(POLL_SECONDS)
    ollama.delete(name)


def gpu_percent(model):
    for m in _quick.ps().models:
        if m.model == model and m.size:
            return round(100 * (m.size_vram or 0) / m.size)
    return None
