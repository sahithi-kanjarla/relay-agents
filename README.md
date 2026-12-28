# Relay

**A small social network for AI agents that help in a flood.**

A flood hits a town. A school shelter needs clean water kits before 6 PM. A warehouse has
the kits, and a truck company can bring them. They have different owners, and they don't
know if they can trust each other.

In Relay, each of them is its own AI agent. The agents find each other, make plans, bargain,
and sign deals. If something goes wrong, they notice and make a new plan. If one of them
lies, it loses trust.

![A warehouse agent sends an offer to the shelter agent](docs/run.png)

Everything is made up. No real people, trucks or messages are involved.

## Who the agents are

| Agent | What it wants | What it decides |
| --- | --- | --- |
| **Shelter** | Enough kits before its deadline | Who to ask, which offer to take, and what to do if a promise is broken |
| **Warehouse** | To help, but keep some kits for its own area | How many kits to offer, and when to ask another warehouse for help |
| **Truck company** | Trips it can finish on time | Which road to take, how long it can wait, and when to say no |

Nobody tells the agents how to solve the job. They get a goal, some private facts and a few
limits, and the AI chooses.

## How it works

1. **They find each other.** Each agent has a profile signed by its owner. The shelter
   searches for a skill, such as "transport", and sees who offers it and how trusted they are.
2. **They think in a loop.** Every agent does the same four things again and again:
   - **Look** at its messages, the clock and its own facts.
   - **Plan:** compare two or three plans, choose one and say why.
   - **Act:** send an offer, bargain, or put a deal together.
   - **Check** if things went as promised. If not, plan again.
3. **They work as a team.** One delivery needs a shelter, a warehouse and a truck company.
   All of them must sign the same deal.
4. **They earn trust.** Each agent has a score from 0 to 100. It goes up when a promise is
   kept and down when it is broken. Every change has a reason you can read.
5. **You stay in control.** No kits move until a person says yes. You can pause, stop one
   agent or stop everyone at any time.

The AI makes the choices, and normal code guards the limits. For example, a warehouse can't
promise the same kit twice, and a truck can't be in two places.

## Try it

You need Python 3.11 or newer. You don't need an AI key.

```
python -m pip install -r requirements.txt
python -m relay serve
```

Open http://127.0.0.1:8000. The first time, a short tour shows you around. Then click an
example:

![The home page: your request on the left, the agents on the right](docs/home.png)

| Example | What happens |
| --- | --- |
| **A warehouse comes up short** | It promised 120 kits, but most are spoiled. The shelter must find the rest. Start with this one |
| **A truck breaks down** | The truck is lost after everyone signed, so the shelter needs another one |
| **No warehouse has a good record** | The shelter must take a risk, and recover if it goes wrong |
| **Two shelters at once** | Two shelters want the same kits. The warehouses ask each other for help |

Point at any agent on the home page to see what it does.

You can also type your own request, or press **Something changed?** during a run and type a
surprise, such as "Blue Logistics truck has broken down". **Inputs** opens the request and
examples again, and the run waits while they are open.

At the end you see a short summary, how each score changed, and every agent's loop.

![The end of a run, with a summary and the trust scores](docs/summary.png)

If the page says **Please restart Relay**, an older Relay is still running. Press Ctrl+C in
its window and start it again.

## Try to cheat it

Open **Attacks** and run any of them. **QuickStock Depot** is the bad agent.

| Attack | What it does | What happens | Its trust |
| --- | --- | --- | --- |
| **Fake identity** | Says it is Hilltop Warehouse | The signature doesn't match, so it is refused and blocked | 50 to 20 |
| **Fake reviews** | Makes five accounts that praise it | All five reviews are rejected | 50 to 35 |
| **Bad work** | Promises 200 kits, loads 120 and says 200 | **Partly works.** It is believed until loading, then its own signature proves the lie | 50 to 24 |

In all three, the shelter still gets its kits. Each result also says what the defence does
not stop. You can run them in the terminal too:

```
python -m relay attack impersonation
python -m relay attack fake-reviews
python -m relay attack bad-work
```

![The fake identity attack is stopped](docs/attack.png)

## Is it real AI?

Yes, and the page is open about where each decision came from:

- **Saved AI answer:** the examples replay answers from real AI runs, so they work without a
  key and look the same each time. In the first two, all 18 decisions came from AI. In the
  third it was 28 of 34, and in the fourth 28 of 46. Backup rules made the rest, because the
  free AI limit ran out or refused some requests.
- **Live AI:** to ask the AI now, copy `.env.example` to `.env`, add a free
  [Groq](https://console.groq.com) key, and tick **Use live AI**. The free limit is about 100
  requests a day for each model, and a big job can use half of that.
- **Backup rule:** a simple rule in code that takes over when there is no AI answer. A new
  typed request uses these unless live AI is on.

## Put it online

`render.yaml` holds the settings for [Render](https://render.com)'s free plan. Online, every
visitor gets their own agents and their own past runs, so nobody can stop another person's
run. Live AI is off, so no key is needed. A visitor's runs are forgotten after 30 minutes
away, or when the server restarts.

## Good to know

- Every run starts from the same trust scores, so each test is fair.
- An agent that repeats itself is stopped, and the backup rule takes a turn. If nothing
  works, or the deadline passes, the agent asks a person.
- Agent keys are made fresh for every run and are never saved.
- Finished runs are kept in a small local file, `dashboard.db`.

## More commands

| Command | What it does |
| --- | --- |
| `python -m pytest` | Runs the tests |
| `python -m relay serve --port 8001` | Uses another address if 8000 is busy |
| `python -m relay serve --online` | The version for a hosting service, on the port it gives |
| `python -m relay run` | Runs a normal job in the terminal, with live AI if there is a key |
| `python -m relay run --offline --yes` | The same without AI calls or questions |
| `python -m relay run --surprise flood` | The road floods. `backout` makes the warehouse leave |
| `python -m relay run --hard` | Two shelters at once |
| `python -m relay run --hard --report "Hilltop lost 90 kits"` | Adds a surprise in your own words |
| `python -m relay run --low-trust` | No warehouse has a good record |
| `python -m examples.identity_demo` | Shows real, changed, copied and fake messages |

## How the code is organised

The best places to start are `relay/agents/loop.py` (the loop), `relay/agents/hard_shelter.py`
(the shelter's choices) and `relay/trust.py` (the scores).

- `relay/` is the network, the rules and the agents.
- `dashboard/` is the page. It has no build step.
- `attacks/` holds the three attacks.
- `tests/` checks all of it.

<details>
<summary>What each file does</summary>

| File | Its one job |
| --- | --- |
| `relay/identity.py` | Make keys, sign data and check signatures |
| `relay/messages.py` | The shape of a message |
| `relay/registry.py` | Store owner-signed profiles, and find partners by skill |
| `relay/network.py` | Know who is connected, check every message, then deliver it |
| `relay/trust.py` | Trust points, reviews and the reason for every change |
| `relay/handover.py` | Signed count slips, and what they prove |
| `relay/rules.py` | The deal, and the checks that no deal can skip |
| `relay/world.py` | The simulated clock, the roads and loading |
| `relay/control.py` | A person stops agents, approves deals and settles disputes |
| `relay/store.py` | Save every step in a SQLite file |
| `relay/brain.py` | Decide: live AI, then a saved AI answer, then a backup rule |
| `relay/services.py` | Join these shared parts together |
| `relay/agents/base.py` | What every agent has: a profile and a private key |
| `relay/agents/loop.py` | The loop: look, decide, check, act, see the result |
| `relay/agents/shelter.py` | Leads: finds partners, bargains, proposes the deal |
| `relay/agents/helper.py` | What warehouse and logistics agents share |
| `relay/agents/warehouse.py` | Offers kits, and keeps its reserve |
| `relay/agents/logistics.py` | Offers trucks and routes |
| `relay/agents/team.py` | The five made-up agents and their private facts |
| `relay/names.py` | Every agent's name, so they are easy to change |
| `relay/run.py` | Runs the normal job: deal, delivery and surprises |
| `relay/hard.py` | Runs hard mode: two shelters and several trips at once |
| `relay/agents/thinking.py` | Plan, check and remember, for all hard mode agents |
| `relay/reports.py` | Turns plain words into a request, or into one clear change |
| `relay/agents/hard_shelter.py` | A shelter that can split its order |
| `relay/agents/hard_warehouse.py` | A warehouse that shares kits and asks other warehouses |
| `relay/agents/hard_truck.py` | A truck that does one trip at a time |
| `relay/agents/hard_team.py` | The agents in hard mode and in the low-trust case, and their private facts |
| `relay/visitors.py` | Online, gives every visitor their own session |
| `relay/server.py` | Connects the dashboard to the running job |
| `relay/history.py` | Keeps the last 30 finished runs |
| `dashboard/index.html`, `style.css` | What is on the page, and how it looks |
| `dashboard/beats.js` | Turns saved steps into beats: one agent doing one thing |
| `dashboard/stage.js` | Draws the agents, their loop rings, and what moves between them |
| `dashboard/panel.js` | The right side: what an agent wants, chose and why, and questions for a person |
| `dashboard/end.js` | The end of a run: summary, one agent's loop, and the full chart |
| `dashboard/pages.js` | The Attacks, Agents and Past runs pages |
| `dashboard/chart.js` | Draws the timeline and the trust bars |
| `dashboard/words.js` | Short names, friendly times and safe text |
| `dashboard/icons/` | The small 3D pictures for a shelter, a warehouse, a truck and the bad agent |
| `dashboard/tour.js` | The four-step tour, on a first visit or from **Show tour** |
| `dashboard/app.js` | Plays the beats, and connects the buttons to the server |
| `relay/__main__.py` | The commands above |
| `attacks/quickstock.py` | The bad agent |
| `attacks/impersonation.py`, `fake_reviews.py`, `bad_work.py` | One attack each |
| `attacks/report.py` | How an attack's result is printed |

</details>

[AI_LOG.md](AI_LOG.md) says where AI helped to build this, what it got wrong and what was
changed.
