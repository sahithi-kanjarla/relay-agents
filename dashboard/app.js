// The page: ask for kits, then watch the agents work by themselves.
// The agents wait until the page has shown each round, so nothing is missed.

import { attackBeats, beatsFrom } from "./beats.js";
import { blockHtml, chartHtml, drawChart, endHtml, loopsHtml, summaryHtml, trustHtml } from "./end.js";
import { ATTACKS, agentsHtml, attacksHtml, pastHtml } from "./pages.js";
import { questionHtml, thinkingHtml } from "./panel.js";
import { TRAVEL, placeAgents, showCaption, showStage } from "./stage.js";
import { endTour, seenTour, startTour } from "./tour.js";
import { ABOUT, capital, friendlyTimes, list, safe, say, short } from "./words.js";

const $ = (selector) => document.querySelector(selector);
const all = (selector) => [...document.querySelectorAll(selector)];
const LOOK_TIME = 900; // the agent lights up before it says anything
const readingTime = (text) => 1100 + text.length * 42; // milliseconds, longer for longer sentences
const REST = 900; // after a message lands
const ASK_AGAIN = 300; // milliseconds between questions to the engine

const EXAMPLES = [
  { mode: "small", title: "A warehouse comes up short", about: "5 agents. Most boxes turn out to be spoiled.", request: "Riverside needs 120 kits by 6 PM." },
  { mode: "breakdown", title: "A truck breaks down", about: "5 agents. The truck is lost after everyone signed.", request: "Riverside needs 120 kits by 6 PM, and a truck will break down." },
  { mode: "low-trust", title: "No warehouse has a good record", about: "6 agents. The shelter must take a risk.", request: "Riverside needs 200 kits by 6 PM, but no warehouse nearby has a good record." },
  { mode: "hard", title: "Two shelters at once", about: "7 agents. A bigger and longer job.", request: "Riverside needs 200 kits by 6 PM and Eastside needs 100 by 5 PM." },
];
const CHEAT = "QuickStock Depot";

let job = null; // what the engine last said
let beats = [];
let at = -1; // the beat on screen
let part = null; // the part of the loop that is lit
let moving = false; // the message of this beat is on its way
let panelShown = ""; // what the right side holds, so it changes only when it must
let drawer = false; // the inputs are open on top of a run, which waits
let online = false; // on the internet, where every visitor has their own agents
let folded = false; // the inputs are closed on the home page
let chosen = ""; // the agent whose description stays on the home page
let mode = "ready"; // ready, run, attack or end
let page = "run"; // run, attacks, agents or past
let view = "summary"; // what the end of a run shows
let town = null; // what the Agents page shows
let paused = false;
let pinned = ""; // the agent whose thoughts stay on the right
let quick = 1;
let saved = false; // showing steps from an earlier run, so nothing is asked
let understood = null;
let show = 0; // changes when a new show starts, so an old one stops

class Told extends Error {} // a problem the person already sees on the page

async function ask(path, body) {
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  const reply = await fetch(`/api/${path}`, options).catch(() => {
    toast(online ? "Relay can't be reached. Wait a minute, then reload this page." : "The Relay server is not running. Start it again, then reload this page.");
    throw new Told();
  });
  if (reply.ok) return reply.json();
  const { detail } = await reply.json().catch(() => ({}));
  if (["Not Found", "Method Not Allowed"].includes(detail)) $("#old").hidden = false; // it does not know this request
  toast(typeof detail === "string" ? detail : "Check the numbers and times, then try again.");
  throw new Told();
}

function toast(text) {
  $("#toast").textContent = text;
  $("#toast").classList.add("on");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => $("#toast").classList.remove("on"), 5000);
}

const wait = (ms) => new Promise((done) => { setTimeout(done, ms); });

// Looking at another page also holds the run, so nothing is missed.
const held = () => paused || job?.everyone_stopped || drawer || (mode === "run" && page !== "run");

// Stay on a beat for a while. Pausing or stopping holds it there.
async function stay(ms, mine) {
  // Measure the real time: browsers slow down waits in a window that is not in front.
  for (let left = ms, before = performance.now(); left > 0 && mine === show;) {
    await wait(50);
    const now = performance.now();
    if (!held()) left -= (now - before) * quick;
    before = now;
  }
}

// Playing

async function play() {
  const mine = ++show;
  const current = () => mine === show;
  while (current()) {
    if (at < beats.length - 1) {
      at += 1;
      const beat = beats[at];
      moving = false;
      if (beat.look) {
        part = "look";
        draw();
        await stay(LOOK_TIME, mine);
        if (!current()) return;
      }
      part = beat.part;
      draw(!beat.messages.length);
      await stay(readingTime(beat.say), mine);
      if (!current()) return;
      if (beat.messages.length) { // only after the words are read
        moving = true;
        draw(true);
        await stay(TRAVEL + REST, mine);
      }
    } else if (mode === "attack") {
      return showVerdict();
    } else if (saved || (job.phase === "finished" && !job.question)) {
      return showEnd();
    } else {
      await wait(ASK_AGAIN);
      if (!current()) return;
      if (!held() && !job.question) await ask("seen", { number: job.number, steps: job.steps.length });
      const state = await ask("state");
      if (!current()) return;
      if (state.job.phase === "ready") { // the server started again, so this run is gone
        await showReady();
        return toast("This run ended because the page was left for too long. Please start it again.");
      }
      job = state.job;
      beats = beatsFrom(job);
      if (at === beats.length - 1) draw();
    }
  }
}

function start(name) {
  mode = name;
  page = name === "attack" ? "attacks" : "run";
  at = -1;
  part = null;
  moving = false;
  panelShown = "";
  paused = false;
  drawer = false;
  pinned = "";
  layout();
  placeAgents(job.agents);
  if (name === "ready") draw();
  else endTour();
}

// Show only what the current page needs.
function layout() {
  const playing = (mode === "run" && page === "run") || (mode === "attack" && page === "attacks");
  const ready = mode === "ready" && page === "run";
  const running = mode === "run" && page === "run";
  drawer &&= running;
  $("#home").hidden = !(ready && !folded) && !drawer;
  $("#inputs").hidden = !running && !(ready && folded);
  $("main").hidden = !playing && !ready;
  $("#thinking").hidden = !playing;
  $("#page").hidden = playing || ready;
  document.body.className = ready ? (folded ? "home folded" : "home") : drawer ? "drawer" : "";
  $("#controls").hidden = page !== "run" || !["run", "end"].includes(mode);
  for (const id of ["changed", "pause", "speed", "stop"]) $(`#${id}`).hidden = mode !== "run" || (saved && ["changed", "stop"].includes(id));
  $("#tell").hidden = true;
  for (const button of all("nav button")) button.classList.toggle("on", button.dataset.page === page);
}

async function open(name) {
  page = name;
  if (name === "attacks" && mode === "attack") return showAttacks();
  layout();
  if (name === "attacks") showAttacks();
  else if (name === "past") $("#page").innerHTML = pastHtml(await ask("history"));
  else if (name === "agents") {
    town = await ask("agents");
    $("#page").innerHTML = agentsHtml(town, town.agents[2].name);
  } else if (mode === "end") showEnd();
  else if (mode === "attack" || mode === "ready") await showReady();
  else if (mode === "run") draw();
  $("#page").scrollTop = 0;
}

// Drawing

function draw(fresh = false) {
  if ($("main").hidden) return;
  if (mode === "ready") {
    showStage(null, job, {});
    $("#title").textContent = "Every shelter, warehouse and truck company here is an AI agent";
    $("#clock").textContent = "";
    describe(chosen);
    return;
  }
  const beat = beats[at];
  const live = mode === "run" && !saved && at === beats.length - 1 && !job.question;
  const thinking = live ? job.thinking : [];
  const active = thinking.length ? thinking : beat?.agent ? [beat.agent] : [];
  const working = thinking.length ? "plan" : part;
  showStage(beat, job, { active, part: working, pinned, quick, fresh, moving });
  $("#stage").classList.toggle("waiting", thinking.length > 0);
  const notice = job.error || job.everyone_stopped || (job.question && at === beats.length - 1);
  const quiet = !notice && !thinking.length && (moving || (part === "look" && beat?.look));
  showCaption(quiet ? "" : friendlyTimes(sentence(beat, thinking)), {
    beside: notice ? "" : active[0], part: notice ? "" : working, bad: Boolean(beat?.bad) && !thinking.length,
  });
  $("#title").textContent = mode === "attack" ? `Attack: ${job.title}` : friendlyTimes(list(job.shelters.map((one) => `${short(one.name)} needs ${one.kits_wanted} kits by ${one.deadline}`)));
  $("#clock").textContent = mode === "run" && beat ? friendlyTimes(beat.time) : "";
  $("#pause").textContent = paused ? "Continue" : "Pause";
  $("#stop").textContent = job.everyone_stopped ? "Let them continue" : "Stop everyone";
  if (mode === "run") drawThinking(thinking);
}

// On the home page, what an agent does, in a few words beside it.
function describe(name) {
  const agent = job.agents.find((one) => one.name === name);
  showCaption(agent ? ABOUT[agent.kind] : "", { beside: name, title: name });
}

function sentence(beat, thinking) {
  if (job.error) return `The run stopped. ${job.error}`;
  if (job.everyone_stopped) return "You stopped everyone. Nothing moves until you let them continue.";
  if (job.question && at === beats.length - 1) return job.question.kind === "deal" ? "The agents agree. They need your yes before kits move." : "The two sides disagree. You decide.";
  if (thinking.length) return `${thinking.map(short).join(" and ")} ${thinking.length > 1 ? "are" : "is"} thinking, with live AI`;
  if (!beat) return "The agents are starting";
  return beat.say;
}

// The right side: one agent's thoughts, or a question for the person

function drawThinking(thinking) {
  const panel = $("#thinking");
  if (!saved && job.question && at === beats.length - 1) {
    const key = JSON.stringify(job.question);
    if (panel.dataset.key !== key) panel.innerHTML = questionHtml(job.question, job, beats[at].trust);
    panel.dataset.key = key;
    panel.className = "asking";
    panelShown = "";
    return;
  }
  panel.className = "";
  delete panel.dataset.key;
  // When nobody is working, such as after a report, the last agent stays.
  const name = pinned || thinking[0] || beats.slice(0, at + 1).findLast((beat) => beat.agent)?.agent;
  const agent = job.agents.find((one) => one.name === name);
  // Show the agent's whole turn at once, so the panel stays still until another agent works.
  let end = at;
  while (beats[at]?.agent === name && beats[end + 1]?.agent === name && !beats[end + 1].look) end += 1;
  const html = agent ? thinkingHtml(agent, beats.slice(0, end + 1), job, { canStop: !saved, pinned }) : "";
  if (html === panelShown) return;
  const reading = panel.querySelector("details")?.open;
  panel.innerHTML = panelShown = html;
  if (reading && panel.querySelector("details")) panel.querySelector("details").open = true;
}

// The end

function showEnd() {
  if (mode !== "end") view = "summary";
  mode = "end";
  if (page !== "run") return;
  layout();
  $("#page").innerHTML = endHtml(view);
  if (view === "summary") $("#view").innerHTML = summaryHtml(job, beats);
  else if (view === "chart") { $("#view").innerHTML = chartHtml(); drawChart(job, beats); }
  else showLoop(job.agents[0].name);
}

function showLoop(name, round) {
  $("#view").innerHTML = loopsHtml(job, beats, name, round);
}

function showBlock(block) {
  for (const one of all(".block.on")) one.classList.remove("on");
  block.classList.add("on");
  $("#detail").innerHTML = blockHtml(beats[block.dataset.beat], block.dataset.part);
}

// Attacks, played with the same agents

function showAttacks() {
  if (mode === "attack") { mode = "ready"; show += 1; }
  layout();
  $("#page").innerHTML = attacksHtml(mode === "run" && !saved);
}

async function runAttack(name) {
  show += 1;
  saved = false;
  await ask("reset", {});
  const report = await ask(`attack/${name}`, {});
  const everyone = (await ask("agents")).agents;
  const team = everyone.filter((agent) => agent.kind === "warehouse" || agent.name === "Riverside Shelter");
  const cheat = { name: CHEAT, kind: "warehouse", trust: report.score_before, trust_before: report.score_before };
  job = { agents: [...team.map((one) => ({ ...one, trust_before: one.trust, stopped: false, blocked: false })), cheat],
    shelters: [{ name: "Riverside Shelter", kits_wanted: 200 }], steps: report.steps, question: null, report, title: ATTACKS[name][0] };
  beats = attackBeats(report, CHEAT, "Riverside Shelter");
  start("attack");
  $("#thinking").innerHTML = `<div id="case"><h2>${ATTACKS[name][0]}</h2><p>${ATTACKS[name][1]}</p>
    <h3>What it tries</h3><ul>${report.tried.map((line) => `<li>${say(capital(line))}</li>`).join("")}</ul></div>`;
  play();
}

function showVerdict() {
  const { report } = job;
  showCaption("");
  $("#title").textContent = report.got_through === "no" ? "The attack failed" : "The attack was caught";
  $("#thinking").innerHTML = `<div class="verdict"><h2>${report.got_through === "no" ? "Stopped" : "Caught"}</h2><h3>Trust of ${safe(CHEAT)}</h3><p class="score"><b>${report.score_before}</b> before, <b class="down">${report.score_after}</b> now${report.blocked ? ", and blocked" : ""}</p>
    <h3>Did it get through?</h3><p>${say(capital(report.got_through))}</p>
    <h3>What this does not stop</h3><p class="why">${say(capital(report.still_possible))}</p><button data-page="attacks">Try another attack</button></div>`;
}

// Starting

function showUnderstood() {
  const rows = understood.needs.map((need) => `<div class="need" data-shelter="${need.shelter}"><b>${safe(short(need.shelter))}</b>
    <input type="number" min="1" max="1000" value="${need.kits}" aria-label="Kits for ${need.shelter}"> kits by
    <input type="time" value="${need.by}" aria-label="Deadline for ${need.shelter}"></div>`).join("");
  $("#understood").innerHTML = rows ? `<p>I understood:</p>${rows}${understood.mode === "low-trust" ? "<p>No warehouse has a good record.</p>" : ""}`
    : "<p>Name Riverside or Eastside, and how many kits.</p>";
}

async function read(live = false) {
  const text = $("#text").value.trim();
  if (text.length < 3) return;
  const answer = await ask("understand", { text, live });
  if (text !== $("#text").value.trim()) return; // it changed while we asked
  understood = answer;
  showUnderstood();
}

async function begin() {
  if (!understood?.needs.length) await read($("#live").checked);
  if (!understood?.needs.length) return;
  const needs = [...document.querySelectorAll(".need")].map((row) => {
    const [kits, by] = row.querySelectorAll("input");
    return { shelter: row.dataset.shelter, kits: Number(kits.value), by: by.value };
  });
  const request = $("#text").value.trim();
  await send({ mode: understood.mode, needs, request });
}

async function send(order) {
  if (mode !== "ready") { // a new request ends the run on screen
    show += 1;
    await ask("reset", {});
  }
  await ask("start", { ...order, live: $("#live").checked, follow: true });
  await watch((await ask("state")).job, false);
}

async function watch(next, old) {
  job = next;
  saved = old;
  beats = beatsFrom(job);
  start("run");
  play();
}

async function showReady() {
  show += 1;
  saved = false;
  folded = false;
  chosen = "";
  let state = await ask("state");
  if (state.job.phase !== "ready") {
    await ask("reset", {});
    state = await ask("state");
  }
  job = state.job;
  beats = [];
  start("ready");
}

// What people press

function openInputs(yes) {
  if (mode === "ready") folded = !yes;
  else drawer = yes;
  layout();
  if (mode === "ready") draw(); // the agents have more or less room now
}

const presses = {
  logo: async () => {
    if (mode !== "run" || saved) return showReady();
    page = "run"; // a run is going on, so it waits under the inputs
    openInputs(true);
    draw();
  },
  showtour: () => { openInputs(true); startTour(); },
  inputs: () => openInputs(true),
  close: () => openInputs(false),
  again: showReady,
  pause: () => { paused = !paused; draw(); },
  speed: () => { quick = quick === 1 ? 2.5 : 1; $("#speed").textContent = quick === 1 ? "Go faster" : "Go slower"; },
  stop: async () => {
    await ask(job.everyone_stopped ? "resume" : "stop", {});
    job = { ...job, everyone_stopped: !job.everyone_stopped };
    draw();
  },
  replay: () => watch(job, true),
  changed: () => {
    $("#tell").hidden = !$("#tell").hidden;
    if (!$("#tell").hidden) $("#news").focus();
  },
};

// Buttons that carry their own data, such as data-page="agents".
const choices = {
  page: open,
  example: (number) => send({ mode: EXAMPLES[number].mode, request: EXAMPLES[number].request }),
  view: (name) => { view = name; showEnd(); },
  loop: (name) => showLoop(name),
  round: (number) => showLoop($(".chips").dataset.of, Number(number)),
  person: (name) => { $("#page").innerHTML = agentsHtml(town, name); },
  trust: (name) => { $("#detail").innerHTML = trustHtml(job, name); },
  attack: runAttack,
  run: async (id) => { show += 1; await watch(await ask(`history/${id}`), true); at = beats.length - 1; show += 1; showEnd(); },
  agent: (name) => {
    if (mode === "ready") { chosen = chosen === name ? "" : name; describe(chosen); }
    if (mode === "run") { pinned = pinned === name ? "" : name; draw(); }
  },
  follow: () => { pinned = ""; draw(); },
  halt: async (name) => {
    const agent = job.agents.find((one) => one.name === name);
    await ask(agent.stopped ? "resume" : "stop", { agent: name });
    agent.stopped = !agent.stopped;
    draw();
  },
  blame: async (name) => { await ask("dispute", { responsible: name }); job.question = null; },
};

document.addEventListener("click", async (event) => {
  const target = event.target.closest("button, .block");
  if (!target || target.closest("#deal button[value]")) return;
  await telling(async () => {
    if (presses[target.id]) return presses[target.id]();
    if (target.dataset.beat) return showBlock(target);
    for (const [name, value] of Object.entries(target.dataset)) if (choices[name]) return choices[name](value);
  });
});

// Pointing at an agent on the home page, or reaching it with the Tab key, describes it.
for (const [name, on] of [["mouseover", true], ["focusin", true], ["mouseout", false], ["focusout", false]]) {
  $("#nodes").addEventListener(name, ({ target }) => {
    const agent = target.closest(".node")?.dataset.agent;
    if (mode === "ready" && agent) describe(on ? agent : chosen);
  });
}

document.addEventListener("submit", async (event) => {
  event.preventDefault();
  await telling(async () => {
    if (event.target.id === "request") await begin();
    else if (event.target.id === "deal") {
      await ask("deal", { approved: event.submitter?.value !== "no", reason: $("#why").value });
      job.question = null;
      draw();
    } else {
      const text = $("#news").value.trim() || $("#news").placeholder;
      await ask("report", { text });
      $("#news").value = "";
      $("#tell").hidden = true;
      toast("Sent. The agents will read it next.");
    }
  });
});

async function telling(work) {
  try {
    await work();
  } catch (problem) {
    if (!(problem instanceof Told)) throw problem;
  }
}

let typing = 0;
$("#text").addEventListener("input", () => {
  understood = null;
  clearTimeout(typing);
  typing = setTimeout(() => telling(() => read()), 400);
});

addEventListener("resize", () => {
  if (!$("#page").hidden) { if (view === "chart" && mode === "end") drawChart(job, beats); } else if (job && !$("main").hidden) showStage(beats[at], job, { active: beats[at]?.agent ? [beats[at].agent] : [], part, pinned });
});

// An older server can't run this page. It has no "version", or its files have changed.
async function checkVersion() {
  const reply = await fetch("/api/version").catch(() => null);
  if (reply && !(reply.ok && (await reply.json()).current)) $("#old").hidden = false;
}

telling(async () => {
  await checkVersion();
  $("#examples").innerHTML += EXAMPLES.map(({ title, about }, i) => `<button data-example="${i}"><b>${title}</b><span>${about}</span></button>`).join("");
  $("#text").value = EXAMPLES[0].request;
  const state = await ask("state");
  online = state.online;
  $("#live").disabled = !state.has_key;
  $(".live").hidden = online;
  $("#online").hidden = !online;
  await read();
  // A reload in the middle of a run goes back to where the agents are.
  if (state.job.request && !["ready", "finished"].includes(state.job.phase)) {
    await watch(state.job, false);
    at = beats.length - 2;
  } else {
    await showReady();
    if (!seenTour()) startTour();
  }
});
