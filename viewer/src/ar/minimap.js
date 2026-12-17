// A small heading-up map in the corner of the AR view, drawn from the venue's own walkable map: the floor you can walk
// on, the route (walked part faded), places on the way, the destination, and you with the direction the phone faces.

/**
 * @param {HTMLCanvasElement} canvas
 * @param {import('../nav/grid.js').NavGrid} grid
 * @param {{accent:string}} o
 */
export function createMinimap(canvas, grid, { accent }) {
  const g = canvas.getContext("2d");
  // the floor plan once, one pixel per map cell: walkable floor bright, the rest of what was seen faint
  const base = document.createElement("canvas");
  base.width = grid.w; base.height = grid.h;
  const bg = base.getContext("2d"), img = bg.createImageData(grid.w, grid.h);
  for (let i = 0; i < grid.w * grid.h; i++) {
    const walk = grid.navigable[i] === 1, seen = grid.states[i] === 1, wall = grid.states[i] === 2;
    const a = walk ? 120 : seen ? 40 : wall ? 70 : 0, c = wall ? 120 : 235;
    img.data.set([c, c, c, a], i * 4);
  }
  bg.putImageData(img, 0, 0);
  let route = null, marks = [], place = null, big = false;

  return {
    set(path, destination, landmarks) { route = path; place = destination; marks = landmarks; },
    clear() { route = null; },
    toggle() { big = !big; canvas.classList.toggle("big", big); return big; },
    /** @param {{x:number,z:number}} at where the walker is @param {number} heading viewer yaw @param {number} walkedIndex */
    draw(at, heading, walked) {
      const dpr = Math.min(devicePixelRatio || 1, 3), size = canvas.clientWidth;
      if (!size) return;
      const px = Math.round(size * dpr);
      if (canvas.width !== px || canvas.height !== px) { canvas.width = px; canvas.height = px; } // both: a fresh canvas is 300 x 150
      const r = size / 2, scale = big ? 9 : 6.5; // pixels a metre
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, size, size);
      g.save();
      g.beginPath(); g.arc(r, r, r - 1, 0, Math.PI * 2); g.clip();
      g.fillStyle = "rgba(14,15,18,.82)"; g.fillRect(0, 0, size, size);
      g.translate(r, r + r * 0.28); g.rotate(heading); g.scale(scale, scale); g.translate(-at.x, -at.z);
      g.imageSmoothingEnabled = true;
      g.drawImage(base, grid.x0, grid.z0, grid.w * grid.res, grid.h * grid.res);
      if (route) {
        const line = (from, to, style, width) => {
          if (to - from < 1) return;
          g.beginPath(); g.moveTo(route[from].x, route[from].z);
          for (let i = from + 1; i < to; i++) g.lineTo(route[i].x, route[i].z);
          g.strokeStyle = style; g.lineWidth = width; g.lineCap = "round"; g.lineJoin = "round"; g.stroke();
        };
        line(0, Math.min(route.length, walked + 1), "rgba(255,255,255,.35)", 0.22);
        line(Math.max(0, walked), route.length, accent, 0.42);
      }
      g.restore();
      // markers stay upright: place them by hand
      const toScreen = (x, z) => {
        const dx = (x - at.x) * scale, dz = (z - at.z) * scale, c = Math.cos(heading), s = Math.sin(heading);
        return [r + dx * c - dz * s, r + r * 0.28 + dx * s + dz * c];
      };
      for (const m of marks) {
        const [x, y] = toScreen(m.position[0], m.position[2]);
        if (Math.hypot(x - r, y - r) > r - 6) continue;
        g.fillStyle = "#f5f4f1"; g.beginPath(); g.arc(x, y, 2.6, 0, Math.PI * 2); g.fill();
      }
      if (place) {
        let [x, y] = toScreen(place[0], place[2]);
        const d = Math.hypot(x - r, y - r), max = r - 10;
        if (d > max) { x = r + ((x - r) / d) * max; y = r + ((y - r) / d) * max; } // off the map: pinned to the edge
        g.fillStyle = accent; g.strokeStyle = "#0b0c0e"; g.lineWidth = 2;
        g.beginPath(); g.arc(x, y, 6, 0, Math.PI * 2); g.fill(); g.stroke();
        g.fillStyle = "#0b0c0e"; g.beginPath(); g.arc(x, y, 2, 0, Math.PI * 2); g.fill();
      }
      // you: a dot with the phone's view as a cone, always pointing up
      const yx = r, yy = r + r * 0.28;
      const cone = g.createRadialGradient(yx, yy, 0, yx, yy, 34);
      cone.addColorStop(0, "rgba(255,122,61,.55)"); cone.addColorStop(1, "rgba(255,122,61,0)");
      g.fillStyle = cone; g.beginPath(); g.moveTo(yx, yy); g.arc(yx, yy, 34, -Math.PI / 2 - 0.5, -Math.PI / 2 + 0.5); g.closePath(); g.fill();
      g.fillStyle = "#fff"; g.beginPath(); g.arc(yx, yy, 6, 0, Math.PI * 2); g.fill();
      g.fillStyle = accent; g.beginPath(); g.arc(yx, yy, 4, 0, Math.PI * 2); g.fill();
      g.strokeStyle = "rgba(255,255,255,.18)"; g.lineWidth = 1; g.beginPath(); g.arc(r, r, r - 0.5, 0, Math.PI * 2); g.stroke();
    },
  };
}
