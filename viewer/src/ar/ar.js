// Phone AR: the route ribbon over the live camera. The phone's sensors say where it points and count the steps; one look
// at a known place lines the map up with the room. Uses the same map, places and route planner as the 3D viewer.
// On top of the ribbon: a live next-move card with distance and time, spoken directions with captions, a heading-up
// map of the venue, and tags on known places passed on the way.
import * as THREE from "three";
import { buildSearchIndex, loadVenue } from "../app/places.js";
import { wrapAngle, yawTowards } from "../app/angles.js";
import { cumulativeLength, describeRoute, planRoute } from "../nav/planner.js";
import { createRoute3d } from "../render/route3d.js";
import { $, icon, setText } from "../ui/dom.js";
import { along, cameraQuaternion, createPedometer, turned, yawOf } from "./motion.js";
import { arrivalSide, createAnnouncer, eta, maneuver, metres, routeLandmarks } from "./guidance.js";
import { createVoice, listenOnce } from "./voice.js";
import { createMinimap } from "./minimap.js";
import { createSearchView, PLAN_MS } from "./searchview.js";

const EYE = 1.45, STRIDE = 0.68, ARRIVE = 1.2, NUDGE = 1, TAG_REACH = 7; // metres
const qs = new URLSearchParams(location.search);
const screens = ["setup", "align", "guide", "done"];
const show = (name) => { screens.forEach((s) => { $(s).hidden = s !== name; }); document.body.dataset.screen = name; };
const problem = (text) => { $("problem").hidden = !text; setText($("problem"), text ?? ""); };

const venue = await loadVenue({ editMode: false });
if (!venue.grid || !venue.store.pois.length) { problem("The map of this space did not load. Check the connection and reload."); throw new Error("no map"); }
const { grid, store } = venue;
const places = store.pois.filter((p) => p.approach).sort((a, b) => a.name.localeCompare(b.name));
const option = (p) => new Option(p.name, p.id);
$("from").append(...places.map(option));
$("to").append(...places.map(option));
$("from").value = store.get(qs.get("from"))?.approach ? qs.get("from") : store.get("lifts") ? "lifts" : places[0].id;
$("to").value = store.get(qs.get("to"))?.approach ? qs.get("to") : store.get("stage") ? "stage" : places[1]?.id ?? places[0].id;
const accent = getComputedStyle(document.documentElement).getPropertyValue("--c-accent").trim();

// ---- the setup sheet: a preview of the way, and "say where to go" ----
function preview() {
  const from = store.get($("from").value), to = store.get($("to").value);
  if (!from || !to || from === to) { setText($("preview"), ""); return; }
  const plan = planRoute($("level").checked ? grid.stepFree() : grid, from.approach, to.approach);
  setText($("preview"), plan.ok ? `${metres(plan.length)} · ${eta(plan.length)} on foot` : "No walkable way between these two");
}
for (const id of ["from", "to", "level"]) $(id).addEventListener("change", preview);
preview();
const search = buildSearchIndex(store);
if (globalThis.SpeechRecognition || globalThis.webkitSpeechRecognition) {
  $("ask").hidden = false;
  $("ask").addEventListener("click", async () => {
    problem(null);
    $("ask").classList.add("listening");
    try {
      const heard = await listenOnce();
      const hit = heard.map((h) => search.search(h, { limit: 1 })[0]).find((r) => r && store.get(r.id)?.approach);
      if (hit) { $("to").value = hit.id; preview(); setText($("ask-said"), `Heard "${heard[0]}"`); } else problem(heard.length ? `No place called "${heard[0]}" here. Try another name.` : "Did not catch that. Try again.");
    } catch (e) { problem(e.message); } finally { $("ask").classList.remove("listening"); }
  });
}

// ---- drawing over the camera ----
const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
renderer.domElement.id = "over";
$("video").after(renderer.domElement);
const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(60, 1, 0.05, 60);
const ribbon = createRoute3d(scene, { color: accent, floorAt: (x, z) => grid.floorAt(x, z), reach: 8 });


function resize() {
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setSize(innerWidth, innerHeight);
  camera.aspect = innerWidth / innerHeight;
  camera.fov = camera.aspect < 1 ? 62 : 40; // a phone's main lens while filming, upright and on its side
  camera.updateProjectionMatrix();
}
addEventListener("resize", resize);
resize();

// ---- sensors ----
let device = null, offset = 0, route = null, travelled = 0, sensed = false;
const pedometer = createPedometer({ onStep: () => { if (route && planning === null) move(along(STRIDE, wrapAngle(heading() - ahead()))); } });
const heading = () => (device ? yawOf(device) + offset : 0);

async function openSensors() {
  // iPhones ask once, and only straight from a tap
  for (const kind of [window.DeviceOrientationEvent, window.DeviceMotionEvent]) {
    if (typeof kind?.requestPermission === "function" && (await kind.requestPermission()) !== "granted") throw new Error("Motion access was refused. Reload the page and choose Allow.");
  }
  addEventListener("deviceorientation", (e) => {
    if (e.alpha === null) return;
    sensed = true;
    device = cameraQuaternion(e.alpha, e.beta, e.gamma, screen.orientation?.angle ?? window.orientation ?? 0);
  });
  addEventListener("devicemotion", (e) => {
    const a = e.accelerationIncludingGravity;
    if (a && a.x !== null) pedometer(Math.hypot(a.x, a.y, a.z), performance.now() / 1000);
  });
}
async function openCamera() {
  if (!navigator.mediaDevices?.getUserMedia) throw new Error("This browser cannot open the camera. Use Safari or Chrome on an https address.");
  const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 } }, audio: false })
    .catch(() => { throw new Error("The camera did not open. Allow camera access for this page, then try again."); });
  $("video").srcObject = stream;
  await $("video").play();
}

// ---- voice and the map ----
// the spoken line also goes to a hidden live region for screen readers, and to a log the demo recorder reads
const spoken = (window.__spoken = []);
const voice = createVoice({ caption: (text) => { setText($("say-text"), text ?? ""); if (text) spoken.push({ t: performance.now(), text }); } });
const minimap = createMinimap($("minimap"), grid, { accent });
$("minimap").addEventListener("click", () => minimap.toggle());
function setVoice(on) {
  voice.set(on);
  $("voice").setAttribute("aria-pressed", String(on));
  $("voice").innerHTML = icon(on ? "speaker" : "speaker-off");
  $("voice").setAttribute("aria-label", on ? "Mute the voice" : "Speak the directions");
}
$("voice").addEventListener("click", () => setVoice(!voice.on));
setVoice($("speak").checked);
$("speak").addEventListener("change", () => setVoice($("speak").checked));

// ---- the way there ----
const at = (distance) => {
  const { path, cum } = route;
  let i = 1;
  while (i < cum.length - 1 && cum[i] < distance) i++;
  const u = Math.min(1, Math.max(0, (distance - cum[i - 1]) / (cum[i] - cum[i - 1] || 1)));
  return { x: path[i - 1].x + (path[i].x - path[i - 1].x) * u, z: path[i - 1].z + (path[i].z - path[i - 1].z) * u, i };
};
const ahead = () => { const p = at(travelled), q = at(Math.min(route.length, travelled + 1)); return yawTowards(p.x, p.z, q.x, q.z); };
let announcer = null, tags = [], planning = null;
const searchView = createSearchView($("search"), grid, { accent, onCount: (n) => { setText($("plan-cells"), n.toLocaleString("en-IN")); setText($("plan-share"), `${Math.max(1, Math.round((100 * n) / searchView.walkable))}%`); } });

function move(metresWalked) {
  if (!route) return;
  travelled = Math.min(route.length, Math.max(0, travelled + metresWalked));
  ribbon.progress(travelled);
  if (route.length - travelled <= ARRIVE) arrive();
}
function arrive() {
  const to = route.to;
  setText($("done-name"), to.name);
  setText($("done-side"), route.side === "ahead" ? "Right ahead of you" : `On your ${route.side}`);
  setText($("done-text"), to.description ?? "");
  $("in3d").href = `./?to=${encodeURIComponent(to.id)}`;
  voice.say(announcer.arrived());
  navigator.vibrate?.([60, 60, 120]);
  ribbon.clear(); minimap.clear(); clearTags();
  route = null;
  show("done");
}

function makeTags(list) {
  clearTags();
  tags = list.map((l) => {
    const el = document.createElement("div");
    el.className = "tag"; el.hidden = true;
    el.innerHTML = `<span class="tag-dot"></span><span class="tag-name"></span><span class="tag-far"></span>`;
    setText(el.querySelector(".tag-name"), l.name);
    $("tags").append(el);
    return { ...l, el, y: Math.max(l.position[1], grid.floorAt(l.position[0], l.position[2]) + 0.9) };
  });
}
function clearTags() { $("tags").replaceChildren(); tags = []; }
const v = new THREE.Vector3();
function placeTags(here) {
  const top = $("move").getBoundingClientRect().bottom + 44; // tags stay clear of the card
  for (const t of tags) {
    const far = Math.hypot(t.position[0] - here.x, t.position[2] - here.z);
    v.set(t.position[0], t.y, t.position[2]).project(camera);
    const inFront = v.z < 1 && Math.abs(v.x) < 1.1 && Math.abs(v.y) < 1.1;
    let y = ((1 - v.y) / 2) * innerHeight;
    const visible = inFront && far < TAG_REACH && t.at > travelled - 0.5 && y > top;
    t.el.hidden = !visible;
    if (!visible) continue;
    t.el.style.transform = `translate(${((v.x + 1) / 2) * innerWidth}px, ${y}px) translate(-50%, -100%)`;
    t.el.style.opacity = String(Math.max(0.35, Math.min(1, 1.4 - far / TAG_REACH)));
    setText(t.el.querySelector(".tag-far"), metres(far));
  }
}

$("start").addEventListener("click", async () => {
  problem(null);
  const from = store.get($("from").value), to = store.get($("to").value);
  if (from === to) { problem("Choose two different places."); return; }
  $("start").disabled = true;
  voice.unlock();
  try {
    await openSensors();
    await openCamera();
    setText($("align-name"), from.name);
    show("align");
    setTimeout(() => { if (!sensed) problem("No motion sensors here. Open this page on a phone."); }, 2500);
  } catch (e) { problem(e.message); } finally { $("start").disabled = false; }
});
$("aligned").addEventListener("click", () => {
  if (!device) { problem("No motion sensors here. Open this page on a phone."); return; }
  const from = store.get($("from").value), to = store.get($("to").value), stand = from.approach;
  const level = $("level").checked, plan = planRoute(level ? grid.stepFree() : grid, stand, to.approach, { trace: true });
  if (!plan.ok) { problem(level ? `Every way to ${to.name} has steps.` : `There is no walkable way to ${to.name} from here.`); return; }
  problem(null);
  offset = yawTowards(stand.x, stand.z, from.position[0], from.position[2]) - yawOf(device);
  const cum = cumulativeLength(plan.path), side = arrivalSide(plan.path, to.position);
  const landmarks = routeLandmarks(plan.path, cum, store.pois, { exclude: [from.id, to.id] });
  route = { path: plan.path, cum, length: plan.length, steps: describeRoute(plan.waypoints, -heading()), to, side, landmarks };
  announcer = createAnnouncer({ length: route.length, steps: route.steps, destination: to.name, side, landmarks });
  travelled = 0;
  ribbon.set(plan.path, to.position);
  minimap.set(plan.path, to.position, landmarks);
  makeTags(landmarks);
  show("guide");
  move(0);
  // first show how the way was found: the planner's own A* search, replayed
  setText($("plan-len"), metres(plan.length));
  searchView.start(plan, stand, to.approach);
  planning = performance.now();
  $("plan").hidden = false; $("plan").style.opacity = "1";
});
$("further").addEventListener("click", () => move(NUDGE));
$("nearer").addEventListener("click", () => move(-NUDGE));
for (const id of ["stop", "again"]) $(id).addEventListener("click", () => { planning = null; $("plan").hidden = true; searchView.stop(); ribbon.clear(); minimap.clear(); clearTags(); voice.stop(); route = null; show("setup"); });

const clock = new THREE.Clock();
let shown = "";
renderer.setAnimationLoop(() => {
  const dt = Math.min(clock.getDelta(), 0.1);
  ribbon.update(dt);
  voice.update();
  if (device) camera.quaternion.set(...turned(device, offset));
  if (route) {
    const p = at(travelled), off = wrapAngle(heading() - ahead());
    camera.position.set(p.x, grid.floorAt(p.x, p.z) + EYE, p.z);
    $("turn").hidden = Math.abs(off) < 0.9;
    $("turn").classList.toggle("right", wrapAngle(ahead() - heading()) < 0);
    const m = maneuver({ length: route.length, steps: route.steps, destination: route.to.name, side: route.side }, travelled, off);
    const key = `${m.icon}|${m.title}`;
    if (key !== shown) { shown = key; $("next-icon").innerHTML = icon(m.icon); }
    setText($("next"), m.title);
    setText($("next-detail"), m.detail);
    setText($("left"), metres(route.length - travelled));
    $("bar").style.transform = `scaleX(${m.progress})`;
    if (planning !== null) {
      const fade = searchView.draw(performance.now() - planning);
      $("plan").style.opacity = String(fade);
      if (fade <= 0 || performance.now() - planning > PLAN_MS) { planning = null; $("plan").hidden = true; searchView.stop(); }
    } else voice.say(announcer.update(travelled, off, performance.now() / 1000));
    camera.updateMatrixWorld();
    placeTags(p);
    minimap.draw(p, heading(), p.i);
  } else $("turn").hidden = true;
  renderer.render(scene, camera);
});
show("setup");
window.__ar = { get route() { return route; }, get travelled() { return travelled; }, get heading() { return heading(); }, camera };
