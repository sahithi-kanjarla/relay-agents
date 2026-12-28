"""What every agent has: a public profile and its own private key."""

import uuid
from dataclasses import asdict, replace

from relay import identity
from relay.messages import Message
from relay.network import Network
from relay.registry import Profile


class Owner:
    """A person or group that runs agents and signs their profiles."""

    def __init__(self, name: str):
        self.name = name
        self._private_key = identity.new_private_key()
        self.public_key = identity.public_key_of(self._private_key)

    def sign_profile(self, profile: Profile) -> str:
        return identity.sign(self._private_key, asdict(profile))


class Agent:
    def __init__(self, name: str, owner: Owner, skills: tuple, permissions: tuple):
        self.owner = owner
        self._private_key = identity.new_private_key()
        self.profile = Profile(
            name=name,
            owner=owner.name,
            skills=skills,
            permissions=permissions,
            agent_key=identity.public_key_of(self._private_key),
            owner_key=owner.public_key,
        )

    def connect(self, network: Network) -> None:
        """Prove to Relay which agent this is, once, before sending anything."""
        self._network = network
        self._connection = network.connect(
            self.profile.name, lambda data: identity.sign(self._private_key, data)
        )

    def post(self, message: Message) -> None:
        """Send a message through this agent's own connection."""
        self._network.send(message, self._connection)

    def write(
        self, receiver: str, task: str, type: str, content: dict, time: str
    ) -> Message:
        """Write a message and sign it with this agent's own key."""
        message = Message(
            sender=self.profile.name,
            receiver=receiver,
            task=task,
            type=type,
            content=content,
            time=time,
            number=str(uuid.uuid4()),
        )
        return self.sign_message(message)

    def sign_message(self, message: Message) -> Message:
        signature = identity.sign(self._private_key, message.signed_part())
        return replace(message, signature=signature)
