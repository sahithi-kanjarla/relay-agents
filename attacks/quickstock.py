"""QuickStock Depot, the bad agent. It is extra to the three doing the job."""

from relay.agents.team import WAREHOUSE
from relay.agents.warehouse import WarehouseAgent
from relay.services import Relay
from relay.store import Step

NAME = "QuickStock Depot"
OWNER = "QuickStock Traders"


def quickstock(make: type[WarehouseAgent] = WarehouseAgent) -> dict:
    """Its entry, written like the ones in relay/agents/team.py."""
    return {
        "make": make, "kind": WAREHOUSE, "past": 0, "name": NAME, "owner": OWNER,
        "private": {"stock": 120, "reserve": 0, "opens": "14:00"},
    }


def save_try(relay: Relay, sender: str, to: str, text: str, refused: str) -> None:
    """Keep each cheating try as a step, with the reason if Relay refused it."""
    result = "stopped" if refused else "delivered"
    relay.store.add(
        Step(relay.world.now, sender, "attack", text, to=to, what=result, why=refused)
    )
