// One route at a time: pick a destination, show the way, guide there or follow it by hand, and arrive.
// No DOM here: the screen is the `view` passed in, so the whole flow also runs in `node --test`.
import { createRouter, describeRoute, planRoute } from "../nav/planner.js";
import { ARRIVAL_PITCH_MIN, pitchTowards, yawTowards } from "./angles.js";
import { createGuide } from "./guide.js";

export const ARRIVE_WITHIN = 0.6; // metres of walking left that count as being there
const REPLAN_AFTER = 0.3;         // metres walked by hand before the route is planned again
const GLANCE_AHEAD = 0.8;         // metres along a new route that the camera turns towards
const GLANCE_PITCH = -0.38;       // head tipped down so the line on the floor is in view

/**
 * A destination: a place from the store, a room, or a bare spot picked on the map.
 * @typedef {{id:string|null, name:string, position:number[], approach?:{x:number,z:number}|null, view?:number[], spot?:boolean, room?:boolean}} Target
 */

/** True for a destination that is a piece of floor: there is no object to turn to when you get there. */
const isFloor = (target) => Boolean(target.spot || target.room);

/** What to look at on arrival: the place itself, or the sight it is known for (the seats, seen from the stage). */
const sightOf = (target) => target.view ?? target.position;

/** Where the route to a destination ends: its standing spot, or the point itself. */
export const goalOf = (target) => target.approach ?? { x: target.position[0], z: target.position[2] };

/**
 * @param {object} o
 * @param {import('../nav/grid.js').NavGrid} o.grid
 * @param {() => import('../nav/grid.js').NavGrid} [o.ways] the map routes are planned on now (the step-free one, for example)
 * @param {{pos:{x:number,y:number,z:number}, yaw:number, pitch:number}} o.state the camera
 * @param {ReturnType<import('./camera-rig.js').createCameraRig>} o.rig
 * @param {number} o.speed walking pace in metres per second
 * @param {() => boolean} [o.reducedMotion]
 * @param {{show(route:object, fresh:boolean):void, progress(travelled:number):void, guiding(mode:string|null):void,
 *          clear():void, arrived(target:Target):void, failed(target:Target, reason:string):void}} o.view
 */
export function createRouteSession({ grid, ways = () => grid, state, rig, speed, view, reducedMotion = () => false }) {
  let route = null; // { target, path, length, steps, from }
  const guide = createGuide({ state, onProgress: (travelled) => view.progress(travelled), onArrive: () => arrive() });
  const here = () => ({ x: state.pos.x, z: state.pos.z });

  function adopt(target, plan, fresh) {
    route = { target, path: plan.path, length: plan.length, steps: describeRoute(plan.waypoints, -state.yaw), from: here() };
    view.show(route, fresh);
  }

  function arrive() {
    if (!route) return;
    const { target } = route;
    clear();
    const [x, y, z] = sightOf(target);
    const d = Math.hypot(x - state.pos.x, z - state.pos.z);
    // turn to what you came for
    if (!isFloor(target) && d > 0.15) rig.lookTo({ yaw: yawTowards(state.pos.x, state.pos.z, x, z), pitch: pitchTowards(state.pos.y, y, d, ARRIVAL_PITCH_MIN) });
    view.arrived(target);
  }

  function clear() {
    guide.cancel();
    if (!route) return;
    route = null;
    view.clear();
  }

  function glance(path) {
    const ahead = path.find((p) => Math.hypot(p.x - state.pos.x, p.z - state.pos.z) > GLANCE_AHEAD) ?? path[path.length - 1];
    rig.lookTo({ yaw: yawTowards(state.pos.x, state.pos.z, ahead.x, ahead.z), pitch: GLANCE_PITCH }, 0.9);
  }

  /** Move along the current route: "walk" at walking pace or "jump" in a few seconds. */
  function go(mode = "walk", pace = speed) {
    if (!route) return;
    const { target } = route;
    const plan = planRoute(ways(), here(), goalOf(target));
    if (!plan.ok) { clear(); view.failed(target, plan.reason); return; }
    adopt(target, plan, true);
    if (plan.length <= ARRIVE_WITHIN) { arrive(); return; }
    rig.cancel();
    const how = mode === "jump" && reducedMotion() ? "teleport" : mode;
    const [x, y, z] = sightOf(target);
    view.guiding(how);
    guide.start(plan.path, { mode: how, speed: pace, lookAt: isFloor(target) ? null : { x, y, z } });
  }

  return {
    get route() { return route; },
    guide,
    go,
    /** Cancel the route, if any. */
    cancel: clear,
    /**
     * Show the way to a destination and, with `travel`, start moving at once.
     * @param {Target} target
     * @param {{travel?:'walk'|'jump'|null, pace?:number}} [opts] `pace` in metres per second, for a walk faster than usual
     * @returns {boolean} false when there is no way there
     */
    select(target, { travel = null, pace } = {}) {
      const plan = createRouter(ways(), here()).routeTo(goalOf(target));
      clear();
      if (!plan.ok) { view.failed(target, plan.reason); return false; }
      adopt(target, plan, true);
      if (plan.length <= ARRIVE_WITHIN) arrive();
      else if (travel) go(travel, pace);
      else glance(plan.path);
      return true;
    },
    /** Stop being guided but keep the route on screen. Returns true when a guide was running. */
    stop() {
      if (!guide.active) return false;
      guide.cancel();
      route.from = here();
      view.guiding(null);
      return true;
    },
    /** Advance the guide, or keep a hand-walked route starting at the visitor's feet. */
    update(dt) {
      if (guide.active) { guide.update(dt); return; }
      if (!route || Math.hypot(state.pos.x - route.from.x, state.pos.z - route.from.z) < REPLAN_AFTER) return;
      const plan = planRoute(ways(), here(), goalOf(route.target));
      if (!plan.ok) { route.from = here(); return; } // off the mapped floor for a moment: keep the last line
      adopt(route.target, plan, false);
      if (plan.length <= ARRIVE_WITHIN) arrive();
    },
  };
}
