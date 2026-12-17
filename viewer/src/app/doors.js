// Hall doors that open as the visitor walks up to them and close behind them, like doors on a closer.
// The leaf of each door is its own small splat model (pipeline/split_door_leaves.py cuts it out of the scene) that turns
// about its real hinge, away from the hall, as filmed. assets/doors.json says where; without it nothing happens.

const OPEN_S = 0.9;      // seconds from shut to fully open
const CLOSE_S = 1.6;     // seconds from fully open to shut, settle included
const HOLD_M = 1.5;      // the door stays open while the visitor is this close to the doorway
const SENSE_M = 2.8;     // ...and starts to open this far out when the visitor walks towards it
const LINGER_S = 0.5;    // grace before it starts to close, so a visitor turning in the doorway does not catch it
const SETTLE = 0.12;     // share of the closing time spent on the latch rebound
const SETTLE_DEG = 1.3;  // how far the leaf bounces back off the stop

const easeOutCubic = (u) => 1 - (1 - u) ** 3;
const easeInOutSine = (u) => (1 - Math.cos(Math.PI * u)) / 2;

/**
 * The angle of one leaf over time. Pure (no three.js), so it can be tested.
 * @param {object} o
 * @param {number} o.openDeg how far the leaf opens
 * @param {() => boolean} [o.reducedMotion] when true the leaf snaps open and shut
 */
export function createDoorMotion({ openDeg, reducedMotion = () => false, openS = OPEN_S, closeS = CLOSE_S, hold = HOLD_M, sense = SENSE_M }) {
  let angle = 0, want = false, quiet = LINGER_S, move = null; // move: {from, to, t, length, closing}

  function start(to) {
    const span = Math.abs(to - angle) / openDeg;
    if (span < 1e-4) { move = null; return; }
    const closing = to < angle;
    move = { from: angle, to, t: 0, closing, length: Math.max(0.25, (closing ? closeS : openS) * span) };
  }

  return {
    get angle() { return angle; },
    get open() { return want; },
    /**
     * @param {number} dt seconds
     * @param {{dist:number, approach:number, speed:number}} visitor distance to the doorway (m), how straight the visitor
     *   walks at it (-1..1) and their speed (m/s)
     * @returns {number} the leaf angle in degrees, 0 = shut
     */
    update(dt, { dist, approach, speed }) {
      const coming = dist < sense && approach > 0.35 && speed > 0.15;
      if (dist < hold || coming) { quiet = 0; if (!want) { want = true; if (!reducedMotion()) start(openDeg); } }
      else if (want && (quiet += dt) > LINGER_S) { want = false; if (!reducedMotion()) start(0); }
      if (reducedMotion()) { angle = want ? openDeg : 0; move = null; return angle; }
      if (!move) return angle;
      move.t += dt;
      const u = Math.min(1, move.t / move.length);
      if (!move.closing) angle = move.from + (move.to - move.from) * easeOutCubic(u);
      else if (u < 1 - SETTLE) angle = move.from * (1 - easeInOutSine(u / (1 - SETTLE)));
      else { const s = (u - 1 + SETTLE) / SETTLE; angle = SETTLE_DEG * Math.min(1, move.from / openDeg) * Math.sin(Math.PI * s) * (1 - s); }
      if (u >= 1) { angle = move.to; move = null; }
      return angle;
    },
  };
}

/**
 * Loads the door leaves and swings them each frame from where the visitor is and where they are heading.
 * @param {object} o
 * @param {typeof import('three')} o.THREE
 * @param {import('three').Scene} o.scene
 * @param {import('three').Object3D} o.splat the scene model; the leaves share its transform
 * @param {{pos:{x:number,z:number}}} o.state the visitor
 * @param {string} [o.url] doors.json
 * @param {() => boolean} [o.reducedMotion]
 * @param {(o: object) => import('three').Object3D} o.makeLeaf builds a splat model from {url}
 */
export async function createDoors({ THREE, scene, splat, state, url = "assets/doors.json", reducedMotion, makeLeaf }) {
  const spec = await fetch(url).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  if (!spec?.doors?.length) return { doors: [], update() {} };
  const base = new URL(url, location.href);
  const root = new THREE.Group();
  root.matrixAutoUpdate = false;
  scene.add(root);
  const doors = spec.doors.map((d) => {
    const hinge = new THREE.Vector3(...d.hinge);
    const pivot = new THREE.Group();
    pivot.position.copy(hinge);
    const leaf = makeLeaf({ url: new URL(d.leaf, base).href });
    leaf.position.copy(hinge).negate();
    pivot.add(leaf);
    root.add(pivot);
    return { name: d.name, d, pivot, axis: new THREE.Vector3(...d.axis).normalize(), floor: new THREE.Vector3(...d.floor),
      out: new THREE.Vector3(...d.out), motion: createDoorMotion({ openDeg: d.open_deg ?? 90, reducedMotion }),
      at: new THREE.Vector3(), outW: new THREE.Vector3() };
  });
  let lastX = state.pos.x, lastZ = state.pos.z, vx = 0, vz = 0;
  return {
    doors,
    /** Call once per frame after the visitor moved. */
    update(dt) {
      root.matrix.copy(splat.matrixWorld);                 // the scene model's rotation, scale and offset
      root.matrixWorldNeedsUpdate = true;
      if (dt > 0) {                                        // walking direction, smoothed over about a fifth of a second
        const k = 1 - Math.exp(-dt / 0.2);
        vx += ((state.pos.x - lastX) / dt - vx) * k; vz += ((state.pos.z - lastZ) / dt - vz) * k;
      }
      lastX = state.pos.x; lastZ = state.pos.z;
      const speed = Math.hypot(vx, vz);
      for (const door of doors) {
        door.at.copy(door.floor).applyMatrix4(root.matrix);
        door.outW.copy(door.out).transformDirection(root.matrix);  // towards the landing
        const dx = door.at.x - state.pos.x, dz = door.at.z - state.pos.z, dist = Math.hypot(dx, dz);
        const approach = speed > 1e-3 && dist > 1e-3 ? (vx * dx + vz * dz) / (speed * dist) : 0;
        const angle = door.motion.update(dt, { dist, approach, speed });
        door.pivot.quaternion.setFromAxisAngle(door.axis, THREE.MathUtils.degToRad(angle));
      }
    },
  };
}
