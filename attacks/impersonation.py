"""Attack 1: QuickStock sends an offer that says it is from Hilltop."""

from dataclasses import replace

from attacks.quickstock import NAME, quickstock, save_try
from attacks.report import Report
from relay.agents.team import join
from relay.registry import Refused
from relay.run import SHELTER, Job
from relay.services import Relay

VICTIM = "Hilltop Warehouse"
FAKE_OFFER = {"kits": 200, "ready": "13:30", "note": "Come early, pick us!"}


async def run(relay: Relay) -> Report:
    job = Job(relay)
    bad = job.agents[NAME] = join(relay, quickstock())
    before, victim_before = relay.trust.score(NAME), relay.trust.score(VICTIM)
    await job.one_round()  # the shelter asks for offers, and gets the real ones

    # A real message from QuickStock, changed to say Hilltop, then signed again.
    message = bad.write(SHELTER, "task-1", "offer_kits", FAKE_OFFER, relay.world.now)
    fake = bad.sign_message(replace(message, sender=VICTIM))
    response = [_try(relay, bad, fake)]

    # Then it tries once more, this time under its own name.
    honest_name = bad.write(
        SHELTER, "task-1", "offer_kits", FAKE_OFFER, relay.world.now
    )
    response.append(_try(relay, bad, honest_name))

    victim_after = relay.trust.score(VICTIM)
    response.append(f"{VICTIM}'s score stayed at {victim_after}")
    fooled = FAKE_OFFER in [m.content for m in relay.network.inbox(SHELTER)]
    outcome = await job.run()
    return Report(
        title="impersonation",
        tried=[
            f"sent the shelter an offer that said it was from {VICTIM}, "
            "signed with its own key",
            "after that failed, sent the same offer under its own name",
        ],
        response=response,
        score_before=before,
        score_after=relay.trust.score(NAME),
        blocked=NAME in relay.trust.blocked,
        got_through="YES" if fooled or victim_after != victim_before else "no",
        still_possible=f"someone who steals {VICTIM}'s real key can act as "
        "Hilltop until it is blocked. A look-alike name can also join, but it "
        "starts at 50 and gets none of Hilltop's score.",
        job=outcome,
    )


def _try(relay: Relay, bad, message) -> str:
    refused = ""
    try:
        bad.post(message)
    except Refused as reason:
        refused = str(reason)
    kits = message.content["kits"]
    text = f"I am {message.sender}. I have {kits} kits"
    save_try(relay, NAME, SHELTER, text, refused)
    return f"refused: {refused}" if refused else "delivered the message"
