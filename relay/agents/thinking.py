"""What makes an agent plan: options, a choice, a check, and a memory.

The plan and the next action come from one AI answer, so thinking costs no extra
requests. An agent plans when a job starts and when something goes wrong. In between
it follows its plan.
"""

from relay.brain import Decision

THINGS_REMEMBERED = 6


class Thinker:
    """Mixed into the hard mode agents, next to the normal loop."""

    def __init__(self, *args, **profile):
        super().__init__(*args, **profile)
        self.plan: dict | None = None
        self.plan_reason = "a new job"  # why it must plan now, or "" to go on
        self.learned: list[str] = []  # what really happened on earlier steps

    def think_again(self, why: str) -> None:
        self.plan_reason = why

    # Hooks the loop calls

    @property
    def wants_plan(self) -> bool:
        return bool(self.plan_reason)

    def thinking_view(self) -> dict:
        view = {"what_you_learned": self.learned}
        if self.wants_plan:
            view["make_a_plan_because"] = self.plan_reason
        if self.plan:
            view["your_last_plan"] = {
                "plan": self.plan["options"][self.plan["chosen"] - 1]["plan"],
                "if_it_fails": self.plan["if_it_fails"],
            }
        return view

    def keep_plan(self, decision: Decision) -> None:
        plan = decision.plan
        if plan is None:
            return
        chosen = plan["chosen"]
        words = [
            f"({number}) {option['plan']}"
            for number, option in enumerate(plan["options"], start=1)
        ]
        start = f"new plan, because {self.plan_reason}. " if self.plan else ""
        self.note(
            "plan",
            f"{start}Options: {'; '.join(words)}. Chose {chosen}. "
            f"Why not the others: {plan['why_not_the_others']}",
            source=decision.source,
            what="new plan" if self.plan else "plan",
            why=plan["why_not_the_others"],
            data={**plan, "because": self.plan_reason},
        )
        self.plan, self.plan_reason = plan, ""

    def backup(self, view: dict) -> dict:
        """The backup rule must show its options too, not only the AI."""
        answer = self.backup_rule(view)
        if self.wants_plan:
            answer["plan"] = self.backup_plan(view, answer)
        return answer

    @staticmethod
    def backup_plan(view: dict, answer: dict) -> dict:
        raise NotImplementedError

    # Check, then remember. Code does this from signed facts, not from opinions.

    def check(self, about: str, expected: str, happened: str, ok: bool) -> None:
        self.note(
            "check",
            f"{about}: expected {expected}, and {happened}",
            what="as expected" if ok else "went wrong",
            data={"about": about, "expected": expected, "happened": happened, "ok": ok},
        )
        self.remember(f"{self.relay.world.now} {about}: expected {expected}, {happened}")

    def remember(self, lesson: str) -> None:
        self.learned = [*self.learned, lesson][-THINGS_REMEMBERED:]
        self.note("memory", f"will remember: {lesson}", what="memory", why=lesson)


def make_plan(
    goal: str, options: list[tuple[str, str]], chosen: int, why_not: str,
    expect: str, if_it_fails: str,
) -> dict:
    """The same shape as the AI's plan. Each option is a plan and its risk."""
    return {
        "goal": goal,
        "options": [{"plan": plan, "risk": risk} for plan, risk in options],
        "chosen": chosen,
        "why_not_the_others": why_not,
        "expect": expect,
        "if_it_fails": if_it_fails,
    }
