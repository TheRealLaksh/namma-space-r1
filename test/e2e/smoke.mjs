// Smoke test of the viewer in a real browser: loads, enters, reports console errors, and saves a screenshot.
// Usage: node test/e2e/smoke.mjs [url] [out.png]     (Playwright is installed in video/)
import { chromium } from "../../video/node_modules/playwright/index.mjs";

const url = process.argv[2] || "http://localhost:8088/?autostart=1";
const out = process.argv[3] || "smoke.png";
const browser = await chromium.launch({ headless: false, args: ["--use-angle=d3d11", "--enable-gpu-rasterization", "--ignore-gpu-blocklist"] });
const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
const errors = [];
page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
page.on("console", (m) => (m.type() === "error" || m.type() === "warning") && errors.push(m.type() + ": " + m.text()));
await page.goto(url);
await page.waitForFunction(() => window.__nammaspace && !document.getElementById("go").disabled, null, { timeout: 120000 });
await page.waitForTimeout(2500);
await page.screenshot({ path: out });
const info = await page.evaluate(() => ({ pos: window.__nammaspace.state.pos.toArray(), pois: window.__nammaspace.store?.pois.length ?? null, grid: window.__nammaspace.grid ? [window.__nammaspace.grid.w, window.__nammaspace.grid.h] : null }));
console.log(JSON.stringify({ info, errors }, null, 1));
await browser.close();
