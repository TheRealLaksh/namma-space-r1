// The strip at the bottom of the screen while the guided tour runs: caption, progress and controls.
import { $, icon, setText } from "./dom.js";

/** @param {{onPause:() => void, onResume:() => void, onNext:() => void, onBack:() => void, onEnd:() => void}} o */
export function createTourBar({ onPause, onResume, onNext, onBack, onEnd }) {
  const el = $("tour"), play = $("tour-play"), dots = $("tour-dots");
  let paused = false;
  play.addEventListener("click", () => (paused ? onResume() : onPause()));
  $("tour-next").addEventListener("click", onNext);
  $("tour-back").addEventListener("click", onBack);
  $("tour-end").addEventListener("click", onEnd);
  return {
    show(view) {
      el.hidden = !view;
      document.body.classList.toggle("touring", Boolean(view));
      if (!view) return;
      const { index, count, stop, name, phase } = view;
      paused = phase === "paused";
      setText($("tour-count"), `Stop ${index + 1} of ${count}${phase === "walking" ? " · on the way" : paused ? " · paused" : ""}`);
      setText($("tour-name"), name);
      setText($("tour-caption"), stop.caption);
      play.innerHTML = icon(paused ? "play" : "pause");
      play.setAttribute("aria-label", paused ? "Continue the tour" : "Pause the tour");
      $("tour-back").disabled = index === 0;
      if (dots.children.length !== count) dots.innerHTML = "<i></i>".repeat(count);
      [...dots.children].forEach((dot, i) => { dot.className = i < index ? "done" : i === index ? "now" : ""; });
    },
  };
}
