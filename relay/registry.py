"""Store the public profile of every agent that has joined Relay."""

from dataclasses import asdict, dataclass

from relay import identity
from relay.trust import LOWEST_FOR_WORK, Trust

# The permission an agent needs before it can use a skill.
SKILL_NEEDS = {"supply water kits": "offer_kits", "transport": "offer_transport"}
MOST_PARTNERS_TO_ASK = 3


class Refused(Exception):
    """Relay said no. The text is a plain reason that people can read."""


@dataclass(frozen=True)
class Profile:
    """What everyone can see about an agent. Private facts never go here."""

    name: str
    owner: str
    skills: tuple[str, ...]  # what it can do
    permissions: tuple[str, ...]  # the message types it may send
    agent_key: str  # public key that checks the agent's messages
    owner_key: str  # public key that checks the owner's signature


class Registry:
    def __init__(self):
        self._profiles: dict[str, Profile] = {}
        self._owner_keys: dict[str, str] = {}

    def join(self, profile: Profile, owner_signature: str) -> None:
        """Add an agent, if its owner really signed this exact profile."""
        if profile.name in self._profiles:
            raise Refused(f"the name {profile.name} is already taken")
        if not identity.is_signed_by(
            profile.owner_key, asdict(profile), owner_signature
        ):
            raise Refused("the owner did not sign this profile")
        # The first key used for an owner's name is the only one allowed later.
        known_key = self._owner_keys.setdefault(profile.owner, profile.owner_key)
        if known_key != profile.owner_key:
            raise Refused(f"this is not the key of the owner {profile.owner}")
        self._profiles[profile.name] = profile

    def find(self, name: str) -> Profile:
        if name not in self._profiles:
            raise Refused(f"{name} has not joined Relay")
        return self._profiles[name]

    def search(
        self, skill: str, trust: Trust, stopped: set[str] | None = None
    ) -> tuple[list, list]:
        """Find agents for a skill, most trusted first.

        Also returns who had the skill but was ruled out, and why.
        """
        found, ruled_out = [], []
        for profile in self._profiles.values():
            name = profile.name
            if skill not in profile.skills:
                continue
            if name in trust.blocked:
                ruled_out.append((name, "blocked"))
            elif name in (stopped or ()):
                ruled_out.append((name, "stopped by a person"))
            elif SKILL_NEEDS[skill] not in profile.permissions:
                ruled_out.append((name, "not allowed to offer this"))
            elif trust.score(name) < LOWEST_FOR_WORK:
                ruled_out.append((name, f"trust is only {trust.score(name)}"))
            else:
                found.append(name)
        found.sort(key=trust.score, reverse=True)
        for name in found[MOST_PARTNERS_TO_ASK:]:
            ruled_out.append((name, "others are more trusted"))
        return found[:MOST_PARTNERS_TO_ASK], ruled_out

    def all(self) -> list[Profile]:
        return list(self._profiles.values())
