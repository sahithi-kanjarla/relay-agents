"""The made-up world: a simulated clock, the roads, and what is happening."""

from relay.names import EASTSIDE, HILLTOP, STATION_ROAD
LOADING_MINUTES = 30

# Minutes from each warehouse to the shelter, by road.
ROADS = {
    HILLTOP: {"main road": 60, "hill road": 130},
    STATION_ROAD: {"station road": 75},
    "QuickStock Depot": {"canal road": 60},  # only used in the attacks
}


def minutes(clock: str) -> int:
    """Turn "15:20" into minutes after midnight, so times can be compared."""
    hours, mins = clock.split(":")
    return int(hours) * 60 + int(mins)


def add_minutes(clock: str, extra: int) -> str:
    total = minutes(clock) + extra
    return f"{total // 60:02d}:{total % 60:02d}"


def later(first: str, second: str) -> str:
    return max(first, second, key=minutes)


# Hard mode adds a second shelter, which has its own roads.
EASTSIDE_ROADS = {
    HILLTOP: {"east road": 50, "river road": 80},
    STATION_ROAD: {"market road": 45},
}


START = "13:00"  # when every job begins


class World:
    def __init__(self, now: str = START):
        self.now = now
        self.roads = {place: dict(roads) for place, roads in ROADS.items()}
        self.other_roads = {
            EASTSIDE: {place: dict(r) for place, r in EASTSIDE_ROADS.items()}
        }
        self.closed_roads: set[str] = set()
        self.loading_since: dict[str, str] = {}  # warehouse: time loading began

    def pass_time(self, mins: int) -> None:
        self.now = add_minutes(self.now, mins)

    def loaded_at(self, warehouse: str, ready: str) -> str:
        """The earliest time a truck can leave this warehouse, fully loaded."""
        start = self.loading_since.get(warehouse, later(ready, self.now))
        return later(add_minutes(start, LOADING_MINUTES), self.now)

    def roads_from(self, warehouse: str, to: str = "") -> dict[str, int]:
        return self.other_roads.get(to, self.roads).get(warehouse, {})

    def trips_from(self, warehouse: str, ready: str, to: str = "") -> list[dict]:
        """Every open road from a warehouse to a shelter, fastest first."""
        leaves = self.loaded_at(warehouse, ready)
        roads = sorted(self.roads_from(warehouse, to).items(), key=lambda road: road[1])
        return [
            {"route": name, "leaves": leaves, "arrives": add_minutes(leaves, mins)}
            for name, mins in roads
            if name not in self.closed_roads
        ]
