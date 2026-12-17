import assert from "node:assert/strict";
import { test } from "node:test";
import { planCells, surveyedCells } from "../../viewer/src/ui/map-projection.js";

/** A 40 x 40 grid of 0.1 m cells: a 2 x 2 m floor, and a lone speck of free floor far away. */
function grid() {
  const w = 40, h = 40, navigable = new Uint8Array(w * h), states = new Uint8Array(w * h);
  for (let z = 5; z < 25; z++) for (let x = 5; x < 25; x++) navigable[z * w + x] = states[z * w + x] = 1;
  navigable[38 * w + 38] = states[38 * w + 38] = 1;
  return { w, h, res: 0.1, navigable, states };
}

test("the plan keeps the floor and what stands right beside it, and drops specks", () => {
  const g = grid(), plan = planCells(g, { margin: 0.3 });
  assert.equal(plan[10 * g.w + 10], 1);
  assert.equal(plan[10 * g.w + 2], 1, "a wall 0.3 m from the floor is drawn");
  assert.equal(plan[10 * g.w + 1], 0, "anything further away is not");
  assert.equal(plan[38 * g.w + 38], 0, "a speck nobody can stand on is not");
  assert.deepEqual(surveyedCells(g, plan), [2, 2, 27, 27]);
});

test("a grid with nothing walkable has no plan", () => {
  assert.equal(planCells({ ...grid(), navigable: new Uint8Array(1600) }), null);
});
