// Holds W on the real map from many spots and headings around the stairs and doors, and reports where a visitor gets stuck.
// Usage: node scripts/walk_eval.mjs <nav.json> <pois.json> [--trace]
import fs from "node:fs";
import { createWalker } from "../viewer/src/app/walker.js";
import { NavGrid } from "../viewer/src/nav/grid.js";

const [navFile, poiFile, trace] = process.argv.slice(2);
const grid = NavGrid.fromJSON(JSON.parse(fs.readFileSync(navFile))), pois = Object.fromEntries(JSON.parse(fs.readFileSync(poiFile)).pois.map((p) => [p.id, p.position]));
const a = pois["door-a"], b = pois["door-b"], s = pois.stage, w = Math.hypot(b[0] - a[0], b[2] - a[2]), ux = (b[0] - a[0]) / w, uz = (b[2] - a[2]) / w;
let fx = -uz, fz = ux; if ((s[0] - a[0]) * fx + (s[2] - a[2]) * fz < 0) { fx = -fx; fz = -fz; }
let through = 0, tried = 0;
for (const [name, d] of [["door-a", a], ["door-b", b]]) for (const up of [true, false]) {
  const row = [];
  for (const off of [-20, -12, -6, 0, 6, 12, 20]) for (const aside of [-0.3, 0, 0.3]) {
    const q0 = up ? -4 : 1.5, sgn = up ? 1 : -1;
    const near = grid.nearestNavigable(d[0] + fx * q0 + ux * aside, d[2] + fz * q0 + uz * aside, 2), [x, z] = grid.cellCenter(near.ix, near.iz);
    const state = { pos: { x, y: 0, z }, yaw: Math.atan2(-fx * sgn, -fz * sgn) + (off * Math.PI) / 180 };
    const walker = createWalker({ state, grid, bounds: null, speed: 1.3, ease: 0.22 }), at = () => (state.pos.x - d[0]) * fx + (state.pos.z - d[2]) * fz;
    let t = 0;
    for (; t < 60 * 9 && (up ? at() < 0.9 : at() > -2.5); t++) walker.step(1 / 60, { f: 1, s: 0, sprint: false });
    const ok = up ? at() >= 0.9 : at() <= -2.5;
    tried++; through += ok;
    row.push(ok ? (t / 60).toFixed(1) : `stop ${at().toFixed(1)}`);
    if (!ok && trace) console.log(name, up, off, aside, `p ${((state.pos.x - d[0]) * ux + (state.pos.z - d[2]) * uz).toFixed(2)} q ${at().toFixed(2)}`);
  }
  console.log(name, up ? "up  " : "down", row.join("  "));
}
console.log(`${through} of ${tried} walks get through`);
