// The loading screen: download progress, preparing, ready, and a clear explanation when something fails.
import { $, esc, setText } from "./dom.js";

const MB = 1e6; // decimal megabytes, as file sizes are quoted elsewhere ("85 MB")

/** "5.08 million splats" */
export function splatWords(n) {
  return n >= 1e6 ? `${(n / 1e6).toFixed(2)} million splats` : `${Math.round(n).toLocaleString("en")} splats`;
}

/** "about 8 s", "about 45 s", "about 2 min": rounder as the wait grows, so the number does not flicker. */
export function aboutTime(seconds) {
  if (seconds < 1.5) return "a moment";
  if (seconds < 10) return `about ${Math.ceil(seconds)} s`;
  if (seconds < 55) return `about ${Math.round(seconds / 5) * 5} s`;
  const min = seconds / 60;
  return min < 1.75 ? "about a minute" : `about ${Math.round(min)} min`;
}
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

  const mb = (bytes) => (bytes / MB).toFixed(1);
  let tracked = null, intro = "";

  /** One line that says what is coming and that it is worth the wait; the numbers come from the config and the files. */
  function introLine(loading, splatTotal) {
    const many = loading.files.length > 1;
    const size = loading.totalKnown && loading.state.bytesTotal ? `about ${Math.round(loading.state.bytesTotal / MB)} MB` : "";
    const what = [splatTotal ? splatWords(splatTotal) : "", size].filter(Boolean).join(", ");
    return `${many ? "Loading the full-detail venue" : "Loading the venue"}${what ? `: ${what}` : ""}. ${many || loading.state.bytesTotal > 40 * MB ? "This can take a minute on slower connections." : ""}`.trim();
  }

  function render() {
    const { files, state } = tracked.loading;
    const first = files[0];
    if (!el.classList.contains("ready")) {
      const line = introLine(tracked.loading, tracked.splatTotal);
      if (line !== intro) status((intro = line));
      const known = state.bytesTotal > 0;
      bar.classList.toggle("unknown", !known);
      if (known) {
        const frac = Math.min(1, state.bytesLoaded / state.bytesTotal);
        fill.style.transform = `scaleX(${frac})`;
        bar.setAttribute("aria-valuenow", String(Math.round(100 * frac)));
        // the mark on the bar: where the first file ends and the Enter button wakes up
        const gate = files.length > 1 && first.total && tracked.loading.totalKnown ? first.total / state.bytesTotal : 0;
        bar.style.setProperty("--gate", String(gate));
        bar.classList.toggle("gated", gate > 0 && gate < 1);
      }
      const speed = tracked.loading.speed();
      detail([known ? `${mb(state.bytesLoaded)} of ${mb(state.bytesTotal)} MB` : state.bytesLoaded ? `${mb(state.bytesLoaded)} MB received` : "",
        speed ? `${(speed / MB).toFixed(1)} MB/s` : ""].filter(Boolean).join(" · "));
      if (first.total && first.loaded >= first.total) eta("Preparing the 3D scene…");
      else {
        const toEnter = tracked.loading.secondsFor(first.total - first.loaded);
        const toAll = tracked.loading.totalKnown ? tracked.loading.secondsFor(state.bytesTotal - state.bytesLoaded) : null;
        if (!first.total || toEnter === null) eta(files.length > 1 ? "You can walk in once the first part is here; the rest streams in after." : "");
        else if (files.length > 1) eta(`Ready to walk in: ${aboutTime(toEnter)}${toAll !== null ? ` · full detail: ${aboutTime(toAll)}` : ""}`);
        else eta(`Time left: ${aboutTime(toEnter)}`);
      }
    }
    // after the welcome appears: the parts still on their way
    const left = files.length - state.partsLoaded;
    const bg = $("load-bg");
    bg.hidden = !el.classList.contains("ready") || files.length < 2 || left === 0;
    if (!bg.hidden) {
      const rest = Math.max(0, state.bytesTotal - state.bytesLoaded);
      setText(bg, `Full detail is still arriving: ${left} more ${left === 1 ? "part" : "parts"}${rest ? `, ${Math.round(rest / MB)} MB` : ""}. Walk in now; the venue keeps sharpening in the background.`);
    }
  }
  const eta = (text) => setText($("load-eta"), text);

  return {
    /** Follow every model file (load-progress.js): bytes, speed, time left, and what keeps loading after Enter. */
    track(loading, { splatTotal = null } = {}) {
      tracked = { loading, splatTotal };
      let queued = false;
      loading.onChange(() => { // at most one redraw per frame however often the files report
        if (queued) return;
        queued = true;
        requestAnimationFrame(() => { queued = false; render(); });
      });
      render();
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
      if (tracked) render();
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
      eta("");
      $("load-bg").hidden = true;
      el.classList.remove("welcome");
      go.hidden = goTour.hidden = $("splash-keys").hidden = $("splash-stats").hidden = true;
      retry.hidden = !canRetry;
      if (canRetry && focus) retry.focus({ preventScroll: true });
    },
    hide() { el.hidden = true; },
  };
}
