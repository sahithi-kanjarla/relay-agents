"""Hard mode: two shelters, too few kits in one place, and trips that overlap."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from relay import trust
from relay.agents.hard_shelter import HardShelter, ready_again
from relay.agents.hard_team import (
    BREAKDOWN_TEAM, HARD_TEAM, LOW_TRUST_MEMORIES, LOW_TRUST_TEAM, SMALL_TEAM,
)
from relay.agents.hard_truck import HardTruck
from relay.agents.hard_warehouse import HardWarehouse
from relay.agents.helper import HelperAgent
from relay.agents.team import join_team
from relay.handover import Record, count_together, judge_delivery, judge_loading
from relay.names import EASTSIDE, RIVERSIDE
from relay.registry import Refused
from relay.reports import understand
from relay.rules import Deal
from relay.run import MINUTES_PER_ROUND, SURPRISES, TICKS_PER_ROUND, BaseJob
from relay.services import Relay
from relay.world import LOADING_MINUTES, add_minutes, minutes

WAREHOUSE_TALKS = 4  # how often warehouses can go back and forth in one round


@dataclass(frozen=True)
class Case:
    """A situation to put the agents in: who is there, and who needs what."""

    team: list
    needs: dict  # shelter: kits and deadline
    memories: dict = field(default_factory=dict)  # agent: what it already learned
    surprise: str = "none"  # something that always goes wrong here


CASES = {
    "small": Case(SMALL_TEAM, {RIVERSIDE: (120, "18:00")}),
    "breakdown": Case(BREAKDOWN_TEAM, {RIVERSIDE: (120, "18:00")}, surprise="truck"),
    "hard": Case(HARD_TEAM, {RIVERSIDE: (200, "18:00"), EASTSIDE: (100, "17:00")}),
    "low-trust": Case(LOW_TRUST_TEAM, {RIVERSIDE: (200, "18:00")}, LOW_TRUST_MEMORIES),
}


@dataclass
class Trip:
    """One signed delivery: wait, load, drive, hand over."""

    shelter: HardShelter
    deal: Deal
    due: str  # when the next stage begins
    stage: str = "waiting"  # then "loading", "driving" and "done"
    left: str = ""
    record: Record = field(default_factory=Record)

    @property
    def warehouse(self) -> str:
        return self.deal.suppliers[0]["name"]

    def not_left(self) -> bool:
        return self.stage in ("waiting", "loading")


class HardJob(BaseJob):
    def __init__(
        self,
        relay: Relay,
        kits: int | None = None,
        surprise: str = "none",
        seconds_per_tick: float = 0,
        case: str = "hard",
        needs: dict | None = None,  # shelter: kits and deadline, if a person typed them
        pace: Callable[[], Awaitable[None]] | None = None,  # waits for a viewer
    ):
        chosen = CASES[case]
        if not needs:
            usual, by = chosen.needs[RIVERSIDE]
            needs = {**chosen.needs, RIVERSIDE: (kits or usual, by)}
        if surprise == "none":
            surprise = chosen.surprise
        self.pace = pace
        super().__init__(relay, join_team(relay, chosen.team), seconds_per_tick)
        for name, memories in chosen.memories.items():
            self.agents[name].learned.extend(memories)
        self.trips: list[Trip] = []
        self.surprises = [(time, kind, "") for time, kind in SURPRISES[surprise]]
        self.shelters = [self.agents[name] for name in needs]
        for shelter in self.shelters:
            shelter.start_job(*needs[shelter.name])

    # The main loop: surprises, then talking, then five minutes pass

    async def run(self) -> str:
        while self._busy():
            if self.pace:
                await self.pace()
            await self._check_surprises()
            talked = await self._talk()
            await self._pass_time(talked)
        self.phase = "finished"
        return self.outcome

    def _busy(self) -> bool:
        return any(shelter.still_arranging() for shelter in self.shelters) or any(
            trip.stage != "done" for trip in self.trips
        )

    @property
    def outcome(self) -> str:
        parts = [f"{s.name} got {s.kits_here} of {s.goal} kits" for s in self.shelters]
        stopped = [s.outcome for s in self.shelters if s.stopped]
        return "; ".join(parts + stopped)

    async def _talk(self) -> bool:
        """Each shelter takes a turn, then everyone they wrote to answers."""
        stopped = self.relay.control.stopped
        arranging = [s for s in self.shelters if s.still_arranging()]
        talking = [s for s in arranging if s.name not in stopped]
        if arranging and not talking and all(t.stage == "done" for t in self.trips):
            await self.relay.control.wait_while_stopped(arranging[0].name)
        self.phase = "arranging" if talking else "delivering"
        for shelter in talking:  # one at a time, so a person gets one question
            await shelter.take_turn()
        await self._let_helpers_answer()
        return bool(talking)

    async def _let_helpers_answer(self) -> None:
        helpers = [a for a in self.agents.values() if isinstance(a, HelperAgent)]
        warehouses = [a for a in helpers if isinstance(a, HardWarehouse)]
        for _ in range(WAREHOUSE_TALKS):
            # Everyone reads first, then all answer at once. So nobody sees a message
            # early, and a saved run plays back exactly like the live one.
            free = [h for h in helpers if h.name not in self._not_answering()]
            for helper in free:
                helper.collect_messages()
            await asyncio.gather(*(helper.answer_collected() for helper in free))
            if not any(warehouse.waiting for warehouse in warehouses):
                break
        for warehouse in warehouses:
            await warehouse.stop_waiting()
        self._read_replies()

    def _not_answering(self) -> set[str]:
        return self.relay.trust.blocked | self.relay.control.stopped

    def _read_replies(self) -> None:
        for shelter in self.shelters:
            shelter.read_replies()
            for deal in shelter.newly_signed:
                self.trips.append(Trip(shelter, deal, deal.suppliers[0]["ready"]))
            shelter.newly_signed.clear()
        # A trip ends early if its shelter no longer has that signed deal.
        self.trips = [
            trip
            for trip in self.trips
            if trip.stage == "done" or trip.deal.task in trip.shelter.arranged
        ]

    async def _pass_time(self, talked: bool) -> None:
        ticks = TICKS_PER_ROUND if talked else 1
        await asyncio.sleep(self.seconds_per_tick * ticks)
        await self.relay.control.wait_while_stopped()
        world = self.relay.world
        before = world.now
        # Stop early if a truck is due sooner, so nobody is late by accident.
        due = [trip.due for trip in self.trips if trip.stage != "done"]
        coming = [clock for clock in due if minutes(clock) > minutes(before)]
        world.now = min([add_minutes(before, MINUTES_PER_ROUND), *coming], key=minutes)
        passed = minutes(world.now) - minutes(before)
        for trip in list(self.trips):
            await self._move(trip, passed)

    # One trip

    async def _move(self, trip: Trip, passed: int) -> None:
        involved = {trip.shelter.name, *trip.deal.partners()}
        if involved & self.relay.control.stopped:
            trip.due = add_minutes(trip.due, passed)  # it waits as long as the stop
            return
        while trip.stage != "done" and minutes(trip.due) <= minutes(self.relay.world.now):
            if trip.stage == "waiting":
                trip.stage = "loading"
                trip.due = add_minutes(self.relay.world.now, LOADING_MINUTES)
                self.agents[trip.warehouse].note(
                    "delivery", "loading starts", to=trip.shelter.name, what="loading",
                    data={"kits": trip.deal.total_kits(), "truck": trip.deal.transport},
                )
            elif trip.stage == "loading":
                await self._leave(trip)
            else:
                await self._arrive(trip)

    async def _leave(self, trip: Trip) -> None:
        deal, shelter = trip.deal, trip.shelter
        warehouse, truck = self.agents[trip.warehouse], self.agents[deal.transport]
        promised, name = deal.total_kits(), warehouse.name
        loaded = count_together(
            "loading", warehouse, truck, deal.task, warehouse.load(promised)
        )
        if loaded is None:
            why = "the two sides did not agree on a loading count"
            await self._settle(trip, why)
            truck.leave_deal(why)
            self._read_replies()
            return
        warehouse.loaded(deal.task, loaded)
        trip.record.loaded[name] = loaded
        trip.record.claimed[name] = claim = warehouse.claim(loaded, promised)
        warehouse.send(shelter.name, deal.task, "report_loaded", {"kits": claim})
        problem = judge_loading(name, promised, trip.record, self.relay.trust)
        if problem:
            shelter.note("proof", f"{name} {problem}")
        trip.stage, trip.left = "driving", self.relay.world.now
        road = self.relay.world.roads_from(name, shelter.name)[deal.route]
        trip.due = add_minutes(trip.left, road)
        truck.note(
            "delivery", f"leaves with {loaded} kits on the {deal.route}",
            to=shelter.name, what="driving",
            data={"kits": loaded, "route": deal.route, "arrives": trip.due},
        )
        shelter.loading_checked(deal, name, loaded)
        if loaded < promised:
            truck.check(name, f"{promised} kits", f"it loaded {loaded}", ok=False)
        await warehouse.find_spoiled(promised, loaded)
        self._read_replies()

    async def _arrive(self, trip: Trip) -> None:
        deal, shelter, record = trip.deal, trip.shelter, trip.record
        truck, scores = self.agents[deal.transport], self.relay.trust
        loaded = sum(record.loaded.values())
        record.arrived = self.relay.world.now
        record.delivered = count_together(
            "delivery", truck, shelter, deal.task, truck.unload(loaded)
        )
        dispute = judge_delivery(deal, record, shelter.name, scores)
        if dispute:
            await self._settle(trip, dispute)
        else:
            scores.finish(deal.task, [shelter.name, *deal.partners()])
            kept = loaded == deal.total_kits()
            shelter.review(trip.warehouse, good=kept, task=deal.task)
            on_time = minutes(record.arrived) <= minutes(deal.arrival)
            shelter.review(deal.transport, good=on_time, task=deal.task)
            here = f"it came at {record.arrived} with {record.delivered}"
            expected = f"{loaded} kits by {deal.arrival}"
            shelter.check(deal.transport, expected, here, ok=on_time)
        trip.stage, truck.trip = "done", None
        del shelter.arranged[deal.task]
        got = record.delivered or 0
        shelter.kits_here += got
        shelter.note(
            "result",
            f"{got} kits arrived, so {shelter.kits_here} of {shelter.goal} kits arrived"
            f" by {record.arrived}",
            what="arrived", data={"kits": got, "total": shelter.kits_here},
        )
        shelter.missing.pop(deal.task, None)
        if got < loaded:
            lost = loaded - got
            shelter.need_more(lost, f"{lost} kits were missing from a delivery")

    async def _settle(self, trip: Trip, dispute: str) -> None:
        """Nobody is proven to be at fault, so only a person may decide."""
        partners = trip.deal.partners()
        trip.shelter.note("dispute", f"{dispute}; scores wait for a person")
        blamed = await self.relay.control.settle_dispute(dispute, partners)
        if blamed in partners:
            self.relay.trust.change(blamed, trust.BLAMED, f"a person decided: {dispute}")

    # Surprises, from a button or typed in plain words

    def add_surprise(self, kind: str) -> bool:
        if self.phase == "finished" or not self._waiting_trips():
            return False
        self.surprises.insert(0, (self.relay.world.now, kind, ""))
        return True

    def add_report(self, text: str) -> bool:
        if self.phase == "finished":
            return False
        self.surprises.insert(0, (self.relay.world.now, "report", text))
        return True

    def _waiting_trips(self) -> list[Trip]:
        return [trip for trip in self.trips if trip.not_left()]

    async def _check_surprises(self) -> None:
        now = minutes(self.relay.world.now)
        ready = [s for s in self.surprises if minutes(s[0]) <= now]
        self.surprises = [s for s in self.surprises if minutes(s[0]) > now]
        for _, kind, text in ready:
            if kind == "report":
                await self._hear_report(text)
            elif waiting := self._waiting_trips():
                biggest = max(waiting, key=lambda trip: trip.deal.total_kits())
                if kind == "truck":
                    truck = biggest.deal.transport
                    await self._hear_report(f"The {truck} truck has broken down")
                elif kind == "flood":
                    await self._close_road(biggest.deal.route, "flooded")
                else:
                    self._back_out(biggest)
            self._read_replies()

    async def _hear_report(self, text: str) -> None:
        reporter = self.shelters[0]
        reporter.note("report", text, what="report")
        town = {
            "roads": sorted({road["name"] for road in self.roads_now()}),
            "warehouses": self._names(HardWarehouse),
            "trucks": self._names(HardTruck),
            "shelters": [
                {"name": s.name, "kits": s.goal, "deadline": s.need.deadline}
                for s in self.shelters
            ],
        }
        decision = await understand(text, town, self.relay.brain)
        try:
            await self._apply_report(text, decision.action, decision.details, town)
            meaning = decision.action.replace("_", " ")
        except (Refused, KeyError, ValueError) as problem:
            meaning = f"not used, because {problem}"
        reporter.note(
            "report", f"understood as: {meaning}. {decision.reason}",
            source=decision.source, what=decision.action,
            why=decision.reason, data=decision.details,
        )

    def _names(self, kind: type) -> list[str]:
        return [name for name, agent in self.agents.items() if isinstance(agent, kind)]

    async def _apply_report(self, text: str, what: str, details: dict, town: dict):
        """Check every name and number before anything changes."""

        def known(name: str, names: list[str]) -> str:
            if name not in names:
                raise Refused(f"{name} is not in this town")
            return name

        if what == "road_flooded":
            await self._close_road(known(details["road"], town["roads"]), "closed")
        elif what == "kits_lost":
            warehouse = self.agents[known(details["warehouse"], town["warehouses"])]
            if details["kits"] < 1:
                raise Refused("no kits were lost")
            warehouse.note("surprise", f"{warehouse.name} lost {details['kits']} kits")
            await warehouse.lose_kits(details["kits"], text)
        elif what == "truck_broken":
            truck = self.agents[known(details["truck"], town["trucks"])]
            truck.broken = True
            truck.note("surprise", f"{truck.name}'s truck has broken down")
            if truck.trip:
                truck.leave_deal("our truck has broken down")
        elif what == "need_changed":
            names = [shelter["name"] for shelter in town["shelters"]]
            shelter = self.agents[known(details["shelter"], names)]
            kits = details.get("kits", shelter.goal)
            deadline = details.get("deadline", shelter.need.deadline)
            minutes(deadline)  # refuses anything that is not a time
            if not 1 <= kits <= 1000:
                raise Refused("a shelter can need 1 to 1000 kits")
            shelter.note("surprise", f"{shelter.name} now needs {kits} by {deadline}")
            shelter.change_goal(kits, deadline)

    async def _close_road(self, road: str, how: str) -> None:
        """Trucks that have already left are past the water; the others replan."""
        self.relay.world.closed_roads.add(road)
        self.shelters[0].note("surprise", f"the {road} is {how}", data={"road": road})
        for trip in self._waiting_trips():
            if trip.deal.route != road:
                continue
            truck = self.agents[trip.deal.transport]
            if trip.shelter.deal is not None:  # it is already repairing another deal
                truck.leave_deal(f"the {road} is {how}")
                self._read_replies()
                continue
            ready = ready_again(trip.deal, self.relay.world.now)
            trip.shelter.reroute(trip.deal, ready)
            await truck.new_route(road, ready)
            self._read_replies()

    def _back_out(self, trip: Trip) -> None:
        warehouse = self.agents[trip.warehouse]
        warehouse.note("surprise", f"{warehouse.name} backs out")
        why = "our own area needs these kits now"
        warehouse.leave_deal(trip.deal.task, why, kits_gone=True)
        self.relay.trust.change(
            warehouse.name, trust.BACKED_OUT, "backed out after signing"
        )

    # For the page

    def shelters_now(self) -> list[dict]:
        return [
            {
                "name": s.name, "kits_wanted": s.goal, "kits_here": s.kits_here,
                "kits_to_arrange": s.need.kits, "deadline": s.need.deadline,
                "needs_person": s.stopped,
            }
            for s in self.shelters
        ]

    def trips_now(self) -> list[dict]:
        now = minutes(self.relay.world.now)
        trips = []
        for trip in self.trips:
            done = 1.0 if trip.stage == "done" else 0.0
            if trip.stage == "driving":
                left = minutes(trip.left)
                done = min(1.0, (now - left) / (minutes(trip.due) - left))
            trips.append(
                {
                    "task": trip.deal.task, "shelter": trip.shelter.name,
                    "warehouse": trip.warehouse, "truck": trip.deal.transport,
                    "route": trip.deal.route, "kits": trip.deal.total_kits(),
                    "arrival": trip.deal.arrival, "stage": trip.stage, "done": done,
                }
            )
        return trips
