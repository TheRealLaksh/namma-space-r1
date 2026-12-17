import test from "node:test";
import assert from "node:assert/strict";
import { PointIndex, ZoneMap, pointInPolygon } from "../../viewer/src/poi/spatial-index.js";
import { PoiStore, validatePoiDocument, slugify } from "../../viewer/src/poi/store.js";
import { gridFromAscii, rng } from "./helpers.mjs";

test("PointIndex nearest and within agree with brute force on random points", () => {
  const rand = rng(11);
  const idx = new PointIndex(1.5);
  const pts = Array.from({ length: 300 }, (_, i) => ({ id: `p${i}`, x: rand() * 40 - 20, z: rand() * 40 - 20 }));
  pts.forEach((p) => idx.insert(p.id, p.x, p.z));
  for (let q = 0; q < 40; q++) {
    const x = rand() * 50 - 25, z = rand() * 50 - 25;
    const brute = pts.map((p) => ({ id: p.id, d: Math.hypot(p.x - x, p.z - z) })).sort((a, b) => a.d - b.d);
    const near = idx.nearest(x, z, 3);
    assert.deepEqual(near.map((h) => h.id), brute.slice(0, 3).map((b) => b.id));
    const within = idx.within(x, z, 6).map((h) => h.id).sort();
    assert.deepEqual(within, brute.filter((b) => b.d <= 6).map((b) => b.id).sort());
  }
});

test("PointIndex insert moves an id, remove drops it, maxDistance limits the search", () => {
  const idx = new PointIndex(1);
  idx.insert("a", 0, 0);
  idx.insert("a", 10, 10);
  assert.equal(idx.size, 1);
  assert.equal(idx.within(0, 0, 2).length, 0);
  assert.deepEqual(idx.nearest(9, 9, 1).map((h) => h.id), ["a"]);
  assert.equal(idx.nearest(0, 0, 1, 3).length, 0);
  assert.equal(idx.remove("a"), true);
  assert.equal(idx.remove("a"), false);
  assert.deepEqual(idx.nearest(0, 0, 1), []);
});

test("pointInPolygon handles concave shapes", () => {
  const l = [[0, 0], [4, 0], [4, 1], [1, 1], [1, 4], [0, 4]]; // an L shape
  assert.equal(pointInPolygon(0.5, 3, l), true);
  assert.equal(pointInPolygon(3, 0.5, l), true);
  assert.equal(pointInPolygon(3, 3, l), false);
});

const room = gridFromAscii(Array.from({ length: 40 }, () => ".".repeat(60)), { res: 0.1 });
const doc = {
  version: 1,
  venue: "test flat",
  zones: [
    { id: "bedroom", name: "Bedroom", polygon: [[0, 0], [3, 0], [3, 4], [0, 4]] },
    { id: "hall", name: "Hall", polygon: [[3, 0], [6, 0], [6, 4], [3, 4]] },
  ],
  pois: [
    { id: "bed", name: "Bed", position: [1, 0.5, 1], aliases: ["cot"], category: "furniture" },
    { id: "tv", name: "TV", position: [5, 1, 3], category: "electronics" },
  ],
};

test("ZoneMap answers which zone a point is in and counts walkable area", () => {
  const zm = new ZoneMap(room, doc.zones);
  assert.equal(zm.zoneAt(1, 1).id, "bedroom");
  assert.equal(zm.zoneAt(4.5, 2).id, "hall");
  assert.equal(zm.zoneAt(7, 2), null);
  const areas = Object.fromEntries(zm.areas().map((a) => [a.id, a.walkableM2]));
  assert.ok(Math.abs(areas.bedroom - 12) < 0.3 && Math.abs(areas.hall - 12) < 0.3);
});

test("PoiStore resolves zones, approach points, identify, add and remove", () => {
  const store = new PoiStore(doc, room);
  assert.equal(store.get("bed").zone, "bedroom");
  assert.equal(store.get("tv").zone, "hall");
  const stand = store.get("bed").approach; // open floor all round: stand a viewing distance away, not on top of it
  assert.ok(stand.distance > 1.0 && stand.distance < 1.2 && room.isNavigableWorld(stand.x, stand.z), `${stand.distance} m`);
  const hit = store.identify(1.2, 1.1);
  assert.equal(hit.zone.id, "bedroom");
  assert.equal(hit.poi.id, "bed");
  assert.equal(store.identify(2.9, 3.9).poi, null);
  const added = store.add({ name: "Bed", position: [2, 0.5, 2] });
  assert.equal(added.id, "bed-2");
  assert.equal(store.nearestTo(2, 2, 1)[0].poi.id, "bed-2");
  assert.equal(store.remove("bed-2"), true);
  const json = store.toJSON();
  assert.equal(json.pois.length, 2);
  assert.ok(!("approach" in json.pois[0]));
  assert.doesNotThrow(() => validatePoiDocument(json));
});

test("validatePoiDocument explains what is wrong", () => {
  assert.throws(() => validatePoiDocument({ version: 2 }), /version/);
  assert.throws(() => validatePoiDocument({ version: 1, pois: [{ id: "a", name: "A" }] }), /position/);
  assert.throws(() => validatePoiDocument({ version: 1, pois: [{ id: "a", name: "A", position: [0, 0, 0] }, { id: "a", name: "B", position: [0, 0, 0] }] }), /duplicate/);
  assert.throws(() => validatePoiDocument({ version: 1, zones: [{ id: "z", name: "Z", polygon: [[0, 0]] }] }), /polygon/);
});

test("identify tells places at different heights apart", () => {
  const store = new PoiStore({ version: 1, pois: [
    { id: "low", name: "Low shelf", position: [1, 0.3, 1] },
    { id: "high", name: "High shelf", position: [1.05, 1.8, 1] },
  ] }, room);
  assert.equal(store.identify(1.04, 1, 0.8, 0.4).poi.id, "low");
  assert.equal(store.identify(1.04, 1, 0.8, 1.7).poi.id, "high");
  assert.equal(store.identify(1.04, 1).poi.id, "high"); // without a height, the nearer on the floor plan
  assert.equal(store.identify(3, 3).poi, null);
});

test("slugify makes stable ids", () => {
  assert.equal(slugify("  Meeting Room #4 "), "meeting-room-4");
  assert.equal(slugify("Café"), "cafe");
  assert.equal(slugify("***"), "poi");
});

// ---- regressions found in review ----

/**
 * Two rooms, x < 3.0 and x > 3.3, with a wall between. `furniture` cells of solid stand against the left face of the
 * wall, and `margin` more cells in front of them are floor that is too close to walk on.
 */
function twoRooms({ margin = 0, furniture = 0 } = {}) {
  const g = gridFromAscii(Array.from({ length: 30 }, () => Array.from({ length: 60 }, (_, x) => (x >= 30 - furniture && x < 33 ? "#" : ".")).join("")), { res: 0.1 });
  for (let iz = 0; iz < 30; iz++) for (let ix = 30 - furniture - margin; ix < 30 - furniture; ix++) g.navigable[g.index(ix, iz)] = 0;
  return g;
}
const standing = (grid, poi) => new PoiStore({ version: 1, pois: [{ id: "p", name: "P", ...poi }] }, grid).get("p").approach;

test("the standing spot of a place is not in the room behind its wall", () => {
  const lamp = standing(twoRooms({ margin: 8 }), { position: [2.8, 1.2, 1.5] }); // the plain nearest walkable cell is through the wall
  assert.ok(lamp.x < 2.2, `would stand at x = ${lamp.x}`);
});

test("a place on furniture against a wall is approached from the side it was tagged from", () => {
  const g = twoRooms({ furniture: 6 });
  const position = [2.9, 0.8, 1.5]; // deep in the furniture, nearer to the other room than to this one
  assert.ok(standing(g, { position }).x > 3.3, "without more to go on, the nearer side wins");
  const tagged = standing(g, { position, seenFrom: [1.0, 1.5] });
  assert.ok(tagged.x < 2.4, `would stand at x = ${tagged.x}`);
  const store = new PoiStore({ version: 1 }, g);
  store.add({ name: "Shelf", position, seenFrom: [1.0, 1.5] });
  assert.deepEqual(store.toJSON().pois[0].seenFrom, [1.0, 1.5]);
  assert.throws(() => standing(g, { position, seenFrom: [1] }), /seenFrom/);
});

test("a standing spot set by hand is used when it is walkable", () => {
  const g = twoRooms({ furniture: 6 });
  const position = [2.9, 0.8, 1.5];
  const byHand = standing(g, { position, standAt: [1.2, 0.8] });
  assert.deepEqual([byHand.x, byHand.z], [1.2, 0.8]);
  const inSolid = standing(g, { position, standAt: [3.15, 1.5], seenFrom: [1.0, 1.5] });
  assert.ok(inSolid.x < 2.4, "a spot inside the wall is ignored");
  assert.throws(() => standing(g, { position, standAt: [1] }), /standAt/);
});

test("a place on a shared wall belongs to the room it was seen from", () => {
  const zones = [
    { id: "west", name: "West", polygon: [[0, 0], [3, 0], [3, 3], [0, 3]] },
    { id: "east", name: "East", polygon: [[3, 0], [6, 0], [6, 3], [3, 3]] },
  ];
  const zoneOf = (poi) => new PoiStore({ version: 1, zones, pois: [{ id: "p", name: "P", ...poi }] }, twoRooms()).get("p").zone;
  assert.equal(zoneOf({ position: [3.1, 1.2, 1.5], seenFrom: [1.0, 1.5] }), "west");
  assert.equal(zoneOf({ position: [3.1, 1.2, 1.5] }), "east");
  assert.equal(zoneOf({ position: [4.5, 1.2, 1.5], seenFrom: [1.0, 1.5] }), "east", "well inside a room, the position decides");
});

test("the standing spot is on the main floor, not in a sealed pocket beside the place", () => {
  const rows = Array.from({ length: 30 }, (_, z) => Array.from({ length: 50 }, (_, x) => {
    const pocket = x >= 40 && x < 43 && z >= 10 && z < 13;
    return x >= 36 && !pocket ? "#" : ".";
  }).join(""));
  const g = gridFromAscii(rows, { res: 0.1 });
  const store = new PoiStore({ version: 1, pois: [{ id: "safe", name: "Safe", position: [3.95, 0.5, 1.15] }] }, g);
  assert.ok(store.get("safe").approach.x < 3.6, "the pocket cannot be walked to");
});

test("a place with no walkable floor nearby has no standing spot", () => {
  const g = gridFromAscii(Array.from({ length: 80 }, () => "....".padEnd(80, "#")), { res: 0.1 });
  const store = new PoiStore({ version: 1, pois: [{ id: "far", name: "Far", position: [7, 1, 4] }] }, g);
  assert.equal(store.get("far").approach, null);
});

test("a place just outside its room's outline takes the room of the spot you view it from", () => {
  const g = twoRooms({ margin: 3 });
  const store = new PoiStore({ version: 1, zones: [{ id: "a", name: "A", polygon: [[0, 0], [2.9, 0], [2.9, 3], [0, 3]] }],
    pois: [{ id: "socket", name: "Socket", position: [2.98, 0.3, 1] }] }, g);
  assert.equal(store.get("socket").zone, "a");
});

test("zones keep unique ids and a declared zone survives zone edits", () => {
  const store = new PoiStore({ version: 1, zones: [{ id: "hall", name: "Hall", polygon: [[5, 0], [6, 0], [6, 1]] }],
    pois: [{ id: "bin", name: "Bin", position: [1, 0.3, 1], zone: "hall" }] }, room);
  const second = store.addZone({ id: "hall", name: "Hall", polygon: [[3, 2], [4, 2], [4, 3]] });
  assert.equal(second.id, "hall-2");
  assert.doesNotThrow(() => validatePoiDocument(JSON.parse(JSON.stringify(store.toJSON()))));
  assert.equal(store.get("bin").zone, "hall");
  assert.equal(store.removeZone("hall-2"), true);
  assert.equal(store.removeZone("nope"), false);
  assert.equal(store.zones.length, 1);
  assert.ok(!("declaredZone" in store.toJSON().pois[0]));
});

test("broken POI files are refused with a reason", () => {
  assert.throws(() => validatePoiDocument({ version: 1, pois: {} }), /must be a list/);
  assert.throws(() => validatePoiDocument({ version: 1, zones: [{ id: "z", name: "Z", polygon: [[0, 0], [1, "a"], [1, 1]] }] }), /numbers/);
});

test("a nearest search from a broken position ends instead of looping", () => {
  const idx = new PointIndex(1);
  idx.insert("a", 0, 0);
  assert.deepEqual(idx.nearest(NaN, 0, 1), []);
});
