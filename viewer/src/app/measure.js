// Two-point measuring tool for setting the real scale: pick both ends of a known length (a tape measure on the floor,
// a door height), type the real length, and copy the command that makes pipeline/rescale_config.py apply it.
import { $ } from "../ui/dom.js";

/** @param {{toast:(text:string) => void, onStart:() => void}} o `onStart` opens the panel that shows the readout */
export function createMeasure({ toast, onStart }) {
  let on = false;
  let a = null;
  let distance = null;

  function paint() {
    const out = $("measure-out");
    if (!on) out.innerHTML = `Press <kbd>K</kbd> to measure a known length and fix the scale.`;
    else if (!a) out.innerHTML = `Aim at the <b>first</b> end and press <kbd>E</kbd>.`;
    else if (distance === null) out.innerHTML = `Now aim at the <b>second</b> end and press <kbd>E</kbd>.`;
    else out.innerHTML = `Model distance <b>${distance.toFixed(3)} m</b>. Type the real length below.`;
  }
  /** The factor to apply: real length / measured model length, or null if either is missing. */
  const factor = () => { const real = parseFloat($("real").value); return distance && real > 0 ? real / distance : null; };

  $("apply-scale").addEventListener("click", async () => {
    const f = factor();
    if (!f) { toast("Measure two points and type the real length first"); return; }
    const command = `python pipeline/rescale_config.py viewer/assets/config.json ${f.toFixed(5)}`;
    try { await navigator.clipboard.writeText(command); toast(`Scale factor ${f.toFixed(4)}: command copied`); } catch { prompt("Run this command", command); }
  });
  paint();

  return {
    get active() { return on; },
    toggle() {
      on = !on; a = null; distance = null;
      if (on) onStart();
      paint();
      toast(on ? "Measure: press E on both ends of a known length" : "Measuring off");
    },
    pick(p) {
      if (!a || distance !== null) { a = p; distance = null; }
      else distance = Math.hypot(p.x - a.x, p.y - a.y, p.z - a.z);
      paint();
    },
  };
}
