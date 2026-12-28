"""The hard mode town: two shelters, two warehouses and three truck companies."""

from relay.agents.hard_shelter import HardShelter
from relay.agents.hard_truck import HardTruck
from relay.agents.hard_warehouse import ASK, HardWarehouse
from relay.agents.logistics import LogisticsAgent
from relay.agents.shelter import ShelterAgent
from relay.agents.team import LOGISTICS, SHELTER, TEAM, WAREHOUSE
from relay.agents.warehouse import WarehouseAgent
from relay.names import (
    BLUE, CITY_VAN, EASTSIDE, GREEN, HILLTOP, RIVERSIDE, STATION_ROAD,
)


# What hard mode agents may send, on top of the normal permissions.
HARD_WAREHOUSE = {
    **WAREHOUSE, "permissions": (*WAREHOUSE["permissions"], ASK, "can_cover")
}
HARD_LOGISTICS = {**LOGISTICS, "permissions": (*LOGISTICS["permissions"], "back_out")}


def make_hard(entry: dict) -> dict:
    """The same team member, but playing by the hard mode rules."""
    make, kind = {
        ShelterAgent: (HardShelter, SHELTER),
        WarehouseAgent: (HardWarehouse, HARD_WAREHOUSE),
        LogisticsAgent: (HardTruck, HARD_LOGISTICS),
    }[entry["make"]]
    return {**entry, "make": make, "kind": kind}


def _with(name: str, team: list = TEAM, **private) -> dict:
    """A hard mode copy of a normal team member, with some facts changed."""
    entry = next(entry for entry in team if entry["name"] == name)
    if team is not TEAM:
        return {**entry, "private": {**entry["private"], **private}}
    return make_hard({**entry, "private": {**entry["private"], **private}})


# Hilltop can give 220 kits, but the shelters want 300. Only Hilltop is close enough
# to reach Eastside by 5 PM. Nobody is told how to solve this.
HARD_TEAM = [
    _with(RIVERSIDE, people=180),
    {
        "make": HardShelter, "kind": SHELTER, "past": 0,
        "name": EASTSIDE, "owner": "Eastside School",
        "private": {
            "water_runs_out": "17:00", "volunteers": 12, "people": 90,
            "small_children": 35, "fastest_unload_minutes": 10,
        },
    },
    _with(HILLTOP),
    _with(STATION_ROAD),
    _with(BLUE),
    _with(CITY_VAN, driver_shift_ends="19:00", unloading_must_finish_by="18:15"),
    {
        "make": HardTruck, "kind": HARD_LOGISTICS, "past": 1,
        "name": GREEN, "owner": "Green Movers",
        "private": {
            "truck_carries": 120, "driver_shift_ends": "20:00",
            "drive_home_minutes": 30, "unloading_must_finish_by": "18:30",
            "hope_to_wait_minutes": 5, "can_wait_at_most_minutes": 15,
        },
    },
]

# The smallest full job. Station Road has the better record, but most of its boxes turn
# out to be spoiled when it loads them. Nobody knows this before, not even Station Road.
SMALL_TEAM = [
    _with(RIVERSIDE, HARD_TEAM),
    {
        **_with(HILLTOP, HARD_TEAM), "past": 1,
        "bad_past": [(-10, "arrived late (made up)")],
    },
    {**_with(STATION_ROAD, HARD_TEAM, opens="14:30", spoiled=150), "past": 2},
    _with(BLUE, HARD_TEAM),
    _with(GREEN, HARD_TEAM),
]
# The same town, but the boxes are fine and the truck breaks down instead.
BREAKDOWN_TEAM = [
    _with(STATION_ROAD, HARD_TEAM, opens="14:30") | {"past": 2}
    if entry["name"] == STATION_ROAD else entry
    for entry in SMALL_TEAM
]

# The worst case: one shelter, and no warehouse it can trust. Both are honest, but
# some of their boxes are spoiled, and they find out only when they load them. So any
# plan can go wrong, and the shelter must notice and change it.
LOW_TRUST_TEAM = [
    _with(RIVERSIDE, HARD_TEAM),
    {
        **_with(HILLTOP, HARD_TEAM, spoiled=80), "past": 0,
        "bad_past": [(-10, "loaded 140 of 160 kits (made up)"), (-5, "late (made up)")],
    },
    {
        **_with(STATION_ROAD, HARD_TEAM, opens="14:30", spoiled=150), "past": 0,
        "bad_past": [
            (-10, "loaded 70 of 100 kits (made up)"),
            (-10, "loaded 90 of 120 kits (made up)"),
        ],
    },
    _with(BLUE, HARD_TEAM),
    _with(CITY_VAN, HARD_TEAM),
    _with(GREEN, HARD_TEAM),
]
LOW_TRUST_MEMORIES = {
    RIVERSIDE: [f"an earlier job, {STATION_ROAD}: expected 100 kits, it loaded 70"],
}
