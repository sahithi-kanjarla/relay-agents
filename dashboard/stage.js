// The middle of the page: every agent in a fixed place, each with a ring that
// shows its loop, and the messages and kits that move between them.

import { PARTS } from "./beats.js";
import { ROLES, safe } from "./words.js";

const CHEAT = "QuickStock Depot";
const SMALL_TRUCK = '<path d="M2.500 6.500H14v10H2.500zM14 10h4l3.500 3.500v3H14z"/><circle cx="7" cy="17.500" r="1.900"/><circle cx="17.500" cy="17.500" r="1.900"/>';
const WORD_PLACES = { look: [89, 8, "start"], plan: [89, 99, "start"], act: [11, 99, "end"], check: [11, 8, "end"] };

export const TRAVEL = 1500; // milliseconds for a message to cross
const $ = (selector) => document.querySelector(selector);
const nodeOf = (name) => $(`#nodes [data-agent="${CSS.escape(name)}"]`);
// The picture of an agent: a house, a warehouse, a truck, or a mask for the bad agent.
export const icon = ({ name, kind }) => `<img class="icon" src="icons/${name === CHEAT ? "fake" : kind}.svg" alt="">`;

const TRUCK_ROW = 0.83; // how far down the trucks stand
let places = {}; // agent: its place, as parts of the stage's width and height

// The four parts of the loop, clockwise from the top. An arrow head ends each one.
function ring() {
  const arcs = PARTS.map((part, i) => {
    const point = (degrees) => {
      const angle = ((degrees - 90) * Math.PI) / 180;
      return `${50 + 45 * Math.cos(angle)} ${50 + 45 * Math.sin(angle)}`;
    };
    const [x, y, anchor] = WORD_PLACES[part];
    return `<path class="arc ${part}" d="M${point(i * 90 + 6)}A45 45 0 0 1 ${point(i * 90 + 84)}"/>
      <text class="${part}" x="${x}" y="${y}" text-anchor="${anchor}">${part[0].toUpperCase()}${part.slice(1)}</text>`;
  }).join("");
  return `<svg class="ring" viewBox="0 0 100 100" aria-hidden="true">${arcs}</svg>`;
}

export function placeAgents(agents) {
  places = {};
  const column = (kind, x) => {
    const group = agents.filter((agent) => agent.kind === kind);
    const rows = group.length > 2 ? [0.16, 0.48, 0.8] : group.length > 1 ? [0.18, 0.64] : [0.42];
    group.forEach((agent, i) => { places[agent.name] = [x, rows[i] ?? 0.5]; });
  };
  column("shelter", 0.12);
  column("warehouse", 0.88);
  const trucks = agents.filter((agent) => agent.kind === "truck");
  trucks.forEach((truck, i) => { places[truck.name] = [0.5 + (i - (trucks.length - 1) / 2) * (innerWidth < 720 && trucks.length < 3 ? 0.3 : trucks.length < 3 ? 0.26 : 0.21), TRUCK_ROW]; });

  $("#nodes").innerHTML = agents.map(({ name, kind }) => `<button class="node ${kind}" data-agent="${safe(name)}"
      style="left:${places[name][0] * 100}%;top:${places[name][1] * 100}%">
      <span class="disc">${ring()}${icon({ name, kind })}<em class="round" title="Rounds of its loop so far"></em><em class="gain"></em></span><b>${safe(name)}</b>${name.includes(ROLES[kind]) ? "" : `<em class="role">${name === CHEAT ? "Bad agent" : ROLES[kind]}</em>`}<small></small><i class="meter"><u></u></i></button>`).join("");
  $("#moving").innerHTML = "";
  $("#say").hidden = true;
  $("#lines").innerHTML = "";
  $("#stage").classList.remove("talking");
}

// Show one beat: who works, which part of the loop, and what moves.
export function showStage(beat, job, { active = [], part = null, pinned = "", quick = 1, fresh = false, moving = false }) {
  const messages = moving ? beat?.messages ?? [] : [];
  for (const agent of job.agents) {
    const node = nodeOf(agent.name);
    if (!node) continue;
    const on = active.includes(agent.name);
    node.classList.toggle("on", on);
    node.classList.toggle("pinned", pinned === agent.name);
    node.classList.toggle("off", Boolean(agent.stopped || agent.blocked));
    if (fresh || !beat || !messages.length) node.classList.remove("near", "got");
    node.dataset.part = on && part ? part : "";
    node.classList.toggle("bad", on && Boolean(beat?.bad) && part === "check");
    const trust = beat?.trust?.[agent.name] ?? agent.trust_before ?? agent.trust;
    const shelter = job.shelters.find((one) => one.name === agent.name);
    const kits = beat?.kits[agent.name] ?? 0;
    node.querySelector("small").textContent = agent.stopped ? "Stopped by you" : shelter ? `${kits} of ${shelter.kits_wanted} kits` : `Trust ${trust}`;
    node.querySelector(".meter u").style.width = `${shelter ? Math.min(100, (kits / shelter.kits_wanted) * 100) : trust}%`;
    if (on) node.querySelector(".round").textContent = beat?.round || "";
    if (!fresh) continue;
    const gain = beat?.changes[agent.name];
    const label = node.querySelector(".gain");
    label.textContent = gain ? `Trust ${gain > 0 ? "+" : ""}${gain}` : "";
    label.className = `gain ${gain < 0 ? "down" : ""}`;
  }
  $("#stage").classList.toggle("talking", messages.length > 0);
  drawLines(beat?.trips ?? {}, messages);
  if (fresh || !messages.length) $("#moving").replaceChildren();
  if (fresh) for (const message of messages) fly(message, quick);
}

// What the working agent is doing, written beside it. With no agent it sits in the middle.
export function showCaption(text, { beside = "", part = "", bad = false, title = "" } = {}) {
  const box = $("#say");
  box.hidden = !text;
  if (!text) return;
  const heading = title ? `<b>${safe(title)}</b>` : beside && part ? `<b>${bad && part === "check" ? "Check failed" : part[0].toUpperCase() + part.slice(1)}</b>` : "";
  box.className = heading ? (bad ? "failed" : part || "about") : "notice";
  box.innerHTML = heading + safe(text);
  const { clientWidth: w, clientHeight: h } = $("#stage");
  const [x, y] = beside ? at(beside) : [w / 2, h * 0.4];
  const place = places[beside] ?? [0.5, 0.5];
  const [wide, high] = [box.offsetWidth, box.offsetHeight];
  const side = place[0] < 0.2 ? 1 : place[0] > 0.8 ? -1 : 0;
  const left = side > 0 ? x + 88 : side < 0 ? x - 88 - wide : x - wide / 2;
  const top = side || !beside ? y - high / 2 - (side ? 22 : 0) : y - 84 - high;
  // Stay above the trucks, and inside the stage.
  const floor = side && $("#nodes .truck") ? h * TRUCK_ROW - 86 : h;
  const inside = (value, most) => Math.max(4, Math.min(value, most - 4));
  // Words above a truck stay between the shelters and the warehouses, if there is room.
  const gap = !side && beside && w * 0.76 - 170 > wide ? w * 0.12 + 82 : 0;
  box.style.left = `${gap ? Math.max(gap, Math.min(left, w - gap - wide)) : inside(left, w - wide)}px`;
  box.style.top = `${inside(top, floor - high)}px`;
}

const at = (name) => {
  const { clientWidth: w, clientHeight: h } = $("#stage");
  const [x, y] = places[name] ?? [0.5, 0.5];
  return [x * w, y * h];
};

const between = ([x, y], [X, Y], t) => [x + (X - x) * t, y + (Y - y) * t];

// Agreed kits: a line from warehouse to shelter, and the kits on their way.
function drawLines(trips, messages) {
  const along = { agreed: 0.24, loading: 0.24, driving: 0.55 };
  const { clientWidth: w, clientHeight: h } = $("#stage");
  $("#lines").setAttribute("viewBox", `0 0 ${w} ${h}`);
  $("#lines").innerHTML = Object.values(trips).map((trip) => {
    const [a, b] = [at(trip.from), at(trip.to)];
    const [x, y] = between(a, b, along[trip.stage]);
    return `<path class="${trip.stage}" d="M${a}L${b}"/><g class="kits ${trip.stage}" transform="translate(${x} ${y})">
      <rect x="-45" y="-15" width="90" height="30" rx="15"/><g transform="translate(-37 -10) scale(.83)">${SMALL_TRUCK}</g><text x="16" y="5">${trip.kits}</text></g>`;
  }).join("") + messages.map(({ from, to, stopped, no }) => {
    const [a, b] = [at(from), at(to)];
    return `<path class="talk ${stopped || no ? "no" : ""}" d="M${a}L${stopped ? between(a, b, 0.5) : b}"/>`;
  }).join("");
}

// A message leaves the sender, moves slowly along the line, and lands beside the receiver,
// who lights up. A fake one is stopped halfway.
function fly({ from, to, label, no, stopped }, quick) {
  const [start, end] = [at(from), at(to)];
  const pill = document.createElement("span");
  pill.className = `message${no ? " no" : ""}${stopped ? " fake" : ""}`;
  pill.textContent = label;
  $("#moving").append(pill);
  const length = Math.hypot(end[0] - start[0], end[1] - start[1]) || 1;
  const [dx, dy] = [(end[0] - start[0]) / length, (end[1] - start[1]) / length];
  const room = 58 + (Math.abs(dx) * pill.offsetWidth) / 2 + Math.abs(dy) * 20 + (dy < 0 ? -dy * 42 : 0);
  const goal = between(start, end, stopped ? 0.5 : Math.max(0.35, 1 - room / length));
  const first = between(start, end, Math.min(0.3, 60 / length));
  const move = ([x, y]) => `translate(${x}px, ${y}px) translate(-50%, -50%)`;
  pill.style.transform = move(goal);
  nodeOf(to)?.classList.add("near");
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const time = calm ? 0 : TRAVEL / quick;
  if (!calm) {
    pill.animate(
      [{ transform: move(first), opacity: 0 }, { transform: move(first), opacity: 1, offset: 0.18 }, { transform: move(goal), opacity: 1 }],
      { duration: time, easing: "cubic-bezier(.45,0,.25,1)", fill: "backwards" },
    );
  }
  if (!stopped) {
    setTimeout(() => { if (pill.isConnected) nodeOf(to)?.classList.add("got"); }, time);
    return;
  }
  const wall = document.createElement("span");
  wall.className = "wall";
  wall.textContent = stopped;
  wall.style.transform = `translate(${goal[0]}px, ${goal[1] + 34}px) translate(-50%, 0)`;
  wall.style.animationDelay = `${time}ms`;
  $("#moving").append(wall);
}
