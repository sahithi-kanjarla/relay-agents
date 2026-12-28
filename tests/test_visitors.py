"""Online checks: old visitors are forgotten, and a full house stays polite."""

import pytest
from fastapi import HTTPException, Request, Response

from relay import visitors
from relay.visitors import COOKIE, Visitors


class FakeSession:
    closed = False

    def close(self):
        self.closed = True


class Town:
    """Visitors with a clock that we can move."""

    def __init__(self):
        self.now = 0.0
        self.visitors = Visitors(FakeSession, clock=lambda: self.now)

    def visit(self, id=""):
        """Returns the session and the visitor's id."""
        headers = [(b"cookie", f"{COOKIE}={id}".encode())] if id else []
        reply = Response()
        session = self.visitors.session(Request({"type": "http", "headers": headers}), reply)
        cookie = reply.headers.get("set-cookie", "")
        return session, cookie.split("=", 1)[1].split(";")[0] if cookie else id


def test_a_visitor_keeps_the_same_session():
    town = Town()
    session, id = town.visit()
    assert town.visit(id) == (session, id)
    assert town.visit()[0] is not session


def test_a_made_up_id_is_never_used():
    assert Town().visit("made-up")[1] != "made-up"


def test_an_idle_visitor_is_forgotten_and_its_job_stops():
    town = Town()
    session, id = town.visit()
    town.now = visitors.IDLE_SECONDS + 1
    assert town.visit(id)[0] is not session
    assert session.closed and len(town.visitors) == 1


def test_a_full_house_makes_room_only_when_someone_is_away(monkeypatch):
    monkeypatch.setattr(visitors, "MOST_VISITORS", 2)
    town = Town()
    first, first_id = town.visit()
    second, second_id = town.visit()
    with pytest.raises(HTTPException) as refused:
        town.visit()
    assert refused.value.status_code == 503
    town.now = visitors.SAFE_SECONDS + 1
    town.visit(first_id)  # the first one comes back, so the second is away
    town.visit()
    assert second.closed and not first.closed
