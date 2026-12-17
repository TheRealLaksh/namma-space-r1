// The guided tour: walks from stop to stop, shows a caption at each, waits, and goes on. No DOM here, so it runs in
// `node --test`. The screen is ui/tour-bar.js; the walking is the same route session every other route uses.

const HOLD_S = 7;          // seconds at a stop when the venue file gives none
const PACE = 1.9;          // metres per second between stops: a brisk walk, so the tour stays short
const DRIFT = 0.05;        // radians per second the view pans while a caption is read
const LOOK_AFTER_S = 2.2;  // seconds at a stop before the view turns to what the stop says to look at
const SETTLE_S = 1.2;      // seconds the arrival turn needs before the pan starts

/**
 * @typedef {{id:string, title?:string, caption:string, hold?:number, pan?:number, look?:string}} Stop
 * @param {object} o
 * @param {Stop[]} o.stops from the venue file; a stop whose place is unknown is left out
 * @param {(id:string) => object|null} o.lookup
 * @param {(target:object, opts:{speed:number}) => boolean} o.walkTo start walking there; false when there is no way
 * @param {() => void} o.halt stop walking, keep nothing on screen
 * @param {(yaw:number) => void} [o.drift] turn the view by this many radians
 * @param {(target:object) => void} [o.face] turn the view to a place
 * @param {(view:{index:number, count:number, stop:Stop, name:string, phase:string}|null) => void} o.show null hides it
 */
export function createTour({ stops, lookup, walkTo, halt, drift = () => {}, face = () => {}, show }) {
  const known = (stops ?? []).map((stop) => ({ stop, target: lookup(stop.id) })).filter((s) => s.target);
  let index = -1, phase = "off", left = 0, stood = 0, faced = false, resumeTo = "walking";

  const render = () => show(phase === "off" ? null : { index, count: known.length, stop: known[index].stop, name: known[index].stop.title ?? known[index].target.name, phase });

  function hold() {
    phase = "holding";
    left = known[index].stop.hold ?? HOLD_S;
    stood = 0;
    faced = false;
    render();
  }
  function visit(i) {
    index = i;
    phase = "walking";
    render();
    if (!walkTo(known[i].target, { speed: PACE })) hold(); // no way there from here: tell it from where you stand
  }
  function end() {
    if (phase === "off") return;
    phase = "off";
    halt();
    render();
  }
  function step(by) {
    if (phase === "off") return;
    const to = index + by;
    if (to >= known.length) { end(); return; }
    halt();
    visit(Math.max(0, to));
  }

  return {
    get available() { return known.length > 0; },
    get running() { return phase !== "off"; },
    get phase() { return phase; },
    get index() { return index; },
    start(at = 0) { if (known.length) visit(at); },
    end,
    next: () => step(1),
    back: () => step(-1),
    pause() {
      if (phase !== "walking" && phase !== "holding") return false;
      resumeTo = phase;
      phase = "paused";
      if (resumeTo === "walking") halt();
      render();
      return true;
    },
    resume() {
      if (phase !== "paused") return;
      if (resumeTo === "walking") visit(index); else { phase = "holding"; render(); }
    },
    /** The route session arrived somewhere. Returns true when it was this tour's stop, which then needs no place card. */
    arrived(target) {
      if (phase !== "walking" || target !== known[index].target) return false;
      hold();
      return true;
    },
    update(dt) {
      if (phase !== "holding") return;
      left -= dt;
      stood += dt;
      const { look } = known[index].stop;
      if (look && !faced && stood > LOOK_AFTER_S) {
        faced = true;
        const target = lookup(look);
        if (target) face(target);
      }
      if (stood > SETTLE_S) drift((known[index].stop.pan ?? DRIFT) * dt);
      if (left <= 0) step(1);
    },
  };
}
