"""Run the water kit job: agree a deal, deliver it, and replan if needed."""

import asyncio

from relay import trust
from relay.agents.helper import HelperAgent
from relay.agents.loop import LoopAgent
from relay.agents.team import join, join_team
from relay.handover import Record, count_together, judge_delivery, judge_loading
from relay.names import RIVERSIDE
from relay.rules import Need
from relay.services import Relay
from relay.world import add_minutes, minutes

MINUTES_PER_ROUND = 5
TICKS_PER_ROUND = 5  # how long people get to watch each round of talking
MINUTES_PER_TICK = 5  # how far the clock moves at a time during delivery
SHELTER = RIVERSIDE

# When each surprise happens. "none" means nothing goes wrong.
SURPRISES = {
    "none": [],
    "flood": [("15:20", "flood")],
    "backout": [("15:15", "backout")],
    "truck": [("13:45", "truck")],
}


class BaseJob:
    """What the normal job and hard mode share."""

    def __init__(self, relay: Relay, agents: dict, seconds_per_tick: float):
        self.relay = relay
        self.agents = agents
        self.seconds_per_tick = seconds_per_tick  # above 0, people can watch
        self.phase = "ready"  # and "finished" at the end

    def add_agent(self, entry: dict, minutes_away: int = 0) -> None:
        """A new agent joins, even in the middle of a job. Warehouses need a road."""
        name = entry["name"]
        self.agents[name] = join(self.relay, entry)
        if minutes_away:
            self.relay.world.roads[name] = {f"{name} road": minutes_away}
            for roads in self.relay.world.other_roads.values():
                roads[name] = {f"{name} road": minutes_away}

    def add_report(self, text: str) -> bool:
        """Only hard mode understands surprises typed in plain words."""
        return False

    def roads_now(self) -> list[dict]:
        """Every road between the agents in this job."""
        world = self.relay.world
        return [
            {
                "name": road, "from": warehouse, "to": shelter["name"],
                "minutes": length, "flooded": road in world.closed_roads,
            }
            for shelter in self.shelters_now()
            for warehouse in self.agents
            for road, length in world.roads_from(warehouse, shelter["name"]).items()
        ]


class Job(BaseJob):
    def __init__(
        self,
        relay: Relay,
        kits: int = 200,
        surprise: str = "none",
        seconds_per_tick: float = 0,
    ):
        # Its phases: ready, arranging, waiting, loading, driving, finished.
        super().__init__(relay, join_team(relay), seconds_per_tick)
        self.trip_done = 0.0  # how much of the drive is done, from 0 to 1
        self.shelter = self.agents[SHELTER]
        self.surprises = list(SURPRISES[surprise])  # (time, kind), still to come
        self.record = Record()  # slips for the delivery going on now
        self.kits_wanted = kits
        self.kits_here = 0
        self.deliveries = 0
        self.shelter.start(Need(task="task-1", kits=kits, deadline="18:00"))

    async def run(self) -> str:
        """Keep going until the kits arrive or the shelter asks a person."""
        self.phase = "arranging"
        while not self.shelter.stopped:
            if not self.shelter.deal_signed:
                await self.one_round()
            elif await self.deliver():
                break
        self.phase = "finished"
        return self.shelter.outcome

    async def one_round(self) -> None:
        """The shelter takes a turn, then everyone it wrote to answers."""
        self.phase = "arranging"
        await self.shelter.take_turn()
        helpers = [a for a in self.agents.values() if isinstance(a, HelperAgent)]
        # Agents with a message waiting all think at the same time.
        await asyncio.gather(*(helper.answer_messages() for helper in helpers))
        self.shelter.read_replies()
        await asyncio.sleep(self.seconds_per_tick * TICKS_PER_ROUND)
        await self.relay.control.wait_while_stopped(SHELTER)
        self.relay.world.pass_time(MINUTES_PER_ROUND)

    async def deliver(self) -> bool:
        """Load, drive and hand over. False means there is more to arrange."""
        world, deal = self.relay.world, self.shelter.deal
        self.record = Record()
        truck = self.agents[deal.transport]

        for supplier in deal.suppliers:
            name, ready = supplier["name"], supplier["ready"]
            if name not in world.loading_since:
                self.phase = "waiting"
                if not await self.wait_until(ready):
                    return False
                world.loading_since[name] = world.now
                self.agents[name].note("delivery", "loading starts")
            self.phase = "loading"
            if not await self.wait_until(world.loaded_at(name, ready)):
                return False
            if not self.load(self.agents[name], truck, supplier["kits"]):
                await self.settle("the two sides did not agree on a loading count")
                self.shelter.stop_and_ask_person("the truck did not leave")
                return True

        trip = next(
            t for t in world.trips_from(name, ready) if t["route"] == deal.route
        )
        on_board = sum(self.record.loaded.values())
        truck.note("delivery", f"leaves with {on_board} kits on the {deal.route}")
        world.loading_since.clear()
        await self.drive(trip["arrives"])
        self.record.arrived = world.now
        self.record.delivered = count_together(
            "delivery", truck, self.shelter, deal.task, truck.unload(on_board)
        )
        return await self.finish()

    async def drive(self, arrives: str) -> None:
        self.phase = "driving"
        world = self.relay.world
        left, length = world.now, minutes(arrives) - minutes(world.now)
        while minutes(world.now) < minutes(arrives):
            self.trip_done = (minutes(world.now) - minutes(left)) / length
            await self.tick(until=arrives)
        self.trip_done = 1.0

    def load(self, warehouse: LoopAgent, truck: LoopAgent, promised: int) -> bool:
        """Put the kits on the truck. Both sides must sign the same count."""
        task = self.shelter.need.task
        loaded = count_together(
            "loading", warehouse, truck, task, warehouse.load(promised)
        )
        if loaded is None:
            return False
        claim = warehouse.claim(loaded, promised)
        warehouse.send(SHELTER, task, "report_loaded", {"kits": claim})
        self.record.loaded[warehouse.name] = loaded
        self.record.claimed[warehouse.name] = claim
        problem = judge_loading(
            warehouse.name, promised, self.record, self.relay.trust
        )
        if problem:
            self.shelter.news = f"{warehouse.name} {problem}"
            self.shelter.note("proof", self.shelter.news)
        return True

    async def finish(self) -> bool:
        """Check the slips, update trust, and see if any kits are still missing."""
        deal, scores = self.shelter.deal, self.relay.trust
        dispute = judge_delivery(deal, self.record, SHELTER, scores)
        if dispute:
            await self.settle(dispute)
        else:
            self.review_partners()
        self.deliveries += 1
        self.kits_here += self.record.delivered or 0
        missing = self.kits_wanted - self.kits_here
        self.shelter.outcome = (
            f"{self.kits_here} of {self.kits_wanted} kits arrived"
            f" at {self.record.arrived}"
        )
        self.shelter.note("result", self.shelter.outcome)
        if dispute or missing <= 0:
            return True
        task = f"task-{self.deliveries + 1}"
        self.shelter.start(Need(task, missing, self.shelter.need.deadline))
        return False

    def review_partners(self) -> None:
        """After a clear delivery, the shelter reviews who kept their promise."""
        deal, record = self.shelter.deal, self.record
        self.relay.trust.finish(deal.task, [SHELTER, *deal.partners()])
        for supplier in deal.suppliers:
            name, kits = supplier["name"], supplier["kits"]
            kept = record.loaded[name] == kits == record.claimed[name]
            self.shelter.review(name, good=kept)
        on_time = minutes(record.arrived) <= minutes(deal.arrival)
        self.shelter.review(deal.transport, good=on_time)

    async def settle(self, dispute: str) -> None:
        """Nobody is proven to be at fault, so only a person may decide."""
        partners = self.shelter.deal.partners()
        self.shelter.note("dispute", f"{dispute}; scores wait for a person")
        blamed = await self.relay.control.settle_dispute(dispute, partners)
        if blamed in partners:
            self.relay.trust.change(blamed, trust.BLAMED, f"a person decided: {dispute}")

    # Surprises

    def add_surprise(self, kind: str) -> bool:
        """A person adds a surprise now. It is too late once the truck has left."""
        if self.phase in ("driving", "finished"):
            return False
        self.surprises.insert(0, (self.relay.world.now, kind))
        return True

    async def wait_until(self, clock: str) -> bool:
        """Move the clock on. False means a surprise on the way broke the deal."""
        world = self.relay.world
        while True:
            if self.surprises and minutes(self.surprises[0][0]) <= minutes(world.now):
                _, kind = self.surprises.pop(0)
                await self.surprise(kind)
                if not self.shelter.deal_signed:
                    return False
            elif minutes(world.now) >= minutes(clock):
                return True
            else:
                await self.tick(until=clock)

    async def tick(self, until: str) -> None:
        """Let a little time pass. A stopped agent stops the delivery too."""
        world, partners = self.relay.world, self.shelter.deal.partners()
        await asyncio.sleep(self.seconds_per_tick)
        await self.relay.control.wait_while_stopped(SHELTER, *partners)
        world.now = min(add_minutes(world.now, MINUTES_PER_TICK), until, key=minutes)

    async def surprise(self, kind: str) -> None:
        deal = self.shelter.deal
        if kind == "flood":
            # Flood the road this deal depends on, whichever one the agents chose.
            self.relay.world.closed_roads.add(deal.route)
            self.shelter.note("surprise", f"the {deal.route} is flooded")
            await self.agents[deal.transport].road_closed(deal.route, SHELTER)
        elif kind == "backout":
            warehouse = self.agents[deal.suppliers[0]["name"]]
            self.shelter.note("surprise", f"{warehouse.name} backs out")
            why = "our own area needs these kits now"
            warehouse.back_out(SHELTER, deal.task, why)
            self.relay.trust.change(
                warehouse.name, trust.BACKED_OUT, "backed out after signing"
            )
            self.relay.world.loading_since.pop(warehouse.name, None)
        self.shelter.read_replies()


    # For the page

    @property
    def outcome(self) -> str:
        return self.shelter.outcome

    def shelters_now(self) -> list[dict]:
        need, deal = self.shelter.need, self.shelter.deal_signed
        return [
            {
                "name": SHELTER, "kits_wanted": self.kits_wanted,
                "kits_here": self.kits_here, "deadline": need.deadline,
                "kits_to_arrange": 0 if deal else need.kits,
                "needs_person": self.shelter.stopped,
            }
        ]

    def trips_now(self) -> list[dict]:
        deal = self.shelter.deal
        if deal is None or not self.shelter.deal_signed:
            return []
        stage = "done" if self.phase == "finished" else self.phase
        return [
            {
                "task": deal.task, "shelter": SHELTER,
                "warehouse": deal.suppliers[-1]["name"], "truck": deal.transport,
                "route": deal.route, "kits": deal.total_kits(),
                "arrival": deal.arrival, "stage": stage, "done": self.trip_done,
            }
        ]


async def run_job(relay: Relay, kits: int = 200, surprise: str = "none") -> Job:
    job = Job(relay, kits, surprise)
    await job.run()
    return job
