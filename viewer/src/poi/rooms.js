// Rooms as destinations: every named zone with walkable floor can be searched and travelled to, like a place.
// They are derived from the zones, never written to pois.json.
import { normalise } from "../search/search.js";

export const ROOM_PREFIX = "room:"; // slugs never contain a colon, so these ids cannot clash with places

/**
 * One destination per zone, at its most open walkable spot. A zone that already has a place of the same name is
 * left out (the place is the better target).
 *
 * @param {import('./store.js').PoiStore} store
 * @returns {{id:string, name:string, category:'room', room:true, aliases:string[], tags:string[], description:string,
 *            zone:string, position:number[], approach:{x:number, z:number}}[]}
 */
export function roomDestinations(store) {
  const { grid, zones, zoneMap } = store;
  const clearance = grid.clearance;
  const best = new Array(zones.length).fill(-1);
  const score = new Array(zones.length).fill(-Infinity);
  const centres = zones.map((z) => z.polygon.reduce((c, [x, y]) => [c[0] + x / z.polygon.length, c[1] + y / z.polygon.length], [0, 0]));
  for (let i = 0; i < zoneMap.labels.length; i++) {
    const k = zoneMap.labels[i] - 1;
    if (k < 0 || !grid.navigable[i]) continue;
    const ix = i % grid.w, iz = (i - ix) / grid.w;
    if (!grid.isMainArea(ix, iz)) continue;
    const [x, z] = grid.cellCenter(ix, iz);
    // openness first (up to half a metre from walls), then the nearer to the middle of the room the better
    const s = Math.min(clearance[i], 0.5) * 20 - Math.hypot(x - centres[k][0], z - centres[k][1]);
    if (s > score[k]) { score[k] = s; best[k] = i; }
  }
  const taken = new Set(store.pois.map((p) => normalise(p.name)));
  return zones.flatMap((zone, k) => {
    if (best[k] < 0 || taken.has(normalise(zone.name))) return [];
    const ix = best[k] % grid.w;
    const [x, z] = grid.cellCenter(ix, (best[k] - ix) / grid.w);
    return [{
      id: ROOM_PREFIX + zone.id, name: zone.name, category: "room", room: true, aliases: zone.aliases ?? [], tags: [],
      description: "", zone: zone.id, position: [x, grid.floorAt(x, z), z], approach: { x, z },
    }];
  });
}
