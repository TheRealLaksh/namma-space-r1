// Phone motion without any AR framework: where the phone points, and how far its owner has walked. Pure functions and
// small state machines, so they are tested in node. iPhone browsers offer no web AR sessions; these sensors they do offer.

const RAD = Math.PI / 180;

/** Hamilton product of quaternions [x, y, z, w]. */
const times = (a, b) => [
  a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1],
  a[3] * b[1] - a[0] * b[2] + a[1] * b[3] + a[2] * b[0],
  a[3] * b[2] + a[0] * b[1] - a[1] * b[0] + a[2] * b[3],
  a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2],
];

/**
 * Orientation of the rear camera from a DeviceOrientationEvent, as a quaternion in a y-up world (camera looks along -z).
 * @param {number} alpha @param {number} beta @param {number} gamma degrees, as the event gives them
 * @param {number} screenAngle degrees the page is turned, from screen.orientation.angle
 */
export function cameraQuaternion(alpha, beta, gamma, screenAngle = 0) {
  const x = (beta * RAD) / 2, y = (alpha * RAD) / 2, z = (-gamma * RAD) / 2;
  const [c1, c2, c3, s1, s2, s3] = [Math.cos(x), Math.cos(y), Math.cos(z), Math.sin(x), Math.sin(y), Math.sin(z)];
  const device = [s1 * c2 * c3 + c1 * s2 * s3, c1 * s2 * c3 - s1 * c2 * s3, c1 * c2 * s3 - s1 * s2 * c3, c1 * c2 * c3 + s1 * s2 * s3]; // Euler order YXZ
  const back = [-Math.SQRT1_2, 0, 0, Math.SQRT1_2]; // the camera looks out of the back, not the top edge
  const o = (-screenAngle * RAD) / 2;
  return times(times(device, back), [0, 0, Math.sin(o), Math.cos(o)]);
}

/** Yaw in the viewer's convention (0 looks along -z, grows counter-clockwise) of a camera quaternion. */
export function yawOf([x, y, z, w]) {
  const fx = -2 * (x * z + w * y), fz = -(1 - 2 * (x * x + y * y)); // the direction -z, turned
  return Math.atan2(-fx, -fz);
}

/** Turn a camera quaternion by `angle` about the vertical. */
export const turned = (q, angle) => times([0, Math.sin(angle / 2), 0, Math.cos(angle / 2)], q);

/**
 * Counts footsteps in the strength of the acceleration (m/s^2, gravity included). A step is a swing above and then below
 * the running average; swings too small (handling the phone) or too quick (a shake) are ignored.
 */
export function createPedometer({ onStep, swing = 1.1, shortest = 0.28, longest = 2 }) {
  let mean = null, smooth = null, high = false, peak = 0, last = -Infinity;
  return (strength, t) => {
    if (!Number.isFinite(strength)) return;
    mean = mean === null ? strength : mean + 0.02 * (strength - mean);
    smooth = smooth === null ? strength : smooth + 0.25 * (strength - smooth);
    const off = smooth - mean;
    if (!high && off > swing / 2) { high = true; peak = off; }
    else if (high) {
      peak = Math.max(peak, off);
      if (off < -swing / 4) {
        high = false;
        if (peak > swing / 2 && t - last > shortest) { const first = t - last > longest; last = t; onStep(first); }
      }
    }
  };
}

/** How much of a step of `length` metres counts along the route when facing `off` radians away from it. */
export const along = (length, off) => length * Math.max(0, Math.cos(off));
