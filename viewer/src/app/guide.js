// Guided movement along a planned path: "walk" goes at walking pace with an eased start and stop, "jump" glides
// there in a few seconds, "teleport" cuts straight to the end (for visitors who ask for reduced motion).
import { cumulativeLength } from "../nav/planner.js";
import { ARRIVAL_PITCH_MIN, clamp, damping, easeInOutCubic, pitchTowards, wrapAngle, yawTowards } from "./angles.js";

const RAMP_S = 0.4;           // seconds to reach walking pace
const BRAKE = 2.5;            // m/s^2 used to ease into a stop
const CRAWL = 0.25;           // m/s floor while braking, so the arrival never drags
const LOOK_AHEAD = 1.0;       // metres ahead on the path that the camera aims at
const SETTLE_FROM = 1.3;      // metres before the end where the view starts turning to the destination
const TRAVEL_PITCH = -0.2;    // a slight downward look keeps the line on the floor in view
const BEHIND = 2.4;           // radians: a first leg this far off the view makes the walk wait for the turn
const LOOK_BACK_LIMIT = 1.92; // radians: do not turn this far to look at the destination while still walking

/**
 * @param {object} o
 * @param {{pos:{x:number,y:number,z:number}, yaw:number, pitch:number}} o.state the camera, moved in place
 * @param {(travelled:number, total:number) => void} [o.onProgress]
 * @param {() => void} [o.onArrive] called once when the end of the path is reached
 */
export function createGuide({ state, onProgress, onArrive }) {
  let run = null;
  let held = 0; // seconds for which a manual look keeps the automatic steering off

  const here = { x: 0, z: 0 }, ahead = { x: 0, z: 0 };

  /** Position `distance` metres along the path, written into `out`. */
  function pointAt(distance, out) {
    const { path, cum } = run;
    let lo = 1, hi = cum.length - 1;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (cum[mid] < distance) lo = mid + 1; else hi = mid; }
    const a = path[lo - 1], b = path[lo];
    const u = clamp((distance - cum[lo - 1]) / (cum[lo] - cum[lo - 1] || 1), 0, 1);
    out.x = a.x + (b.x - a.x) * u;
    out.z = a.z + (b.z - a.z) * u;
    return out;
  }

  /** Turn the camera towards the way ahead, blending into a look at the destination near the end. */
  function steer(dt, remaining) {
    const r = run;
    pointAt(Math.min(r.total, r.travelled + LOOK_AHEAD), ahead);
    if (Math.hypot(ahead.x - state.pos.x, ahead.z - state.pos.z) > 0.05) r.heading = yawTowards(state.pos.x, state.pos.z, ahead.x, ahead.z);
    let yaw = r.heading, pitch = TRAVEL_PITCH;
    if (r.lookAt && remaining < SETTLE_FROM) {
      const k = 1 - remaining / SETTLE_FROM;
      const dx = r.lookAt.x - state.pos.x, dz = r.lookAt.z - state.pos.z, d = Math.hypot(dx, dz);
      const turn = d > 0.1 ? wrapAngle(yawTowards(state.pos.x, state.pos.z, r.lookAt.x, r.lookAt.z) - yaw) : 0;
      if (Math.abs(turn) < LOOK_BACK_LIMIT) { // a place behind you is shown after arriving, not by spinning mid-walk
        yaw += turn * k;
        pitch += (pitchTowards(state.pos.y, r.lookAt.y ?? 0, d, ARRIVAL_PITCH_MIN) - pitch) * k;
      }
    }
    if (held > 0) { held -= dt; return; }
    state.yaw += wrapAngle(yaw - state.yaw) * damping(r.mode === "jump" ? 7 : 5, dt);
    state.pitch += (pitch - state.pitch) * damping(3, dt);
  }

  return {
    /** True while a path is being followed. */
    get active() { return run !== null; },
    /**
     * @param {{x:number,z:number}[]} path dense polyline from the planner
     * @param {{mode?:'walk'|'jump'|'teleport', speed?:number, lookAt?:{x:number,y?:number,z:number}|null}} [opts]
     */
    start(path, { mode = "walk", speed = 1.3, lookAt = null } = {}) {
      if (path.length < 2) { onArrive?.(); return; }
      // a path may begin on the nearest walkable spot rather than under your feet: glide onto it instead of snapping
      const lead = Math.hypot(path[0].x - state.pos.x, path[0].z - state.pos.z) > 0.05;
      const full = lead ? [{ x: state.pos.x, z: state.pos.z }, ...path] : path;
      const cum = cumulativeLength(full);
      const total = cum[cum.length - 1];
      held = 0;
      run = { path: full, cum, total, mode, speed, lookAt, travelled: 0, t: 0, heading: state.yaw, duration: clamp(0.8 + total * 0.35, 1.2, 4) };
    },
    cancel() { run = null; },
    /** A manual look wins over the automatic steering for a moment; the walk itself goes on. */
    holdSteering(seconds = 1.2) { held = seconds; },
    update(dt) {
      if (!run) return;
      const r = run;
      r.t += dt;
      if (r.mode === "teleport") r.travelled = r.total;
      else if (r.mode === "jump") r.travelled = easeInOutCubic(Math.min(1, r.t / r.duration)) * r.total;
      else {
        const brake = Math.max(CRAWL, Math.sqrt(2 * BRAKE * (r.total - r.travelled)));
        let v = Math.min(r.speed * Math.min(1, r.t / RAMP_S), brake);
        if (held <= 0 && Math.abs(wrapAngle(r.heading - state.yaw)) > BEHIND) v *= 0.3;
        r.travelled = Math.min(r.total, r.travelled + v * dt);
      }
      pointAt(r.travelled, here);
      state.pos.x = here.x;
      state.pos.z = here.z;
      const remaining = r.total - r.travelled;
      if (r.mode !== "teleport") steer(dt, remaining);
      onProgress?.(r.travelled, r.total);
      if (run === r && remaining <= 1e-3) { run = null; onArrive?.(); }
    },
  };
}
