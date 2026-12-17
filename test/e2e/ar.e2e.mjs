// Rehearses the phone AR page in a simulated phone: fake camera, sensor events for aiming, and walking steps to the end.
// Usage: node test/e2e/ar.e2e.mjs [base url] [folder for pictures]     (Playwright is installed in video/)
import assert from "node:assert/strict";
import fs from "node:fs";
import { chromium, devices } from "../../video/node_modules/playwright/index.mjs";

const base = process.argv[2] || "http://localhost:8088/", out = process.argv[3];
if (out) fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ headless: true, args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--mute-audio", "--use-angle=d3d11", "--ignore-gpu-blocklist"] });
const { defaultBrowserType, ...phone } = devices["iPhone 14"];
const context = await browser.newContext({ ...phone, permissions: ["camera", "accelerometer", "gyroscope", "magnetometer"] });
const page = await context.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
const shot = async (name) => { if (out) { await page.waitForTimeout(400); await page.screenshot({ path: `${out}/${name}.png` }); } };

await page.goto(`${base}ar.html?from=lifts&to=stage`);
await page.waitForFunction(() => window.__ar);
await shot("1-setup");
await page.click("#start");
await page.waitForSelector("#aligned", { state: "visible" });
await page.evaluate(() => { window.__aim = (alpha, beta = 80) => dispatchEvent(new DeviceOrientationEvent("deviceorientation", { alpha, beta, gamma: 0 })); window.__aim(33); });
await shot("2-align");
await page.click("#aligned");
await page.waitForSelector("#guide:not([hidden])");
const total = await page.evaluate(() => window.__ar.route.length);
assert.ok(total > 5, "a route was planned");
const aligned = await page.evaluate(() => window.__ar.heading);

setTimeout(() => shot("3-guide").catch(() => {}), 6000);
// walk: face along the route and swing the phone like a person does
const walked = await page.evaluate(async () => {
  const log = [];
  let t = 0;
  for (let i = 0; i < 4000 && window.__ar.route; i++) {
    const r = window.__ar.route, s = window.__ar.travelled;
    let k = r.cum.findIndex((c) => c >= Math.min(r.length, s + 1)); if (k < 1) k = r.cum.length - 1;
    let j = r.cum.findIndex((c) => c >= s); if (j < 0) j = 0;
    const want = Math.atan2(r.path[j].x - r.path[k].x, r.path[j].z - r.path[k].z);
    window.__turned = (window.__turned ?? 33) + ((((want - window.__ar.heading) * 180) / Math.PI + 540) % 360) - 180;
    window.__aim(window.__turned, 70);
    const a = 9.81 + 2.6 * Math.sin(2 * Math.PI * 1.8 * t);
    dispatchEvent(new DeviceMotionEvent("devicemotion", { accelerationIncludingGravity: { x: 0, y: a, z: 0 } }));
    t += 1 / 60;
    if (i === 300) { await new Promise((f) => setTimeout(f, 1500)); log.push(["left after 5 s", document.getElementById("left").textContent]); window.__half = true; }
    await new Promise((f) => setTimeout(f, 1000 / 60));
  }
  return { log, seconds: t };
});
assert.equal(errors.length, 0, errors.join("; "));
await page.waitForSelector("#done:not([hidden])");
await shot("4-done");
console.log(JSON.stringify({ total, aligned, ...walked }));
await browser.close();
