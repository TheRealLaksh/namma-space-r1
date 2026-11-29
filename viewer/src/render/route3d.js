// The route drawn in the 3D scene: a chevron ribbon on the floor, a ring where it ends and a marker above the place.
import * as THREE from "three";
import { cumulativeLength } from "../nav/planner.js";

const WIDTH = 0.3;      // ribbon width, metres
const LIFT = 0.03;      // height above the floor
const SKIP = 0.45;      // metres just ahead of the feet that stay clear, so the ribbon never fills the view

function canvasTexture(width, height, paint) {
  const c = document.createElement("canvas");
  c.width = width; c.height = height;
  paint(c.getContext("2d"));
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

const chevrons = () => canvasTexture(64, 128, (g) => {
  g.fillStyle = "rgba(255,255,255,0.22)";
  g.fillRect(0, 0, 64, 128);
  g.strokeStyle = "#ffffff";
  g.lineWidth = 10; g.lineCap = "round"; g.lineJoin = "round";
  g.beginPath(); g.moveTo(14, 90); g.lineTo(32, 58); g.lineTo(50, 90); g.stroke(); // points towards +v, the way to go
});

/**
 * @param {import('three').Scene} scene
 * @param {object} o
 * @param {string} o.color the accent colour
 * @param {() => boolean} [o.still] when true nothing flows or pulses
 */
export function createRoute3d(scene, { color, still = () => false }) {
  const group = new THREE.Group();
  group.visible = false;
  scene.add(group);
  const flat = (extra = {}) => new THREE.MeshBasicMaterial({ color, transparent: true, depthTest: false, depthWrite: false, side: THREE.DoubleSide, ...extra });
  const add = (geometry, material, order) => {
    const mesh = new THREE.Mesh(geometry, material);
    mesh.renderOrder = order;
    mesh.frustumCulled = false;
    group.add(mesh);
    return mesh;
  };

  const texture = chevrons();
  texture.wrapT = THREE.RepeatWrapping;
  const ribbon = add(new THREE.BufferGeometry(), flat({ map: texture }), 20);
  const ring = add(new THREE.RingGeometry(0.2, 0.27, 40).rotateX(-Math.PI / 2), flat({ opacity: 0.85 }), 21);
  const pin = add(new THREE.ConeGeometry(0.06, 0.14, 4).rotateX(Math.PI), flat(), 22); // tip down, above the place
  let cum = null, pinHeight = 0, time = 0;

  return {
    /**
     * @param {{x:number,z:number}[]} path dense polyline on the floor
     * @param {number[]|null} place [x, y, z] of the thing the route is for; null for a bare spot
     */
    set(path, place) {
      const pos = [], uv = [], idx = [];
      cum = cumulativeLength(path);
      for (let i = 0; i < path.length; i++) {
        const p = path[i], q = path[Math.min(i + 1, path.length - 1)], o = path[Math.max(i - 1, 0)];
        const len = Math.hypot(q.x - o.x, q.z - o.z) || 1;
        const nx = (-(q.z - o.z) / len) * (WIDTH / 2), nz = ((q.x - o.x) / len) * (WIDTH / 2);
        pos.push(p.x + nx, LIFT, p.z + nz, p.x - nx, LIFT, p.z - nz);
        uv.push(0, cum[i] / (WIDTH * 1.4), 1, cum[i] / (WIDTH * 1.4));
        if (i < path.length - 1) { const k = i * 2; idx.push(k, k + 1, k + 2, k + 1, k + 3, k + 2); }
      }
      ribbon.geometry.dispose();
      ribbon.geometry = new THREE.BufferGeometry();
      ribbon.geometry.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
      ribbon.geometry.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
      ribbon.geometry.setIndex(idx);
      const end = path[path.length - 1];
      ring.position.set(end.x, LIFT + 0.01, end.z);
      pin.visible = Boolean(place);
      if (place) { pinHeight = Math.max(place[1], 0.2) + 0.5; pin.position.set(place[0], pinHeight, place[2]); }
      group.visible = true;
      this.progress(0);
    },
    /** Hide what has been walked, `travelled` metres along the path. */
    progress(travelled) {
      if (!cum) return;
      let i = 0;
      while (i < cum.length - 1 && cum[i] < travelled + SKIP) i++;
      ribbon.geometry.setDrawRange(i * 6, Infinity);
    },
    clear() { group.visible = false; cum = null; },
    update(dt) {
      if (!group.visible || still()) return;
      time += dt;
      texture.offset.y -= dt * 0.8; // chevrons flow towards the destination
      ring.scale.setScalar(1 + 0.1 * Math.sin(time * 3));
      pin.position.y = pinHeight + 0.04 * Math.sin(time * 2.4);
      pin.rotation.y = time;
    },
  };
}
