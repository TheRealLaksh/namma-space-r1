// Pre-submission check of a deployed viewer: the page and every asset it needs must answer 200 with a sensible size.
// Usage: node scripts/check_live.mjs https://your-viewer.pages.dev
const base = (process.argv[2] || "").replace(/\/$/, "");
if (!base) { console.error("usage: node scripts/check_live.mjs <viewer url>"); process.exit(2); }
const need = [
  ["/", 2_000], ["/styles.css", 500], ["/src/main.js", 500], ["/assets/config.json", 50],
  ["/assets/scene.spz", 1_000_000], ["/assets/nav.json", 500], ["/assets/pois.json", 50],
  ["/vendor/spark.module.js", 100_000], ["/vendor/three.module.js", 100_000],
];
let bad = 0;
for (const [path, minBytes] of need) {
  const t0 = performance.now();
  const res = await fetch(base + path, { cache: "no-store" }).catch((e) => ({ ok: false, status: String(e.message) }));
  const size = res.ok ? (await res.arrayBuffer()).byteLength : 0;
  const ok = res.ok && size >= minBytes;
  if (!ok) bad++;
  console.log(`${ok ? "PASS" : "FAIL"}  ${String(res.status).padEnd(4)} ${String(size).padStart(9)} B  ${Math.round(performance.now() - t0).toString().padStart(5)} ms  ${path}`);
}
console.log(bad ? `\n${bad} problem(s): do not submit this link` : "\nall assets reachable");
process.exit(bad ? 1 : 0);
