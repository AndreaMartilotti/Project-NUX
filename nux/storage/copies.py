"""Le copie dei file creati che si aprono con altri programmi.

Sono di sola lettura: chi le modifica deve salvarle altrove, così eliminare la
chat non cancella il suo lavoro.
"""
import os
import shutil
import stat
import subprocess
import sys

from nux import storage


def _folder(file=""):
    return storage.folder() / "copies" / str(file)


def write(file, name, data):
    path = _folder(file) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():  # già aperta: il contenuto di un file non cambia mai
        return path
    path.write_bytes(data)
    path.chmod(stat.S_IREAD)
    return path


def launch(path):
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["xdg-open", path])


def reveal(path):
    if sys.platform == "win32":
        subprocess.Popen(f'explorer /select,"{path}"')
    else:
        subprocess.Popen(["xdg-open", path.parent])


def erase(file=""):
    """Senza file, le cancella tutte. Restituisce i nomi di quelle rimaste."""
    failed = []

    def retry(function, path, error):
        try:  # Windows non cancella i file di sola lettura
            os.chmod(path, stat.S_IWRITE)
            function(path)
        except OSError:
            if os.path.isfile(path):
                failed.append(os.path.basename(path))

    if _folder(file).exists():
        shutil.rmtree(_folder(file), onexc=retry)
    return failed
