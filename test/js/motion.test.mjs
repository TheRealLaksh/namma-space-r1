// Collision, guided walking and camera turns: regressions found in review.
import test from "node:test";
import assert from "node:assert/strict";
import { createWalker } from "../../viewer/src/app/walker.js";
import { createGuide } from "../../viewer/src/app/guide.js";
import { createCameraRig } from "../../viewer/src/app/camera-rig.js";
import { pitchTowards, wrapAngle, yawTowards } from "../../viewer/src/app/angles.js";
import { planRoute } from "../../viewer/src/nav/planner.js";
import { gridFromAscii } from "./helpers.mjs";

const visitor = (x, z, yaw = 0) => ({ yaw, pitch: 0, pos: { x, y: 1.4, z } });
const floor = (w, h, res) => gridFromAscii(Array.from({ length: h }, () => ".".repeat(w)), { res });

test("a long frame while sprinting cannot hop over a thin wall", () => {
  const rows = Array.from({ length: 40 }, () => "....................#...................");
  const g = gridFromAscii(rows, { res: 0.05 });
  const s = visitor(0.9, 1.0, -Math.PI / 2); // facing +x, the wall is one 5 cm cell at x = 1.0
  const w = createWalker({ state: s, grid: g, bounds: null, speed: 1.4 });
  for (let i = 0; i < 5; i++) w.step(0.1, { f: 1, s: 0, sprint: true }); // 31 cm per frame
  assert.ok(s.pos.x < 1.0, `walked through the wall to x = ${s.pos.x}`);
  assert.ok(s.pos.x > 0.96, `stops right at the wall, x = ${s.pos.x}`);
});

test("walking cannot squeeze diagonally between two blocked cells that only touch at a corner", () => {
  const g = gridFromAscii([".#", "#."], { res: 1 });
  const s = visitor(0.99, 0.99, (-3 * Math.PI) / 4); // facing +x and +z, straight at the corner
  const w = createWalker({ state: s, grid: g, bounds: null, speed: 1.4 });
  for (let i = 0; i < 20; i++) w.step(0.05, { f: 1, s: 0, sprint: false });
  assert.ok(s.pos.x < 1 && s.pos.z < 1, `ended at ${s.pos.x}, ${s.pos.z}`);
});

test("with a navigation grid the model bounds do not cut off walkable floor", () => {
  const s = visitor(0.5, 0.5, -Math.PI / 2);
  const w = createWalker({ state: s, grid: floor(60, 10, 0.1), bounds: [0, 1, 0, 1], speed: 1.4 });
  for (let i = 0; i < 60; i++) w.step(0.05, { f: 1, s: 0, sprint: false });
  assert.ok(s.pos.x > 4, `stopped at x = ${s.pos.x}`);
});

test("snap leaves a stray walkable pocket for the main floor, however far away it is", () => {
  const rows = Array.from({ length: 10 }, (_, z) => (z === 0 ? ".#" : "##") + "#".repeat(78) + ".".repeat(40));
  const g = gridFromAscii(rows, { res: 0.2 });
  const s = visitor(0.1, 0.1);
  createWalker({ state: s, grid: g, bounds: null, speed: 1.4 }).snap();
  assert.ok(s.pos.x >= 16, `snapped to x = ${s.pos.x}`);
});

test("the guide turns the short way after the visitor has spun round many times", () => {
  const g = floor(60, 60, 0.1);
  const r = planRoute(g, { x: 3, z: 5 }, { x: 3, z: 1 }); // straight towards -z, which is yaw 0
  const s = visitor(3, 5, 12 * Math.PI + 0.4);
  const guide = createGuide({ state: s });
  guide.start(r.path);
  let turned = 0, last = s.yaw;
  for (let i = 0; i < 40; i++) { guide.update(0.05); turned += Math.abs(s.yaw - last); last = s.yaw; }
  assert.ok(turned < 0.5, `turned ${turned} rad for a 0.4 rad error`);
  assert.ok(Math.abs(s.yaw - 12 * Math.PI) < 0.1);
});

test("the guide eases from where the visitor stands, holds walking pace and eases to a stop", () => {
  const s = visitor(1, 1, -Math.PI / 2);
  const guide = createGuide({ state: s });
  guide.start([{ x: 2, z: 1 }, { x: 4, z: 1 }], { mode: "walk", speed: 1.3 }); // the path starts a metre away
  guide.update(0.05);
  assert.ok(Math.hypot(s.pos.x - 1, s.pos.z - 1) < 0.02, `jumped to x = ${s.pos.x}`);
  let top = 0, last = 0, prev = s.pos.x;
  for (let i = 0; i < 200 && guide.active; i++) { guide.update(0.05); last = (s.pos.x - prev) / 0.05; top = Math.max(top, last); prev = s.pos.x; }
  assert.ok(top <= 1.3 + 1e-6 && top > 1.2, `top speed ${top}`);
  assert.ok(last < 0.8, `still doing ${last} m/s on the last frame`);
  assert.ok(Math.abs(s.pos.x - 4) < 1e-3);
});

test("a glide never leaves the planned path", () => {
  const rows = Array.from({ length: 40 }, (_, z) => Array.from({ length: 60 }, (_, x) => (x === 30 && (z < 18 || z > 22) ? "#" : ".")).join(""));
  const g = gridFromAscii(rows, { res: 0.1 });
  const r = planRoute(g, { x: 1, z: 0.5 }, { x: 5, z: 0.5 });
  const s = visitor(1, 0.5);
  const guide = createGuide({ state: s });
  guide.start(r.path, { mode: "jump" });
  while (guide.active) { guide.update(0.04); assert.ok(g.isNavigableWorld(s.pos.x, s.pos.z), `inside a wall at ${s.pos.x}, ${s.pos.z}`); }
});

test("teleport mode ends in one frame, and a manual look holds the steering off", () => {
  const s = visitor(0, 0);
  let arrived = false;
  const guide = createGuide({ state: s, onArrive: () => { arrived = true; } });
  guide.start([{ x: 0, z: 0 }, { x: 4, z: 0 }], { mode: "teleport" });
  guide.update(0.016);
  assert.ok(arrived && s.pos.x === 4);

  const t = visitor(0, 0);
  const walk = createGuide({ state: t });
  walk.start([{ x: 0, z: 0 }, { x: 4, z: 0 }]);
  walk.holdSteering(1);
  for (let i = 0; i < 10; i++) walk.update(0.05);
  assert.equal(t.yaw, 0);
  assert.ok(t.pos.x > 0, "the walk goes on while the visitor looks around");
});

test("camera turns are eased, take the short way and can be taken over", () => {
  const s = { yaw: 7 * Math.PI, pitch: 0 };
  const rig = createCameraRig(s);
  rig.lookTo({ yaw: -Math.PI + 0.5, pitch: -0.5 }, 0.8);
  assert.equal(s.yaw, 7 * Math.PI, "nothing snaps");
  for (let i = 0; i < 20; i++) rig.update(0.05);
  assert.ok(!rig.busy && Math.abs(s.yaw - (7 * Math.PI + 0.5)) < 1e-9 && Math.abs(s.pitch + 0.5) < 1e-9);
  rig.lookTo({ yaw: 0, pitch: 0 });
  rig.update(0.1);
  rig.cancel();
  const held = s.yaw;
  rig.update(0.5);
  assert.equal(s.yaw, held);
  const instant = createCameraRig(s, { reducedMotion: () => true });
  instant.lookTo({ yaw: held + 1, pitch: 0.2 });
  assert.ok(!instant.busy && Math.abs(s.yaw - held - 1) < 1e-9);
});

test("angle helpers", () => {
  assert.ok(Math.abs(wrapAngle(-20) - (-20 + 6 * Math.PI)) < 1e-9);
  assert.ok(Math.abs(yawTowards(0, 0, 0, -1)) < 1e-9);
  assert.ok(Math.abs(yawTowards(0, 0, -1, 0) - Math.PI / 2) < 1e-9);
  assert.equal(pitchTowards(1.4, 0, 0.1), -0.45);
});
