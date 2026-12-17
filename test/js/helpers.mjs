// Test helpers. Build a NavGrid from an ASCII map: "#" wall, "." free, " " unknown. Row 0 has the smallest z.
import { NavGrid, FREE, OCCUPIED, UNKNOWN } from "../../viewer/src/nav/grid.js";

export function gridFromAscii(rows, { res = 0.1, origin = [0, 0], agentRadius = 0.1 } = {}) {
  const h = rows.length, w = rows[0].length;
  const states = new Uint8Array(w * h);
  rows.forEach((row, z) => [...row].forEach((c, x) => { states[z * w + x] = c === "#" ? OCCUPIED : c === "." ? FREE : UNKNOWN; }));
  const navigable = Uint8Array.from(states, (s) => (s === FREE ? 1 : 0));
  return new NavGrid({ res, origin, size: [w, h], states, navigable, agentRadius });
}

/** Deterministic pseudo random numbers so tests never flake. */
export function rng(seed = 1) {
  let s = seed >>> 0;
  return () => ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 2 ** 32);
}
