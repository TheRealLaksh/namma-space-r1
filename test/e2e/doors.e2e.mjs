// The hall doors in a real browser: walking through Door A (or B) from the hall swings its leaf open before the visitor
// gets there, holds it while they pass, and closes it behind them. Headless only.
// Usage: node test/e2e/doors.e2e.mjs [base url] [folder for pictures] [door index 0|1]     (Playwright is installed in video/)
import assert from "node:assert/strict";
import fs from "node:fs";
import { chromium } from "../../video/node_modules/playwright/index.mjs";

const base = process.argv[2] || "http://localhost:8095/", out = process.argv[3], which = Number(process.argv[4] || 0);
if (out) fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ headless: true, args: ["--use-angle=d3d11", "--ignore-gpu-blocklist", "--mute-audio", "--force_high_performance_gpu"] });
const page = await browser.newPage({ viewport: { width: 1600, height: 900 } });
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
let k = 0;
const shot = async (label) => {
  if (!out) return;
  const name = `${String(++k).padStart(2, "0")}-${label}`;
  await page.screenshot({ path: `${out}/${name}.jpg`, type: "jpeg", quality: 88 });
  console.log("shot", name);
};
const door = () => page.evaluate((i) => window.__nammaspace.doors[i], which);

await page.goto(`${base}index.html?autostart=1&clean=1`);
await page.waitForFunction(() => window.__nammaspace?.doors?.length > 0, null, { timeout: 180000 });
await page.waitForTimeout(3000);
const d0 = await door();
console.log(d0.name, "doorway at", d0.at.map((v) => v.toFixed(2)).join(", "));

// place the visitor 3.2 m out on the hall side, facing the doorway, and wait until the leaf is shut
await page.evaluate(({ i, back }) => {
  const n = window.__nammaspace, d = n.doors[i], [ox, oz] = d.out, len = Math.hypot(ox, oz);
  window.__doorWalk = { ux: ox / len, uz: oz / len, x0: d.at[0] - (ox / len) * back, z0: d.at[1] - (oz / len) * back };
  n.state.pos.x = window.__doorWalk.x0; n.state.pos.z = window.__doorWalk.z0;
  n.state.yaw = Math.atan2(-ox, -oz); n.state.pitch = -0.05;
}, { i: which, back: 3.2 });
await page.waitForTimeout(3800);
assert.equal((await door()).angle, 0, "the door starts shut");
await shot("hall-shut");

// walk straight through at 1.3 m/s (the viewer's walking speed), one step per frame, and record the leaf angle
await page.evaluate(({ i }) => new Promise((done) => {
  const n = window.__nammaspace, w = window.__doorWalk, log = (window.__doorLog = []);
  let s = 0, last = performance.now();
  const tick = (now) => {
    s += Math.min(0.05, (now - last) / 1000) * 1.3; last = now;
    n.state.pos.x = w.x0 + w.ux * s; n.state.pos.z = w.z0 + w.uz * s;
    log.push({ s, angle: n.doors[i].angle });
    if (s < 3.2 - 2.3) requestAnimationFrame(tick); else done();
  };
  requestAnimationFrame(tick);
}), { i: which });
let d = await door();
assert.ok(d.angle > 5 && d.angle < 95, `mid-swing 2.3 m before the doorway (${d.angle.toFixed(1)} deg)`);
await shot("opening");
await page.evaluate(() => new Promise((done) => {
  const n = window.__nammaspace, w = window.__doorWalk;
  let s = 0.9, last = performance.now();
  const tick = (now) => {
    s += Math.min(0.05, (now - last) / 1000) * 1.3; last = now;
    n.state.pos.x = w.x0 + w.ux * s; n.state.pos.z = w.z0 + w.uz * s;
    if (s < 1.6) requestAnimationFrame(tick); else done();
  };
  requestAnimationFrame(tick);
}));
d = await door();
assert.ok(d.angle > 60, `well open 1.6 m before the doorway (${d.angle.toFixed(1)} deg)`);
await shot("open");
// through the doorway onto the landing
await page.evaluate(() => new Promise((done) => {
  const n = window.__nammaspace, w = window.__doorWalk;
  let s = 1.6, last = performance.now();
  const tick = (now) => {
    s += Math.min(0.05, (now - last) / 1000) * 1.3; last = now;
    n.state.pos.x = w.x0 + w.ux * s; n.state.pos.z = w.z0 + w.uz * s;
    if (s < 3.4) requestAnimationFrame(tick); else done();
  };
  requestAnimationFrame(tick);
}));
await shot("in-the-doorway");
d = await door();
assert.ok(d.angle > 80 && d.open, `held open while passing (${d.angle.toFixed(1)} deg)`);
// keep walking 2.4 m onto the landing, then turn round and watch it close
await page.evaluate(() => new Promise((done) => {
  const n = window.__nammaspace, w = window.__doorWalk;
  let s = 3.4, last = performance.now();
  const tick = (now) => {
    s += Math.min(0.05, (now - last) / 1000) * 1.3; last = now;
    n.state.pos.x = w.x0 + w.ux * s; n.state.pos.z = w.z0 + w.uz * s;
    if (s < 5.6) requestAnimationFrame(tick); else { n.state.yaw += Math.PI; done(); }
  };
  requestAnimationFrame(tick);
}));
await page.waitForTimeout(700);
await shot("closing-behind");
await page.waitForTimeout(2200);
d = await door();
assert.equal(d.angle, 0, "shut again after the visitor has passed");
await shot("shut-again");
const log = await page.evaluate(() => window.__doorLog);
const firstMove = log.find((e) => e.angle > 0);
console.log(`leaf starts to move ${(3.2 - firstMove.s).toFixed(2)} m before the doorway; ${errors.length} page errors`);
assert.deepEqual(errors, []);
console.log("ok   door opens ahead of the visitor, holds while they pass and closes behind them");
await browser.close();
