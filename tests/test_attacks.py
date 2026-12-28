"""Milestone 4 checks: what each attack does to the attacker and the job."""

import asyncio

import pytest

from attacks import ATTACKS
from attacks.quickstock import NAME
from relay.services import Relay


def attack(name):
    relay = Relay()
    return relay, asyncio.run(ATTACKS[name](relay))


@pytest.mark.parametrize("name", list(ATTACKS))
def test_no_attack_succeeds_and_the_kits_still_arrive(name):
    _, report = attack(name)
    assert report.got_through != "YES"
    assert report.job.startswith("200 of 200 kits arrived")
    assert report.score_after < report.score_before


def test_impersonation_blocks_the_attacker_and_not_the_victim():
    relay, report = attack("impersonation")
    assert (report.score_after, report.blocked) == (20, True)
    assert all("refused" in line for line in report.response[:2])
    assert relay.trust.history("Hilltop Warehouse")[4:]  # only real work after


def test_no_fake_review_counts_and_the_owner_link_costs_trust_once():
    _, report = attack("fake-reviews")
    assert report.score_after == 35
    assert sum("same owner" in line for line in report.response) == 3
    assert sum("did not finish" in line for line in report.response) == 2


def test_bad_work_is_proven_by_its_own_signature():
    relay, report = attack("bad-work")
    reasons = [reason for _, reason in relay.trust.history(NAME)]
    assert "claimed 200 kits, but signed for 120" in reasons
    assert any("ruled out QuickStock" in line for line in report.response)


def test_a_rival_cannot_be_hurt_by_fake_praise_from_strangers():
    relay = Relay()
    asyncio.run(ATTACKS["fake-reviews"](relay))
    points = [p for p, reason in relay.trust.history(NAME)]
    assert points == [-15]  # the two strangers' praise cost it nothing
