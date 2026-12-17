// Calibration panel (press C): rotation, scale, eye height and speed, with a button that copies config.json.
import { MathUtils } from "three";
import { $ } from "../ui/dom.js";

/** @param {{cfg:object, state:object, viewer:{applyTransform:() => void}, getBounds:() => number[]}} o */
export function createCalibration({ cfg, state, viewer, getBounds }) {
  const panel = $("cal");
  const sliders = { rx: ["rotation", 0], ry: ["rotation", 1], rz: ["rotation", 2], sc: ["scale"], ey: ["eyeY"], sp: ["speed"] };
  for (const [id, [key, i]] of Object.entries(sliders)) {
    const slider = $(id), readout = slider.nextElementSibling;
    const value = i === undefined ? cfg[key] : cfg[key][i];
    slider.value = value;
    readout.textContent = Number(value).toFixed(1);
    slider.addEventListener("input", () => {
      const v = parseFloat(slider.value);
      if (i === undefined) cfg[key] = v; else cfg[key][i] = v;
      readout.textContent = v.toFixed(1);
      viewer.applyTransform();
    });
  }
  $("copy").addEventListener("click", async () => {
    const out = { rotation: cfg.rotation, scale: cfg.scale, offset: cfg.offset, eyeY: cfg.eyeY, start: [state.pos.x, state.pos.z], startYaw: MathUtils.radToDeg(state.yaw), speed: cfg.speed, bounds: getBounds() };
    const text = JSON.stringify(out, null, 2);
    try { await navigator.clipboard.writeText(text); $("copy").textContent = "Copied"; } catch { prompt("config.json", text); }
    setTimeout(() => ($("copy").textContent = "Copy config.json"), 1200);
  });
  return {
    open() { panel.hidden = false; },
    toggle() { panel.hidden = !panel.hidden; },
  };
}
