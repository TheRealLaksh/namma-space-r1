// The loading screen: download progress, preparing, ready, and a clear explanation when something fails.
import { $, esc, setText } from "./dom.js";

const MB = 1048576;
// the Parallax mark (a far layer and a near one) set into the welcome headline
const MARK = `<svg class="title-mark" viewBox="0 0 32 32" aria-hidden="true"><rect x="3" y="3" width="17" height="17" rx="4.5" fill="none" stroke="currentColor" stroke-width="2.2" opacity=".55"/><rect x="11" y="11" width="18" height="18" rx="4.5" fill="#ff7a3d"/></svg>`;

/** @param {{onEnter: (tour?: boolean) => void, focus?: boolean}} o `focus: false` inside another site's page: never take its keys */
export function createSplash({ onEnter, focus = true }) {
  const el = $("splash"), bar = $("bar"), fill = bar.firstElementChild, go = $("go"), goTour = $("go-tour"), retry = $("retry");
  go.addEventListener("click", () => onEnter());
  goTour.addEventListener("click", () => onEnter(true));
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
    /** The model is up: it shows behind the welcome. `welcome` names the venue and says whether it has a tour. */
    ready(info, welcome = null) {
      el.classList.add("ready");
      if (welcome) {
        el.classList.add("welcome");
        $("splash-title").innerHTML = `${MARK}Parallax`; // the product first, the venue under it
        setText($("splash-venue"), welcome.title);
        $("splash-venue").hidden = false;
        setText($("splash-lead"), welcome.lead);
        goTour.hidden = !welcome.tour;
        const stats = $("splash-stats");
        stats.innerHTML = (welcome.stats || []).map(([value, what]) => `<div><dt>${esc(what)}</dt><dd>${esc(value)}</dd></div>`).join("");
        stats.hidden = !welcome.stats?.length;
        $("splash-keys").hidden = false;
      }
      status("Ready to walk in.");
      detail(info);
      go.disabled = false;
      if (focus) go.focus({ preventScroll: true });
    },
    /** Show why the scene cannot be shown, with a way to try again when that could help. */
    fail(title, explanation, { canRetry = true } = {}) {
      el.hidden = false;
      el.classList.add("failed");
      el.classList.remove("ready");
      setText($("splash-title"), title);
      $("splash-venue").hidden = true;
      status(explanation);
      detail("");
      el.classList.remove("welcome");
      go.hidden = goTour.hidden = $("splash-keys").hidden = $("splash-stats").hidden = true;
      retry.hidden = !canRetry;
      if (canRetry && focus) retry.focus({ preventScroll: true });
    },
    hide() { el.hidden = true; },
  };
}
