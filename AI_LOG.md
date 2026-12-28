# AI log

## What AI was used for

| When | Used for |
| --- | --- |
| Planning | Explaining the three problem statements, suggesting ideas, writing the plan |
| Research | ChatGPT, used by me for research |
| Milestone 1 | Writing the identity code, demo, tests and README |
| Milestone 2 | Writing the agent loop, discovery, bargaining, deal rules and tests |
| Milestone 3 | Writing delivery, surprises, handover slips, trust, reviews and tests |
| Milestone 4 | Writing the three attacks, their reports and tests |
| Milestone 5 | Writing the stop control, dashboard server, web page, 3D town and tests |
| Hard mode | Writing the two-shelter job, warehouse talks, typed surprises and tests |
| Smarter agents | Writing the planning, checking and memory code, the low-trust case and tests |
| Online version | Giving every visitor their own run, the hosting settings and tests |
| While Relay runs | Groq `openai/gpt-oss-120b` makes the agents' decisions |

## What AI got wrong

| When | What happened | What was done |
| --- | --- | --- |
| Planning | The AI started the build twice before being asked to | Stopped both times; nothing from those starts was kept |
| Milestone 2, live run 1 | Station Road Store refused at 13:00 because it was "before opening hour", though it could have offered kits for 16:00 | Told warehouse agents that they can offer kits for later the same day |
| Milestone 2, live run 1 | Blue Logistics allowed 105 minutes for unloading, so there was nothing to bargain about | Gave each transport company a preferred time (10) and a longest time (15), and code now enforces the longest |
| Milestone 2, live run 2 | The shelter picked Station Road Store, which was later and less trusted, without comparing it with Hilltop | Told the shelter to compare all offers and say why one is better. This did not fix it |
| Milestone 2, live run 3 | It picked Station Road Store again, because Hilltop's note said "no truck" and Station Road's did not. Neither has one | Code now shows the earliest arrival for each offer, and the shelter is told that no warehouse has a truck |
| Milestone 2, live run 4 | It chose Hilltop correctly, but searched for transport twice although Blue Logistics had already offered | Code now blocks a repeat search and tells the agent to bargain |
| Milestone 3, live back-out run | When Hilltop left, the shelter gave up and asked a person, though Station Road Store had kits and it had not searched for a truck from there | The shelter now sees what it has not tried yet, and code blocks giving up while something is left |
| Milestone 3, live runs | Twice it searched for transport but left out which warehouse. Code blocked it, and it corrected itself in the next round | Kept as it is, with a clearer action description |
| Milestone 3, live run on the smaller `gpt-oss-20b` model | The shelter proposed the same impossible deal eight times in a row, until it hit the 12-round limit | Agents now remember their last steps, blocked choices say what could help, and after three blocks in a row the backup rule takes one turn |
| Milestone 3, live run on `gpt-oss-20b` | The agents haggled for so long that an agreed arrival time became impossible, and they kept using that old offer | Out-of-date offers are now dropped, so the agent has to ask again |
| Milestone 3, live runs | Answers often left out a needed detail, such as the ready time | The answer format now makes each action's own details compulsory |
| Milestone 3, live run on `gpt-oss-20b` | Blue Logistics misread its own 15-minute limit and refused, so no deal was made and the shelter asked a person | Renamed the private facts in plain words, such as "can wait at most" |
| Milestone 4, bad work attack | After the bad delivery, the search for the missing 80 kits never finished. Each new offer was out of date five minutes later | The shelter now leaves 15 minutes to agree a deal before a pickup |
| Milestone 4, bad work attack | The first report said the attack did not get through, but the shelter had believed the false promise until loading | The report now says "partly" and explains why |
| Milestone 4, plan | The plan expected a score of 25 after bad work. The real result is 24, because the shelter's bad review also counts | Reported the real number |
| Milestone 5, first dashboard | The first page was a flat map with too much text, and it could only show the five starting agents | Rejected by me. Rebuilt as a 3D town drawn from the agent list, so it grows when agents are added |
| Hard mode, live test | Hilltop mixed up its reserve (40) with its stock (260), so it thought it had almost no kits, and it wrote that private number in a note | Gave the facts clearer names and told it which are private. Asked again, it kept 100 for Eastside and asked for exactly the missing 80 |
| Hard mode, first version | The offline word search missed "Eastside," because of the comma, and a shelter kept trying to ask a person but was blocked 11 times | Fixed both, and added tests |
| Smarter agents, live test 1 | Asked for a plan with two low-trust warehouses, the AI never thought of splitting the order | Told it what plans can vary in (how much from whom, which first, what backup), but not which is best |
| Smarter agents, live test 2 | It then compared splitting with one source, but chose one source, saying two unreliable ones double the risk | Left the choice to the AI. The case was changed so that either plan can go wrong and must be repaired |
| Smarter agents, full live run | After Hilltop loaded 140 of 180, the shelter's new plan still spoke of 180 kits from Hilltop, and code blocked it. It then corrected itself, searched again and got all 200 kits | Code checks caught 7 impossible choices in this run. Not yet fixed: the shelter could see the state of its signed deliveries more clearly |
| Smarter agents, full live run | The free Groq limit ran out after 28 of 34 decisions | The labelled backup rules finished the job |
| Smarter agents, replay | The saved run did not play back the same, because offline agents answered one by one and saw messages early | Now everyone reads their messages first and then all answer |
| Second dashboard, in 3D | It ran too quickly and I could not follow what was happening | Rejected by me. Rebuilt as a page that shows one moment at a time and waits for the viewer |
| New page, first browser test | The stage was empty, because it used the wrong names for the kinds of agents, and the code hid the error | Fixed the names, and errors are no longer hidden |
| Third page, one moment at a time | I had to click Next for everything and could not see a loop, only two agents talking | Rejected by me. It now runs by itself on one screen, and every agent has a loop ring that lights up |
| Fourth page, all on one screen | Seven agents and 46 decisions were too much to follow, and it felt crowded on a small laptop | I asked for something easier. Now the first example has five agents, messages travel along a line, and the right side says only what the agent wants, chose and why |
| Small job, live run on `qwen/qwen3.8-27b` | All 18 decisions came from AI, but two plans were written as code or left empty | Relay now refuses such plans and asks again |
| Small job, second live run | The shelter kept asking the same warehouses and let good offers run out. I stopped it after about ten minutes. It would have ended at its limit of 12 rounds, but without the kits | Relay now refuses a third search for the same thing, so the backup rule takes a turn. A shelter also stops and asks a person at its deadline. `tests/test_runs_end.py` checks both |
| Live AI from the page | 7 AI decisions, then the free limit ran out. The run carried on with saved or backup answers, each labelled | The page stalled once in this test, so it now measures real time while it waits |
| Page after an update | Examples did nothing and attacks said "not found", because my old Relay window was still running with the new page files | The page now says "Please restart Relay", and Relay says so when its address is already in use |
| Two shelters, live run on `gpt-oss-20b` | Groq refused some requests as too many | 28 of 46 decisions came from AI. The labelled backup rules made the other 18 |

## What was changed or rejected

| Suggestion | Decision |
| --- | --- |
| Three agents writing a company brief | Replaced by the flood relief network |
| Scholarship checker | Rejected: mostly fixed rules, so it didn't need agents |
| Blood finder | Dropped: mostly look-ups |
| Telling agents how to bargain step by step | Rejected by me: they get goals, facts and limits, and choose for themselves |
| The sentence at the top, the moving message and the side panel all changed together | Rejected by me: too much to follow at once. Now the words sit beside the working agent, and each step plays one after the other |
| Grey line icons and a grey "Look" | Rejected by me: too plain to understand quickly. I picked small 3D icons, and "Look" got its own colour |
| LangGraph | Not used: a plain loop is easier to explain |
