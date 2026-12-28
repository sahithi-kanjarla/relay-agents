"""The logistics agent works like a dispatch manager for its own trucks."""

from relay.agents.helper import HelperAgent
from relay.agents.loop import detail, time_detail
from relay.brain import Action, Decision
from relay.rules import require
from relay.world import add_minutes, minutes


class LogisticsAgent(HelperAgent):
    offer_type = "offer_transport"
    role = (
        "You are the dispatch manager of a transport company in a flood. Your goal "
        "is to make useful trips, get your truck and driver back quickly so they "
        "can help others too, and be known for keeping your promises. How you "
        "bargain is up to you: you want terms that suit you, and you don't have to "
        "reveal your limits. Facts: trip_options lists the only trips possible, "
        "with real arrival times, and private_facts holds your true limits. If "
        "trouble breaks a deal you signed, find the best way to still help."
    )
    actions = {
        "make_offer": Action(
            "offer transport; max_unload_minutes is how long you will wait "
            "at the shelter",
            {
                "kits": "number",
                "route": "text",
                "arrival": "text",
                "max_unload_minutes": "number",
                "note": "text",
            },
        ),
        "say_no": Action("refuse honestly", {"note": "text"}),
    }

    def look(self) -> dict:
        view = super().look()
        view["trip_options"] = self.trip_options()
        return view

    def trip_options(self) -> list[dict]:
        request = self.request.content
        return self.relay.world.trips_from(
            request["pickup_from"], request["ready"], to=self.request.sender
        )

    @staticmethod
    def backup_rule(view: dict) -> dict:
        request, facts = view["request"], view["private_facts"]
        carries = facts["truck_carries"]
        if carries < request["kits"]:
            return _backup_no(f"My truck carries only {carries} kits.")
        # Start with what we prefer, and give way as far as we can if asked.
        wanted = request.get("unload_minutes", facts["hope_to_wait_minutes"])
        unload = min(wanted, facts["can_wait_at_most_minutes"])
        for trip in view["trip_options"]:
            in_time = minutes(trip["arrives"]) <= minutes(request["deadline"])
            finishes = minutes(trip["arrives"]) + unload
            if in_time and finishes <= minutes(facts["unloading_must_finish_by"]):
                return {
                    "action": "make_offer",
                    "reason": f"the {trip['route']} gets there in time",
                    "kits": request["kits"],
                    "route": trip["route"],
                    "arrival": trip["arrives"],
                    "max_unload_minutes": unload,
                    "note": f"Yes, if unloading takes {unload} minutes or less.",
                }
        return _backup_no("I have no trip that finishes in time.")

    def make_offer(self, decision: Decision) -> dict:
        kits = detail(decision, "kits")
        route = detail(decision, "route")
        arrival = time_detail(decision, "arrival")
        unload = detail(decision, "max_unload_minutes")

        carries = self.private["truck_carries"]
        require(0 < kits <= carries, f"our truck carries only {carries} kits")
        possible = any(
            trip["route"] == route and minutes(trip["arrives"]) <= minutes(arrival)
            for trip in self.trip_options()
        )
        require(possible, f"we can't arrive by {arrival} on the {route}")
        longest = self.private["can_wait_at_most_minutes"]
        require(0 < unload <= longest, f"unloading can take at most {longest} minutes")
        finish_by = self.private["unloading_must_finish_by"]
        finishes = add_minutes(arrival, unload)
        require(
            minutes(finishes) <= minutes(finish_by),
            f"unloading must finish by {finish_by}",
        )
        return {
            "kits": kits,
            "pickup_from": self.request.content["pickup_from"],
            "route": route,
            "arrival": arrival,
            "max_unload_minutes": unload,
            "note": decision.details.get("note", ""),
        }

    def unload(self, loaded: int) -> int:
        """How many kits it really brings to the shelter."""
        return loaded

    async def road_closed(self, road: str, shelter: str) -> None:
        """The road in its signed deal is gone, so decide what to do instead."""
        self.trouble = f"the {road} is flooded, so the trip you signed can't happen"
        await self.work_on(self.last_requests[shelter])
        self.trouble = ""

    def deal_matches_offer(self, deal: dict, offer: dict) -> bool:
        pickups = [supplier["name"] for supplier in deal["suppliers"]]
        kits = sum(supplier["kits"] for supplier in deal["suppliers"])
        return (
            deal["transport"] == self.name
            and pickups == [offer["pickup_from"]]
            and kits <= offer["kits"]
            and deal["route"] == offer["route"]
            and deal["arrival"] == offer["arrival"]
            and deal["unload_minutes"] <= offer["max_unload_minutes"]
        )


def _backup_no(why: str) -> dict:
    return {"action": "say_no", "reason": why, "note": why}
