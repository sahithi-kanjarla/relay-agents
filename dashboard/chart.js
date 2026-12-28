// The end of a run: a drawn timeline of every agent's loop, and trust bars.

import { blocksFrom } from "./beats.js";
import { friendlyTimes, safe, say } from "./words.js";

const LEFT = 170;
const ROW = 36;
const TOP = 26;
const NAMES = { look: "Look", plan: "Plan", act: "Act", check: "Check", changed: "New plan", failed: "Check failed" };

export function timeline(beats, agents, width) {
  const { blocks, columns } = blocksFrom(beats);
  const unit = (width - LEFT - 14) / Math.max(columns, 1);
  const x = (column) => LEFT + column * unit;
  const y = (name) => TOP + agents.findIndex((agent) => agent.name === name) * ROW;
  const height = TOP + agents.length * ROW + 4;

  const rows = agents.map(({ name }) => `<line x1="${LEFT}" x2="${width}" y1="${y(name) + ROW / 2}" y2="${y(name) + ROW / 2}"/>
    <text x="0" y="${y(name) + ROW / 2 + 5}">${safe(name)}</text>`).join("");

  // A clock label where the time changes, if there is room for it.
  let clock = "";
  let last = -99;
  let time = "";
  for (const block of blocks) {
    if (block.time !== time && x(block.column) - last > 62 && x(block.column) < width - 50) {
      last = x(block.column);
      clock += `<text class="clock" x="${last}" y="13">${friendlyTimes(block.time)}</text>`;
    }
    time = block.time;
  }

  const sent = blocks.flatMap(({ beat, part, column, width: w }) => (part === "look" && beat.look ? [] : beat.messages.map(({ from, to }) => {
    const middle = x(column + w / 2);
    return `<path class="sent" d="M${middle} ${y(from) + ROW / 2}V${y(to) + ROW / 2}"/><circle class="sent" cx="${middle}" cy="${y(to) + ROW / 2}" r="2.2"/>`;
  }))).join("");

  const drawn = blocks.map(({ beat, part, agent, column, width: w }) => `<rect class="block ${part}" data-beat="${beats.indexOf(beat)}" data-part="${part}"
    x="${x(column) + 0.4}" y="${y(agent) + 7}" width="${Math.max(2, w * unit - 0.8)}" height="${ROW - 14}" rx="2" tabindex="-1"><title>${NAMES[part]}, ${friendlyTimes(beat.time)}: ${say(beat.say)}</title></rect>`).join("");

  return `<svg id="timeline" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="What each agent did, in order">${rows}${clock}${sent}${drawn}</svg>`;
}

export const partName = (part) => NAMES[part];

export function trustBars(agents) {
  return agents.map(({ name, trust, trust_before: before }) => {
    const change = trust - before;
    return `<button data-trust="${safe(name)}"><b>${safe(name)}</b><i class="scale"><s style="width:${before}%"></s>
      <u class="${change < 0 ? "down" : "up"}" style="left:${Math.min(before, trust)}%;width:${Math.abs(change)}%"></u></i>
      <span>${before === trust ? `${trust}` : `${before} to ${trust}`}</span></button>`;
  }).join("");
}
