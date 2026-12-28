"""The shape of a message. Every message between agents looks like this."""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Message:
    sender: str
    receiver: str
    task: str
    type: str  # what the sender is doing, such as "offer_kits"
    content: dict
    time: str  # the simulated clock, such as "15:20"
    number: str  # used once, so an old message can't be sent again
    signature: str = ""

    def signed_part(self) -> dict:
        """Everything except the signature, because it can't sign itself."""
        data = asdict(self)
        del data["signature"]
        return data
