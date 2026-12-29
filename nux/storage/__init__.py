"""I dati di Nux, salvati sul PC fuori dalla cartella del progetto."""
import os
from pathlib import Path


def folder():
    """Fuori dalla cartella del progetto, così non finisce su git."""
    chosen = os.environ.get("NUX_DATA")
    if chosen:
        return Path(chosen)
    return Path(os.environ.get("APPDATA") or Path.home() / ".config") / "Nux"
