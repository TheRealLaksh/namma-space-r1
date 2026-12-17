// Edit mode (open the viewer with ?edit): aim at a surface, press E, name the place. Zones are drawn on the map.
// Everything is exported as pois.json, the same file the viewer loads, so tagging a new venue needs no code.
import { $, esc } from "./dom.js";

const CATEGORIES = ["room", "furniture", "door", "window", "appliance", "storage", "seating", "amenity", "place"];
const ZONE_COLORS = ["#7abc7b", "#6ea8fe", "#e0a458", "#c58af9", "#f28b82", "#5fd0c1"];

const draftKey = (venue) => `namma-space:pois:${venue || "venue"}`;
const round = (v) => Math.round(v * 1000) / 1000;

/**
 * The unsaved tagging work for a venue from this browser, if it was made on top of the same places file.
 * @param {string} venue
 * @param {string} base fingerprint of the places file that is loaded now
 */
export function readDraft(venue, base) {
  try { const draft = JSON.parse(localStorage.getItem(draftKey(venue))); return draft?.base === base ? draft.doc : null; } catch { return null; }
}

/**
 * @param {object} o
 * @param {import('../poi/store.js').PoiStore} o.store
 * @param {{setDraft: (points:number[][]|null) => void}} o.minimap
 * @param {string} o.base fingerprint of the loaded places file, kept with the draft
 * @param {() => {x:number,z:number}} o.where where the visitor stands
 * @param {() => void} o.onChange
 * @param {(text:string) => void} o.toast
 */
export function createTagger({ store, minimap, base, where, onChange, toast }) {
  const el = $("tagger"), help = $("tag-help"), zoneButton = $("tag-zone"), name = $("tag-name");
  const helpText = help.innerHTML;
  let pending = null;       // the last picked point {x, y, z} and where it was seen from
  let drawing = null;       // vertices of the zone being drawn, or null

  $("tag-cat").innerHTML = CATEGORIES.map((c) => `<option>${c}</option>`).join("");

  function save() { try { localStorage.setItem(draftKey(store.venue), JSON.stringify({ base, doc: store.toJSON() })); } catch { /* private mode: export still works */ } }
  function renderList() {
    const button = (attr, id, label, what) => `<button type="button" data-${attr}="${esc(id)}" aria-label="${label} ${esc(what)}">${label}</button>`;
    const rows = [
      ...store.zones.map((z) => `<li><span>Zone: ${esc(z.name)}</span><span>${button("rename", z.id, "rename", z.name)}${button("zone", z.id, "remove", z.name)}</span></li>`),
      ...store.pois.map((p) => `<li><span>${esc(p.name)}</span>${button("poi", p.id, "remove", p.name)}</li>`),
    ];
    $("tag-list").innerHTML = rows.join("") || `<li><span>Nothing tagged yet</span></li>`;
  }
  function changed() { renderList(); save(); onChange(); }

  $("tag-list").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.rename) {
      const zone = store.zones.find((z) => z.id === b.dataset.rename);
      const renamed = prompt("Zone name", zone.name)?.trim();
      if (renamed) { zone.name = renamed; changed(); }
      return;
    }
    if (b.dataset.poi) store.remove(b.dataset.poi);
    if (b.dataset.zone) store.removeZone(b.dataset.zone);
    changed();
  });

  $("tag-save").addEventListener("click", () => {
    const title = name.value.trim();
    if (!pending) { toast("Aim at a surface and press E first"); return; }
    if (!title) { toast("Give the place a name"); name.focus(); return; }
    const aliases = $("tag-alias").value.split(",").map((s) => s.trim()).filter(Boolean);
    const poi = store.add({ name: title, position: pending.position, seenFrom: pending.seenFrom, category: $("tag-cat").value, aliases });
    name.value = ""; $("tag-alias").value = ""; pending = null;
    toast(`Saved “${poi.name}”${poi.zone ? ` in ${store.zoneOf(poi).name}` : ""}`);
    changed();
  });

  zoneButton.addEventListener("click", () => {
    if (!drawing) {
      drawing = [];
      minimap.setDraft(drawing);
      zoneButton.textContent = "Finish zone";
      help.textContent = "Click the corners of the zone on the map, then press Finish zone.";
      return;
    }
    const title = name.value.trim();
    if (drawing.length < 3) { toast("A zone needs at least 3 corners"); return; }
    if (!title) { toast("Give the zone a name first"); name.focus(); return; }
    store.addZone({ name: title, polygon: drawing, color: ZONE_COLORS[store.zones.length % ZONE_COLORS.length] });
    cancelDrawing();
    name.value = "";
    toast(`Saved zone “${title}”`);
    changed();
  });
  function cancelDrawing() {
    drawing = null;
    minimap.setDraft(null);
    zoneButton.textContent = "Draw zone on map";
    help.innerHTML = helpText;
  }

  $("tag-export").addEventListener("click", () => {
    const blob = new Blob([JSON.stringify(store.toJSON(), null, 2)], { type: "application/json" });
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: "pois.json" });
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });

  const api = {
    get open() { return !el.hidden; },
    openPanel() { el.hidden = false; renderList(); },
    close() { el.hidden = true; cancelDrawing(); },
    toggle() { if (el.hidden) api.openPanel(); else api.close(); },
    /** A surface was picked in 3D: remember it, and where it was seen from, then focus the name field. */
    setPoint(p) {
      const at = where();
      pending = { position: [round(p.x), round(p.y), round(p.z)], seenFrom: [round(at.x), round(at.z)] };
      toast(`Spot marked (${p.x.toFixed(1)}, ${p.z.toFixed(1)}). Name it.`);
      if (document.pointerLockElement) document.exitPointerLock();
      name.focus();
    },
    /** A map click while drawing a zone adds a corner; returns true if it was used. */
    mapClick(x, z) {
      if (!drawing) return false;
      drawing.push([round(x), round(z)]);
      minimap.setDraft(drawing);
      return true;
    },
  };
  $("tag-close").addEventListener("click", () => api.close());
  for (const field of [name, $("tag-alias")]) {
    field.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); $("tag-save").click(); } });
  }
  return api;
}
