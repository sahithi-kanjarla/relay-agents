// The other pages: who the agents are, earlier runs, and the three attacks.

import { icon } from "./stage.js";
import { ROLES, safe, say } from "./words.js";

const JOBS = {
  shelter: "Asks for water kits, compares the offers and makes the deals.",
  warehouse: "Offers the kits it can spare, and may ask another warehouse for help.",
  truck: "Carries kits, if it can arrive on time and still get its driver home.",
};
const SCORES = {
  shelter: "Shelters start at 50. They are the ones asking for help, so deliveries do not change their score.",
  warehouse: "Goes up when it loads what it promised. Goes down when it is late, short or lies.",
  truck: "Goes up when it arrives on time. Goes down when it is late or leaves a deal.",
};

export function agentsHtml({ agents, runs }, name) {
  const cards = agents.map((agent) => `<button class="person ${agent.name === name ? "on" : ""}" data-person="${safe(agent.name)}">
      ${icon(agent)}<span><b>${safe(agent.name)}</b><small>${ROLES[agent.kind]}, run by ${safe(agent.owner)}</small></span><strong>${agent.trust}</strong></button>`).join("");
  const agent = agents.find((one) => one.name === name);
  const its = runs.map((run) => ({ ...run, ...run.agents.find((one) => one.name === name) })).filter((run) => run.before !== undefined).slice(0, 3);
  const lines = its.map(({ request, before, after, why, finished }) => `<li><div><b>${say(request || "A run")}</b><small>${safe(finished)}</small></div>
      <i class="scale"><s style="width:${before}%"></s><u class="${after < before ? "down" : "up"}" style="left:${Math.min(before, after)}%;width:${Math.abs(after - before)}%"></u></i>
      <span>${after === before ? `${before}, no change` : `${before} to ${after}`}</span>
      ${why.length ? `<p>${why.map((one) => `<b>${one.points > 0 ? "+" : ""}${one.points}</b> ${say(one.why)}`).join("<br>")}</p>` : ""}</li>`).join("");
  return `<div class="split"><div><h2>Agents</h2><p class="why">Seven agents with seven different owners. The number is trust, from 0 to 100.</p>${cards}</div>
    <div class="about"><div class="who">${icon(agent)}<div><h2>${safe(name)}</h2><p>${ROLES[agent.kind]}, run by ${safe(agent.owner)}</p></div><strong>${agent.trust}</strong></div>
      <p>${JOBS[agent.kind]}</p><p>${SCORES[agent.kind]}</p>
      <h3>How its score changed in the last runs</h3><p class="why">Scores go back to the start for each new run. Some examples start with a weaker record. All records are made up.</p><ul class="scores">${lines || "<li>It has not been in a run yet.</li>"}</ul></div></div>`;
}

export function pastHtml(runs) {
  return `<h2>Past runs</h2><p class="why">Click a run to see how it went, or to watch it again. The last 30 are kept.</p><div class="runs">${runs.map((run) => `<button data-run="${run.id}"><b>${say(run.request || "A run")}</b>
    <span class="${run.outcome.includes("needs a person") ? "short" : ""}">${say(run.outcome.replaceAll(" Shelter", "").split("; stopped")[0].replaceAll(";", " and"))}</span><small>${safe(run.finished)}</small></button>`).join("") || "<p>No finished runs yet.</p>"}</div>`;
}

export const ATTACKS = {
  impersonation: ["Fake identity", "A bad agent says it is Hilltop Warehouse.", "Relay checks the signature on every message."],
  "fake-reviews": ["Fake reviews", "A bad agent makes friends up, and they all praise it.", "Relay counts a review only after a real delivery."],
  "bad-work": ["Bad work", "A bad agent promises 200 kits, but loads 120 and lies.", "Relay compares its signed promise with what was loaded."],
};

export const attacksHtml = (waiting) => `<h2>Try to cheat them</h2><p class="why">QuickStock Depot is the bad agent. Each attack really runs against the same safety checks, on its own copy of the town.${waiting ? " Your run is waiting for you. Starting an attack ends it." : ""}</p>
  <div class="three">${Object.entries(ATTACKS).map(([name, [title, text, defence]]) => `<button data-attack="${name}"><img class="icon" src="icons/fake.svg" alt=""><b>${title}</b><span>${text}</span><span>${defence}</span><em>Run this attack</em></button>`).join("")}</div>`;
