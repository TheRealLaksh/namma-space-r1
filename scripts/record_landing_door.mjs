// Records the landing page's door clip: the visitor walks up to a hall door, the leaf swings open, the visitor backs
// away and it shuts again (start = end, so it loops). Frame by frame on a virtual clock, no interface.
// Usage: node scripts/record_landing_door.mjs <site url>/ <out.mp4> [door 0|1] [width=960] [height=540]
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { chromium } from "../video/node_modules/playwright/index.mjs";

const [base, out, doorArg = "0", wArg = "960", hArg = "540"] = process.argv.slice(2);
const which = Number(doorArg), W = Number(wArg), H = Number(hArg), FPS = 30;
const BACK = Number(process.env.BACK ?? 4.6), NEAR = Number(process.env.NEAR ?? 1.3), PACE = 1.0; // metres from the doorway at the start and at the closest point; walking pace m/s
const walkS = (BACK - NEAR) / PACE;
// timeline in seconds: stand, walk in, stand while it is open, back away, stand while it shuts
const plan = [["stand", 1.0], ["in", walkS], ["stand", 2.2], ["out", walkS], ["stand", 2.4]];
const work = fs.mkdtempSync(path.join(os.tmpdir(), "landing-door-"));
const browser = await chromium.launch({ headless: true, args: ["--use-angle=d3d11", "--ignore-gpu-blocklist", "--mute-audio", "--force_high_performance_gpu"] });
const page = await browser.newPage({ viewport: { width: W, height: H } });
await page.addInitScript(() => {
  const realNow = performance.now.bind(performance), realRaf = window.requestAnimationFrame.bind(window);
  let virtual = false, t = 0, queue = [];
  performance.now = () => (virtual ? t : realNow());
  window.requestAnimationFrame = (cb) => { if (!virtual) return realRaf(cb); queue.push(cb); return queue.length; };
  window.__clock = { go() { t = realNow(); virtual = true; }, step(ms) { t += ms; const run = queue; queue = []; for (const cb of run) cb(t); } };
});
await page.goto(`${base}index.html?autostart=1&clean=1`);
await page.waitForFunction(() => window.__nammaspace?.doors?.length > 0, null, { timeout: 240000 });
await page.addStyleTag({ content: "body > *:not(#view) { visibility: hidden !important; } #view { visibility: visible !important; }" });
await page.evaluate(({ i, back }) => {
  const n = window.__nammaspace, d = n.doors[i], [ox, oz] = d.out, len = Math.hypot(ox, oz);
  window.__walk = { ux: ox / len, uz: oz / len, x0: d.at[0] - (ox / len) * back, z0: d.at[1] - (oz / len) * back };
  const place = (s) => { n.state.pos.x = window.__walk.x0 + window.__walk.ux * s; n.state.pos.z = window.__walk.z0 + window.__walk.uz * s; };
  window.__place = place;
  place(0); n.state.yaw = Math.atan2(-ox, -oz); n.state.pitch = -0.04;
}, { i: which, back: BACK });
await page.waitForTimeout(5000); // splats sort, leaf settles shut
await page.evaluate(() => window.__clock.go());

let f = 0, s = 0;
const ease = (x) => x * x * (3 - 2 * x);
for (const [kind, dur] of plan) {
  const n = Math.round(dur * FPS);
  for (let i = 0; i < n; i++, f++) {
    const u = (i + 1) / n;
    if (kind === "in") s = (BACK - NEAR) * ease(u);
    if (kind === "out") s = (BACK - NEAR) * (1 - ease(u));
    await page.evaluate((v) => { window.__place(v); window.__clock.step(1000 / 30); }, s);
    await page.screenshot({ path: path.join(work, `${String(f).padStart(5, "0")}.jpg`), type: "jpeg", quality: 92 });
  }
  const angle = await page.evaluate((i) => window.__nammaspace.doors[i].angle, which);
  console.log(`${kind} done at frame ${f}: leaf at ${angle.toFixed(1)} deg`);
}
await browser.close();
const made = spawnSync("ffmpeg", ["-v", "error", "-y", "-framerate", String(FPS), "-i", path.join(work, "%05d.jpg"),
  "-vf", "format=yuv420p", "-c:v", "libx264", "-crf", "27", "-preset", "slow", "-movflags", "+faststart", "-an", out], { stdio: "inherit" });
fs.copyFileSync(path.join(work, `${String(Math.round(FPS * (1 + walkS + 1))).padStart(5, "0")}.jpg`), out.replace(/\.mp4$/, ".jpg"));
console.log(`${out}: ${(f / FPS).toFixed(1)} s, exit ${made.status}; frames in ${work}`);
