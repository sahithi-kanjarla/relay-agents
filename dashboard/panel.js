// The right side: what the working agent wants, what it chose and why.
// It also holds the questions that only a person may answer.

import { icon } from "./stage.js";
import { capital, plain, safe, say, short, sourceTag, written } from "./words.js";

// Every agent's job in everyday words. Its own words are under "See all its plans".
function wants(agent, job) {
  const need = job.shelters.find((shelter) => shelter.name === agent.name);
  if (need) return `Get ${need.kits_wanted} kits here by ${need.deadline}`;
  if (agent.kind === "warehouse") return "Help the shelters, but keep some kits for its own area";
  return "Take a trip it can finish on time";
}

// beats holds everything shown so far. The last one is on screen now.
export function thinkingHtml(agent, beats, job, { canStop, pinned }) {
  const last = (test) => beats.findLast((beat) => beat.agent === agent.name && test(beat));
  const now = beats.at(-1);
  const mine = now?.agent === agent.name;
  const planned = last((beat) => beat.plan);
  const act = last((beat) => beat.decision);
  const check = last((beat) => beat.part === "check");
  const round = last(() => true)?.round;
  const newPlan = mine && now.plan && now.part === "plan";
  const chose = newPlan || !act ? planned && (written(planned.plan.options[planned.plan.chosen - 1].plan) || "One of its plans") : act.say.replace(`${short(agent.name)} `, "");
  const why = newPlan || !act ? planned?.plan.why_not_the_others : act.decision.why;
  const source = newPlan || !act ? planned?.source : act.source;
  const row = (name, text, extra = "") => (text ? `<dt>${name}</dt><dd class="${extra}">${text}</dd>` : "");
  const line = (text) => capital(plain(text)).replace(/^\d\. /, "");

  return `<div class="who">${icon(agent)}<div><h2>${safe(agent.name)}</h2><p>${round ? `Round ${round} of its loop` : "Waiting for a message"}</p></div></div>
    <dl>${row("Wants", say(wants(agent, job)))}${row("Chose", chose && say(line(chose)))}${row("Why", why && say(line(why)))}
      ${check && check.index >= (act?.index ?? 0) ? row(check.bad ? "Problem" : "Checked", say(line(check.say.replace(/^.+? checks[:,]? (the load: |and )?/, ""))), check.bad ? "wrong" : "") : ""}</dl>
    ${planned ? `<details><summary>See all its plans</summary><p><b>Its goal:</b> ${say(planned.plan.goal)}</p>
      <ol class="plans">${planned.plan.options.map((option, i) => `<li class="${i === planned.plan.chosen - 1 ? "chosen" : ""}">${say(written(option.plan) || "The AI wrote this plan badly, so it is not shown")}</li>`).join("")}</ol>
      <p><b>Why not the others:</b> ${say(planned.plan.why_not_the_others)}</p>${sourceTag(source)}</details>` : ""}
    <div class="bottom">${canStop ? `<button data-halt="${safe(agent.name)}">${agent.stopped ? "Let it continue" : "Stop this agent"}</button>` : ""}
      ${pinned ? "<button data-follow>Follow the working agent</button>" : ""}</div>`;
}

export function questionHtml(question, job, trust) {
  if (question.kind === "dispute") {
    const names = question.agents.map((name) => `<button data-blame="${safe(name)}">${safe(name)}</button>`).join("");
    return `<div id="deal"><h2>Who was responsible?</h2><p>${say(question.about)}</p>${names}<button data-blame="">Nobody</button></div>`;
  }
  const [supplier] = question.suppliers;
  const to = question.deliver_to ?? job.shelters[0].name;
  const need = job.shelters.find((shelter) => shelter.name === to);
  const row = (name, value) => `<dt>${name}</dt><dd>${value}</dd>`;
  return `<form id="deal"><h2>Send ${supplier.kits} kits to ${safe(short(to))}?</h2>
    <dl>${row("From", `${safe(supplier.name)}<small>Trust ${trust[supplier.name]}, ready at ${say(supplier.ready)}</small>`)}
      ${row("Truck", `${safe(question.transport)}<small>Trust ${trust[question.transport]}</small>`)}
      ${row("Arrives", `${say(question.arrival)}<small>Needed by ${say(need.deadline)}</small>`)}</dl>
    <button class="big" value="yes">Approve</button>
    <input id="why" maxlength="200" aria-label="Reason, if you say no" placeholder="Reason, if you say no"><button class="red" value="no">Say no</button></form>`;
}
