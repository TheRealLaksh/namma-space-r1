// Path planning on a NavGrid: A* with a comfort cost, line-of-sight string pulling, and a smooth walkable polyline.
// Pure functions, no DOM, no three.js.

const SQRT2 = Math.SQRT2;
const NEIGHBOURS = [
  [1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1],
  [1, 1, SQRT2], [1, -1, SQRT2], [-1, 1, SQRT2], [-1, -1, SQRT2],
];
const DEFAULTS = { comfort: 0.6, comfortRadius: 0.6, snapRadius: 1.5 };
const KEEP_CLEAR = 0.15; // metres a straightened segment keeps from walls, when the grid path itself did

/** Minimal binary min-heap keyed by a float priority; stores integer ids. */
class MinHeap {
  constructor(capacity) {
    this.ids = new Int32Array(capacity);
    this.keys = new Float64Array(capacity);
    this.size = 0;
  }
  push(id, key) {
    let i = this.size++;
    if (i >= this.ids.length) this._grow();
    while (i > 0) {
      const p = (i - 1) >> 1;
      if (this.keys[p] <= key) break;
      this.ids[i] = this.ids[p]; this.keys[i] = this.keys[p];
      i = p;
    }
    this.ids[i] = id; this.keys[i] = key;
  }
  pop() {
    const top = this.ids[0];
    const id = this.ids[--this.size], key = this.keys[this.size];
    let i = 0;
    for (;;) {
      let c = 2 * i + 1;
      if (c >= this.size) break;
      if (c + 1 < this.size && this.keys[c + 1] < this.keys[c]) c++;
      if (this.keys[c] >= key) break;
      this.ids[i] = this.ids[c]; this.keys[i] = this.keys[c];
      i = c;
    }
    this.ids[i] = id; this.keys[i] = key;
    return top;
  }
  _grow() {
    const ids = new Int32Array(this.ids.length * 2); ids.set(this.ids); this.ids = ids;
    const keys = new Float64Array(this.keys.length * 2); keys.set(this.keys); this.keys = keys;
  }
}

/**
 * Plan a route between two world points (x, z in metres).
 *
 * @param {import('./grid.js').NavGrid} grid
 * @param {{x:number,z:number}} from
 * @param {{x:number,z:number}} to
 * @param {object} [opts]
 * @param {number} [opts.comfort=0.6] extra cost for hugging walls; 0 gives the plain shortest grid path
 * @param {number} [opts.comfortRadius=0.6] metres from a wall over which the comfort cost fades out
 * @param {number} [opts.snapRadius=1.5] how far a blocked start or goal may be moved onto the walkable area
 * @param {boolean} [opts.trace=false] also return `trace`: the cells A* closed, in order, and the grid path (to show the search)
 * @returns a route `{ok: true, path, waypoints, length, ...}`, or `{ok: false, reason}`
 */
export function planRoute(grid, from, to, opts = {}) {
  const t0 = now();
  const o = { ...DEFAULTS, ...opts };
  const s = grid.nearestNavigable(from.x, from.z, o.snapRadius);
  const g = grid.nearestNavigable(to.x, to.z, o.snapRadius);
  if (!s) return fail("start-not-walkable", t0);
  if (!g) return fail("goal-not-walkable", t0);
  return buildRoute(grid, search(grid, s, g, o), { from, to, s, g }, t0);
}

/**
 * Routes from one starting point to many goals: the grid is searched once (Dijkstra, same costs as planRoute),
 * then each `routeTo` only walks back along the search tree. Used to show the walking distance of every result.
 *
 * @param {import('./grid.js').NavGrid} grid
 * @param {{x:number,z:number}} from
 * @param {Parameters<typeof planRoute>[3]} [opts]
 * @returns {{routeTo: (to:{x:number,z:number}) => ReturnType<typeof planRoute>}}
 */
export function createRouter(grid, from, opts = {}) {
  const o = { ...DEFAULTS, ...opts };
  const origin = { x: from.x, z: from.z };
  const s = grid.nearestNavigable(origin.x, origin.z, o.snapRadius);
  let tree = null;
  return {
    routeTo(to) {
      const t0 = now();
      if (!s) return fail("start-not-walkable", t0);
      const g = grid.nearestNavigable(to.x, to.z, o.snapRadius);
      if (!g) return fail("goal-not-walkable", t0);
      tree ??= search(grid, s, null, o);
      return buildRoute(grid, tree, { from: origin, to, s, g }, t0);
    },
  };
}

/** Grid search from cell `s`: A* towards cell `g`, or the whole reachable area (Dijkstra) when `g` is null. */
function search(grid, s, g, { comfort, comfortRadius, trace = false }) {
  const { w, h } = grid;
  const startId = grid.index(s.ix, s.iz), goalId = g ? grid.index(g.ix, g.iz) : -1;
  const gScore = new Float32Array(w * h).fill(Infinity);
  const parent = new Int32Array(w * h).fill(-1);
  const closed = new Uint8Array(w * h);
  const clearance = comfort > 0 ? grid.clearance : null;
  const heap = new MinHeap(1024);
  const heur = (ix, iz) => {
    if (!g) return 0;
    const dx = Math.abs(ix - g.ix), dz = Math.abs(iz - g.iz);
    return (dx + dz) + (SQRT2 - 2) * Math.min(dx, dz); // octile distance, admissible because every step costs >= its length
  };

  gScore[startId] = 0;
  heap.push(startId, heur(s.ix, s.iz));
  let expanded = 0, order = trace ? new Int32Array(1024) : null;
  while (heap.size) {
    const id = heap.pop();
    if (closed[id]) continue;
    closed[id] = 1;
    if (order) { if (expanded === order.length) { const o = new Int32Array(order.length * 2); o.set(order); order = o; } order[expanded] = id; }
    expanded++;
    if (id === goalId) break;
    const iz = (id / w) | 0, ix = id - iz * w;
    for (const [dx, dz, step] of NEIGHBOURS) {
      const nx = ix + dx, nz = iz + dz;
      if (!grid.isNavigable(nx, nz)) continue;
      if (dx !== 0 && dz !== 0 && !(grid.isNavigable(ix + dx, iz) && grid.isNavigable(ix, iz + dz))) continue; // no corner cutting
      const nid = nz * w + nx;
      if (closed[nid]) continue;
      let cost = step;
      if (clearance) cost *= 1 + comfort * Math.max(0, 1 - clearance[nid] / comfortRadius);
      const tentative = gScore[id] + cost;
      if (tentative < gScore[nid]) {
        gScore[nid] = tentative;
        parent[nid] = id;
        heap.push(nid, tentative + heur(nx, nz));
      }
    }
  }
  return { parent, closed, expanded, order: order ? order.subarray(0, expanded) : null };
}

/** Turn a search tree into a route to cell `g`: cell path, straightened waypoints, smoothed polyline. */
function buildRoute(grid, tree, { from, to, s, g }, t0) {
  const { w } = grid;
  const goalId = grid.index(g.ix, g.iz);
  if (!tree.closed[goalId]) return fail("no-route", t0, tree.expanded);
  const cells = [];
  for (let id = goalId; id !== -1; id = tree.parent[id]) cells.push(id);
  cells.reverse();
  const raw = cells.map((id) => { const iz = (id / w) | 0; return grid.cellCenter(id - iz * w, iz); });
  if (raw.length === 1) raw.push(raw[0]); // start and goal share a cell: the route still has two ends
  // use the exact requested endpoints where they are walkable, otherwise the snapped cell centres
  if (grid.isNavigableWorld(from.x, from.z)) raw[0] = [from.x, from.z];
  if (grid.isNavigableWorld(to.x, to.z)) raw[raw.length - 1] = [to.x, to.z];

  const waypoints = pullString(grid, raw);
  const path = smoothPolyline(grid, waypoints, 0.1);
  return {
    ok: true,
    reason: "ok",
    waypoints: waypoints.map(([x, z]) => ({ x, z })),
    path: path.map(([x, z]) => ({ x, z })),
    length: polylineLength(path),
    gridLength: polylineLength(raw),
    snappedStart: s.distance > 1e-6 ? s.distance : 0,
    snappedGoal: g.distance > 1e-6 ? g.distance : 0,
    stats: { expanded: tree.expanded, ms: now() - t0, cells: cells.length },
    ...(tree.order ? { trace: { order: tree.order, cells: Int32Array.from(cells) } } : {}),
  };
}

function now() { return typeof performance !== "undefined" ? performance.now() : Date.now(); }
function fail(reason, t0, expanded = 0) { return { ok: false, reason, waypoints: [], path: [], length: 0, stats: { expanded, ms: now() - t0, cells: 0 } }; }

/** Length of a polyline given as [x, z] pairs. */
export function polylineLength(pts) {
  let len = 0;
  for (let i = 1; i < pts.length; i++) len += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
  return len;
}

/**
 * String pulling: keep only the waypoints needed so every remaining segment is a clear straight line.
 * A shortcut also stays as far from walls as the stretch it replaces (up to `keepClear` metres), so
 * straightening does not undo the wall-avoiding choice of the search.
 */
export function pullString(grid, pts, keepClear = KEEP_CLEAR) {
  if (pts.length <= 2) return pts.slice();
  const clearance = grid.clearance;
  const own = pts.map(([x, z]) => { const [ix, iz] = grid.worldToCell(x, z); return grid.inBounds(ix, iz) ? clearance[grid.index(ix, iz)] : 0; });
  const out = [pts[0]];
  const need = new Float64Array(pts.length); // need[j]: clearance a shortcut from the anchor to j must keep
  let anchor = 0;
  while (anchor < pts.length - 1) {
    for (let j = anchor, low = keepClear; j < pts.length; j++) { low = Math.min(low, own[j]); need[j] = low; }
    let far = anchor + 1;
    for (let j = pts.length - 1; j > anchor + 1; j--) {
      if (grid.lineOfSight(pts[anchor][0], pts[anchor][1], pts[j][0], pts[j][1], need[j])) { far = j; break; }
    }
    out.push(pts[far]);
    anchor = far;
  }
  return out;
}

/**
 * Round the corners of a waypoint chain with a quadratic blend and sample it every `step` metres.
 * A corner is only rounded if the rounded piece is still clear, otherwise it keeps the sharp turn.
 */
export function smoothPolyline(grid, wp, step = 0.1, cornerRadius = 0.45) {
  if (wp.length < 2) return wp.slice();
  const out = [wp[0]];
  const pushLine = (a, b) => {
    const n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / step));
    for (let i = 1; i <= n; i++) out.push([a[0] + ((b[0] - a[0]) * i) / n, a[1] + ((b[1] - a[1]) * i) / n]);
  };
  let cur = wp[0];
  for (let i = 1; i < wp.length - 1; i++) {
    const p = wp[i], nxt = wp[i + 1];
    const lenIn = Math.hypot(p[0] - cur[0], p[1] - cur[1]), lenOut = Math.hypot(nxt[0] - p[0], nxt[1] - p[1]);
    const r = Math.min(cornerRadius, lenIn / 2, lenOut / 2);
    if (r <= step) { pushLine(cur, p); cur = p; continue; } // too short to round (this also covers zero-length legs)
    const a = [p[0] + ((cur[0] - p[0]) / lenIn) * r, p[1] + ((cur[1] - p[1]) / lenIn) * r];
    const b = [p[0] + ((nxt[0] - p[0]) / lenOut) * r, p[1] + ((nxt[1] - p[1]) / lenOut) * r];
    const arc = [];
    const n = Math.max(2, Math.ceil((r * 2) / step));
    for (let k = 1; k < n; k++) {
      const t = k / n, u = 1 - t;
      arc.push([u * u * a[0] + 2 * u * t * p[0] + t * t * b[0], u * u * a[1] + 2 * u * t * p[1] + t * t * b[1]]);
    }
    const clear = [a, ...arc, b].every((q, idx, arr) => idx === 0 || grid.lineOfSight(arr[idx - 1][0], arr[idx - 1][1], q[0], q[1]));
    if (clear) { pushLine(cur, a); arc.forEach((q) => out.push(q)); out.push(b); cur = b; } else { pushLine(cur, p); cur = p; }
  }
  pushLine(cur, wp[wp.length - 1]);
  return out;
}

/** Cumulative arc length at each point of a path of {x, z}, in metres. */
export function cumulativeLength(pts) {
  const out = [0];
  for (let i = 1; i < pts.length; i++) out.push(out[i - 1] + Math.hypot(pts[i].x - pts[i - 1].x, pts[i].z - pts[i - 1].z));
  return out;
}

/**
 * Short turn-by-turn steps from a waypoint chain. A turn is reported when the heading has changed by at least
 * `minTurnDeg` since the last instruction, so a bend made of several gentle corners is still announced.
 *
 * @param {{x:number,z:number}[]} waypoints
 * @param {number|null} [startHeadingRad] which way the visitor faces: 0 = towards -z, clockwise seen from above
 * @returns {({type:'walk', metres:number}|{type:'turn-left'|'turn-right', degrees:number}|{type:'arrive'})[]}
 */
export function describeRoute(waypoints, startHeadingRad = null, minTurnDeg = 35) {
  const steps = [];
  let leg = startHeadingRad; // the heading the current instruction was given for
  let acc = 0, walked = false;
  for (let i = 1; i < waypoints.length; i++) {
    const a = waypoints[i - 1], b = waypoints[i];
    const len = Math.hypot(b.x - a.x, b.z - a.z);
    if (len < 1e-6) continue;
    const heading = Math.atan2(b.x - a.x, -(b.z - a.z));
    let turn = leg === null ? 0 : ((heading - leg) * 180) / Math.PI;
    turn = ((((turn + 180) % 360) + 360) % 360) - 180;
    if (Math.abs(turn) >= minTurnDeg) {
      if (acc > 0.05) steps.push({ type: "walk", metres: acc });
      steps.push({ type: turn > 0 ? "turn-right" : "turn-left", degrees: Math.abs(Math.round(turn)) });
      acc = 0;
      leg = heading;
    } else if (!walked) leg = heading; // the first leg sets the reference, not the way the visitor happens to face
    walked = true;
    acc += len;
  }
  if (acc > 0.05) steps.push({ type: "walk", metres: acc });
  // a last shuffle of a few centimetres after a turn is not worth two instructions
  const n = steps.length;
  if (n >= 3 && steps[n - 1].type === "walk" && steps[n - 1].metres < 0.45 && steps[n - 3].type === "walk") {
    steps[n - 3] = { type: "walk", metres: steps[n - 3].metres + steps[n - 1].metres };
    steps.length = n - 2;
  }
  steps.push({ type: "arrive" });
  return steps;
}
