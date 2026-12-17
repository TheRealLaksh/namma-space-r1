// Floors that rise and fall: heights on the grid, the visitor's eyes, the route session across steps.
import test from "node:test";
import assert from "node:assert/strict";
import { NavGrid, decodeRle } from "../../viewer/src/nav/grid.js";
import { planRoute } from "../../viewer/src/nav/planner.js";
import { createGround } from "../../viewer/src/app/ground.js";
import { createGuide } from "../../viewer/src/app/guide.js";
import { gridFromAscii } from "./helpers.mjs";

/** A 4 x 1 m corridor at 0.1 m cells: flat to x = 1, six 0.15 m steps to x = 2.8, flat at 0.9 m after that. */
function stairs() {
  const grid = gridFromAscii(Array.from({ length: 10 }, () => ".".repeat(40)));
  grid.floorCm = Int16Array.from({ length: 400 }, (_, i) => Math.min(6, Math.max(0, Math.floor(((i % 40) * 0.1 - 1) / 0.3) + 1)) * 15);
  return grid;
}

test("a map without heights is flat", () => {
  const grid = gridFromAscii(["...", "..."]);
  assert.equal(grid.floorCm, null);
  assert.equal(grid.floorAt(0.1, 0.1), 0);
});

test("heights are read from the file, negative ones too", () => {
  const json = { version: 1, res: 0.1, origin: [0, 0], size: [4, 1], cells: "1:4", navigable: "1:4", floorCm: "-30:1 0:1 90:2" };
  const grid = NavGrid.fromJSON(json);
  assert.deepEqual([...grid.floorCm], [-30, 0, 90, 90]);
  assert.equal(grid.floorOfCell(0, 0), -0.3);
  assert.deepEqual([...decodeRle("300:2", 2, Int16Array)], [300, 300]);
});

test("the height is blended between cells and held at the border", () => {
  const grid = gridFromAscii([".."]);
  grid.floorCm = Int16Array.from([0, 20]);
  assert.ok(Math.abs(grid.floorAt(0.05, 0.05) - 0) < 1e-9);
  assert.ok(Math.abs(grid.floorAt(0.10, 0.05) - 0.1) < 1e-9);
  assert.ok(Math.abs(grid.floorAt(9, 9) - 0.2) < 1e-9);
});

test("eyes keep their height above the floor on a guided walk up the steps, without a jolt", () => {
  const grid = stairs();
  const state = { pos: { x: 0.35, y: 0, z: 0.5 }, yaw: 0, pitch: 0 };
  const ground = createGround({ state, grid, eyeY: () => 1.6 });
  ground.snap();
  assert.equal(state.pos.y, 1.6);
  const plan = planRoute(grid, { x: 0.35, z: 0.5 }, { x: 3.6, z: 0.5 });
  assert.ok(plan.ok);
  let arrived = false, biggest = 0;
  const guide = createGuide({ state, onArrive: () => { arrived = true; } });
  guide.start(plan.path);
  for (let i = 0; i < 1200 && !arrived; i++) {
    const before = state.pos.y;
    guide.update(1 / 60);
    ground.update(1 / 60);
    biggest = Math.max(biggest, Math.abs(state.pos.y - before));
    assert.ok(Math.abs(state.pos.y - 1.6 - grid.floorAt(state.pos.x, state.pos.z)) < 0.2);
  }
  assert.ok(arrived);
  for (let i = 0; i < 60; i++) ground.update(1 / 60);
  assert.ok(Math.abs(state.pos.y - 2.5) < 0.01);
  assert.ok(biggest < 0.04, `largest change in one frame ${biggest}`);
});

test("a cut to another level puts the visitor on its floor at once", () => {
  const grid = stairs();
  grid.floorCm = grid.floorCm.map((v) => v * 2);
  const state = { pos: { x: 0.3, y: 1.6, z: 0.5 } };
  const ground = createGround({ state, grid, eyeY: () => 1.6 });
  state.pos.x = 3.6;
  ground.update(1 / 60);
  assert.ok(Math.abs(state.pos.y - 3.4) < 1e-9);
});

test("without a map the eyes stay at eye height", () => {
  const state = { pos: { x: 0, y: 0, z: 0 } };
  createGround({ state, grid: null, eyeY: () => 1.5 }).snap();
  assert.equal(state.pos.y, 1.5);
});

test("the step-free map closes steps and keeps level floor and gentle ramps", () => {
  // 60 x 10 cells of 10 cm: level, then three 15 cm steps, a landing, and a ramp of 5 cm per metre back down beside them
  const w = 60, h = 10, floorCm = new Int16Array(w * h), ones = new Uint8Array(w * h).fill(1);
  for (let z = 0; z < h; z++) for (let x = 0; x < w; x++) floorCm[z * w + x] = x < 20 ? 0 : x < 23 ? 15 : x < 26 ? 30 : x < 40 ? 45 : 45 - Math.round((x - 40) * 0.5);
  const grid = new NavGrid({ res: 0.1, origin: [0, 0], size: [w, h], states: ones, navigable: ones, floorCm });
  const level = grid.stepFree();
  assert.equal(level.isNavigable(5, 5), true);
  assert.equal(level.isNavigable(22, 5), false);
  assert.equal(level.isNavigable(50, 5), true);
  assert.equal(planRoute(grid, { x: 0.5, z: 0.5 }, { x: 5, z: 0.5 }).ok, true);
  assert.equal(planRoute(level, { x: 0.5, z: 0.5 }, { x: 5, z: 0.5 }).ok, false);
  assert.equal(new NavGrid({ res: 0.1, origin: [0, 0], size: [w, h], states: ones, navigable: ones }).stepFree().floorCm, null);
});
