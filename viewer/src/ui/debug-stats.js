// Frame rate readout, hidden unless asked for (F key or ?debug).
import { setText } from "./dom.js";

/**
 * @param {object} o
 * @param {HTMLElement} o.el
 * @param {() => string} o.details extra facts appended to the frame rate
 * @param {boolean} [o.visible]
 */
export function createDebugStats({ el, details, visible = false }) {
  let frames = 0, seconds = 0;
  el.hidden = !visible;
  return {
    toggle() { el.hidden = !el.hidden; frames = 0; seconds = 0; },
    frame(dt) {
      if (el.hidden) return;
      frames++;
      seconds += dt;
      if (seconds < 0.5) return;
      setText(el, `${Math.round(frames / seconds)} fps · ${((1000 * seconds) / frames).toFixed(1)} ms · ${details()}`);
      frames = 0;
      seconds = 0;
    },
  };
}
