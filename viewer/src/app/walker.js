// First-person movement that respects the navigation grid: walls and furniture stop you, and you slide along them.
// Without a grid it falls back to the rectangular bounds of the model.
import { clamp } from "./angles.js";

const SPRINT = 2.2;
const TURNS = [12, 25, 40, 55, 70, 84].map((d) => (d * Math.PI) / 180); // how far a blocked step may bend along a wall
const LOOK = 1.6;        // metres: how far around a blocked visitor a way on is looked for
const WORTH = 0.4;       // metres the way has to lead on, and the share of its length that has to be progress

/**
 * The short way on for someone at (x, z) who wants to go along (dx, dz) and is stopped by a corner, a door frame or a shut
 * leaf: points to walk through, or null when the map offers no way on within LOOK metres.
 * @param {import('../nav/grid.js').NavGrid} grid
 */
export function wayOn(grid, x, z, dx, dz) {
  const n = Math.round(LOOK / grid.res), size = 2 * n + 1, [cx, cz] = grid.worldToCell(x, z);
  const cost = new Float32Array(size * size).fill(Infinity), from = new Int32Array(size * size).fill(-1), start = n * size + n;
  const queue = [start];
  cost[start] = 0;
  let best = -1, bestScore = 0;
  for (let head = 0; head < queue.length; head++) {          // cells in rings; a better way to a cell queues it again
    const i = queue[head], ix = i % size, iz = (i - ix) / size;
    const on = ((ix - n) * dx + (iz - n) * dz) * grid.res, length = cost[i] * grid.res, score = on - 0.45 * length;
    if (on >= WORTH && on >= WORTH * length && score > bestScore) { best = i; bestScore = score; }
    for (let oz = -1; oz <= 1; oz++) for (let ox = -1; ox <= 1; ox++) {
      if (!ox && !oz) continue;
      const jx = ix + ox, jz = iz + oz;
      if (jx < 0 || jz < 0 || jx >= size || jz >= size || !grid.isNavigable(cx + jx - n, cz + jz - n)) continue;
      if (ox && oz && !(grid.isNavigable(cx + ix - n, cz + jz - n) && grid.isNavigable(cx + jx - n, cz + iz - n))) continue;
      const j = jz * size + jx, c = cost[i] + (ox && oz ? Math.SQRT2 : 1);
      if (c < cost[j] - 1e-4 && c * grid.res < 2.2 * LOOK) { cost[j] = c; from[j] = i; queue.push(j); }
    }
  }
  if (best < 0) return null;
  const cells = [];
  for (let i = best; i !== start && i >= 0; i = from[i]) cells.push(grid.cellCenter(cx + (i % size) - n, cz + Math.floor(i / size) - n));
  cells.reverse();
  const path = [];
  for (let at = [x, z], k = 0; k < cells.length;) {           // pull the path straight
    let far = k;
    while (far + 1 < cells.length && grid.lineOfSight(at[0], at[1], cells[far + 1][0], cells[far + 1][1])) far++;
    path.push(at = cells[far]);
    k = far + 1;
  }
  return path;
}

/**
 * @param {object} o
 * @param {{pos:{x:number,z:number}, yaw:number}} o.state the visitor, moved in place
 * @param {import('../nav/grid.js').NavGrid|null} o.grid
 * @param {number[]|null} o.bounds [minX, maxX, minZ, maxZ], only used when there is no grid
 * @param {number} o.speed metres per second
 * @param {number} [o.ease] seconds it takes to get going and to stop; 0 moves at once
 */
export function createWalker({ state, grid, bounds, speed, ease = 0 }) {
  const walkable = (x, z) => (grid ? grid.isNavigableWorld(x, z) : true);
  const box = grid ? null : bounds;                  // the map is the authority; a box would cut off parts of it
  const longestStep = grid ? grid.res / 2 : Infinity; // so a slow frame or a sprint can never hop over a thin wall

  let side = 1;                                      // the way round that worked last: keeps a slide from jittering
  let nx = 0, nz = 0;                                // where the current short move ends
  let way = null, shut = null;                       // the way round being walked; the last spot where there was none
  let vf = 0, vs = 0;                                // current speed forward and sideways, as shares of walking speed

  /** Keep to the way round that was found; false when it is used up or the visitor now wants to go elsewhere. */
  function follow(x, z, d, fx, fz) {
    if (!way || way.fx * fx + way.fz * fz < 0.94) { way = null; return false; }
    while (way.path.length && Math.hypot(way.path[0][0] - x, way.path[0][1] - z) < grid.res / 2) way.path.shift();
    if (!way.path.length) { way = null; return false; }
    const [tx, tz] = way.path[0], far = Math.hypot(tx - x, tz - z), share = Math.min(1, (d * 0.92) / far);
    nx = x + (tx - x) * share; nz = z + (tz - z) * share;
    if (grid.lineOfSight(x, z, nx, nz)) return true;
    way = null;
    return false;
  }

  /** One short move with sliding; returns false when nothing can move. */
  function substep(dx, dz) {
    const x = state.pos.x, z = state.pos.z;
    const d = Math.hypot(dx, dz), fx = dx / d, fz = dz / d;
    let free = Boolean(grid && way && follow(x, z, d, fx, fz));
    if (!free) { nx = x + dx; nz = z + dz; }
    if (box) { nx = clamp(nx, box[0], box[1]); nz = clamp(nz, box[2], box[3]); }
    // standing off the mapped floor (a start that was never mapped) must not trap the visitor
    if (grid && !free && walkable(x, z) && !grid.lineOfSight(x, z, nx, nz)) {
      const bend = () => {                                   // turn the step just enough to glide along whatever is in the way
        for (const turn of TURNS) {
          for (const hand of [side, -side]) {
            const c = Math.cos(turn), sn = Math.sin(turn) * hand;
            nx = x + (dx * c - dz * sn) * c; nz = z + (dx * sn + dz * c) * c;
            if (grid.lineOfSight(x, z, nx, nz)) { side = hand; return true; }
          }
        }
        return false;
      };
      if (!(shut && Math.hypot(shut.x - x, shut.z - z) < 0.12 && shut.fx * fx + shut.fz * fz > 0.98)) {
        const path = wayOn(grid, x, z, fx, fz);
        way = path && { path, fx, fz };
        shut = path ? null : { x, z, fx, fz };               // nothing there: do not look again until the visitor has moved or turned
        free = follow(x, z, d, fx, fz);
      }
      free ||= bend();
      if (!free) return false;
    }
    state.pos.x = nx;
    state.pos.z = nz;
    return true;
  }

  return {
    /** Advance by `dt` seconds with the given input; returns the distance moved in metres. */
    step(dt, { f, s, sprint }) {
      const pace = sprint ? SPRINT : 1, blend = ease > 0 ? 1 - Math.exp(-dt / (ease / 2)) : 1;
      vf += (f * pace - vf) * blend; vs += (s * pace - vs) * blend;
      if (!f && !s && Math.hypot(vf, vs) < 0.02) { vf = vs = 0; return 0; }
      f = vf; s = vs;
      const v = speed * dt;
      const sin = Math.sin(state.yaw), cos = Math.cos(state.yaw);
      const dx = (-sin * f + cos * s) * v, dz = (-cos * f - sin * s) * v;
      const n = Math.max(1, Math.ceil(Math.hypot(dx, dz) / longestStep));
      const x0 = state.pos.x, z0 = state.pos.z;
      for (let i = 0; i < n; i++) if (!substep(dx / n, dz / n)) break;
      return Math.hypot(state.pos.x - x0, state.pos.z - z0);
    },
    /** Forget the current speed (something else moved the visitor). */
    stop() { vf = vs = 0; way = shut = null; },
    /** Put the visitor on the main walkable area (at the start, in case the model's origin is inside a wall). */
    snap() {
      if (!grid) return;
      const { x, z } = state.pos;
      const [ix, iz] = grid.worldToCell(x, z);
      if (grid.isMainArea(ix, iz)) return;
      const reach = grid.widthM + grid.heightM + Math.hypot(x - grid.x0, z - grid.z0);
      const near = grid.nearestNavigable(x, z, reach, (cx, cz) => grid.isMainArea(cx, cz));
      if (near) [state.pos.x, state.pos.z] = grid.cellCenter(near.ix, near.iz);
    },
  };
}
