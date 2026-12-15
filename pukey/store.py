import json
import sqlite3
from pathlib import Path

from .model import State
from .strategy import OUTCOMES, analyze


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS decisions (
                id INTEGER PRIMARY KEY,
                created TEXT DEFAULT CURRENT_TIMESTAMP,
                snapshot TEXT NOT NULL,
                outcome TEXT
            )
        """)
        self.db.execute("CREATE TABLE IF NOT EXISTS hint (id INTEGER PRIMARY KEY, text TEXT)")

    def close(self):
        self.db.close()

    def set_hint(self, text: str | None):
        if text is not None:
            text = " ".join(text.split())
            if not 1 <= len(text) <= 64:
                raise ValueError("提示需要 1 至 64 个字符")
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO hint VALUES (1, ?)", (text,))

    def hint(self):
        row = self.db.execute("SELECT text FROM hint WHERE id = 1").fetchone()
        return row[0] if row else None

    def publish(self, state: State, policy: str) -> dict:
        snapshot = json.dumps(
            {"state": state.to_dict(), "policy": policy, "advice": analyze(state, policy)},
            ensure_ascii=False,
        )
        with self.db:
            row_id = self.db.execute(
                "INSERT INTO decisions(snapshot) VALUES (?)", (snapshot,)
            ).lastrowid
            self.db.execute("UPDATE hint SET text = NULL WHERE id = 1")
        return self.history(1, row_id)[0]

    def history(self, limit: int, before_or_at: int | None = None) -> list[dict]:
        rows = self.db.execute(
            """
            SELECT id, created, snapshot, outcome FROM decisions
            WHERE id <= ? ORDER BY id DESC LIMIT ?
        """,
            (before_or_at if before_or_at is not None else 2**63 - 1, limit),
        )
        return [
            {"id": n, "created_utc": created, **json.loads(snapshot), "outcome": result}
            for n, created, snapshot, result in rows
        ]

    def latest(self) -> dict | None:
        rows = self.history(1)
        return rows[0] if rows else None

    def finish(self, row_id: int, outcome: str) -> None:
        if outcome not in OUTCOMES:
            raise ValueError("无效回合结果")
        with self.db:
            rows = self.db.execute(
                """
                UPDATE decisions SET outcome = ?
                WHERE id = ? AND (outcome IS NULL OR outcome = ?)
            """,
                (outcome, row_id, outcome),
            )
            if not rows.rowcount:
                raise ValueError("记录不存在或已登记其他结果")
