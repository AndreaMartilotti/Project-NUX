"""Il profilo di chi usa Nux, salvato sul PC e valido per tutti i modelli."""
import json
import os
from pathlib import Path

# caratteri massimi: il profilo occupa contesto in ogni richiesta
LIMITS = {"name": 60, "job": 100, "preferences": 1000}


def _path():
    """Fuori dalla cartella del progetto, così non finisce su git."""
    folder = os.environ.get("NUX_DATA")
    if not folder:
        folder = Path(os.environ.get("APPDATA") or Path.home() / ".config") / "Nux"
    return Path(folder) / "profile.json"


def _clean(values):
    return {key: str(values.get(key) or "").strip()[:limit]
            for key, limit in LIMITS.items()}


def load():
    try:
        values = json.loads(_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        values = {}
    if not isinstance(values, dict):
        raise ValueError("il file non contiene un profilo")
    return _clean(values)


def save(**values):
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # si sostituisce il file solo quando il nuovo è completo
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(_clean(values), ensure_ascii=False, indent=2),
                         encoding="utf-8")
    temporary.replace(path)


def erase():
    _path().unlink(missing_ok=True)
    _path().with_suffix(".tmp").unlink(missing_ok=True)


def prompt(profile):
    """Il profilo come istruzione per il modello, vuota se non c'è nulla."""
    parts = []
    if profile["name"]:
        parts.append(f"Nome dell'utente: {profile['name']}.")
    if profile["job"]:
        parts.append(f"Impiego dell'utente: {profile['job']}.")
    if parts:
        parts.append("Usa questi dati solo quando servono alla risposta.")
    if profile["preferences"]:
        parts.append("Preferenze dell'utente sulle risposte: "
                     f"{profile['preferences']}")
    return "\n".join(parts)
