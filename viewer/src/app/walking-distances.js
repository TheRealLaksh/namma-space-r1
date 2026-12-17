// Walking distance from where the visitor stands to any place, worked out once per standing cell.
import { createRouter } from "../nav/planner.js";

/**
 * @param {object} o
 * @param {import('../nav/grid.js').NavGrid} o.grid
 * @param {() => import('../nav/grid.js').NavGrid} [o.ways] the map routes are planned on now
 * @param {(id:string) => {approach?:{x:number,z:number}|null}|null} o.lookup the destination behind an id
 * @param {() => {x:number,z:number}} o.where
 * @returns {{current: () => (id:string) => number|null, reset: () => void}} `reset` after places change
 */
export function createWalkingDistances({ grid, ways = () => grid, lookup, where }) {
  let key = "", table = null;
  return {
    current() {
      const { x, z } = where();
      const cell = grid.worldToCell(x, z).join(",");
      if (cell !== key || !table) {
        key = cell;
        const router = createRouter(ways(), { x, z });
        const known = new Map();
        table = (id) => {
          if (!known.has(id)) {
            const target = lookup(id);
            const route = target?.approach ? router.routeTo(target.approach) : null;
            known.set(id, route?.ok ? route.length : null);
          }
          return known.get(id);
        };
      }
      return table;
    },
    reset() { table = null; },
  };
}
