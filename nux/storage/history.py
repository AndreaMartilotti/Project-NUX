"""Le chat salvate, in un formato che non dipende dal modello.

Ogni turno è una domanda con la sua risposta. Il ragionamento sta a parte,
perché non viene rimandato ai modelli. Degli allegati si salva solo quello che
se ne è letto, mai il file originale.
"""
import sqlite3
import threading
from contextlib import contextmanager

from nux import storage
from nux.core.attachments import Attachment
from nux.core.chat import Turn
from nux.core.creation import Created

PARTS = ("thought", "body", "notice", "info", "error")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY,
    chat INTEGER NOT NULL REFERENCES chats ON DELETE CASCADE,
    model TEXT NOT NULL,
    question TEXT NOT NULL,
    thought TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    notice TEXT NOT NULL DEFAULT '',
    info TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS turns_chat ON turns (chat);
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY,
    turn INTEGER NOT NULL REFERENCES turns ON DELETE CASCADE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    size INTEGER NOT NULL,
    text TEXT NOT NULL,
    tokens INTEGER NOT NULL,
    note TEXT NOT NULL,
    preview TEXT NOT NULL,
    digest TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS files_turn ON files (turn);
CREATE TABLE IF NOT EXISTS pictures (
    id INTEGER PRIMARY KEY,
    file INTEGER NOT NULL REFERENCES files ON DELETE CASCADE,
    data BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS pictures_file ON pictures (file);
CREATE TABLE IF NOT EXISTS created (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    turn INTEGER NOT NULL REFERENCES turns ON DELETE CASCADE,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    content TEXT NOT NULL,
    source INTEGER NOT NULL,
    undone INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS created_turn ON created (turn);
"""
_NOW = "strftime('%Y-%m-%d %H:%M:%f', 'now')"
_lock = threading.Lock()  # una sola connessione per volta


def _path():
    return storage.folder() / "chats.db"


@contextmanager
def _database():
    with _lock:
        _path().parent.mkdir(parents=True, exist_ok=True)
        database = sqlite3.connect(_path())
        try:
            database.row_factory = sqlite3.Row
            database.execute("PRAGMA foreign_keys = ON")
            # i testi eliminati si sovrascrivono, invece di restare nel file
            database.execute("PRAGMA secure_delete = ON")
            database.executescript(_SCHEMA)
            with database:
                yield database
        finally:
            database.close()


def chats():
    """Dalla più recente."""
    with _database() as database:
        return [dict(row) for row in database.execute(
            "SELECT id, title FROM chats ORDER BY updated DESC")]


def turns(chat):
    """Le domande e le risposte da mostrare, con i dati degli allegati."""
    with _database() as database:
        found = [dict(row) for row in database.execute(
            f"SELECT id, model, question, {', '.join(PARTS)} FROM turns "
            "WHERE chat = ? ORDER BY id", (chat,))]
        for turn in found:
            turn["files"] = [dict(row) for row in database.execute(
                "SELECT name, kind, size, note, preview FROM files "
                "WHERE turn = ? ORDER BY id", (turn["id"],))]
            made = _created(database, "turn", turn.pop("id"))
            turn["created"] = made and {**made.event(), "undone": made.undone}
        return found


def conversation(chat):
    """I turni riusciti, come li tiene Chat per mandarli al modello."""
    with _database() as database:
        found = [Turn(row["question"], _files(database, row["id"]), row["body"],
                      _created(database, "turn", row["id"]))
                 for row in database.execute(
                     "SELECT id, question, body FROM turns WHERE chat = ? "
                     "AND error = '' ORDER BY id", (chat,)).fetchall()]
        return [turn for turn in found
                if (not turn.created.undone if turn.created else turn.answer)]


def _created(database, column, value):
    row = database.execute("SELECT id, kind, name, content, source, undone "
                           f"FROM created WHERE {column} = ?", (value,)).fetchone()
    return row and Created(**{**dict(row), "undone": bool(row["undone"])})


def created(file):
    """Un file creato, oppure None."""
    with _database() as database:
        return _created(database, "id", file)


def created_in(chat):
    with _database() as database:
        return [file for file, in database.execute(
            "SELECT created.id FROM created JOIN turns ON turns.id = turn "
            "WHERE chat = ?", (chat,))]


def create(turn, file):
    """Salva un file e ne restituisce l'id, mai riusato."""
    with _database() as database:
        return database.execute(
            "INSERT INTO created (turn, kind, name, content, source) "
            "VALUES (?, ?, ?, ?, ?)",
            (turn, file.kind, file.name, file.content, file.source)).lastrowid


def undo(file):
    with _database() as database:
        database.execute("UPDATE created SET undone = 1 WHERE id = ?", (file,))


def _files(database, turn):
    found = []
    for row in database.execute(
            "SELECT * FROM files WHERE turn = ? ORDER BY id", (turn,)).fetchall():
        values = dict(row)
        del values["turn"]
        images = [data for data, in database.execute(
            "SELECT data FROM pictures WHERE file = ? ORDER BY id",
            (values.pop("id"),))]
        found.append(Attachment(**values, images=images))
    return found


def ask(chat, title, model, question, files=()):
    """Salva la domanda subito. Restituisce il turno da completare."""
    with _database() as database:
        database.execute(
            f"INSERT INTO chats VALUES (?, ?, {_NOW}) "
            f"ON CONFLICT (id) DO UPDATE SET updated = {_NOW}", (chat, title))
        turn = database.execute(
            "INSERT INTO turns (chat, model, question) VALUES (?, ?, ?)",
            (chat, model, question)).lastrowid
        for file in files:
            saved = database.execute(
                "INSERT INTO files (turn, name, kind, size, text, tokens, note, "
                "preview) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (turn, file.name, file.kind, file.size, file.text, file.tokens,
                 file.note, file.preview)).lastrowid
            database.executemany("INSERT INTO pictures (file, data) VALUES (?, ?)",
                                 [(saved, data) for data in file.images])
        return turn


def answer(turn, parts):
    """Se intanto la chat è stata eliminata, non la fa ricomparire."""
    with _database() as database:
        database.execute(
            f"UPDATE turns SET {', '.join(f'{p} = :{p}' for p in PARTS)} "
            "WHERE id = :id", {**dict.fromkeys(PARTS, ""), **parts, "id": turn})


def digests(turn, files):
    """Salva gli appunti presi sui documenti lunghi di un turno."""
    with _database() as database:
        rows = database.execute("SELECT id FROM files WHERE turn = ? ORDER BY id",
                                (turn,)).fetchall()
        database.executemany("UPDATE files SET digest = ? WHERE id = ?",
                             [(file.digest, row["id"])
                              for file, row in zip(files, rows)])


def rename(chat, title):
    with _database() as database:
        database.execute("UPDATE chats SET title = ? WHERE id = ?", (title, chat))


def delete(chat):
    with _database() as database:
        database.execute("DELETE FROM chats WHERE id = ?", (chat,))


def erase():
    with _lock:
        for suffix in ("", "-journal", "-wal", "-shm"):
            _path().with_name(_path().name + suffix).unlink(missing_ok=True)
