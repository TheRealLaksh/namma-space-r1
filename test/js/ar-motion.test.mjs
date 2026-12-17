import assert from "node:assert/strict";
import { test } from "node:test";
import { along, cameraQuaternion, createPedometer, turned, yawOf } from "../../viewer/src/ar/motion.js";

const near = (a, b, e = 1e-6) => assert.ok(Math.abs(Math.atan2(Math.sin(a - b), Math.cos(a - b))) < e, `${a} is not ${b}`);
const deg = (d) => (d * Math.PI) / 180;

test("an upright phone looks level, and turning it left turns the view left", () => {
  near(yawOf(cameraQuaternion(0, 90, 0)), 0);
  near(yawOf(cameraQuaternion(40, 90, 0)), deg(40));  // alpha grows counter-clockwise, like the viewer's yaw
  near(yawOf(cameraQuaternion(-100, 70, 0)), deg(-100)); // tipping it down does not change where it points
});

test("the phone on its side points the same way as upright", () => {
  // landscape with the top edge to the left: screen angle 90, gamma -90 for a level camera
  near(yawOf(cameraQuaternion(90, 0, -90, 90)), yawOf(cameraQuaternion(0, 90, 0)), 1e-6);
});

test("lining up adds a turn about the vertical only", () => {
  const q = cameraQuaternion(25, 65, 8);
  near(yawOf(turned(q, deg(50))), yawOf(q) + deg(50));
});

test("walking is counted, handling the phone is not", () => {
  let steps = 0;
  const feed = createPedometer({ onStep: () => steps++ });
  for (let t = 0; t < 3; t += 1 / 60) feed(9.81 + 0.15 * Math.sin(t * 9), t); // held still, a little shaky
  assert.equal(steps, 0);
  for (let t = 3; t < 13; t += 1 / 60) feed(9.81 + 2.4 * Math.sin(2 * Math.PI * 1.8 * t), t); // ten seconds at 1.8 steps a second
  assert.ok(steps >= 16 && steps <= 19, `${steps} steps`);
});

test("steps away from the route do not move you along it", () => {
  assert.equal(along(0.7, Math.PI), 0);
  assert.ok(Math.abs(along(0.7, 0) - 0.7) < 1e-9);
});
