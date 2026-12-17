import test from "node:test";
import assert from "node:assert/strict";
import { arrivalSide, createAnnouncer, eta, maneuver, metres, routeLandmarks, sideOf, spokenMetres, turnsAlong } from "../../viewer/src/ar/guidance.js";
import { cumulativeLength } from "../../viewer/src/nav/planner.js";

// walking towards -z (the viewer's "forward"): +x is on the right
const straight = Array.from({ length: 21 }, (_, i) => ({ x: 0, z: -i }));

test("sides: +x is right when walking towards -z, -x is left, straight on is ahead", () => {
  const a = { x: 0, z: 0 }, b = { x: 0, z: -1 };
  assert.equal(sideOf(a, b, { x: 1, z: -2 }), "right");
  assert.equal(sideOf(a, b, { x: -1, z: -2 }), "left");
  assert.equal(sideOf(a, b, { x: 0.1, z: -3 }), "ahead");
});

test("landmarks: only places beside the way, in walking order, with their side", () => {
  const cum = cumulativeLength(straight);
  const places = [
    { id: "bins", name: "Waste bins", position: [1, 0.6, -12] },
    { id: "far", name: "Far away", position: [6, 1, -8] },
    { id: "counter", name: "Counter", position: [-1.2, 0.4, -5] },
    { id: "start", name: "Start", position: [0.5, 1, -0.5] },
  ];
  const l = routeLandmarks(straight, cum, places, { exclude: ["start"] });
  assert.deepEqual(l.map((p) => [p.id, p.side, Math.round(p.at)]), [["counter", "left", 5], ["bins", "right", 12]]);
});

test("the destination's side at the end of the route", () => {
  assert.equal(arrivalSide(straight, [-1, 1.5, -20]), "left");
  assert.equal(arrivalSide(straight, [1, 1.5, -20]), "right");
  assert.equal(arrivalSide(straight, [0, 1.5, -21]), "ahead");
});

test("distances and times read naturally", () => {
  assert.equal(metres(16.06), "16 m");
  assert.equal(metres(4.3), "4.5 m");
  assert.equal(metres(0.42), "40 cm");
  assert.equal(spokenMetres(1.2), "1 metre");
  assert.equal(spokenMetres(16.06), "16 metres");
  assert.equal(eta(16), "about 13 s");
  assert.equal(eta(150), "about 2 min");
});

const turnAround = { length: 16, steps: [{ type: "turn-left", degrees: 151 }, { type: "walk", metres: 16 }, { type: "arrive" }], destination: "Ladies toilet", side: "left" };
const withTurn = { length: 20, steps: [{ type: "walk", metres: 12 }, { type: "turn-right", degrees: 90 }, { type: "walk", metres: 8 }, { type: "arrive" }], destination: "Stage", side: "ahead" };

test("next move: turn around first, then straight, then the destination's side", () => {
  assert.equal(maneuver(turnAround, 0, 2.6).title, "Turn around");
  assert.equal(maneuver(turnAround, 0, 1.2).title, "Turn around");
  assert.equal(maneuver(turnAround, 0, 1.2).detail, "then go straight for 16 m");
  assert.equal(maneuver(turnAround, 3, 0.1).title, "Go straight for 13 m");
  assert.equal(maneuver(turnAround, 12, 0.1).title, "Ladies toilet on your left");
  assert.equal(maneuver(turnAround, 12, 0.1).icon, "turn-left");
  assert.ok(Math.abs(maneuver(turnAround, 8, 0).progress - 0.5) < 1e-9);
  assert.equal(maneuver(turnAround, 8, 0).detail, "Ladies toilet · about 7 s");
});

test("next move: a turn counts down and then says now", () => {
  assert.deepEqual(turnsAlong(withTurn.steps), [{ at: 12, side: "right", degrees: 90 }]);
  assert.equal(maneuver(withTurn, 4, 0).title, "Turn right in 8 m");
  assert.equal(maneuver(withTurn, 10.5, 0).title, "Turn right now");
  assert.equal(maneuver(withTurn, 13, 0).title, "Go straight for 7 m");
  assert.equal(maneuver(withTurn, 16, 0).title, "Stage ahead, 4 m");
});

test("the voice says each thing once, at the right moment", () => {
  const say = createAnnouncer({ ...turnAround, landmarks: [{ id: "bins", name: "Waste bins", side: "right", at: 11 }] });
  assert.deepEqual(say.update(0, 2.6, 0), ["Turn around, then go straight for 16 metres to the Ladies toilet."]);
  assert.deepEqual(say.update(0.2, 0.1, 1), []);
  assert.deepEqual(say.update(8.1, 0.1, 9), ["Waste bins on your right.", "Halfway. 8 metres to go."]);
  assert.deepEqual(say.update(8.5, 0.1, 10), []);
  assert.deepEqual(say.update(11.5, 0.1, 13), ["In 5 metres, the Ladies toilet is on your left."]);
  assert.deepEqual(say.arrived(), ["You have arrived. The Ladies toilet is on your left."]);
  assert.deepEqual(say.arrived(), []);
});

test("the voice warns about walking the wrong way only after a moment, and not again at once", () => {
  const say = createAnnouncer(withTurn);
  say.update(0, 0, 0);
  assert.deepEqual(say.update(3, 3, 10), []);
  assert.deepEqual(say.update(3, 3, 12.5), ["Wrong way. Turn around."]);
  assert.deepEqual(say.update(3, 3, 14), []);
  assert.deepEqual(say.update(5, 0, 15), ["In 7 metres, turn right."]);
  assert.deepEqual(say.update(10.5, 0, 20), ["Turn right now."]);
});
