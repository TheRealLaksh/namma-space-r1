import assert from "node:assert/strict";
import { test } from "node:test";
import { createTour } from "../../viewer/src/app/tour.js";

function rig({ reachable = () => true } = {}) {
  const places = { a: { id: "a", name: "A" }, b: { id: "b", name: "B" }, c: { id: "c", name: "C" } };
  const log = { walks: [], halts: 0, view: null, turned: 0 };
  const tour = createTour({
    stops: [{ id: "a", caption: "first", hold: 2 }, { id: "gone", caption: "not in this venue" }, { id: "b", caption: "second", hold: 3 }, { id: "c", caption: "third" }],
    lookup: (id) => places[id] ?? null,
    walkTo: (t) => { log.walks.push(t.id); return reachable(t.id); },
    halt: () => { log.halts++; }, drift: (a) => { log.turned += a; }, show: (v) => { log.view = v; },
  });
  return { tour, log, places };
}

test("walks, waits at the stop, then goes on by itself", () => {
  const { tour, log, places } = rig();
  tour.start();
  assert.equal(log.view.phase, "walking");
  assert.equal(log.view.count, 3); // the unknown place is left out
  assert.equal(tour.arrived(places.b), false); // some other arrival is not ours
  assert.equal(tour.arrived(places.a), true);
  tour.update(1.9);
  assert.equal(log.view.index, 0);
  assert.ok(log.turned > 0);
  tour.update(0.2);
  assert.deepEqual(log.walks, ["a", "b"]);
});

test("pausing while walking stops, and continuing walks to the same stop again", () => {
  const { tour, log } = rig();
  tour.start();
  assert.equal(tour.pause(), true);
  assert.equal(log.halts, 1);
  tour.update(60);
  assert.deepEqual(log.walks, ["a"]);
  tour.resume();
  assert.deepEqual(log.walks, ["a", "a"]);
});

test("pausing at a stop keeps the time that is left", () => {
  const { tour, log, places } = rig();
  tour.start();
  tour.arrived(places.a);
  tour.update(1.5);
  tour.pause();
  tour.update(60);
  tour.resume();
  tour.update(0.4);
  assert.equal(log.view.index, 0);
  tour.update(0.2);
  assert.equal(log.view.index, 1);
});

test("a stop without a way there is told from where you stand, and the tour ends after the last one", () => {
  const { tour, log, places } = rig({ reachable: (id) => id !== "b" });
  tour.start();
  tour.arrived(places.a);
  tour.next();
  assert.equal(log.view.phase, "holding");
  tour.next();
  tour.arrived(places.c);
  tour.next();
  assert.equal(tour.running, false);
  assert.equal(log.view, null);
});

test("a stop can turn the view to another place, once", () => {
  const places = { a: { id: "a", name: "A" }, far: { id: "far", name: "Far" } }, faced = [];
  const tour = createTour({ stops: [{ id: "a", caption: "", hold: 9, look: "far" }], lookup: (id) => places[id] ?? null, walkTo: () => true, halt() {}, face: (t) => faced.push(t.id), show() {} });
  tour.start();
  tour.arrived(places.a);
  for (let i = 0; i < 8; i++) tour.update(1);
  assert.deepEqual(faced, ["far"]);
});
