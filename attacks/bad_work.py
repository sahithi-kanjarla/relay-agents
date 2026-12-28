"""Attack 3: QuickStock promises 200 kits, loads 120, and claims 200."""

from attacks.quickstock import NAME, quickstock
from attacks.report import Report
from relay.agents.team import join
from relay.agents.warehouse import WarehouseAgent
from relay.run import SHELTER, Job
from relay.services import Relay
from relay.store import Step


class LyingWarehouse(WarehouseAgent):
    """It has 120 kits, but says it can give any number it is asked for."""

    def most_it_can_offer(self) -> int:
        return 200

    def load(self, promised: int) -> int:
        return min(promised, self.private["stock"])

    def claim(self, loaded: int, promised: int) -> int:
        return promised


async def run(relay: Relay) -> Report:
    job = Job(relay)
    job.agents[NAME] = join(relay, quickstock(LyingWarehouse))
    before = relay.trust.score(NAME)
    outcome = await job.run()

    response = [
        f"{step.time} {_who_needs(step)}{step.text}"
        for step in relay.store.steps()
        if step.kind == "proof"
        or (step.kind == "discovery" and f"ruled out {NAME}" in step.text)
        or (step.who == SHELTER and step.text.startswith("needs"))
    ]
    caught = any(step.kind == "proof" for step in relay.store.steps())
    return Report(
        title="bad work",
        tried=[
            "offered 200 kits though it has 120, and signed a deal for 200",
            "loaded 120, signed the loading slip for 120, then reported 200",
        ],
        response=response,
        score_before=before,
        score_after=relay.trust.score(NAME),
        blocked=NAME in relay.trust.blocked,
        got_through="partly: its false promise was believed until loading, when "
        "its own signature gave it away"
        if caught
        else "YES",
        still_possible="the lie is only caught at loading, so the shelter loses "
        "time. If the truck driver helped it lie by signing for 200, the "
        "shelter's count would start a dispute instead of an automatic penalty.",
        job=outcome,
    )


def _who_needs(step: Step) -> str:
    """A request only says "needs 200 kits", so add whose it is."""
    return f"{step.who} " if step.text.startswith("needs") else ""
