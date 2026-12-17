// End-to-end test of the Round 2 viewer in a real browser (Playwright, installed under video/).
// Usage: node test/e2e/viewer.e2e.mjs [baseUrl]      default http://localhost:8088/
// Starts nothing itself: serve the viewer first (npm run serve). Exits 1 if any check fails.
// Set E2E_HEADLESS=1 to run without a window. The checks name no particular venue beyond the ids it picks itself.
import { chromium } from "../../video/node_modules/playwright/index.mjs";

const base = (process.argv[2] || "http://localhost:8088/").replace(/\/?$/, "/");
const headless = Boolean(process.env.E2E_HEADLESS);
const browser = await chromium.launch({ headless, ...(headless && { channel: "chromium" }), args: ["--use-angle=d3d11", "--enable-gpu-rasterization", "--ignore-gpu-blocklist"] });
const errors = [];
let failed = 0;
const check = (name, ok, detail = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  " + detail : ""}`); if (!ok) failed++; };

/** A fresh browser context with one page; errors on it count against the run unless `quiet`. */
async function open(path = "?autostart=1", { viewport = { width: 1280, height: 720 }, setup, quiet = false, ...context } = {}) {
  const ctx = await browser.newContext({ viewport, ...context });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  if (!quiet) page.on("console", (m) => m.type() === "error" && !/404|Failed to load resource/.test(m.text()) && errors.push(m.text()));
  await setup?.(page);
  await page.goto(base + path);
  return { ctx, page };
}
const ready = (page) => page.waitForFunction(() => window.__nammaspace && !document.getElementById("go").disabled, null, { timeout: 120000 });
const frames = (page, k) => page.evaluate((c) => new Promise((r) => { let i = 0; const f = () => (++i >= c ? r() : requestAnimationFrame(f)); f(); }), k);
const arrived = (page) => page.waitForFunction(() => !window.__nammaspace.guide.active && !window.__nammaspace.route, null, { timeout: 60000 });

// ---- main run ----
const { ctx, page } = await open();
const n = (fn, arg) => page.evaluate(fn, arg);
await ready(page);
await frames(page, 30);

// 1. model, grid and places loaded
const info = await n(() => ({ pois: window.__nammaspace.store.pois.length, cells: window.__nammaspace.grid.w * window.__nammaspace.grid.h, stand: window.__nammaspace.grid.isNavigableWorld(window.__nammaspace.state.pos.x, window.__nammaspace.state.pos.z) }));
check("model, grid and places load", info.pois > 0 && info.cells > 0, JSON.stringify(info));
check("the visitor starts on walkable floor", info.stand);
check("the frame rate readout is hidden until asked for", await page.locator("#stats").isHidden());

// the places this venue has, farthest walk first, so the checks work on any scene
await page.keyboard.press("/");
await frames(page, 5);
const listed = await page.$$eval("#results li[data-id]", (els) => els.map((e) => ({ id: e.dataset.id, name: e.querySelector(".r-name").textContent, distance: parseFloat(e.querySelector(".r-dist").textContent) })));
const reachable = listed.filter((r) => Number.isFinite(r.distance));
check("an empty search lists places nearest first with walking distances", reachable.length > 0 && reachable.every((r, i) => i === 0 || r.distance >= reachable[i - 1].distance), listed.map((r) => `${r.id}:${r.distance}`).join(" "));
const far = reachable.filter((r) => !r.id.startsWith("room:") && listed.filter((o) => o.name === r.name).length === 1).at(-1);
await page.keyboard.press("ArrowDown");
check("arrow keys move through the results", await n(() => document.querySelector('#results li[aria-selected="true"]').id === "opt-1" && document.getElementById("q").getAttribute("aria-activedescendant") === "opt-1"));

// 2. search: synonym and typo, keyboard selection
await page.keyboard.type("seat");
const synonym = await page.$$eval("#results li", (els) => els.map((e) => e.textContent));
check("search finds a place through a synonym", synonym.length > 0 && /chair|seat/i.test(synonym[0]), synonym[0]);
const name = far.name.toLowerCase();
const typo = name.length > 3 ? name.slice(0, 1) + name.slice(2) : name; // drop the second letter
await page.fill("#q", typo);
const found = await page.$$eval("#results li[data-id]", (els) => els.map((e) => e.dataset.id));
check("search copes with a typo", found.includes(far.id), `${typo} -> ${found.join(", ") || "no results"}`);
await page.fill("#q", "zzzzqqqq");
check("an empty result says what to try", /Try a room/.test(await page.textContent("#results")));
await page.fill("#q", far.name);
const shown = await page.textContent('#results li[aria-selected="true"] .r-dist');
await page.keyboard.press("Enter");
await frames(page, 5);

// 3. route appears, is valid and collision free
const route = await n(() => { const r = window.__nammaspace.route; const g = window.__nammaspace.grid; return r && { poi: r.poi.id, len: r.length, bad: r.path.filter((p) => !g.isNavigableWorld(p.x, p.z)).length, steps: r.steps.length }; });
check("selecting a place plans a route", route?.poi === far.id && route.len > 0, JSON.stringify(route));
check("every point of the route is on walkable floor", route && route.bad === 0);
check("the route panel is shown", await page.locator("#route").isVisible());
check("the panel and the search result agree on the distance", Math.abs(parseFloat(shown) - parseFloat(await page.textContent("#route-dist"))) < 0.11, shown);
check("the address links to the route", page.url().includes(`to=${far.id}`));

/** Watch the camera every frame: how far it moves and turns at once, and whether it ever leaves the floor. */
const watch = () => n(() => {
  const { state: s, grid } = window.__nammaspace;
  const trace = (window.__trace = { move: 0, turn: 0, off: 0, on: true });
  let x = s.pos.x, z = s.pos.z, yaw = s.yaw, pitch = s.pitch;
  const tick = () => {
    trace.move = Math.max(trace.move, Math.hypot(s.pos.x - x, s.pos.z - z));
    trace.turn = Math.max(trace.turn, Math.abs(Math.atan2(Math.sin(s.yaw - yaw), Math.cos(s.yaw - yaw))), Math.abs(s.pitch - pitch));
    if (!grid.isNavigableWorld(s.pos.x, s.pos.z)) trace.off++;
    x = s.pos.x; z = s.pos.z; yaw = s.yaw; pitch = s.pitch;
    if (trace.on) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
});
const traced = () => n(() => { window.__trace.on = false; return window.__trace; });

// 4. guided walk arrives, smoothly
await watch();
await page.click("#route-guide");
await frames(page, 10);
check("the guide button turns into a stop button", (await page.textContent("#route-guide")).includes("Stop"));
await arrived(page);
await page.waitForTimeout(1200);
const smooth = await traced();
check("the camera glides: no jumps, no snaps, never off the floor", smooth.move < 0.4 && smooth.turn < 0.4 && smooth.off === 0, JSON.stringify(smooth));
const end = await n((id) => {
  const v = window.__nammaspace, p = v.store.get(id);
  const dx = v.state.pos.x - p.position[0], dz = v.state.pos.z - p.position[2];
  const off = v.state.yaw - Math.atan2(dx, dz); // yaw 0 looks towards -z
  return { dist: Math.hypot(v.state.pos.x - p.approach.x, v.state.pos.z - p.approach.z), card: document.getElementById("card-name").textContent, away: Math.hypot(dx, dz), facing: Math.abs(Math.atan2(Math.sin(off), Math.cos(off))) };
}, far.id);
check("guidance ends at the place", end.dist < 0.7, JSON.stringify(end));
check("an arrival card names the place", end.card === far.name && (await page.locator("#card").isVisible()));
check("the view ends up facing the place", end.away < 0.15 || end.facing < 0.1, `${end.away.toFixed(2)} m away, ${end.facing.toFixed(3)} rad off`);

// 5. taking over with a movement key
await n(() => { const v = window.__nammaspace; const far = v.store.pois.filter((p) => p.approach).sort((a, b) => Math.hypot(b.approach.x - v.state.pos.x, b.approach.z - v.state.pos.z) - Math.hypot(a.approach.x - v.state.pos.x, a.approach.z - v.state.pos.z))[0]; v.selectPoi(far); });
await page.click("#route-guide");
await frames(page, 15);
const guiding = await n(() => window.__nammaspace.guide.active);
await page.keyboard.down("s"); await frames(page, 5); await page.keyboard.up("s");
check("a movement key takes over from the guide and keeps the route", guiding && (await n(() => !window.__nammaspace.guide.active && Boolean(window.__nammaspace.route))));
await page.keyboard.press("Escape");
check("Escape cancels the route", await n(() => window.__nammaspace.route === null));

// 6. walking into walls stops at the walls (hold W for several seconds in every direction)
let outside = 0;
for (const yaw of [0, 90, 180, 270]) {
  await n((y) => { window.__nammaspace.state.yaw = (y * Math.PI) / 180; }, yaw);
  await page.keyboard.down("Shift"); await page.keyboard.down("w");
  for (let k = 0; k < 12; k++) { await page.waitForTimeout(250); outside += await n(() => (window.__nammaspace.grid.isNavigableWorld(window.__nammaspace.state.pos.x, window.__nammaspace.state.pos.z) ? 0 : 1)); }
  await page.keyboard.up("w"); await page.keyboard.up("Shift");
}
check("walking never leaves the walkable area", outside === 0, `${outside} samples outside`);

// 7. the minimap: room name, and clicking it travels
const spot = await n(async () => {
  const v = window.__nammaspace;
  const { createProjection, planCells } = await import("./src/ui/map-projection.js");
  const canvas = document.getElementById("minimap");
  const view = createProjection(v.grid, { width: canvas.clientWidth, mask: planCells(v.grid) });
  // the walkable cell farthest from the visitor that is not on top of a place dot
  let best = null, bestD = 0;
  for (let iz = 0; iz < v.grid.h; iz++) for (let ix = 0; ix < v.grid.w; ix++) {
    if (!v.grid.isMainArea(ix, iz)) continue;
    const [x, z] = v.grid.cellCenter(ix, iz);
    const d = Math.hypot(x - v.state.pos.x, z - v.state.pos.z);
    if (d > bestD && v.store.pois.every((p) => Math.hypot(view.px(p.position[0]) - view.px(x), view.py(p.position[2]) - view.py(z)) > 16)) { best = { x, z, px: view.px(x), py: view.py(z) }; bestD = d; }
  }
  return best;
});
await page.click("#minimap", { position: { x: spot.px, y: spot.py } });
await frames(page, 5);
check("clicking the map floor starts travelling there", await n(() => Boolean(window.__nammaspace.route?.poi.spot) && window.__nammaspace.guide.active));
await arrived(page);
check("and gets there", await n((t) => Math.hypot(window.__nammaspace.state.pos.x - t.x, window.__nammaspace.state.pos.z - t.z) < 0.6, spot));
check("the map names the room you are in", (await page.textContent("#room")).length > 0, await page.textContent("#room"));
const smallMap = (await page.locator("#minimap").boundingBox()).width;
await page.click("#map-size");
const bigMap = (await page.locator("#minimap").boundingBox()).width;
check("the map can be enlarged", bigMap > smallMap * 1.4, `${smallMap} -> ${bigMap}`);
await page.click("#map-size");
await page.keyboard.press("m");
check("M hides the map", await page.locator("#minimap").isHidden());
await page.keyboard.press("m");

// 8. help, debug readout, floor overlay, measure tool
await page.keyboard.press("?");
check("? opens the controls help", await page.locator("#help").isVisible());
await page.keyboard.press("Escape");
await page.keyboard.press("f");
await page.waitForTimeout(800);
check("F shows the frame rate", /\d+ fps/.test(await page.textContent("#stats")), await page.textContent("#stats"));
await page.keyboard.press("g");
check("G shows the walkable floor", /Walkable floor shown/.test(await page.textContent("#toast")));
await page.keyboard.press("k");
await page.keyboard.press("c");
check("visitors cannot open the measuring or calibration panel by accident", await page.locator("#cal").isHidden());
const pose = () => n(() => { const { yaw, pos } = window.__nammaspace.state; return { yaw, x: pos.x, z: pos.z }; });
const before = await pose();
await page.keyboard.down("ArrowLeft"); await page.waitForTimeout(400); await page.keyboard.up("ArrowLeft");
const after = await pose();
check("the left arrow turns on the spot", after.yaw - before.yaw > 0.3 && Math.hypot(after.x - before.x, after.z - before.z) < 0.01, `${(after.yaw - before.yaw).toFixed(2)} rad`);
await ctx.close();

// 9. a room can be searched for and travelled to, when the venue has rooms of its own
const room = listed.find((r) => r.id.startsWith("room:") && Number.isFinite(r.distance));
if (room) {
  const { ctx: c, page: p } = await open();
  await ready(p); await frames(p, 10);
  await p.fill("#q", room.name);
  const first = await p.getAttribute("#results li[data-id]", "data-id");
  await p.keyboard.press("Enter");
  await frames(p, 3);
  const chosen = await p.evaluate(() => window.__nammaspace.route?.poi.id ?? (document.getElementById("card").hidden ? null : "arrived"));
  check("a room name leads to the room", first === room.id && (chosen === room.id || chosen === "arrived"), `${room.name}: ${first}, ${chosen}`);
  if (chosen === room.id) {
    await p.click("#route-jump"); await arrived(p);
    check("and arriving there names the room", (await p.textContent("#card-name")) === room.name && (await p.textContent("#room")) === room.name, await p.textContent("#room"));
  }
  await c.close();
}

// 10. deep link
{
  const { ctx: c, page: p } = await open(`?autostart=1&to=${far.id}`);
  await ready(p); await frames(p, 30);
  check("a ?to= link opens with a route to that place", await p.evaluate((id) => window.__nammaspace.route?.poi.id === id, far.id));
  await p.click("#route-close");
  check("cancelling removes the route", await p.evaluate(() => window.__nammaspace.route === null && !location.search.includes("to=")));
  await c.close();
}

// 11. edit mode tags a place and shows it in search
{
  const { ctx: c, page: p } = await open("?autostart=1&edit=1");
  await ready(p); await frames(p, 30);
  check("edit mode shows the tagging panel", await p.locator("#tagger").isVisible());
  await p.keyboard.press("e");
  check("the key that marks a point is not typed into the name field", (await p.inputValue("#tag-name")) === "");
  await p.fill("#tag-name", "Zebra <b>stand</b>");
  await p.click("#tag-save");
  const tagged = await p.evaluate(() => { const x = window.__nammaspace.store.pois.at(-1); return { name: x.name, seenFrom: x.seenFrom?.length, bold: document.querySelectorAll("#tag-list b").length }; });
  check("a tagged place is saved with where it was seen from, and its name is not run as HTML", tagged.name === "Zebra <b>stand</b>" && tagged.seenFrom === 2 && tagged.bold === 0, JSON.stringify(tagged));
  await p.fill("#q", "zebra");
  check("and is searchable at once", (await p.locator("#results li[data-id]").count()) === 1);
  await p.reload(); await ready(p); await frames(p, 10);
  check("unsaved tagging survives a reload", await p.evaluate(() => window.__nammaspace.store.pois.some((x) => x.name.startsWith("Zebra"))));
  await p.keyboard.press("k");
  check("K starts measuring while editing", /Measure/.test(await p.textContent("#toast")) && (await p.locator("#cal").isVisible()));
  await p.keyboard.press("k");
  await p.keyboard.press("Control+c");
  check("browser shortcuts do not toggle panels", await p.locator("#cal").isVisible());
  await c.close();
}

// 12. first visit: the help opens after Enter and walking closes it
{
  const { ctx: c, page: p } = await open("");
  await ready(p);
  await p.click("#go");
  check("a first visit shows the controls help", await p.locator("#help").isVisible());
  const at = await p.evaluate(() => [window.__nammaspace.state.pos.x, window.__nammaspace.state.pos.z]);
  await p.keyboard.down("a"); await p.waitForTimeout(500); await p.keyboard.up("a");
  await p.keyboard.down("d"); await p.waitForTimeout(250); await p.keyboard.up("d");
  check("walking closes the help and moves", (await p.locator("#help").isHidden()) && (await p.evaluate(([x, z]) => Math.hypot(window.__nammaspace.state.pos.x - x, window.__nammaspace.state.pos.z - z) > 0.01, at)));
  await p.reload(); await ready(p); await p.click("#go");
  check("and it stays away on the next visit", await p.locator("#help").isHidden());
  await c.close();
}

// 13. reduced motion cuts instead of flying
{
  const { ctx: c, page: p } = await open("?autostart=1", { reducedMotion: "reduce" });
  await ready(p); await frames(p, 10);
  await p.evaluate((id) => window.__nammaspace.selectPoi(window.__nammaspace.store.get(id)), far.id);
  await p.click("#route-jump");
  await frames(p, 3);
  check("with reduced motion, Jump there arrives at once", await p.evaluate(() => !window.__nammaspace.guide.active && !window.__nammaspace.route));
  await c.close();
}

// 14. a phone-sized screen
{
  const { ctx: c, page: p } = await open(`?autostart=1&to=${far.id}`, { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  await ready(p); await frames(p, 20);
  const boxes = await Promise.all(["#search", "#map", "#route", "#help-open"].map((s) => p.locator(s).boundingBox()));
  const overlap = (a, b) => a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
  const clear = boxes.every((a, i) => a && a.x >= 0 && a.x + a.width <= 390.5 && a.y + a.height <= 844.5 && boxes.slice(i + 1).every((b) => !overlap(a, b)));
  check("on a phone the search, map, route and help fit without overlapping", clear, JSON.stringify(boxes.map((b) => b && [Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height)])));
  await c.close();
}

// 15. things that go wrong
{
  const { ctx: c, page: p } = await open("?autostart=1", { quiet: true, setup: (p) => p.route("**/assets/nav.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: '{"version": 9}' })) });
  await ready(p);
  const noNav = await p.evaluate(() => ({ cls: document.body.classList.contains("no-nav"), search: getComputedStyle(document.getElementById("search")).display }));
  check("a broken nav.json falls back to plain roaming", noNav.cls && noNav.search === "none", JSON.stringify(noNav));
  const at = () => p.evaluate(() => window.__nammaspace.state.pos.toArray().join());
  const x0 = await at();
  await p.keyboard.down("d"); await p.waitForTimeout(800); await p.keyboard.up("d");
  check("and you can still walk", (await at()) !== x0);
  await c.close();
}
{
  const { ctx: c, page: p } = await open("?autostart=1", { quiet: true, setup: (p) => p.route("**/assets/pois.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: '{"version":1,"pois":[{"id":"a"}]}' })) });
  await ready(p); await frames(p, 5);
  check("a broken places file is explained and the walk still works", /places file could not be read/.test(await p.textContent("#toast")) && (await p.locator("#minimap").isVisible()));
  await c.close();
}
{
  const { ctx: c, page: p } = await open("?autostart=1", { quiet: true, setup: (p) => p.route(/\.(spz|ply)$/, (r) => r.fulfill({ status: 404, body: "missing" })) });
  await p.waitForSelector("#retry:visible", { timeout: 60000 }).catch(() => {});
  check("a missing model gives a clear error and a retry", /did not load/.test(await p.textContent("#splash-title")) && (await p.locator("#retry").isVisible()) && (await p.locator("#go").isHidden()), await p.textContent("#msg"));
  await c.close();
}
{
  const { ctx: c, page: p } = await open("?autostart=1", { quiet: true, setup: (p) => p.addInitScript(() => { const real = HTMLCanvasElement.prototype.getContext; HTMLCanvasElement.prototype.getContext = function (type, ...rest) { return /webgl/.test(type) ? null : real.call(this, type, ...rest); }; }) });
  await p.waitForSelector("#retry:visible", { timeout: 30000 }).catch(() => {});
  check("a browser without WebGL 2 is told so", /WebGL 2/.test(await p.textContent("#msg")), await p.textContent("#splash-title"));
  await c.close();
}

check("no console or page errors", errors.length === 0, errors.slice(0, 3).join(" | "));
await browser.close();
console.log(failed ? `\n${failed} check(s) failed` : "\nall checks passed");
process.exit(failed ? 1 : 0);
