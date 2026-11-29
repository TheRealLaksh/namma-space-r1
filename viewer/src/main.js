// Namma Space viewer: walk through a splat model, search places, and follow a route that goes around the furniture.
// This file boots the parts and wires the keys; the route and place interface lives in app/explorer.js.
import { createCalibration } from "./app/calibration.js";
import { createCameraRig } from "./app/camera-rig.js";
import { createExplorer } from "./app/explorer.js";
import { createInput } from "./app/input.js";
import { createMeasure } from "./app/measure.js";
import { createPicker } from "./app/pick.js";
import { loadVenue } from "./app/places.js";
import { createViewer, hasWebGL2, loadConfig } from "./app/viewer.js";
import { createWalker } from "./app/walker.js";
import { createDebugStats } from "./ui/debug-stats.js";
import { $ } from "./ui/dom.js";
import { createHelp } from "./ui/help.js";
import { toast } from "./ui/panels.js";
import { createSplash } from "./ui/splash.js";

const qs = new URLSearchParams(location.search);
const autostart = qs.has("autostart"), clean = qs.has("clean"), editMode = qs.has("edit");
const TURN_SPEED = 1.9; // radians per second while a left or right arrow is held
const motionQuery = matchMedia("(prefers-reduced-motion: reduce)");
const reducedMotion = () => motionQuery.matches;
document.body.classList.toggle("clean", clean);

let enterScene = () => {};
const splash = createSplash({ onEnter: () => enterScene() });

async function start() {
  if (!hasWebGL2()) {
    splash.fail("This browser cannot show the 3D scene", "WebGL 2 is not available. Use a current Chrome, Edge, Firefox or Safari and check that hardware acceleration is switched on.");
    return;
  }
  const cfg = await loadConfig(qs);
  const venueLoading = loadVenue({ editMode });
  let viewer, loaded;
  try {
    viewer = createViewer(cfg, {
      onProgress: (done, total) => splash.progress(done, total),
      onContextLost: () => splash.fail("The 3D view stopped", "The graphics driver reset the page. Reload to continue."),
    });
    loaded = await viewer.ready(qs);
  } catch (e) {
    console.warn("model load failed:", e);
    splash.fail("The 3D scene did not load", `${e?.message || e}. Check your connection, then try again.`);
    return;
  }
  const venue = await venueLoading;
  const { bounds, splatCount } = loaded;
  const { state, renderer, camera, splat, THREE } = viewer;
  const { grid, store } = venue;
  const canvas = renderer.domElement;

  let active = false;
  const input = createInput({ canvas, state, isActive: () => active });
  const walker = createWalker({ state, grid, bounds, speed: cfg.speed });
  walker.snap();
  const rig = createCameraRig(state, { reducedMotion });
  const picker = createPicker({ THREE, camera, splat, renderer });
  const calibration = createCalibration({ cfg, state, viewer, getBounds: () => bounds });
  const measure = createMeasure({ toast, onStart: () => calibration.open() });
  const help = createHelp();
  const stats = createDebugStats({
    el: $("stats"),
    details: () => `${splatCount.toLocaleString()} splats · ${renderer.getPixelRatio().toFixed(2)}× pixels`,
    visible: qs.has("debug"),
  });
  document.body.classList.toggle("no-nav", !grid);
  const explorer = grid ? createExplorer({ viewer, venue, rig, speed: cfg.speed, reducedMotion, editMode }) : null;

  // ---- pointer and keys ----
  input.onLook(() => { rig.cancel(); explorer?.session.guide.holdSteering(); });
  document.addEventListener("pointerlockchange", () => document.body.classList.toggle("locked", input.isPointerLocked()));

  function inspect(point, quiet) {
    if (!point) return;
    if (measure.active) measure.pick(point);
    else explorer?.inspect(point, { quiet });
  }
  canvas.addEventListener("click", (e) => {
    if (!active) return;
    if (input.isPointerLocked()) inspect(picker.center(), true);
    else if (!input.lockable) inspect(picker.atMouse(e), true);
  });

  const actions = {
    KeyC: () => { if (editMode || qs.has("debug")) calibration.toggle(); },
    KeyE: () => inspect(picker.center(), false),
    KeyF: () => stats.toggle(),
    KeyG: () => explorer?.toggleFloor(),
    KeyK: () => { if (editMode || qs.has("debug")) measure.toggle(); },
    KeyM: () => explorer?.toggleMap(),
    KeyT: () => explorer?.toggleTagger(),
    Escape: () => { if (!input.isPointerLocked()) explorer?.dismiss(); },
  };
  input.onKey((e) => {
    if (!active) return;
    if (help.isOpen) { if (input.isMoveKey(e.code)) help.close(); return; } // walking off closes the help
    if ((e.ctrlKey || e.metaKey) && e.code === "KeyK") { e.preventDefault(); explorer?.search.focus(); return; }
    if (e.ctrlKey || e.metaKey || e.altKey || e.repeat) return; // browser shortcuts are not ours
    if (e.key === "?") { e.preventDefault(); help.open(); }
    else if (e.key === "/" || e.code === "Slash") { e.preventDefault(); explorer?.search.focus(); }
    else if (actions[e.code]) { e.preventDefault(); actions[e.code](); } // or the key lands in the field it opens
  });

  // ---- frame loop ----
  viewer.onStep((dt) => {
    if (!active) return;
    const move = input.move();
    if (move.active) { rig.cancel(); explorer?.takeOver(); }
    if (move.turn) { rig.cancel(); state.yaw += move.turn * TURN_SPEED * dt; explorer?.session.guide.holdSteering(0.4); }
    if (!explorer?.session.guide.active) walker.step(dt, move);
    explorer?.step(dt);
    rig.update(dt);
  });
  viewer.onOverlay((dt) => {
    explorer?.overlay(dt);
    stats.frame(dt);
  });

  // ---- start ----
  enterScene = () => {
    splash.hide();
    active = true;
    if (venue.warning) toast(venue.warning, 6000);
    const to = qs.get("to");
    if (to && explorer) {
      const target = explorer.lookup(to);
      if (target) explorer.select(target);
      else toast("That place is not on this map");
    }
    if (!autostart && !clean) help.openOnFirstVisit();
  };

  // A handle for the browser tests, the video recorder and anyone poking at the viewer from the console.
  window.__nammaspace = {
    cfg, state, camera, splat, picker, grid, store,
    // the box the visitor stays inside: the surveyed grid when there is one, otherwise the model's walking box
    bounds: grid ? [grid.x0, grid.x0 + grid.widthM, grid.z0, grid.z0 + grid.heightM] : bounds,
    enter: () => enterScene(),
    selectPoi: (poi) => explorer?.select(poi),
    clearRoute: () => explorer?.cancel(),
    get route() { const r = explorer?.session.route; return r ? { ...r, poi: r.target } : null; },
    get guide() { return explorer?.session.guide ?? null; },
  };

  splash.ready(`${splatCount.toLocaleString()} splats`);
  if (autostart) enterScene();
}

start().catch((e) => { // never leave the visitor on a loading screen that will not finish
  console.error(e);
  splash.fail("The viewer could not start", String(e?.message || e));
});
