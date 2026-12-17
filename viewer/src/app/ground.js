// Keeps the visitor's eyes at the same height above the floor they stand on, so steps and a stage are climbed, not cut through.
import { damping } from "./angles.js";

const FOLLOW = 8;   // how quickly the eyes follow the floor, which is already averaged over a pace
const JUMP = 1.2;   // metres: a bigger difference than this is a cut to another place, not a climb

/**
 * @param {object} o
 * @param {{pos:{x:number,y:number,z:number}}} o.state the visitor, whose height is set in place
 * @param {import('../nav/grid.js').NavGrid|null} o.grid
 * @param {() => number} o.eyeY eye height above the floor, metres
 */
export function createGround({ state, grid, eyeY }) {
  const wanted = () => (grid ? (grid.eyeFloorAt ? grid.eyeFloorAt(state.pos.x, state.pos.z) : grid.floorAt(state.pos.x, state.pos.z)) : 0) + eyeY();
  return {
    /** Stand on the floor at once (at the start, or after a cut). */
    snap() { state.pos.y = wanted(); },
    /** Follow the floor; call after the visitor has moved. */
    update(dt) {
      const off = wanted() - state.pos.y;
      state.pos.y += Math.abs(off) > JUMP || Math.abs(off) < 1e-4 ? off : off * damping(FOLLOW, dt);
    },
  };
}
