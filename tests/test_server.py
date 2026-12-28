"""Milestone 5 checks: the dashboard can run, approve, reject and attack."""

import asyncio
import socket

import httpx
import pytest

from relay import server
from relay.__main__ import main
from relay.server import create_app


def with_page(scenario):
    """Run a scenario against the app, without opening a real port."""

    async def main():
        app = create_app("", "", seconds_per_tick=0.001, db=":memory:")
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as page:
            await scenario(page)

    asyncio.run(asyncio.wait_for(main(), timeout=20))


async def job_when(page, ready):
    while True:
        job = (await page.get("/api/state")).json()["job"]
        assert not job["error"]
        if ready(job):
            return job
        await asyncio.sleep(0.005)


def test_reject_then_approve_then_arrive():
    async def scenario(page):
        await page.post("/api/start", json={"kits": 150})
        first = await job_when(page, lambda job: job["question"])
        await page.post("/api/deal", json={"approved": False, "reason": "too far"})
        second = await job_when(
            page, lambda job: job["question"] and job["question"] != first["question"]
        )
        assert second["question"]["suppliers"] != first["question"]["suppliers"]
        await page.post("/api/deal", json={"approved": True})
        done = await job_when(page, lambda job: job["phase"] == "finished")
        assert done["kits_here"] == 150

    with_page(scenario)


def test_stop_holds_everything_until_resume():
    async def scenario(page):
        await page.post("/api/start", json={})
        await job_when(page, lambda job: job["question"])
        await page.post("/api/stop", json={})
        await page.post("/api/deal", json={"approved": True})
        await asyncio.sleep(0.2)
        job = (await page.get("/api/state")).json()["job"]
        assert job["everyone_stopped"] and not job["deal_signed"]
        await page.post("/api/resume", json={})
        await job_when(page, lambda job: job["phase"] == "finished")

    with_page(scenario)


def test_wrong_requests_are_refused():
    async def scenario(page):
        assert (await page.post("/api/stop", json={})).status_code == 409
        assert (await page.post("/api/start", json={"kits": 0})).status_code == 422
        await page.post("/api/start", json={})
        assert (await page.post("/api/stop", json={"agent": "X"})).status_code == 404
        assert (await page.post("/api/attack/unknown")).status_code == 404

    with_page(scenario)


def test_attacks_and_page_load():
    async def scenario(page):
        assert "Relay" in (await page.get("/")).text
        report = (await page.post("/api/attack/impersonation")).json()
        assert (report["score_after"], report["blocked"]) == (20, True)

    with_page(scenario)


def test_added_agents_join_the_map_and_can_win_the_job():
    async def scenario(page):
        near = {"kind": "warehouse", "name": "Canal Store", "minutes_away": 20}
        assert (await page.post("/api/agents", json=near)).status_code == 200
        assert (await page.post("/api/agents", json=near)).status_code == 409
        await page.post("/api/start", json={})
        job = await job_when(page, lambda job: job["question"])
        assert job["roads"]["Canal Store"] == {"Canal Store road": 20}
        assert job["question"]["suppliers"][0]["name"] == "Canal Store"
        # A truck can join while the others are already working.
        truck = {"kind": "truck", "name": "Big Lorry", "kits": 300}
        await page.post("/api/agents", json=truck)
        kinds = {a["name"]: a["kind"] for a in job["agents"]}
        assert kinds["Canal Store"] == "warehouse" and "Big Lorry" not in kinds
        job = (await page.get("/api/state")).json()["job"]
        assert job["agents"][-1]["name"] == "Big Lorry"
        await page.post("/api/reset", json={})
        job = (await page.get("/api/state")).json()["job"]
        assert (len(job["agents"]), job["phase"]) == (5, "ready")

    with_page(scenario)


# The new page: typed requests, waiting for the viewer, trust and history

REQUEST = "Riverside needs 120 kits by 7 PM and Eastside needs 80 by 6 PM."


def test_a_typed_request_is_understood():
    async def scenario(page):
        reply = await page.post("/api/understand", json={"text": REQUEST})
        assert reply.json()["needs"] == [
            {"shelter": "Riverside Shelter", "kits": 120, "by": "19:00"},
            {"shelter": "Eastside Shelter", "kits": 80, "by": "18:00"},
        ]
        unclear = await page.post("/api/understand", json={"text": "hello there"})
        assert unclear.json()["needs"] == []
        poor = "Riverside needs 200 kits by 6 PM, but no warehouse has a good record"
        reply = await page.post("/api/understand", json={"text": poor})
        assert reply.json()["mode"] == "low-trust"

    with_page(scenario)


def test_agents_wait_for_the_viewer_and_the_run_is_kept():
    async def scenario(page):
        needs = (await page.post("/api/understand", json={"text": REQUEST})).json()
        order = {"mode": "hard", "needs": needs["needs"], "request": REQUEST}
        await page.post("/api/start", json={**order, "follow": True})
        await asyncio.sleep(0.3)
        job = (await page.get("/api/state")).json()["job"]
        assert not [step for step in job["steps"] if step["kind"] == "decision"]

        while job["phase"] != "finished":
            if job["question"]:
                await page.post("/api/deal", json={"approved": True})
            seen = {"number": job["number"], "steps": len(job["steps"])}
            await page.post("/api/seen", json=seen)
            await asyncio.sleep(0.01)
            job = (await page.get("/api/state")).json()["job"]
            assert not job["error"]
        assert [shelter["kits_here"] for shelter in job["shelters"]] == [120, 80]

        for agent in job["agents"]:  # the saved changes explain every new score
            changes = [
                step["data"]["points"]
                for step in job["steps"]
                if step["kind"] == "trust" and step["who"] == agent["name"]
            ]
            assert agent["trust"] == agent["trust_before"] + sum(changes)

        await asyncio.sleep(0.05)
        [run] = (await page.get("/api/history")).json()
        assert run["request"] == REQUEST
        old = (await page.get(f"/api/history/{run['id']}")).json()
        assert old["steps"] == job["steps"]

    with_page(scenario)


def test_the_first_example_replays_its_saved_ai_answers():
    async def scenario(page):
        await page.post("/api/start", json={"mode": "hard"})
        while True:
            job = await job_when(page, lambda j: j["question"] or j["phase"] == "finished")
            if job["phase"] == "finished":
                break
            await page.post("/api/deal", json={"approved": True})
            await asyncio.sleep(0.01)
        saved = [
            step
            for step in job["steps"]
            if step["kind"] == "decision" and step["source"].startswith("saved")
        ]
        assert len(saved) == 28 and job["kits_here"] == 300

    with_page(scenario)


def test_attacks_give_the_page_steps_to_show():
    async def scenario(page):
        fake = (await page.post("/api/attack/impersonation")).json()
        tries = [step for step in fake["steps"] if step["kind"] == "attack"]
        assert [step["what"] for step in tries] == ["stopped", "stopped"]
        assert "pretended to be Hilltop" in tries[0]["why"]

        praise = (await page.post("/api/attack/fake-reviews")).json()
        tries = [step for step in praise["steps"] if step["kind"] == "attack"]
        assert len(tries) == 5 and all(step["what"] == "stopped" for step in tries)

        lie = (await page.post("/api/attack/bad-work")).json()
        assert any(step["kind"] == "proof" for step in lie["steps"])

    with_page(scenario)


def test_agents_page_shows_the_town_and_why_scores_changed():
    async def scenario(page):
        await page.post("/api/start", json={"mode": "small", "request": "120 kits"})
        for _ in range(3000):
            job = (await page.get("/api/state")).json()["job"]
            if job["phase"] == "finished":
                break
            if job["question"]:
                await page.post("/api/deal", json={"approved": True})
            await asyncio.sleep(0.01)
        town = (await page.get("/api/agents")).json()
        assert len(town["agents"]) == 7
        scores = {one["name"]: one for one in town["runs"][0]["agents"]}
        station = scores["Station Road Store"]
        assert station["after"] < station["before"]
        assert any("60 of 120" in change["why"] for change in station["why"])

    with_page(scenario)


def test_page_can_tell_that_the_code_changed_after_the_server_started(monkeypatch):
    async def check(page):
        reply = await page.get("/api/version")
        assert reply.json() == {"current": True}
        assert reply.headers["cache-control"] == "no-cache"
        monkeypatch.setattr(server, "_code_now", lambda: {"relay/new.py": 1})
        assert (await page.get("/api/version")).json() == {"current": False}

    with_page(check)


def test_serve_says_so_when_another_window_is_still_running(monkeypatch):
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        port = other.getsockname()[1]
        monkeypatch.setattr("sys.argv", ["relay", "serve", "--port", str(port)])
        with pytest.raises(SystemExit, match="already in use"):
            main()


def test_online_visitors_have_their_own_runs_and_past_runs():
    async def main():
        app = create_app("a-key", "", seconds_per_tick=0.001, online=True)

        def visitor():
            transport = httpx.ASGITransport(app=app)
            return httpx.AsyncClient(transport=transport, base_url="https://t")

        async with visitor() as one, visitor() as two:
            state = (await one.get("/api/state")).json()
            assert state["online"] and not state["has_key"]  # live AI is off
            await one.post("/api/start", json={"mode": "small", "request": "one's words"})
            await job_when(one, lambda job: job["question"])
            theirs = (await two.get("/api/state")).json()["job"]
            assert theirs["phase"] == "ready" and theirs["request"] == ""
            await two.post("/api/stop", json={})
            await two.post("/api/reset", json={})
            job = (await one.get("/api/state")).json()["job"]
            assert job["question"] and not job["everyone_stopped"]
            while job["phase"] != "finished":
                if job["question"]:
                    await one.post("/api/deal", json={"approved": True})
                    await asyncio.sleep(0.01)
                job = await job_when(
                    one, lambda job: job["question"] or job["phase"] == "finished"
                )
            for _ in range(100):  # it is saved just after the job finishes
                if (await one.get("/api/history")).json():
                    break
                await asyncio.sleep(0.01)
            assert len((await one.get("/api/history")).json()) == 1
            assert (await two.get("/api/history")).json() == []

    asyncio.run(asyncio.wait_for(main(), timeout=20))
