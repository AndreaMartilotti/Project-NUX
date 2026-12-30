"""Quanto testo può leggere un modello in una volta senza uscire dalla GPU."""
from nux.core import hardware

SMALL = 16_384  # basta alle chat normali e si carica in fretta
STEPS = (SMALL, 32_768, 65_536, 131_072)  # oltre, i modelli piccoli si perdono
_used = {}  # cambiare contesto ricarica il modello: non si torna indietro


def limit(caps, size, gpu):
    """Il contesto più grande possibile per un modello che pesa size byte."""
    most = min(caps.context or SMALL, STEPS[-1])
    if gpu and size and caps.token_bytes:
        free = gpu - hardware.estimate(size, context=0)
        most = min(most, max(int(free / caps.token_bytes) // 1024 * 1024, SMALL))
    else:
        most = min(most, SMALL)
    return most


def answer_space(most):
    """Il posto da lasciare a ragionamento e risposta."""
    return 8192 if most >= 2 * SMALL else 4096


def choose(model, tokens, most):
    """Il contesto più piccolo che basta, mai minore di quello già in uso."""
    need = max(tokens + answer_space(most), _used.get(model, 0))
    _used[model] = next((step for step in STEPS if need <= step <= most), most)
    return _used[model]
