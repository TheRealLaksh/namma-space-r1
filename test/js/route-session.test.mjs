// The route flow: choosing, guiding, following by hand and arriving.
import test from "node:test";
import assert from "node:assert/strict";
import { createCameraRig } from "../../viewer/src/app/camera-rig.js";
import { createRouteSession } from "../../viewer/src/app/route-session.js";
import { createWalker } from "../../viewer/src/app/walker.js";
import { gridFromAscii } from "./helpers.mjs";

const open = gridFromAscii(Array.from({ length: 40 }, () => ".".repeat(80)), { res: 0.1 });
const place = (name, x, z, y = 0.5) => ({ id: name, name, position: [x, y, z], approach: { x, z } });

function setup({ grid = open, x = 0.5, z = 0.5, yaw = -Math.PI / 2, reducedMotion = () => false } = {}) {
  const state = { yaw, pitch: 0, pos: { x, y: 1.4, z } };
  const log = [];
  const view = {
    show: (route, fresh) => log.push(["show", route.length, fresh]),
    progress: () => {},
    guiding: (mode) => log.push(["guiding", mode]),
    clear: () => log.push(["clear"]),
    arrived: (t) => log.push(["arrived", t.id]),
    failed: (t, reason) => log.push(["failed", t.id, reason]),
  };
  const rig = createCameraRig(state, { reducedMotion });
  const session = createRouteSession({ grid, state, rig, speed: 1.3, view, reducedMotion });
  const run = (seconds) => { for (let t = 0; t < seconds; t += 0.05) { session.update(0.05); rig.update(0.05); } };
  const count = (kind) => log.filter((e) => e[0] === kind).length;
  return { state, log, rig, session, run, count };
}

test("choosing a place you are already beside arrives at once and turns to it without snapping", () => {
  const s = setup({ yaw: 0 });
  s.session.select(place("lamp", 0.9, 0.5));
  assert.equal(s.count("arrived"), 1);
  assert.equal(s.session.route, null);
  assert.equal(s.state.yaw, 0, "the view has not jumped");
  assert.ok(s.rig.busy);
  s.run(1);
  assert.ok(Math.abs(s.state.yaw + Math.PI / 2) < 1e-6, "now facing the place");
});

test("being close through a wall is not arriving", () => {
  const rows = Array.from({ length: 30 }, (_, z) => Array.from({ length: 30 }, (_, x) => (x === 10 && z < 26 ? "#" : ".")).join(""));
  const s = setup({ grid: gridFromAscii(rows, { res: 0.1 }), x: 0.85, z: 0.5 });
  s.session.select(place("shelf", 1.25, 0.5)); // 40 cm away, but the way round is several metres
  assert.equal(s.count("arrived"), 0);
  assert.ok(s.session.route.length > 3);
  s.run(1);
  assert.equal(s.count("arrived"), 0);
});

test("walking by hand keeps the remaining distance true and arrives at the end", () => {
  const s = setup();
  s.session.select(place("tv", 6.5, 0.5));
  const start = s.session.route.length;
  const walker = createWalker({ state: s.state, grid: open, bounds: null, speed: 1.4 });
  s.rig.cancel();
  s.state.yaw = -Math.PI / 2;
  for (let i = 0; i < 40; i++) { walker.step(0.05, { f: 1, s: 0, sprint: false }); s.session.update(0.05); }
  assert.ok(s.session.route.length < start - 2, `still shows ${s.session.route.length} m of ${start}`);
  const updates = s.log.filter((e) => e[0] === "show" && !e[2]);
  assert.ok(updates.length >= 3 && updates.every((e, i) => i === 0 || e[1] < updates[i - 1][1]));
  for (let i = 0; i < 80 && s.session.route; i++) { walker.step(0.05, { f: 1, s: 0, sprint: false }); s.session.update(0.05); }
  assert.equal(s.count("arrived"), 1);
});

test("a guided walk reports guiding, arrives once and clears the route", () => {
  const s = setup();
  s.session.select(place("tv", 4.5, 0.5));
  assert.equal(s.session.guide.active, false);
  s.session.go("walk");
  assert.deepEqual(s.log.at(-1), ["guiding", "walk"]);
  s.run(8);
  assert.equal(s.count("arrived"), 1);
  assert.equal(s.session.route, null);
  assert.ok(Math.abs(s.state.pos.x - 4.5) < 0.05);
});

test("taking over stops the guide and keeps the route", () => {
  const s = setup();
  s.session.select(place("tv", 6.5, 0.5), { travel: "walk" });
  s.run(1);
  assert.equal(s.session.stop(), true);
  assert.equal(s.session.guide.active, false);
  assert.ok(s.session.route);
  assert.deepEqual(s.log.at(-1), ["guiding", null]);
  assert.equal(s.session.stop(), false);
});

test("an unreachable choice says so and drops the old route", () => {
  const rows = Array.from({ length: 20 }, () => "....................#.........");
  const s = setup({ grid: gridFromAscii(rows, { res: 0.1 }) });
  s.session.select(place("near", 1.8, 0.5));
  assert.equal(s.session.select(place("far", 2.6, 0.5)), false);
  assert.deepEqual(s.log.at(-1), ["failed", "far", "no-route"]);
  assert.equal(s.session.route, null);
});

test("with reduced motion a jump cuts straight to the place", () => {
  const s = setup({ reducedMotion: () => true });
  s.session.select(place("tv", 6.5, 0.5), { travel: "jump" });
  assert.ok(s.log.some((e) => e[0] === "guiding" && e[1] === "teleport"));
  s.session.update(0.016);
  assert.equal(s.count("arrived"), 1);
  assert.ok(Math.abs(s.state.pos.x - 6.5) < 0.05);
});
