// Spatial indexes for points of interest and zones.
//  - PointIndex: uniform hash grid, O(1) insert and near-constant nearest / radius queries.
//  - ZoneMap: rasterises named polygons onto the navigation grid, so "which room is this point in" is one array read.
// Pure data structures, no DOM and no three.js.

/** Points bucketed on a uniform grid, for nearest and within-radius queries. */
export class PointIndex {
  /** @param {number} cellSize bucket edge in metres; about the typical search radius works best */
  constructor(cellSize = 1) {
    this.cellSize = cellSize;
    this.buckets = new Map();
    this.items = new Map();
  }

  _key(x, z) { return `${Math.floor(x / this.cellSize)},${Math.floor(z / this.cellSize)}`; }

  /** Add an id at (x, z), or move it there. */
  insert(id, x, z) {
    if (this.items.has(id)) this.remove(id);
    const key = this._key(x, z);
    if (!this.buckets.has(key)) this.buckets.set(key, new Set());
    this.buckets.get(key).add(id);
    this.items.set(id, { x, z, key });
  }

  /** Forget an id; returns false when it was not indexed. */
  remove(id) {
    const it = this.items.get(id);
    if (!it) return false;
    const bucket = this.buckets.get(it.key);
    bucket.delete(id);
    if (!bucket.size) this.buckets.delete(it.key);
    this.items.delete(id);
    return true;
  }

  get size() { return this.items.size; }

  /** Ids within `radius` metres of (x, z), nearest first. */
  within(x, z, radius) {
    const out = [];
    const c = this.cellSize;
    for (let ix = Math.floor((x - radius) / c); ix <= Math.floor((x + radius) / c); ix++) {
      for (let iz = Math.floor((z - radius) / c); iz <= Math.floor((z + radius) / c); iz++) {
        const bucket = this.buckets.get(`${ix},${iz}`);
        if (!bucket) continue;
        for (const id of bucket) {
          const it = this.items.get(id);
          const d = Math.hypot(it.x - x, it.z - z);
          if (d <= radius) out.push({ id, distance: d });
        }
      }
    }
    return out.sort((a, b) => a.distance - b.distance);
  }

  /** The `k` nearest ids to (x, z), searching outwards ring by ring; stops at `maxDistance`. */
  nearest(x, z, k = 1, maxDistance = Infinity) {
    if (!this.items.size || !Number.isFinite(x) || !Number.isFinite(z)) return []; // a bad position would never stop widening
    let radius = this.cellSize;
    for (;;) {
      const hits = this.within(x, z, Math.min(radius, maxDistance));
      if (hits.length >= k || radius >= maxDistance || hits.length === this.items.size) return hits.slice(0, k);
      radius *= 2;
    }
  }
}

/** Distance from a point to the outline of a polygon (an array of [x, z]), whether the point is inside or out. */
export function distanceToPolygon(x, z, poly) {
  let best = Infinity;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [ax, az] = poly[j], [bx, bz] = poly[i], dx = bx - ax, dz = bz - az;
    const t = Math.max(0, Math.min(1, ((x - ax) * dx + (z - az) * dz) / (dx * dx + dz * dz || 1)));
    best = Math.min(best, Math.hypot(x - ax - t * dx, z - az - t * dz));
  }
  return best;
}

/** True when the point is inside the polygon (even-odd rule). */
export function pointInPolygon(x, z, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, zi] = poly[i], [xj, zj] = poly[j];
    if ((zi > z) !== (zj > z) && x < ((xj - xi) * (z - zi)) / (zj - zi) + xi) inside = !inside;
  }
  return inside;
}

/** Named polygons painted onto the grid, so "which room is this point in" is one array read. */
export class ZoneMap {
  /**
   * @param {import('../nav/grid.js').NavGrid} grid
   * @param {{id:string, polygon:number[][]}[]} zones later zones win where polygons overlap
   */
  constructor(grid, zones) {
    this.grid = grid;
    this.zones = zones;
    this.labels = new Uint16Array(grid.w * grid.h); // 0 = none, otherwise 1 + index into zones
    zones.forEach((zone, k) => this._paint(zone.polygon, k + 1));
  }

  _paint(polygon, label) {
    const g = this.grid;
    const xs = polygon.map((p) => p[0]), zs = polygon.map((p) => p[1]);
    const [ix0, iz0] = g.worldToCell(Math.min(...xs), Math.min(...zs));
    const [ix1, iz1] = g.worldToCell(Math.max(...xs), Math.max(...zs));
    for (let iz = Math.max(0, iz0); iz <= Math.min(g.h - 1, iz1); iz++) {
      for (let ix = Math.max(0, ix0); ix <= Math.min(g.w - 1, ix1); ix++) {
        const [cx, cz] = g.cellCenter(ix, iz);
        if (pointInPolygon(cx, cz, polygon)) this.labels[g.index(ix, iz)] = label;
      }
    }
  }

  /** The zone that contains the world point, or null. */
  zoneAt(x, z) {
    const [ix, iz] = this.grid.worldToCell(x, z);
    if (!this.grid.inBounds(ix, iz)) return null;
    const label = this.labels[this.grid.index(ix, iz)];
    return label ? this.zones[label - 1] : null;
  }

  /** Walkable area of each zone in square metres (for the zone list and sanity checks). */
  areas() {
    const counts = new Array(this.zones.length).fill(0);
    for (let i = 0; i < this.labels.length; i++) if (this.labels[i] && this.grid.navigable[i]) counts[this.labels[i] - 1]++;
    return this.zones.map((z, k) => ({ id: z.id, walkableM2: counts[k] * this.grid.res ** 2 }));
  }
}
