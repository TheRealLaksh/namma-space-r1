// The name of the room you are in. It changes when you step into another outline, not in the gaps between them.
import { setText } from "./dom.js";

/**
 * @param {object} o
 * @param {import('../poi/store.js').PoiStore} o.store
 * @param {{textContent:string}} o.el where the name is written
 * @param {string} [o.fallback] shown before the first room is entered
 */
export function createRoomTracker({ store, el, fallback = "Map" }) {
  let room = null;
  return {
    /** @returns the current zone, or null before the first one is entered */
    update(x, z) {
      const found = store.zoneMap.zoneAt(x, z);
      if (found) room = found;
      else if (room && !store.zones.includes(room)) room = null; // the zone was removed in edit mode
      setText(el, room?.name ?? fallback);
      return room;
    },
  };
}
