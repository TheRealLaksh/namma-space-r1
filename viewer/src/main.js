// Namma Space viewer: walk through a splat model, search places, and follow a route that goes around the furniture.
// This file boots the parts and wires the keys; the route and place interface lives in app/explorer.js.
import { createCalibration } from "./app/calibration.js";
import { createCameraRig } from "./app/camera-rig.js";
import { createDoors } from "./app/doors.js";
import { createExplorer } from "./app/explorer.js";
import { createGround } from "./app/ground.js";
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
import { createSharpenPill } from "./ui/sharpen-pill.js";
import { createSplash } from "./ui/splash.js";

const qs = new URLSearchParams(location.search);
const autostart = qs.has("autostart"), clean = qs.has("clean"), editMode = qs.has("edit");
const TURN_SPEED = 1.9; // radians per second while a left or right arrow is held
const motionQuery = matchMedia("(prefers-reduced-motion: reduce)");
const reducedMotion = () => motionQuery.matches;
document.body.classList.toggle("clean", clean);

// Inside a slide deck on another address only the app can hand the slide keys up (a deck on the same address listens itself).
const framedElsewhere = (() => { if (parent === window) return false; try { return !parent.location.href; } catch { return true; } })();
if (framedElsewhere) {
  // nothing here takes focus by itself (no autofocus; the welcome's Enter is not focused): a hidden app must not take the slide keys
  addEventListener("keydown", (e) => {
    if (/^[1-8]$/.test(e.key) && !e.ctrlKey && !e.metaKey && !e.altKey && !e.target.closest?.("input, textarea, select, [contenteditable]")) {
      e.preventDefault(); e.stopPropagation();
      parent.postMessage({ nammaGo: Number(e.key) }, "*"); // jump to that slide; typing "row 5" in search still works
      return;
    }
    if (e.key !== "PageDown" && e.key !== "PageUp") return;
    e.preventDefault(); e.stopPropagation();
    parent.postMessage({ nammaSlide: e.key === "PageDown" ? 1 : -1 }, "*"); // says only "next" or "back"
  }, true);
}

let enterScene = () => {};
const splash = createSplash({ onEnter: (tour) => enterScene(tour), focus: !framedElsewhere });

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
      onContextLost: () => splash.fail("The 3D view stopped", "The graphics driver reset the page. Reload to continue."),
    });
    splash.track(viewer.loading, { splatTotal: cfg.splatTotal });
    window.__nammaspaceLoading = viewer.loading.state; // readable before the viewer handle exists (it appears once the venue is ready)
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
  const walker = createWalker({ state, grid, bounds, speed: cfg.speed, ease: 0.22 });
  walker.snap();
  const ground = createGround({ state, grid, eyeY: () => cfg.eyeY });
  ground.snap();
  const rig = createCameraRig(state, { reducedMotion });
  const picker = createPicker({ THREE, camera, splat, renderer, floorAt: grid ? (x, z) => grid.floorAt(x, z) : undefined });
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

  const tourButton = $("tour-open");
  tourButton.hidden = !explorer?.tour.available;
  tourButton.addEventListener("click", () => { explorer.toggleTour(); tourButton.blur(); });

  const stepButton = $("step-free");
  stepButton.hidden = !explorer?.hasSteps;
  const stepFree = () => { if (explorer?.hasSteps) stepButton.setAttribute("aria-pressed", String(explorer.toggleStepFree())); };
  stepButton.addEventListener("click", () => { stepFree(); stepButton.blur(); });

  // the search box leaves room for however many buttons this venue has
  const fitSearch = () => document.documentElement.style.setProperty("--tools", `${document.querySelector(".toolbar").offsetWidth + 10}px`);
  fitSearch();
  addEventListener("resize", fitSearch);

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
    KeyL: () => stepFree(),
    KeyP: () => explorer?.toggleTour(),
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
  let waited = 0;
  const firstYaw = state.yaw;
  viewer.onStep((dt) => {
    if (!active) { // behind the welcome screen the view turns slowly from side to side
      if (!autostart && !reducedMotion()) state.yaw = firstYaw + 0.22 * Math.sin((waited += dt) * 0.22);
      return;
    }
    const move = input.move();
    if (move.active) { rig.cancel(); explorer?.takeOver(); }
    if (move.turn) { rig.cancel(); state.yaw += move.turn * TURN_SPEED * dt; explorer?.session.guide.holdSteering(0.4); }
    if (!explorer?.session.guide.active) walker.step(dt, move); else walker.stop();
    explorer?.step(dt);
    ground.update(dt);
    rig.update(dt);
  });
  // the hall doors swing open in front of the visitor (walking, guided tour or a route) and close behind them
  let doors = null;
  if (cfg.doors) {
    createDoors({ THREE, scene: viewer.scene, splat, state, url: cfg.doors, reducedMotion, makeLeaf: viewer.makeSplat })
      .then((d) => { doors = d; }).catch((e) => console.warn("door leaves not loaded:", e));
  }
  viewer.onStep((dt) => doors?.update(dt));
  viewer.onOverlay((dt) => {
    explorer?.overlay(dt);
    stats.frame(dt);
  });

  // ---- start ----
  const sharpen = createSharpenPill({ loading: viewer.loading, enabled: !clean, reducedMotion });
  enterScene = (tour = false) => {
    splash.hide();
    sharpen.show();
    active = true;
    document.body.classList.add("entered");
    if (!autostart && !clean && !reducedMotion()) { // stepping in: the venue rushes into focus and the interface lands around it
      document.body.classList.add("arriving");
      setTimeout(() => document.body.classList.remove("arriving"), 1600);
    }
    if (venue.warning) toast(venue.warning, 6000);
    const to = qs.get("to");
    if (to && explorer) {
      const target = explorer.lookup(to);
      if (target) explorer.select(target);
      else toast("That place is not on this map");
    }
    if ((tour || qs.has("tour")) && explorer?.tour.available) explorer.toggleTour();
    else if (!autostart && !clean && !explorer?.tour.available) help.openOnFirstVisit(); // a venue with a tour explains itself on the welcome screen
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
    get tour() { return explorer?.tour ?? null; },
    loading: viewer.loading.state, // { partsLoaded, partsTotal, bytesLoaded, bytesTotal }, kept up to date
    get doors() { return doors?.doors.map((d) => ({ name: d.name, angle: d.motion.angle, open: d.motion.open, at: [d.at.x, d.at.z], out: [d.outW.x, d.outW.z] })) ?? []; },
  };

  const places = store?.pois.length ?? 0;
  let walkable = 0; // square metres of floor a visitor can stand on, from the walkable map
  if (grid) { for (let i = 0; i < grid.navigable.length; i++) walkable += grid.navigable[i] ? 1 : 0; walkable *= grid.res * grid.res; }
  const millions = splatCount >= 1e6 ? `${(splatCount / 1e6).toFixed(1)} M` : splatCount.toLocaleString();
  splash.ready(`${splatCount.toLocaleString()} splats${places ? ` · ${places} places · ${store.zones.length} rooms` : ""}`, explorer?.tour.available ? {
    title: venue.name.split(/[:(]/)[0].trim() || "Parallax", tour: true,
    lead: "Rebuilt from a phone video. Walk anywhere, search a place, or let the route lead you there.",
    stats: [[String(places), "places to find"], [String(store.zones.length), "rooms"], ...(walkable ? [[`${Math.round(walkable)} m²`, "floor you can walk"]] : []), [millions, "3D splats"]],
  } : null);
  if (autostart) enterScene();
}

start().catch((e) => { // never leave the visitor on a loading screen that will not finish
  console.error(e);
  splash.fail("The viewer could not start", String(e?.message || e));
});
