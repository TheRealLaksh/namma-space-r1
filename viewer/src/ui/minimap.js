// Top-down map: walls and floor from the navigation grid, rooms, places, the route and where you are and look.
// Click a place or a spot on the floor to travel there. Redrawn only when something on it changes.
import { FREE, OCCUPIED, UNKNOWN } from "../nav/grid.js";
import { cumulativeLength } from "../nav/planner.js";
import { createProjection, planCells } from "./map-projection.js";

const HIT_PX = 12;      // how near a click must be to a place's dot
const NAMES_FROM = 180; // narrower maps leave room names to the heading, so the plan stays readable

const still = matchMedia("(prefers-reduced-motion: reduce)");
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
  const plan = planCells(grid);
  let view = null, ratio = 1;
  let route = null, cum = null, from = 0, target = null, draft = null, hover = null, room = null;
  const drawn = new Float64Array(5).fill(NaN); // what the picture on screen was made from
  let drawnRoom = null, version = 0, clock = 0;

  /** Pixels for the cells, one per cell. */
  function cellImage() {
    const [x0, z0, x1, z1] = view.cells;
    const w = x1 - x0 + 1, h = z1 - z0 + 1;
    const image = Object.assign(document.createElement("canvas"), { width: w, height: h });
    const data = new ImageData(w, h);
    const tones = { floor: rgb(color.floor), edge: rgb(color.edge), wall: rgb(color.wall) };
    for (let z = 0; z < h; z++) {
      for (let x = 0; x < w; x++) {
        const i = (z + z0) * grid.w + x + x0, s = grid.states[i];
        if (plan ? !plan[i] : s === UNKNOWN) continue;
        const tone = grid.navigable[i] || s === FREE ? tones.floor : s === OCCUPIED ? tones.wall : plan ? tones.edge : null; // all free floor looks the same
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
  function nameRoom(zone, fill, taken) {
    const x = zone.polygon.reduce((sum, p) => sum + p[0], 0) / zone.polygon.length;
    const top = Math.min(...zone.polygon.map((p) => p[1]));
    const cx = view.px(x), cy = Math.max(9, view.py(top) + 10);
    const half = zone.name.length * 3 + 4; // close enough to tell whether two names would touch
    if (taken.some((t) => Math.abs(t.cx - cx) < t.half + half && Math.abs(t.cy - cy) < 13)) return;
    taken.push({ cx, cy, half });
    label(ctx, zone.name, cx, cy, fill);
  }

  /** Size the canvas for the current layout and redraw the parts that never move. */
  function layout() {
    canvas.style.width = canvas.style.height = ""; // the stylesheet says how wide the map is on this screen
    let width = canvas.clientWidth || view?.width || 240;
    view = createProjection(grid, { width, mask: plan });
    const tallest = canvas.closest(".large") ? innerHeight - 170 : innerHeight * 0.46; // a tall plan is made narrower to fit the screen
    if (view.height > tallest) { width = Math.max(120, Math.floor((width * tallest) / view.height)); view = createProjection(grid, { width, mask: plan }); }
    ratio = Math.min(devicePixelRatio || 1, 2);
    for (const c of [canvas, base]) { c.width = Math.round(view.width * ratio); c.height = Math.round(view.height * ratio); }
    canvas.style.width = `${view.width}px`;
    canvas.style.height = `${view.height}px`;
    const b = base.getContext("2d");
    b.setTransform(ratio, 0, 0, ratio, 0, 0);
    b.clearRect(0, 0, view.width, view.height);
    b.imageSmoothingQuality = "high"; // the plan is often smaller than its cells: blend them
    b.drawImage(cellImage(), ...view.frame);
    for (const zone of store.zones) { // each room a faint wash with a fine edge
      outline(b, zone.polygon);
      b.fillStyle = color.ink; b.globalAlpha = 0.04; b.fill();
      b.strokeStyle = color.ink; b.globalAlpha = 0.28; b.lineWidth = 1; b.stroke(); b.globalAlpha = 1;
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
    if (view.width >= NAMES_FROM) { // the room you are in is named first; names that would touch another are left out
      const taken = [], area = (z) => Math.abs(z.polygon.reduce((s, p, i) => { const q = z.polygon[(i + 1) % z.polygon.length]; return s + p[0] * q[1] - q[0] * p[1]; }, 0));
      for (const zone of [...store.zones].sort((a, b) => (b === room) - (a === room) || area(b) - area(a))) nameRoom(zone, zone === room ? color.ink : color.ink2, taken);
    }
    if (route) {
      ctx.beginPath();
      ctx.moveTo(x, y);
      for (let i = from; i < route.length; i++) ctx.lineTo(view.px(route[i].x), view.py(route[i].z));
      ctx.lineJoin = ctx.lineCap = "round";
      ctx.lineWidth = 6; ctx.strokeStyle = color.panel; ctx.stroke();
      ctx.save(); ctx.shadowColor = color.accent; ctx.shadowBlur = 10;
      ctx.lineWidth = 3; ctx.strokeStyle = color.accent; ctx.stroke(); ctx.restore();
      if (!still.matches) { // dashes run along the route towards where it goes
        ctx.setLineDash([2, 9]); ctx.lineDashOffset = -clock * 0.03;
        ctx.lineWidth = 1.6; ctx.strokeStyle = "rgba(255,255,255,.85)"; ctx.stroke(); ctx.setLineDash([]);
      }
      const end = route[route.length - 1], ex = view.px(end.x), ey = view.py(end.z);
      ctx.save(); ctx.translate(ex, ey); // a flag where the route ends
      ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(0, -16); ctx.strokeStyle = color.ink; ctx.lineWidth = 1.5; ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, -16); ctx.lineTo(11, -12); ctx.lineTo(0, -8); ctx.closePath(); ctx.fillStyle = color.accent; ctx.fill();
      ctx.restore();
      dot(ex, ey, 3.5, color.accent, color.ink);
    }
    for (const p of store.pois) {
      if (p.category === "seating" && p.id !== target && view.width < 400) continue; // rows crowd a small map
      const px = view.px(p.position[0]), py = view.py(p.position[2]);
      if (p.id === target) dot(px, py, 5.5, color.accent, color.ink);
      else dot(px, py, p === hover ? 4.5 : view.width < 200 ? 2 : 3, color.ink, color.panel);
    }
    if (view.width >= 480) { // the large map names its places, nearest-first-free, never one name over another
      ctx.font = font(11, 600);
      const taken = [];
      for (const p of store.pois) {
        if (p.category === "seating" && p.id !== target) continue;
        const px = view.px(p.position[0]), py = view.py(p.position[2]) - 11;
        const half = ctx.measureText(p.name).width / 2 + 3;
        if (taken.some((t) => Math.abs(t.x - px) < t.half + half && Math.abs(t.y - py) < 13)) continue;
        taken.push({ x: px, y: py, half });
        label(ctx, p.name, px, py, p.id === target ? color.accent : color.ink2);
      }
    }
    if (draft?.length) { // a zone being drawn in edit mode
      ctx.beginPath();
      draft.forEach(([wx, wz], i) => (i ? ctx.lineTo(view.px(wx), view.py(wz)) : ctx.moveTo(view.px(wx), view.py(wz))));
      ctx.strokeStyle = color.ink; ctx.setLineDash([4, 3]); ctx.lineWidth = 1.5; ctx.stroke(); ctx.setLineDash([]);
      draft.forEach(([wx, wz]) => dot(view.px(wx), view.py(wz), 2.5, color.ink));
    }
    // you: a soft pulse, a view cone and an arrow pointing the way you face (yaw 0 faces up the map)
    if (!still.matches) {
      const phase = (clock % 1800) / 1800;
      ctx.beginPath(); ctx.arc(x, y, 7 + 16 * phase, 0, Math.PI * 2);
      ctx.globalAlpha = 0.5 * (1 - phase); ctx.lineWidth = 2; ctx.strokeStyle = color.accent; ctx.stroke(); ctx.globalAlpha = 1;
    }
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
      const now = still.matches ? clock : Math.floor(performance.now() / 33) * 33; // the pulse and the dashes move at 30 frames a second
      if (now === clock && hx === drawn[0] && hy === drawn[1] && turn === drawn[2] && from === drawn[3] && version === drawn[4] && currentRoom === drawnRoom) return;
      clock = now;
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
