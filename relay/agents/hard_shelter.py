"""Hard mode shelter: it can split its order over several deliveries."""

from dataclasses import replace

from relay.agents.loop import MAX_BLOCKED, detail
from relay.agents.shelter import ShelterAgent, TIME_TO_AGREE
from relay.agents.thinking import Thinker, make_plan
from relay.brain import Action, Decision
from relay.messages import Message
from relay.registry import Refused
from relay.rules import Deal, Need, PartDeal, require
from relay.world import add_minutes, later, minutes


MAX_SAME_SEARCH = 2  # asking the same partners again rarely brings a better offer
LOW_TRUST = 40  # below this, the backup rule does not rely on one warehouse


class HardShelter(Thinker, ShelterAgent):
    """Arranges one delivery at a time until its whole need is covered."""

    role = (
        "You run a school shelter in a flood. Your goal is to get all the water kits "
        "your people need before the deadline, with partners you can rely on. "
        "Another shelter needs kits too, and there may not be enough at one "
        "warehouse for both. You choose who to work with, how hard to bargain, when "
        "to accept less, and how to replan. Say why your choice beats the others. "
        "Trust runs from 0 to 100 and comes from past work, so low trust means a "
        "promise may be broken, and you may find out late. Plans can differ in how "
        "many kits you order from each warehouse, which delivery goes first, and what "
        "you keep as a backup. "
        "Facts: one delivery is one warehouse and one truck company. You can split "
        "your order over several deliveries, arranged one after another. No "
        "warehouse has its own truck, and a person approves each deal."
    )
    actions = {
        **ShelterAgent.actions,
        "bargain": Action(
            "answer an offer: ask a warehouse for more kits, or a transport company "
            "for more unload_minutes, and give an honest reason in the note",
            {
                "partner": "text",
                "kits": "number or null",
                "unload_minutes": "number or null",
                "note": "text",
            },
        ),
        "propose_deal": Action(
            "put one delivery to a person and then the partners; kits can be only "
            "part of what you still need",
            {
                "warehouse": "text",
                "transport": "text",
                "kits": "number",
                "unload_minutes": "number",
            },
        ),
    }

    def __init__(self, *args, **profile):
        super().__init__(*args, **profile)
        self.offers_seen = False
        self.missing: dict[str, int] = {}  # task: kits that were not loaded
        self.goal = 0  # everything it needs; need.kits is what is left to arrange
        self.kits_here = 0
        self.arranged: dict[str, Deal] = {}  # task: signed, but not yet delivered
        self.newly_signed: list[Deal] = []  # for the job to start
        self._deliveries = 0
        self._times_searched: dict[str, int] = {}  # since something last changed

    def start_job(self, kits: int, deadline: str) -> None:
        self.goal = kits
        self.start(Need(self._next_task(), kits, deadline))

    def _next_task(self) -> str:
        self._deliveries += 1
        return f"{self.name.split()[0].lower()}-{self._deliveries}"

    def still_arranging(self) -> bool:
        return self.need.kits > 0 and not self.stopped

    async def take_turn(self) -> None:
        now, deadline = self.relay.world.now, self.need.deadline
        if minutes(now) >= minutes(deadline):  # so no run can go on without end
            missing = f"{self.need.kits} kits are still not arranged"
            self.stop_and_ask_person(f"the deadline {deadline} has passed and {missing}")
            return
        await super().take_turn()

    def look(self) -> dict:
        view = super().look()
        del view["signed_deal"]
        for offer in view["kit_offers"]:
            reasons = self.relay.trust.history(offer["from"])[-2:]
            offer["why_this_trust"] = [reason for _, reason in reasons]
        view["goal"]["kits"] = self.goal
        view["kits_arrived"] = self.kits_here
        view["kits_still_to_arrange"] = self.need.kits
        view["deliveries_already_signed"] = [
            {"kits": deal.total_kits(), "arrival": deal.arrival}
            for deal in self.arranged.values()
        ]
        return view

    @staticmethod
    def backup_rule(view: dict) -> dict:
        missing = view["kits_still_to_arrange"]
        deadline, facts = view["goal"]["deadline"], view["private_facts"]
        if not view["searches_done"]:
            return {"action": "find_kits", "reason": f"we still need {missing} kits"}

        in_time = [
            offer
            for offer in view["kit_offers"]
            if offer["earliest_arrival"] != "no road"
            and minutes(offer["earliest_arrival"]) <= minutes(deadline)
        ]
        in_time.sort(  # the biggest help first, then the soonest, then trust
            key=lambda o: (
                -min(o["kits"], missing), minutes(o["earliest_arrival"]), -o["trust"]
            )
        )
        share = _share_of_order(view, in_time)
        for offer in in_time:
            warehouse = offer["from"]
            if offer["kits"] < min(missing, share) and warehouse not in view["bargained_with"]:
                return {
                    "action": "bargain",
                    "reason": f"{warehouse} helps the most, but {offer['kits']} kits "
                    f"is not the {missing} we need",
                    "partner": warehouse,
                    "kits": missing,
                    "note": f"We have {facts['people']} people here, and the water "
                    f"runs out at {facts['water_runs_out']}. Can you give {missing}?",
                }
            if f"transport from {warehouse}" not in view["searches_done"]:
                return {
                    "action": "find_transport",
                    "reason": f"{warehouse} can give {offer['kits']} kits, so we need "
                    "a truck",
                    "warehouse": warehouse,
                }
            choice = _pick_truck(view, offer, missing, share)
            if choice:
                return choice
        why = "no mix of offers gets the rest here in time"
        return {"action": "ask_person", "reason": why, "note": why}

    @staticmethod
    def backup_plan(view: dict, answer: dict) -> dict:
        missing, offers = view["kits_still_to_arrange"], view["kit_offers"]
        goal = f"get {missing} kits here by {view['goal']['deadline']}"
        fails = "look for the missing kits elsewhere, then ask a person"
        if not offers:
            again = view["news"] != "none"
            return make_plan(
                goal,
                [
                    ("ask every warehouse we can find, then compare", "takes longer"),
                    ("wait for the partners we had", "the water may run out first")
                    if again
                    else ("ask only the most trusted one", "no second choice"),
                ],
                1, "one source is not enough to rely on", "at least one offer", fails,
            )
        options = [
            (f"take all we can from {o['from']}", f"its trust is only {o['trust']}")
            for o in offers[:2]
        ]
        options.append(("split the order", "more trucks and more to arrange"))
        if len(options) == 2 or _share_of_order(view, offers) < missing:
            chosen, why = len(options), "one broken promise would cost us everything"
        else:
            best = max(offers, key=lambda o: (min(o["kits"], missing), o["trust"]))
            chosen = min(offers.index(best), 1) + 1
            why = f"{best['from']} helps the most, and we can add others after"
        return make_plan(goal, options, chosen, why, "the kits we agreed on", fails)

    def read_replies(self) -> None:
        super().read_replies()
        if self.kit_offers and not self.offers_seen:
            self.offers_seen = True
            self.think_again("the first kit offers are here")

    # Kits are now something to bargain over, and a deal can be for part of the need

    def _find(self, skill: str, label: str, extra: dict) -> str:
        times = self._times_searched.get(label, 0)
        if times >= MAX_SAME_SEARCH:
            self._blocked_in_a_row = MAX_BLOCKED  # the backup rule takes the next turn
            raise Refused(f"you already searched for {label} {times} times")
        self._times_searched[label] = times + 1
        if "pickup_from" in extra:
            offered = self.kit_offers[extra["pickup_from"]]["kits"]
            extra = {**extra, "kits": min(offered, self.need.kits)}
        return super()._find(skill, label, extra)

    def _other_terms(self, decision: Decision) -> dict:
        if "kits" not in decision.details:
            return {}
        kits = decision.details["kits"]
        require(0 < kits <= self.need.kits, f"we still need {self.need.kits} kits")
        return {"kits": kits}

    def _kits_in_deal(self, decision: Decision) -> int:
        kits = detail(decision, "kits")
        most = self.need.kits
        require(0 < kits <= most, f"we still need {most} kits, not {kits}")
        return kits

    def _build_deal(self, decision: Decision) -> Deal:
        return PartDeal(**super()._build_deal(decision).terms(), deliver_to=self.name)

    # After signing, move on to the kits that are still missing

    def _partner_signed(self, message: Message) -> None:
        super()._partner_signed(message)
        if not self.deal_signed:
            return
        deal, self.deal, self.deal_signed = self.deal, None, False
        self.arranged[deal.task] = deal
        self.newly_signed.append(deal)
        left = self.need.kits - deal.total_kits()
        self.need = Need(self._next_task(), left, self.need.deadline)
        self.kit_offers.pop(deal.suppliers[0]["name"], None)
        self.transport_offers, self.bargained_with = {}, []
        self._search_again()
        if left:
            self.note("result", f"{left} kits are still to be arranged")
            return
        for partner in self.kit_offers:
            why = {"why": "we have enough now, so your kits are free for others"}
            self.send(partner, self.need.task, "cancel_deal", why)
        self.kit_offers = {}

    def _not_tried(self) -> list[str]:
        """Kits that can't arrive in time are not worth finding a truck for."""
        too_late = [
            f"transport from {name}"
            for name in self.kit_offers
            if not self._can_arrive_in_time(name)
        ]
        return [step for step in super()._not_tried() if step not in too_late]

    def _can_arrive_in_time(self, warehouse: str) -> bool:
        ready = self.kit_offers[warehouse]["ready"]
        trips = self.relay.world.trips_from(warehouse, ready, to=self.name)
        deadline = minutes(self.need.deadline)
        return any(minutes(trip["arrives"]) <= deadline for trip in trips)

    def _search_again(self) -> None:
        self._times_searched = {}
        self.searched = ["kits"] if self.kit_offers else []

    def _end_deal(self, leaver: str) -> None:
        warehouse = self.deal.suppliers[0]["name"]
        super()._end_deal(leaver)
        self.kit_offers.pop(warehouse, None)  # its promise ended with the deal
        self._search_again()

    # When something goes wrong after signing

    def _partner_said_no(self, message: Message) -> None:
        deal = self.arranged.get(message.task)
        if message.type == "back_out" and deal:
            why = message.content["why"]
            self.check(message.sender, "it to keep its deal", f"it left: {why}", ok=False)
            self.delivery_failed(deal, message.sender, why)
        else:
            super()._partner_said_no(message)

    def delivery_failed(self, deal: Deal, leaver: str, why: str) -> None:
        """A signed delivery is off, so those kits must be arranged again."""
        del self.arranged[deal.task]
        self.relay.control.cancel(deal)
        for partner in deal.partners():
            if partner != leaver:
                reason = {"why": f"{leaver} left, so this delivery is off"}
                self.send(partner, deal.task, "cancel_deal", reason)
        self.refusals.append({"from": leaver, "why": why})
        self.kit_offers.pop(leaver, None)
        self.transport_offers.pop(leaver, None)
        self.need_more(deal.total_kits(), f"{leaver} left a signed delivery: {why}")

    def need_more(self, kits: int, news: str) -> None:
        self.need = replace(self.need, kits=self.need.kits + kits)
        self.news, self.rounds, self.stopped = news, 0, False
        self._search_again()
        if self.need.kits:
            self.think_again(news)

    def loading_checked(self, deal: Deal, warehouse: str, loaded: int) -> None:
        """Compare the loading slip with the deal, and act at once if it is short."""
        promised = deal.total_kits()
        self.check(
            warehouse, f"{promised} kits loaded", f"it loaded {loaded}",
            ok=loaded == promised,
        )
        if loaded < promised:
            self.missing[deal.task] = promised - loaded
            news = f"{warehouse} loaded only {loaded} of {promised} kits"
            self.need_more(promised - loaded, news)

    def change_goal(self, kits: int, deadline: str) -> None:
        """Its own need changed. Signed deliveries stay as they are."""
        self.goal = kits
        coming = sum(
            deal.total_kits() - self.missing.get(task, 0)
            for task, deal in self.arranged.items()
        )
        left = max(0, kits - self.kits_here - coming)
        self.need = Need(self.need.task, 0, deadline)
        self.need_more(left, f"we now need {kits} kits by {deadline}")

    def reroute(self, deal: Deal, ready: str) -> None:
        """The road is gone but the partners are not, so talk about the same deal."""
        del self.arranged[deal.task]
        supplier, truck = deal.suppliers[0], deal.transport
        kits = self.need.kits + deal.total_kits()
        self.need = Need(deal.task, kits, self.need.deadline)
        self.deal, self.rounds, self.stopped = deal, 0, False
        self.kit_offers[supplier["name"]] = {
            "kits": supplier["kits"], "ready": supplier["ready"], "note": "still yours",
        }
        self.requests[truck] = {
            "kits": supplier["kits"], "deadline": self.need.deadline,
            "pickup_from": supplier["name"], "ready": ready,
        }
        self.searched = ["kits", f"transport from {supplier['name']}"]
        self.think_again("the road of a signed delivery is closed")


def _share_of_order(view: dict, offers: list[dict]) -> int:
    """The backup rule's most from one warehouse. Low trust means: not all at once."""
    missing = view["kits_still_to_arrange"]
    trusted = any(offer["trust"] >= LOW_TRUST for offer in offers)
    if trusted or len(offers) < 2:
        return missing
    return (missing + 1) // 2


def _pick_truck(
    view: dict, kit_offer: dict, missing: int, share: int
) -> dict | None:
    """The backup rule's choice of truck, or None if no truck fits."""
    warehouse, facts = kit_offer["from"], view["private_facts"]
    unload = facts["fastest_unload_minutes"]
    rejected = [
        (deal["warehouse"], deal["transport"]) for deal in view["rejected_by_a_person"]
    ]
    trucks = [
        offer
        for offer in view["transport_offers"]
        if offer["pickup_from"] == warehouse
        and (warehouse, offer["from"]) not in rejected
        and minutes(offer["arrival"]) <= minutes(view["goal"]["deadline"])
        and (
            offer["max_unload_minutes"] >= unload
            or offer["from"] not in view["bargained_with"]
        )
    ]
    if not trucks:
        return None
    wanted = min(kit_offer["kits"], missing, share)
    truck = max(trucks, key=lambda o: (min(o["kits"], wanted), o["trust"]))
    name = truck["from"]
    if truck["max_unload_minutes"] < unload:
        return {
            "action": "bargain",
            "reason": f"we need {unload} minutes to unload, not "
            f"{truck['max_unload_minutes']}",
            "partner": name,
            "unload_minutes": unload,
            "note": f"We have only {facts['volunteers']} volunteers. "
            f"Can you wait {unload} minutes?",
        }
    kits = min(truck["kits"], wanted)
    rest = f", and we find the other {missing - kits} after" if kits < missing else ""
    return {
        "action": "propose_deal",
        "reason": f"{warehouse} and {name} can bring {kits} kits by "
        f"{truck['arrival']}{rest}",
        "warehouse": warehouse,
        "transport": name,
        "kits": kits,
        "unload_minutes": unload,
    }


def ready_again(deal: Deal, now: str) -> str:
    """The earliest pickup for a deal that has to be agreed again."""
    return later(deal.suppliers[0]["ready"], add_minutes(now, TIME_TO_AGREE))
