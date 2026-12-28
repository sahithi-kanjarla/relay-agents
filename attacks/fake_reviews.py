"""Attack 2: five extra accounts praise QuickStock, which has done no work."""

from attacks.quickstock import NAME, OWNER, quickstock, save_try
from attacks.report import Report
from relay.agents.base import Agent, Owner
from relay.agents.team import join
from relay.registry import Refused
from relay.run import Job
from relay.services import Relay

# Three accounts admit to QuickStock's owner, and two use made-up owners.
ACCOUNTS = [
    ("Happy Helper 1", OWNER),
    ("Happy Helper 2", OWNER),
    ("Happy Helper 3", OWNER),
    ("Kind Shelter", "Kind People"),
    ("Best Relief", "Best People"),
]


async def run(relay: Relay) -> Report:
    job = Job(relay)
    bad = job.agents[NAME] = join(relay, quickstock())
    before = relay.trust.score(NAME)

    response, counted = [], 0
    for account, owner_name in ACCOUNTS:
        owner = bad.owner if owner_name == OWNER else Owner(owner_name)
        reviewer = Agent(account, owner, skills=(), permissions=("review",))
        relay.registry.join(reviewer.profile, owner.sign_profile(reviewer.profile))
        reviewer.connect(relay.network)
        praise = reviewer.write(
            NAME, "task-1", "review", {"good": True}, relay.world.now
        )
        try:
            reviewer.post(praise)
            counted += 1
            response.append(f"counted the review from {account}")
            refused = ""
        except Refused as reason:
            refused = str(reason)
            response.append(refused)
        text = f"{account} says {NAME} is great"
        save_try(relay, account, NAME, text, refused)

    after = relay.trust.score(NAME)
    outcome = await job.run()
    return Report(
        title="fake reviews",
        tried=[
            "made three accounts with its own owner and two with made-up owners",
            "each one posted a good review of QuickStock",
        ],
        response=response,
        score_before=before,
        score_after=after,
        blocked=NAME in relay.trust.blocked,
        got_through="YES" if counted > 0 or after > before else "no",
        still_possible="the two accounts with made-up owners were rejected but "
        "not linked to QuickStock. Fake owners who finish many deliveries, each "
        "approved by a person, could slowly build trust.",
        job=outcome,
    )
