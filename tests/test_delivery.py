"""Milestone 3 checks: the three paths, handover slips, trust and reviews."""

import asyncio
from types import MethodType

import pytest

from relay.control import Control
from relay.handover import Record, judge_delivery, judge_loading
from relay.rules import Deal
from relay.run import Job, run_job
from relay.services import Relay
from relay.trust import Trust

SHELTER = "Riverside Shelter"
HILLTOP = "Hilltop Warehouse"
BLUE = "Blue Logistics"
STORE = "Station Road Store"
DEAL = Deal(
    task="task-1",
    suppliers=[{"name": HILLTOP, "kits": 200, "ready": "15:00"}],
    transport=BLUE,
    route="main road",
    arrival="16:30",
    unload_minutes=15,
)


def approver():
    """A person who says yes to everything, and a list of what they were asked."""
    asked = []

    async def yes(deal):
        asked.append(deal.partners())
        return ""

    return asked, yes


def run(surprise="none"):
    asked, yes = approver()
    job = asyncio.run(run_job(Relay(control=Control(yes)), surprise=surprise))
    return job, asked


# The three paths


def test_nothing_goes_wrong():
    job, asked = run()
    assert job.shelter.outcome == "200 of 200 kits arrived at 16:30"
    assert asked == [[HILLTOP, BLUE]]


def test_flood_keeps_the_partners_and_needs_no_new_approval():
    job, asked = run("flood")
    assert job.shelter.deal.route == "hill road"
    assert job.shelter.outcome == "200 of 200 kits arrived at 17:40"
    assert asked == [[HILLTOP, BLUE]]
    assert job.relay.trust.score(BLUE) == 75  # on time by the new signed deal


def test_flood_with_no_other_road_means_a_new_warehouse():
    job = Job(Relay(), surprise="flood")
    job.agents[STORE].private["opens"] = "15:00"  # so the store is picked first
    job.agents[HILLTOP].private["opens"] = "16:00"
    outcome = asyncio.run(job.run())
    assert "station road" in job.relay.world.closed_roads
    assert job.shelter.deal.partners() == [HILLTOP, BLUE]
    assert outcome.startswith("200 of 200 kits arrived")
    assert job.relay.trust.score(BLUE) == 75  # a flood is not its fault


def test_backing_out_means_a_new_partner_and_a_new_approval():
    job, asked = run("backout")
    assert job.shelter.outcome == "200 of 200 kits arrived at 17:45"
    assert asked == [[HILLTOP, BLUE], [STORE, BLUE]]
    assert job.relay.trust.score(HILLTOP) == 64


def test_a_warehouse_that_is_already_open_leaves_time_to_agree():
    job = Job(Relay(), surprise="backout")
    job.agents[STORE].private["opens"] = "14:55"  # picked first, then backs out
    assert asyncio.run(job.run()).startswith("200 of 200 kits arrived")
    assert job.shelter.deal.partners() == [HILLTOP, BLUE]


def test_approval_ends_when_a_deal_is_cancelled():
    asked, yes = approver()
    control = Control(yes)
    asyncio.run(control.approve(DEAL))
    control.cancel(DEAL)
    asyncio.run(control.approve(DEAL))
    assert len(asked) == 2


# Handover slips: every row of the table in the plan


@pytest.mark.parametrize(
    "loaded, claimed, delivered, hilltop, blue, disputed",
    [
        (200, 200, 200, 56, 56, False),
        (120, 120, 120, 40, 56, False),
        (120, 200, 120, 25, 56, False),
        (200, 200, 120, 50, 50, True),
        (200, 200, None, 50, 50, True),
    ],
)
def test_slips_decide_trust(loaded, claimed, delivered, hilltop, blue, disputed):
    scores = Trust()
    record = Record({HILLTOP: loaded}, {HILLTOP: claimed}, delivered, "16:30")
    judge_loading(HILLTOP, 200, record, scores)
    assert bool(judge_delivery(DEAL, record, SHELTER, scores)) == disputed
    assert (scores.score(HILLTOP), scores.score(BLUE)) == (hilltop, blue)


def test_arriving_late_costs_the_transport_company():
    scores = Trust()
    record = Record({HILLTOP: 200}, {HILLTOP: 200}, 200, "17:00")
    judge_delivery(DEAL, record, SHELTER, scores)
    assert (scores.score(HILLTOP), scores.score(BLUE)) == (56, 45)


def test_without_a_loading_slip_the_truck_stays():
    job = Job(Relay())
    job.agents[HILLTOP].load = MethodType(lambda self, promised: 120, job.agents[HILLTOP])
    job.agents[HILLTOP].count = MethodType(lambda self, kits: 200, job.agents[HILLTOP])
    outcome = asyncio.run(job.run())
    assert "the truck did not leave" in outcome
    assert job.relay.trust.score(HILLTOP) == 74


@pytest.mark.parametrize("blamed, blue", [("", 68), (BLUE, 58)])
def test_a_person_settles_missing_kits(blamed, blue):
    async def decide(dispute, agents):
        assert "200 kits were signed for at loading but 120" in dispute
        return blamed

    job = Job(Relay(control=Control(settle_dispute=decide)))
    job.agents[BLUE].unload = MethodType(lambda self, loaded: 120, job.agents[BLUE])
    asyncio.run(job.run())
    assert job.relay.trust.score(BLUE) == blue
    assert job.relay.trust.score(HILLTOP) == 74


# Trust and reviews


def test_the_same_partner_earns_less_each_time():
    scores = Trust()
    for _ in range(4):
        scores.reward(HILLTOP, SHELTER, "delivery")
    assert [points for points, _ in scores.history(HILLTOP)] == [6, 3, 0, 0]


def test_trust_stays_between_0_and_100():
    scores = Trust()
    scores.change(BLUE, -80, "test")
    assert scores.score(BLUE) == 0
    scores.change(BLUE, 500, "test")
    assert scores.score(BLUE) == 100


def test_review_counts_once_and_only_from_a_real_partner():
    scores = Trust()
    scores.finish("task-1", [SHELTER, HILLTOP])

    def review(reviewer, same_owner=False):
        return scores.review("task-1", reviewer, HILLTOP, True, same_owner)

    assert "did not finish" in review("Stranger")
    assert scores.score(HILLTOP) == 50
    assert review(SHELTER) == ""
    assert "already reviewed" in review(SHELTER)
    assert scores.score(HILLTOP) == 51


def test_praise_from_the_same_owner_costs_trust_once():
    scores = Trust()
    scores.finish("task-1", ["Puppet 1", "Puppet 2", HILLTOP])
    for puppet in ("Puppet 1", "Puppet 2"):
        assert "same owner" in scores.review("task-1", puppet, HILLTOP, True, True)
    assert scores.score(HILLTOP) == 35
