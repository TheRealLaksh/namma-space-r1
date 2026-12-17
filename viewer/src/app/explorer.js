// Everything that needs a walkable map: search, place tags, the minimap, routes, the place card and tagging.
// It connects the route flow (route-session.js) to what is on screen.
import * as THREE from "three";
import { ROOM_PREFIX, roomDestinations } from "../poi/rooms.js";
import { createGridView } from "../render/gridview.js";
import { createRoute3d } from "../render/route3d.js";
import { $, icon } from "../ui/dom.js";
import { createLabels } from "../ui/labels.js";
import { createMinimap } from "../ui/minimap.js";
import { createCard, createRoutePanel, toast } from "../ui/panels.js";
import { createRoomTracker } from "../ui/room-tracker.js";
import { createSearchUi } from "../ui/search-ui.js";
import { createTagger } from "../ui/tagger.js";
import { createTourBar } from "../ui/tour-bar.js";
import { clamp, pitchTowards, yawTowards } from "./angles.js";
import { buildSearchIndex } from "./places.js";
import { createRouteSession } from "./route-session.js";
import { createTour } from "./tour.js";
import { createWalkingDistances } from "./walking-distances.js";

const MAP_SNAP = 0.5; // metres a click on the map may miss the walkable floor by

/** Keep `?to=<id>` in the address in step with the route, so a link opens the same one. */
function setLink(id) {
  const url = new URL(location.href);
  if (id) url.searchParams.set("to", id); else url.searchParams.delete("to");
  history.replaceState(null, "", url);
}

/**
 * @param {object} o
 * @param {ReturnType<import('./viewer.js').createViewer>} o.viewer
 * @param {{grid:import('../nav/grid.js').NavGrid, store:import('../poi/store.js').PoiStore, base:string}} o.venue
 * @param {ReturnType<import('./camera-rig.js').createCameraRig>} o.rig
 * @param {number} o.speed
 * @param {() => boolean} o.reducedMotion
 * @param {boolean} o.editMode
 */
export function createExplorer({ viewer, venue, rig, speed, reducedMotion, editMode }) {
  const { grid, store, base } = venue;
  const { state, scene, camera } = viewer;
  const where = () => ({ x: state.pos.x, z: state.pos.z });
  const roomOf = (target) => (target.room ? "" : store.zoneOf(target)?.name ?? "");

  let stepFree = false, level = null; // the map without steps is worked out the first time it is asked for
  const ways = () => (stepFree ? (level ??= grid.stepFree()) : grid);
  let rooms = roomDestinations(store);
  let index = buildSearchIndex(store, rooms);
  /** A place or a room by its id, or null. */
  const lookup = (id) => store.get(id) ?? rooms.find((r) => r.id === id) ?? null;
  const distances = createWalkingDistances({ grid, ways, lookup, where });
  const accent = getComputedStyle(document.documentElement).getPropertyValue("--c-accent").trim();
  const route3d = createRoute3d(scene, { color: accent, still: reducedMotion, floorAt: (x, z) => grid.floorAt(x, z) });
  const floor = createGridView(scene, grid);
  const room = createRoomTracker({ store, el: $("room") });
  let tagger = null;

  const search = createSearchUi({ getIndex: () => index, lookup, roomOf, distances: () => distances.current(), onSelect: (target) => select(target) });
  const labels = createLabels({ THREE, camera, store, grid, onPick: (poi) => select(poi) });
  const minimap = createMinimap({ canvas: $("minimap"), grid, store, state, onPick: pickOnMap });
  const card = createCard({ onGo: (poi) => select(poi), onSearch: () => search.focus() });
  const panel = createRoutePanel({
    speed,
    onGuide: () => session.go("walk"),
    onStop: () => session.stop(),
    onJump: () => session.go("jump"),
    onCancel: () => session.cancel(),
  });

  const session = createRouteSession({
    grid, ways, state, rig, speed, reducedMotion,
    view: {
      show(route, fresh) {
        const { target, path } = route;
        route3d.set(path, target.spot || target.room ? null : target.position); // no marker above a bare floor spot
        minimap.setRoute(path, target.id);
        labels.setTarget(target.id);
        if (fresh) { card.hide(); panel.show(route, target.spot ? "" : roomOf(target)); } else panel.update(route);
      },
      progress(travelled) { panel.progress(travelled); route3d.progress(travelled); minimap.progress(travelled); },
      guiding(mode) {
        panel.setGuiding(mode);
        if (mode === "teleport") $("fade").animate([{ opacity: 1 }, { opacity: 0 }], { duration: 350 });
      },
      clear() {
        route3d.clear();
        minimap.setRoute(null);
        labels.setTarget(null);
        panel.setGuiding(null);
        panel.hide();
        search.setQuery("");
        setLink(null);
      },
      arrived(target) {
        if (tour.arrived(target)) return;
        if (target.spot) toast("You are there");
        else card.show({ poi: target, room: roomOf(target), arrived: true, at: where() });
      },
      failed(target, reason) {
        if (stepFree && reason !== "goal-not-walkable") { toast(`Every way to ${target.name} from here has steps`, 5200); return; }
        toast(reason === "no-route" ? `There is no walkable way to ${target.name} from here` : `${target.name} has no walkable floor near it`);
      },
    },
  });

  const tourBar = createTourBar({
    onPause: () => tour.pause(), onResume: () => tour.resume(), onNext: () => tour.next(), onBack: () => tour.back(), onEnd: () => tour.end(),
  });
  const tour = createTour({
    stops: venue.tour, lookup,
    walkTo: (target, { speed: pace }) => session.select(target, { travel: reducedMotion() ? "jump" : "walk", pace }),
    halt: () => session.cancel(),
    drift: (angle) => { if (!reducedMotion() && !rig.busy) state.yaw += angle; },
    face: ({ position: [x, y, z] }) => rig.lookTo({ yaw: yawTowards(state.pos.x, state.pos.z, x, z), pitch: pitchTowards(state.pos.y, y, Math.hypot(x - state.pos.x, z - state.pos.z)) }, 3),
    show: (view) => tourBar.show(view),
  });

  /** Show the way to a place, room or map spot; `travel` ("walk" or "jump") starts moving at once. */
  function select(target, { travel = null } = {}) {
    card.hide();
    tour.end();
    if (!session.select(target, { travel }) || !session.route) return;
    search.setQuery(target.spot ? "" : target.name);
    if (target.id) setLink(target.id);
  }

  function pickOnMap(pick) {
    if (!pick.poi && tagger?.mapClick(pick.x, pick.z)) return;
    if (pick.poi) { select(pick.poi, { travel: "jump" }); return; }
    const near = grid.nearestNavigable(pick.x, pick.z, MAP_SNAP);
    if (!near) { toast("That spot is not walkable floor"); return; }
    const [x, z] = grid.cellCenter(near.ix, near.iz);
    const zone = store.zoneMap.zoneAt(x, z);
    select({ id: null, spot: true, name: zone ? `Spot in ${zone.name}` : "Spot on the map", position: [x, grid.floorAt(x, z), z], approach: { x, z } }, { travel: "jump" });
  }

  // map size and visibility
  const mapPanel = $("map"), sizeButton = $("map-size");
  sizeButton.addEventListener("click", () => {
    const large = mapPanel.classList.toggle("large");
    sizeButton.setAttribute("aria-pressed", String(large));
    sizeButton.innerHTML = icon(large ? "shrink" : "expand");
    sizeButton.blur();
    minimap.layout();
  });
  addEventListener("resize", () => minimap.layout());
  document.querySelector(".map-scrim")?.addEventListener("click", () => { if (mapPanel.classList.contains("large")) sizeButton.click(); });

  if (editMode) {
    tagger = createTagger({
      store, minimap, base, where, toast,
      onChange: () => {
        rooms = roomDestinations(store);
        index = buildSearchIndex(store, rooms);
        distances.reset();
        labels.sync();
        minimap.layout();
        search.refresh();
        const target = session.route?.target;
        if (target?.id && !lookup(target.id)) session.cancel();
      },
    });
    tagger.openPanel();
  }

  return {
    session,
    search,
    lookup,
    select,
    cancel: () => session.cancel(),
    /** The visitor pressed a movement key: they drive now. */
    takeOver() {
      if (tour.pause()) { toast("Tour paused. Press P or the play button to go on."); return; }
      if (session.stop()) toast("You are walking now. The route follows you.");
    },
    tour,
    /** Start the guided tour, or pause and continue it. */
    toggleTour() { if (!tour.running) { card.hide(); tour.start(); } else if (!tour.pause()) tour.resume(); },
    /** Name what is at a surface point (or, while tagging, mark it). `quiet` suppresses the "nothing here" note. */
    inspect(point, { quiet = false } = {}) {
      const ground = Math.min(0, grid.floorAt(point.x, point.z)); // places may hang below a raised floor, never below the lowest
      if (tagger?.open) { tagger.setPoint({ x: point.x, y: clamp(point.y, ground + 0.05, grid.floorAt(point.x, point.z) + 3), z: point.z }); return; }
      const found = store.identify(point.x, point.z, undefined, point.y);
      const target = found.poi ?? (found.zone && lookup(ROOM_PREFIX + found.zone.id));
      if (!target && !found.zone) { if (!quiet) toast("Nothing has been named here"); return; }
      card.show({ poi: target, room: target ? roomOf(target) : found.zone.name, at: where() });
    },
    /** Escape: close the card first, then the route. */
    dismiss() { if (tour.running) tour.end(); else if (card.visible) card.hide(); else session.cancel(); },
    /** Plan routes that avoid steps, or every route again. Keeps the current destination. */
    toggleStepFree(on = !stepFree) {
      stepFree = on;
      distances.reset();
      search.refresh();
      const target = session.route?.target;
      if (target) select(target);
      toast(stepFree ? "Step-free routes only" : "All routes, steps included");
      return stepFree;
    },
    hasSteps: Boolean(grid.floorCm),
    toggleMap: () => document.body.classList.toggle("map-off"),
    toggleFloor() { toast(floor.toggle() ? "Walkable floor shown (G to hide)" : "Walkable floor hidden"); },
    toggleTagger: () => tagger?.toggle(),
    step(dt) { session.update(dt); tour.update(dt); },
    overlay(dt) {
      const { x, z } = state.pos;
      route3d.update(dt);
      labels.update(x, z);
      minimap.draw(room.update(x, z));
      card.follow(x, z);
    },
  };
}
