"""Checks for planning, checking, re-planning and memory, and the low-trust case."""

import asyncio

import pytest

from relay.brain import (
    SAVED_ANSWERS, Action, BadAnswer, Brain, Question, _answer_format, _checked_plan, _prompt,
)
from relay.hard import HardJob
from relay.names import HILLTOP, RIVERSIDE, STATION_ROAD
from relay.services import Relay
from tests.test_server import job_when, with_page


def run_low_trust(relay=None, prepare=lambda job: None):
    relay = relay or Relay()
    job = HardJob(relay, case="low-trust")
    prepare(job)
    asyncio.run(asyncio.wait_for(job.run(), timeout=20))
    return job, relay.store.steps()


def test_the_shelter_splits_then_recovers_the_missing_kits():
    job, steps = run_low_trust()
    trips = [(trip["warehouse"], trip["kits"]) for trip in job.trips_now()]
    assert sorted(trips) == [(HILLTOP, 40), (HILLTOP, 100), (STATION_ROAD, 100)]
    assert job.shelters[0].kits_here == 200
    check = next(s for s in steps if s.kind == "check" and s.who == RIVERSIDE)
    assert not check.data["ok"] and STATION_ROAD in check.text
    after = steps[steps.index(check) :]
    replan = next(s for s in after if s.kind == "plan" and s.who == RIVERSIDE)
    assert replan.what == "new plan" and "60 of 100" in replan.data["because"]


def test_if_nobody_can_help_it_sends_what_there_is_and_asks_a_person():
    def little_stock(job):
        job.agents[HILLTOP].private.update(stock=140, spoiled=0)  # 100 to give

    job, _ = run_low_trust(prepare=little_stock)
    shelter = job.shelters[0]
    assert shelter.kits_here == 160 and shelter.stopped


def test_relying_on_one_warehouse_also_goes_wrong_and_recovers(monkeypatch):
    monkeypatch.setattr("relay.agents.hard_shelter.LOW_TRUST", 0)
    job, _ = run_low_trust()
    promised = [trip["kits"] for trip in job.trips_now()]
    assert promised[0] == 200 and len(promised) > 1
    assert job.shelters[0].kits_here == 200


def test_every_plan_has_options_a_choice_and_a_reason():
    _, steps = run_low_trust()
    plans = [step for step in steps if step.kind == "plan"]
    assert len({step.who for step in plans}) >= 5  # not only the shelter plans
    for step in plans:
        assert 2 <= len(step.data["options"]) <= 3
        assert 1 <= step.data["chosen"] <= len(step.data["options"])
        assert step.why and step.data["if_it_fails"]


def test_memory_reaches_the_next_decision():
    seen = []

    class Watcher(Brain):
        async def decide(self, question, backup_rule):
            seen.append(question)
            return await super().decide(question, backup_rule)

    run_low_trust(Relay(brain=Watcher()))
    shelter = [q for q in seen if "kits_still_to_arrange" in q.view]
    assert "it loaded 70" in shelter[0].view["what_you_learned"][0]
    assert any("it loaded 60" in text for text in shelter[-1].view["what_you_learned"])


def test_a_warehouse_corrects_its_count_after_finding_spoiled_kits():
    job, _ = run_low_trust()
    assert job.agents[STATION_ROAD].private["stock"] == 0


def test_only_questions_that_need_a_plan_ask_for_one():
    actions = {"wait": Action("do nothing", {})}
    plain, planned = Question("r", actions, {}), Question("r", actions, {}, plan=True)
    assert "plan" not in _prompt(plain)
    fields = _answer_format(planned)["json_schema"]["schema"]["required"]
    assert fields == ["plan", "reason", "choice"]


@pytest.mark.parametrize("options, chosen", [(1, 1), (4, 1), (2, 3), (2, 0)])
def test_a_plan_without_a_real_choice_is_refused(options, chosen):
    with pytest.raises(BadAnswer):
        _checked_plan({"options": [{}] * options, "chosen": chosen})


def test_low_trust_case_through_the_server():
    async def scenario(page):
        await page.post("/api/start", json={"mode": "low-trust"})
        while True:
            job = await job_when(
                page, lambda j: j["question"] or j["phase"] == "finished"
            )
            if job["phase"] == "finished":
                break
            await page.post("/api/deal", json={"approved": True})
            await asyncio.sleep(0.005)
        assert job["kits_here"] == 200
        assert {"plan", "check", "memory"} <= {step["kind"] for step in job["steps"]}

    with_page(scenario)


def test_the_recorded_live_run_still_plays_back():
    """If this fails, a prompt or name changed, so a new live run must be recorded."""
    relay = Relay(brain=Brain(saved_path=SAVED_ANSWERS))
    job, steps = run_low_trust(relay)
    sources = [step.source for step in steps if step.kind == "decision"]
    assert sources.count("saved AI answer") == 28
    assert job.shelters[0].kits_here == 200


def test_a_plan_that_is_not_a_sentence_is_refused():
    good = {"goal": "get every kit", "chosen": 1, "options": [
        {"plan": "ask both warehouses"}, {"plan": "ask only Hilltop"},
    ]}
    assert _checked_plan(good) == good
    for broken in (", ", '{"plan": 1, "why": "it is best"}'):
        with pytest.raises(BadAnswer):
            _checked_plan({**good, "options": [{"plan": broken}, good["options"][0]]})
