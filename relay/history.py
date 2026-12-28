"""Keep finished runs, so a person can open them again later."""

import json
import sqlite3

MOST_RUNS = 30


class History:
    def __init__(self, path: str):
        self._db = sqlite3.connect(path)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS runs "
            "(id INTEGER PRIMARY KEY, finished, request, outcome, job)"
        )

    def add(self, finished: str, request: str, job: dict) -> None:
        self._db.execute(
            "INSERT INTO runs (finished, request, outcome, job) VALUES (?, ?, ?, ?)",
            (finished, request, job["outcome"], json.dumps(job)),
        )
        self._db.execute(
            "DELETE FROM runs WHERE id NOT IN "
            "(SELECT id FROM runs ORDER BY id DESC LIMIT ?)",
            (MOST_RUNS,),
        )
        self._db.commit()

    def all(self) -> list[dict]:
        rows = self._db.execute(
            "SELECT id, finished, request, outcome FROM runs ORDER BY id DESC"
        )
        names = ("id", "finished", "request", "outcome")
        return [dict(zip(names, row, strict=True)) for row in rows]

    def find(self, id: int) -> dict | None:
        row = self._db.execute("SELECT job FROM runs WHERE id = ?", (id,)).fetchone()
        return json.loads(row[0]) if row else None
