// Instant POI search: normalisation, light stemming, synonyms, prefix matching and typo tolerance, ranked by field weight.
// No dependencies; a few hundred POIs search in well under a millisecond.

/** Groups of words that mean the same place or thing to a visitor. Entries of several words match as a phrase. */
export const DEFAULT_SYNONYMS = [
  ["restroom", "toilet", "bathroom", "washroom", "wc", "loo", "lavatory"],
  ["sofa", "couch", "settee"],
  ["tv", "television", "telly"],
  ["desk", "workstation", "study table", "writing table"],
  ["bed", "cot"],
  ["door", "entrance", "entry", "gate"],
  ["exit", "way out"],
  ["wardrobe", "closet", "almirah", "cupboard"],
  ["fridge", "refrigerator"],
  ["kitchen", "pantry", "cookroom"],
  ["stairs", "staircase", "steps"],
  ["lift", "elevator"],
  ["reception", "front desk", "help desk"],
  ["meeting room", "conference room", "boardroom"],
  ["window", "glass pane"],
  ["balcony", "terrace", "veranda"],
  ["chair", "seat", "stool"],
  ["table", "dining table"],
  ["plant", "pot", "greenery"],
  ["light", "lamp"],
];

// words of a spoken request that name nothing ("where is the bed", "take me to the kitchen")
const FILLER = new Set(["where", "is", "the", "take", "me", "to", "in", "find", "show", "go", "please", "of", "at", "my", "how", "do", "i", "get"]);

const GROUP = "~"; // marks the token that stands for a synonym group; normalised text can never contain it
const FIELD_WEIGHT = { name: 5, alias: 4, category: 2, tag: 2, zone: 1.5, description: 1 };

/** Lower case, accents removed, everything else that is not a letter or digit turned into single spaces. */
export function normalise(text) {
  return String(text).toLowerCase().normalize("NFKD").replace(/\p{M}/gu, "").replace(/[^a-z0-9]+/g, " ").trim();
}

/** Very small plural stemmer: "sofas" -> "sofa", "shelves" -> "shelf", "boxes" -> "box", "ies" -> "y". Leaves short words alone. */
export function stem(word) {
  if (word.length <= 3) return word;
  if (word.endsWith("ies")) return word.slice(0, -3) + "y";
  if (word.endsWith("ves")) return word.slice(0, -3) + "f";
  if (/(ss|us|is)$/.test(word)) return word;
  if (/(xes|ches|shes|sses|zes)$/.test(word)) return word.slice(0, -2);
  if (word.endsWith("s")) return word.slice(0, -1);
  return word;
}

/** Normalised, stemmed words of a text. */
export function tokenize(text) {
  const n = normalise(text);
  return n ? n.split(" ").map(stem) : [];
}

/** Optimal-string-alignment distance (insert, delete, substitute, swap) with an early exit above `max`. */
export function editDistance(a, b, max = 2) {
  if (Math.abs(a.length - b.length) > max) return max + 1;
  let prev2 = null;
  let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    let rowMin = i;
    for (let j = 1; j <= b.length; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      let v = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost);
      if (prev2 && i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) v = Math.min(v, prev2[j - 2] + 1);
      cur[j] = v;
      rowMin = Math.min(rowMin, v);
    }
    if (rowMin > max) return max + 1;
    prev2 = prev;
    prev = cur;
  }
  return prev[b.length];
}

/** Index of `phrase` inside `tokens` as a run of whole words, or -1. */
const findPhrase = (tokens, phrase) => tokens.findIndex((_, i) => phrase.every((w, k) => tokens[i + k] === w));

/** An in-memory search index over places and rooms. */
export class SearchIndex {
  /**
   * @param {{id:string,name:string,aliases?:string[],category?:string,tags?:string[],description?:string,zoneName?:string}[]} docs
   * @param {string[][]} [synonyms]
   */
  constructor(docs, synonyms = DEFAULT_SYNONYMS) {
    this.words = new Map(); // single stemmed word -> synonym group
    this.phrases = [];      // several words that stand for a group only together ("meeting room"), never word by word
    synonyms.forEach((group, g) => group.forEach((entry) => {
      const t = tokenize(entry);
      if (t.length > 1) this.phrases.push({ tokens: t, mark: GROUP + g });
      else if (t.length && !this.words.has(t[0])) this.words.set(t[0], g);
    }));
    this.docs = docs.map((d) => this._compile(d));
    this.rooms = [...new Set(docs.map((d) => d.zoneName).filter(Boolean))].map((name) => ({ name, tokens: tokenize(name) }));
  }

  /** A room named inside a longer query ("desk room b"): that room and the words that are left. */
  _roomMention(tokens) {
    for (const room of this.rooms) {
      const at = findPhrase(tokens, room.tokens);
      if (at >= 0 && tokens.length > room.tokens.length) return { name: room.name, rest: [...tokens.slice(0, at), ...tokens.slice(at + room.tokens.length)] };
    }
    return null;
  }

  _compile(d) {
    const fields = [];
    const add = (kind, text) => {
      const tokens = tokenize(text);
      if (!tokens.length) return;
      const marks = this.phrases.filter((p) => findPhrase(tokens, p.tokens) >= 0).map((p) => p.mark);
      const joined = (kind === "name" || kind === "alias") && tokens.length > 1 ? [tokens.join("")] : []; // "tubelight"
      fields.push({ kind, tokens: tokens.concat(joined, marks) });
    };
    add("name", d.name);
    (d.aliases ?? []).forEach((a) => add("alias", a));
    add("category", d.category ?? "");
    (d.tags ?? []).forEach((t) => add("tag", t));
    add("zone", d.zoneName ?? "");
    add("description", d.description ?? "");
    const keys = [d.name, ...(d.aliases ?? [])].map((text) => tokenize(text).join(" ")); // what the place is called
    return { doc: d, fields, keys, nameText: normalise(d.name) };
  }

  _group(token) { return token.startsWith(GROUP) ? Number(token.slice(1)) : this.words.get(token); }

  /** How well one query token matches one document token: 0 (no match) to 1 (exact). */
  _tokenMatch(q, t) {
    if (q === t) return 1;
    const group = this._group(q);
    if (group !== undefined && group === this._group(t)) return 0.85;
    if (q.startsWith(GROUP) || t.startsWith(GROUP)) return 0;
    if (q.length >= 2 && t.startsWith(q)) return 0.8 * (0.6 + 0.4 * (q.length / t.length));
    // typos: three letters may miss one letter if the first letter is right ("dsk" -> "desk"); longer words get more room
    if (q.length >= 3 && (q.length >= 4 || q[0] === t[0])) {
      const limit = q.length >= 7 ? 2 : 1;
      const d = editDistance(q, t, limit);
      if (d <= limit) return 0.6 - 0.12 * (d - 1);
    }
    // a slip while still typing a longer word ("wadr" on the way to "wardrobe")
    if (q.length >= 4 && t.length > q.length && q[0] === t[0] && editDistance(q, t.slice(0, q.length), 1) <= 1) return 0.45;
    return 0;
  }

  /** The query as typed and, when it contains a synonym phrase, a reading with that phrase as one idea. */
  _readings(tokens) {
    const out = [tokens];
    for (const p of this.phrases) {
      const at = findPhrase(tokens, p.tokens);
      if (at >= 0) out.push([...tokens.slice(0, at), p.mark, ...tokens.slice(at + p.tokens.length)]);
    }
    return out;
  }

  _score(doc, queryTokens) {
    let sum = 0, hit = 0, matched = null, strongest = 0;
    for (const q of queryTokens) {
      let best = 0, bestKind = null;
      for (const f of doc.fields) {
        for (const t of f.tokens) {
          const quality = this._tokenMatch(q, t);
          const m = quality * quality * FIELD_WEIGHT[f.kind]; // squared: a sure match in a minor field beats a typo match in the name
          if (m > best) { best = m; bestKind = f.kind; }
        }
      }
      if (best > 0) hit++;
      sum += best;
      if (best > strongest) { strongest = best; matched = bestKind; }
    }
    if (!hit) return null;
    const coverage = hit / queryTokens.length;
    return { score: (sum / (FIELD_WEIGHT.name * queryTokens.length)) * (0.4 + 0.6 * coverage), matched };
  }

  /**
   * Rank documents for a query. An empty query returns everything, nearest first.
   * @param {string} query
   * @param {object} [opts]
   * @param {number} [opts.limit=8]
   * @param {(id:string) => number|null} [opts.distanceOf] distance of a place from the visitor, null if unreachable
   * @param {{x:number,z:number}|null} [opts.from] with `positions`: straight-line distance when `distanceOf` is not given
   * @param {Map<string,{x:number,z:number}>|null} [opts.positions]
   * @returns {{id:string, score:number, matched:string, distance:number|null}[]}
   */
  search(query, { limit = 8, distanceOf = null, from = null, positions = null } = {}) {
    const straight = (id) => (from && positions?.get(id) ? Math.hypot(positions.get(id).x - from.x, positions.get(id).z - from.z) : null);
    const measure = distanceOf ?? straight;
    const known = new Map();
    const dist = (id) => { if (!known.has(id)) known.set(id, measure(id) ?? Infinity); return known.get(id); };
    const nearer = (a, b) => { const da = dist(a.id), db = dist(b.id); return da === db ? 0 : da < db ? -1 : 1; };
    const finish = (rows) => rows.slice(0, limit).map(({ id, score, matched }) => ({ id, score, matched, distance: Number.isFinite(dist(id)) ? dist(id) : null }));

    const typed = tokenize(query);
    const useful = typed.filter((t) => !FILLER.has(t));
    const wanted = useful.length ? useful : typed;
    // "bed in room a" means a bed, preferably in Room A; "Room A door" is simply the name of a place
    const room = this.docs.some((d) => d.keys.includes(wanted.join(" "))) ? null : this._roomMention(wanted);
    const qTokens = room ? room.rest : wanted;
    if (!qTokens.length) {
      const all = this.docs.map((d) => ({ id: d.doc.id, name: d.doc.name, score: 0, matched: "all" }));
      return finish(all.sort((a, b) => nearer(a, b) || a.name.localeCompare(b.name)));
    }
    const readings = this._readings(qTokens);
    const qText = qTokens.length === typed.length ? normalise(query) : qTokens.join(" ");
    const out = [];
    for (const d of this.docs) {
      let best = null;
      for (const reading of readings) {
        const r = this._score(d, reading);
        if (r && (!best || r.score > best.score)) best = r;
      }
      if (!best) continue;
      let { score } = best;
      if (d.nameText === qText) score += 0.4;
      else if (d.nameText.startsWith(qText)) score += 0.2;
      if (score < 0.18) continue;
      if (room && d.doc.zoneName === room.name) score += 0.5;
      out.push({ id: d.doc.id, score, matched: best.matched });
    }
    return finish(out.sort((a, b) => b.score - a.score || nearer(a, b)));
  }
}

/** Wrap the typed part of each matching word in [[ ]] so the UI can emphasise it (kept plain for testing). */
export function markMatches(text, query) {
  const q = tokenize(query).filter((t) => t.length >= 2);
  if (!q.length) return text;
  return text.replace(/[\p{L}\p{N}]+/gu, (word) => {
    const w = stem(normalise(word));
    if (!w) return word;
    let n = 0;
    for (const t of q) {
      if (t.startsWith(w)) n = word.length;
      else if (w.startsWith(t)) n = Math.max(n, t.length);
    }
    return n ? `[[${word.slice(0, n)}]]${word.slice(n)}` : word;
  });
}
