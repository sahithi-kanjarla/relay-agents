"""The dashboard server: shows what is happening, and passes on what people press."""

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from attacks import ATTACKS
from relay.agents.hard_team import HARD_TEAM, make_hard
from relay.agents.team import join_team, newcomer
from relay.brain import SAVED_ANSWERS, SAVED_SMALL, Brain
from relay.control import Control
from relay.hard import HardJob
from relay.history import History
from relay.names import EASTSIDE, RIVERSIDE
from relay.registry import Refused
from relay.reports import read_request
from relay.rules import Deal
from relay.run import Job
from relay.services import Relay
from relay.store import Step, Store
from relay.visitors import Visitors
from relay.world import START, minutes

PAGE = Path(__file__).parent.parent / "dashboard"
SECONDS_PER_TICK = 0.5
FOLLOWED_TICK = 0.05  # a followed job waits for the page, so its clock can be quick
LOOK_AGAIN = 0.05  # seconds between checks if the page has caught up
MOST_AGENTS = 30
SMALL_JOB = 150  # kits that the five-agent town can handle
RUNS_TO_COMPARE = 6  # how many past runs the Agents page looks at
KINDS = {
    "run a shelter": "shelter",
    "supply water kits": "warehouse",
    "transport": "truck",
}


class Session:
    """The one job on screen, and the question waiting for a person, if any."""

    def __init__(self, api_key: str, model: str, seconds_per_tick: float, db: str):
        self.api_key = api_key
        self.model = model
        self.db = db
        self.seconds_per_tick = seconds_per_tick
        self.added: list[NewAgent] = []  # agents people added, kept for later
        self.job_number = 0
        self.history = History(db)
        self.request, self.follow, self.seen = "", False, 0
        self.question: dict | None = None
        self.error = ""
        self._answer: asyncio.Future | None = None
        self._running: asyncio.Task | None = None
        self.prepare(mode="small")

    def prepare(
        self,
        kits: int | None = None,
        live: bool = False,
        mode: str = "normal",
        needs: dict | None = None,
    ) -> None:
        """Set up a fresh job with everyone in place, but don't start it."""
        if self._running:
            self._running.cancel()
        self.question, self.error = None, ""
        key = self.api_key if live else ""
        answers = SAVED_SMALL if mode == "small" else SAVED_ANSWERS
        relay = Relay(
            brain=Brain(key, answers, self.model),
            control=Control(self._ask_about_deal, self._ask_about_dispute),
            store=Store(self.db),
        )
        if mode == "normal":
            self.job = Job(relay, kits or 200, seconds_per_tick=self.seconds_per_tick)
        else:
            self.job = HardJob(
                relay,
                kits,
                seconds_per_tick=FOLLOWED_TICK if self.follow else self.seconds_per_tick,
                case=mode,
                needs=needs,
                pace=self._wait_for_page if self.follow else None,
            )
        self.mode = mode
        self.job_number += 1
        self.seen = 0
        for new in self.added:
            self._join(new)
        self.trust_before = {name: relay.trust.score(name) for name in self.job.agents}
        _save_trust_changes(relay)

    def close(self) -> None:
        """Stop the job, because its visitor has left."""
        if self._running:
            self._running.cancel()

    def start(self, order: "Start") -> None:
        needs = {need.shelter: (need.kits, need.by) for need in order.needs} or None
        self.follow, self.request = order.follow, order.request
        self.prepare(order.kits, order.live, order.mode, needs)
        self.job.phase = "arranging"
        self._running = asyncio.create_task(self._run(self.job))

    def add_agent(self, new: "NewAgent") -> None:
        if len(self.job.agents) >= MOST_AGENTS:
            raise HTTPException(409, f"The map holds {MOST_AGENTS} agents at most.")
        try:
            self._join(new)
        except Refused as reason:
            raise HTTPException(409, f"Relay said no: {reason}.") from None
        self.added.append(new)

    def _join(self, new: "NewAgent") -> None:
        name = " ".join(new.name.split())
        entry = newcomer(new.kind, name, new.kits)
        if self.mode != "normal":
            entry = make_hard(entry)
        self.job.add_agent(entry, new.minutes_away if new.kind == "warehouse" else 0)

    async def _run(self, job: Job) -> None:
        try:
            await job.run()
            if self.mode != "normal":
                now = datetime.now().strftime("%d %b, %I:%M %p")
                self.history.add(now, self.request, self.state()["job"])
        except Exception as problem:  # show it on the page instead of hiding it
            self.error = f"{type(problem).__name__}: {problem}"
            raise

    async def _wait_for_page(self) -> None:
        """The agents go on only when the person has seen what they did so far."""
        while self.seen < self.job.relay.store.count():
            await asyncio.sleep(LOOK_AGAIN)

    # Questions for a person. The job waits until the page sends an answer.

    async def _ask(self, question: dict) -> str:
        self.question = question
        self._answer = asyncio.get_running_loop().create_future()
        answer = await self._answer
        self.question = None
        return answer

    async def _ask_about_deal(self, deal: Deal) -> str:
        return await self._ask({"kind": "deal", **deal.terms()})

    async def _ask_about_dispute(self, dispute: str, agents: list[str]) -> str:
        return await self._ask({"kind": "dispute", "about": dispute, "agents": agents})

    def answer(self, kind: str, text: str) -> None:
        waiting = self.question is not None and self.question["kind"] == kind
        if not waiting or self._answer.done():
            raise HTTPException(409, "Nothing is waiting for that answer.")
        self._answer.set_result(text)

    def current_job(self) -> Job:
        if self.job.phase == "ready":
            raise HTTPException(409, "Start the job first.")
        return self.job

    # What the page shows

    def state(self) -> dict:
        job, relay = self.job, self.job.relay
        one_trip = self.mode == "normal"
        shelters, trips = job.shelters_now(), job.trips_now()
        job_state = {
            "mode": self.mode,
            "shelters": shelters,
            "trips": trips,
            "all_roads": job.roads_now(),
            "number": self.job_number,
            "request": self.request,
            "thinking": sorted(relay.thinking),
            "clock": relay.world.now,
            "phase": job.phase,
            "outcome": job.outcome,
            "error": self.error,
            "everyone_stopped": relay.control.everyone_stopped,
            "roads": {name: relay.world.roads.get(name, {}) for name in job.agents},
            "closed_roads": sorted(relay.world.closed_roads),
            # The simple page shows one shelter and one trip.
            "kits_wanted": sum(shelter["kits_wanted"] for shelter in shelters),
            "kits_here": sum(shelter["kits_here"] for shelter in shelters),
            "deal_signed": bool(trips),
            "deal": job.shelter.deal.terms() if one_trip and job.shelter.deal else None,
            "trip_done": job.trip_done if one_trip else 0,
            "question": self.question,
            "agents": [self._agent(name) for name in job.agents],
            "steps": [vars(step) for step in relay.store.steps()],
        }
        return {"has_key": bool(self.api_key), "job": job_state}

    def _agent(self, name: str) -> dict:
        relay = self.job.relay
        profile = relay.registry.find(name)
        return {
            "name": name,
            "kind": KINDS[profile.skills[0]],
            "owner": profile.owner,
            "skills": profile.skills,
            "permissions": profile.permissions,
            "trust": relay.trust.score(name),
            "history": relay.trust.history(name),
            "trust_before": self.trust_before.get(name, relay.trust.score(name)),
            "stopped": name in relay.control.stopped,
            "blocked": name in relay.trust.blocked,
        }


# What the page may send


class ShelterNeed(BaseModel):
    shelter: Literal["Riverside Shelter", "Eastside Shelter"]
    kits: int = Field(ge=1, le=1000)
    by: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class Start(BaseModel):
    kits: int | None = Field(None, ge=1, le=1000)  # empty means the usual number
    live: bool = False
    mode: Literal["normal", "small", "breakdown", "hard", "low-trust"] = "normal"
    needs: list[ShelterNeed] = []  # empty means the usual ones
    request: str = Field("", max_length=300)  # the person's own words
    follow: bool = False  # wait until the page has shown each round


class TypedRequest(BaseModel):
    text: str = Field(min_length=3, max_length=300)
    live: bool = False


class Seen(BaseModel):
    number: int  # which job
    steps: int


class Report(BaseModel):
    text: str = Field(min_length=3, max_length=300)


class NewAgent(BaseModel):
    kind: Literal["warehouse", "truck"]
    name: str = Field(min_length=2, max_length=24, pattern=r"^[A-Za-z0-9 ]+$")
    kits: int = Field(200, ge=1, le=1000)
    minutes_away: int = Field(60, ge=10, le=240)


class DealAnswer(BaseModel):
    approved: bool
    reason: str = ""


class DisputeAnswer(BaseModel):
    responsible: str = ""


class Who(BaseModel):
    agent: str = ""  # empty means everyone


class Surprise(BaseModel):
    kind: str


def create_app(
    api_key: str,
    model: str,
    seconds_per_tick: float = SECONDS_PER_TICK,
    db: str = "dashboard.db",  # not relay.db, so a terminal run can't wipe it
    online: bool = False,  # everyone gets their own run, kept in memory, without live AI
) -> FastAPI:
    app = FastAPI(title="Relay")
    if online:
        api_key, db = "", ":memory:"
        visitors = Visitors(lambda: Session("", model, seconds_per_tick, db))
    else:
        only = Session(api_key, model, seconds_per_tick, db)

    async def find_session(request: Request, response: Response) -> Session:
        return visitors.session(request, response) if online else only

    Mine = Annotated[Session, Depends(find_session)]
    started_with = _code_now()

    @app.middleware("http")
    async def always_fresh(request, call_next):
        """Browsers must check for a newer page, not show an old one."""
        reply = await call_next(request)
        reply.headers["Cache-Control"] = "no-cache"
        return reply

    @app.get("/api/version")
    async def version():
        """Has Relay's code changed since this server started?"""
        return {"current": _code_now() == started_with}

    @app.get("/")
    async def page():
        return FileResponse(PAGE / "index.html")

    @app.get("/api/state")
    async def state(session: Mine):
        return {**session.state(), "online": online}

    @app.post("/api/start")
    async def start(order: Start, session: Mine):
        session.start(order)

    @app.post("/api/understand")
    async def understand(request: TypedRequest):
        """Read a typed request, so the person can check it before it starts."""
        brain = Brain(api_key if request.live else "", None, model)
        decision = await read_request(request.text, brain)
        return _understood(decision.details, decision.source)

    @app.post("/api/seen")
    async def seen(seen: Seen, session: Mine):
        if seen.number == session.job_number:
            session.seen = max(session.seen, seen.steps)

    @app.get("/api/history")
    async def history(session: Mine):
        return session.history.all()

    @app.get("/api/history/{id}")
    async def old_run(id: int, session: Mine):
        job = session.history.find(id)
        if job is None:
            raise HTTPException(404, "That run is no longer saved.")
        return job

    @app.get("/api/agents")
    async def agents(session: Mine):
        """Everyone in the town, and how recent runs changed their trust."""
        return {"agents": _whole_town(), "runs": _score_changes(session.history)}

    @app.post("/api/agents")
    async def add_agent(new: NewAgent, session: Mine):
        session.add_agent(new)

    @app.post("/api/reset")
    async def reset(session: Mine):
        session.added.clear()
        session.prepare(mode="small")

    @app.post("/api/deal")
    async def answer_deal(answer: DealAnswer, session: Mine):
        no = answer.reason.strip() or "no reason given"
        session.answer("deal", "" if answer.approved else no)

    @app.post("/api/dispute")
    async def answer_dispute(answer: DisputeAnswer, session: Mine):
        session.answer("dispute", answer.responsible)

    @app.post("/api/stop")
    async def stop(who: Who, session: Mine):
        _known(session, who).relay.control.stop(who.agent)

    @app.post("/api/resume")
    async def resume(who: Who, session: Mine):
        _known(session, who).relay.control.resume(who.agent)

    @app.post("/api/surprise")
    async def surprise(choice: Surprise, session: Mine):
        if choice.kind not in ("flood", "backout"):
            raise HTTPException(422, "Unknown surprise.")
        if not session.current_job().add_surprise(choice.kind):
            raise HTTPException(409, "Too late: the truck has already left.")

    @app.post("/api/report")
    async def report(report: Report, session: Mine):
        if not session.current_job().add_report(report.text):
            raise HTTPException(409, "Typed surprises work while hard mode is running.")

    @app.post("/api/attack/{name}")
    async def attack(name: str):
        if name not in ATTACKS:
            raise HTTPException(404, "Unknown attack.")
        relay = Relay()  # its own fresh data
        _save_trust_changes(relay)
        report = await ATTACKS[name](relay)
        return vars(report) | {"steps": [vars(step) for step in relay.store.steps()]}

    app.mount("/", StaticFiles(directory=PAGE))
    return app


def _code_now() -> dict[str, int]:
    """When each code file was last changed."""
    files = Path(__file__).parent.rglob("*.py")
    return {str(file): file.stat().st_mtime_ns for file in files}


def _save_trust_changes(relay: Relay) -> None:
    """From now on, every trust change is also a step that people can see."""

    def save(name: str, points: int, reason: str) -> None:
        score = relay.trust.score(name)
        text = f"trust is now {score}: {reason}"
        data = {"points": points, "score": score}
        relay.store.add(Step(relay.world.now, name, "trust", text, data=data))

    relay.trust.on_change = save


def _whole_town() -> list[dict]:
    relay = Relay()
    profiles = [relay.registry.find(name) for name in join_team(relay, HARD_TEAM)]
    return [
        {
            "name": profile.name,
            "kind": KINDS[profile.skills[0]],
            "owner": profile.owner,
            "trust": relay.trust.score(profile.name),
        }
        for profile in profiles
    ]


def _score_changes(history: History) -> list[dict]:
    """For each recent run: every agent's score before and after, with the reasons."""
    runs = []
    for run in history.all()[:RUNS_TO_COMPARE]:
        job = history.find(run["id"])
        why = {agent["name"]: [] for agent in job["agents"]}
        for step in job["steps"]:
            if step["kind"] == "trust":
                reason = step["text"].split(": ", 1)[-1]
                why[step["who"]].append({**step["data"], "why": reason})
        scores = [
            {
                "name": agent["name"],
                "before": agent["trust_before"],
                "after": agent["trust"],
                "why": why[agent["name"]],
            }
            for agent in job["agents"]
        ]
        runs.append({**run, "agents": scores})
    return runs


def _understood(details: dict, source: str) -> dict:
    """What the page shows for a person to check. Bad numbers fall back to usual."""
    needs = []
    for shelter, short, usual in (
        (RIVERSIDE, "riverside", "18:00"),
        (EASTSIDE, "eastside", "17:00"),
    ):
        kits, by = details.get(f"{short}_kits"), details.get(f"{short}_by")
        if kits is None or not 1 <= kits <= 1000:
            continue
        try:
            in_time = minutes(by or usual) > minutes(START)
        except ValueError:
            in_time = False
        needs.append({"shelter": shelter, "kits": kits, "by": by if by and in_time else usual})
    low_trust = bool(details.get("no_trusted_warehouse"))
    if low_trust:  # this case is about one shelter
        needs = [need for need in needs if need["shelter"] == RIVERSIDE]
    small = [need["shelter"] for need in needs] == [RIVERSIDE] and (
        needs[0]["kits"] <= SMALL_JOB
    )
    mode = "low-trust" if low_trust else "small" if small else "hard"
    return {"needs": needs, "mode": mode, "source": source}


def _known(session: Session, who: Who) -> Job:
    job = session.current_job()
    if who.agent and who.agent not in job.agents:
        raise HTTPException(404, f"{who.agent} is not in this job.")
    return job
