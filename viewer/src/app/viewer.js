// Scene, splat model and render loop. Everything else (input, walking, interface) plugs in through two frame hooks:
// `onStep` moves the visitor, then the camera is placed, then `onOverlay` draws what depends on the camera.
import * as THREE from "three";
import { SparkRenderer, SplatMesh } from "@sparkjsdev/spark";
import { createLoadProgress, probeSizes } from "./load-progress.js";
import { pickPixelRatio } from "./pixel-ratio.js";

const DEFAULT_CONFIG = {
  splat: "assets/scene.spz",
  rotation: [180, 0, 0],   // degrees; COLMAP is y-down so the default flips X
  scale: 1,
  offset: [0, 0, 0],       // metres, applied after rotation and scale (puts the floor at y = 0)
  eyeY: 0,                 // camera height in scene units after rotation and scale
  start: [0, 0],           // x, z of the start position
  startYaw: 0,             // degrees
  speed: 1.4,              // metres per second (Shift sprints)
  bounds: null,            // [minX, maxX, minZ, maxZ] walkable box when there is no navigation grid, null = from the splat
  fov: 70,                 // vertical field of view, degrees
  background: null,        // "#rrggbb" behind the model, so places the camera never saw do not read as black holes
  splatParts: [],          // extra model files streamed after `splat` (pipeline/web_parts.py), children of it
  splatTotal: null,        // splats in `splat` plus the parts (written by web_parts.py); null = count the first file
  doors: null,            // "assets/doors.json": door leaves that swing open (app/doors.js), written by stage_quick.sh --leaves
};

/** assets/config.json over the defaults; `?splat=` picks another model file. */
export async function loadConfig(qs) {
  const fromFile = await fetch("assets/config.json").then((r) => (r.ok ? r.json() : {})).catch(() => ({}));
  const cfg = { ...DEFAULT_CONFIG, ...fromFile, ...(qs.get("splat") ? { splat: qs.get("splat"), doors: null } : {}) };
  if (qs.has("doors")) cfg.doors = qs.get("doors") || null;   // ?doors= with no value switches the moving doors off
  return cfg;
}

/** True when this browser can create the WebGL 2 context the splat renderer needs. */
export function hasWebGL2() {
  try {
    const gl = document.createElement("canvas").getContext("webgl2");
    gl?.getExtension("WEBGL_lose_context")?.loseContext();
    return Boolean(gl);
  } catch { return false; }
}

/**
 * @param {object} cfg from loadConfig
 * @param {{onProgress?: (loaded:number, total:number) => void, onContextLost?: () => void}} [hooks]
 *   `onProgress` follows the first file; `viewer.loading` follows every file (see load-progress.js)
 */
export function createViewer(cfg, { onProgress, onContextLost } = {}) {
  const renderer = new THREE.WebGLRenderer({ antialias: false, powerPreference: "high-performance" });
  const coarse = matchMedia("(pointer: coarse)").matches;
  const scene = new THREE.Scene();
  if (cfg.background) scene.background = new THREE.Color(cfg.background);
  const camera = new THREE.PerspectiveCamera(cfg.fov, 1, 0.02, 500);
  camera.rotation.order = "YXZ";

  function resize() {
    renderer.setPixelRatio(pickPixelRatio({ dpr: devicePixelRatio, width: innerWidth, height: innerHeight, coarse }));
    renderer.setSize(innerWidth, innerHeight);
    camera.aspect = innerWidth / innerHeight;
    camera.fov = camera.aspect < 1 ? Math.min(90, cfg.fov + (1 - camera.aspect) * 45) : cfg.fov; // upright phones see more
    camera.updateProjectionMatrix();
  }
  resize();
  addEventListener("resize", resize);
  renderer.domElement.id = "view";
  renderer.domElement.addEventListener("webglcontextlost", () => onContextLost?.());
  document.body.prepend(renderer.domElement);
  scene.add(new SparkRenderer({ renderer }));

  const partUrls = cfg.splatParts || [];
  const loading = createLoadProgress([cfg.splat, ...partUrls]);
  if (partUrls.length) probeSizes(loading);
  const total = (e) => (e?.lengthComputable === false ? 0 : e?.total ?? 0);
  const splat = new SplatMesh({
    url: cfg.splat,
    minRaycastOpacity: 0.1,   // picking: most splats in an indoor scan are translucent
    onProgress: (e) => { loading.progress(0, e?.loaded ?? 0, total(e)); onProgress?.(e?.loaded ?? 0, total(e)); },
  });
  scene.add(splat);
  // Extra detail: a big model is served as several files under the host's 25 MiB limit. The first file holds the most
  // visible splats, so the venue shows at once; the parts are children of it (same transform). They start only once the
  // first file is in, one after another, so the first file has the whole connection and each part sharpens the view
  // as soon as it lands.
  const parts = [];
  const partsLoaded = splat.initialized.then(async () => {
    loading.done(0);
    for (let i = 0; i < partUrls.length; i++) {
      const part = new SplatMesh({ url: partUrls[i], minRaycastOpacity: 0.1, onProgress: (e) => loading.progress(i + 1, e?.loaded ?? 0, total(e)) });
      splat.add(part);
      parts.push(part);
      try { await part.initialized; } catch (e) { console.warn("a detail part did not load", partUrls[i], e); }
      loading.done(i + 1); // a part that failed counts as finished: the venue is whole without it, only softer
    }
  });
  partsLoaded.catch(() => {}); // the first file failing is reported by ready()

  const state = {
    yaw: THREE.MathUtils.degToRad(cfg.startYaw),
    pitch: 0,
    pos: new THREE.Vector3(cfg.start[0], cfg.eyeY, cfg.start[1]),
  };

  function applyTransform() {
    splat.rotation.set(...cfg.rotation.map(THREE.MathUtils.degToRad));
    splat.scale.setScalar(cfg.scale);
    splat.position.set(...cfg.offset);
    splat.updateMatrixWorld(true);
    state.pos.y = cfg.eyeY;
  }

  /** Resolves once the model is loaded, with the walking box (from the config or the model) and the splat count. */
  async function ready(qs) {
    await splat.initialized;
    applyTransform();
    let bounds = cfg.bounds;
    if (!bounds) {
      const box = splat.getBoundingBox(true);
      const margin = 0.35;
      bounds = [box.min.x + margin, box.max.x - margin, box.min.z + margin, box.max.z - margin];
      const c = box.getCenter(new THREE.Vector3());
      if (!qs.has("keepstart") && !cfg.start.some(Boolean)) { state.pos.x = c.x; state.pos.z = c.z; }
    }
    const count = (m) => m.packedSplats?.numSplats ?? m.numSplats ?? 0;
    return { bounds, splatCount: cfg.splatTotal ?? count(splat) };
  }

  const steps = [], overlays = [];
  const clock = new THREE.Clock();
  renderer.setAnimationLoop(() => {
    const dt = Math.min(clock.getDelta(), 0.1);
    for (let i = 0; i < steps.length; i++) steps[i](dt);
    camera.position.copy(state.pos);
    camera.rotation.set(state.pitch, state.yaw, 0);
    camera.updateMatrixWorld();
    for (let i = 0; i < overlays.length; i++) overlays[i](dt);
    renderer.render(scene, camera);
  });

  return {
    THREE, renderer, scene, camera, splat, state, applyTransform, ready, loading, partsLoaded,
    makeSplat: (opts) => new SplatMesh(opts),
    onStep: (cb) => steps.push(cb),
    onOverlay: (cb) => overlays.push(cb),
  };
}
