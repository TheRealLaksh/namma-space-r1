// Search box with instant results, room and walking distance, and full keyboard control (a WAI-ARIA combobox).
import { markMatches } from "../search/search.js";
import { $, esc, icon, setText } from "./dom.js";
import { formatDistance } from "./format.js";

// Quick picks under an empty search box; a pick shows only when this venue has something it finds.
const CHIPS = [["Toilets", "toilet", "toilet"], ["Lifts", "lift", "elevator"], ["Stage", "stage", "stage"], ["Seat rows", "row", "seat"],
  ["Fire exits", "fire stairs", "exit"], ["Counter", "counter", "counter"]];
/** The icon for a place, from its name and kind. */
export function iconFor(poi) {
  const text = `${poi.name} ${poi.category || ""}`.toLowerCase();
  if (/toilet|washroom|restroom/.test(text)) return "toilet";
  if (/\blift|elevator/.test(text)) return "elevator";
  if (/stage/.test(text)) return "stage";
  if (/row|seat|seating/.test(text)) return "seat";
  if (/exit|stairs|door/.test(text)) return "exit";
  if (/counter|desk|reception/.test(text)) return "counter";
  if (/room|hall|lobby|corridor|area/.test(text) && !poi.position) return "map";
  return "pin";
}

const withMarks = (text, query) => esc(markMatches(text, query)).replace(/\[\[(.+?)\]\]/g, "<mark>$1</mark>");

/**
 * @param {object} o
 * @param {() => import('../search/search.js').SearchIndex} o.getIndex
 * @param {(id:string) => object|null} o.lookup the place or room behind a result
 * @param {(target:object) => string} o.roomOf name of the room a result is in
 * @param {() => (id:string) => number|null} o.distances walking distances from where the visitor stands now
 * @param {(poi:object) => void} o.onSelect
 */
export function createSearchUi({ getIndex, lookup, roomOf, distances, onSelect }) {
  const root = $("search"), input = $("q"), panel = $("results-panel"), list = $("results"), head = $("results-head"), clear = $("qclear"), chips = $("chips");
  let rows = [], active = 0;

  function render() {
    const query = input.value.trim();
    clear.hidden = !input.value;
    rows = getIndex().search(query, { limit: query ? 8 : 30, distanceOf: distances() });
    active = Math.min(active, Math.max(0, rows.length - 1));
    panel.hidden = false;
    input.setAttribute("aria-expanded", "true");
    setText(head, !rows.length ? (query ? "No matches" : "No places yet") : query ? `${rows.length} ${rows.length === 1 ? "match" : "matches"}` : "Nearest to you");
    const nothing = query ? `Nothing is called “${esc(query)}” here. Try a room, an object or a kind of thing, such as seating.` : "Nothing in this space has been named yet.";
    list.innerHTML = rows.length ? rows.map((r, i) => {
      const poi = lookup(r.id);
      const sub = [roomOf(poi), poi.category].filter(Boolean).join(" · ");
      const way = r.distance === null ? `<span class="r-dist none">No path</span>` : `<span class="r-dist">${formatDistance(r.distance)}</span>`;
      return `<li role="option" id="opt-${i}" data-id="${esc(poi.id)}" aria-selected="${i === active}">${icon(iconFor(poi))}<span class="r-text"><span class="r-name">${withMarks(poi.name, query)}</span><span class="r-sub">${esc(sub)}</span></span>${way}</li>`;
    }).join("") : `<li class="empty" role="presentation">${nothing}</li>`;
    list.scrollTop = 0;
    point();
    if (!query) {
      const index = getIndex();
      chips.innerHTML = CHIPS.filter(([, q]) => index.search(q, { limit: 1 }).length)
        .map(([label, q, name]) => `<button type="button" class="chip" data-q="${esc(q)}" tabindex="-1">${icon(name)}${esc(label)}</button>`).join("");
    }
    chips.hidden = Boolean(query) || !chips.children.length;
  }

  function point() {
    [...list.children].forEach((li, i) => li.setAttribute("aria-selected", String(i === active)));
    if (rows.length) input.setAttribute("aria-activedescendant", `opt-${active}`);
    else input.removeAttribute("aria-activedescendant");
  }
  function close() {
    panel.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }
  function choose(id) {
    const poi = lookup(id);
    if (!poi) return;
    close();
    input.blur();
    onSelect(poi);
  }
  function move(delta) {
    if (panel.hidden) { render(); return; }
    if (!rows.length) return;
    active = (active + delta + rows.length) % rows.length;
    point();
    list.children[active]?.scrollIntoView({ block: "nearest" });
  }

  input.addEventListener("input", () => { active = 0; render(); });
  input.addEventListener("focus", () => { active = 0; render(); input.select(); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); move(1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); move(-1); }
    else if (e.key === "Enter") { e.preventDefault(); if (rows[active]) choose(rows[active].id); }
    else if (e.key === "Escape") { e.preventDefault(); close(); input.blur(); }
  });
  list.addEventListener("mousedown", (e) => e.preventDefault()); // keep the caret in the box while picking
  chips.addEventListener("mousedown", (e) => e.preventDefault());
  chips.addEventListener("click", (e) => {
    const chip = e.target.closest("[data-q]");
    if (!chip) return;
    input.value = chip.dataset.q; active = 0; render();
    if (document.activeElement !== input) input.focus({ preventScroll: true });
  });
  list.addEventListener("click", (e) => { const li = e.target.closest("li[data-id]"); if (li) choose(li.dataset.id); });
  list.addEventListener("mousemove", (e) => {
    const li = e.target.closest("li[data-id]");
    const i = li ? [...list.children].indexOf(li) : -1;
    if (i >= 0 && i !== active) { active = i; point(); }
  });
  clear.addEventListener("click", () => { input.value = ""; input.blur(); input.focus(); });
  root.addEventListener("focusout", (e) => { if (e.relatedTarget && !root.contains(e.relatedTarget)) close(); });
  document.addEventListener("pointerdown", (e) => { if (!root.contains(e.target)) { close(); if (document.activeElement === input) input.blur(); } });

  return {
    focus() { if (document.pointerLockElement) document.exitPointerLock(); input.focus(); },
    /** Show a destination's name in the box (or empty it). */
    setQuery(text) { input.value = text; clear.hidden = !text; },
    refresh() { if (!panel.hidden) render(); },
  };
}
