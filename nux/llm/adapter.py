"""Traduce le scelte dell'utente nella richiesta adatta al modello."""
from dataclasses import dataclass

THINKING = ["off", "low", "medium", "high"]
LENGTH = {
    "short": "Rispondi nel modo più breve possibile, senza premesse.",
    "standard": "",
    "long": "Rispondi in modo dettagliato e completo, con spiegazioni ed esempi.",
}
EFFORT = {"low": "Ragiona brevemente.", "high": "Ragiona a fondo e ricontrolla."}


@dataclass
class Request:
    think: object
    system: str
    approximate: bool = False


def build(caps, thinking, length):
    hints = [LENGTH[length]]
    if caps.levels:  # non si può spegnere del tutto
        think = "low" if thinking == "off" else thinking
        approximate = thinking == "off"
    elif caps.thinking:  # solo acceso o spento
        think = thinking != "off"
        hints.append(EFFORT.get(thinking, ""))
        approximate = thinking in EFFORT
    else:
        think = None
        approximate = thinking != "off"
        if approximate:
            hints.append("Ragiona passo passo prima di rispondere.")
    return Request(think, " ".join(h for h in hints if h), approximate)
