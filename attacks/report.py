"""What every attack reports. It is filled in from what really happened."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Report:
    title: str
    tried: list[str]
    response: list[str]
    score_before: int
    score_after: int
    blocked: bool
    got_through: str  # "no", or how far the attack got
    still_possible: str  # what this defence does not stop
    job: str  # how the shelter's job ended

    def text(self) -> str:
        lines = [f"ATTACK: {self.title}", "", "What the bad agent tried"]
        lines += [f"  - {line}" for line in self.tried]
        lines += ["", "How Relay responded"]
        lines += [f"  - {line}" for line in self.response]
        after = f"{self.score_after}{', and blocked' if self.blocked else ''}"
        lines += [
            "",
            f"Its trust score:  {self.score_before} -> {after}",
            f"Got through?      {self.got_through}",
            f"The shelter's job: {self.job}",
            "",
            f"What this does not stop: {self.still_possible}",
        ]
        return "\n".join(lines)
