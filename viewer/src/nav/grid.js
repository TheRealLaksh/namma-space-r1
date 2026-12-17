// Navigation grid: the walkable map derived from the Gaussian splat (see pipeline/build_navgrid.py).
// Pure data and geometry, no DOM and no three.js, so it runs in the browser and in `node --test`.

export const UNKNOWN = 0;
export const FREE = 1;
export const OCCUPIED = 2;

/** Decode "value:count value:count ..." run-length text into an array of `length` cells (bytes unless `Type` says otherwise). */
export function decodeRle(text, length, Type = Uint8Array) {
  const out = new Type(length);
  let at = 0;
  for (const token of text.trim().split(/\s+/)) {
    if (!token) continue;
    const [value, count] = token.split(":").map(Number);
    if (!Number.isInteger(value) || !Number.isInteger(count) || count < 0 || at + count > length) {
      throw new Error(`bad run-length token "${token}" at cell ${at}`);
    }
    out.fill(value, at, at + count);
    at += count;
  }
  if (at !== length) throw new Error(`run-length data covers ${at} cells, expected ${length}`);
  return out;
}

/** The walkable map: per-cell states and navigability, coordinate conversion and the queries built on them. */
export class NavGrid {
  /**
   * @param {object} p
   * @param {number} p.res cell size in metres
   * @param {[number, number]} p.origin world x, z of the grid's corner
   * @param {[number, number]} p.size width, height in cells
   * @param {Uint8Array} p.states UNKNOWN / FREE / OCCUPIED per cell, row-major (z rows)
   * @param {Uint8Array} p.navigable 1 where an agent of `agentRadius` may stand
   * @param {Int16Array|null} [p.floorCm] floor height per cell in centimetres; null for one flat floor at 0
   */
  constructor({ res, origin, size, states, navigable, floorCm = null, agentRadius = 0.25, walked = [], stats = {} }) {
    this.res = res;
    this.x0 = origin[0];
    this.z0 = origin[1];
    this.w = size[0];
    this.h = size[1];
    this.states = states;
    this.navigable = navigable;
    this.floorCm = floorCm;
    this.agentRadius = agentRadius;
    this.walked = walked;
    this.stats = stats;
    this._clearance = null;
    this._areas = null;
  }

  /** Build a grid from a parsed assets/nav.json; throws on an unknown version or damaged run-length data. */
  static fromJSON(json) {
    if (json.version !== 1) throw new Error(`unsupported nav grid version ${json.version}`);
    const n = json.size[0] * json.size[1];
    return new NavGrid({
      res: json.res,
      origin: json.origin,
      size: json.size,
      states: decodeRle(json.cells, n),
      navigable: decodeRle(json.navigable, n),
      floorCm: json.floorCm ? decodeRle(json.floorCm, n, Int16Array) : null,
      agentRadius: json.agentRadius,
      walked: json.walked,
      stats: json.stats,
    });
  }

  // ---- coordinates ----
  /** Position of a cell in the row-major arrays. */
  index(ix, iz) { return iz * this.w + ix; }
  /** True when the cell lies on the grid. */
  inBounds(ix, iz) { return ix >= 0 && iz >= 0 && ix < this.w && iz < this.h; }
  /** [ix, iz] of the cell that holds a world point (it may lie off the grid). */
  worldToCell(x, z) { return [Math.floor((x - this.x0) / this.res), Math.floor((z - this.z0) / this.res)]; }
  /** World [x, z] of the middle of a cell. */
  cellCenter(ix, iz) { return [this.x0 + (ix + 0.5) * this.res, this.z0 + (iz + 0.5) * this.res]; }
  /** Grid width in metres. */
  get widthM() { return this.w * this.res; }
  /** Grid depth (along z) in metres. */
  get heightM() { return this.h * this.res; }

  // ---- floor height ----
  /** Floor height of a cell in metres (the nearest cell's when it lies off the grid). */
  floorOfCell(ix, iz) {
    if (!this.floorCm) return 0;
    return this.floorCm[this.index(Math.min(this.w - 1, Math.max(0, ix)), Math.min(this.h - 1, Math.max(0, iz)))] / 100;
  }
  /** Floor height under a world point in metres, blended between the cell centres around it. */
  floorAt(x, z) {
    if (!this.floorCm) return 0;
    const fx = (x - this.x0) / this.res - 0.5, fz = (z - this.z0) / this.res - 0.5;
    const ix = Math.floor(fx), iz = Math.floor(fz), u = fx - ix, v = fz - iz;
    const near = this.floorOfCell(ix, iz) * (1 - u) + this.floorOfCell(ix + 1, iz) * u;
    const far = this.floorOfCell(ix, iz + 1) * (1 - u) + this.floorOfCell(ix + 1, iz + 1) * u;
    return near * (1 - v) + far * v;
  }

  /**
   * Floor height for the eyes: the walkable floor around a point averaged over about a pace, so stairs are felt as a ramp
   * and small errors of the measured floor are not felt at all. Computed once.
   */
  eyeFloorAt(x, z) {
    if (!this.floorCm) return 0;
    this._eyeFloor ??= this.softFloor(0.3);
    const [ix, iz] = this.worldToCell(x, z);
    const fx = (x - this.x0) / this.res - 0.5, fz = (z - this.z0) / this.res - 0.5, cx = Math.floor(fx), cz = Math.floor(fz), u = fx - cx, v = fz - cz;
    let sum = 0, weight = 0;
    for (const [dx, dz, w] of [[0, 0, (1 - u) * (1 - v)], [1, 0, u * (1 - v)], [0, 1, (1 - u) * v], [1, 1, u * v]]) {
      if (!this.inBounds(cx + dx, cz + dz)) continue;
      const h = this._eyeFloor[this.index(cx + dx, cz + dz)];
      if (Number.isFinite(h)) { sum += h * w; weight += w; }
    }
    return weight > 0.01 ? sum / weight : this.floorOfCell(ix, iz);
  }
  /** Walkable floor heights in metres, box-averaged twice over `reach` metres; NaN far from any walkable floor. */
  softFloor(reach) {
    const { w, h, navigable, floorCm } = this, r = Math.max(1, Math.round(reach / this.res));
    let value = Float64Array.from(floorCm, (c, i) => (navigable[i] ? c / 100 : 0)), weight = Float64Array.from(navigable);
    const pass = (from, stride, lines, across, length) => { // running sum along one direction
      const to = new Float64Array(from.length);
      for (let l = 0; l < lines; l++) {
        let sum = 0;
        const at = (k) => from[l * across + k * stride];
        for (let k = 0; k < Math.min(r, length); k++) sum += at(k);
        for (let k = 0; k < length; k++) {
          if (k + r < length) sum += at(k + r);
          if (k - r - 1 >= 0) sum -= at(k - r - 1);
          to[l * across + k * stride] = sum;
        }
      }
      return to;
    };
    for (let k = 0; k < 2; k++) {
      value = pass(pass(value, 1, h, w, w), w, w, 1, h);
      weight = pass(pass(weight, 1, h, w, w), w, w, 1, h);
    }
    return Float64Array.from(value, (s, i) => (weight[i] > 0.5 ? s / weight[i] : NaN));
  }

  // ---- queries ----
  /** UNKNOWN, FREE or OCCUPIED; everything off the grid counts as occupied. */
  stateAt(ix, iz) { return this.inBounds(ix, iz) ? this.states[this.index(ix, iz)] : OCCUPIED; }
  /** True when a visitor may stand in the cell. */
  isNavigable(ix, iz) { return this.inBounds(ix, iz) && this.navigable[this.index(ix, iz)] === 1; }
  /** True when a visitor may stand at the world point. */
  isNavigableWorld(x, z) { const [ix, iz] = this.worldToCell(x, z); return this.isNavigable(ix, iz); }

  /**
   * Nearest navigable cell to a world point by ring search. Returns {ix, iz, distance} or null.
   * A point that is already on a navigable cell snaps to that cell with distance 0.
   * @param {number} x
   * @param {number} z
   * @param {number} [maxRadiusM]
   * @param {(ix:number, iz:number) => boolean} [accept] extra condition a cell must meet
   */
  nearestNavigable(x, z, maxRadiusM = 3, accept = null) {
    const [cx, cz] = this.worldToCell(x, z);
    if (this.isNavigable(cx, cz) && (!accept || accept(cx, cz))) return { ix: cx, iz: cz, distance: 0 };
    const maxR = Math.ceil(maxRadiusM / this.res);
    let best = null;
    for (let r = 0; r <= maxR; r++) {
      if (best && best.distance <= (r - 1) * this.res) break; // nothing in a farther ring can be closer
      for (let dz = -r; dz <= r; dz++) {
        for (let dx = -r; dx <= r; dx++) {
          if (Math.max(Math.abs(dx), Math.abs(dz)) !== r) continue; // only the ring
          const ix = cx + dx, iz = cz + dz;
          if (!this.isNavigable(ix, iz) || (accept && !accept(ix, iz))) continue;
          const [px, pz] = this.cellCenter(ix, iz);
          const d = Math.hypot(px - x, pz - z);
          if (d <= maxRadiusM && (!best || d < best.distance)) best = { ix, iz, distance: d };
        }
      }
    }
    return best;
  }

  /**
   * True if the straight segment between two world points stays on navigable cells.
   * Uses a supercover grid traversal, so no cell touched by the segment is skipped.
   * With `minClearance` (metres), every touched cell must also be at least that far from a blocked cell.
   */
  lineOfSight(ax, az, bx, bz, minClearance = 0) {
    let [ix, iz] = this.worldToCell(ax, az);
    const [ex, ez] = this.worldToCell(bx, bz);
    const room = minClearance > 0 ? this.clearance : null;
    const open = (cx, cz) => this.isNavigable(cx, cz) && (!room || room[this.index(cx, cz)] >= minClearance - 1e-6);
    if (!open(ix, iz) || !open(ex, ez)) return false;
    const dx = (bx - ax) / this.res, dz = (bz - az) / this.res;
    const stepX = Math.sign(dx), stepZ = Math.sign(dz);
    const tDeltaX = dx !== 0 ? Math.abs(1 / dx) : Infinity;
    const tDeltaZ = dz !== 0 ? Math.abs(1 / dz) : Infinity;
    const fx = (ax - this.x0) / this.res, fz = (az - this.z0) / this.res;
    let tMaxX = dx !== 0 ? (stepX > 0 ? (ix + 1 - fx) : (fx - ix)) * tDeltaX : Infinity;
    let tMaxZ = dz !== 0 ? (stepZ > 0 ? (iz + 1 - fz) : (fz - iz)) * tDeltaZ : Infinity;
    let guard = Math.abs(ex - ix) + Math.abs(ez - iz) + 2;
    while ((ix !== ex || iz !== ez) && guard-- > 0) {
      if (Math.abs(tMaxX - tMaxZ) < 1e-9) { // passes exactly through a corner: both neighbours must be free
        if (!open(ix + stepX, iz) || !open(ix, iz + stepZ)) return false;
        ix += stepX; iz += stepZ; tMaxX += tDeltaX; tMaxZ += tDeltaZ;
      } else if (tMaxX < tMaxZ) {
        ix += stepX; tMaxX += tDeltaX;
      } else {
        iz += stepZ; tMaxZ += tDeltaZ;
      }
      if (!open(ix, iz)) return false;
    }
    return true;
  }

  /**
   * Connected walkable areas (4-neighbour, which matches the planner's rule of never cutting corners).
   * `labels` holds 0 for blocked cells and 1.. per area, `sizes[label]` its cell count, `largest` the biggest label.
   */
  get areas() {
    if (this._areas) return this._areas;
    const { w, h, navigable } = this;
    const labels = new Int32Array(w * h);
    const sizes = [0];
    const queue = new Int32Array(w * h);
    let largest = 0;
    for (let start = 0; start < w * h; start++) {
      if (!navigable[start] || labels[start]) continue;
      const label = sizes.length;
      let head = 0, tail = 0;
      const visit = (i) => { if (navigable[i] && !labels[i]) { labels[i] = label; queue[tail++] = i; } };
      visit(start);
      while (head < tail) {
        const i = queue[head++], x = i % w;
        if (x > 0) visit(i - 1);
        if (x < w - 1) visit(i + 1);
        if (i >= w) visit(i - w);
        if (i < w * (h - 1)) visit(i + w);
      }
      sizes.push(tail);
      if (tail > (sizes[largest] || 0)) largest = label;
    }
    this._areas = { labels, sizes, largest };
    return this._areas;
  }

  /** True on the largest walkable area, or on another one at least a quarter of its size (not a stray pocket). */
  isMainArea(ix, iz) {
    if (!this.isNavigable(ix, iz)) return false;
    const { labels, sizes, largest } = this.areas;
    return sizes[labels[this.index(ix, iz)]] * 4 >= sizes[largest];
  }

  /**
   * The same map without steps: cells where the walkable floor rises more than `rise` metres within `within` metres are
   * closed, so every route on it can be taken with wheels. Returns this grid itself when the floor is flat.
   */
  stepFree(rise = 0.16, within = 0.35) {
    if (!this.floorCm) return this;
    const { w, h, navigable, floorCm } = this, r = Math.round(within / this.res), limit = rise * 100;
    const across = (pick, start) => { // extreme floor height within r cells, first along x, then along z
      const row = new Int16Array(w * h).fill(start), out = new Int16Array(w * h).fill(start);
      for (let z = 0; z < h; z++) for (let x = 0; x < w; x++) {
        let v = start;
        for (let k = Math.max(0, x - r); k <= Math.min(w - 1, x + r); k++) if (navigable[z * w + k]) v = pick(v, floorCm[z * w + k]);
        row[z * w + x] = v;
      }
      for (let z = 0; z < h; z++) for (let x = 0; x < w; x++) {
        let v = start;
        for (let k = Math.max(0, z - r); k <= Math.min(h - 1, z + r); k++) v = pick(v, row[k * w + x]);
        out[z * w + x] = v;
      }
      return out;
    };
    const low = across(Math.min, 32767), high = across(Math.max, -32768);
    const level = navigable.map((n, i) => (n && high[i] - low[i] <= limit ? 1 : 0));
    return new NavGrid({ res: this.res, origin: [this.x0, this.z0], size: [w, h], states: this.states, navigable: level, floorCm, agentRadius: this.agentRadius, walked: this.walked, stats: this.stats });
  }

  /** Distance in metres from each cell to the nearest non-navigable cell (two-pass chamfer transform, computed once). */
  get clearance() {
    if (this._clearance) return this._clearance;
    const { w, h, res } = this;
    const INF = 1e9, D1 = 1, D2 = Math.SQRT2;
    const d = new Float32Array(w * h);
    for (let i = 0; i < d.length; i++) d[i] = this.navigable[i] ? INF : 0;
    for (let z = 0; z < h; z++) {
      for (let x = 0; x < w; x++) {
        const i = z * w + x;
        if (d[i] === 0) continue;
        let v = d[i];
        if (x > 0) v = Math.min(v, d[i - 1] + D1);
        if (z > 0) {
          v = Math.min(v, d[i - w] + D1);
          if (x > 0) v = Math.min(v, d[i - w - 1] + D2);
          if (x < w - 1) v = Math.min(v, d[i - w + 1] + D2);
        }
        d[i] = v;
      }
    }
    for (let z = h - 1; z >= 0; z--) {
      for (let x = w - 1; x >= 0; x--) {
        const i = z * w + x;
        if (d[i] === 0) continue;
        let v = d[i];
        if (x < w - 1) v = Math.min(v, d[i + 1] + D1);
        if (z < h - 1) {
          v = Math.min(v, d[i + w] + D1);
          if (x < w - 1) v = Math.min(v, d[i + w + 1] + D2);
          if (x > 0) v = Math.min(v, d[i + w - 1] + D2);
        }
        d[i] = v;
      }
    }
    for (let i = 0; i < d.length; i++) d[i] = Math.min(d[i], 1e4) * res;
    this._clearance = d;
    return d;
  }
}
