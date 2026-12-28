"""Handover slips, and what they prove about who kept their promise.

At each handover the two sides count together and both sign the same number.
A slip is trusted only because both signatures were checked by the network.
"""

from dataclasses import dataclass, field

from relay import trust
from relay.agents.loop import LoopAgent
from relay.rules import Deal
from relay.trust import Trust
from relay.world import minutes


@dataclass
class Record:
    """What was signed and claimed during one delivery."""

    loaded: dict[str, int] = field(default_factory=dict)  # warehouse: signed count
    claimed: dict[str, int] = field(default_factory=dict)  # warehouse: its own report
    delivered: int | None = None  # signed count at the shelter
    arrived: str = ""


def count_together(
    kind: str, giver: LoopAgent, taker: LoopAgent, task: str, kits: int
) -> int | None:
    """Both sides count and sign. No slip (None) if their numbers differ."""
    giver_count, taker_count = giver.count(kits), taker.count(kits)
    if giver_count != taker_count:
        why = f"no slip: {giver_count} or {taker_count} kits?"
        giver.note("slip", f"{why} {giver.name} and {taker.name} disagree")
        return None
    slip = {"kind": kind, "from": giver.name, "to": taker.name, "kits": giver_count}
    giver.send(taker.name, task, f"sign_{kind}_slip", slip)
    taker.send(giver.name, task, f"sign_{kind}_slip", slip)
    return giver_count


def judge_loading(name: str, promised: int, record: Record, scores: Trust) -> str:
    """Lower trust at once if a warehouse's own signature proves it fell short.

    Returns what went wrong, or "" if it loaded everything it promised.
    """
    loaded = record.loaded[name]
    claimed = record.claimed[name]
    if claimed > loaded:
        problem = f"claimed {claimed} kits, but signed for {loaded}"
        scores.change(name, trust.FALSE_CLAIM, problem)
    elif loaded < promised:
        problem = f"loaded {loaded} of {promised} kits and said so"
        scores.change(name, trust.LOADED_SHORT, problem)
    else:
        problem = ""
    return problem


def judge_delivery(deal: Deal, record: Record, shelter: str, scores: Trust) -> str:
    """Raise or lower trust after delivery, but only if nothing is disputed.

    Returns what is disputed, so a person can decide, or "" if all is clear.
    """
    total_loaded = sum(record.loaded.values())
    if record.delivered is None:
        return "the two sides did not agree on a count"
    if record.delivered != total_loaded:
        return (
            f"{total_loaded} kits were signed for at loading "
            f"but {record.delivered} at delivery"
        )

    for supplier in deal.suppliers:
        name = supplier["name"]
        if record.loaded[name] == supplier["kits"] == record.claimed[name]:
            scores.reward(name, shelter, f"loaded all {supplier['kits']} kits")
    if minutes(record.arrived) <= minutes(deal.arrival):
        why = f"delivered all {record.delivered} loaded kits on time"
        scores.reward(deal.transport, shelter, why)
    else:
        why = f"arrived at {record.arrived}, not {deal.arrival}"
        scores.change(deal.transport, trust.LATE, why)
    return ""
