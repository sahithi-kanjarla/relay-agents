"""Hard mode warehouse: it shares its kits, and talks to other warehouses."""

from relay.agents.loop import detail
from relay.agents.shelter import KITS
from relay.agents.thinking import Thinker, make_plan
from relay.agents.warehouse import WarehouseAgent
from relay.brain import Action, Decision, Question
from relay.messages import Message
from relay.rules import require
from relay.world import minutes


ASK = "ask_warehouse"  # one warehouse asks another for help


class HardWarehouse(Thinker, WarehouseAgent):
    """Shares its kits. Code makes sure no kit is promised to two shelters."""

    role = (
        "You run a warehouse in a flood. More than one shelter may want your water "
        "kits, and you may not have enough for all of them. Your goal is to do the "
        "most good with what you have, keep your reserve safe for your own area, "
        "and be known for keeping your promises. Weigh how soon each shelter needs "
        "kits, how many, and whether it has another way to get them. How you share "
        "and bargain is up to you: you can offer less than was asked, hold firm, or "
        "lower an unsigned offer to help someone who needs it more. Facts: you can "
        "offer kits now for any time after you open today, you have no truck, and "
        "most_you_can_offer already leaves out your reserve and your promises, and "
        "your stock and reserve numbers are private, so never write them in a note."
    )
    shelter_actions = {
        "make_offer": Action(
            "offer kits to the shelter that is asking, ready to load from a time; "
            "say in the note why it is not more, if it is less than they asked",
            {"kits": "number", "ready": "text", "note": "text"},
        ),
        "lower_offer": Action(
            "first lower an unsigned offer to another shelter, to free some kits",
            {"shelter": "text", "kits": "number", "note": "text"},
        ),
        "ask_warehouse": Action(
            "before answering, ask another warehouse if it can cover the kits you "
            "can't, so the shelter hears a full plan",
            {"warehouse": "text", "kits": "number", "note": "text"},
        ),
        "say_no": Action("refuse honestly", {"note": "text"}),
    }
    neighbour_actions = {
        "can_cover": Action(
            "tell the other warehouse how many kits you could give that shelter, "
            "and from when",
            {"kits": "number", "ready": "text", "note": "text"},
        ),
        "say_no": Action("you can't help with this", {"note": "text"}),
    }

    def __init__(self, *args, **profile):
        super().__init__(*args, **profile)
        self.waiting: dict[str, Message] = {}  # shelter: request on hold
        self.answers: dict[str, dict[str, dict]] = {}  # shelter: warehouse: its answer
        self.asked_by: dict[str, set[str]] = {}  # shelter: warehouses that asked us
        self.promises: dict[str, dict] = {}  # task: shelter, kits and ready time

    def most_it_can_offer(self) -> int:
        """What is left after promises, and after open offers to other shelters."""
        asking = self._shelter_asking() if self.request else ""
        return max(0, self._not_promised() - sum(self._open_offers(asking).values()))

    def _not_promised(self) -> int:
        promised = sum(promise["kits"] for promise in self.promises.values())
        return self.private["stock"] - self.private["reserve"] - promised

    def _open_offers(self, asking: str) -> dict[str, int]:
        return {
            shelter: offer["kits"]
            for shelter, offer in self.offers.items()
            if shelter != asking
        }

    def look(self) -> dict:
        view = super().look()
        asking = self._shelter_asking()
        most = view["most_you_can_offer"]
        view["private_facts"] = {  # clear names, because the AI mixed these up
            "opens": self.private["opens"],
            "kits_in_the_building": self.private["stock"],
            "of_which_reserve_you_never_give": self.private["reserve"],
        }
        view["your_kits_cover_this_request"] = most >= self.request.content["kits"]
        if self.request.type != ASK:
            view["warehouses_you_can_ask"] = self._can_ask(asking)
            view["other_warehouses_said"] = [
                {"from": name, **answer}
                for name, answer in self.answers.get(asking, {}).items()
            ]
        view["other_shelters_asking"] = [
            {"from": shelter, "kits": m.content["kits"], "deadline": m.content["deadline"]}
            for shelter, m in self.last_requests.items()
            if shelter != asking
        ]
        view["your_unsigned_offers_to_others"] = self._open_offers(asking)
        view["your_signed_promises"] = list(self.promises.values())
        return view

    @staticmethod
    def backup_rule(view: dict) -> dict:
        request, most = view["request"], view["most_you_can_offer"]
        opens = view["private_facts"]["opens"]
        if request["kind"] == ASK:
            return _answer_neighbour(request, most, opens)
        wanted = request["kits"]
        kept, why = 0, ""
        for other in view["other_shelters_asking"]:
            answered = other["from"] in view["your_unsigned_offers_to_others"]
            if not answered and minutes(other["deadline"]) < minutes(request["deadline"]):
                kept += other["kits"]
                why = f"{other['from']} needs {other['kits']} by {other['deadline']}"
        kits = min(wanted, max(0, most - kept))
        if kits < wanted and view["warehouses_you_can_ask"]:
            other, rest = view["warehouses_you_can_ask"][0], wanted - kits
            return {
                "action": "ask_warehouse",
                "reason": f"we can give {kits} of the {wanted}, so we ask {other} "
                f"about the other {rest}",
                "warehouse": other,
                "kits": rest,
                "note": f"{request['from']} needs {rest} more than we can give. "
                "Can you cover it?",
            }
        if kits == 0:
            note = "Sorry, the rest is promised to others or is our reserve."
            return {"action": "say_no", "reason": "no kits are free", "note": note}
        if kits == wanted:
            reason = f"we can cover all {kits} and keep our reserve"
        elif why:
            reason = f"{why}, so we share"
        else:
            reason = f"only {kits} are left after our other promises and our reserve"
        note = f"{kits} kits from {opens}. " + ("" if kits == wanted else f"{reason}. ")
        for said in view["other_warehouses_said"]:
            if kits < wanted and said["kits"]:
                note += f"{said['from']} says it can cover {said['kits']} more."
        return {
            "action": "make_offer", "reason": reason, "kits": kits,
            "ready": opens, "note": note.strip(),
        }

    @staticmethod
    def backup_plan(view: dict, answer: dict) -> dict:
        request, most = view["request"], view["most_you_can_offer"]
        others = [other["from"] for other in view["other_shelters_asking"]]
        wanted = min(request["kits"], most)
        options = [
            (f"give all {wanted} we can", f"nothing left for {others[0]}")
            if others
            else (f"give all {wanted} we can", "less left for a later request"),
            ("give part, and keep some for others", "this shelter must look further"),
            ("say no", "people may go without water"),
        ]
        given = answer.get("kits", 0)
        if answer["action"] == "say_no":
            chosen, why = 3, "we have no free kits to give"
        elif answer["action"] == "ask_warehouse" or given < request["kits"]:
            chosen, why = 2, "we can't cover all of it, but some help is better than none"
        else:
            chosen, why = 1, "we can cover it all and still keep our reserve"
        return make_plan(
            "help the most people and keep our promises", options, chosen, why,
            "the shelter signs or bargains", "keep the kits free for the next request",
        )

    async def check_and_act(self, decision: Decision) -> str:
        if decision.action == "lower_offer":
            return self._lower_offer(decision)
        if decision.action == "ask_warehouse":
            return self._ask_warehouse(decision)
        if decision.action == "can_cover":
            return self._can_cover(decision)
        asking = self.request.sender
        result = await super().check_and_act(decision)
        if decision.action == "say_no":
            self.offers.pop(asking, None)
        return result

    def _lower_offer(self, decision: Decision) -> str:
        shelter, kits = detail(decision, "shelter"), detail(decision, "kits")
        offer = self.offers.get(shelter)
        other = offer is not None and shelter != self.request.sender
        require(other, f"you have no unsigned offer to {shelter}")
        require(0 < kits < offer["kits"], f"it must be 1 to {offer['kits'] - 1} kits")
        lower = {**offer, "kits": kits, "note": detail(decision, "note")}
        self.offers[shelter] = lower
        self.send(shelter, self.last_requests[shelter].task, "offer_kits", lower)
        return f"lowered the offer to {shelter} to {kits} kits; now answer the request"

    # Warehouses talk to each other, so a shelter can hear one full plan

    @property
    def actions(self) -> dict[str, Action]:
        question = self.request is not None and self.request.type == ASK
        return self.neighbour_actions if question else self.shelter_actions

    def _shelter_asking(self) -> str:
        """The shelter this is about, also when another warehouse asks for it."""
        return self.request.content.get("for_shelter", self.request.sender)

    def _can_ask(self, shelter: str) -> list[str]:
        """Warehouses that are found by discovery and not yet talked to about it."""
        found, _ = self.relay.registry.search(
            KITS, self.relay.trust, self.relay.control.stopped
        )
        talked = {self.name, *self.answers.get(shelter, {})}
        talked |= self.asked_by.get(shelter, set())
        return [name for name in found if name not in talked]

    def _ask_warehouse(self, decision: Decision) -> str:
        shelter = self.request.sender
        other, kits = detail(decision, "warehouse"), detail(decision, "kits")
        can_ask = self._can_ask(shelter)
        require(other in can_ask, f"you can only ask one of {can_ask}")
        most = self.request.content["kits"]
        require(0 < kits <= most, f"the shelter asked for {most} kits")
        question = {
            "for_shelter": shelter,
            "kits": kits,
            "deadline": self.request.content["deadline"],
            "note": decision.details.get("note", ""),
        }
        self.send(other, self.request.task, ASK, question)
        self.waiting[shelter] = self.request
        self.request = None
        return f"waiting for {other} before answering {shelter}"

    def _can_cover(self, decision: Decision) -> str:
        """An honest answer, not a promise: only a signed deal holds kits."""
        answer = {**self.make_offer(decision), "for_shelter": self._shelter_asking()}
        self.send(self.request.sender, self.request.task, "can_cover", answer)
        self.request = None
        return "told the other warehouse what we can cover"

    async def work_on(self, request: Message) -> None:
        self.think_again(f"{request.sender} sent us: {request.type}")
        if request.type == "ask_for_offer":  # a new need, so old answers don't count
            self.answers.pop(request.sender, None)
        await super().work_on(request)

    async def answer_collected(self) -> None:
        for message in self.unread:
            if message.type == ASK:
                shelter = message.content["for_shelter"]
                self.asked_by.setdefault(shelter, set()).add(message.sender)
        await super().answer_collected()

    async def other_message(self, message: Message) -> None:
        if message.type == ASK:
            await self.work_on(message)
        elif message.type in ("can_cover", "say_no"):
            for shelter, request in list(self.waiting.items()):
                if request.task == message.task:
                    await self._heard(shelter, message.sender, message.content)

    async def _heard(self, shelter: str, name: str, content: dict) -> None:
        self.answers.setdefault(shelter, {})[name] = {
            "kits": content.get("kits", 0),
            "ready": content.get("ready"),
            "note": content.get("note") or content.get("why", ""),
        }
        await super().work_on(self.waiting.pop(shelter))

    async def stop_waiting(self) -> None:
        """Nobody answered, for example because a person stopped them."""
        for shelter in list(self.waiting):
            for name in self._can_ask(shelter) or ["the other warehouse"]:
                self.answers.setdefault(shelter, {})[name] = {
                    "kits": 0, "ready": None, "note": "no answer",
                }
            await super().work_on(self.waiting.pop(shelter))

    # Promises

    def problem_with(self, proposal: Message) -> str:
        supplier = proposal.content["suppliers"][0]
        promise = self.promises.get(proposal.task)
        if promise:  # a new route for a deal we already signed
            same = supplier["kits"] <= promise["kits"]
            return "" if same else "we promised fewer kits than that"
        if supplier["kits"] > self._not_promised():
            return "those kits are no longer free"
        return super().problem_with(proposal)

    def signed(self, proposal: Message) -> None:
        supplier = proposal.content["suppliers"][0]
        self.promises[proposal.task] = {
            "shelter": proposal.sender, "kits": supplier["kits"],
            "ready": supplier["ready"],
        }
        self.offers.pop(proposal.sender, None)
        self.last_requests.pop(proposal.sender, None)

    def release(self, message: Message) -> None:
        super().release(message)
        if self.promises.pop(message.task, None):
            why = f"it cancelled: {message.content['why']}"
            self.check(message.sender, "it to keep the deal", why, ok=False)
        self.last_requests.pop(message.sender, None)

    def load(self, promised: int) -> int:
        """Some boxes may turn out to be spoiled. Even then it keeps its reserve."""
        spoiled = self.private.get("spoiled", 0)
        good = self.private["stock"] - spoiled - self.private["reserve"]
        return min(promised, max(0, good)) if spoiled else promised

    async def find_spoiled(self, promised: int, loaded: int) -> None:
        """Correct its own count, so it doesn't promise those kits again."""
        spoiled = self.private.pop("spoiled", 0)
        if spoiled:
            found = f"we could load only {loaded}, because {spoiled} were spoiled"
            self.check("our own stock", f"{promised} good kits", found, ok=False)
            await self.lose_kits(spoiled, f"{spoiled} kits in our stock are spoiled")

    def loaded(self, task: str, kits: int) -> None:
        """The kits have left, so they are no longer stock or a promise."""
        self.promises.pop(task, None)
        self.private["stock"] -= kits

    def leave_deal(self, task: str, why: str, kits_gone: bool) -> None:
        promise = self.promises.pop(task)
        if kits_gone:
            self.private["stock"] -= promise["kits"]
        self.send(promise["shelter"], task, "back_out", {"why": why})

    async def lose_kits(self, kits: int, why: str) -> None:
        """Some stock is gone. If promises can't all be kept, it must choose."""
        self.private["stock"] = max(0, self.private["stock"] - kits)
        while self.promises and self._not_promised() < 0:
            view = {
                "clock": self.relay.world.now,
                "news": why,
                "kits_you_are_short": -self._not_promised(),
                "your_signed_promises": self._promises_with_deadlines(),
            }
            drop = Action(
                "break one signed promise, because you can't keep them all",
                {"shelter": "text", "note": "text"},
            )
            question = Question(self.role, {"drop_promise": drop}, view)
            decision = await self.relay.brain.decide(question, _drop_the_latest)
            self.note(
                "decision",
                f"{decision.action}: {decision.reason}",
                source=decision.source, what=decision.action,
                why=decision.reason, data=decision.details,
            )
            chosen = [
                task
                for task, promise in self.promises.items()
                if promise["shelter"] == decision.details.get("shelter")
            ]
            task = (chosen or list(self.promises))[0]
            self.leave_deal(task, decision.details.get("note", why), kits_gone=False)

    def _promises_with_deadlines(self) -> list[dict]:
        return [
            {**promise, "deadline": self.deadlines.get(promise["shelter"], "18:00")}
            for promise in self.promises.values()
        ]

    @property
    def deadlines(self) -> dict[str, str]:
        """What each shelter said its deadline was, from its messages to us."""
        return {
            message.sender: message.content["deadline"]
            for message in self.relay.network.inbox(self.name)
            if "deadline" in message.content
        }


def _answer_neighbour(request: dict, most: int, opens: str) -> dict:
    """The backup rule for a question from another warehouse."""
    kits = min(request["kits"], most)
    if kits == 0:
        why = "we have nothing free either"
        return {"action": "say_no", "reason": why, "note": why}
    return {
        "action": "can_cover",
        "reason": f"we have {kits} kits free for {request['for_shelter']}",
        "kits": kits,
        "ready": opens,
        "note": f"Yes, we can give them {kits} from {opens}.",
    }


def _drop_the_latest(view: dict) -> dict:
    promise = max(view["your_signed_promises"], key=lambda p: minutes(p["deadline"]))
    return {
        "action": "drop_promise",
        "reason": f"{promise['shelter']} has the most time to find other kits",
        "shelter": promise["shelter"],
        "note": "Some of our kits are lost, so we can't keep this promise. Sorry.",
    }
