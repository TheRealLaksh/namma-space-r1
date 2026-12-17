// Where a visitor should stand to look at a place. A POI usually sits inside furniture or on a wall, so the route
// ends on a nearby walkable cell: on the side it was looked at from, and not behind a wall.
import { FREE } from "../nav/grid.js";

const SOLID_WEIGHT = 2;     // each metre of furniture or wall between the spot and the place counts like two metres of distance
const FAR_SIDE = 2;         // extra metres for standing on the other side of the place from where it was looked at
const VIEW_FROM = 1.1;      // metres: standing closer than this to a place, it is under your nose rather than in view
const CROWDED = 2;          // each metre closer than that counts like this much distance
const BARRIER = 0.1;        // metres of solid (or of open floor behind it) that count as real rather than a speck of noise

/**
 * Solid length (blocked or never-seen cells) on the straight line from a walkable spot to the place,
 * or null when the line passes through a barrier and comes out into open space again, i.e. the place is next door.
 */
function solidBetween(grid, ax, az, tx, tz) {
  const length = Math.hypot(tx - ax, tz - az);
  const n = Math.ceil(length / (grid.res / 2));
  const ds = n ? length / n : 0;
  let solid = 0, run = 0, beyond = 0, barrier = false;
  for (let i = 1; i <= n; i++) {
    const [ix, iz] = grid.worldToCell(ax + ((tx - ax) * i) / n, az + ((tz - az) * i) / n);
    if (grid.stateAt(ix, iz) !== FREE) {
      solid += ds;
      run += ds;
      beyond = 0;
      if (run >= BARRIER - 1e-9) barrier = true;
    } else {
      run = 0;
      if (barrier && (beyond += ds) >= BARRIER - 1e-9) return null;
    }
  }
  return solid;
}

/**
 * Best standing spot for a place at (x, z): close to it but far enough to see it, on the main walkable area when
 * possible, with as little furniture or wall in between as possible. Falls back to the plain nearest walkable cell.
 *
 * @param {import('../nav/grid.js').NavGrid} grid
 * @param {number} x
 * @param {number} z
 * @param {object} [opts]
 * @param {number} [opts.radius=2.5] how far from the place the visitor may stand
 * @param {number[]|null} [opts.seenFrom] [x, z] the place was looked at from when it was tagged
 * @returns {{x:number, z:number, distance:number}|null} null when nothing walkable is within `radius` metres
 */
export function findApproach(grid, x, z, { radius = 2.5, seenFrom = null } = {}) {
  const sideX = seenFrom ? seenFrom[0] - x : 0, sideZ = seenFrom ? seenFrom[1] - z : 0;
  const [cx, cz] = grid.worldToCell(x, z);
  const rings = Math.ceil(radius / grid.res) + 1;
  let best = null, bestScore = Infinity, bestMain = false;
  for (let r = 0; r <= rings; r++) {
    if (bestMain && (r - 1) * grid.res > bestScore) break; // a farther ring cannot score better
    for (let dz = -r; dz <= r; dz++) {
      const edge = Math.abs(dz) === r;
      for (let dx = -r; dx <= r; dx += edge || r === 0 ? 1 : 2 * r) { // only the cells of this ring
        const ix = cx + dx, iz = cz + dz;
        if (!grid.isNavigable(ix, iz)) continue;
        const [px, pz] = grid.cellCenter(ix, iz);
        const distance = Math.hypot(px - x, pz - z);
        const main = grid.isMainArea(ix, iz);
        if (distance > radius || (bestMain && !main) || (main === bestMain && distance >= bestScore)) continue;
        const solid = solidBetween(grid, px, pz, x, z);
        if (solid === null) continue;
        const farSide = (px - x) * sideX + (pz - z) * sideZ < 0;
        const score = distance + SOLID_WEIGHT * solid + CROWDED * Math.max(0, VIEW_FROM - distance) + (farSide ? FAR_SIDE : 0);
        if ((main && !bestMain) || score < bestScore) { best = { x: px, z: pz, distance }; bestScore = score; bestMain = main; }
      }
    }
  }
  if (best) return best;
  const near = grid.nearestNavigable(x, z, radius);
  if (!near) return null;
  const [px, pz] = grid.cellCenter(near.ix, near.iz);
  return { x: px, z: pz, distance: near.distance };
}
