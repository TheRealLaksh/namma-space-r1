// Fits the surveyed part of the navigation grid into a map of a given width. Pure geometry.
import { UNKNOWN } from "../nav/grid.js";

/**
 * The cells worth drawing on a plan: floor people can reach, and whatever stands within `margin` metres of it (walls,
 * seats, furniture). Specks seen through windows and scraps behind walls are left out. Null when nothing is walkable.
 */
export function planCells(grid, { margin = 0.4, smallest = 1 } = {}) {
  const { w, h, navigable } = grid, n = w * h;
  if (!navigable) return null;
  const reach = Math.max(1, Math.round(margin / grid.res)), far = reach + 1;
  const near = new Uint8Array(n).fill(far), seen = new Uint8Array(n), queue = [];
  for (let s = 0; s < n; s++) {
    if (!navigable[s] || seen[s]) continue;
    const part = [s];
    seen[s] = 1;
    for (let k = 0; k < part.length; k++) {
      const i = part[k], x = i % w;
      for (const j of [x > 0 ? i - 1 : -1, x < w - 1 ? i + 1 : -1, i - w, i + w]) if (j >= 0 && j < n && navigable[j] && !seen[j]) { seen[j] = 1; part.push(j); }
    }
    if (part.length * grid.res * grid.res >= smallest) for (const i of part) { near[i] = 0; queue.push(i); }
  }
  if (!queue.length) return null;
  for (let k = 0; k < queue.length; k++) {
    const i = queue[k], x = i % w, d = near[i] + 1;
    if (d > reach) continue;
    for (const j of [x > 0 ? i - 1 : -1, x < w - 1 ? i + 1 : -1, i - w, i + w]) if (j >= 0 && j < n && near[j] > d) { near[j] = d; queue.push(j); }
  }
  return near.map((d) => (d <= reach ? 1 : 0));
}

/** Cell rectangle [x0, z0, x1, z1] (inclusive) around every cell that was ever seen (or marked in `mask`); the whole grid if none was. */
export function surveyedCells(grid, mask = null) {
  let x0 = grid.w, z0 = grid.h, x1 = -1, z1 = -1;
  for (let z = 0; z < grid.h; z++) {
    for (let x = 0; x < grid.w; x++) {
      if (mask ? !mask[z * grid.w + x] : grid.states[z * grid.w + x] === UNKNOWN) continue;
      x0 = Math.min(x0, x); x1 = Math.max(x1, x); z0 = Math.min(z0, z); z1 = Math.max(z1, z);
    }
  }
  return x1 < 0 ? [0, 0, grid.w - 1, grid.h - 1] : [x0, z0, x1, z1];
}

/**
 * North-up projection (-z at the top) of the surveyed area, keeping proportions.
 *
 * @param {import('../nav/grid.js').NavGrid} grid
 * @param {object} o
 * @param {number} o.width map width in CSS pixels; the height follows the space, within the limits
 * @param {number} [o.minRatio] smallest height as a share of the width
 * @param {number} [o.maxRatio] largest height as a share of the width
 * @param {number} [o.pad] margin in pixels
 * @param {Uint8Array|null} [o.mask] cells the map has to show
 */
export function createProjection(grid, { width, minRatio = 0.62, maxRatio = 1.5, pad = 12, mask = null }) {
  const cells = surveyedCells(grid, mask);
  const [cx0, cz0, cx1, cz1] = cells;
  const minX = grid.x0 + cx0 * grid.res, minZ = grid.z0 + cz0 * grid.res;
  const spanX = (cx1 - cx0 + 1) * grid.res, spanZ = (cz1 - cz0 + 1) * grid.res;
  const height = Math.round(width * Math.min(maxRatio, Math.max(minRatio, spanZ / spanX)));
  const scale = Math.min((width - 2 * pad) / spanX, (height - 2 * pad) / spanZ); // pixels per metre
  const left = (width - spanX * scale) / 2, top = (height - spanZ * scale) / 2;
  return {
    width, height, scale, cells,
    /** Where the surveyed rectangle sits on the map, in pixels: [x, y, width, height]. */
    frame: [left, top, spanX * scale, spanZ * scale],
    px: (x) => left + (x - minX) * scale,
    py: (z) => top + (z - minZ) * scale,
    worldX: (px) => minX + (px - left) / scale,
    worldZ: (py) => minZ + (py - top) / scale,
  };
}
