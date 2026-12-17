// Download progress across every model file: the first file (the whole venue at a glance, enough to walk in) and the
// detail parts streamed after it. Totals come from each file's Content-Length (asked up front with HEAD, then from the
// download itself); the speed is measured over the last few seconds, so the time left follows the visitor's connection.

const WINDOW_MS = 4000; // speed = bytes received over about the last four seconds

/** @param {string[]} urls the first file, then the parts @param {() => number} [now] clock in ms (tests pass their own) */
export function createLoadProgress(urls, now = () => performance.now()) {
  const files = urls.map((url) => ({ url, loaded: 0, total: 0, done: false }));
  /** What the tests read as `window.__nammaspace.loading`; updated in place. */
  const state = { partsLoaded: 0, partsTotal: files.length, bytesLoaded: 0, bytesTotal: 0 };
  const listeners = [];
  const samples = []; // [time, bytes loaded]

  function update() {
    let loaded = 0, total = 0, parts = 0;
    for (const f of files) {
      loaded += f.done ? Math.max(f.loaded, f.total) : f.loaded;
      total += f.total || f.loaded;
      parts += f.done ? 1 : 0;
    }
    state.bytesLoaded = loaded;
    state.bytesTotal = Math.max(total, loaded);
    state.partsLoaded = parts;
    const t = now();
    samples.push([t, loaded]);
    while (samples.length > 2 && t - samples[1][0] > WINDOW_MS) samples.shift();
    for (const cb of listeners) cb(api);
  }

  const api = {
    state, files,
    /** Every file's size is known, so `bytesTotal` is the real total. */
    get totalKnown() { return files.every((f) => f.total > 0 || f.done); },
    get allDone() { return files.every((f) => f.done); },
    /** Bytes per second over the last few seconds; 0 until there is enough to say. */
    speed() {
      if (samples.length < 2) return 0;
      const [t0, b0] = samples[0], [t1, b1] = samples[samples.length - 1];
      return t1 - t0 < 400 ? 0 : ((b1 - b0) * 1000) / (t1 - t0);
    },
    /** Seconds until `bytes` more have arrived at the measured speed, or null when the speed is not known yet. */
    secondsFor(bytes) {
      const s = api.speed();
      return s > 0 ? Math.max(0, bytes) / s : null;
    },
    size(i, total) { if (total > 0 && !files[i].total) { files[i].total = total; update(); } },
    progress(i, loaded, total) {
      const f = files[i];
      if (!f || f.done) return;
      f.loaded = loaded;
      if (total > 0) f.total = total;
      update();
    },
    done(i) { const f = files[i]; if (f && !f.done) { f.done = true; update(); } },
    onChange(cb) { listeners.push(cb); },
  };
  return api;
}

/** Ask every file's size with HEAD requests, so the splash can say "about 85 MB" before the parts start. */
export function probeSizes(progress, fetchImpl = globalThis.fetch) {
  return Promise.all(progress.files.map(async (f, i) => {
    try {
      const r = await fetchImpl(f.url, { method: "HEAD" });
      const n = Number(r.headers.get("content-length"));
      if (r.ok && n > 0) progress.size(i, n);
    } catch { /* the download itself will tell */ }
  }));
}
