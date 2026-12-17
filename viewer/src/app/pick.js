// Turn a screen position into a point in the scene: the first splat the ray hits, or the floor if it hits none.

/**
 * @param {{THREE: typeof import('three'), camera: object, splat: object, renderer: {domElement: HTMLCanvasElement}, floorAt?: (x:number, z:number) => number}} o
 * @returns {{pick: Function, center: Function, atMouse: Function}} picks at screen coordinates, the centre, or a mouse event
 */
export function createPicker({ THREE, camera, splat, renderer, floorAt = () => 0 }) {
  const raycaster = new THREE.Raycaster();
  const floor = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
  const hit = new THREE.Vector3();

  /**
   * @param {number} ndcX -1..1 across the screen
   * @param {number} ndcY -1..1 up the screen
   * @returns {{x:number,y:number,z:number,source:'splat'|'floor'}|null}
   */
  function pick(ndcX = 0, ndcY = 0) {
    raycaster.setFromCamera({ x: ndcX, y: ndcY }, camera);
    let hits = [];
    try { hits = raycaster.intersectObject(splat, false); } catch { hits = []; }
    const nearest = hits.filter((h) => h.distance > 0.15).sort((a, b) => a.distance - b.distance)[0];
    if (nearest) return { x: nearest.point.x, y: nearest.point.y, z: nearest.point.z, source: "splat" };
    if (!raycaster.ray.intersectPlane(floor, hit)) return null;
    const { origin: o, direction: d } = raycaster.ray, reach = o.distanceTo(hit);
    for (let t = 0.2; t < reach; t += 0.05) {                   // a raised floor is met before the lowest one
      const x = o.x + d.x * t, z = o.z + d.z * t, y = floorAt(x, z);
      if (y > 0 && o.y + d.y * t <= y) return { x, y, z, source: "floor" };
    }
    return { x: hit.x, y: 0, z: hit.z, source: "floor" };
  }

  const center = () => pick(0, 0);
  const atMouse = (e) => {
    const r = renderer.domElement.getBoundingClientRect();
    return pick(((e.clientX - r.left) / r.width) * 2 - 1, -(((e.clientY - r.top) / r.height) * 2 - 1));
  };
  return { pick, center, atMouse };
}
