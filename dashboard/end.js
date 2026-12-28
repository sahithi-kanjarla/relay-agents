// The end of a run: a short summary, one agent's loop at a time, and the full chart.

import { problemWords } from "./beats.js";
import { partName, timeline, trustBars } from "./chart.js";
import { icon } from "./stage.js";
import { capital, list, plain, safe, say, short, sourceTag, written } from "./words.js";

export const VIEWS = { summary: "Summary", loops: "Each agent's loop", chart: "Full chart" };

export function endHtml(view) {
  const tabs = Object.entries(VIEWS).map(([name, title]) => `<button data-view="${name}" class="${name === view ? "on" : ""}">${title}</button>`).join("");
  return `<div class="tabs">${tabs}<button id="replay">Watch again</button></div><div id="view" class="${view}"></div>`;
}

const late = (clock) => { const [h, m] = clock.split(":").map(Number); return h * 60 + m; };

// Three plain sentences, all from the saved steps.
export function summaryHtml(job, beats) {
  const good = job.shelters.every((shelter) => shelter.kits_here >= shelter.kits_wanted);
  const needed = job.shelters.map((s) => `${short(s.name)} needed ${s.kits_wanted} kits by ${s.deadline}`).join(", and ");
  const result = job.shelters.map((s) => {
    const last = job.steps.findLast((step) => step.what === "arrived" && step.who === s.name);
    if (s.kits_here < s.kits_wanted) return `${short(s.name)} got ${s.kits_here} of ${s.kits_wanted} kits, so it asked a person for help.`;
    const early = late(s.deadline) - late(last.time);
    return `${short(s.name)} got all ${s.kits_wanted} kits by ${last.time}, ${early >= 0 ? `${early} minutes early` : `${-early} minutes late`}.`;
  }).join(" ");
  const parts = [["What was needed", `${needed}.`], ["What went wrong", wentWrong(job, beats)], ["How it ended", result]];
  const decisions = job.steps.filter((step) => step.kind === "decision");
  const from = (word) => decisions.filter((step) => step.source.startsWith(word)).length;
  const sources = [["live", "live AI"], ["saved", "saved AI answers"], ["backup", "backup rules"]]
    .filter(([word]) => from(word)).map(([word, name]) => `${from(word)} by ${name}`).join(", ");
  return `<h2>${good ? "Everyone got their kits" : "Not everyone got their kits"}</h2>
    <ol class="story">${parts.map(([title, text]) => `<li><h3>${title}</h3><p>${say(text)}</p></li>`).join("")}</ol>
    <div class="under"><div class="trust"><h3>Trust, before and after</h3>${trustBars(job.agents)}</div>
      <div id="detail"><h3>The agents made ${decisions.length} decisions</h3><p>${sources}.</p><p class="why">Click a trust bar to see why it changed.</p></div></div>`;
}

function wentWrong(job, beats) {
  const shelters = job.shelters.map((shelter) => shelter.name);
  const troubles = job.steps.filter((step) => step.kind === "check" && !step.data.ok && shelters.includes(step.who));
  if (!troubles.length) {
    const blocked = beats.filter((beat) => beat.bad).length;
    return blocked ? `No promise was broken. ${blocked === 1 ? "One plan" : `${blocked} plans`} failed a check, so the agents changed ${blocked === 1 ? "it" : "them"}.` : "Nothing. Every promise was kept.";
  }
  const what = troubles.slice(0, 2).map(({ data }) => `${problemWords(data)}.`).join(" ");
  const later = beats.filter((beat) => beat.index > job.steps.indexOf(troubles[0]) && beat.say.startsWith("Agreed: "));
  const fixes = later.map((beat) => beat.say.replace("Agreed: ", "").replace(/ gives (\S+) (\d+) kits, and (.+) brings them by .*/, " gave $2 kits and $3 drove them"));
  return `${what} ${fixes.length ? `The agents made a new plan: ${list(fixes)}.` : "The agents could not find another way in time."}`;
}

// One agent's rounds. The first thing it hears belongs to the round that follows.
function roundsOf(beats, name) {
  const rounds = [];
  for (const beat of beats.filter((one) => one.agent === name)) {
    if (!rounds.length || (beat.look && rounds.at(-1).beats.some((one) => one.part !== "look"))) rounds.push({ time: beat.time, beats: [] });
    rounds.at(-1).beats.push(beat);
  }
  return rounds;
}

export function loopsHtml(job, beats, name, number) {
  const people = job.agents.map((agent) => `<button data-loop="${safe(agent.name)}" class="${agent.name === name ? "on" : ""}">${icon(agent)}${safe(short(agent.name))}</button>`).join("");
  const rounds = roundsOf(beats, name);
  if (!rounds.length) return `<div class="people">${people}</div><p>This agent had nothing to do in this run.</p>`;
  const chosen = Math.min(number ?? Math.max(0, rounds.findIndex((round) => round.beats.some((beat) => beat.bad))), rounds.length - 1);
  const chips = rounds.map((round, i) => `<button data-round="${i}" class="${i === chosen ? "on" : ""} ${round.beats.some((beat) => beat.bad) ? "failed" : ""}">Round ${i + 1}<small>${say(round.time)}</small></button>`).join("");
  const words = (text) => say(capital(plain(text).replace(`${short(name)} `, "").replace(/^checks[:,]? (and )?/, "").replace(/^\d\. /, "")));
  const card = (part, title, text, why = "", source = "") => `<li class="${part}"><h4>${title}</h4><p>${words(text)}</p>${why ? `<p class="why">${words(why)}</p>` : ""}${sourceTag(source)}</li>`;
  const cards = rounds[chosen].beats.map((beat) => {
    const look = beat.look ? card("look", "Look", "Read its messages, the clock and its own facts") : "";
    const { plan } = beat;
    return look + (plan
      ? card(beat.changed ? "changed" : "plan", beat.changed ? "New plan" : "Plan", written(plan.options[plan.chosen - 1].plan) || "The AI wrote this plan badly, so it is not shown", plan.why_not_the_others, beat.source)
      : card(beat.bad ? "failed" : beat.part, beat.bad ? "Check failed" : partName(beat.part), beat.say, beat.decision?.why, beat.source));
  }).join("");
  const next = rounds[chosen + 1] ? `<button class="next" data-round="${chosen + 1}">Then round ${chosen + 2}</button>` : "";
  return `<div class="people">${people}</div><div class="chips" data-of="${safe(name)}">${chips}</div><ol class="round-cards">${cards}</ol>${next}`;
}

export const chartHtml = () => `<div class="chart"><ul class="key"><li class="look">Look</li><li class="plan">Plan</li><li class="act">Act</li><li class="check">Check</li><li class="changed">New plan</li><li class="failed">Check failed</li><li class="line">Message</li></ul>
  <div id="chart"></div></div><div id="detail"><p class="why">One row for each agent, from left to right in time. Click a block to see that decision.</p></div>`;

export function drawChart(job, beats) {
  const place = document.querySelector("#chart");
  if (place) place.innerHTML = timeline(beats, job.agents, place.clientWidth);
}

export function blockHtml(beat, part) {
  const looking = part === "look";
  const why = beat.plan ? `Not the others, because ${beat.plan.why_not_the_others}` : beat.decision?.why ?? "";
  return `<h3 class="${part}">${partName(part)}, ${safe(short(beat.agent))} at ${say(beat.time)}</h3>
    <p>${looking ? `${safe(short(beat.agent))} read its messages, the clock and its own facts.` : say(beat.say)}</p>
    ${looking ? "" : `<p class="why">${say(why)}</p>${sourceTag(beat.source)}`}`;
}

export function trustHtml(job, name) {
  const { trust, trust_before: before } = job.agents.find((agent) => agent.name === name);
  const changes = job.steps.filter((step) => step.kind === "trust" && step.who === name)
    .map(({ data, text }) => `<li><b>${data.points > 0 ? "+" : ""}${data.points}</b> ${say(text.split(": ").slice(1).join(": "))}</li>`).join("");
  return `<h3>${safe(name)}: ${before} before, ${trust} now</h3>${changes ? `<ul>${changes}</ul>` : "<p>Scores change only after proof from a delivery. It had none in this run.</p>"}`;
}
