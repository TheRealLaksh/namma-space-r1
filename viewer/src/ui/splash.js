// The loading screen: download progress, preparing, ready, and a clear explanation when something fails.
import { $, setText } from "./dom.js";

const MB = 1048576;

/** @param {{onEnter: () => void}} o */
export function createSplash({ onEnter }) {
  const el = $("splash"), bar = $("bar"), fill = bar.firstElementChild, go = $("go"), retry = $("retry");
  go.addEventListener("click", () => onEnter());
  retry.addEventListener("click", () => location.reload());

  const status = (text) => setText($("msg"), text);
  const detail = (text) => setText($("load-detail"), text);

  return {
    /** Bytes of the model received so far; `total` is 0 when the server does not say. */
    progress(loaded, total) {
      bar.classList.toggle("unknown", !total);
      if (total) {
        const pct = Math.min(100, Math.round((100 * loaded) / total));
        fill.style.transform = `scaleX(${pct / 100})`;
        bar.setAttribute("aria-valuenow", String(pct));
        detail(`${(loaded / MB).toFixed(1)} of ${(total / MB).toFixed(1)} MB`);
        if (pct === 100) status("Preparing the 3D scene…");
      } else if (loaded) detail(`${(loaded / MB).toFixed(1)} MB received`);
    },
    ready(info) {
      el.classList.add("ready");
      status("Ready to walk in.");
      detail(info);
      go.disabled = false;
      go.focus({ preventScroll: true });
    },
    /** Show why the scene cannot be shown, with a way to try again when that could help. */
    fail(title, explanation, { canRetry = true } = {}) {
      el.hidden = false;
      el.classList.add("failed");
      el.classList.remove("ready");
      setText($("splash-title"), title);
      status(explanation);
      detail("");
      go.hidden = true;
      retry.hidden = !canRetry;
      if (canRetry) retry.focus({ preventScroll: true });
    },
    hide() { el.hidden = true; },
  };
}
