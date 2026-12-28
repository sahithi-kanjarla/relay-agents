"""The two five-agent examples: something goes wrong, and the agents recover."""

import asyncio

import pytest

from relay.brain import SAVED_ANSWERS, SAVED_SMALL, Brain
from relay.hard import HardJob
from relay.names import RIVERSIDE
from relay.services import Relay


SHORT, BROKEN = "it loaded 60", "our truck has broken down"


@pytest.mark.parametrize(
    ("case", "trouble", "saved"),
    [
        ("small", SHORT, None), ("small", SHORT, SAVED_SMALL),
        ("breakdown", BROKEN, None), ("breakdown", BROKEN, SAVED_ANSWERS),
    ],
)
def test_the_shelter_notices_the_trouble_and_still_gets_every_kit(case, trouble, saved):
    relay = Relay(brain=Brain(saved_path=saved))
    job = HardJob(relay, case=case)
    asyncio.run(job.run())
    checks = [s for s in relay.store.steps() if s.kind == "check" and s.who == RIVERSIDE]
    assert any(trouble in step.data["happened"] for step in checks)
    assert job.outcome == f"{RIVERSIDE} got 120 of 120 kits"
    if saved:  # the recorded runs were made by AI alone
        sources = [s.source for s in relay.store.steps() if s.kind == "decision"]
        assert sources == ["saved AI answer"] * 18
