"""Cosa sa fare un modello. Unico file che può distinguere tra modelli."""
from dataclasses import dataclass
from functools import lru_cache

from nux.llm import client


@dataclass(frozen=True)
class Capabilities:
    thinking: bool = False
    levels: bool = False
    tools: bool = False


@lru_cache
def detect(model):
    info = client.show(model)
    caps = info.capabilities or []
    family = (info.details.family or "") if info.details else ""
    return Capabilities("thinking" in caps, family == "gptoss", "tools" in caps)
