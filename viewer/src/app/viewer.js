// Scene, splat model and render loop. Everything else (input, walking, interface) plugs in through two frame hooks:
// `onStep` moves the visitor, then the camera is placed, then `onOverlay` draws what depends on the camera.
import * as THREE from "three";
import { SparkRenderer, SplatMesh } from "@sparkjsdev/spark";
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
};

/** assets/config.json over the defaults; `?splat=` picks another model file. */
export async function loadConfig(qs) {
  const fromFile = await fetch("assets/config.json").then((r) => (r.ok ? r.json() : {})).catch(() => ({}));
  return { ...DEFAULT_CONFIG, ...fromFile, ...(qs.get("splat") ? { splat: qs.get("splat") } : {}) };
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

  const splat = new SplatMesh({
    url: cfg.splat,
    minRaycastOpacity: 0.1,   // picking: most splats in an indoor scan are translucent
    onProgress: (e) => onProgress?.(e?.loaded ?? 0, e?.lengthComputable === false ? 0 : e?.total ?? 0),
  });
  scene.add(splat);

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
    return { bounds, splatCount: splat.packedSplats?.numSplats ?? splat.numSplats ?? 0 };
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
    THREE, renderer, scene, camera, splat, state, applyTransform, ready,
    onStep: (cb) => steps.push(cb),
    onOverlay: (cb) => overlays.push(cb),
  };
}
