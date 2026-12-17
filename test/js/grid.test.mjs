import test from "node:test";
import assert from "node:assert/strict";
import { decodeRle, NavGrid } from "../../viewer/src/nav/grid.js";
import { gridFromAscii } from "./helpers.mjs";

test("decodeRle expands runs and rejects bad lengths", () => {
  assert.deepEqual([...decodeRle("0:2 1:3 2:1", 6)], [0, 0, 1, 1, 1, 2]);
  assert.throws(() => decodeRle("0:2 1:3", 6), /covers 5 cells/);
  assert.throws(() => decodeRle("0:9", 6), /bad run-length/);
});

test("fromJSON reads a v1 grid and rejects other versions", () => {
  const json = { version: 1, res: 0.5, origin: [1, 2], size: [2, 2], cells: "1:4", navigable: "1:2 0:2", agentRadius: 0.2, walked: [], stats: {} };
  const g = NavGrid.fromJSON(json);
  assert.equal(g.isNavigable(0, 0), true);
  assert.equal(g.isNavigable(0, 1), false);
  assert.deepEqual(g.worldToCell(1.6, 2.1), [1, 0]);
  assert.throws(() => NavGrid.fromJSON({ ...json, version: 2 }), /unsupported/);
});

test("world and cell coordinates round-trip", () => {
  const g = gridFromAscii(["....", "...."], { res: 0.25, origin: [-1, 3] });
  const [x, z] = g.cellCenter(2, 1);
  assert.deepEqual(g.worldToCell(x, z), [2, 1]);
  assert.equal(g.stateAt(-1, 0), 2); // outside the grid counts as occupied
});

test("nearestNavigable finds the closest free cell and respects the radius", () => {
  const g = gridFromAscii(["#####", "#...#", "#####"], { res: 1 });
  const hit = g.nearestNavigable(0.5, 0.5, 3); // inside a wall corner
  assert.deepEqual([hit.ix, hit.iz], [1, 1]);
  assert.equal(g.nearestNavigable(0.5, 0.5, 0.5), null);
});

test("lineOfSight is blocked by walls and by corner touching", () => {
  const g = gridFromAscii([
    ".....",
    "..#..",
    ".....",
  ], { res: 1 });
  assert.equal(g.lineOfSight(0.5, 0.5, 4.5, 0.5), true);
  assert.equal(g.lineOfSight(0.5, 1.5, 4.5, 1.5), false);
  assert.equal(g.lineOfSight(0.5, 0.5, 4.5, 2.5), false); // the diagonal clips the pillar
  assert.equal(g.lineOfSight(0.5, 0.5, 1.5, 0.5), true);
});

test("clearance is the distance to the nearest blocked cell", () => {
  const g = gridFromAscii(["#######", "#.....#", "#.....#", "#.....#", "#######"], { res: 0.5 });
  const c = g.clearance;
  const at = (x, z) => c[g.index(x, z)];
  assert.equal(at(0, 0), 0);
  assert.ok(Math.abs(at(1, 2) - 0.5) < 1e-6);
  assert.ok(at(3, 2) > at(1, 2)); // the middle of the room is farther from the walls than its edge
});

test("walkable areas are labelled and stray pockets are told apart from the main floor", () => {
  const g = gridFromAscii(["......#.", "......##", "......#."], { res: 1 });
  const { labels, sizes, largest } = g.areas;
  assert.equal(sizes[largest], 18);
  assert.equal(new Set([...labels].filter(Boolean)).size, 3);
  assert.equal(g.isMainArea(0, 0), true);
  assert.equal(g.isMainArea(7, 0), false);
  assert.equal(g.isMainArea(6, 0), false); // blocked
});

test("lineOfSight can require a distance from walls", () => {
  const g = gridFromAscii(["##########", "..........", "..........", "..........", "##########"], { res: 1 });
  assert.equal(g.lineOfSight(0.5, 1.5, 9.5, 1.5), true);
  assert.equal(g.lineOfSight(0.5, 1.5, 9.5, 1.5, 2), false);
  assert.equal(g.lineOfSight(0.5, 2.5, 9.5, 2.5, 2), true);
});
