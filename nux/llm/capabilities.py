"""Cosa sa fare un modello. Unico file che può distinguere tra modelli."""
from dataclasses import dataclass
from functools import lru_cache

from nux.llm import client


@dataclass(frozen=True)
class Capabilities:
    thinking: bool = False
    levels: bool = False
    tools: bool = False
    images: bool = False
    context: int = 0  # token che il modello può leggere al massimo
    token_bytes: int = 0  # memoria di ogni token del contesto, 0 se non si sa


@lru_cache
def detect(model):
    info = client.show(model)
    caps = info.capabilities or []
    family = (info.details.family or "") if info.details else ""
    return Capabilities("thinking" in caps, family == "gptoss", "tools" in caps,
                        "vision" in caps, *_context(info.modelinfo or {}))


def _context(info):
    """Lunghezza massima e memoria per token, dai dati del modello."""
    family = info.get("general.architecture", "")

    def value(name, default=0):
        found = info.get(f"{family}.{name}")
        if isinstance(found, list):  # un valore per strato: si conta il maggiore
            found = max(found, default=0)
        return found or default

    heads = value("attention.head_count")
    if not heads:
        return value("context_length"), 0
    width = value("embedding_length") // heads
    layers = value("block_count")
    # alcuni modelli tengono in memoria tutto il testo solo in uno strato su n
    layers = -(-layers // value("full_attention_interval", 1))
    memory = (layers * value("attention.head_count_kv", heads) * 2  # 16 bit
              * (value("attention.key_length", width)
                 + value("attention.value_length", width)))
    return value("context_length"), memory
