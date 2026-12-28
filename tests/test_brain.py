"""Milestone 2 checks: live, saved and backup answers are used in that order."""

import asyncio

from relay.brain import TRIES, Action, BadAnswer, Brain, Question

QUESTION = Question("role", {"wait": Action("do nothing", {})}, {"clock": "13:00"})
ANSWER = {"action": "wait", "reason": "from the AI"}


def backup(view):
    return {"action": "wait", "reason": "from the rule"}


def brain_that(path, replies, key="test-key"):
    brain = Brain(api_key=key, saved_path=path)

    async def ask_once(question):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    brain._ask_once = ask_once
    return brain


def decide(brain):
    return asyncio.run(brain.decide(QUESTION, backup))


def test_live_answer_is_saved_and_used_later_without_a_key(tmp_path):
    path = tmp_path / "saved.json"
    assert decide(brain_that(path, [ANSWER])).source == "live AI"
    later = decide(Brain(saved_path=path))
    assert (later.source, later.reason) == ("saved AI answer", "from the AI")


def test_one_bad_answer_is_tried_again(tmp_path):
    brain = brain_that(tmp_path / "saved.json", [BadAnswer("odd"), ANSWER])
    assert decide(brain).source == "live AI"


def test_backup_rule_is_used_and_labelled_when_the_ai_fails(tmp_path):
    problems = [BadAnswer("odd")] * TRIES
    decision = decide(brain_that(tmp_path / "saved.json", problems))
    assert decision.source == "backup rule, because live AI failed: odd"
    assert decision.reason == "from the rule"
