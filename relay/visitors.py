"""Online, every visitor gets their own Relay, so nobody can stop another person's run."""

import secrets
import time
from collections.abc import Callable

from fastapi import HTTPException, Request, Response

COOKIE = "relay_visitor"
MOST_VISITORS = 40
IDLE_SECONDS = 30 * 60  # forget a visitor after this long without a request
SAFE_SECONDS = 60  # a visitor seen this recently never makes room for a new one


class Visitors:
    def __init__(self, new_session: Callable, clock: Callable[[], float] = time.monotonic):
        self._new_session = new_session
        self._clock = clock
        self._sessions: dict[str, object] = {}  # the one seen longest ago comes first
        self._seen: dict[str, float] = {}

    def __len__(self) -> int:
        return len(self._sessions)

    def session(self, request: Request, response: Response):
        """This visitor's own session. A new visitor gets a new one, and a cookie."""
        self._forget_idle()
        id = request.cookies.get(COOKIE, "")
        if id not in self._sessions:
            self._make_room()
            id = secrets.token_urlsafe(24)  # we choose it, so nobody can guess or pick one
            self._sessions[id] = self._new_session()
            response.set_cookie(COOKIE, id, httponly=True, secure=True, samesite="lax")
        self._sessions[id] = self._sessions.pop(id)  # now the last one seen
        self._seen[id] = self._clock()
        return self._sessions[id]

    def _forget_idle(self) -> None:
        for id in list(self._sessions):
            if self._clock() - self._seen[id] < IDLE_SECONDS:
                break
            self._forget(id)

    def _make_room(self) -> None:
        if len(self._sessions) < MOST_VISITORS:
            return
        oldest = next(iter(self._sessions))
        if self._clock() - self._seen[oldest] < SAFE_SECONDS:
            raise HTTPException(503, "Many people are using Relay now. Try again in a minute.")
        self._forget(oldest)

    def _forget(self, id: str) -> None:
        self._sessions.pop(id).close()
        del self._seen[id]
