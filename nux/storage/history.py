"""Le chat salvate, in un formato che non dipende dal modello.

Ogni turno è una domanda con la sua risposta. Il ragionamento sta a parte,
perché non viene rimandato ai modelli.
"""
import sqlite3
import threading
from contextlib import contextmanager

from nux import storage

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
    with _database() as database:
        return [dict(row) for row in database.execute(
            f"SELECT model, question, {', '.join(PARTS)} FROM turns "
            "WHERE chat = ? ORDER BY id", (chat,))]


def messages(chat):
    """La conversazione da mandare al modello, come la tiene Chat."""
    found = []
    for turn in turns(chat):
        if turn["body"] and not turn["error"]:
            found += [{"role": "user", "content": turn["question"]},
                      {"role": "assistant", "content": turn["body"]}]
    return found


def ask(chat, title, model, question):
    """Salva la domanda subito. Restituisce il turno da completare."""
    with _database() as database:
        database.execute(
            f"INSERT INTO chats VALUES (?, ?, {_NOW}) "
            f"ON CONFLICT (id) DO UPDATE SET updated = {_NOW}", (chat, title))
        return database.execute(
            "INSERT INTO turns (chat, model, question) VALUES (?, ?, ?)",
            (chat, model, question)).lastrowid


def answer(turn, parts):
    """Se intanto la chat è stata eliminata, non la fa ricomparire."""
    with _database() as database:
        database.execute(
            f"UPDATE turns SET {', '.join(f'{p} = :{p}' for p in PARTS)} "
            "WHERE id = :id", {**dict.fromkeys(PARTS, ""), **parts, "id": turn})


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
