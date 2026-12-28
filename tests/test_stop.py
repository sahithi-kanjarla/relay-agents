"""Milestone 5 checks: stop really stops, and only a person can resume."""

import asyncio

import pytest

from relay.agents.team import join_team
from relay.brain import Brain
from relay.registry import Refused
from relay.run import Job
from relay.services import Relay

BLUE = "Blue Logistics"
SHELTER = "Riverside Shelter"


class SlowBrain(Brain):
    """An AI that is still thinking until the test lets it answer."""

    def __init__(self):
        super().__init__()
        self.thinking = asyncio.Event()
        self.may_answer = asyncio.Event()

    async def decide(self, question, backup_rule):
        self.thinking.set()
        await self.may_answer.wait()
        return await super().decide(question, backup_rule)


def test_stop_while_the_ai_is_thinking_throws_the_answer_away():
    async def scenario():
        relay = Relay(brain=SlowBrain())
        job = Job(relay)
        running = asyncio.create_task(job.run())
        await relay.brain.thinking.wait()
        relay.control.stop()
        relay.brain.may_answer.set()  # the answer arrives after stop
        await asyncio.sleep(0.2)
        kinds = [step.kind for step in relay.store.steps()]
        assert kinds == ["message", "stop"]  # its need, and nothing since
        assert relay.network.inbox("Hilltop Warehouse") == []
        assert relay.world.now == "13:00"

        relay.control.resume()
        assert (await running).startswith("200 of 200 kits arrived")

    asyncio.run(scenario())


def test_the_clock_and_the_truck_stand_still_while_stopped():
    async def scenario():
        relay = Relay()
        job = Job(relay, seconds_per_tick=0.002)
        running = asyncio.create_task(job.run())
        while job.phase != "driving":
            await asyncio.sleep(0.001)
        relay.control.stop()
        await asyncio.sleep(0.05)
        clock, steps = relay.world.now, len(relay.store.steps())
        await asyncio.sleep(0.2)
        assert (relay.world.now, len(relay.store.steps())) == (clock, steps)
        relay.control.resume()
        await running

    asyncio.run(scenario())


def test_a_stopped_agent_cannot_send_and_others_carry_on():
    relay = Relay()
    job = Job(relay)
    relay.control.stop(BLUE)
    outcome = asyncio.run(job.run())
    assert "needs a person" in outcome  # nobody else can carry 200 kits
    texts = [step.text for step in relay.store.steps()]
    assert f"ruled out {BLUE}: stopped by a person" in texts
    with pytest.raises(Refused, match="stopped by a person"):
        job.agents[BLUE].send(SHELTER, "task-1", "say_no", {"why": "test"})


def test_network_refuses_everyone_while_everything_is_stopped():
    relay = Relay()
    agents = join_team(relay)
    relay.control.stop()
    with pytest.raises(Refused, match="stopped by a person"):
        agents["Hilltop Warehouse"].send(SHELTER, "task-1", "say_no", {"why": "x"})


@pytest.mark.parametrize("phase, works", [("loading", True), ("driving", False)])
def test_a_surprise_is_too_late_once_the_truck_has_left(phase, works):
    async def scenario():
        job = Job(Relay(), seconds_per_tick=0.002)
        running = asyncio.create_task(job.run())
        while job.phase != phase:
            await asyncio.sleep(0.001)
        assert job.add_surprise("flood") == works
        assert (await running).startswith("200 of 200 kits arrived")
        assert bool(job.relay.world.closed_roads) == works

    asyncio.run(scenario())
