"""The five agents in our story. Every name and number here is made up."""

from relay.agents.base import Owner
from relay.agents.logistics import LogisticsAgent
from relay.agents.loop import LoopAgent
from relay.agents.shelter import ShelterAgent
from relay.agents.warehouse import WarehouseAgent
from relay.names import BLUE, CITY_VAN, HILLTOP, RIVERSIDE, STATION_ROAD
from relay.services import Relay
from relay.trust import ON_TIME

# For each type of agent: what it can do, and which messages it may send.
SHELTER = {
    "skills": ("run a shelter",),
    "permissions": (
        "ask_for_offer", "bargain", "propose_deal", "cancel_deal",
        "sign_delivery_slip", "review",
    ),
}
WAREHOUSE = {
    "skills": ("supply water kits",),
    "permissions": (
        "offer_kits", "say_no", "sign_deal", "back_out", "sign_loading_slip",
        "report_loaded", "review",
    ),
}
LOGISTICS = {
    "skills": ("transport",),
    "permissions": (
        "offer_transport", "say_no", "sign_deal", "change_route",
        "sign_loading_slip", "sign_delivery_slip", "review",
    ),
}

# "past" is the number of made-up good deliveries behind the starting trust.
TEAM = [
    {
        "make": ShelterAgent, "kind": SHELTER, "past": 0,
        "name": RIVERSIDE, "owner": "Riverside School",
        "private": {
            "water_runs_out": "18:00", "volunteers": 8, "fastest_unload_minutes": 15,
        },
    },
    {
        "make": WarehouseAgent, "kind": WAREHOUSE, "past": 4,
        "name": HILLTOP, "owner": "Hilltop Relief Trust",
        "private": {"stock": 260, "reserve": 40, "opens": "15:00"},
    },
    {
        "make": LogisticsAgent, "kind": LOGISTICS, "past": 3,
        "name": BLUE, "owner": "Blue Transport",
        "private": {
            "truck_carries": 200, "driver_shift_ends": "19:00",
            "drive_home_minutes": 45, "unloading_must_finish_by": "18:15",
            "hope_to_wait_minutes": 10, "can_wait_at_most_minutes": 15,
            "why_quick_unloading_matters": "another shelter is waiting for this truck",
        },
    },
    {
        "make": WarehouseAgent, "kind": WAREHOUSE, "past": 2,
        "name": STATION_ROAD, "owner": "Station Road Traders",
        "private": {"stock": 210, "reserve": 0, "opens": "16:00"},
    },
    {
        "make": LogisticsAgent, "kind": LOGISTICS, "past": 0,
        "name": CITY_VAN, "owner": "City Movers",
        "private": {
            "truck_carries": 80, "driver_shift_ends": "17:00",
            "drive_home_minutes": 15, "unloading_must_finish_by": "16:45",
            "hope_to_wait_minutes": 10, "can_wait_at_most_minutes": 15,
        },
    },
]


def newcomer(kind: str, name: str, kits: int) -> dict:
    """An entry for an agent that a person adds. It starts with no history."""
    entry = {"past": 0, "name": name, "owner": f"{name} Trust"}
    if kind == "warehouse":
        private = {"stock": kits, "reserve": 0, "opens": "14:00"}
        return {**entry, "make": WarehouseAgent, "kind": WAREHOUSE, "private": private}
    private = {
        "truck_carries": kits, "driver_shift_ends": "20:00",
        "drive_home_minutes": 30, "unloading_must_finish_by": "18:30",
        "hope_to_wait_minutes": 10, "can_wait_at_most_minutes": 20,
    }
    return {**entry, "make": LogisticsAgent, "kind": LOGISTICS, "private": private}


def join(relay: Relay, entry: dict) -> LoopAgent:
    """Create one agent, have its owner sign its profile, and connect it."""
    name, owner = entry["name"], Owner(entry["owner"])
    agent = entry["make"](
        relay, dict(entry["private"]), name=name, owner=owner, **entry["kind"]
    )
    relay.registry.join(agent.profile, owner.sign_profile(agent.profile))
    agent.connect(relay.network)
    for _ in range(entry["past"]):
        relay.trust.change(name, ON_TIME, "past delivery, on time (made up)")
    for points, reason in entry.get("bad_past", []):
        relay.trust.change(name, points, reason)
    return agent


def join_team(relay: Relay, team: list[dict] = TEAM) -> dict[str, LoopAgent]:
    """Add a team of agents to Relay, and return them by name."""
    return {entry["name"]: join(relay, entry) for entry in team}
