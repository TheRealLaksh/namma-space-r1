// Top-down map: walls and floor from the navigation grid, rooms, places, the route and where you are and look.
// Click a place or a spot on the floor to travel there. Redrawn only when something on it changes.
import { FREE, OCCUPIED, UNKNOWN } from "../nav/grid.js";
import { cumulativeLength } from "../nav/planner.js";
import { createProjection } from "./map-projection.js";

const HIT_PX = 12;      // how near a click must be to a place's dot
const NAMES_FROM = 180; // narrower maps leave room names to the heading, so the plan stays readable

const token = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));

/**
 * @param {object} o
 * @param {HTMLCanvasElement} o.canvas
 * @param {import('../nav/grid.js').NavGrid} o.grid
 * @param {import('../poi/store.js').PoiStore} o.store
 * @param {{pos:{x:number,z:number}, yaw:number}} o.state
 * @param {(pick:{poi:object}|{x:number,z:number}) => void} o.onPick
 */
export function createMinimap({ canvas, grid, store, state, onPick }) {
  const ctx = canvas.getContext("2d");
  const base = document.createElement("canvas");
  const color = {
    floor: token("--map-floor"), edge: token("--map-edge"), wall: token("--map-wall"),
    accent: token("--c-accent"), ink: token("--c-ink"), ink2: token("--c-ink-2"), panel: token("--c-bg"),
  };
  const font = (px, weight = 500) => `${weight} ${px}px ${token("--font")}`;
  let view = null, ratio = 1;
  let route = null, cum = null, from = 0, target = null, draft = null, hover = null, room = null;
  const drawn = new Float64Array(5).fill(NaN); // what the picture on screen was made from
  let drawnRoom = null, version = 0;

  /** Pixels for the cells, one per cell, scaled up without smoothing. */
  function cellImage() {
    const [x0, z0, x1, z1] = view.cells;
    const w = x1 - x0 + 1, h = z1 - z0 + 1;
    const image = Object.assign(document.createElement("canvas"), { width: w, height: h });
    const data = new ImageData(w, h);
    const tones = { floor: rgb(color.floor), edge: rgb(color.edge), wall: rgb(color.wall) };
    for (let z = 0; z < h; z++) {
      for (let x = 0; x < w; x++) {
        const i = (z + z0) * grid.w + x + x0, s = grid.states[i];
        if (s === UNKNOWN) continue;
        const tone = grid.navigable[i] ? tones.floor : s === OCCUPIED ? tones.wall : s === FREE ? tones.edge : null;
        if (tone) data.data.set([...tone, 255], (z * w + x) * 4);
      }
    }
    image.getContext("2d").putImageData(data, 0, 0);
    return image;
  }

  function outline(c, polygon) {
    c.beginPath();
    polygon.forEach(([x, z], i) => (i ? c.lineTo(view.px(x), view.py(z)) : c.moveTo(view.px(x), view.py(z))));
    c.closePath();
  }
  function label(c, text, x, y, fill) {
    c.font = font(11, 600);
    c.textAlign = "center"; c.textBaseline = "middle";
    const half = c.measureText(text).width / 2 + 2;
    const cx = Math.min(view.width - half, Math.max(half, x));
    c.lineWidth = 3; c.strokeStyle = color.panel; c.lineJoin = "round";
    c.strokeText(text, cx, y);
    c.fillStyle = fill; c.fillText(text, cx, y);
  }
  /** A room's name goes just inside the top of its outline, clear of most place dots. */
  function nameRoom(zone, fill) {
    const x = zone.polygon.reduce((sum, p) => sum + p[0], 0) / zone.polygon.length;
    const top = Math.min(...zone.polygon.map((p) => p[1]));
    label(ctx, zone.name, view.px(x), Math.max(9, view.py(top) + 10), fill);
  }

  /** Size the canvas for the current layout and redraw the parts that never move. */
  function layout() {
    canvas.style.width = canvas.style.height = ""; // the stylesheet says how wide the map is on this screen
    const width = canvas.clientWidth || view?.width || 240;
    view = createProjection(grid, { width });
    ratio = Math.min(devicePixelRatio || 1, 2);
    for (const c of [canvas, base]) { c.width = Math.round(view.width * ratio); c.height = Math.round(view.height * ratio); }
    canvas.style.width = `${view.width}px`;
    canvas.style.height = `${view.height}px`;
    const b = base.getContext("2d");
    b.setTransform(ratio, 0, 0, ratio, 0, 0);
    b.clearRect(0, 0, view.width, view.height);
    b.imageSmoothingEnabled = false;
    b.drawImage(cellImage(), ...view.frame);
    for (const zone of store.zones) {
      outline(b, zone.polygon);
      b.strokeStyle = color.ink2; b.globalAlpha = 0.45; b.lineWidth = 1; b.setLineDash([3, 3]); b.stroke(); b.setLineDash([]); b.globalAlpha = 1;
    }
    version++;
  }

  function dot(x, y, r, fill, ring) {
    ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fillStyle = fill; ctx.fill();
    if (ring) { ctx.lineWidth = 1.5; ctx.strokeStyle = ring; ctx.stroke(); }
  }

  function paint(x, y) {
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(base, 0, 0);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    if (room) { outline(ctx, room.polygon); ctx.globalAlpha = 0.12; ctx.fillStyle = color.accent; ctx.fill(); ctx.globalAlpha = 1; }
    if (view.width >= NAMES_FROM) for (const zone of store.zones) nameRoom(zone, zone === room ? color.ink : color.ink2);
    if (route) {
      ctx.beginPath();
      ctx.moveTo(x, y);
      for (let i = from; i < route.length; i++) ctx.lineTo(view.px(route[i].x), view.py(route[i].z));
      ctx.lineJoin = ctx.lineCap = "round";
      ctx.lineWidth = 5; ctx.strokeStyle = color.panel; ctx.stroke();
      ctx.lineWidth = 2.5; ctx.strokeStyle = color.accent; ctx.stroke();
      const end = route[route.length - 1];
      dot(view.px(end.x), view.py(end.z), 4, color.panel, color.accent);
    }
    for (const p of store.pois) {
      const px = view.px(p.position[0]), py = view.py(p.position[2]);
      if (p.id === target) dot(px, py, 5.5, color.accent, color.ink);
      else dot(px, py, p === hover ? 4.5 : 3, color.ink, color.panel);
    }
    if (draft?.length) { // a zone being drawn in edit mode
      ctx.beginPath();
      draft.forEach(([wx, wz], i) => (i ? ctx.lineTo(view.px(wx), view.py(wz)) : ctx.moveTo(view.px(wx), view.py(wz))));
      ctx.strokeStyle = color.ink; ctx.setLineDash([4, 3]); ctx.lineWidth = 1.5; ctx.stroke(); ctx.setLineDash([]);
      draft.forEach(([wx, wz]) => dot(view.px(wx), view.py(wz), 2.5, color.ink));
    }
    // you: a view cone and an arrow pointing the way you face (yaw 0 faces up the map)
    ctx.save(); ctx.translate(x, y); ctx.rotate(-state.yaw);
    ctx.beginPath(); ctx.moveTo(0, 0); ctx.arc(0, 0, 30, -Math.PI / 2 - 0.62, -Math.PI / 2 + 0.62); ctx.closePath();
    ctx.globalAlpha = 0.24; ctx.fillStyle = color.accent; ctx.fill(); ctx.globalAlpha = 1;
    ctx.beginPath(); ctx.moveTo(0, -10); ctx.lineTo(7, 7); ctx.lineTo(0, 3); ctx.lineTo(-7, 7); ctx.closePath();
    ctx.fillStyle = color.accent; ctx.fill(); ctx.strokeStyle = color.ink; ctx.lineWidth = 1.5; ctx.lineJoin = "round"; ctx.stroke();
    ctx.restore();
    if (hover) label(ctx, hover.name, view.px(hover.position[0]), Math.max(9, view.py(hover.position[2]) - 13), color.ink);
  }

  const local = (e) => {
    const r = canvas.getBoundingClientRect();
    return [((e.clientX - r.left) / r.width) * view.width, ((e.clientY - r.top) / r.height) * view.height];
  };
  function placeAt(px, py) {
    let best = null, near = HIT_PX;
    for (const p of store.pois) {
      const d = Math.hypot(view.px(p.position[0]) - px, view.py(p.position[2]) - py);
      if (d < near) { best = p; near = d; }
    }
    return best;
  }
  canvas.addEventListener("click", (e) => {
    const [px, py] = local(e);
    const poi = draft ? null : placeAt(px, py);
    onPick(poi ? { poi } : { x: view.worldX(px), z: view.worldZ(py) });
  });
  canvas.addEventListener("pointermove", (e) => { const p = placeAt(...local(e)); if (p !== hover) { hover = p; version++; } });
  canvas.addEventListener("pointerleave", () => { if (hover) { hover = null; version++; } });

  layout();

  return {
    layout,
    /** Call every frame; draws only when the picture would differ. */
    draw(currentRoom) {
      const x = view.px(state.pos.x), y = view.py(state.pos.z);
      const hx = Math.round(x * 2), hy = Math.round(y * 2), turn = Math.round(state.yaw * 60);
      if (hx === drawn[0] && hy === drawn[1] && turn === drawn[2] && from === drawn[3] && version === drawn[4] && currentRoom === drawnRoom) return;
      drawn[0] = hx; drawn[1] = hy; drawn[2] = turn; drawn[3] = from; drawn[4] = version;
      drawnRoom = currentRoom;
      room = currentRoom ?? null;
      paint(x, y);
    },
    setRoute(path, targetId = null) {
      route = path; target = targetId; from = 0;
      cum = path ? cumulativeLength(path) : null;
      version++;
    },
    /** Hide the part of the route already walked. */
    progress(travelled) { if (cum) while (from < cum.length - 1 && cum[from] <= travelled) from++; },
    setDraft(points) { draft = points; version++; }, // call again after adding a corner
  };
}
