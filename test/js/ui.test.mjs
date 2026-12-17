// The pure parts of the interface: wording, map projection, pixel ratio, room name and walking distances.
import test from "node:test";
import assert from "node:assert/strict";
import { pickPixelRatio } from "../../viewer/src/app/pixel-ratio.js";
import { createWalkingDistances } from "../../viewer/src/app/walking-distances.js";
import { planRoute, describeRoute } from "../../viewer/src/nav/planner.js";
import { PoiStore } from "../../viewer/src/poi/store.js";
import { currentStep, describeStep, formatDistance, formatTime } from "../../viewer/src/ui/format.js";
import { createProjection, surveyedCells } from "../../viewer/src/ui/map-projection.js";
import { createRoomTracker } from "../../viewer/src/ui/room-tracker.js";
import { gridFromAscii } from "./helpers.mjs";

test("distances and times read naturally", () => {
  assert.equal(formatDistance(3.44), "3.4 m");
  assert.equal(formatDistance(9.97), "10 m");
  assert.equal(formatTime(0.2), "1 s");
  assert.equal(formatTime(119.7), "2 min 0 s");
});

test("route instructions name the turn and the destination", () => {
  assert.deepEqual(describeStep({ type: "turn-left", degrees: 45 }), { icon: "turn-left", text: "Bear left" });
  assert.equal(describeStep({ type: "turn-right", degrees: 90 }).text, "Turn right");
  assert.equal(describeStep({ type: "turn-right", degrees: 170 }).text, "Turn around");
  assert.equal(describeStep({ type: "arrive" }, "Desk").text, "Arrive at Desk");
});

test("the current instruction follows the distance walked", () => {
  const steps = describeRoute([{ x: 0, z: 0 }, { x: 0, z: -4 }, { x: 3, z: -4 }], 0); // walk, turn, walk, arrive
  assert.equal(currentStep(steps, 0), 0);
  assert.equal(currentStep(steps, 3.9), 0);
  assert.equal(currentStep(steps, 4.1), 2);
  assert.equal(currentStep(steps, 7), 3);
});

test("the map fits the surveyed area and converts both ways", () => {
  const rows = Array.from({ length: 50 }, (_, z) => Array.from({ length: 80 }, (_, x) => (x >= 10 && x < 70 && z >= 20 && z < 40 ? "." : " ")).join(""));
  const g = gridFromAscii(rows, { res: 0.1, origin: [-2, 1] });
  assert.deepEqual(surveyedCells(g), [10, 20, 69, 39]);
  const view = createProjection(g, { width: 240, pad: 10 });
  assert.ok(view.height >= 240 * 0.62 - 1 && view.height <= 240 * 1.15 + 1);
  for (const [x, z] of [[-1, 3], [5, 5], [0.3, 4.2]]) {
    assert.ok(Math.abs(view.worldX(view.px(x)) - x) < 1e-9 && Math.abs(view.worldZ(view.py(z)) - z) < 1e-9);
    assert.ok(view.px(x) >= 9.9 && view.px(x) <= 230.1 && view.py(z) >= 0 && view.py(z) <= view.height);
  }
  assert.ok(view.py(3) < view.py(5), "north (-z) is up");
});

test("a grid that was never surveyed still has a map", () => {
  const g = gridFromAscii(["    ", "    "], { res: 1 });
  assert.deepEqual(surveyedCells(g), [0, 0, 3, 1]);
});

test("the pixel ratio caps huge canvases but never blurs below the CSS size", () => {
  assert.equal(pickPixelRatio({ dpr: 1, width: 1920, height: 1080 }), 1);
  assert.equal(pickPixelRatio({ dpr: 1.25, width: 1536, height: 864 }), 1.25);
  assert.equal(pickPixelRatio({ dpr: 1, width: 3840, height: 2160 }), 1);
  const retina = pickPixelRatio({ dpr: 2, width: 2560, height: 1440 });
  assert.ok(retina > 1 && retina < 1.2, `${retina}`);
  assert.equal(pickPixelRatio({ dpr: 3, width: 390, height: 844, coarse: true }), 2);
  assert.equal(pickPixelRatio({ dpr: 0.8, width: 1000, height: 700 }), 0.8);
});

const floor = gridFromAscii(Array.from({ length: 30 }, (_, z) => Array.from({ length: 60 }, (_, x) => (x === 30 && z < 24 ? "#" : ".")).join("")), { res: 0.1 });
const places = () => new PoiStore({
  version: 1,
  zones: [{ id: "west", name: "West", polygon: [[0, 0], [3, 0], [3, 3], [0, 3]] }, { id: "east", name: "East", polygon: [[3.5, 0], [6, 0], [6, 3], [3.5, 3]] }],
  pois: [{ id: "a", name: "A", position: [4.5, 0.5, 0.5] }],
}, floor);

test("the room name changes on entering a room, not in the gap between two", () => {
  const el = { textContent: "" };
  const store = places();
  const room = createRoomTracker({ store, el, fallback: "Map" });
  room.update(3.2, 2.8);
  assert.equal(el.textContent, "Map");
  room.update(1, 1);
  assert.equal(el.textContent, "West");
  room.update(3.2, 2.8);
  assert.equal(el.textContent, "West");
  room.update(5, 1);
  assert.equal(el.textContent, "East");
  store.removeZone("east");
  room.update(5, 1);
  assert.equal(el.textContent, "Map");
});

test("walking distances go round walls and are refreshed when you move", () => {
  const at = { x: 1.5, z: 0.5 };
  const store = places();
  const walk = createWalkingDistances({ grid: floor, lookup: (id) => store.get(id), where: () => at });
  const first = walk.current()("a");
  assert.ok(first > 4.5, `${first} m, the straight line is 3 m`);
  assert.ok(Math.abs(first - planRoute(floor, at, store.get("a").approach).length) < 0.05);
  at.x = 5; at.z = 0.5;
  assert.ok(walk.current()("a") < 1);
  assert.equal(walk.current()("nothing"), null);
});
