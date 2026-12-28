"""Check every message, then deliver it. Agents never talk directly.

An agent first connects by proving it holds its own key. So even when a
message is a fake, Relay knows which agent really sent it.
"""

import secrets
from collections.abc import Callable

from relay import identity
from relay.control import Control
from relay.messages import Message
from relay.registry import Refused, Registry
from relay.trust import IMPERSONATION, Trust


class Network:
    def __init__(self, registry: Registry, trust: Trust, control: Control):
        self.registry = registry
        self.trust = trust
        self.control = control
        self._connections: dict[str, str] = {}  # secret connection id: agent name
        self._inboxes: dict[str, list[Message]] = {}
        self._used_numbers: set[str] = set()

    def connect(self, name: str, sign: Callable[[dict], str]) -> str:
        """Ask the agent to sign a random value, which only its key can do."""
        challenge = {"connect to Relay": secrets.token_hex(16)}
        key = self.registry.find(name).agent_key
        if not identity.is_signed_by(key, challenge, sign(challenge)):
            raise Refused(f"this is not {name}'s key")
        connection = secrets.token_hex(16)
        self._connections[connection] = name
        return connection

    def send(self, message: Message, connection: str = "") -> None:
        """Deliver the message, or raise Refused and deliver nothing."""
        really_from = self._connections.get(connection)
        if really_from is not None:
            self._check_connection(really_from, message)
        self._check(message)
        if really_from is None:
            raise Refused("connect to Relay before sending messages")
        self._used_numbers.add(message.number)
        if message.type == "review":
            self._count_review(message)
        self._inboxes.setdefault(message.receiver, []).append(message)

    def inbox(self, name: str) -> list[Message]:
        return list(self._inboxes.get(name, []))

    def _check_connection(self, really_from: str, message: Message) -> None:
        if really_from in self.trust.blocked:
            raise Refused(f"{really_from} is blocked")
        if self.control.is_stopped(really_from):
            raise Refused(f"{really_from} was stopped by a person")
        if message.sender != really_from:
            self.trust.change(
                really_from, IMPERSONATION, f"pretended to be {message.sender}"
            )
            self.trust.blocked.add(really_from)
            raise Refused(f"{really_from} pretended to be {message.sender}")

    def _check(self, message: Message) -> None:
        sender = self.registry.find(message.sender)
        self.registry.find(message.receiver)
        # The key comes from the saved profile, never from the message itself.
        if not identity.is_signed_by(
            sender.agent_key, message.signed_part(), message.signature
        ):
            raise Refused(f"the signature does not match {message.sender}'s key")
        if message.number in self._used_numbers:
            raise Refused("this message was already sent once")
        if message.type not in sender.permissions:
            raise Refused(f"{message.sender} is not allowed to {message.type}")

    def _count_review(self, message: Message) -> None:
        reviewer = self.registry.find(message.sender)
        about = self.registry.find(message.receiver)
        problem = self.trust.review(
            task=message.task,
            reviewer=reviewer.name,
            about=about.name,
            good=message.content["good"],
            same_owner=reviewer.owner_key == about.owner_key,
        )
        if problem:
            raise Refused(f"review rejected: {problem}")
