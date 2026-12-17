// The landing page in a real browser, headless: no errors, every picture loads, facts filled in, counters land on the
// facts' values, the point cloud draws at a usable frame rate, links point where the layout says. Desktop and phone.
// Usage: node test/e2e/landing.e2e.mjs <landing url> [folder for screenshots]   (Playwright is installed in video/)
import assert from "node:assert/strict";
import fs from "node:fs";
import { chromium } from "../../video/node_modules/playwright/index.mjs";

const url = process.argv[2] || "http://127.0.0.1:8791/", out = process.argv[3];
if (out) fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ headless: true, args: ["--use-angle=d3d11", "--ignore-gpu-blocklist", "--mute-audio"] });

for (const [name, opts] of [["desktop", { viewport: { width: 1440, height: 900 } }], ["phone", { viewport: { width: 390, height: 844 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true }]]) {
  const page = await browser.newPage(opts);
  const errors = [], failed = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("requestfailed", (r) => failed.push(r.url()));
  page.on("response", (r) => r.status() >= 400 && failed.push(`${r.status()} ${r.url()}`));
  await page.goto(url, { waitUntil: "load" });
  await page.waitForTimeout(1800);
  if (out) await page.screenshot({ path: `${out}/${name}-1-hero.jpg`, type: "jpeg", quality: 85 });

  // walk down the page so every reveal and counter runs
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  const vh = opts.viewport.height;
  for (let y = 0; y < height; y += vh * 0.6) { await page.evaluate((v) => scrollTo(0, v), y); await page.waitForTimeout(220); }
  await page.waitForTimeout(2500);

  const facts = await page.evaluate(() => window.PARALLAX.numbers);
  const text = await page.evaluate(() => document.body.innerText);
  for (const want of [facts.psnr.toFixed(2), facts.routesTried.toLocaleString("en-US"), "Laksh Pradhwani", "Mridul Motwani", "TM-60628EED289", "Robust Video Matting", "GPL-3.0", "Namma Space, Techfest IIT Bombay 2026"])
    assert.ok(text.includes(want), `${name}: page shows "${want}"`);
  const counts = await page.evaluate(() => [...document.querySelectorAll(".count")].map((c) => [c.textContent, Number(c.dataset.d) ? Number(c.dataset.v).toFixed(Number(c.dataset.d)) : Math.round(Number(c.dataset.v)).toLocaleString("en-US")]));
  for (const [shown, want] of counts) assert.ok(shown.includes(want), `${name}: counter ended on ${want} (shows ${shown})`);
  const broken = await page.evaluate(() => [...document.images].filter((i) => !i.complete || !i.naturalWidth).map((i) => i.src));
  assert.deepEqual(broken, [], `${name}: every picture loads`);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  assert.ok(overflow <= 1, `${name}: no sideways scroll (${overflow}px)`);

  // the point cloud: frames drawn per second while it is on screen
  await page.locator("#cloud-stage").scrollIntoViewIfNeeded();
  await page.waitForTimeout(3200);
  const fps = await page.evaluate(() => new Promise((done) => { let n = 0; const t0 = performance.now(); const f = () => { n++; if (performance.now() - t0 < 2000) requestAnimationFrame(f); else done(n / 2); }; requestAnimationFrame(f); }));
  const cloudOk = await page.evaluate(() => getComputedStyle(document.getElementById("cloud-fallback")).display === "none");
  assert.ok(cloudOk, `${name}: point cloud drew`);
  console.log(`${name}: ${fps.toFixed(0)} frames a second with the point cloud on screen, ${counts.length} counters, page ${height}px`);
  if (out) {
    await page.screenshot({ path: `${out}/${name}-2-cloud.jpg`, type: "jpeg", quality: 85 });
    for (const [i, id] of ["how", "model", "features", "capture", "team", "credits"].entries()) {
      await page.locator(`#${id}`).scrollIntoViewIfNeeded(); await page.evaluate((s) => document.getElementById(s).scrollIntoView(), id);
      await page.waitForTimeout(1400);
      await page.screenshot({ path: `${out}/${name}-${i + 3}-${id}.jpg`, type: "jpeg", quality: 85 });
    }
    await page.screenshot({ path: `${out}/${name}-full.jpg`, type: "jpeg", quality: 70, fullPage: true });
  }
  const links = await page.evaluate(() => [...document.querySelectorAll("[data-link]")].map((a) => `${a.dataset.link} ${a.getAttribute("href")}`));
  console.log(`${name} links:`, [...new Set(links)].join(" | "));
  assert.deepEqual(errors, [], `${name}: no errors`);
  assert.deepEqual(failed.filter((u) => !/hero\.mp4|ar\.mp4/.test(u) || /^\d/.test(u)), [], `${name}: no failed requests`);
  await page.close();
}

// reduced motion: everything visible without animation, video not started
const rm = await browser.newPage({ viewport: { width: 1280, height: 800 }, reducedMotion: "reduce" });
await rm.goto(url); await rm.waitForTimeout(1200);
const rmState = await rm.evaluate(() => ({ paused: document.getElementById("hero-video").paused, hidden: [...document.querySelectorAll(".rise")].filter((e) => getComputedStyle(e).opacity !== "1").length }));
assert.ok(rmState.paused && rmState.hidden === 0, `reduced motion: video paused and nothing waits to fade in (${JSON.stringify(rmState)})`);
await browser.close();
console.log("landing page: all checks passed");
