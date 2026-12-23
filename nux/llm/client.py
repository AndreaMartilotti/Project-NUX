"""Unico punto del progetto che parla con Ollama."""
import ollama

NUM_CTX = 8192


def list_models():
    return [m.model for m in ollama.list().models]


def stream_chat(model, messages):
    for chunk in ollama.chat(model=model, messages=messages, stream=True,
                             think=False, options={"num_ctx": NUM_CTX}):
        if chunk.message.content:
            yield chunk.message.content


def gpu_percent(model):
    for m in ollama.ps().models:
        if m.model == model and m.size:
            return round(100 * (m.size_vram or 0) / m.size)
    return None
