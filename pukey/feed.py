"""Small cross-process ring of public frames for the local viewer."""

import json
import socket
import sqlite3
import time
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / ".local" / "panel.sqlite"
_writer = ContextVar("panel_writer", default=None)


def connect():
    PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(PATH, timeout=1)
    # The rolling display is disposable. Completed battles have their own archive.
    if db.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
        db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    db.execute("CREATE TABLE IF NOT EXISTS frames(id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS listeners(port INTEGER PRIMARY KEY, expires REAL)")
    return db


@contextmanager
def publisher():
    """Reuse a writer for a CLI session, closing its handles on exit."""
    active = _writer.get()
    if active is not None and active[0] == PATH:
        yield active[1]
        return
    with closing(connect()) as db:
        token = _writer.set((PATH, db))
        try:
            yield db
        finally:
            _writer.reset(token)


@contextmanager
def subscribe():
    """A datagram signals a committed write. All actual data stays in SQLite."""
    with closing(connect()) as db, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as signal:
        signal.bind(("127.0.0.1", 0))
        port = signal.getsockname()[1]
        with db:
            db.execute("DELETE FROM listeners WHERE expires < ?", (time.time(),))
        renew(db, signal)
        try:
            yield db, signal
        finally:
            with db:
                db.execute("DELETE FROM listeners WHERE port=?", (port,))


def renew(db, signal):
    with db:
        db.execute(
            "INSERT OR REPLACE INTO listeners VALUES(?,?)",
            (signal.getsockname()[1], time.time() + 300),
        )


def emit(frame):
    if frame.get("mode", "fair") != "fair" or frame["state"].get("mode", "fair") != "fair":
        raise ValueError("图谱不接受作弊数据")
    frame = {**frame, "published_ms": time.time_ns() / 1_000_000}
    frame.pop("id", None)
    payload = json.dumps(frame, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    with publisher() as db:
        with db:
            uid = db.execute("INSERT INTO frames(payload) VALUES(?)", (payload,)).lastrowid
            db.execute("DELETE FROM frames WHERE id<=?", (uid - 400,))
            ports = db.execute(
                "SELECT port FROM listeners WHERE expires>?", (time.time(),)
            ).fetchall()
        if ports:
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                    for (port,) in ports:
                        sock.sendto(b"1", ("127.0.0.1", port))
            except OSError:
                pass  # A missed wakeup is recovered by the subscriber.
    return {**frame, "id": uid}


def payloads(db, after, limit=400):
    return db.execute(
        "SELECT id,payload FROM frames WHERE id>? ORDER BY id DESC LIMIT ?", (after, limit)
    ).fetchall()[::-1]


def frames(after=0, *, db=None, limit=400):
    if db is None:
        with closing(connect()) as conn:
            return frames(after, db=conn, limit=limit)
    return [{**json.loads(p), "id": i} for i, p in payloads(db, after, limit)]
