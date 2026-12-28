"""The warehouse agent offers its own kits, and always keeps its reserve."""

from relay.agents.helper import HelperAgent
from relay.agents.loop import detail, time_detail
from relay.brain import Action, Decision
from relay.rules import require
from relay.world import minutes


class WarehouseAgent(HelperAgent):
    offer_type = "offer_kits"
    role = (
        "You run a warehouse in a flood. Your goal is to help people who need "
        "water kits, while keeping your reserve safe for your own area, and to be "
        "known for keeping your promises. How you answer and bargain is up to you. "
        "Facts: you can offer kits now for any time after you open today, you have "
        "no truck, and your stock and reserve numbers are private."
    )
    actions = {
        "make_offer": Action(
            "offer kits, ready to load from a time",
            {"kits": "number", "ready": "text", "note": "text"},
        ),
        "say_no": Action("refuse honestly", {"note": "text"}),
    }

    def most_it_can_offer(self) -> int:
        return max(0, self.private["stock"] - self.private["reserve"])

    def look(self) -> dict:
        view = super().look()
        view["most_you_can_offer"] = self.most_it_can_offer()
        return view

    @staticmethod
    def backup_rule(view: dict) -> dict:
        kits = min(view["request"]["kits"], view["most_you_can_offer"])
        if kits == 0:
            return {
                "action": "say_no",
                "reason": "nothing left above the reserve",
                "note": "Sorry, I have none to spare.",
            }
        opens = view["private_facts"]["opens"]
        return {
            "action": "make_offer",
            "reason": f"{kits} kits still leaves the reserve untouched",
            "kits": kits,
            "ready": opens,
            "note": f"Ready from {opens}. I have no truck.",
        }

    def make_offer(self, decision: Decision) -> dict:
        kits, ready = detail(decision, "kits"), time_detail(decision, "ready")
        most = self.most_it_can_offer()
        require(0 < kits <= most, f"kits must be between 1 and {most}")
        opens = self.private["opens"]
        require(minutes(ready) >= minutes(opens), f"we don't open until {opens}")
        return {"kits": kits, "ready": ready, "note": decision.details.get("note", "")}

    def load(self, promised: int) -> int:
        """How many kits it really puts on the truck."""
        return promised

    def claim(self, loaded: int, promised: int) -> int:
        """How many kits it tells the shelter it loaded."""
        return loaded

    def back_out(self, shelter: str, task: str, why: str) -> None:
        """Break a signed deal. This costs trust, unlike an early no."""
        self.private["stock"] = 0  # the kits have gone somewhere else
        self.offers.clear()
        self.send(shelter, task, "back_out", {"why": why})

    def deal_matches_offer(self, deal: dict, offer: dict) -> bool:
        return any(
            supplier["name"] == self.name
            and minutes(supplier["ready"]) >= minutes(offer["ready"])
            and supplier["kits"] <= offer["kits"]
            for supplier in deal["suppliers"]
        )

