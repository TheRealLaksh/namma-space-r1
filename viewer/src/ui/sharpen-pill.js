// After Enter, while the detail parts of a big model are still streaming in: "Sharpening the venue: 2 of 4 parts · 61 %".
// It stays small and out of the way, never takes clicks, and fades out once every part is in.
import { $, setText } from "./dom.js";

/** @param {{loading: ReturnType<import("../app/load-progress.js").createLoadProgress>, enabled: boolean, reducedMotion: () => boolean}} o */
export function createSharpenPill({ loading, enabled, reducedMotion }) {
  const el = $("sharpen"), text = $("sharpen-text");
  let shown = false, queued = false;

  function render() {
    queued = false;
    if (!shown) return;
    const { partsLoaded, partsTotal, bytesLoaded, bytesTotal } = loading.state;
    if (loading.allDone) {
      if (el.hidden || el.classList.contains("gone")) return;
      setText(text, "Venue at full detail");
      if (reducedMotion()) { el.hidden = true; return; }
      setTimeout(() => el.classList.add("gone"), 900);       // a beat to read it, then fade
      setTimeout(() => { el.hidden = true; }, 900 + 700);
      return;
    }
    const pct = bytesTotal ? Math.min(99, Math.floor((100 * bytesLoaded) / bytesTotal)) : 0;
    el.style.setProperty("--p", String(pct / 100));
    setText(text, `Sharpening the venue: ${partsLoaded} of ${partsTotal} parts · ${pct} %`); // parts already in
  }
  loading.onChange(() => { if (shown && !queued) { queued = true; requestAnimationFrame(render); } });

  return {
    /** Called on Enter: show the pill if there is still detail on its way. */
    show() {
      if (!enabled || loading.files.length < 2 || loading.allDone || shown) return;
      shown = true;
      el.hidden = false;
      render();
    },
  };
}
