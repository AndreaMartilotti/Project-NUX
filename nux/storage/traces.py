"""Cancella i file che possono contenere tracce delle conversazioni.

I dati della finestra (WebView2) li cancella l'app al riavvio, perché mentre è
aperta sono in uso.
"""
import os
from pathlib import Path

# Rispetto ad AppData\\Local. I log di Ollama non contengono i testi, ma dicono
# quando e con quale modello si è chattato; i file di errore contengono pezzi
# di memoria, quindi anche testi.
PATTERNS = ("Ollama/server*.log", "Ollama/app*.log", "CrashDumps/nux*.dmp",
            "CrashDumps/ollama*.dmp", "CrashDumps/llama-server*.dmp")
PYTHON = "CrashDumps/python*.dmp"  # il nucleo, ma anche altri programmi


def _ours(path):
    """Il file di errore di Python contiene il comando con cui era partito."""
    return "nux.bridge".encode("utf-16-le") in path.read_bytes()


def _erase(path):
    try:
        path.unlink(missing_ok=True)
    except PermissionError:  # Ollama tiene aperto il suo log: lo si svuota
        with open(path, "r+b") as file:
            file.truncate(0)


def erase():
    """Restituisce i nomi dei file che non è stato possibile cancellare."""
    folder = os.environ.get("LOCALAPPDATA")
    if not folder:
        return []
    failed = []
    for pattern in (*PATTERNS, PYTHON):
        for path in Path(folder).glob(pattern):
            try:
                if pattern != PYTHON or _ours(path):
                    _erase(path)
            except OSError:
                failed.append(path.name)
    return failed
