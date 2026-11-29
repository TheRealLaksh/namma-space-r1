// Fits the surveyed part of the navigation grid into a map of a given width. Pure geometry.
import { UNKNOWN } from "../nav/grid.js";

/** Cell rectangle [x0, z0, x1, z1] (inclusive) around every cell that was ever seen; the whole grid if none was. */
export function surveyedCells(grid) {
  let x0 = grid.w, z0 = grid.h, x1 = -1, z1 = -1;
  for (let z = 0; z < grid.h; z++) {
    for (let x = 0; x < grid.w; x++) {
      if (grid.states[z * grid.w + x] === UNKNOWN) continue;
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
 */
export function createProjection(grid, { width, minRatio = 0.62, maxRatio = 1.15, pad = 12 }) {
  const cells = surveyedCells(grid);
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
