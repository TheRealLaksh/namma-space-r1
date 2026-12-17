// The controls help: shown on a first visit, and again from the help button or the "?" key.
import { $ } from "./dom.js";

const SEEN = "namma-space:help-seen";

/** Wire the help dialog. The browser's dialog keeps focus inside it and closes it on Escape. */
export function createHelp() {
  const el = $("help");
  const seen = () => { try { return localStorage.getItem(SEEN) === "1"; } catch { return false; } };
  const open = () => { if (!el.open) { if (document.pointerLockElement) document.exitPointerLock(); el.showModal(); } };
  const close = () => { if (el.open) el.close(); };

  el.addEventListener("close", () => {
    document.activeElement?.blur?.(); // so Enter and Space steer the scene again, not a button
    try { localStorage.setItem(SEEN, "1"); } catch { /* private mode: it shows again next time */ }
  });
  $("help-close").addEventListener("click", close);
  $("help-open").addEventListener("click", open);

  return {
    open,
    close,
    openOnFirstVisit() { if (!seen()) open(); },
    get isOpen() { return el.open; },
  };
}
