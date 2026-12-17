// Stills for the pitch from the running viewer: the title picture and the walkable map with the star route.
// Usage: node scripts/pitch_stills.mjs <viewer url> <out folder>
import fs from "node:fs";
import { chromium } from "../video/node_modules/playwright/index.mjs";
const [url, out] = process.argv.slice(2);
fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ headless: true, args: ["--use-angle=d3d11", "--ignore-gpu-blocklist", "--mute-audio", "--force_high_performance_gpu"] });
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
await page.goto(`${url}?autostart=1&clean=1`);
await page.waitForFunction(() => window.__nammaspace, null, { timeout: 180000 });
await page.addStyleTag({ content: "#search,#map,#labels,#toast,#route,#card{display:none!important}" });
// title: from the stage, looking back over the seats
await page.evaluate(async () => {
  const n = window.__nammaspace, a = n.store.get("door-a").position, b = n.store.get("door-b").position, s = n.store.get("stage").position;
  const w = Math.hypot(b[0] - a[0], b[2] - a[2]), ux = (b[0] - a[0]) / w, uz = (b[2] - a[2]) / w;
  let fx = -uz, fz = ux; if ((s[0] - a[0]) * fx + (s[2] - a[2]) * fz < 0) { fx = -fx; fz = -fz; }
  const q = window.__q ?? 9.6, p = w / 2;
  n.state.pos.x = a[0] + ux * p + fx * q; n.state.pos.z = a[2] + uz * p + fz * q; n.state.yaw = Math.atan2(fx, fz); n.state.pitch = -0.05;
  await new Promise((f) => setTimeout(f, 4000));
});
await page.screenshot({ path: `${out}/hero.png` });
// the map: stage at the top like the other plans
const dataUrl = await page.evaluate(async () => {
  const n = window.__nammaspace, g = n.grid, { planRoute } = await import("./src/nav/planner.js"), { planCells } = await import("./src/ui/map-projection.js");
  const from = n.store.get("lifts").approach, to = n.store.get("stage").approach, r = planRoute(g, from, to);
  const plan = planCells(g), turned = n.store.get("stage").position[2] > n.store.get("lifts").position[2]; // the stage goes to the top
  const k = 4, c = document.createElement("canvas"); c.width = g.w * k; c.height = g.h * k;
  const x = c.getContext("2d"); x.fillStyle = "#0e1116"; x.fillRect(0, 0, c.width, c.height);
  for (let iz = 0; iz < g.h; iz++) for (let ix = 0; ix < g.w; ix++) {
    if (!plan[g.index(ix, iz)]) continue;
    const s = g.stateAt(ix, iz), nav = g.isNavigable(ix, iz);
    if (nav) { const [wx, wz] = g.cellCenter(ix, iz), h = g.floorAt(wx, wz), t = Math.max(0, Math.min(1, (h + 0.8) / 2)); x.fillStyle = `rgb(${Math.round(52 + 70 * t)},${Math.round(116 + 84 * t)},${Math.round(82 + 46 * t)})`; }
    else if (s === 2) x.fillStyle = "#4a5365"; else x.fillStyle = "#232b36";
    x.fillRect((turned ? g.w - 1 - ix : ix) * k, (turned ? g.h - 1 - iz : iz) * k, k, k);
  }
  const P = (p) => { const a = ((p.x - g.x0) / g.res) * k, b = ((p.z - g.z0) / g.res) * k; return turned ? [c.width - a, c.height - b] : [a, b]; };
  for (const [w, col] of [[26, "#0e1116"], [14, "#ff7a3d"]]) { x.beginPath(); r.path.forEach((p, i) => (i ? x.lineTo(...P(p)) : x.moveTo(...P(p)))); x.lineWidth = w; x.lineJoin = x.lineCap = "round"; x.strokeStyle = col; x.stroke(); }
  for (const p of [r.path[0], r.path.at(-1)]) { x.beginPath(); x.arc(...P(p), 22, 0, 7); x.fillStyle = "#eef1f5"; x.fill(); x.beginPath(); x.arc(...P(p), 13, 0, 7); x.fillStyle = "#ff7a3d"; x.fill(); }
  let x0 = c.width, y0 = c.height, x1 = 0, y1 = 0; // cut the empty margin off
  for (let i = 0; i < plan.length; i++) if (plan[i]) { const ix = i % g.w, iz = Math.floor(i / g.w), a = (turned ? g.w - 1 - ix : ix) * k, b = (turned ? g.h - 1 - iz : iz) * k; x0 = Math.min(x0, a); x1 = Math.max(x1, a + k); y0 = Math.min(y0, b); y1 = Math.max(y1, b + k); }
  const cut = document.createElement("canvas"), m = 24; cut.width = x1 - x0 + 2 * m; cut.height = y1 - y0 + 2 * m;
  const y = cut.getContext("2d"); y.fillStyle = "#0e1116"; y.fillRect(0, 0, cut.width, cut.height); y.drawImage(c, x0, y0, x1 - x0, y1 - y0, m, m, x1 - x0, y1 - y0);
  return { png: cut.toDataURL("image/png"), length: r.length };
});
fs.writeFileSync(`${out}/walkmap.png`, Buffer.from(dataUrl.png.split(",")[1], "base64"));
console.log("lift to stage", dataUrl.length.toFixed(1), "m");
await browser.close();
