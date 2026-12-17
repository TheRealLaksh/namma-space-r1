// Debug overlay (press G): the navigation grid drawn on the floor of the 3D scene, so a bad map can be seen in place.
// Green = walkable, red = blocked, blue-grey = free but too close to a wall, nothing = never seen.
import * as THREE from "three";
import { UNKNOWN, OCCUPIED } from "../nav/grid.js";

/** A flat sheet, or one that follows the floor heights when the venue has steps. */
function surface(grid) {
  if (!grid.floorCm) return new THREE.PlaneGeometry(grid.widthM, grid.heightM);
  const sheet = new THREE.PlaneGeometry(grid.widthM, grid.heightM, grid.w, grid.h);
  const at = sheet.attributes.position;
  for (let iz = 0, i = 0; iz <= grid.h; iz++) {
    for (let ix = 0; ix <= grid.w; ix++, i++) at.setZ(i, grid.floorOfCell(ix, iz)); // the sheet's own z points up once it is laid down
  }
  return sheet;
}

/**
 * @param {import('three').Scene} scene
 * @param {import('../nav/grid.js').NavGrid} grid
 * @returns {{toggle: () => boolean}} shows or hides the overlay and reports whether it is now shown
 */
export function createGridView(scene, grid) {
  const canvas = document.createElement("canvas");
  canvas.width = grid.w; canvas.height = grid.h;
  const g = canvas.getContext("2d");
  const img = g.createImageData(grid.w, grid.h);
  for (let i = 0; i < grid.w * grid.h; i++) {
    const s = grid.states[i];
    const [r, gr, b, a] = s === UNKNOWN ? [0, 0, 0, 0] : s === OCCUPIED ? [235, 70, 60, 170] : grid.navigable[i] ? [122, 188, 123, 130] : [110, 140, 190, 110];
    img.data.set([r, gr, b, a], i * 4);
  }
  g.putImageData(img, 0, 0);
  const tex = new THREE.CanvasTexture(canvas);
  tex.magFilter = THREE.NearestFilter; tex.minFilter = THREE.NearestFilter; tex.colorSpace = THREE.SRGBColorSpace;
  const mesh = new THREE.Mesh(
    surface(grid),
    new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthTest: false, depthWrite: false, side: THREE.DoubleSide }),
  );
  mesh.rotation.x = -Math.PI / 2;                                       // image row 0 (smallest z) ends up at -z
  mesh.position.set(grid.x0 + grid.widthM / 2, 0.02, grid.z0 + grid.heightM / 2);
  mesh.renderOrder = 15;
  mesh.visible = false;
  scene.add(mesh);
  return { toggle() { mesh.visible = !mesh.visible; return mesh.visible; } };
}
