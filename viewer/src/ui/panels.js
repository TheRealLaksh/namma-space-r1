// Route panel, place card and toast: the small pieces of interface around a search.
import { $, esc, icon, setText } from "./dom.js";
import { currentStep, describeStep, formatDistance, formatTime } from "./format.js";
import { iconFor } from "./search-ui.js";

/**
 * @param {object} o
 * @param {number} o.speed walking pace used for the time estimate
 * @param {() => void} o.onGuide start walking the route
 * @param {() => void} o.onStop stop being guided
 * @param {() => void} o.onJump glide to the end
 * @param {() => void} o.onCancel drop the route
 */
export function createRoutePanel({ speed, onGuide, onStop, onJump, onCancel }) {
  const el = $("route"), list = $("route-steps"), guide = $("route-guide"), bar = $("route-bar");
  let steps = [], total = 0, now = -1, guiding = false;
  guide.addEventListener("click", () => (guiding ? onStop() : onGuide()));
  $("route-jump").addEventListener("click", () => onJump());
  $("route-close").addEventListener("click", () => onCancel());

  function remaining(metres) {
    setText($("route-dist"), formatDistance(metres));
    setText($("route-time"), `about ${formatTime(metres / speed)} on foot`);
    bar.style.transform = `scaleX(${total ? Math.min(1, Math.max(0, 1 - metres / total)) : 0})`;
  }
  // the big instruction at the top while being guided: the next turn and how far away it is
  const banner = $("next-turn");
  function nextTurn(travelled) {
    if (!guiding || !steps.length) { banner.hidden = true; return; }
    let walked = 0, i = 0;
    for (; i < steps.length; i++) {
      if (steps[i].type === "walk") { walked += steps[i].metres; if (travelled < walked - 0.05) break; }
    }
    const ahead = steps.slice(i + 1).find((s) => s.type !== "walk") || steps[steps.length - 1];
    const s = describeStep(ahead, $("route-name").textContent);
    const metres = Math.max(0, walked - travelled);
    $("next-icon").innerHTML = icon(s.icon);
    setText($("next-what"), s.text);
    setText($("next-when"), i < steps.length && metres >= 0.5 ? `in ${formatDistance(metres)}` : "now");
    banner.hidden = false;
  }
  function mark(index) {
    if (index === now) return;
    now = index;
    [...list.children].forEach((li, i) => {
      li.classList.toggle("done", i < index);
      if (i === index) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
    });
    list.children[index]?.scrollIntoView({ block: "nearest" });
  }
  let travelledBase = 0; // metres already behind you when the steps were last written
  function write(route, destination) {
    steps = route.steps;
    now = -1;
    list.innerHTML = steps.map((step) => { const s = describeStep(step, destination); return `<li>${icon(s.icon)}<span>${esc(s.text)}</span></li>`; }).join("");
    mark(0);
  }

  return {
    /** A new route. */
    show(route, roomName) {
      el.hidden = false;
      total = route.length;
      travelledBase = 0;
      setText($("route-name"), route.target.name);
      setText($("route-room"), roomName || "Route");
      write(route, route.target.name);
      remaining(route.length);
    },
    /** The same destination, planned again from where the visitor now stands. */
    update(route) {
      total = Math.max(total, route.length);
      travelledBase = total - route.length;
      write(route, route.target.name);
      remaining(route.length);
    },
    /** How far the guide has come along the route it is following. */
    progress(travelled) {
      const length = total - travelledBase;
      remaining(Math.max(0, length - travelled));
      mark(currentStep(steps, travelled));
      nextTurn(travelled);
    },
    setGuiding(mode) {
      guiding = Boolean(mode);
      guide.innerHTML = guiding ? `${icon("stop")}<span>Stop</span>` : `${icon("walk")}<span>Guide me</span>`;
      el.classList.toggle("guiding", guiding);
      if (!guiding) banner.hidden = true;
    },
    hide() { el.hidden = true; banner.hidden = true; },
  };
}

/**
 * The card about one place: what you named by looking or arrived at.
 * @param {object} o
 * @param {(poi:object) => void} o.onGo
 * @param {() => void} o.onSearch
 */
export function createCard({ onGo, onSearch }) {
  const el = $("card");
  let current = null, anchor = null;
  function hide() { el.hidden = true; current = null; anchor = null; }
  $("card-close").addEventListener("click", hide);
  $("card-search").addEventListener("click", () => { hide(); onSearch(); });
  $("card-go").addEventListener("click", () => { const poi = current; hide(); if (poi) onGo(poi); });

  return {
    /**
     * @param {object} o
     * @param {object|null} o.poi
     * @param {string} [o.room]
     * @param {boolean} [o.arrived]
     * @param {{x:number,z:number}|null} [o.at] where the visitor stands: the card closes once they walk away
     */
    show({ poi, room = "", arrived = false, at = null }) {
      current = poi;
      anchor = at && { x: at.x, z: at.z };
      el.classList.toggle("arrived", arrived);
      setText($("card-eyebrow"), [arrived ? "You have arrived" : "", room].filter(Boolean).join(" · "));
      setText($("card-name"), poi ? poi.name : room || "Nothing named here");
      $("card-icon").innerHTML = icon(poi ? iconFor(poi) : "map");
      setText($("card-desc"), poi ? poi.description || poi.category : room ? "Room" : "No place has been tagged at this spot.");
      $("card-go").hidden = !poi || arrived;
      $("card-search").hidden = !arrived;
      el.hidden = false;
    },
    /** Call with the visitor's position every frame. */
    follow(x, z) { if (anchor && Math.hypot(x - anchor.x, z - anchor.z) > 1.2) hide(); },
    hide,
    get visible() { return !el.hidden; },
  };
}

let toastTimer = 0;
/** A short status line at the top of the screen. */
export function toast(text, ms = 3200) {
  const el = $("toast");
  el.textContent = text;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), ms);
}
