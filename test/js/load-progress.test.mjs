// Download progress across the model files, and the loading screen's wording of it.
import test from "node:test";
import assert from "node:assert/strict";
import { createLoadProgress, probeSizes } from "../../viewer/src/app/load-progress.js";
import { aboutTime, splatWords } from "../../viewer/src/ui/splash.js";

const MB = 1048576;

test("totals, parts and speed add up across the first file and the parts", () => {
  let t = 0;
  const p = createLoadProgress(["scene.spz", "p1.spz", "p2.spz"], () => t);
  assert.deepEqual(p.state, { partsLoaded: 0, partsTotal: 3, bytesLoaded: 0, bytesTotal: 0 });
  p.size(0, 24 * MB); p.size(1, 30 * MB); p.size(2, 31 * MB);
  assert.equal(p.totalKnown, true);
  assert.equal(p.state.bytesTotal, 85 * MB);
  p.progress(0, 4 * MB, 24 * MB); t = 2000;
  p.progress(0, 12 * MB, 24 * MB);
  assert.equal(p.speed(), 6 * MB); // 12 MB since the sizes came in at t = 0, in 2 s
  assert.equal(p.secondsFor(24 * MB - 12 * MB), 2);
  p.done(0);
  assert.equal(p.state.partsLoaded, 1);
  assert.equal(p.state.bytesLoaded, 24 * MB); // a finished file counts whole
  p.progress(1, 30 * MB, 30 * MB); p.done(1); p.done(2);
  assert.equal(p.allDone, true);
  assert.equal(p.state.partsLoaded, 3);
  p.progress(2, 1, 1); // late reports from a finished file change nothing
  assert.equal(p.state.bytesLoaded, 85 * MB);
});

test("sizes come from HEAD requests; a failed request leaves the total to the download", async () => {
  const p = createLoadProgress(["a", "b"], () => 0);
  await probeSizes(p, async (url) => {
    if (url === "b") throw new Error("offline");
    return { ok: true, headers: { get: () => String(10 * MB) } };
  });
  assert.equal(p.files[0].total, 10 * MB);
  assert.equal(p.totalKnown, false);
});

test("the loading screen's words", () => {
  assert.equal(splatWords(5076545), "5.08 million splats");
  assert.equal(splatWords(812345), "812,345 splats");
  assert.equal(aboutTime(0.5), "a moment");
  assert.equal(aboutTime(6.2), "about 7 s");
  assert.equal(aboutTime(23), "about 25 s");
  assert.equal(aboutTime(70), "about a minute");
  assert.equal(aboutTime(200), "about 3 min");
});
