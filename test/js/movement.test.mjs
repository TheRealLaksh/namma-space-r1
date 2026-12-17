import test from "node:test";
import assert from "node:assert/strict";
import { createWalker } from "../../viewer/src/app/walker.js";
import { createGuide } from "../../viewer/src/app/guide.js";
import { planRoute } from "../../viewer/src/nav/planner.js";
import { gridFromAscii, rng } from "./helpers.mjs";

const fakeState = (x, z, yaw = 0) => ({ yaw, pitch: 0, pos: { x, y: 1.4, z } });
const room = gridFromAscii(["########", "#......#", "#......#", "#..##..#", "#......#", "########"], { res: 1 });

test("walking forward into a wall stops at the wall and never enters it", () => {
  const s = fakeState(3.5, 4.5, 0);                       // yaw 0 faces -z, towards the pillar then the north wall
  const w = createWalker({ state: s, grid: room, bounds: null, speed: 1.4 });
  for (let i = 0; i < 400; i++) w.step(0.05, { f: 1, s: 0, sprint: true });
  assert.ok(room.isNavigableWorld(s.pos.x, s.pos.z));
  assert.ok(s.pos.z > 0.99, `z = ${s.pos.z}`);
});

test("walking diagonally into a wall slides along it", () => {
  const s = fakeState(1.5, 1.5, Math.PI / 4);             // facing -x and -z
  const w = createWalker({ state: s, grid: room, bounds: null, speed: 1.4 });
  for (let i = 0; i < 100; i++) w.step(0.05, { f: 1, s: 0, sprint: false });
  assert.ok(room.isNavigableWorld(s.pos.x, s.pos.z));
  assert.ok(Math.abs(s.pos.x - 1.0) < 0.2 || Math.abs(s.pos.z - 1.0) < 0.2, "ends against a wall");
});

test("standing on unmapped floor does not trap the visitor", () => {
  const g = gridFromAscii(["        ", " ...... ", "        "], { res: 1 });
  const s = fakeState(0.5, 0.5, 0);
  const w = createWalker({ state: s, grid: g, bounds: null, speed: 1.4 });
  const before = s.pos.x;
  w.step(0.5, { f: 0, s: 1, sprint: false });
  assert.ok(s.pos.x !== before, "moves even though the start cell is not walkable");
});

test("snap moves the start onto the nearest walkable cell", () => {
  const s = fakeState(0.5, 0.5, 0);
  createWalker({ state: s, grid: room, bounds: null, speed: 1.4 }).snap();
  assert.ok(room.isNavigableWorld(s.pos.x, s.pos.z));
});

test("the guide walks a planned path to its end, in time, and reports arrival once", () => {
  const g = gridFromAscii(Array.from({ length: 30 }, () => ".".repeat(40)), { res: 0.1 });
  const r = planRoute(g, { x: 0.5, z: 0.5 }, { x: 3.5, z: 2.5 });
  const s = fakeState(0.5, 0.5, 0);
  let arrivals = 0, last = 0;
  const guide = createGuide({ state: s, onProgress: (t) => { assert.ok(t >= last - 1e-9); last = t; }, onArrive: () => arrivals++ });
  guide.start(r.path, { mode: "walk", speed: 1.3, faceTo: { x: 3.5, z: 2.5 } });
  let t = 0;
  while (guide.active && t < 30) { guide.update(0.05); t += 0.05; }
  assert.equal(arrivals, 1);
  assert.ok(Math.hypot(s.pos.x - 3.5, s.pos.z - 2.5) < 0.05);
  assert.ok(Math.abs(t - r.length / 1.3) < 0.5, `took ${t}s for ${r.length} m`);
});

test("jump mode finishes in a few seconds regardless of distance", () => {
  const g = gridFromAscii(Array.from({ length: 30 }, () => ".".repeat(300)), { res: 0.1 });
  const r = planRoute(g, { x: 0.5, z: 0.5 }, { x: 28, z: 2.5 });
  const s = fakeState(0.5, 0.5, 0);
  let arrived = false;
  const guide = createGuide({ state: s, onArrive: () => { arrived = true; } });
  guide.start(r.path, { mode: "jump" });
  let t = 0;
  while (guide.active && t < 30) { guide.update(0.05); t += 0.05; }
  assert.ok(arrived && t <= 4.5, `took ${t}s`);
});

test("random maps: every planned route stays on walkable cells, is no longer than the cell path, and is straight where it can be", () => {
  const rand = rng(99);
  let planned = 0;
  for (let trial = 0; trial < 40; trial++) {
    const rows = Array.from({ length: 40 }, () => Array.from({ length: 50 }, () => (rand() < 0.18 ? "#" : ".")).join(""));
    const g = gridFromAscii(rows, { res: 0.2 });
    const a = { x: rand() * 10, z: rand() * 8 }, b = { x: rand() * 10, z: rand() * 8 };
    const r = planRoute(g, a, b);
    if (!r.ok) continue;
    planned++;
    r.path.forEach((p) => assert.ok(g.isNavigableWorld(p.x, p.z), `trial ${trial}: ${p.x}, ${p.z}`));
    assert.ok(r.length <= r.gridLength * 1.02 + 0.3, `trial ${trial}: ${r.length} vs ${r.gridLength}`);
    for (let i = 1; i < r.path.length; i++) assert.ok(Math.hypot(r.path[i].x - r.path[i - 1].x, r.path[i].z - r.path[i - 1].z) < 0.25, "samples are dense");
  }
  assert.ok(planned >= 20, `only ${planned} plans found`);
});

test("lineOfSight agrees with dense sampling on random maps", () => {
  const rand = rng(5);
  const rows = Array.from({ length: 30 }, () => Array.from({ length: 30 }, () => (rand() < 0.15 ? "#" : ".")).join(""));
  const g = gridFromAscii(rows, { res: 1 });
  let disagreements = 0, checked = 0;
  for (let i = 0; i < 400; i++) {
    const ax = rand() * 30, az = rand() * 30, bx = rand() * 30, bz = rand() * 30;
    const sampled = Array.from({ length: 600 }, (_, k) => k / 599).every((u) => g.isNavigableWorld(ax + (bx - ax) * u, az + (bz - az) * u));
    const fast = g.lineOfSight(ax, az, bx, bz);
    checked++;
    if (fast && !sampled) disagreements++;           // the fast test must never say "clear" when sampling finds a blocked cell
  }
  assert.equal(disagreements, 0, `${disagreements} of ${checked} lines were wrongly clear`);
});
