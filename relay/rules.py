"""Rules that must always be right, so code checks them and not the AI."""

from dataclasses import asdict, dataclass

from relay.registry import Refused
from relay.world import World, minutes


@dataclass(frozen=True)
class Need:
    task: str
    kits: int
    deadline: str


@dataclass(frozen=True)
class Deal:
    task: str
    suppliers: list[dict]  # each has a name, kits and ready time
    transport: str
    route: str
    arrival: str
    unload_minutes: int

    def total_kits(self) -> int:
        return sum(supplier["kits"] for supplier in self.suppliers)

    def partners(self) -> list[str]:
        return [s["name"] for s in self.suppliers] + [self.transport]

    def terms(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class PartDeal(Deal):
    """Hard mode: one delivery, which may be only part of what a shelter needs."""

    deliver_to: str = ""


def require(condition: bool, reason: str) -> None:
    """Refuse, with the reason, unless the condition is true."""
    if not condition:
        raise Refused(reason)


def check_deal(
    deal: Deal,
    need: Need,
    kit_offers: dict,
    transport_offer: dict,
    world: World,
    shelter: str = "",
) -> None:
    """Refuse a deal that breaks the need or goes beyond what was offered."""
    total = deal.total_kits()
    require(total == need.kits, f"the deal has {total} kits, not {need.kits}")
    for supplier in deal.suppliers:
        name = supplier["name"]
        offer = kit_offers.get(name)
        require(offer is not None, f"{name} has not offered kits")
        require(
            0 < supplier["kits"] <= offer["kits"],
            f"{name} offered only {offer['kits']} kits",
        )
        require(
            minutes(supplier["ready"]) >= minutes(offer["ready"]),
            f"{name} is not ready until {offer['ready']}",
        )
        trips = world.trips_from(name, supplier["ready"], to=shelter)
        possible = any(
            trip["route"] == deal.route
            and minutes(trip["arrives"]) <= minutes(deal.arrival)
            for trip in trips
        )
        require(possible, f"nobody can arrive by {deal.arrival} on the {deal.route}")
    require(
        total <= transport_offer["kits"],
        f"{deal.transport} can carry only {transport_offer['kits']} kits",
    )
    require(
        0 < deal.unload_minutes <= transport_offer["max_unload_minutes"],
        f"{deal.transport} needs unloading to take "
        f"{transport_offer['max_unload_minutes']} minutes or less",
    )
    require(
        minutes(deal.arrival) <= minutes(need.deadline),
        f"arriving at {deal.arrival} misses the {need.deadline} deadline",
    )
