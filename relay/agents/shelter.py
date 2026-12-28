"""The shelter agent leads: it finds partners, bargains, and replans."""

from dataclasses import replace

from relay.agents.loop import LoopAgent, detail
from relay.brain import Action, Decision
from relay.messages import Message
from relay.rules import Deal, Need, check_deal, require
from relay.world import add_minutes, later, minutes

KITS, TRANSPORT = "supply water kits", "transport"
TIME_TO_AGREE = 15  # minutes to leave for bargaining before a pickup


class ShelterAgent(LoopAgent):
    role = (
        "You run a school shelter in a flood. Your goal is to get enough water kits "
        "to your people before the deadline, with partners you can rely on, even if "
        "something goes wrong on the way. You choose who to work with, how to "
        "bargain and how to replan. Compare the offers you have, and say why your "
        "choice beats the others. Facts: you need one warehouse and one transport "
        "company, no warehouse has its own truck, and a person approves each deal."
    )
    actions = {
        "find_kits": Action(
            "search the network for warehouses and ask them for offers", {}
        ),
        "find_transport": Action(
            "search for transport from one warehouse that has offered kits",
            {"warehouse": "text"},
        ),
        "bargain": Action(
            "answer an offer with a request, question or promise; give "
            "unload_minutes when it is about transport",
            {"partner": "text", "unload_minutes": "number or null", "note": "text"},
        ),
        "propose_deal": Action(
            "put a deal to a person and then the partners, or accept a new route",
            {"warehouse": "text", "transport": "text", "unload_minutes": "number"},
        ),
        "ask_person": Action(
            "stop and ask a person for help, only if nothing else can work",
            {"note": "text"},
        ),
    }

    def __init__(self, *args, **profile):
        super().__init__(*args, **profile)
        self.need: Need | None = None
        self.requests: dict[str, dict] = {}  # what each partner was last asked
        self.kit_offers: dict[str, dict] = {}
        self.transport_offers: dict[str, dict] = {}
        self.refusals: list[dict] = []
        self.searched: list[str] = []
        self.bargained_with: list[str] = []
        self.rejected_deals: list[dict] = []
        self.deal: Deal | None = None  # the approved deal
        self.signatures: dict[str, str] = {}
        self.deal_signed = False
        self.stopped = False
        self.news = "none"  # the latest surprise it was told about
        self.outcome = ""

    def start(self, need: Need) -> None:
        """Begin a new search. Offers for an earlier need no longer count."""
        self.need = need
        self.kit_offers, self.transport_offers = {}, {}
        self.refusals, self.searched, self.bargained_with = [], [], []
        self.deal, self.deal_signed = None, False
        self.note("message", f"needs {need.kits} water kits by {need.deadline}")

    # Look

    def look(self) -> dict:
        self._drop_late_offers()
        return {
            "clock": self.relay.world.now,
            "goal": {"kits": self.need.kits, "deadline": self.need.deadline},
            "private_facts": self.private,
            "searches_done": self.searched,
            "not_tried_yet": self._not_tried(),
            "kit_offers": [
                {**offer, "earliest_arrival": self._earliest_arrival(offer)}
                for offer in self._with_trust(self.kit_offers)
            ],
            "transport_offers": self._with_trust(self.transport_offers),
            "refusals": self.refusals,
            "bargained_with": self.bargained_with,
            "rejected_by_a_person": self.rejected_deals,
            "signed_deal": self.deal.terms() if self.deal else None,
            "news": self.news,
            "your_last_steps": self.memory,
        }

    def _drop_late_offers(self) -> None:
        """Forget transport that can no longer arrive when it promised."""
        for name, offer in list(self.transport_offers.items()):
            warehouse = offer["pickup_from"]
            ready = self.requests[name]["ready"]
            still_possible = any(
                trip["route"] == offer["route"]
                and minutes(trip["arrives"]) <= minutes(offer["arrival"])
                for trip in self.relay.world.trips_from(warehouse, ready, to=self.name)
            )
            if not still_possible:
                del self.transport_offers[name]
                self.note("result", f"{name}'s offer is out of date")
                search = f"transport from {warehouse}"
                self.searched = [done for done in self.searched if done != search]

    def _not_tried(self) -> list[str]:
        """Searches that could still help, so it can't give up too early."""
        if not self.searched:
            return ["kits"]
        useful = [f"transport from {name}" for name in sorted(self.kit_offers)]
        return [search for search in useful if search not in self.searched]

    def _earliest_arrival(self, offer: dict) -> str:
        """Work out the time in code, so the AI doesn't have to do sums."""
        trips = self.relay.world.trips_from(
            offer["from"], offer["ready"], to=self.name
        )
        return trips[0]["arrives"] if trips else "no road"

    def _with_trust(self, offers: dict[str, dict]) -> list[dict]:
        return [
            {"from": name, "trust": self.relay.trust.score(name), **offer}
            for name, offer in sorted(offers.items())
        ]

    # Decide, when there is no AI answer

    @staticmethod
    def backup_rule(view: dict) -> dict:
        kits = view["goal"]["kits"]
        if not view["searches_done"]:
            return {"action": "find_kits", "reason": "we have no kits yet"}

        rejected = [
            (deal["warehouse"], deal["transport"])
            for deal in view["rejected_by_a_person"]
        ]
        big_enough = [o for o in view["kit_offers"] if o["kits"] >= kits]
        for kit_offer in sorted(big_enough, key=lambda o: (o["ready"], -o["trust"])):
            warehouse = kit_offer["from"]
            if f"transport from {warehouse}" not in view["searches_done"]:
                return {
                    "action": "find_transport",
                    "reason": f"{warehouse} has the kits, but they need a truck",
                    "warehouse": warehouse,
                }
            facts = view["private_facts"]
            unload = facts["fastest_unload_minutes"]
            usable = [
                o
                for o in view["transport_offers"]
                if o["pickup_from"] == warehouse
                and o["kits"] >= kits
                and (warehouse, o["from"]) not in rejected
            ]
            if not usable:
                continue
            truck = max(usable, key=lambda o: o["trust"])
            if truck["max_unload_minutes"] < unload:
                if truck["from"] in view["bargained_with"]:
                    continue  # we asked, and it could not give us longer
                return {
                    "action": "bargain",
                    "reason": f"we need {unload} minutes to unload, not "
                    f"{truck['max_unload_minutes']}",
                    "partner": truck["from"],
                    "unload_minutes": unload,
                    "note": f"We have {facts['volunteers']} volunteers and need "
                    f"{unload} minutes to unload. Can you wait?",
                }
            return {
                "action": "propose_deal",
                "reason": f"{warehouse} and {truck['from']} meet the need in time",
                "warehouse": warehouse,
                "transport": truck["from"],
                "unload_minutes": unload,
            }
        why = "no mix of offers gets the kits here in time"
        return {"action": "ask_person", "reason": why, "note": why}

    # Check and act

    async def check_and_act(self, decision: Decision) -> str:
        if decision.action == "find_kits":
            return self._find(KITS, "kits", {})
        if decision.action == "find_transport":
            return self._find_transport(detail(decision, "warehouse"))
        if decision.action == "bargain":
            return self._bargain(decision)
        if decision.action == "propose_deal":
            return await self._propose_deal(decision)
        not_tried = self._not_tried()
        require(not not_tried, f"you have not tried {', '.join(not_tried)}")
        why = decision.details.get("note", decision.reason)
        self.stop_and_ask_person(why)
        return "waiting for a person"

    def _find(self, skill: str, label: str, extra: dict) -> str:
        """Search the network, then ask up to three agents for an offer."""
        found, ruled_out = self.relay.registry.search(
            skill, self.relay.trust, self.relay.control.stopped
        )
        for name, why in ruled_out:
            self.note("discovery", f"ruled out {name}: {why}")
        require(bool(found), f"nobody on Relay can {skill}")
        self.searched.append(label)
        for name in found:
            score = self.relay.trust.score(name)
            self.note("discovery", f"found {name}, trust {score}")
            request = {"kits": self.need.kits, "deadline": self.need.deadline, **extra}
            self._ask(name, "ask_for_offer", request)
        return f"asked {', '.join(found)} for offers"

    def _find_transport(self, warehouse: str) -> str:
        require(warehouse in self.kit_offers, f"{warehouse} has not offered kits")
        already = [
            name
            for name, offer in self.transport_offers.items()
            if offer["pickup_from"] == warehouse
        ]
        require(not already, f"{', '.join(already)} already offered; bargain instead")
        ready = later(
            self.kit_offers[warehouse]["ready"],
            add_minutes(self.relay.world.now, TIME_TO_AGREE),
        )
        pickup = {"pickup_from": warehouse, "ready": ready}
        # Old transport offers were for a different pickup.
        self.transport_offers.clear()
        self.bargained_with = [n for n in self.bargained_with if n in self.kit_offers]
        return self._find(TRANSPORT, f"transport from {warehouse}", pickup)

    def _bargain(self, decision: Decision) -> str:
        partner = detail(decision, "partner")
        offered = partner in self.kit_offers or partner in self.transport_offers
        require(offered, f"{partner} has made no offer to bargain over")
        request = {**self.requests[partner], "note": detail(decision, "note")}
        request.update(self._other_terms(decision))
        if "unload_minutes" in decision.details:
            request["unload_minutes"] = self._unload_minutes(decision)
        self._ask(partner, "bargain", request)
        if partner not in self.bargained_with:
            self.bargained_with.append(partner)
        return f"sent our terms to {partner}"

    def _other_terms(self, decision: Decision) -> dict:
        """Hard mode also bargains over the number of kits."""
        return {}

    def _kits_in_deal(self, decision: Decision) -> int:
        """Hard mode can ask for only part of the need."""
        return self.need.kits

    def _ask(self, partner: str, type: str, request: dict) -> None:
        self.requests[partner] = request
        self.send(partner, self.need.task, type, request)

    def _unload_minutes(self, decision: Decision) -> int:
        chosen = detail(decision, "unload_minutes")
        fastest = self.private["fastest_unload_minutes"]
        require(
            chosen >= fastest,
            f"our volunteers need {fastest} minutes or more to unload, not {chosen}; "
            "bargain with the transport company or pick another offer",
        )
        return chosen

    async def _propose_deal(self, decision: Decision) -> str:
        deal = self._build_deal(decision)
        require(
            deal.terms() not in [d["terms"] for d in self.rejected_deals],
            "a person already rejected this exact deal",
        )
        known = self.relay.control.already_approved(deal)
        no_because = await self.relay.control.approve(deal)
        await self.relay.control.wait_while_stopped(self.name)
        if no_because:
            self.rejected_deals.append(
                {
                    "warehouse": deal.suppliers[0]["name"],
                    "transport": deal.transport,
                    "why": no_because,
                    "terms": deal.terms(),
                }
            )
            return f"a person rejected the deal: {no_because}"
        words = "still approved: same partners and kits" if known else "deal approved"
        self.note("approval", words)
        self._tell_dropped_partners(deal)
        self.deal, self.signatures = deal, {}
        for partner in deal.partners():
            self.send(partner, deal.task, "propose_deal", deal.terms())
        return "deal approved, waiting for signatures"

    def _tell_dropped_partners(self, new_deal: Deal) -> None:
        """Release partners of the old deal who are not in the new one."""
        if self.deal is None:
            return
        for partner in self.deal.partners():
            if partner not in new_deal.partners():
                why = {"why": "our plan changed, so you are free"}
                self.send(partner, self.need.task, "cancel_deal", why)

    def _build_deal(self, decision: Decision) -> Deal:
        warehouse = detail(decision, "warehouse")
        transport = detail(decision, "transport")
        for name in (warehouse, transport):
            require(name not in self.relay.trust.blocked, f"{name} is blocked")
            running = name not in self.relay.control.stopped
            require(running, f"{name} was stopped by a person")
        require(warehouse in self.kit_offers, f"{warehouse} has not offered kits")
        require(
            transport in self.transport_offers, f"{transport} has not offered transport"
        )
        trip = self.transport_offers[transport]
        require(
            trip["pickup_from"] == warehouse,
            f"{transport} offered to collect from {trip['pickup_from']}",
        )
        supplier = {
            "name": warehouse,
            "kits": self._kits_in_deal(decision),
            "ready": self.requests[transport]["ready"],  # the pickup time we agreed
        }
        deal = Deal(
            task=self.need.task,
            suppliers=[supplier],
            transport=transport,
            route=trip["route"],
            arrival=trip["arrival"],
            unload_minutes=self._unload_minutes(decision),
        )
        need = replace(self.need, kits=supplier["kits"])
        check_deal(deal, need, self.kit_offers, trip, self.relay.world, self.name)
        return deal

    # See the replies

    def read_replies(self) -> None:
        for message in self.new_messages():
            if message.sender not in self.requests:
                self.note("result", f"ignored {message.sender}: we never asked it")
            elif message.type == "offer_kits":
                self.kit_offers[message.sender] = message.content
            elif message.type == "offer_transport":
                self.transport_offers[message.sender] = message.content
            elif message.type == "change_route":
                self._route_changed(message)
            elif message.type in ("say_no", "back_out"):
                self._partner_said_no(message)
            elif message.type == "sign_deal":
                self._partner_signed(message)

    def _partner_said_no(self, message: Message) -> None:
        self.refusals.append({"from": message.sender, **message.content})
        self.kit_offers.pop(message.sender, None)
        self.transport_offers.pop(message.sender, None)
        if self.deal and message.sender in self.deal.partners():
            self._end_deal(message.sender)
            self.news = f"{message.sender} left the deal: {message.content['why']}"

    def _end_deal(self, leaver: str) -> None:
        """A cancelled deal takes its approval with it."""
        self.relay.control.cancel(self.deal)
        for partner in self.deal.partners():
            if partner != leaver:
                why = {"why": f"{leaver} left, so this deal is off"}
                self.send(partner, self.need.task, "cancel_deal", why)
        self.deal, self.deal_signed = None, False
        self.searched = ["kits"]  # things changed, so old searches are worth redoing
        self.transport_offers = {
            name: offer
            for name, offer in self.transport_offers.items()
            if offer["pickup_from"] != leaver
        }

    def _route_changed(self, message: Message) -> None:
        self.transport_offers[message.sender] = message.content
        self.deal_signed = False
        self.news = (
            f"{message.sender} can't keep the signed route and now offers the "
            f"{message.content['route']}, arriving at {message.content['arrival']}"
        )

    def _partner_signed(self, message: Message) -> None:
        """The network already checked that the partner signed this message."""
        if self.deal is None or message.content != self.deal.terms():
            self.note("result", f"ignored {message.sender}: it signed another deal")
            return
        self.signatures[message.sender] = message.signature
        if set(self.signatures) == set(self.deal.partners()):
            self.deal_signed = True
            self.rounds = 0  # a new problem later gets its own rounds
            self.news = "none"
            self.note("result", "deal signed by all partners")

    def review(self, partner: str, good: bool, task: str = "") -> None:
        """Say whether a partner kept its promise, after a finished delivery."""
        self.send(partner, task or self.need.task, "review", {"good": good})

    def stop_and_ask_person(self, why: str) -> None:
        self.stopped = True
        self.outcome = f"stopped and needs a person: {why}"
        self.note("result", self.outcome)
