"""The stores as a release makes them, for the later ones to be tried on: run it with that release's code, once it is out.

    PYTHONPATH=<its tree>/src python tests/stores/make.py tests/stores/<release>

Its own classes make the files; every table gets a few rows, made up from its columns. One .sql a store, in <release>/."""
from __future__ import annotations

import inspect
import importlib
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

OPENS = {  # the store -> what opens it: a class of the services, and what it is given besides the path
    "requests": ("portal.requests:RequestStore",), "invites": ("portal.invites:InviteStore",),
    "projects": ("portal.projects:ProjectStore",), "devices": ("portal.devices:DeviceStore", "a secret"),
    "apps": ("portal.apps:Store",), "blog": ("portal.blog:Blog", None), "shelf": ("portal.shelf:Shelf", SimpleNamespace(apps=()), None), "vault": ("portal.vault:Registry",), "calendar": ("portal.calendar:Store",), "mail": ("portal.mail:Store",),
    "auth": ("refhandbook.remote:SQLiteOAuthProvider",), "agent-keys": ("refhandbook.agents.keys:KeyStore",),
    "board": ("refhandbook.board:Board",), "reports": ("refhandbook.reports:Reports",),
    "push": ("portal.notices:opened",),
    "acts": ("refhandbook.acts:Acts",), "acting": ("portal.acting:Choices", {})}
SAME_FILE = {"reports": "board"}
VALUES = {"TEXT": lambda i: f"글 {i}", "INTEGER": lambda i: i, "REAL": lambda i: i + 0.5, "BLOB": lambda i: bytes([i])}


def open_(name: str, folder: Path):  # noqa: ANN201
    where, *more = OPENS[name]
    module, _, cls = where.partition(":")
    make, path = getattr(importlib.import_module(module), cls), folder / f"{SAME_FILE.get(name, name)}.db"
    if "cfg" in inspect.signature(make).parameters:  # it names its own file in the data directory
        return make(SimpleNamespace(data_dir=folder, public_url="https://site.test"))
    made = make(str(path), *more)
    if hasattr(made, "_open"):  # one that makes its file only when it first has something to keep
        made._open(create=True)
    return made


def fill(db: sqlite3.Connection, rows: int = 3) -> None:
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        columns = db.execute(f'PRAGMA table_info("{table}")').fetchall()
        for i in range(1, rows + 1):
            db.execute(f'INSERT INTO "{table}" VALUES ({",".join("?" * len(columns))})', [VALUES[c[2]](i) for c in columns])
    db.commit()


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        for name in OPENS:
            try:
                open_(name, Path(d))
            except ModuleNotFoundError as e:
                print(f"{name}: not in this release ({e.name})")
        for file in sorted(Path(d).glob("*.db")):
            with closing(sqlite3.connect(file)) as db:
                fill(db)
                number = db.execute("PRAGMA user_version").fetchone()[0]  # a dump leaves it out
                (out / f"{file.stem}.sql").write_text("\n".join([*db.iterdump(), *([f"PRAGMA user_version = {number};"] if number else [])]) + "\n")
                print(file.stem)
