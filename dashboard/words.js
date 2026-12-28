// Small helpers for text: short names, friendly times, and safe HTML.

const SAFE = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

// Agents write free text, so it is always made safe before it goes on the page.
export const safe = (text) => String(text ?? "").replace(/[&<>"']/g, (c) => SAFE[c]);

// 17:05 becomes 5:05 PM, and 17:00 becomes 5 PM.
export function friendlyTimes(text) {
  return String(text ?? "").replace(/\b([01]?\d|2[0-3]):([0-5]\d)\b(?!\s*[ap]m)/gi, (_, h, m) => {
    const hour = Number(h);
    return `${hour % 12 || 12}${m === "00" ? "" : `:${m}`} ${hour < 12 ? "AM" : "PM"}`;
  });
}

export const say = (text) => safe(friendlyTimes(text));

export const short = (name) => String(name ?? "").replace(/ (Shelter|Warehouse|Store)$/, "");

export function list(names) {
  const all = names.map(short);
  return all.length < 2 ? all.join("") : `${all.slice(0, -1).join(", ")} and ${all.at(-1)}`;
}

export const count = (n) => ["no", "one", "two", "three", "four", "five", "six"][n] ?? String(n);

export const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);

export function sourceTag(source) {
  if (!source) return "";
  const kind = source.startsWith("live") ? "live" : source.startsWith("saved") ? "saved" : "rule";
  const words = { live: "Live AI", saved: "Saved AI answer", rule: "Backup rule, no AI" }[kind];
  return `<span class="source ${kind}" title="${safe(source)}">${words}</span>`;
}

// Stiff words the AI likes, in everyday English. Only what the page shows changes.
const PLAIN = {
  transport: "a truck", "no transport": "no truck", utilize: "use", utilise: "use", maximize: "get the most", minimize: "keep down",
  procure: "get", redundancy: "safety", sufficient: "enough", "prior to": "before", hoard: "keep", ensure: "make sure",
};
// Once in a while the AI writes a plan as code or leaves it empty. The page says so.
export const written = (text) => (String(text ?? "").trim().length < 6 || text.includes("{") ? "" : text.replace(/^\d\. /, ""));
export const ROLES = { shelter: "Shelter", warehouse: "Warehouse", truck: "Truck company" };
// What each kind of agent does, for someone who has not seen a run yet.
export const ABOUT = {
  shelter: "Needs water kits before a deadline. It finds a warehouse and a truck, compares their offers and makes a new plan if one fails.",
  warehouse: "Has water kits. It decides how many to offer and when they are ready, but keeps some for its own area.",
  truck: "Brings the kits. It picks a road, checks that it can arrive in time, and says no if it can't.",
};
export const plain = (text) => String(text ?? "").replace(/\b(no transport|prior to|transport|utili[sz]e|maximize|minimize|procure|redundancy|sufficient|hoard|ensure)\b/gi, (word) => PLAIN[word.toLowerCase()]);
