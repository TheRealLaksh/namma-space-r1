import test from "node:test";
import assert from "node:assert/strict";
import { planRoute, createRouter, pullString, polylineLength, describeRoute } from "../../viewer/src/nav/planner.js";
import { gridFromAscii, rng } from "./helpers.mjs";

const open = (w, h) => gridFromAscii(Array.from({ length: h }, () => ".".repeat(w)), { res: 0.1 });

test("open floor: the route is close to the straight line", () => {
  const g = open(60, 60);
  const r = planRoute(g, { x: 0.55, z: 0.55 }, { x: 5.45, z: 4.55 });
  assert.equal(r.ok, true);
  const straight = Math.hypot(4.9, 4.0);
  assert.ok(r.length >= straight - 1e-6 && r.length < straight * 1.02, `length ${r.length} vs ${straight}`);
});

test("a wall with a door: the route goes through the door", () => {
  const rows = Array.from({ length: 40 }, () => ".".repeat(60));
  for (let z = 0; z < 40; z++) if (z < 18 || z > 22) rows[z] = rows[z].slice(0, 30) + "#" + rows[z].slice(31); // wall at x = 30, door at z 18..22
  const g = gridFromAscii(rows, { res: 0.1 });
  const r = planRoute(g, { x: 1, z: 3 }, { x: 5, z: 1 });
  assert.equal(r.ok, true);
  const crossing = r.path.find((p) => Math.abs(p.x - 3.05) < 0.06);
  assert.ok(crossing && crossing.z > 1.7 && crossing.z < 2.3, "the route must cross x = 3 inside the doorway");
  r.path.forEach((p) => assert.ok(g.isNavigableWorld(p.x, p.z), `path leaves walkable space at ${p.x}, ${p.z}`));
});

test("a sealed wall gives no route", () => {
  const rows = Array.from({ length: 10 }, () => "....#....");
  const r = planRoute(gridFromAscii(rows, { res: 0.1 }), { x: 0.1, z: 0.5 }, { x: 0.8, z: 0.5 });
  assert.equal(r.ok, false);
  assert.equal(r.reason, "no-route");
});

test("a start inside furniture is moved to the nearest walkable cell, a far one is rejected", () => {
  const g = gridFromAscii(["........", "..####..", "..####..", "........"], { res: 0.5 });
  const near = planRoute(g, { x: 1.75, z: 1.25 }, { x: 3.75, z: 0.25 });
  assert.equal(near.ok, true);
  assert.ok(near.snappedStart > 0);
  const far = planRoute(gridFromAscii(["##########"], { res: 1 }), { x: 5, z: 0.5 }, { x: 6, z: 0.5 });
  assert.equal(far.ok, false);
  assert.equal(far.reason, "start-not-walkable");
});

test("with comfort off, the grid cost equals plain Dijkstra on random maps", () => {
  const rand = rng(7);
  let compared = 0;
  for (let trial = 0; trial < 16; trial++) {
    const w = 30, h = 30;
    const rows = Array.from({ length: h }, () => Array.from({ length: w }, () => (rand() < 0.22 ? "#" : ".")).join(""));
    const g = gridFromAscii(rows, { res: 1 });
    const free = [];
    for (let z = 0; z < h; z++) for (let x = 0; x < w; x++) if (g.isNavigable(x, z)) free.push([x, z]);
    const a = free[Math.floor(rand() * free.length)], b = free[Math.floor(rand() * free.length)];
    const reference = dijkstra(g, a, b);
    const r = planRoute(g, { x: a[0] + 0.5, z: a[1] + 0.5 }, { x: b[0] + 0.5, z: b[1] + 0.5 }, { comfort: 0 });
    if (reference === Infinity) { assert.equal(r.ok, false); continue; }
    assert.equal(r.ok, true);
    assert.ok(Math.abs(r.gridLength - reference) < 1e-6, `trial ${trial}: ${r.gridLength} vs ${reference}`);
    compared++;
  }
  assert.ok(compared >= 8, "too few reachable pairs were compared");
});

test("string pulling never lengthens the route and keeps every segment clear", () => {
  const rows = Array.from({ length: 30 }, (_, z) => (z % 10 === 5 ? "..".padEnd(27, "#") + "..." : ".".repeat(30)));
  const g = gridFromAscii(rows, { res: 0.2 });
  const r = planRoute(g, { x: 0.3, z: 0.3 }, { x: 5.7, z: 5.7 }, { comfort: 0 });
  assert.equal(r.ok, true);
  const pts = r.waypoints.map((p) => [p.x, p.z]);
  assert.ok(polylineLength(pts) <= r.gridLength + 1e-6);
  for (let i = 1; i < pts.length; i++) assert.ok(g.lineOfSight(...pts[i - 1], ...pts[i]));
  assert.deepEqual(pullString(g, [[0.3, 0.3]]), [[0.3, 0.3]]);
});

test("comfort cost keeps the route off the walls without breaking validity", () => {
  const g = gridFromAscii(Array.from({ length: 30 }, (_, z) => (z === 0 || z === 29 ? "#".repeat(60) : ".".repeat(60))), { res: 0.1 });
  const hug = planRoute(g, { x: 0.3, z: 1.5 }, { x: 5.7, z: 1.5 }, { comfort: 0 });
  const calm = planRoute(g, { x: 0.3, z: 1.5 }, { x: 5.7, z: 1.5 });
  assert.ok(hug.ok && calm.ok);
  const minClear = (r) => Math.min(...r.path.map((p) => { const [ix, iz] = g.worldToCell(p.x, p.z); return g.clearance[g.index(ix, iz)]; }));
  assert.ok(minClear(calm) >= minClear(hug) - 1e-6);
});

test("a 600 x 600 grid is planned in well under half a second", () => {
  const g = open(600, 600);
  const r = planRoute(g, { x: 1, z: 1 }, { x: 58, z: 58 });
  assert.equal(r.ok, true);
  assert.ok(r.stats.ms < 500, `took ${r.stats.ms} ms`);
});

test("describeRoute turns headings into walk / turn / arrive steps", () => {
  const steps = describeRoute([{ x: 0, z: 0 }, { x: 0, z: -4 }, { x: 3, z: -4 }], 0);
  assert.deepEqual(steps.map((s) => s.type), ["walk", "turn-right", "walk", "arrive"]);
  assert.ok(Math.abs(steps[0].metres - 4) < 1e-9 && steps[1].degrees === 90);
});

// ---- regressions found in review ----

test("start and goal in the same cell still give a route with two ends", () => {
  const r = planRoute(open(10, 10), { x: 0.51, z: 0.51 }, { x: 0.58, z: 0.57 });
  assert.equal(r.ok, true);
  assert.deepEqual([r.path[0], r.path[r.path.length - 1]], [{ x: 0.51, z: 0.51 }, { x: 0.58, z: 0.57 }]);
  assert.ok(Math.abs(r.length - Math.hypot(0.07, 0.06)) < 1e-9);
});

test("straightening a route does not drag it back against the walls", () => {
  // a pillar sits just beside the straight line between start and goal
  const rows = Array.from({ length: 60 }, (_, z) => Array.from({ length: 80 }, (_, x) => (x >= 36 && x < 44 && z >= 31 && z < 45 ? "#" : ".")).join(""));
  const g = gridFromAscii(rows, { res: 0.05 });
  const r = planRoute(g, { x: 0.5, z: 1.5 }, { x: 3.5, z: 1.5 });
  assert.equal(r.ok, true);
  const closest = Math.min(...r.path.map((p) => { const [ix, iz] = g.worldToCell(p.x, p.z); return g.clearance[g.index(ix, iz)]; }));
  assert.ok(closest >= 0.15 - 1e-6, `passes ${closest} m from the pillar`);
});

test("a router gives the same routes as planRoute, from one search", () => {
  const rows = Array.from({ length: 40 }, (_, z) => Array.from({ length: 60 }, (_, x) => ((x === 30 && (z < 18 || z > 22)) || x === 50 ? "#" : ".")).join(""));
  const g = gridFromAscii(rows, { res: 0.1 });
  const router = createRouter(g, { x: 1, z: 3 });
  for (const to of [{ x: 4.5, z: 1 }, { x: 2, z: 0.5 }, { x: 4.9, z: 3.5 }]) {
    const a = router.routeTo(to), b = planRoute(g, { x: 1, z: 3 }, to);
    assert.equal(a.ok, true);
    assert.ok(Math.abs(a.length - b.length) < 0.05, `${a.length} vs ${b.length}`);
  }
  assert.equal(router.routeTo({ x: 5.7, z: 2 }).reason, "no-route"); // behind the sealed wall
});

test("a bend made of gentle corners is still announced as a turn", () => {
  const pts = [{ x: 0, z: 0 }];
  for (let i = 0; i < 5; i++) { // five legs, each 22 degrees further to the right
    const last = pts[pts.length - 1], heading = (i * 22 * Math.PI) / 180;
    pts.push({ x: last.x + Math.sin(heading), z: last.z - Math.cos(heading) });
  }
  assert.equal(describeRoute(pts, 0).filter((s) => s.type === "turn-right").length, 2);
});

test("a few centimetres after the last turn are folded into the walk before it", () => {
  const steps = describeRoute([{ x: 0, z: 0 }, { x: 0, z: -3 }, { x: 0.2, z: -3 }], 0);
  assert.deepEqual(steps.map((s) => s.type), ["walk", "arrive"]);
  assert.ok(Math.abs(steps[0].metres - 3.2) < 1e-9);
});

/** Reference shortest path (8-connected, no corner cutting) used to check A*. */
function dijkstra(g, a, b) {
  const dist = new Map([[a.join(), 0]]);
  const todo = [[0, a]];
  while (todo.length) {
    todo.sort((p, q) => p[0] - q[0]);
    const [d, [x, z]] = todo.shift();
    if (x === b[0] && z === b[1]) return d;
    if (d > dist.get([x, z].join())) continue;
    for (const [dx, dz] of [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [1, -1], [-1, 1], [-1, -1]]) {
      const nx = x + dx, nz = z + dz;
      if (!g.isNavigable(nx, nz)) continue;
      if (dx && dz && !(g.isNavigable(x + dx, z) && g.isNavigable(x, z + dz))) continue;
      const nd = d + (dx && dz ? Math.SQRT2 : 1);
      if (nd < (dist.get([nx, nz].join()) ?? Infinity)) { dist.set([nx, nz].join(), nd); todo.push([nd, [nx, nz]]); }
    }
  }
  return Infinity;
}

test("trace: the cells A* closed, in order, start first and goal last, and the grid path", () => {
  const g = open(40, 40);
  const r = planRoute(g, { x: 0.55, z: 0.55 }, { x: 3.45, z: 2.55 }, { trace: true });
  assert.equal(r.ok, true);
  const { order, cells } = r.trace;
  assert.equal(order.length, r.stats.expanded);
  assert.equal(order[0], cells[0]);
  assert.equal(order[order.length - 1], cells[cells.length - 1]);
  assert.equal(new Set(order).size, order.length, "each cell is closed once");
  assert.equal(planRoute(g, { x: 0.55, z: 0.55 }, { x: 3.45, z: 2.55 }).trace, undefined, "no trace unless asked");
});
