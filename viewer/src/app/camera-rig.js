// Eased turns of the first-person camera (facing a destination, glancing along a new route), so the view never snaps.
// Any manual look or step should call cancel().
import { easeInOutCubic, wrapAngle } from "./angles.js";

/**
 * @param {{yaw:number, pitch:number}} state the camera, turned in place
 * @param {{reducedMotion?: () => boolean}} [opts] when it returns true, turns are applied at once
 */
export function createCameraRig(state, { reducedMotion = () => false } = {}) {
  let turn = null;
  return {
    get busy() { return turn !== null; },
    /** Turn to `yaw` / `pitch` over `seconds`, the short way round. */
    lookTo({ yaw, pitch }, seconds = 0.8) {
      const dYaw = wrapAngle(yaw - state.yaw), dPitch = pitch - state.pitch;
      if (reducedMotion() || seconds <= 0) { state.yaw += dYaw; state.pitch = pitch; turn = null; return; }
      turn = { yaw: state.yaw, pitch: state.pitch, dYaw, dPitch, t: 0, seconds };
    },
    cancel() { turn = null; },
    update(dt) {
      if (!turn) return;
      turn.t = Math.min(1, turn.t + dt / turn.seconds);
      const k = easeInOutCubic(turn.t);
      state.yaw = turn.yaw + turn.dYaw * k;
      state.pitch = turn.pitch + turn.dPitch * k;
      if (turn.t >= 1) turn = null;
    },
  };
}
