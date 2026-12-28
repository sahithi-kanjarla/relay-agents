"""The shared parts of Relay that every agent works through."""

from relay.brain import Brain
from relay.control import Control
from relay.network import Network
from relay.registry import Registry
from relay.store import Store
from relay.trust import Trust
from relay.world import World


class Relay:
    def __init__(
        self,
        brain: Brain | None = None,
        control: Control | None = None,
        store: Store | None = None,
    ):
        self.registry = Registry()
        self.trust = Trust()
        self.world = World()
        self.brain = brain or Brain()
        self.control = control or Control()
        self.network = Network(self.registry, self.trust, self.control)
        self.store = store or Store()
        self.thinking: set[str] = set()  # agents waiting for an answer right now
