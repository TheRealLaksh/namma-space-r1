import assert from "node:assert/strict";
import { test } from "node:test";
import { createGround } from "../../viewer/src/app/ground.js";
import { createWalker } from "../../viewer/src/app/walker.js";
import { NavGrid } from "../../viewer/src/nav/grid.js";

const DT = 1 / 60, W = { f: 1, s: 0, sprint: false }, NONE = { f: 0, s: 0, sprint: false };
const make = (w, h, open, floor = () => 0) => {
  const cells = new Uint8Array(w * h), floorCm = new Int16Array(w * h);
  for (let z = 0; z < h; z++) for (let x = 0; x < w; x++) { cells[z * w + x] = open(x, z) ? 1 : 0; floorCm[z * w + x] = floor(x, z); }
  return new NavGrid({ res: 0.05, origin: [0, 0], size: [w, h], states: cells, navigable: cells, floorCm });
};

test("walking starts and stops gently and reaches full speed", () => {
  const state = { pos: { x: 2, y: 0, z: 9 }, yaw: 0 }, walker = createWalker({ state, grid: make(80, 200, () => true), bounds: null, speed: 1.3, ease: 0.22 });
  const moves = Array.from({ length: 60 }, () => walker.step(DT, W) / DT);
  assert.ok(moves[0] < 0.3, "the first frame is slow");
  assert.ok(moves.every((v, i) => i === 0 || v >= moves[i - 1] - 1e-9), "it only speeds up");
  assert.ok(Math.abs(moves.at(-1) - 1.3) < 0.02);
  let after = 0; for (let i = 0; i < 60; i++) after += walker.step(DT, NONE);
  assert.ok(after > 0.02 && after < 0.25, `rolls out ${after.toFixed(2)} m`);
  assert.equal(walker.step(DT, NONE), 0);
});

test("a ragged slanting wall is glided along without sticking", () => {
  const grid = make(160, 200, (x, z) => x > 20 + (200 - z) * 0.35 + ((z >> 2) % 2)); // leans into the way, with the one-cell teeth of a real map edge
  const state = { pos: { x: 1.6, y: 0, z: 9.5 }, yaw: 0 }, walker = createWalker({ state, grid, bounds: null, speed: 1.3 });
  let stuck = 0;
  for (let i = 0; i < 330; i++) if (walker.step(DT, W) < 0.3 * 1.3 * DT) stuck++;
  assert.ok(state.pos.z < 4, `came to ${state.pos.z.toFixed(1)}`);
  assert.ok(stuck < 15, `${stuck} slow frames`);
});

test("stairs are felt as a ramp: the eyes never drop or jolt on the way up", () => {
  const grid = make(40, 160, () => true, (x, z) => (z > 110 ? 0 : z < 50 ? 100 : Math.ceil((110 - z) / 6) * 10)); // ten 10 cm steps, 30 cm deep
  const state = { pos: { x: 1, y: 1.5, z: 7 }, yaw: 0 }, walker = createWalker({ state, grid, bounds: null, speed: 1.3 }), ground = createGround({ state, grid, eyeY: () => 1.5 });
  const rise = [];
  for (let i = 0; i < 290; i++) { walker.step(DT, W); const y = state.pos.y; ground.update(DT); rise.push((state.pos.y - y) / DT); }
  assert.ok(Math.min(...rise) > -0.01);
  assert.ok(Math.max(...rise) < 0.75, `fastest rise ${Math.max(...rise).toFixed(2)} m/s`);
  assert.ok(Math.abs(state.pos.y - 2.5) < 0.02);
});
