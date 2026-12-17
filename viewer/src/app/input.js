// Keyboard, mouse look (pointer lock with a drag fallback) and phone touch controls.
import { clamp } from "./angles.js";

const FORWARD = ["KeyW", "ArrowUp"], BACK = ["KeyS", "ArrowDown"], LEFT = ["KeyA"], RIGHT = ["KeyD"];
const TURN_LEFT = ["ArrowLeft"], TURN_RIGHT = ["ArrowRight"];
const MOVE_KEYS = new Set([...FORWARD, ...BACK, ...LEFT, ...RIGHT, ...TURN_LEFT, ...TURN_RIGHT]);
const MAX_MOUSE_STEP = 250; // pixels: some browsers report a huge jump right after capturing the pointer
const CLICK_SLOP = 6;       // pixels the mouse may travel during a press that still counts as a click

/**
 * @param {object} o
 * @param {HTMLCanvasElement} o.canvas the 3D view
 * @param {{yaw:number, pitch:number}} o.state turned by mouse and touch
 * @param {() => boolean} o.isActive false while the visitor has not entered yet
 */
export function createInput({ canvas, state, isActive }) {
  const keys = new Set();
  const touch = { move: null, look: null, x: 0, z: 0 };
  const lockable = !matchMedia("(pointer: coarse)").matches;
  const intent = { f: 0, s: 0, turn: 0, sprint: false, active: false };
  const keyListeners = [], lookListeners = [];
  let dragging = false, dragged = 0;

  function look(dx, dy, rate) {
    state.yaw -= dx * rate;
    state.pitch = clamp(state.pitch - dy * rate, -1.4, 1.4);
    if (dx || dy) lookListeners.forEach((cb) => cb());
  }

  const lockPointer = () => { try { Promise.resolve(canvas.requestPointerLock?.()).catch(() => {}); } catch { /* drag-to-look still works */ } };
  canvas.addEventListener("mousedown", () => { dragging = true; dragged = 0; });
  addEventListener("mouseup", () => { dragging = false; });
  // a plain click captures the mouse; a drag was the visitor looking around, so it leaves the mouse free
  canvas.addEventListener("click", () => { if (isActive() && lockable && dragged <= CLICK_SLOP && !document.pointerLockElement) lockPointer(); });
  addEventListener("mousemove", (e) => {
    if (!isActive() || (document.pointerLockElement !== canvas && !dragging)) return;
    dragged += Math.abs(e.movementX) + Math.abs(e.movementY);
    look(clamp(e.movementX, -MAX_MOUSE_STEP, MAX_MOUSE_STEP), clamp(e.movementY, -MAX_MOUSE_STEP, MAX_MOUSE_STEP), 0.0022);
  });

  addEventListener("keydown", (e) => {
    if (e.target.matches?.("input, select, textarea")) return;
    if (!(e.ctrlKey || e.metaKey || e.altKey)) {
      keys.add(e.code);
      if (e.code.startsWith("Arrow")) e.preventDefault();
    }
    keyListeners.forEach((cb) => cb(e));
  });
  addEventListener("keyup", (e) => keys.delete(e.code));
  addEventListener("blur", () => keys.clear());

  if (!lockable) {
    // the joystick drawn under the left thumb: its ring where the thumb landed, its knob following the drag
    const stick = document.getElementById("stick"), knob = stick?.firstElementChild;
    const stickAt = (x, y) => { if (!stick) return; stick.classList.add("on"); stick.style.transform = `translate(${x - 58}px, ${y - 58}px)`; knob.style.transform = ""; };
    const stickTo = (dx, dy) => { if (!knob) return; const r = Math.hypot(dx, dy), k = r > 44 ? 44 / r : 1; knob.style.transform = `translate(${dx * k}px, ${dy * k}px)`; };
    const stickOff = () => { if (!stick) return; stick.classList.remove("on"); stick.style.transform = knob.style.transform = ""; };
    const release = (e) => {
      for (const t of e.changedTouches) {
        if (touch.move && t.identifier === touch.move.id) { touch.move = null; touch.x = touch.z = 0; stickOff(); }
        if (touch.look && t.identifier === touch.look.id) touch.look = null;
      }
    };
    canvas.addEventListener("touchstart", (e) => { // only touches on the 3D view steer; the interface keeps its own
      for (const t of e.changedTouches) {
        const side = t.clientX < innerWidth / 2 ? "move" : "look";
        touch[side] = { id: t.identifier, x: t.clientX, y: t.clientY };
        if (side === "move" && isActive()) stickAt(t.clientX, t.clientY);
      }
    }, { passive: true });
    canvas.addEventListener("touchmove", (e) => {
      for (const t of e.changedTouches) {
        if (touch.move && t.identifier === touch.move.id) {
          touch.x = clamp((t.clientX - touch.move.x) / 60, -1, 1);
          touch.z = clamp((t.clientY - touch.move.y) / 60, -1, 1);
          stickTo(t.clientX - touch.move.x, t.clientY - touch.move.y);
        } else if (touch.look && t.identifier === touch.look.id && isActive()) {
          look(t.clientX - touch.look.x, t.clientY - touch.look.y, 0.005);
          touch.look.x = t.clientX; touch.look.y = t.clientY;
        }
      }
    }, { passive: true });
    canvas.addEventListener("touchend", release, { passive: true });
    canvas.addEventListener("touchcancel", release, { passive: true });
  }

  const held = (codes) => (codes.some((c) => keys.has(c)) ? 1 : 0);

  return {
    /** False on touch screens, where there is no mouse to capture. */
    lockable,
    isPointerLocked: () => document.pointerLockElement === canvas,
    isMoveKey: (code) => MOVE_KEYS.has(code),
    /** Called for every key press outside text fields. */
    onKey: (cb) => keyListeners.push(cb),
    /** Called whenever the visitor turns the view by hand. */
    onLook: (cb) => lookListeners.push(cb),
    /** Movement intent: forward and strafe in [-1, 1], turn (+1 left, -1 right), Shift, and whether a walk key is
     *  pressed (turning alone does not count). The object is reused. */
    move() {
      let f = held(FORWARD) - held(BACK) - touch.z;
      let s = held(RIGHT) - held(LEFT) + touch.x;
      const len = Math.hypot(f, s);
      if (len > 1) { f /= len; s /= len; }
      intent.f = f; intent.s = s;
      intent.turn = held(TURN_LEFT) - held(TURN_RIGHT);
      intent.sprint = keys.has("ShiftLeft") || keys.has("ShiftRight");
      intent.active = len > 0.01;
      return intent;
    },
  };
}
