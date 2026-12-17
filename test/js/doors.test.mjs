import assert from "node:assert/strict";
import { test } from "node:test";
import { createDoorMotion } from "../../viewer/src/app/doors.js";

const run = (motion, seconds, visitor, dt = 1 / 60) => {
  const seen = [];
  for (let t = 0; t < seconds; t += dt) seen.push(motion.update(dt, visitor));
  return seen;
};
const far = { dist: 6, approach: 0, speed: 0 };

test("a door stays shut while nobody comes near", () => {
  const m = createDoorMotion({ openDeg: 95 });
  assert.ok(run(m, 3, far).every((a) => a === 0));
});

test("walking at the door opens it in about 0.9 s, before the visitor reaches the hold distance", () => {
  const m = createDoorMotion({ openDeg: 95 });
  const seen = run(m, 0.95, { dist: 2.5, approach: 0.9, speed: 1.3 });
  assert.ok(Math.abs(seen.at(-1) - 95) < 1e-9, `ends at ${seen.at(-1)}`);
  assert.ok(seen[20] > 60, "most of the swing happens early (pushed open)");
  for (let i = 1; i < seen.length; i++) assert.ok(seen[i] >= seen[i - 1] - 1e-9, "opening never goes back");
});

test("walking past (not towards) the door from outside the hold distance leaves it shut", () => {
  const m = createDoorMotion({ openDeg: 95 });
  assert.ok(run(m, 2, { dist: 2.2, approach: 0.1, speed: 1.3 }).every((a) => a === 0));
});

test("it holds open while the visitor is close, then closes over about 1.6 s with a small settle", () => {
  const m = createDoorMotion({ openDeg: 95 });
  run(m, 1, { dist: 1.0, approach: 0, speed: 0 });
  assert.equal(run(m, 3, { dist: 1.2, approach: -1, speed: 1 }).at(-1), 95);
  const closing = run(m, 2.4, { dist: 3, approach: -1, speed: 1.3 });
  assert.equal(closing.at(-1), 0);
  const shutAt = closing.findIndex((a) => a < 0.01);
  assert.ok(shutAt / 60 > 0.5 + 1.2 && shutAt / 60 < 0.5 + 1.6, `first shut after ${(shutAt / 60).toFixed(2)} s`);
  const rebound = Math.max(...closing.slice(shutAt));
  assert.ok(rebound > 0.3 && rebound < 2, `rebound ${rebound}`);
});

test("coming back while it closes reopens it from where it is", () => {
  const m = createDoorMotion({ openDeg: 90 });
  run(m, 1, { dist: 1, approach: 0, speed: 0 });
  const mid = run(m, 1.2, far).at(-1);
  assert.ok(mid > 5 && mid < 90);
  const again = run(m, 0.1, { dist: 1, approach: 1, speed: 1 });
  assert.ok(again.at(-1) > mid, "turns back open at once");
});

test("reduced motion snaps open and shut", () => {
  const m = createDoorMotion({ openDeg: 100, reducedMotion: () => true });
  assert.equal(m.update(1 / 60, { dist: 1, approach: 0, speed: 0 }), 100);
  run(m, 0.6, far);
  assert.equal(m.angle, 0);
});
