// Rooms as destinations derived from the zones.
import test from "node:test";
import assert from "node:assert/strict";
import { buildSearchIndex } from "../../viewer/src/app/places.js";
import { planRoute } from "../../viewer/src/nav/planner.js";
import { roomDestinations } from "../../viewer/src/poi/rooms.js";
import { PoiStore } from "../../viewer/src/poi/store.js";
import { gridFromAscii } from "./helpers.mjs";

// two rooms joined by a door, plus an outline drawn entirely over a solid block
const grid = gridFromAscii(Array.from({ length: 30 }, (_, z) => Array.from({ length: 80 }, (_, x) =>
  (x >= 60 || (x === 30 && (z < 12 || z > 17)) ? "#" : ".")).join("")), { res: 0.1 });
const box = (x0, x1) => [[x0, 0], [x1, 0], [x1, 3], [x0, 3]];
const store = new PoiStore({
  version: 1,
  zones: [
    { id: "kitchen", name: "Kitchen", polygon: box(0, 3), aliases: ["cooking area"] },
    { id: "study", name: "Study", polygon: box(3.1, 6) },
    { id: "wall", name: "Boiler cupboard", polygon: box(6.2, 8) },
  ],
  pois: [{ id: "study", name: "Study", category: "room", position: [4.5, 0, 1.5] }],
}, grid);

test("each room with walkable floor is a destination inside that room", () => {
  const rooms = roomDestinations(store);
  assert.deepEqual(rooms.map((r) => r.id), ["room:kitchen"], "no floor in the cupboard, and Study already has a place");
  const [kitchen] = rooms;
  assert.ok(grid.isNavigableWorld(kitchen.approach.x, kitchen.approach.z));
  assert.equal(store.zoneMap.zoneAt(kitchen.approach.x, kitchen.approach.z).id, "kitchen");
  assert.ok(Math.hypot(kitchen.approach.x - 1.5, kitchen.approach.z - 1.5) < 0.6, "an open spot near the middle");
  assert.equal(planRoute(grid, { x: 5, z: 1 }, kitchen.approach).ok, true);
});

test("a room is found by its name or its other name, without being saved as a place", () => {
  const index = buildSearchIndex(store, roomDestinations(store));
  assert.equal(index.search("kitchen")[0].id, "room:kitchen");
  assert.equal(index.search("cooking")[0].id, "room:kitchen");
  assert.equal(store.toJSON().pois.length, 1);
});
