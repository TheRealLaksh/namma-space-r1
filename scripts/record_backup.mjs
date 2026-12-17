// Records the live demo of the pitch as a video, at the pace of the script, for the day the laptop misbehaves.
// Usage: node scripts/record_backup.mjs <site url>/ <out.mp4>
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { chromium } from "../video/node_modules/playwright/index.mjs";

const [base, out] = process.argv.slice(2);
const work = fs.mkdtempSync(path.join(os.tmpdir(), "demo-backup-"));
const browser = await chromium.launch({ headless: true, args: ["--use-angle=d3d11", "--ignore-gpu-blocklist", "--mute-audio", "--force_high_performance_gpu"] });
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
await page.goto(`${base}index.html?autostart=1`);
await page.waitForFunction(() => window.__nammaspace, null, { timeout: 180000 });
await page.evaluate(() => { // a headless browser draws no mouse pointer
  const dot = document.createElement("div");
  dot.style.cssText = "position:fixed;left:0;top:0;z-index:99;width:22px;height:22px;margin:-11px;border-radius:50%;background:rgba(255,255,255,.55);box-shadow:0 0 0 2px rgba(0,0,0,.45);pointer-events:none";
  document.body.append(dot);
  addEventListener("pointermove", (e) => { dot.style.transform = `translate(${e.clientX}px,${e.clientY}px)`; }, true);
});
await page.mouse.move(960, 560);
await page.waitForTimeout(3000);

const frames = [], cdp = await page.context().newCDPSession(page);
cdp.on("Page.screencastFrame", ({ data, metadata, sessionId }) => {
  const file = path.join(work, `${String(frames.length).padStart(6, "0")}.jpg`);
  frames.push({ file, at: metadata.timestamp });
  fs.writeFile(file, Buffer.from(data, "base64"), () => {});
  cdp.send("Page.screencastFrameAck", { sessionId }).catch(() => {});
});
await cdp.send("Page.startScreencast", { format: "jpeg", quality: 92, everyNthFrame: 1 });

const started = Date.now();
const until = async (seconds) => { const left = seconds * 1000 - (Date.now() - started); if (left > 0) await page.waitForTimeout(left); };
const glide = async (x, y, ms = 700) => page.mouse.move(x, y, { steps: Math.round(ms / 16) });
const look = async (dx, ms) => { await page.mouse.down(); const n = Math.round(ms / 25), { x, y } = at; for (let i = 1; i <= n; i++) { const t = i / n, e = t * t * (3 - 2 * t); await page.mouse.move(x + dx * e, y); await page.waitForTimeout(8); } await page.mouse.up(); await page.mouse.move(x, y); };
const at = { x: 960, y: 560 };
const search = async (text) => { await page.keyboard.press("Escape"); await page.keyboard.press("/"); await page.waitForTimeout(400); await page.keyboard.press("Control+a"); await page.keyboard.type(text, { delay: 130 }); await page.waitForTimeout(500); };
const press = async (id) => { const b = await page.locator(id).boundingBox(); await glide(b.x + b.width / 2, b.y + b.height / 2); await page.waitForTimeout(250); await page.click(id); };
const arrived = () => page.waitForFunction(() => !window.__nammaspace.guide.active && !document.getElementById("card").hidden, null, { timeout: 90000 });

await page.waitForTimeout(1500); await look(-330, 3500); await page.waitForTimeout(500); await look(480, 4500); await look(-150, 1500);
await until(14); await search("washroom");
await until(28); await page.keyboard.press("Control+a"); await page.keyboard.type("stage", { delay: 130 }); await page.waitForTimeout(700); await page.keyboard.press("Enter");
await until(38); await press("#route-guide"); await arrived();
await glide(at.x, at.y); await page.waitForTimeout(1800); await look(-320, 3200); await look(620, 5000); await look(-300, 2600); await page.waitForTimeout(800);
await search("row 5"); await page.keyboard.press("Enter"); await page.waitForTimeout(3500); await press("#route-jump"); await arrived(); await page.waitForTimeout(6000);
await search("wheelchair"); await page.keyboard.press("Enter"); await page.waitForTimeout(3500); await press("#route-jump"); await arrived(); await page.waitForTimeout(6000);
await cdp.send("Page.stopScreencast");
await page.waitForTimeout(500);
await browser.close();

const list = frames.map((f, i) => `file '${f.file.replaceAll("\\", "/")}'\nduration ${Math.max(0.001, (frames[i + 1]?.at ?? f.at + 0.04) - f.at).toFixed(4)}`).join("\n");
fs.writeFileSync(path.join(work, "list.txt"), list);
const made = spawnSync("ffmpeg", ["-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", path.join(work, "list.txt"), "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-movflags", "+faststart", out], { stdio: "inherit" });
const length = frames.at(-1).at - frames[0].at;
console.log(`${out}: ${length.toFixed(0)} s, ${(frames.length / length).toFixed(0)} pictures a second, exit ${made.status}`);
