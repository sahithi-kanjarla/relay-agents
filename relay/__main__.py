"""The commands people run, such as: python -m relay run"""

import argparse
import asyncio
import os
import socket
import sys

import uvicorn
from dotenv import load_dotenv

from attacks import ATTACKS
from relay.brain import DEFAULT_MODEL, SAVED_ANSWERS, Brain
from relay.control import Control
from relay.hard import HardJob
from relay.names import RIVERSIDE
from relay.rules import Deal
from relay.run import SURPRISES, run_job
from relay.server import create_app
from relay.services import Relay
from relay.store import Step, Store


def show(step: Step) -> None:
    label = f" [{step.source}]" if step.source else ""
    print(f"{step.time}  {step.who:<19} {step.kind:<9} {step.text}{label}")


def show_trust(relay: Relay) -> None:
    print("\nTrust scores, and what changed in this run")
    for profile in relay.registry.all():
        print(f"  {profile.name:<19} {relay.trust.score(profile.name)}")
        for points, reason in relay.trust.history(profile.name):
            if not reason.startswith("past delivery"):
                print(f"  {'':<19}   {points:+d}  {reason}")


async def ask_in_terminal(deal: Deal) -> str:
    print("\n--- A PERSON MUST APPROVE THIS DEAL ---")
    print(f"  for {getattr(deal, 'deliver_to', RIVERSIDE)}")
    for supplier in deal.suppliers:
        print(f"  {supplier['kits']} kits from {supplier['name']} at {supplier['ready']}")
    print(f"  carried by {deal.transport} on the {deal.route}")
    print(f"  arriving at {deal.arrival}, unloaded in {deal.unload_minutes} minutes")
    answer = await asyncio.to_thread(input, "Approve? (y/n) ")
    if answer.strip().lower() in ("y", "yes"):
        return ""
    reason = await asyncio.to_thread(input, "Why not? ")
    return reason or "no reason given"


async def settle_in_terminal(dispute: str, agents: list[str]) -> str:
    print(f"\n--- A PERSON MUST DECIDE ---\n  {dispute}")
    print(f"  Involved: {', '.join(agents)}")
    question = "Who was responsible? (type a name, or press Enter for nobody) "
    return (await asyncio.to_thread(input, question)).strip()


def run_attack(name: str, steps: bool) -> None:
    """Attacks use the backup rules, so everyone sees the same result."""
    print("Deals are approved automatically here, and no AI requests are used.\n")
    relay = Relay(store=Store("relay.db", on_step=show if steps else None))
    report = asyncio.run(ATTACKS[name](relay))
    print(("\n" if steps else "") + report.text())


def main() -> None:
    parser = argparse.ArgumentParser(prog="relay")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="get the water kits to the shelter")
    run.add_argument("--kits", type=int, default=200)
    run.add_argument("--surprise", choices=list(SURPRISES), default="none")
    run.add_argument("--hard", action="store_true", help="two shelters at once")
    run.add_argument("--low-trust", action="store_true", help="the worst case")
    run.add_argument("--report", default="", help="hard mode: a surprise in words")
    run.add_argument("--yes", action="store_true", help="approve without asking")
    run.add_argument("--offline", action="store_true", help="don't call the live AI")
    attack = commands.add_parser("attack", help="run one attack against Relay")
    attack.add_argument("name", choices=list(ATTACKS))
    attack.add_argument("--steps", action="store_true", help="show every step too")
    serve = commands.add_parser("serve", help="open the dashboard in a browser")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--online", action="store_true", help="for a hosting service")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")  # never crash on an unusual letter
    if args.command == "attack":
        run_attack(args.name, args.steps)
        return
    load_dotenv()
    sys.stdout.reconfigure(errors="replace")  # AI text can hold unusual characters
    model = os.getenv("GROQ_MODEL", DEFAULT_MODEL)
    key = os.getenv("GROQ_API_KEY", "").strip()
    if args.command == "serve" and args.online:
        port = int(os.getenv("PORT", args.port))  # the hosting service picks the port
        uvicorn.run(create_app("", model, online=True), host="0.0.0.0", port=port)
        return
    if args.command == "serve":
        if _in_use(args.port):
            sys.exit(
                f"Port {args.port} is already in use, most likely by a Relay window that "
                "is still open.\nPress Ctrl+C in that window, then run this again. "
                f"Or use another port: python -m relay serve --port {args.port + 1}"
            )
        print(f"Open http://127.0.0.1:{args.port} in your browser. Ctrl+C stops it.")
        app = create_app(key, model)
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
        return
    if args.kits < 1:
        parser.error("--kits must be 1 or more")

    key = "" if args.offline else key
    relay = Relay(
        brain=Brain(key, SAVED_ANSWERS, model),
        control=Control() if args.yes else Control(ask_in_terminal, settle_in_terminal),
        store=Store("relay.db", on_step=show),
    )
    if args.yes:
        print("--yes is on, so every deal is approved without asking a person.\n")
    if args.hard or args.low_trust:
        case = "low-trust" if args.low_trust else "hard"
        job = HardJob(relay, args.kits, args.surprise, case=case)
        if args.report:
            job.surprises.append(("14:30", "report", args.report))
        asyncio.run(job.run())
    else:
        job = asyncio.run(run_job(relay, args.kits, args.surprise))
    print(f"\nOutcome: {job.outcome}")
    show_trust(relay)


def _in_use(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) == 0


if __name__ == "__main__":
    main()
