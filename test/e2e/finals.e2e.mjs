// The finals venue in a real browser: search the way the demo does, step-free routes, the tour, and arriving at every place.
// Usage: node test/e2e/finals.e2e.mjs [base url] [folder for pictures]     (Playwright is installed in video/)
import assert from "node:assert/strict";
import fs from "node:fs";
import { chromium } from "../../video/node_modules/playwright/index.mjs";

const base = process.argv[2] || "http://localhost:8095/", out = process.argv[3];
if (out) fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ headless: true, args: ["--use-angle=d3d11", "--ignore-gpu-blocklist", "--mute-audio", "--force_high_performance_gpu"] });
const page = await browser.newPage({ viewport: { width: 1600, height: 900 } });
const errors = [], done = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
const shot = async (name, wait = 900) => { if (!out) return; await page.waitForTimeout(wait); await page.screenshot({ path: `${out}/${name}.jpg`, type: "jpeg", quality: 90 }); };
const step = (text) => { done.push(text); console.log("ok  ", text); };
const toast = () => page.locator("#toast").textContent();
const search = async (text) => { await page.keyboard.press("Escape"); await page.keyboard.press("/"); await page.keyboard.press("Control+a"); await page.keyboard.type(text, { delay: 25 }); };
const arrived = () => page.waitForFunction(() => !window.__nammaspace.guide.active && !document.getElementById("card").hidden, null, { timeout: 90000 });

await page.goto(`${base}index.html?autostart=1`);
await page.waitForFunction(() => window.__nammaspace, null, { timeout: 180000 });
await shot("d1", 2500);
assert.ok(await page.evaluate(() => { const n = window.__nammaspace, l = n.store.get("lifts").position; return Math.hypot(n.state.pos.x - l[0], n.state.pos.z - l[2]) < 4; }));
step("the visit starts at the lifts");

await search("washroom");
const found = await page.locator("#results li").allTextContents();
assert.match(found.slice(0, 3).join(" "), /toilet/i);
await shot("d2", 500);
step(`washroom finds: ${found.slice(0, 3).map((t) => t.trim().split(/\s{2,}/)[0]).join(" | ")}`);

await search("stage");
await page.keyboard.press("Enter");
await page.waitForFunction(() => window.__nammaspace.route?.poi.id === "stage");
await shot("d3", 1500);
const length = await page.evaluate(() => window.__nammaspace.route.length);
await page.click("#route-guide");
await arrived();
step(`guided from the lifts to the stage, ${length.toFixed(0)} m, climbing to ${await page.evaluate(() => (window.__nammaspace.state.pos.y - window.__nammaspace.cfg.eyeY).toFixed(2))} m`);
await shot("d4", 1800);

await search("row 5");
await page.keyboard.press("Enter");
await page.waitForFunction(() => window.__nammaspace.route?.poi.id === "row-5");
await page.click("#route-jump");
await arrived();
await shot("d5");
step("jumped to row 5");

await search("wheelchair");
await page.keyboard.press("Enter");
await page.waitForFunction(() => window.__nammaspace.route?.poi.id === "accessible-toilet");
await page.click("#route-jump");
await arrived();
await shot("d6");
step("wheelchair leads to the accessible toilet");

await page.keyboard.press("Escape");
await page.click("#step-free");
await search("stage");
await page.keyboard.press("Enter");
await page.waitForTimeout(700);
assert.match(await toast(), /has steps/);
await shot("stepfree-no", 200);
step(`step-free to the stage: "${await toast()}"`);
await search("counter");
await page.keyboard.press("Enter");
await page.waitForFunction(() => window.__nammaspace.route?.poi.id === "counter");
step("step-free to the counter works");
await page.click("#step-free");
await page.keyboard.press("Escape");

const places = await page.evaluate(() => window.__nammaspace.store.pois.map((p) => p.id));
const missed = await page.evaluate(async (ids) => {
  const { planRoute } = await import("./src/nav/planner.js"), n = window.__nammaspace, bad = [];
  for (const a of ids) for (const b of ids) { const p = n.store.get(a).approach, q = n.store.get(b).approach; if (!p || !q || !planRoute(n.grid, p, q).ok) bad.push(`${a}>${b}`); }
  return bad;
}, places);
assert.deepEqual(missed, []);
step(`${places.length} places, every one reachable from every other`);

await page.keyboard.press("p");
await page.waitForFunction(() => window.__nammaspace.tour.running);
await page.waitForFunction(() => window.__nammaspace.tour.phase === "holding", null, { timeout: 60000 });
await page.keyboard.down("w"); await page.waitForTimeout(250); await page.keyboard.up("w");
await page.waitForFunction(() => window.__nammaspace.tour.phase === "paused");
await page.keyboard.press("p");
await page.waitForFunction(() => window.__nammaspace.tour.phase !== "paused");
await page.keyboard.press("Escape");
assert.equal(await page.evaluate(() => window.__nammaspace.tour.running), false);
step("the tour starts, pauses when you walk, goes on and ends");

const fps = await page.evaluate(() => new Promise((f) => { let n = 0; const t = performance.now(), tick = () => { n++; if (performance.now() - t < 3000) requestAnimationFrame(tick); else f(Math.round(n / 3)); }; tick(); }));
assert.deepEqual(errors, []);
step(`no errors, ${fps} frames a second`);
await browser.close();
