"""Milestone 1 checks: who may join, and which messages get through."""

from dataclasses import replace

import pytest

from relay.agents.base import Agent, Owner
from relay.agents.team import WAREHOUSE, join_team
from relay.registry import Refused
from relay.services import Relay

SHELTER_NAME = "Riverside Shelter"


@pytest.fixture
def relay():
    return Relay()


@pytest.fixture
def network(relay):
    return relay.network


@pytest.fixture
def hilltop(relay):
    return join_team(relay)["Hilltop Warehouse"]


def offer(agent, receiver=SHELTER_NAME, type="offer_kits"):
    return agent.write(receiver, "task-1", type, {"kits": 200}, "13:00")


def refuse(network, message, reason):
    before = network.inbox(SHELTER_NAME)
    with pytest.raises(Refused, match=reason):
        network.send(message)
    assert network.inbox(SHELTER_NAME) == before


def test_five_agents_join(network, hilltop):
    assert len(network.registry.all()) == 5


def test_genuine_message_is_delivered(network, hilltop):
    message = offer(hilltop)
    hilltop.post(message)
    assert network.inbox(SHELTER_NAME) == [message]


@pytest.mark.parametrize(
    "change",
    [
        {"sender": "Station Road Store"},
        {"receiver": "City Van"},
        {"task": "task-2"},
        {"type": "bargain"},
        {"content": {"kits": 2000}},
        {"time": "14:00"},
        {"number": "another-number"},
        {"signature": ""},
        {"signature": "nonsense"},
    ],
)
def test_changing_any_part_is_refused(network, hilltop, change):
    refuse(network, replace(offer(hilltop), **change), "signature does not match")


def test_copied_message_is_refused(network, hilltop):
    message = offer(hilltop)
    hilltop.post(message)
    refuse(network, message, "already sent")


def test_a_changed_copy_does_not_block_the_real_message(network, hilltop):
    message = offer(hilltop)
    refuse(network, replace(message, content={"kits": 1}), "signature")
    hilltop.post(message)


def test_using_another_agents_name_is_refused(network, hilltop):
    faker = Agent("Hilltop Warehouse", Owner("Hilltop Relief Trust"), **WAREHOUSE)
    refuse(network, offer(faker), "signature does not match")


def test_action_without_permission_is_refused(network, hilltop):
    refuse(network, offer(hilltop, type="offer_transport"), "not allowed")


def test_stranger_and_unknown_receiver_are_refused(network, hilltop):
    stranger = Agent("New Store", Owner("Someone"), **WAREHOUSE)
    refuse(network, offer(stranger), "New Store has not joined")
    refuse(network, offer(hilltop, receiver="Nobody"), "Nobody has not joined")


def test_name_can_only_be_used_once(network, hilltop):
    owner = Owner("Someone")
    faker = Agent("Hilltop Warehouse", owner, **WAREHOUSE)
    with pytest.raises(Refused, match="already taken"):
        network.registry.join(faker.profile, owner.sign_profile(faker.profile))


def test_owner_name_cannot_be_borrowed(network, hilltop):
    faker_owner = Owner("Hilltop Relief Trust")
    agent = Agent("New Store", faker_owner, **WAREHOUSE)
    with pytest.raises(Refused, match="not the key of the owner"):
        network.registry.join(
            agent.profile, faker_owner.sign_profile(agent.profile)
        )


def test_profile_changed_after_signing_is_refused(network):
    owner = Owner("Someone")
    agent = Agent("New Store", owner, **WAREHOUSE)
    signature = owner.sign_profile(agent.profile)
    changed = replace(agent.profile, permissions=("offer_transport",))
    with pytest.raises(Refused, match="did not sign"):
        network.registry.join(changed, signature)


def test_connecting_needs_the_agents_own_key(network, hilltop):
    faker = Agent("Hilltop Warehouse", Owner("Someone"), **WAREHOUSE)
    with pytest.raises(Refused, match="not Hilltop Warehouse's key"):
        faker.connect(network)


def test_even_a_real_message_needs_a_connection(network, hilltop):
    refuse(network, offer(hilltop), "connect to Relay")
