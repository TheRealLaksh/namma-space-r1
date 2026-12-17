// Angle and easing helpers shared by the camera code. Pure functions.
// Convention: yaw 0 looks towards -z and grows counter-clockwise seen from above; pitch is positive upwards.

/** Keep `v` within [lo, hi]. */
export const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

/** Wrap an angle in radians into [-PI, PI], however many turns it has accumulated. */
export const wrapAngle = (a) => Math.atan2(Math.sin(a), Math.cos(a));

/** Camera yaw that faces from (x, z) towards (tx, tz). */
export const yawTowards = (x, z, tx, tz) => Math.atan2(x - tx, z - tz);

/** How far down the arrival view may look (radians), enough for things on the floor beside you. */
export const ARRIVAL_PITCH_MIN = -0.9;

/** Camera pitch that looks from eye height `eyeY` at a point at height `y`, `distance` metres away on the floor plan. */
export const pitchTowards = (eyeY, y, distance, min = -0.45, max = 0.4) => clamp(Math.atan2(y - eyeY, Math.max(distance, 0.01)), min, max);

/** Share of the remaining gap to close in this frame: exponential smoothing that does not depend on the frame rate. */
export const damping = (rate, dt) => 1 - Math.exp(-rate * dt);

/** Slow start and slow stop over t from 0 to 1. */
export const easeInOutCubic = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
