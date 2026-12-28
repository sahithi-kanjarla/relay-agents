"""The loop every agent runs: look, decide, check, act, see the result."""

from relay.agents.base import Agent
from relay.brain import Action, Decision, Question, use_backup
from relay.messages import Message
from relay.registry import Refused
from relay.services import Relay
from relay.store import Step
from relay.world import minutes

MAX_ROUNDS = 12
MAX_BLOCKED = 3  # blocked this often in a row, the backup rule takes a turn
MEMORY = 4  # how many of its own past steps an agent sees


class LoopAgent(Agent):
    role = ""  # who it is, in words for the AI
    actions: dict[str, Action] = {}  # what the AI may pick from

    def __init__(self, relay: Relay, private: dict, **profile):
        super().__init__(**profile)
        self.relay = relay
        self.private = private  # facts only this agent knows
        self.rounds = 0
        self.last_result = "nothing yet"
        self.memory: list[str] = []  # what it did, and what happened
        self._blocked_in_a_row = 0
        self._messages_read = 0

    @property
    def name(self) -> str:
        return self.profile.name

    async def take_turn(self) -> None:
        """Go round the loop once."""
        control = self.relay.control
        await control.wait_while_stopped(self.name)
        stops_before = control.times_stopped(self.name)
        self.rounds += 1
        if self.rounds > MAX_ROUNDS:
            self.stop_and_ask_person(f"no result after {MAX_ROUNDS} rounds")
            return
        view = {**self.look(), **self.thinking_view()}
        question = Question(self.role, self.actions, view, plan=self.wants_plan)
        if self._blocked_in_a_row >= MAX_BLOCKED:
            decision = use_backup(self.backup, view, ", because the AI was stuck")
        else:
            self.relay.thinking.add(self.name)
            decision = await self.relay.brain.decide(question, self.backup)
            self.relay.thinking.discard(self.name)
        if control.times_stopped(self.name) != stops_before:
            self.note("stop", "stopped while thinking, so its answer was thrown away")
            return
        self.keep_plan(decision)
        self.note(
            "decision",
            f"{decision.action}: {decision.reason}",
            source=decision.source,
            what=decision.action,
            why=decision.reason,
            data=decision.details,
        )
        try:
            self.last_result = await self.check_and_act(decision)
            self._blocked_in_a_row = 0
        except Refused as reason:
            self.last_result = f"BLOCKED, try something else: {reason}"
            self._blocked_in_a_row += 1
        self.memory.append(f"you chose {decision.action}, and then: {self.last_result}")
        self.memory = self.memory[-MEMORY:]
        self.note("result", self.last_result)

    # Each kind of agent fills in these four.

    def look(self) -> dict:
        """What this agent can see: messages, the clock and its private facts."""
        raise NotImplementedError

    async def check_and_act(self, decision: Decision) -> str:
        """Do the action and say what changed, or raise Refused."""
        raise NotImplementedError

    @staticmethod
    def backup_rule(view: dict) -> dict:
        """A simple decision for when no AI answer is available."""
        raise NotImplementedError

    def stop_and_ask_person(self, why: str) -> None:
        raise NotImplementedError

    # Hard mode agents also plan, check and remember. See thinking.py.

    wants_plan = False

    def thinking_view(self) -> dict:
        return {}

    def keep_plan(self, decision: Decision) -> None:
        pass

    def backup(self, view: dict) -> dict:
        return self.backup_rule(view)

    def count(self, kits: int) -> int:
        """Count the kits at a handover. An honest agent says what it sees."""
        return kits

    # Small helpers.

    def new_messages(self) -> list[Message]:
        """Messages that arrived since this agent last looked."""
        inbox = self.relay.network.inbox(self.name)
        new = inbox[self._messages_read :]
        self._messages_read = len(inbox)
        return new

    def send(self, receiver: str, task: str, type: str, content: dict) -> None:
        message = self.write(receiver, task, type, content, self.relay.world.now)
        self.post(message)
        words = "the full deal" if "suppliers" in content else _in_words(content)
        self.note(
            "message",
            f"{type} to {receiver}: {words}",
            to=receiver,
            what=type,
            why=content.get("why") or content.get("note") or "",
            data=content,
        )

    def note(self, kind: str, text: str, **event) -> None:
        """Save one step. "event" can hold source, to, what, why and data."""
        self.relay.store.add(Step(self.relay.world.now, self.name, kind, text, **event))


def detail(decision: Decision, name: str):
    """Get a detail the action needs, or refuse if it was left out."""
    if name not in decision.details:
        raise Refused(f"{decision.action} needs {name}")
    return decision.details[name]


def time_detail(decision: Decision, name: str) -> str:
    """Get a detail that must be a time such as 15:20."""
    value = detail(decision, name)
    try:
        minutes(value)
    except ValueError:
        raise Refused(f"{name} must look like 15:20, not {value}") from None
    return value


def _in_words(content: dict) -> str:
    return ", ".join(f"{key} {value}" for key, value in content.items())
