// First-person movement that respects the navigation grid: walls and furniture stop you, and you slide along them.
// Without a grid it falls back to the rectangular bounds of the model.
import { clamp } from "./angles.js";

const SPRINT = 2.2;

/**
 * @param {object} o
 * @param {{pos:{x:number,z:number}, yaw:number}} o.state the visitor, moved in place
 * @param {import('../nav/grid.js').NavGrid|null} o.grid
 * @param {number[]|null} o.bounds [minX, maxX, minZ, maxZ], only used when there is no grid
 * @param {number} o.speed metres per second
 */
export function createWalker({ state, grid, bounds, speed }) {
  const walkable = (x, z) => (grid ? grid.isNavigableWorld(x, z) : true);
  const box = grid ? null : bounds;                  // the map is the authority; a box would cut off parts of it
  const longestStep = grid ? grid.res / 2 : Infinity; // so a slow frame or a sprint can never hop over a thin wall

  /** One short move with sliding; returns false when nothing can move. */
  function substep(dx, dz) {
    const x = state.pos.x, z = state.pos.z;
    let nx = x + dx, nz = z + dz;
    if (box) { nx = clamp(nx, box[0], box[1]); nz = clamp(nz, box[2], box[3]); }
    // standing off the mapped floor (a start that was never mapped) must not trap the visitor
    if (grid && walkable(x, z) && !grid.lineOfSight(x, z, nx, nz)) {
      if (dx && grid.lineOfSight(x, z, nx, z)) nz = z;       // slide along the wall in x
      else if (dz && grid.lineOfSight(x, z, x, nz)) nx = x;  // slide along the wall in z
      else return false;
    }
    state.pos.x = nx;
    state.pos.z = nz;
    return true;
  }

  return {
    /** Advance by `dt` seconds with the given input; returns the distance moved in metres. */
    step(dt, { f, s, sprint }) {
      if (!f && !s) return 0;
      const v = speed * (sprint ? SPRINT : 1) * dt;
      const sin = Math.sin(state.yaw), cos = Math.cos(state.yaw);
      const dx = (-sin * f + cos * s) * v, dz = (-cos * f - sin * s) * v;
      const n = Math.max(1, Math.ceil(Math.hypot(dx, dz) / longestStep));
      const x0 = state.pos.x, z0 = state.pos.z;
      for (let i = 0; i < n; i++) if (!substep(dx / n, dz / n)) break;
      return Math.hypot(state.pos.x - x0, state.pos.z - z0);
    },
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
