// Pictures of both hall doors from the same standing places, for before/after comparison.
// Usage: node scripts/door_views.mjs <site folder> <out folder>
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { chromium } from "../video/node_modules/playwright/index.mjs";
const [site, out] = process.argv.slice(2);
fs.mkdirSync(out, { recursive: true });
const types = { ".js": "text/javascript", ".html": "text/html", ".css": "text/css", ".json": "application/json" };
const server = http.createServer((req, res) => {
  const f = path.join(site, decodeURIComponent(req.url.split("?")[0]));
  if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "Content-Type": types[path.extname(f)] ?? "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
}).listen(0);
const VIEWS = [["hall-far", 3.2, 0.35, 0], ["hall-near", 1.7, 0.1, 0], ["landing", -1.5, 0.15, 0], ["steps", -3.4, 0, 0], ["lobby", -6.0, 0, 0], ["side", 2.0, 1.6, 0]]; // name, metres towards the stage, metres sideways (towards the other door)
const browser = await chromium.launch({ headless: true, args: ["--use-angle=d3d11", "--ignore-gpu-blocklist", "--mute-audio", "--force_high_performance_gpu"] });
const page = await browser.newPage({ viewport: { width: 1600, height: 900 } });
await page.goto(`http://localhost:${server.address().port}/index.html?autostart=1&clean=1`);
await page.waitForFunction(() => window.__nammaspace, null, { timeout: 240000 });
await page.addStyleTag({ content: "#search,#map,#labels,#toast,#route,#card{display:none!important}" });
for (const [door, other] of [["door-a", "door-b"], ["door-b", "door-a"]]) for (const [name, q, p] of VIEWS) {
  const at = await page.evaluate(async ([door, other, q, p]) => {
    const n = window.__nammaspace, a = n.store.get(door).position, b = n.store.get(other).position, s = n.store.get("stage").position;
    const w = Math.hypot(b[0] - a[0], b[2] - a[2]), ux = (b[0] - a[0]) / w, uz = (b[2] - a[2]) / w;
    let fx = -uz, fz = ux; if ((s[0] - a[0]) * fx + (s[2] - a[2]) * fz < 0) { fx = -fx; fz = -fz; }
    const x = a[0] + ux * p + fx * q, z = a[2] + uz * p + fz * q;
    n.state.pos.x = x; n.state.pos.z = z;
    n.state.yaw = Math.atan2(-(a[0] - x), -(a[2] - z)); n.state.pitch = 0;
    await new Promise((f) => setTimeout(f, 1500));
    n.state.pitch = Math.atan2(a[1] - 0.25 - n.state.pos.y, Math.hypot(a[0] - x, a[2] - z));
    await new Promise((f) => setTimeout(f, 2500));
    return [n.state.pos.x, n.state.pos.y, n.state.pos.z].map((v) => +v.toFixed(2));
  }, [door, other, q, p]);
  await page.screenshot({ path: `${out}/${door}-${name}.jpg`, type: "jpeg", quality: 92 });
  console.log(door, name, at.join(" "));
}
await browser.close(); server.close();
