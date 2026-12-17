// The venue's data files: navigation grid, places and rooms, and the search index built from them.
import { NavGrid } from "../nav/grid.js";
import { PoiStore } from "../poi/store.js";
import { SearchIndex } from "../search/search.js";
import { readDraft } from "../ui/tagger.js";

const getJson = (url) => fetch(url).then((r) => (r.ok ? r.json() : null)).catch(() => null);

/** Short hash of a JSON value, to tell one version of the places file from another. */
function fingerprint(value) {
  let h = 5381;
  const text = JSON.stringify(value) ?? "";
  for (let i = 0; i < text.length; i++) h = (Math.imul(h, 33) + text.charCodeAt(i)) | 0;
  return `${text.length}.${h >>> 0}`;
}

/**
 * Load assets/nav.json, pois.json and (in edit mode) zones.auto.json. Never throws: a missing or broken file turns
 * into plain roaming (no grid) or an empty place list, with the reason in `warning`.
 *
 * @param {{editMode:boolean}} o
 * @returns {Promise<{grid: NavGrid|null, store: PoiStore|null, base: string, warning: string|null}>}
 */
export async function loadVenue({ editMode }) {
  const [navJson, poiJson, autoZones] = await Promise.all([
    getJson("assets/nav.json"), getJson("assets/pois.json"), editMode ? getJson("assets/zones.auto.json") : null,
  ]);
  const base = fingerprint(poiJson);
  let grid = null;
  try { grid = navJson ? NavGrid.fromJSON(navJson) : null; } catch (e) { console.warn("navigation grid unusable, roaming only:", e.message); }
  if (!grid) return { grid: null, store: null, base, tour: [], warning: "No walkable map for this space: you can look around, search is off." };

  const empty = { version: 1, venue: "", zones: [], pois: [] };
  let doc = poiJson ?? empty, warning = null;
  if (editMode) {
    doc = readDraft(doc.venue ?? "", base) ?? doc;                                        // tagging work survives a reload
    if (!doc.zones?.length && autoZones?.zones) doc = { ...doc, zones: autoZones.zones }; // proposed rooms to rename
  }
  let store;
  try { store = new PoiStore(doc, grid); } catch (e) {
    console.warn("places file unusable:", e.message);
    store = new PoiStore(empty, grid);
    warning = `The places file could not be read: ${e.message}`;
  }
  return { grid, store, base, warning, name: doc.venue ?? "", tour: Array.isArray(doc.tour) ? doc.tour : [] };
}

/** A search index over the places (with the name of the room each is in) and the rooms themselves. */
export function buildSearchIndex(store, rooms = []) {
  return new SearchIndex([...store.pois, ...rooms].map((p) => ({
    id: p.id, name: p.name, aliases: p.aliases, category: p.category, tags: p.tags, description: p.description,
    zoneName: p.room ? "" : store.zoneOf(p)?.name ?? "",
  })));
}
