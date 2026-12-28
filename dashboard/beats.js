// Turns the engine's saved steps into beats: one agent doing one thing.
// Nothing here is made up. Every beat comes from steps the agents really took.

import { count, friendlyTimes, list, short, written } from "./words.js";

export const PARTS = ["look", "plan", "act", "check"];

const LABELS = {
  ask_for_offer: (d) => `${d.kits} kits?`,
  offer_kits: (d) => `${d.kits} kits at ${d.ready}`,
  offer_transport: (d) => `I can drive ${d.kits}`,
  bargain: (d) => (d.unload_minutes ? `Wait ${d.unload_minutes} minutes?` : `${d.kits} kits?`),
  ask_warehouse: (d) => `Can you give ${d.kits}?`,
  can_cover: (d) => `I can give ${d.kits}`,
  say_no: () => "No",
  back_out: () => "I must leave",
  change_route: () => "New road",
};

const SENTENCES = {
  ask_for_offer: (who, to, d, truck) => (truck
    ? `${who} asks ${to} to carry ${d.kits} kits`
    : `${who} asks ${to} for ${d.kits} kits by ${d.deadline}`),
  offer_kits: (who, to, d) => `${who} offers ${to} ${d.kits} kits, ready at ${d.ready}`,
  offer_transport: (who, to, d) => `${who} can bring ${to} ${d.kits} kits by ${d.arrival}`,
  bargain: (who, to, d) => (d.unload_minutes
    ? `${who} bargains: can ${to} wait ${d.unload_minutes} minutes to unload?`
    : `${who} bargains with ${to} for ${d.kits} kits`),
  ask_warehouse: (who, to, d) => `${who} asks ${to} to give ${short(d.for_shelter)} ${d.kits} kits`,
  can_cover: (who, to, d) => `${who} tells ${to} it can give ${short(d.for_shelter)} ${d.kits} kits`,
  say_no: (who, to) => `${who} says no to ${to}`,
  back_out: (who, to) => `${who} has to leave its deal with ${to}`,
  change_route: (who, to) => `${who} changes the road to ${to}`,
};
// What an agent chose, before it is known if it works.
const CHOICES = {
  propose_deal: "puts a deal together", find_kits: "looks for kits", find_transport: "looks for a truck",
  make_offer: "prepares an offer", lower_offer: "lowers an earlier offer", ask_warehouse: "wants help from the other warehouse",
  can_cover: "says what it can cover", say_no: "decides to say no", bargain: "wants better terms",
  ask_person: "wants to ask a person", wait: "waits for answers", back_out: "wants to leave the deal",
};
const WITHOUT_DECISION = ["back_out", "change_route"];

export function beatsFrom({ steps, agents }) {
  const kinds = Object.fromEntries(agents.map((agent) => [agent.name, agent.kind]));
  const beats = [];
  const rounds = {};
  const state = { // what is true at each beat
    trust: Object.fromEntries(agents.map((agent) => [agent.name, agent.trust_before])),
    kits: {}, trips: {},
  };
  const deals = {}; // shelter: the last deal it proposed
  let signatures = [];
  let changes = {}; // trust points since the last beat

  const add = (index, agent, part, say, more = {}) => {
    const step = steps[index];
    const beat = {
      index, agent, part, say, messages: [], time: step.time, step, round: rounds[agent] ?? 0,
      ...more, changes, trust: { ...state.trust }, kits: { ...state.kits }, trips: { ...state.trips },
    };
    changes = {};
    beats.push(beat);
    return beat;
  };
  const lastAct = (who, time) => beats.findLast((beat) => beat.agent === who && beat.part === "act" && beat.decision && beat.time === time);

  steps.forEach((step, i) => {
    const { who, to, kind, what, text, why, data, time, source } = step;
    const name = short(who);

    if (kind === "message" && !to) {
      const [, kits, by] = text.match(/needs (\d+) water kits by (\S+)/) ?? [];
      if (kits) add(i, who, "look", `${name} needs ${kits} kits by ${by}`);
    } else if (kind === "plan") {
      const chosen = written(data.options[data.chosen - 1].plan);
      rounds[who] = (rounds[who] ?? 0) + 1;
      add(i, who, "plan", chosen ? `${name} is planning: ${chosen}` : `${name} compares its plans`, { look: true, changed: what === "new plan", plan: data, source });
    } else if (kind === "decision") {
      const planned = beats.findLast((beat) => beat.agent === who);
      const first = planned?.part !== "plan";
      if (first) rounds[who] = (rounds[who] ?? 0) + 1;
      add(i, who, "act", `${name} ${CHOICES[what] ?? `chooses to ${what.replaceAll("_", " ")}`}`, { look: first, decision: step, source });
    } else if (kind === "message" && what === "propose_deal") {
      deals[who] = data;
      signatures = [];
    } else if (kind === "message" && what === "sign_deal") {
      signatures.push({ from: who, to, label: "Signed" });
    } else if (kind === "message" && LABELS[what]) {
      const beat = lastAct(who, time)
        ?? (WITHOUT_DECISION.includes(what) ? add(i, who, "act", "") : null);
      if (!beat) return;
      beat.messages.push({ from: who, to, label: friendlyTimes(LABELS[what](data)), no: ["say_no", "back_out"].includes(what) });
      const names = beat.messages.map((message) => message.to);
      const trucks = kinds[to] === "truck";
      const them = names.length > 2 && trucks ? `${count(names.length)} trucks` : list([...new Set(names)]);
      beat.say = SENTENCES[what](name, them, data, trucks);
    } else if (kind === "result" && text.startsWith("BLOCKED")) {
      const reason = text.replace(/^BLOCKED, try something else: /, "");
      add(i, who, "check", `${name} checks, and that will not work: ${reason}`, { bad: true });
    } else if (kind === "result" && text === "deal signed by all partners" && deals[who]) {
      const { task, suppliers: [supplier], transport, arrival } = deals[who];
      state.trips[task] = { task, from: supplier.name, to: who, truck: transport, kits: supplier.kits, stage: "agreed" };
      add(i, who, "check", `Agreed: ${short(supplier.name)} gives ${name} ${supplier.kits} kits, and ${transport} brings them by ${arrival}`, { messages: signatures });
      signatures = [];
    } else if (kind === "result" && what === "arrived") {
      const trip = Object.values(state.trips).find((one) => one.to === who && one.stage === "driving" && one.arrives === time);
      if (trip) delete state.trips[trip.task];
      state.kits[who] = data.total;
      add(i, who, "check", `${data.kits} kits reached ${name}. It now has ${data.total}`);
    } else if (kind === "result" && text.startsWith("stopped and needs a person")) {
      add(i, who, "check", `${name} asks a person for help: ${text.split(": ").slice(1).join(": ")}`, { bad: true });
    } else if (kind === "approval" && !text.includes("approved")) {
      add(i, who, "check", `You said no, so ${name} must find another way`, { bad: true });
    } else if (kind === "delivery") {
      const loading = what === "loading";
      const trip = Object.values(state.trips).find((one) => (loading
        ? one.from === who && one.truck === data.truck && one.stage === "agreed"
        : one.truck === who && one.to === to && one.stage === "loading"));
      if (trip) state.trips[trip.task] = { ...trip, stage: what, kits: data.kits, arrives: data.arrives };
      add(i, who, "act", loading
        ? `${name} starts loading ${data.kits} kits onto ${data.truck}`
        : `${who} drives ${data.kits} kits to ${short(to)}, there at ${data.arrives}`);
    } else if (kind === "check") {
      if (data.ok && !/loaded/.test(data.expected)) return; // the arrival shows this one
      add(i, who, "check", data.ok
        ? `${name} checks the load: ${data.expected} by ${short(data.about)}, as promised`
        : `${name} checks: ${problemWords(data)}`, { bad: !data.ok });
      if (!data.ok) dropTrips(who, data.about);
    } else if (kind === "report") {
      if (what === "report") add(i, null, null, `News reaches the agents: ${text}`);
      else if (what === "unclear" || text.includes("not used")) add(i, null, null, `Not used: ${why}`, { bad: true, source });
    } else if (kind === "surprise") {
      add(i, null, null, text.charAt(0).toUpperCase() + text.slice(1), { bad: true });
    } else if (kind === "proof" && text.includes("said so")) {
      // An honest shortfall. The shelter's own check shows it next.
    } else if (kind === "proof" || kind === "dispute") {
      add(i, who, "check", kind === "proof" ? `Caught: ${text}` : text, { bad: true });
    } else if (kind === "trust") {
      state.trust[who] = data.score;
      changes[who] = (changes[who] ?? 0) + data.points;
    }
  });
  return beats;

  function dropTrips(who, about) { // a partner left before the truck did
    for (const [task, trip] of Object.entries(state.trips)) {
      const both = [trip.from, trip.to, trip.truck];
      if (trip.stage === "agreed" && both.includes(who) && both.includes(about)) delete state.trips[task];
    }
  }
}

// A broken promise in one short sentence. The summary at the end uses it too.
export function problemWords({ expected, happened, about }) {
  const [, promised] = expected.match(/(\d+) (?:good )?kits/) ?? [];
  const [, loaded] = happened.match(/load(?:ed)? (?:only )?(\d+)/) ?? [];
  if (about === "our own stock") return `it promised ${promised} kits, but most boxes are spoiled, so it could load only ${loaded}`;
  if (promised && loaded) return `${short(about)} promised ${promised} kits, but loaded only ${loaded}`;
  return `${short(about)} ${happened.replace("it left: our", "left the deal, because its").replace("it cancelled: ", "cancelled, because ").replace(/^it /, "")}`;
}

// The bad agent's own steps, taken from the attack's full run.
export function attackBeats({ steps, score_before: before }, cheat, shelter) {
  const beats = [];
  const lies = steps.some((step) => step.kind === "proof" && step.text.startsWith(cheat));
  const signed = steps.find((step) => step.who === cheat && step.what === "sign_loading_slip")?.data.kits;
  let trust = before;
  let early = 0; // Relay takes trust away while it refuses a message, just before the try is saved

  steps.forEach((step, index) => {
    const { who, to, kind, what, why, text, data, time } = step;
    const add = (more) => beats.push({
      index, time, step, agent: cheat, part: "act", messages: [], changes: {}, trips: {}, kits: {},
      trust: { [cheat]: trust }, ...more,
    });
    if (kind === "attack") {
      add({
        say: who === cheat ? `${cheat} says: “${text}”` : `Fake review: ${text}`, bad: true, attack: true,
        messages: [{ from: cheat, to: shelter, label: text, stopped: what === "stopped" ? `Relay stopped it: ${why}` : "" }],
        changes: { [cheat]: early },
      });
      early = 0;
    } else if (lies && kind === "message" && who === cheat && what === "offer_kits") {
      add({ say: `${cheat} promises ${data.kits} kits`, messages: [{ from: who, to, label: `I have ${data.kits} kits` }] });
    } else if (lies && kind === "message" && who === cheat && what === "report_loaded") {
      add({
        say: `${cheat} claims it loaded ${data.kits} kits`, bad: true, attack: true,
        messages: [{ from: who, to, label: `I loaded ${data.kits}`, stopped: `Its own signed slip says ${signed}` }],
      });
    } else if (kind === "proof") {
      add({ agent: shelter, part: "check", bad: true, say: `Caught: ${text}`, changes: { [cheat]: early } });
      early = 0;
    } else if (kind === "trust" && who === cheat) {
      trust = data.score;
      early += data.points;
    } else if (kind === "discovery" && text.startsWith(`ruled out ${cheat}`)) {
      add({ agent: who, part: "look", say: `${short(who)} needs more kits, and leaves out ${cheat}: its trust is too low` });
    }
  });
  return beats;
}

// The blocks of the end chart: every part of every round, in the order it happened.
export function blocksFrom(beats) {
  const blocks = [];
  let column = 0;
  const put = (beat, part, width) => {
    blocks.push({ beat, part, agent: beat.agent, column, width, time: beat.time });
    column += width;
  };
  for (const beat of beats) {
    if (!beat.agent) continue;
    if (beat.look) put(beat, "look", 0.7);
    put(beat, beat.bad ? "failed" : beat.changed ? "changed" : beat.part, 1);
  }
  return { blocks, columns: column };
}
