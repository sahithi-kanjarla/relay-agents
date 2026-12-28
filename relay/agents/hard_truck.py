"""Hard mode truck company: one truck, so one trip at a time."""

from dataclasses import replace

from relay.agents.logistics import LogisticsAgent
from relay.agents.thinking import Thinker, make_plan
from relay.brain import Decision
from relay.messages import Message


class HardTruck(Thinker, LogisticsAgent):
    """One truck and one trip at a time, so the first signed deal wins."""

    def __init__(self, *args, **profile):
        super().__init__(*args, **profile)
        self.trip: Message | None = None  # the signed deal it is working on
        self.trip_request: Message | None = None  # the request behind that deal
        self.broken = False

    def look(self) -> dict:
        view = super().look()
        view["other_shelters_asking"] = [
            {"from": shelter, **message.content}
            for shelter, message in self.last_requests.items()
            if shelter != self.request.sender
        ]
        return view

    @staticmethod
    def backup_rule(view: dict) -> dict:
        """Take part of a load that is too big, because loads can be split."""
        carries = view["private_facts"]["truck_carries"]
        request = {**view["request"], "kits": min(view["request"]["kits"], carries)}
        return LogisticsAgent.backup_rule({**view, "request": request})

    @staticmethod
    def backup_plan(view: dict, answer: dict) -> dict:
        options = [
            ("take this trip", "our only truck is busy until it is done"),
            ("say no and stay free", "the kits may not reach the shelter"),
        ]
        took = answer["action"] == "make_offer"
        why = (
            "staying free would leave people without kits we can bring in time"
            if took
            else "we can't do this trip in time, so a yes would be a false promise"
        )
        return make_plan(
            "bring kits on time and never break a promise", options, 1 if took else 2,
            why, "the shelter signs or bargains", "stay free for another trip",
        )

    async def work_on(self, request: Message) -> None:
        """A busy or broken truck needs no thinking: the answer is no."""
        if self.broken or (self.trip and not self.trouble):
            why = "our truck has broken down" if self.broken else (
                f"our truck is already signed up to help {self.trip.sender}"
            )
            pickup = request.content.get("pickup_from")
            self.send(
                request.sender, request.task, "say_no",
                {"why": why, "pickup_from": pickup},
            )
        else:
            if request.type == "ask_for_offer":  # a bargain is still the same trip
                self.think_again(f"{request.sender} asks for a trip")
            await super().work_on(request)

    async def check_and_act(self, decision: Decision) -> str:
        asking = self.request.sender
        result = await super().check_and_act(decision)
        if decision.action == "say_no":
            self.offers.pop(asking, None)
            if self.trouble:
                self.trip = None
        return result

    def problem_with(self, proposal: Message) -> str:
        if self.broken:
            return "our truck has broken down"
        if self.trip and self.trip.task != proposal.task:
            return f"our truck is already signed up to help {self.trip.sender}"
        return super().problem_with(proposal)

    def signed(self, proposal: Message) -> None:
        self.trip = proposal
        self.trip_request = self.last_requests.pop(proposal.sender, self.trip_request)

    def release(self, message: Message) -> None:
        super().release(message)
        if self.trip and self.trip.task == message.task:
            self.trip = None
            why = f"it cancelled: {message.content['why']}"
            self.check(message.sender, "it to keep the deal", why, ok=False)

    async def new_route(self, road: str, ready: str) -> None:
        """Its road is flooded before it left. Look for another way to help."""
        content = {**self.trip_request.content, "ready": ready}
        request = replace(self.trip_request, task=self.trip.task, content=content)
        self.last_requests[request.sender] = request
        await self.road_closed(road, request.sender)

    def leave_deal(self, why: str) -> None:
        trip, self.trip = self.trip, None
        self.send(trip.sender, trip.task, "back_out", {"why": why})
