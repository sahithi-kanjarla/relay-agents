"""Save every step in a SQLite file, so people can see what happened and why."""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Step:
    time: str
    who: str
    kind: str  # "decision", "message", "result" and so on
    text: str
    source: str = ""  # who decided: "live AI", "saved AI answer" or "backup rule"
    to: str = ""  # who a message went to
    what: str = ""  # one word for it, such as "bargain" or "sign_deal"
    why: str = ""  # the reason, in the agent's own words
    data: dict = field(default_factory=dict)  # the details, such as kits and times


class Store:
    def __init__(
        self, path: str = ":memory:", on_step: Callable[[Step], None] | None = None
    ):
        self._db = sqlite3.connect(path)
        self._on_step = on_step
        self._db.execute("DROP TABLE IF EXISTS steps")  # each run starts fresh
        self._db.execute("CREATE TABLE steps "
            "(time, who, kind, text, source, sent_to, what, why, data)")

    def add(self, step: Step) -> None:
        values = (*vars(step).values(),)
        row = (*values[:-1], json.dumps(step.data))  # details are kept as JSON text
        self._db.execute(f"INSERT INTO steps VALUES ({', '.join('?' * 9)})", row)
        self._db.commit()
        if self._on_step:
            self._on_step(step)

    def count(self) -> int:
        return self._db.execute("SELECT COUNT(*) FROM steps").fetchone()[0]

    def steps(self) -> list[Step]:
        rows = self._db.execute("SELECT * FROM steps ORDER BY rowid")
        return [Step(*row[:-1], json.loads(row[-1])) for row in rows]
