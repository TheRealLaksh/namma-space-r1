// Floating name tags for places. Projected from 3D after the camera moves, hidden behind walls using the
// navigation grid, thinned out where they would overlap, and written to the page only when they change.
import { OCCUPIED } from "../nav/grid.js";
import { $ } from "./dom.js";

const SIGHT_STEP = 0.15; // metres walked before "can I see it" is worked out again
const HEIGHT = 26;       // pixel height of a tag, for the overlap test
const SEAT_ROW_M = 3.5;  // seat rows are named only from close by, or the hall would be full of tags
const SHORT_OF = 0.55;   // metres before a place that may be solid: places sit in or on furniture

/** True when solid cells lie on the straight line from the viewer to just short of a place. */
export function wallBetween(grid, ax, az, bx, bz) {
  const length = Math.hypot(bx - ax, bz - az);
  let solid = 0;
  for (let d = grid.res; d < length - SHORT_OF; d += grid.res) {
    const [ix, iz] = grid.worldToCell(ax + ((bx - ax) * d) / length, az + ((bz - az) * d) / length);
    if (grid.stateAt(ix, iz) === OCCUPIED) solid++;
  }
  return solid * grid.res > 0.12;
}

/**
 * @param {object} o
 * @param {typeof import('three')} o.THREE
 * @param {import('three').PerspectiveCamera} o.camera
 * @param {import('../poi/store.js').PoiStore} o.store
 * @param {import('../nav/grid.js').NavGrid} o.grid
 * @param {(poi:object) => void} o.onPick
 */
export function createLabels({ THREE, camera, store, grid, onPick, maxDistance = 14 }) {
  const root = $("labels");
  const tags = [];
  const v = new THREE.Vector3();
  let target = null, seenX = Infinity, seenZ = Infinity;

  function sync() {
    for (let i = tags.length - 1; i >= 0; i--) if (store.get(tags[i].poi.id) !== tags[i].poi) { tags[i].el.remove(); tags.splice(i, 1); }
    for (const poi of store.pois) {
      if (tags.some((t) => t.poi === poi)) continue;
      const el = document.createElement("button");
      el.type = "button";
      el.tabIndex = -1; // the same places are reachable by keyboard through search
      el.className = "poi";
      el.textContent = poi.name;
      el.hidden = true;
      el.classList.toggle("target", poi.id === target);
      el.addEventListener("click", (e) => { e.stopPropagation(); onPick(poi); });
      root.appendChild(el);
      tags.push({ poi, el, shown: false, sight: false, width: 0, x: 0, y: 0, atX: NaN, atY: NaN, alpha: 1, dist: 0, want: false });
    }
    seenX = Infinity;
  }
  sync();

  const show = (tag, on) => { if (tag.shown !== on) { tag.shown = on; tag.el.hidden = !on; } };
  const byPriority = (a, b) => (b.poi.id === target) - (a.poi.id === target) || a.dist - b.dist;

  function covered(i) {
    const a = tags[i];
    for (let j = 0; j < i; j++) {
      const b = tags[j];
      if (b.want && Math.abs(a.x - b.x) < (a.width + b.width) / 2 + 4 && Math.abs(a.y - b.y) < HEIGHT) return true;
    }
    return false;
  }

  return {
    sync,
    setTarget(id) { target = id; for (const t of tags) t.el.classList.toggle("target", t.poi.id === id); },
    /** Call after the camera is in place for this frame. */
    update(x, z) {
      const w = innerWidth, h = innerHeight;
      const look = Math.hypot(x - seenX, z - seenZ) > SIGHT_STEP;
      if (look) { seenX = x; seenZ = z; }
      for (const t of tags) {
        const { position, approach, id } = t.poi;
        t.dist = Math.hypot(position[0] - x, position[2] - z);
        // hidden through walls: your cell must see the place's standing spot (a place sits inside furniture, not on the floor)
        if (look) {
          const elsewhere = t.poi.zone && store.zoneMap.zoneAt(x, z)?.id !== t.poi.zone; // another room: look at the thing itself
          t.sight = (!approach || t.dist < 0.6 || grid.lineOfSight(x, z, approach.x, approach.z))
            && !(elsewhere && wallBetween(grid, x, z, position[0], position[2]));
        }
        v.set(position[0], position[1] + 0.25, position[2]).project(camera);
        t.want = v.z < 1 && Math.abs(v.x) < 1.05 && Math.abs(v.y) < 1.05 && t.dist < (t.poi.category === "seating" && id !== target ? SEAT_ROW_M : maxDistance) && (t.sight || id === target);
        t.x = Math.round((v.x * 0.5 + 0.5) * w);
        t.y = Math.round((-v.y * 0.5 + 0.5) * h);
      }
      tags.sort(byPriority);
      for (let i = 0; i < tags.length; i++) {
        const t = tags[i];
        if (t.want && covered(i)) t.want = false;
        show(t, t.want);
        if (!t.want) continue;
        if (t.x !== t.atX || t.y !== t.atY) {
          t.atX = t.x; t.atY = t.y;
          t.el.style.transform = `translate(${t.x}px, ${t.y}px) translate(-50%, -100%)`;
        }
        const alpha = Math.round(Math.max(0.45, 1 - Math.max(0, t.dist - 6) / (maxDistance - 6)) * 20) / 20;
        if (alpha !== t.alpha) { t.alpha = alpha; t.el.style.opacity = alpha; }
        if (!t.width) t.width = t.el.offsetWidth; // measured once, the first time it is on screen
      }
    },
  };
}
