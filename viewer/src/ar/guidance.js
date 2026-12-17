// Turn-by-turn guidance for the phone AR page: what to do next, how far and how long, which known places are passed on
// which side, and what to say out loud as the walk goes on. Pure functions and a small state machine over the planned
// route, so all of it is tested in node. Nothing here guesses: sides, distances and names come from the map and places.

export const WALK_SPEED = 1.2; // metres a second, a calm indoor pace; every time shown is "about"

/** Side of the line a -> b that the point p is on, looking from a towards b (x right, z towards the viewer). */
export function sideOf(a, b, p, ahead = 0.35) {
  const hx = b.x - a.x, hz = b.z - a.z, len = Math.hypot(hx, hz) || 1;
  const rx = -hz / len, rz = hx / len; // the right hand when facing along a -> b
  const vx = p.x - b.x, vz = p.z - b.z;
  const lateral = vx * rx + vz * rz, along = (vx * hx + vz * hz) / len;
  if (Math.abs(lateral) < ahead && along > 0) return "ahead";
  return lateral > 0 ? "right" : "left";
}

/** Nearest point of a polyline to p: distance along it, sideways distance and the segment it is on. */
export function nearestOnPath(path, cum, p) {
  let best = { at: 0, off: Infinity, i: 0 };
  for (let i = 1; i < path.length; i++) {
    const a = path[i - 1], b = path[i], dx = b.x - a.x, dz = b.z - a.z, l2 = dx * dx + dz * dz || 1e-9;
    const u = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.z - a.z) * dz) / l2));
    const qx = a.x + dx * u, qz = a.z + dz * u, off = Math.hypot(p.x - qx, p.z - qz);
    if (off < best.off) best = { at: cum[i - 1] + (cum[i] - cum[i - 1]) * u, off, i };
  }
  return best;
}

/**
 * Known places passed on the way, in walking order: within `maxOff` metres of the route, not the start or the end.
 * @param {{x:number,z:number}[]} path @param {number[]} cum
 * @param {{id:string,name:string,position:number[]}[]} places
 */
export function routeLandmarks(path, cum, places, { exclude = [], maxOff = 1.6, gap = 2.5 } = {}) {
  const length = cum[cum.length - 1], found = [];
  for (const p of places) {
    if (exclude.includes(p.id) || !p.position) continue;
    const at = { x: p.position[0], z: p.position[2] }, near = nearestOnPath(path, cum, at);
    if (near.off > maxOff || near.at < 1.5 || near.at > length - 1) continue;
    const a = path[Math.max(0, near.i - 1)], b = path[near.i];
    found.push({ id: p.id, name: p.name, position: p.position, at: near.at, off: near.off, side: sideOf(a, b, at, 0) });
  }
  found.sort((u, v) => u.at - v.at);
  return found.filter((l, k) => k === 0 || l.at - found[k - 1].at >= gap); // one call-out per stretch of the way
}

/** Which side of the walker the destination is on as the route ends. */
export function arrivalSide(path, place) {
  if (!place || path.length < 2) return "ahead";
  let k = path.length - 2;
  const end = path[path.length - 1];
  while (k > 0 && Math.hypot(end.x - path[k].x, end.z - path[k].z) < 0.6) k--; // look back far enough for a direction
  return sideOf(path[k], end, { x: place[0], z: place[2] });
}

/** Turns in the route, with the distance along it at which each happens. */
export function turnsAlong(steps) {
  const turns = [];
  let walked = 0;
  for (const s of steps) {
    if (s.type === "walk") walked += s.metres;
    else if (s.type === "turn-left" || s.type === "turn-right") turns.push({ at: walked, side: s.type === "turn-left" ? "left" : "right", degrees: s.degrees });
  }
  return turns;
}

const round = (m) => (m >= 10 ? Math.round(m) : Math.round(m * 2) / 2);
/** "16 m", "4.5 m", "40 cm" for the screen. */
export const metres = (m) => (m < 1 ? `${Math.max(10, Math.round(m * 10) * 10)} cm` : `${round(m)} m`);
/** "16 metres", "1 metre" for the voice. */
export const spokenMetres = (m) => { const r = Math.max(1, Math.round(m)); return `${r} metre${r === 1 ? "" : "s"}`; };
/** "about 15 s", "about 2 min". */
export const eta = (m) => { const s = Math.max(1, Math.round(m / WALK_SPEED)); return s < 60 ? `about ${s} s` : `about ${Math.round(s / 60)} min`; };

const turnWord = (t) => (t.degrees > 150 ? "turn around" : t.degrees < 60 ? `bear ${t.side}` : `turn ${t.side}`);
const turnIcon = (t) => (t.degrees > 150 ? "u-turn" : `turn-${t.side}`);
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

/**
 * What the walker should do now. `facingOff` is how far (radians) the phone points from the way; a large value means
 * they are facing the wrong way, which beats everything else.
 * @returns {{icon:string, title:string, detail:string, progress:number}}
 */
export function maneuver({ length, steps, destination, side }, travelled, facingOff = 0) {
  const left = Math.max(0, length - travelled), detail = `${destination} · ${eta(left)}`, progress = length ? Math.min(1, travelled / length) : 1;
  const turns = turnsAlong(steps), next = turns.find((t) => t.at > travelled + 0.05 || (t.at === 0 && travelled < 0.3 && Math.abs(facingOff) > 0.6));
  if (Math.abs(facingOff) > 2.3) return { icon: "u-turn", title: "Turn around", detail: "The way is behind you", progress };
  if (next && next.at === 0) {
    const walk = steps.find((s) => s.type === "walk");
    return { icon: turnIcon(next), title: cap(turnWord(next)), detail: walk ? `then go straight for ${metres(walk.metres)}` : detail, progress };
  }
  if (next) {
    const d = next.at - travelled;
    if (d <= 2) return { icon: turnIcon(next), title: `${cap(turnWord(next))} now`, detail, progress };
    if (d <= 25) return { icon: turnIcon(next), title: `${cap(turnWord(next))} in ${metres(d)}`, detail, progress };
    return { icon: "forward", title: `Go straight for ${metres(d)}`, detail, progress };
  }
  if (left <= 6) return { icon: side === "ahead" ? "forward" : `turn-${side}`, title: side === "ahead" ? `${destination} ahead, ${metres(left)}` : `${destination} on your ${side}`, detail: `in ${metres(left)} · ${eta(left)}`, progress };
  return { icon: "forward", title: `Go straight for ${metres(left)}`, detail, progress };
}

/**
 * Says each thing once, at the right moment: the plan at the start, turns ahead and now, places passed, halfway, the
 * last metres and the arrival, and "wrong way" if the walker keeps facing away. Feed it every frame; it returns what to
 * say now (usually nothing).
 */
export function createAnnouncer({ length, steps, destination, side, landmarks = [] }) {
  const said = new Set(), turns = turnsAlong(steps);
  let wrongSince = null, lastWrong = -Infinity;
  const once = (key, text, out) => { if (!said.has(key)) { said.add(key); out.push(text); } };
  const where = side === "ahead" ? "ahead of you" : `on your ${side}`;
  return {
    /** @param {number} travelled metres along the route @param {number} facingOff radians @param {number} t seconds */
    update(travelled, facingOff = 0, t = 0) {
      const out = [], left = length - travelled;
      const first = turns[0]?.at === 0 ? turns[0] : null, walk = steps.find((s) => s.type === "walk");
      once("start", first ? `${cap(turnWord(first))}, then go straight for ${spokenMetres(walk?.metres ?? length)} to the ${destination}.`
        : `Go straight for ${spokenMetres(walk?.metres ?? length)} to the ${destination}.`, out);
      if (Math.abs(facingOff) > 2.3 && travelled > 0.5) {
        wrongSince ??= t;
        if (t - wrongSince > 2 && t - lastWrong > 8) { lastWrong = t; out.push("Wrong way. Turn around."); }
      } else wrongSince = null;
      for (const [k, turn] of turns.entries()) {
        if (turn.at === 0) continue;
        const d = turn.at - travelled;
        if (d <= 8 && d > 3) once(`soon${k}`, `In ${spokenMetres(d)}, ${turnWord(turn)}.`, out);
        if (d <= 2 && d > -1) once(`now${k}`, `${cap(turnWord(turn))} now.`, out);
      }
      for (const l of landmarks) if (l.at - travelled <= 3 && l.at - travelled > -0.5 && left > 4) once(`l-${l.id}`, `${l.name} ${l.side === "ahead" ? "ahead" : `on your ${l.side}`}.`, out);
      const turnClose = turns.some((u) => u.at > 0 && Math.abs(u.at - travelled) < 4); // one thing at a time near a turn
      if (length > 12 && travelled >= length / 2 && left > 5 && !turnClose) once("half", `Halfway. ${spokenMetres(left)} to go.`, out);
      if (length > 8 && left <= 5 && left > 1.5) once("near", `In ${spokenMetres(left)}, the ${destination} is ${where}.`, out);
      return out;
    },
    /** The last thing said: the arrival. */
    arrived() { return said.has("arrived") ? [] : (said.add("arrived"), [`You have arrived. The ${destination} is ${where}.`]); },
  };
}
