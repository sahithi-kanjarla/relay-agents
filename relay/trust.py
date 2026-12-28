"""Trust scores and reviews. Every change is kept with its reason."""

from collections.abc import Callable

START = 50
LOWEST_FOR_WORK = 30  # agents below this are not found by discovery

# How many points each thing is worth. Change the numbers here.
ON_TIME = 6  # right quantity, on time
LATE = -5  # right quantity, but late
LOADED_SHORT = -10  # fewer kits than the deal, but honest about it
BACKED_OUT = -10  # broke a signed deal
FALSE_CLAIM = -25  # claimed more than its own signed slip shows
BLAMED = -10  # a person decided it was responsible in a dispute
IMPERSONATION = -30  # used another agent's name; also blocked
SELF_REVIEW = -15  # praised by its own owner's other agents
REVIEW = 1  # a real review, up or down


class Trust:
    def __init__(self):
        self._changes: dict[str, list[tuple[int, str]]] = {}
        self._jobs_together: dict[tuple[str, str], int] = {}
        self._reviews: set[tuple[str, str, str]] = set()
        self._finished: dict[str, set[str]] = {}  # task: agents that took part
        self.blocked: set[str] = set()
        self.on_change: Callable[[str, int, str], None] | None = None

    def change(self, name: str, points: int, reason: str) -> None:
        self._changes.setdefault(name, []).append((points, reason))
        if self.on_change:
            self.on_change(name, points, reason)

    def score(self, name: str) -> int:
        score = START
        for points, _ in self._changes.get(name, []):
            score = max(0, min(100, score + points))
        return score

    def history(self, name: str) -> list[tuple[int, str]]:
        """Why the score is what it is."""
        return list(self._changes.get(name, []))

    def reward(self, name: str, partner: str, reason: str) -> None:
        """Good work earns full points, then half, then nothing with one partner.

        So two friends can't build trust by working together again and again.
        """
        times = self._jobs_together.get((name, partner), 0)
        self._jobs_together[(name, partner)] = times + 1
        points = [ON_TIME, ON_TIME // 2, 0][min(times, 2)]
        self.change(name, points, reason)

    def finish(self, task: str, agents: list[str]) -> None:
        """Remember who took part, because only they may review each other."""
        self._finished.setdefault(task, set()).update(agents)

    def review(
        self, task: str, reviewer: str, about: str, good: bool, same_owner: bool
    ) -> str:
        """Count a real review. Otherwise return why it was rejected."""
        if same_owner:
            reason = "praised by its own owner's other agents"
            caught = (SELF_REVIEW, reason) in self.history(about)
            if good and not caught:
                self.change(about, SELF_REVIEW, reason)
            return f"{reviewer} and {about} have the same owner"
        took_part = self._finished.get(task, set())
        if reviewer not in took_part or about not in took_part:
            return f"{reviewer} did not finish a delivery with {about}"
        if (task, reviewer, about) in self._reviews:
            return f"{reviewer} already reviewed {about} for this delivery"
        self._reviews.add((task, reviewer, about))
        self.change(about, REVIEW if good else -REVIEW, f"review from {reviewer}")
        return ""
