// POI and zone model: validation, loading, an approach point on the walkable area, and JSON export.
// A POI is a named 3D anchor in the viewer frame (metres, y up, floor at y = 0), the same frame as the splat.

import { findApproach } from "./approach.js";
import { PointIndex, ZoneMap, distanceToPolygon } from "./spatial-index.js";

export const POI_VERSION = 1;
const ZONE_COLOR = "#7abc7b";
const SHARED_WALL_M = 0.25; // a place this close to the room it was seen from counts as being on their shared wall

/** A URL-safe id made from a name. */
export function slugify(text) {
  return String(text).toLowerCase().normalize("NFKD").replace(/\p{M}/gu, "").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "poi";
}

function uniqueId(name, taken) {
  const base = slugify(name);
  let id = base;
  for (let n = 2; taken(id); n++) id = `${base}-${n}`;
  return id;
}

/** Throws a readable Error when the document is not a valid POI file; returns it otherwise. */
export function validatePoiDocument(doc) {
  if (!doc || typeof doc !== "object") throw new Error("POI file must be a JSON object");
  if (doc.version !== POI_VERSION) throw new Error(`unsupported POI file version ${doc.version}`);
  for (const key of ["pois", "zones"]) if (doc[key] !== undefined && !Array.isArray(doc[key])) throw new Error(`"${key}" must be a list`);
  const ids = new Set();
  for (const p of doc.pois ?? []) {
    if (!p.id || !p.name) throw new Error("every POI needs an id and a name");
    if (ids.has(p.id)) throw new Error(`duplicate POI id "${p.id}"`);
    ids.add(p.id);
    if (!Array.isArray(p.position) || p.position.length !== 3 || p.position.some((v) => !Number.isFinite(v))) {
      throw new Error(`POI "${p.id}" needs position [x, y, z] in metres`);
    }
    if (p.view !== undefined && (!Array.isArray(p.view) || p.view.length !== 3 || p.view.some((v) => !Number.isFinite(v)))) throw new Error(`POI "${p.id}" has a bad view, it must be [x, y, z] in metres`);
    for (const key of ["seenFrom", "standAt"]) {
      if (p[key] !== undefined && (!Array.isArray(p[key]) || p[key].length !== 2 || p[key].some((v) => !Number.isFinite(v)))) {
        throw new Error(`POI "${p.id}" has a bad ${key}, it must be [x, z] in metres`);
      }
    }
  }
  const zoneIds = new Set();
  for (const z of doc.zones ?? []) {
    if (!z.id || !z.name) throw new Error("every zone needs an id and a name");
    if (zoneIds.has(z.id)) throw new Error(`duplicate zone id "${z.id}"`);
    zoneIds.add(z.id);
    if (!Array.isArray(z.polygon) || z.polygon.length < 3) throw new Error(`zone "${z.id}" needs a polygon of at least 3 points`);
    if (z.polygon.some((pt) => !Array.isArray(pt) || !Number.isFinite(pt[0]) || !Number.isFinite(pt[1]))) throw new Error(`zone "${z.id}" polygon points must be [x, z] numbers`);
  }
  return doc;
}

/** The places and rooms of a venue, indexed spatially and editable by the tagger. */
export class PoiStore {
  /**
   * @param {object} doc a POI document (validated here)
   * @param {import('../nav/grid.js').NavGrid} grid used to find where each POI can be reached from
   */
  constructor(doc, grid) {
    validatePoiDocument(doc);
    this.venue = doc.venue ?? "";
    this.grid = grid;
    this.pois = (doc.pois ?? []).map((p) => ({ aliases: [], tags: [], category: "place", description: "", ...p, declaredZone: p.zone ?? null }));
    this.zones = (doc.zones ?? []).map((z) => ({ aliases: [], color: ZONE_COLOR, ...z }));
    this.zoneMap = new ZoneMap(grid, this.zones);
    this.index = new PointIndex(1.5);
    this.byId = new Map();
    for (const p of this.pois) this._register(p);
  }

  _register(p) {
    this.byId.set(p.id, p);
    this.index.insert(p.id, p.position[0], p.position[2]);
    p.approach = this._standingSpot(p);
    this._assignZone(p);
  }

  /** Where to stand for a place: the spot set by hand when it is walkable, else the best nearby one. */
  _standingSpot(p) {
    const [x, , z] = p.position;
    if (p.standAt && this.grid.isNavigableWorld(...p.standAt)) return { x: p.standAt[0], z: p.standAt[1], distance: Math.hypot(p.standAt[0] - x, p.standAt[1] - z) };
    return findApproach(this.grid, x, z, { seenFrom: p.seenFrom });
  }

  /** The room a place is in: where it is, else where you stand to see it, else what the file said. Next to a shared
   *  wall the room it was seen from wins, so a poster on that wall belongs to the side it faces. */
  _assignZone(p) {
    const at = this.zoneMap.zoneAt(p.position[0], p.position[2]);
    const seen = p.seenFrom && this.zoneMap.zoneAt(...p.seenFrom);
    const shared = seen && at && seen.id !== at.id && distanceToPolygon(p.position[0], p.position[2], seen.polygon) < SHARED_WALL_M;
    const found = (shared ? seen : at) ?? (p.approach && this.zoneMap.zoneAt(p.approach.x, p.approach.z));
    p.zone = found?.id ?? (this.zones.some((z) => z.id === p.declaredZone) ? p.declaredZone : null);
  }

  /** Rebuild the zone raster after zones changed and re-assign every POI to its zone. */
  rebuildZones() {
    this.zoneMap = new ZoneMap(this.grid, this.zones);
    for (const p of this.pois) this._assignZone(p);
  }

  /** Add a zone drawn by the user; its id is made unique so the exported file stays valid. */
  addZone({ id, ...zone }) {
    const added = { aliases: [], color: ZONE_COLOR, ...zone, id: uniqueId(id ?? zone.name, (x) => this.zones.some((z) => z.id === x)) };
    this.zones.push(added);
    this.rebuildZones();
    return added;
  }

  /** Remove a zone by id; returns false when there is no such zone. */
  removeZone(id) {
    const i = this.zones.findIndex((z) => z.id === id);
    if (i < 0) return false;
    this.zones.splice(i, 1);
    this.rebuildZones();
    return true;
  }

  /** The place with this id, or null. */
  get(id) { return this.byId.get(id) ?? null; }
  /** The zone (room) a place belongs to, or null. */
  zoneOf(poi) { return this.zones.find((z) => z.id === poi.zone) ?? null; }

  /** Add a place. `seenFrom` ([x, z]) records where it was looked at from, so routes end on that side of it. */
  add({ name, position, seenFrom, category = "place", aliases = [], description = "", tags = [] }) {
    const poi = { id: uniqueId(name, (x) => this.byId.has(x)), name, category, aliases, description, tags, position, ...(seenFrom && { seenFrom }), declaredZone: null };
    this.pois.push(poi);
    this._register(poi);
    return poi;
  }

  /** Remove a place by id; returns false when there is no such place. */
  remove(id) {
    const i = this.pois.findIndex((p) => p.id === id);
    if (i < 0) return false;
    this.pois.splice(i, 1);
    this.byId.delete(id);
    this.index.remove(id);
    return true;
  }

  /** The `k` POIs closest to a world point, each with its distance in metres. */
  nearestTo(x, z, k = 3, maxDistance = Infinity) {
    return this.index.nearest(x, z, k, maxDistance).map((h) => ({ poi: this.byId.get(h.id), distance: h.distance }));
  }

  /**
   * Which zone and which POI (if one is close) a clicked world point refers to. With the height `y` of the point,
   * places stacked above one another (shelves, wall fittings) are told apart.
   * @returns {{zone: object|null, poi: object|null, distance: number|null}} distance is measured on the floor plan
   */
  identify(x, z, poiRadius = 0.8, y = null) {
    const off = (h) => (y === null ? h.distance : Math.hypot(h.distance, this.byId.get(h.id).position[1] - y));
    let hit = null;
    for (const h of this.index.within(x, z, poiRadius)) if (!hit || off(h) < off(hit)) hit = h;
    return { zone: this.zoneMap.zoneAt(x, z), poi: hit ? this.byId.get(hit.id) : null, distance: hit?.distance ?? null };
  }

  /** The POI document to save as assets/pois.json (derived fields are left out). */
  toJSON() {
    const strip = ({ approach, declaredZone, ...rest }) => rest;
    return { version: POI_VERSION, venue: this.venue, zones: this.zones, pois: this.pois.map(strip) };
  }
}
