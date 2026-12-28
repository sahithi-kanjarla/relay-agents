// A short tour, for a first visit or when a person asks for it. It points at one part of the home page at a time.

const STEPS = [
  { on: "#nodes", title: "Everyone here is an AI agent", text: "In a flood, shelters, warehouses and truck companies must help each other. Each one is its own agent, with its own owner and its own goal." },
  { on: "#home", title: "Say what a shelter needs", text: "Type it in your own words, or pick an example. Then this side closes and the agents start." },
  { on: "#nodes", title: "Watch them work it out", text: "They plan, bargain and sign deals by themselves. You approve each deal, and you can pause or stop them." },
  { on: "nav", title: "Then look around", text: "Attacks lets a bad agent cheat. Agents explains each trust score. Past runs keeps what happened." },
];
const SEEN = "relay-tour-seen";
const $ = (selector) => document.querySelector(selector);

let at = 0;

function show() {
  document.querySelector(".pointed")?.classList.remove("pointed");
  const step = STEPS[at];
  $("#tour").hidden = !step;
  if (!step) return localStorage.setItem(SEEN, "yes");
  $(step.on).classList.add("pointed");
  $("#tour").innerHTML = `<small>${at + 1} of ${STEPS.length}</small><h3>${step.title}</h3><p>${step.text}</p>
    <div><button type="button" data-tour="skip">Skip</button><button type="button" class="big" data-tour="next">${at === STEPS.length - 1 ? "Done" : "Next"}</button></div>`;
}

$("#tour").addEventListener("click", ({ target }) => {
  if (!target.dataset.tour) return;
  at = target.dataset.tour === "next" ? at + 1 : STEPS.length;
  show();
});

export const seenTour = () => Boolean(localStorage.getItem(SEEN));

export function startTour() {
  at = 0;
  show();
}

// Starting the agents ends the tour.
export function endTour() {
  if ($("#tour").hidden) return;
  at = STEPS.length;
  show();
}
