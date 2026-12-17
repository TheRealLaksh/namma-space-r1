// Records the landing page's hero loop: the guided tour of the real model, no interface, frame by frame on a virtual
// clock (so a busy GPU cannot make it stutter). Walking plays at real speed, stops are sped up.
// Usage: node scripts/record_landing_hero.mjs <site url>/ <out.mp4> [seconds=24] [width=1280] [height=720] [first stop=3]
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { chromium } from "../video/node_modules/playwright/index.mjs";

const [base, out, secondsArg = "24", wArg = "1280", hArg = "720", START = "3"] = process.argv.slice(2); // START: first tour stop (3 = through Door B into the hall)
const seconds = Number(secondsArg), W = Number(wArg), H = Number(hArg), FPS = 30, HOLD_SPEED = 3;
const work = fs.mkdtempSync(path.join(os.tmpdir(), "landing-hero-"));
const browser = await chromium.launch({ headless: true, args: ["--use-angle=d3d11", "--ignore-gpu-blocklist", "--mute-audio", "--force_high_performance_gpu"] });
const page = await browser.newPage({ viewport: { width: W, height: H } });

// virtual clock: performance.now and requestAnimationFrame only move when told to (after loading, see below)
await page.addInitScript(() => {
  const realNow = performance.now.bind(performance);
  let virtual = false, t = 0, queue = [];
  const realRaf = window.requestAnimationFrame.bind(window);
  performance.now = () => (virtual ? t : realNow());
  window.requestAnimationFrame = (cb) => { if (!virtual) return realRaf(cb); queue.push(cb); return queue.length; };
  window.__clock = {
    go() { t = realNow(); virtual = true; },
    step(ms) { t += ms; const run = queue; queue = []; for (const cb of run) cb(t); },
  };
});
await page.goto(`${base}index.html?autostart=1&clean=1`);
await page.waitForFunction(() => window.__nammaspace?.tour?.available, null, { timeout: 240000 });
await page.addStyleTag({ content: "body > *:not(#view) { visibility: hidden !important; } #view { visibility: visible !important; }" });
await page.waitForTimeout(4000); // let the splats sort and settle in real time
await page.evaluate((at) => { window.__clock.go(); window.__nammaspace.tour.start(at); }, Number(START));
for (let i = 0; i < 30; i++) await page.evaluate(() => window.__clock.step(1000 / 30)); // first steps of the walk, not kept

const total = seconds * FPS;
for (let f = 0; f < total; f++) {
  const phase = await page.evaluate(() => window.__nammaspace.tour.phase);
  const speed = phase === "holding" ? HOLD_SPEED : 1;
  await page.evaluate((ms) => window.__clock.step(ms), (1000 / FPS) * speed);
  await page.screenshot({ path: path.join(work, `${String(f).padStart(5, "0")}.jpg`), type: "jpeg", quality: 92 });
  if (f % 60 === 0) console.log(`frame ${f}/${total} (${phase})`);
}
await browser.close();

const fade = 0.6, d = seconds;
const made = spawnSync("ffmpeg", ["-v", "error", "-y", "-framerate", String(FPS), "-i", path.join(work, "%05d.jpg"),
  "-vf", `fade=t=in:st=0:d=${fade},fade=t=out:st=${d - fade}:d=${fade},format=yuv420p`,
  "-c:v", "libx264", "-crf", "27", "-preset", "slow", "-movflags", "+faststart", "-an", out], { stdio: "inherit" });
const poster = out.replace(/\.mp4$/, ".jpg");
fs.copyFileSync(path.join(work, `${String(Math.round(total * 0.3)).padStart(5, "0")}.jpg`), poster);
console.log(`${out}: ${seconds} s at ${FPS} fps, exit ${made.status}; poster ${poster}; frames in ${work}`);
