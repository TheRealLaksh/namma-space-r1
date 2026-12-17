// Measures how good the navigation is on a real venue: does every place get a valid, collision-free route?
// Usage: node scripts/nav_eval.mjs viewer/assets/nav.json viewer/assets/pois.json [docs/nav_eval.json]
import fs from "node:fs";
import { NavGrid } from "../viewer/src/nav/grid.js";
import { planRoute, polylineLength } from "../viewer/src/nav/planner.js";
import { PoiStore } from "../viewer/src/poi/store.js";

const [navPath = "viewer/assets/nav.json", poiPath = "viewer/assets/pois.json", outPath] = process.argv.slice(2);
const grid = NavGrid.fromJSON(JSON.parse(fs.readFileSync(navPath, "utf8")));
const store = new PoiStore(JSON.parse(fs.readFileSync(poiPath, "utf8")), grid);

const pct = (a, p) => { const s = [...a].sort((x, y) => x - y); return s.length ? s[Math.min(s.length - 1, Math.floor((p / 100) * s.length))] : null; };
const round = (v, d = 3) => (v === null || v === undefined ? null : Math.round(v * 10 ** d) / 10 ** d);

// 1. Every ordered pair of places that have a walkable approach point
const withApproach = store.pois.filter((p) => p.approach);
const pairs = [];
for (const a of withApproach) for (const b of withApproach) if (a !== b) pairs.push([a, b]);
const results = pairs.map(([a, b]) => {
  const r = planRoute(grid, a.approach, b.approach);
  if (!r.ok) return { from: a.id, to: b.id, ok: false, reason: r.reason };
  let blocked = 0, minClear = Infinity;
  for (const p of r.path) {
    const [ix, iz] = grid.worldToCell(p.x, p.z);
    if (!grid.isNavigable(ix, iz)) blocked++;
    else minClear = Math.min(minClear, grid.clearance[grid.index(ix, iz)]);
  }
  const straight = Math.hypot(a.approach.x - b.approach.x, a.approach.z - b.approach.z);
  return { from: a.id, to: b.id, ok: true, length: r.length, straight, detour: straight > 0.3 ? r.length / straight : 1, blockedSamples: blocked, minClearance: minClear, ms: r.stats.ms, waypoints: r.waypoints.length };
});
const ok = results.filter((r) => r.ok);

// 2. How the planned route compares with the route a person really walked: for sample pairs of walked positions,
//    the planned path must stay close to the walked one (mean distance) and not be much longer.
const walked = grid.walked.map(([x, z]) => ({ x, z }));
const agreement = [];
for (let i = 0; i + 12 < walked.length; i += 6) {
  const a = walked[i], b = walked[i + 12];
  const human = polylineLength(walked.slice(i, i + 13).map((p) => [p.x, p.z]));
  if (human < 0.6) continue;
  const r = planRoute(grid, a, b);
  if (!r.ok) { agreement.push({ ok: false }); continue; }
  const meanDist = r.path.reduce((s, p) => s + Math.min(...walked.slice(i, i + 13).map((w) => Math.hypot(w.x - p.x, w.z - p.z))), 0) / r.path.length;
  agreement.push({ ok: true, meanDist, lengthRatio: r.length / human });
}
const agree = agreement.filter((a) => a.ok);

const report = {
  venue: store.venue,
  grid: { cells: [grid.w, grid.h], res_m: grid.res, agentRadius_m: grid.agentRadius, navigable_m2: round(grid.navigable.reduce((s, v) => s + v, 0) * grid.res ** 2, 2) },
  places: { total: store.pois.length, withWalkableApproach: withApproach.length, zones: store.zones.length, approachDistance_m_max: round(Math.max(0, ...withApproach.map((p) => p.approach.distance)), 2) },
  routes: {
    pairsTried: results.length,
    found: ok.length,
    successRate: results.length ? round(ok.length / results.length) : null,
    unreachable: results.filter((r) => !r.ok).slice(0, 10),
    samplesOutsideWalkableArea: ok.reduce((s, r) => s + r.blockedSamples, 0),
    minClearance_m: round(Math.min(Infinity, ...ok.map((r) => r.minClearance)), 3),
    detourFactor_median: round(pct(ok.map((r) => r.detour), 50), 3),
    detourFactor_p95: round(pct(ok.map((r) => r.detour), 95), 3),
    planTime_ms_median: round(pct(ok.map((r) => r.ms), 50), 2),
    planTime_ms_p95: round(pct(ok.map((r) => r.ms), 95), 2),
  },
  humanAgreement: {
    segmentsTried: agreement.length,
    planned: agree.length,
    meanDistanceToWalkedPath_m_median: round(pct(agree.map((a) => a.meanDist), 50), 3),
    lengthRatio_median: round(pct(agree.map((a) => a.lengthRatio), 50), 3),
  },
};
console.log(JSON.stringify(report, null, 2));
if (outPath) { fs.writeFileSync(outPath, JSON.stringify(report, null, 2)); console.log("wrote", outPath); }
