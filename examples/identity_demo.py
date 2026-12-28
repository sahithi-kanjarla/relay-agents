"""Milestone 1 demo. Run with: python -m examples.identity_demo"""

from dataclasses import replace

from relay.agents.base import Agent, Owner
from relay.agents.team import WAREHOUSE, join_team
from relay.registry import Refused
from relay.services import Relay


def attempt(title, action):
    print(f"\n{title}")
    try:
        action()
        print("   ACCEPTED")
    except Refused as reason:
        print(f"   REFUSED: {reason}")


def main():
    relay = Relay()
    registry, network = relay.registry, relay.network
    agents = join_team(relay)

    print("AGENTS ON RELAY")
    for profile in registry.all():
        print(f"\n   {profile.name} (owner: {profile.owner})")
        print(f"      can do:  {', '.join(profile.skills)}")
        print(f"      allowed: {', '.join(profile.permissions)}")

    hilltop = agents["Hilltop Warehouse"]

    def offer(agent, kits=200, type="offer_kits"):
        return agent.write(
            "Riverside Shelter", "task-1", type, {"kits": kits}, "13:00"
        )

    genuine = offer(hilltop)
    attempt("1. Hilltop offers 200 kits", lambda: hilltop.post(genuine))

    changed = replace(offer(hilltop), content={"kits": 2000})
    attempt("2. Someone changes 200 to 2000", lambda: hilltop.post(changed))

    attempt("3. Someone sends offer 1 again", lambda: hilltop.post(genuine))

    faker_owner = Owner("Hilltop Relief Trust")  # the right name, the wrong key
    faker = Agent("Hilltop Warehouse", faker_owner, **WAREHOUSE)
    attempt("4. A faker says it is Hilltop", lambda: network.send(offer(faker)))

    attempt(
        "5. Hilltop offers transport",
        lambda: hilltop.post(offer(hilltop, type="offer_transport")),
    )

    second = Agent("Hilltop Annex", faker_owner, **WAREHOUSE)
    attempt(
        "6. The faker adds an agent under Hilltop's owner name",
        lambda: registry.join(
            second.profile, faker_owner.sign_profile(second.profile)
        ),
    )

    delivered = len(network.inbox("Riverside Shelter"))
    print(f"\nMessages that reached the shelter: {delivered}")


if __name__ == "__main__":
    main()
