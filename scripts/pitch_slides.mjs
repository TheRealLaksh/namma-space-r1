// Pictures of every slide, with a check that nothing runs off the screen. Usage: node scripts/pitch_slides.mjs <out folder> <site url>/
import { chromium } from "../video/node_modules/playwright/index.mjs";
import fs from "node:fs"; const out = process.argv[2], base = process.argv[3]; fs.mkdirSync(out, { recursive: true });
const b = await chromium.launch({ headless: true, args: ["--use-angle=d3d11", "--ignore-gpu-blocklist", "--mute-audio", "--force_high_performance_gpu"] }); const p = await b.newPage({ viewport: { width: 1920, height: 1080 } }); const errors = []; p.on("pageerror", (e) => errors.push(e.message)); p.on("console", (m) => m.type() === "error" && errors.push(m.text()));
await p.goto(base + "present/index.html"); await p.waitForTimeout(1500); const log = [];
for (let i = 1; i <= 8; i++) { if (i === 6) await p.waitForFunction(() => document.getElementById("live").contentWindow.__nammaspace, null, { timeout: 120000 }); await p.waitForTimeout(i === 6 ? 3000 : 400); await p.screenshot({ path: `${out}/s${i}.jpg`, quality: 90 });
  log.push(await p.evaluate(() => { const s = document.querySelector(".slide.on"); const over = [...(s?.querySelectorAll("*") ?? [])].filter((e) => { const r = e.getBoundingClientRect(); return r.width && (r.right > innerWidth + 1 || r.bottom > innerHeight + 1); }).map((e) => e.tagName + "." + e.className); return [document.getElementById("where").textContent, over]; }));
  await p.keyboard.press("PageDown"); }
console.log(JSON.stringify({ log, errors })); await b.close();
