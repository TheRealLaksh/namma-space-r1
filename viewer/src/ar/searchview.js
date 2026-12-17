// "Finding the way": replays the route planner's own A* search on the venue's walkable map before the guide starts.
// Every cell drawn is one A* really closed, in the order it closed them; then the grid path it found. Nothing invented.

const SEARCH_MS = 1500, PATH_MS = 650, HOLD_MS = 350, FADE_MS = 300;
export const PLAN_MS = SEARCH_MS + PATH_MS + HOLD_MS + FADE_MS;

/**
 * @param {HTMLCanvasElement} canvas
 * @param {import('../nav/grid.js').NavGrid} grid
 * @param {{accent: string, onCount?: (checked: number) => void}} o
 */
export function createSearchView(canvas, grid, { accent, onCount = () => {} }) {
  const g = canvas.getContext("2d");
  const floor = document.createElement("canvas"), seen = document.createElement("canvas");
  floor.width = seen.width = grid.w; floor.height = seen.height = grid.h;
  const fg = floor.getContext("2d"), img = fg.createImageData(grid.w, grid.h);
  let walkable = 0;
  for (let i = 0; i < grid.w * grid.h; i++) {
    const walk = grid.navigable[i] === 1, wall = grid.states[i] === 2;
    if (walk) walkable++;
    img.data.set(walk ? [235, 235, 235, 70] : wall ? [235, 235, 235, 22] : [0, 0, 0, 0], i * 4);
  }
  fg.putImageData(img, 0, 0);
  const sg = seen.getContext("2d");
  let order = null, cells = null, drawn = 0, view = null;

  return {
    walkable,
    /** Start a replay of `plan` (from planRoute with trace: true). */
    start(plan, from, to) {
      order = plan.trace.order; cells = plan.trace.cells; drawn = 0;
      sg.clearRect(0, 0, grid.w, grid.h);
      // frame the start, the goal and everything searched, turned so the way runs up the screen
      let x0 = Math.min(from.x, to.x), x1 = Math.max(from.x, to.x), z0 = Math.min(from.z, to.z), z1 = Math.max(from.z, to.z);
      for (let k = 0; k < order.length; k += 7) {
        const iz = (order[k] / grid.w) | 0, [x, z] = grid.cellCenter(order[k] - iz * grid.w, iz);
        x0 = Math.min(x0, x); x1 = Math.max(x1, x); z0 = Math.min(z0, z); z1 = Math.max(z1, z);
      }
      const angle = Math.atan2(to.x - from.x, -(to.z - from.z)); // turn the start->goal direction to point up
      const c = Math.cos(-angle), s = Math.sin(-angle);
      const span = Math.max(Math.abs((x1 - x0) * c) + Math.abs((z1 - z0) * s), Math.abs((x1 - x0) * s) + Math.abs((z1 - z0) * c)) + 3;
      view = { cx: (x0 + x1) / 2, cz: (z0 + z1) / 2, angle: -angle, span, from, to };
    },
    /** Draw the replay `elapsed` ms in; returns the overlay's opacity (0 when finished). */
    draw(elapsed) {
      if (!view) return 0;
      const dpr = Math.min(devicePixelRatio || 1, 3), size = canvas.clientWidth;
      const px = Math.round(size * dpr);
      if (canvas.width !== px || canvas.height !== px) { canvas.width = px; canvas.height = px; }
      const want = Math.min(order.length, Math.round(order.length * easeOut(Math.min(1, elapsed / SEARCH_MS))));
      sg.fillStyle = accent;
      for (; drawn < want; drawn++) { const iz = (order[drawn] / grid.w) | 0; sg.fillRect(order[drawn] - iz * grid.w, iz, 1, 1); }
      onCount(drawn);
      const scale = size / view.span;
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, size, size);
      g.save();
      g.translate(size / 2, size / 2); g.rotate(view.angle); g.scale(scale, scale); g.translate(-view.cx, -view.cz);
      g.imageSmoothingEnabled = false;
      g.drawImage(floor, grid.x0, grid.z0, grid.w * grid.res, grid.h * grid.res);
      g.globalAlpha = 0.42; g.drawImage(seen, grid.x0, grid.z0, grid.w * grid.res, grid.h * grid.res); g.globalAlpha = 1;
      // the newest cells: the edge A* is working on
      g.fillStyle = "#ffd2bb";
      for (let k = Math.max(0, drawn - Math.max(40, order.length / 30)); k < drawn; k++) { const iz = (order[k] / grid.w) | 0, [x, z] = grid.cellCenter(order[k] - iz * grid.w, iz); g.fillRect(x - grid.res / 2, z - grid.res / 2, grid.res, grid.res); }
      const along = Math.min(1, Math.max(0, (elapsed - SEARCH_MS) / PATH_MS));
      if (along > 0) {
        const n = Math.max(2, Math.round(cells.length * easeOut(along)));
        g.beginPath();
        for (let k = 0; k < n; k++) { const iz = (cells[k] / grid.w) | 0, [x, z] = grid.cellCenter(cells[k] - iz * grid.w, iz); k ? g.lineTo(x, z) : g.moveTo(x, z); }
        g.strokeStyle = "#fff"; g.lineWidth = 0.22; g.lineCap = "round"; g.lineJoin = "round"; g.stroke();
      }
      const dot = (p, r, fill) => { g.beginPath(); g.arc(p.x, p.z, r, 0, Math.PI * 2); g.fillStyle = fill; g.fill(); };
      dot(view.from, 0.34, "#fff"); dot(view.from, 0.2, accent);
      dot(view.to, 0.4, accent); dot(view.to, 0.16, "#0b0c0e");
      g.restore();
      const out = elapsed - SEARCH_MS - PATH_MS - HOLD_MS;
      return out <= 0 ? 1 : Math.max(0, 1 - out / FADE_MS);
    },
    stop() { view = null; },
  };
}

const easeOut = (t) => 1 - (1 - t) ** 2;
