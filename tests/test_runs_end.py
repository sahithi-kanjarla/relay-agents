"""Even if the AI is stubborn, a run must end: with the kits, or by asking a person."""

import asyncio

import pytest

from relay.agents.hard_shelter import HardShelter
from relay.brain import Brain, Decision
from relay.hard import HardJob
from relay.names import HILLTOP, RIVERSIDE, STATION_ROAD
from relay.services import Relay


class StubbornBrain(Brain):
    """Its shelter always wants to search for kits. The others use the backup rule."""

    async def decide(self, question, backup):
        if question.role == HardShelter.role:
            return Decision("find_kits", "let us ask again", {}, "live AI")
        return await super().decide(question, backup)


def run(case: str, prepare=lambda job: None) -> HardJob:
    job = HardJob(Relay(brain=StubbornBrain()), case=case)
    prepare(job)
    asyncio.run(asyncio.wait_for(job.run(), timeout=20))
    return job


def decisions(job: HardJob) -> list:
    steps = job.relay.store.steps()
    return [s for s in steps if s.who == RIVERSIDE and s.kind == "decision"]


@pytest.mark.parametrize("case", ["small", "breakdown", "hard", "low-trust"])
def test_a_shelter_that_repeats_itself_does_not_run_on(case):
    job = run(case)
    assert job.phase == "finished"
    for shelter in job.shelters:
        assert shelter.stopped or shelter.kits_here == shelter.goal
    in_a_row = most = 0
    for step in decisions(job):
        in_a_row = in_a_row + 1 if step.what == "find_kits" else 0
        most = max(most, in_a_row)
    assert most <= 3  # two searches, one refused, and then the backup rule steps in


def test_a_stuck_shelter_asks_a_person_when_nobody_can_help():
    def no_kits_anywhere(job):
        for name in (HILLTOP, STATION_ROAD):
            asyncio.run(job.agents[name].lose_kits(1000, "all kits are spoiled"))

    job = run("small", no_kits_anywhere)
    assert "needs a person" in job.outcome


def test_a_shelter_stops_at_its_deadline():
    def too_late(job):
        job.relay.world.now = "18:00"

    job = run("small", too_late)
    assert "the deadline 18:00 has passed" in job.outcome
    assert decisions(job) == []
