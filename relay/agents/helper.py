"""What warehouse and logistics agents share: they answer the shelter.

They run a smaller loop: one request comes in, one answer goes out.
"""

from relay.agents.loop import LoopAgent
from relay.brain import Decision
from relay.messages import Message


class HelperAgent(LoopAgent):
    offer_type = ""  # the message type of this agent's offers

    def __init__(self, *args, **profile):
        super().__init__(*args, **profile)
        self.request: Message | None = None  # the message waiting for an answer
        self.last_requests: dict[str, Message] = {}  # shelter: what it last asked
        self.unread: list[Message] = []  # collected, but not yet answered
        self.trouble = ""  # something that breaks the deal it signed
        self.offers: dict[str, dict] = {}  # shelter: the last offer made to it

    async def answer_messages(self) -> None:
        if self.name in self.relay.trust.blocked | self.relay.control.stopped:
            return
        self.collect_messages()
        await self.answer_collected()

    def collect_messages(self) -> None:
        self.unread += self.new_messages()

    async def answer_collected(self) -> None:
        messages, self.unread = self.unread, []
        for message in messages:  # know about every request before answering one
            if message.type in ("ask_for_offer", "bargain"):
                self.last_requests[message.sender] = message
        for message in messages:
            if message.type == "propose_deal":
                self.sign_or_refuse(message)
            elif message.type == "cancel_deal":
                self.release(message)
            elif message.type in ("ask_for_offer", "bargain"):
                await self.work_on(message)
            else:
                await self.other_message(message)

    async def other_message(self, message: Message) -> None:
        """Hard mode warehouses also talk to each other."""

    async def work_on(self, request: Message) -> None:
        """Go round the loop until this request has an answer."""
        self.request = request
        self.rounds = 0
        while self.request is not None:
            if self.name in self.relay.control.stopped and not self.trouble:
                self.request = None  # stopped on its own, so others carry on
                return
            await self.take_turn()

    def look(self) -> dict:
        return {
            "clock": self.relay.world.now,
            "private_facts": self.private,
            "request": {
                "from": self.request.sender,
                "kind": self.request.type,
                **self.request.content,
            },
            "your_last_offer": self.offers.get(self.request.sender),
            "trouble": self.trouble or "none",
            "your_last_steps": self.memory,
        }

    async def check_and_act(self, decision: Decision) -> str:
        request = self.request
        if decision.action == "say_no":
            self.send(request.sender, request.task, "say_no", self._no(decision))
            result = "said no"
        else:
            offer = self.make_offer(decision)
            type = "change_route" if self.trouble else self.offer_type
            self.send(request.sender, request.task, type, offer)
            self.offers[request.sender] = offer
            result = "offer sent"
        self.request = None
        return result

    def _no(self, decision: Decision) -> dict:
        return {
            "why": decision.details.get("note", decision.reason),
            "pickup_from": self.request.content.get("pickup_from"),
        }

    def sign_or_refuse(self, proposal: Message) -> None:
        """Code decides this one: sign only a deal that matches its own offer.

        The network checks the signature on the reply, and the reply contains
        the whole deal, so the reply itself is the agent's signature.
        """
        problem = self.problem_with(proposal)
        if problem:
            why = {"why": problem, "pickup_from": None}
            self.send(proposal.sender, proposal.task, "say_no", why)
        else:
            self.send(proposal.sender, proposal.task, "sign_deal", proposal.content)
            self.signed(proposal)

    def problem_with(self, proposal: Message) -> str:
        """Why this deal can't be signed, or "" if it can."""
        offer = self.offers.get(proposal.sender)
        if offer is None or not self.deal_matches_offer(proposal.content, offer):
            return "the deal does not match my offer"
        return ""

    def signed(self, proposal: Message) -> None:
        """Hard mode remembers here what it has promised."""

    def release(self, message: Message) -> None:
        """The shelter doesn't need us any more, so the offer is free again."""
        self.offers.pop(message.sender, None)

    def stop_and_ask_person(self, why: str) -> None:
        self.note("result", f"stopped and needs a person: {why}")
        no = {"why": why, "pickup_from": self.request.content.get("pickup_from")}
        self.send(self.request.sender, self.request.task, "say_no", no)
        self.request = None

    # Each kind of helper fills in these two.

    def make_offer(self, decision: Decision) -> dict:
        """Turn the decision into an offer, or refuse one it can't keep."""
        raise NotImplementedError

    def deal_matches_offer(self, deal: dict, offer: dict) -> bool:
        raise NotImplementedError
