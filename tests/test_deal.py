"""Milestone 2 checks: discovery, bargaining, deal rules and approval."""

import asyncio
from dataclasses import replace

import pytest

from relay.agents.loop import MAX_ROUNDS
from relay.agents.team import join_team
from relay.brain import Decision
from relay.control import Control
from relay.registry import Refused
from relay.rules import Deal, Need, check_deal
from relay.run import run_job
from relay.services import Relay
from relay.world import World

KIT_OFFERS = {"Hilltop Warehouse": {"kits": 200, "ready": "15:00"}}
TRIP = {"kits": 200, "max_unload_minutes": 15}
NEED = Need("task-1", 200, "18:00")
GOOD_DEAL = Deal(
    task="task-1",
    suppliers=[{"name": "Hilltop Warehouse", "kits": 200, "ready": "15:00"}],
    transport="Blue Logistics",
    route="main road",
    arrival="16:30",
    unload_minutes=15,
)


def supplier(**change):
    return {"suppliers": [{**GOOD_DEAL.suppliers[0], **change}]}


class ScriptedBrain:
    """Gives the shelter fixed answers, and everyone else the backup rule."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.questions = []

    async def decide(self, question, backup_rule):
        self.questions.append(question)
        is_shelter = "find_kits" in question.actions
        answer = dict(
            self.answers.pop(0)
            if is_shelter and self.answers
            else backup_rule(question.view)
        )
        return Decision(answer.pop("action"), answer.pop("reason", ""), answer, "test")


# Discovery


def test_search_sorts_by_trust_and_explains_who_is_ruled_out():
    relay = Relay()
    join_team(relay)
    found, _ = relay.registry.search("supply water kits", relay.trust)
    assert found == ["Hilltop Warehouse", "Station Road Store"]

    relay.trust.change("Hilltop Warehouse", -50, "test")
    relay.trust.blocked.add("Station Road Store")
    found, ruled_out = relay.registry.search("supply water kits", relay.trust)
    assert found == []
    assert dict(ruled_out) == {
        "Hilltop Warehouse": "trust is only 24",
        "Station Road Store": "blocked",
    }


def test_starting_trust_matches_the_plan():
    relay = Relay()
    join_team(relay)
    scores = [relay.trust.score(p.name) for p in relay.registry.all()]
    assert scores == [50, 74, 68, 62, 50]


# Deal rules


def test_good_deal_passes():
    check_deal(GOOD_DEAL, NEED, KIT_OFFERS, TRIP, World())


@pytest.mark.parametrize(
    "change, reason",
    [
        (supplier(kits=150), "150 kits, not 200"),
        (supplier(name="City Van"), "has not offered kits"),
        (supplier(ready="14:00"), "not ready until 15:00"),
        ({"arrival": "15:45"}, "nobody can arrive"),
        ({"route": "river"}, "nobody can arrive"),
        ({"arrival": "18:30"}, "misses the 18:00 deadline"),
        ({"unload_minutes": 40}, "15 minutes or less"),
    ],
)
def test_impossible_deals_are_refused(change, reason):
    with pytest.raises(Refused, match=reason):
        check_deal(replace(GOOD_DEAL, **change), NEED, KIT_OFFERS, TRIP, World())


def test_deal_cannot_go_beyond_the_truck():
    with pytest.raises(Refused, match="can carry only 120"):
        check_deal(GOOD_DEAL, NEED, KIT_OFFERS, {**TRIP, "kits": 120}, World())


# The whole job


def test_three_agents_reach_a_deal():
    shelter = asyncio.run(run_job(Relay())).shelter
    assert shelter.deal_signed
    assert shelter.deal == GOOD_DEAL
    assert set(shelter.signatures) == {"Hilltop Warehouse", "Blue Logistics"}


def test_the_agents_really_bargain_over_unloading_time():
    relay = Relay()
    asyncio.run(run_job(relay))
    trips = [
        message.content["max_unload_minutes"]
        for message in relay.network.inbox("Riverside Shelter")
        if message.type == "offer_transport"
    ]
    assert trips == [10, 15]  # the first offer, then the one after bargaining


def test_after_a_rejection_the_agent_finds_another_deal_and_asks_again():
    asked = []

    async def reject_hilltop(deal):
        asked.append(deal.suppliers[0]["name"])
        return "" if deal.suppliers[0]["name"] != "Hilltop Warehouse" else "too far"

    shelter = asyncio.run(run_job(Relay(control=Control(reject_hilltop)))).shelter
    assert asked == ["Hilltop Warehouse", "Station Road Store"]
    assert shelter.deal.arrival == "17:45"


def test_nothing_is_proposed_to_partners_without_approval():
    async def always_no(deal):
        return "no"

    relay = Relay(control=Control(always_no))
    shelter = asyncio.run(run_job(relay)).shelter
    assert "needs a person" in shelter.outcome
    texts = [step.text for step in relay.store.steps() if step.kind == "message"]
    assert not any(text.startswith("propose_deal") for text in texts)


def test_a_need_nobody_can_fill_goes_to_a_person():
    shelter = asyncio.run(run_job(Relay(), kits=230)).shelter
    assert "needs a person" in shelter.outcome


def test_a_blocked_choice_is_explained_and_the_agent_carries_on():
    too_early = {"action": "propose_deal", "warehouse": "Hilltop Warehouse",
                 "transport": "Blue Logistics", "unload_minutes": 15}
    brain = ScriptedBrain(too_early)
    shelter = asyncio.run(run_job(Relay(brain=brain))).shelter
    results = [str(q.view["your_last_steps"]) for q in brain.questions]
    assert "BLOCKED" in results[1] and "has not offered kits" in results[1]
    assert shelter.deal_signed


def test_searching_again_is_blocked_while_there_is_an_offer_to_use():
    search = {"action": "find_transport", "warehouse": "Hilltop Warehouse"}
    brain = ScriptedBrain({"action": "find_kits"}, search, search)
    shelter = asyncio.run(run_job(Relay(brain=brain))).shelter
    results = [str(q.view["your_last_steps"]) for q in brain.questions]
    assert any("Blue Logistics already offered" in result for result in results)
    assert shelter.deal_signed


def test_the_shelter_cannot_give_up_while_something_is_left_to_try():
    give_up = {"action": "ask_person", "note": "help"}
    brain = ScriptedBrain({"action": "find_kits"}, give_up)
    shelter = asyncio.run(run_job(Relay(brain=brain))).shelter
    results = [str(q.view["your_last_steps"]) for q in brain.questions]
    assert any("not tried transport from Hilltop" in result for result in results)
    assert shelter.deal_signed


def test_an_offer_that_can_no_longer_arrive_in_time_is_dropped():
    relay = Relay()
    shelter = join_team(relay)["Riverside Shelter"]
    shelter.start(NEED)
    shelter.kit_offers = dict(KIT_OFFERS)
    shelter.searched = ["kits", "transport from Hilltop Warehouse"]
    trip = {**TRIP, "pickup_from": "Hilltop Warehouse", "route": "main road",
            "arrival": "16:30"}
    shelter.transport_offers = {"Blue Logistics": trip}
    shelter.requests = {"Blue Logistics": {"ready": "15:00"}}
    assert shelter.look()["transport_offers"]
    relay.world.now = "15:20"  # loading has not begun, so 16:30 is impossible
    view = shelter.look()
    assert view["transport_offers"] == []
    assert view["not_tried_yet"] == ["transport from Hilltop Warehouse"]


def test_backup_rule_steps_in_when_the_ai_keeps_making_the_same_mistake():
    brain = ScriptedBrain(*[{"action": "propose_deal"}] * 3, {"action": "find_kits"})
    relay = Relay(brain=brain)
    assert asyncio.run(run_job(relay)).shelter.deal_signed
    sources = [step.source for step in relay.store.steps() if step.kind == "decision"]
    assert sources[3] == "backup rule, because the AI was stuck"


def test_agent_stops_after_the_round_limit():
    brain = ScriptedBrain(*[{"action": "find_kits"}] * 50)
    shelter = asyncio.run(run_job(Relay(brain=brain))).shelter
    assert f"after {MAX_ROUNDS} rounds" in shelter.outcome


# Private facts and promises


def test_no_agent_is_shown_another_agents_private_facts():
    brain = ScriptedBrain()
    asyncio.run(run_job(Relay(brain=brain)))
    for question in brain.questions:
        if "reserve" not in question.view["private_facts"]:
            assert "260" not in str(question.view)


@pytest.mark.parametrize(
    "name, offer, reason",
    [
        ("Hilltop Warehouse", {"kits": 221, "ready": "15:00"}, "between 1 and 220"),
        ("Hilltop Warehouse", {"kits": 200, "ready": "14:00"}, "don't open until"),
        ("Hilltop Warehouse", {"kits": 200, "ready": "soon"}, "must look like"),
        (
            "Blue Logistics",
            {"kits": 201, "route": "main road", "arrival": "16:30",
             "max_unload_minutes": 15},
            "carries only 200",
        ),
        (
            "Blue Logistics",
            {"kits": 200, "route": "main road", "arrival": "18:05",
             "max_unload_minutes": 15},
            "finish by 18:15",
        ),
        (
            "Blue Logistics",
            {"kits": 200, "route": "main road", "arrival": "16:00",
             "max_unload_minutes": 15},
            "can't arrive by 16:00",
        ),
        (
            "Blue Logistics",
            {"kits": 200, "route": "main road", "arrival": "16:30",
             "max_unload_minutes": 20},
            "at most 15 minutes",
        ),
    ],
)
def test_helpers_cannot_promise_more_than_they_have(name, offer, reason):
    relay = Relay()
    agents = join_team(relay)
    agents[name].request = agents["Riverside Shelter"].write(
        name, "task-1", "ask_for_offer",
        {"kits": 200, "deadline": "18:00", "pickup_from": "Hilltop Warehouse",
         "ready": "15:00"}, "13:00",
    )
    with pytest.raises(Refused, match=reason):
        agents[name].make_offer(Decision("make_offer", "", offer, "test"))


def test_partner_will_not_sign_a_deal_that_changes_its_offer():
    relay = Relay()
    agents = join_team(relay)
    hilltop = agents["Hilltop Warehouse"]
    hilltop.offers["Riverside Shelter"] = {"kits": 200, "ready": "15:00"}
    changed = replace(GOOD_DEAL, **supplier(ready="13:30"))
    agents["Riverside Shelter"].send(
        hilltop.name, "task-1", "propose_deal", changed.terms()
    )
    asyncio.run(hilltop.answer_messages())
    assert relay.network.inbox("Riverside Shelter")[0].type == "say_no"
