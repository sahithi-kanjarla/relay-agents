"""Human control: a person can stop agents, approve deals and settle disputes."""

import asyncio
from collections.abc import Awaitable, Callable

from relay.rules import Deal

# Given a deal, answers "" for yes, or the reason for no.
Asker = Callable[[Deal], Awaitable[str]]

# Given what is disputed and who was involved, names who was responsible, or "".
Judge = Callable[[str, list[str]], Awaitable[str]]


async def always_yes(deal: Deal) -> str:
    return ""


async def blame_nobody(dispute: str, agents: list[str]) -> str:
    return ""


class Control:
    def __init__(
        self, ask_person: Asker = always_yes, settle_dispute: Judge = blame_nobody
    ):
        self._ask_person = ask_person
        self.settle_dispute = settle_dispute
        self._approved: list[tuple] = []
        self.everyone_stopped = False
        self.stopped: set[str] = set()  # agents stopped one by one
        self._stop_log: list[str] = []  # who was stopped; "" means everyone

    # Stop and resume. No name means everyone.

    def stop(self, name: str = "") -> None:
        self._stop_log.append(name)
        if name:
            self.stopped.add(name)
        else:
            self.everyone_stopped = True

    def resume(self, name: str = "") -> None:
        if name:
            self.stopped.discard(name)
        else:
            self.everyone_stopped = False

    def is_stopped(self, name: str) -> bool:
        return self.everyone_stopped or name in self.stopped

    def times_stopped(self, name: str) -> int:
        """If this number changes, a stop was pressed while the agent was busy."""
        return sum(stopped in ("", name) for stopped in self._stop_log)

    async def wait_while_stopped(self, *names: str) -> None:
        while self.everyone_stopped or any(name in self.stopped for name in names):
            await asyncio.sleep(0.05)

    # Deals and disputes.

    def already_approved(self, deal: Deal) -> bool:
        """A new route is fine, but a new partner or quantity is not."""
        return self._what_was_approved(deal) in self._approved

    async def approve(self, deal: Deal) -> str:
        """Ask a person, unless they already approved these partners and kits."""
        if self.already_approved(deal):
            return ""
        answer = await self._ask_person(deal)
        if answer == "":
            self._approved.append(self._what_was_approved(deal))
        return answer

    def cancel(self, deal: Deal) -> None:
        """A cancelled deal's approval must not be used for a later one."""
        key = self._what_was_approved(deal)
        if key in self._approved:
            self._approved.remove(key)

    @staticmethod
    def _what_was_approved(deal: Deal) -> tuple:
        suppliers = tuple(sorted((s["name"], s["kits"]) for s in deal.suppliers))
        return deal.task, suppliers, deal.transport
