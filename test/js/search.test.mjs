import test from "node:test";
import assert from "node:assert/strict";
import { SearchIndex, tokenize, stem, editDistance, markMatches } from "../../viewer/src/search/search.js";

const docs = [
  { id: "bed", name: "Master Bed", aliases: ["double bed", "cot"], category: "furniture", zoneName: "Bedroom" },
  { id: "wardrobe", name: "Wardrobe", aliases: ["almirah"], category: "storage", zoneName: "Bedroom" },
  { id: "sofa3", name: "3-seater sofa", category: "seating", zoneName: "Living room" },
  { id: "sofa2", name: "2-seater sofa", category: "seating", zoneName: "Living room" },
  { id: "tv", name: "Television", aliases: ["TV unit"], category: "electronics", zoneName: "Living room" },
  { id: "bath", name: "Bathroom", category: "amenity", zoneName: "Hall" },
  { id: "door", name: "Main door", aliases: ["entrance"], category: "entry", zoneName: "Hall" },
  { id: "meeting", name: "Meeting Room 4", category: "room", description: "booked through reception" },
];
const idx = new SearchIndex(docs);
const top = (q, n = 1) => idx.search(q, { limit: n }).map((r) => r.id);

test("tokenize stems plurals and splits digits", () => {
  assert.deepEqual(tokenize("3-seater Sofas"), ["3", "seater", "sofa"]);
  assert.equal(stem("shelves"), "shelf");
  assert.equal(stem("boxes"), "box");
  assert.equal(stem("glass"), "glass");
  assert.equal(stem("tv"), "tv");
});

test("editDistance counts swaps as one edit and stops early", () => {
  assert.equal(editDistance("bedroom", "bedroom"), 0);
  assert.equal(editDistance("bedrom", "bedroom"), 1);
  assert.equal(editDistance("sofa", "sofa"), 0);
  assert.equal(editDistance("wardrboe", "wardrobe"), 1);
  assert.ok(editDistance("abcdef", "uvwxyz", 2) > 2);
});

test("exact, prefix and alias queries find the right place first", () => {
  assert.deepEqual(top("wardrobe"), ["wardrobe"]);
  assert.deepEqual(top("ward"), ["wardrobe"]);
  assert.deepEqual(top("almirah"), ["wardrobe"]);
  assert.deepEqual(top("cot"), ["bed"]);
});

test("synonyms map everyday words to the place", () => {
  assert.deepEqual(top("toilet"), ["bath"]);
  assert.deepEqual(top("restroom"), ["bath"]);
  assert.deepEqual(top("couch", 2).sort(), ["sofa2", "sofa3"]);
  assert.deepEqual(top("tv"), ["tv"]);
  assert.deepEqual(top("entry"), ["door"]);
});

test("typos still find the place", () => {
  assert.deepEqual(top("wardrboe"), ["wardrobe"]);
  assert.deepEqual(top("bathrom"), ["bath"]);
  assert.deepEqual(top("televison"), ["tv"]);
});

test("a short query can miss one letter when the first letter is right", () => {
  assert.deepEqual(top("dor"), ["door"]);
  assert.deepEqual(top("be"), ["bed"]); // a prefix, not a typo
  assert.deepEqual(top("xar"), []);
});

test("multi-word queries and numbers rank the exact item above its siblings", () => {
  assert.deepEqual(top("3 seater sofa"), ["sofa3"]);
  assert.deepEqual(top("2-seater"), ["sofa2"]);
  assert.deepEqual(top("meeting room 4"), ["meeting"]);
  assert.deepEqual(top("sofas", 2).sort(), ["sofa2", "sofa3"]);
});

test("zone and category words surface the contents", () => {
  assert.deepEqual(top("seating", 2).sort(), ["sofa2", "sofa3"]);
  assert.ok(top("bedroom", 3).includes("wardrobe"));
  assert.deepEqual(top("reception")[0], "meeting"); // matches the description, ranked low but found
});

test("nonsense returns nothing", () => {
  assert.deepEqual(top("zzzzqqq"), []);
  assert.deepEqual(top("   "), idx.search("", { limit: 1 }).map((r) => r.id));
});

test("an empty query lists everything nearest first, and ties break by distance", () => {
  const positions = new Map([["bed", { x: 0, z: 0 }], ["sofa2", { x: 5, z: 0 }], ["sofa3", { x: 1, z: 0 }]]);
  const all = idx.search("", { limit: 20, from: { x: 0, z: 0 }, positions });
  assert.equal(all.length, docs.length);
  assert.deepEqual(all.slice(0, 3).map((r) => r.id), ["bed", "sofa3", "sofa2"]);
  const tie = idx.search("sofa", { limit: 2, from: { x: 4.5, z: 0 }, positions }).map((r) => r.id);
  assert.deepEqual(tie, ["sofa2", "sofa3"]);
});

test("markMatches wraps the matching words", () => {
  assert.equal(markMatches("Master Bed", "bed"), "Master [[Bed]]");
  assert.equal(markMatches("3-seater sofa", "sofa"), "3-seater [[sofa]]");
  assert.equal(markMatches("Wardrobe", ""), "Wardrobe");
});

// ---- regressions found in review ----

test("the words of a multi-word synonym do not stand for it on their own", () => {
  const rooms = new SearchIndex([
    { id: "living", name: "Living room", category: "room" },
    { id: "meet", name: "Meeting Room", category: "room" },
    { id: "front", name: "Front door", category: "door" },
    { id: "desk", name: "Reception", category: "amenity" },
    { id: "glass", name: "Glass table", category: "furniture" },
    { id: "win", name: "Window", category: "window" },
  ]);
  const ids = (q) => rooms.search(q).map((r) => r.id);
  assert.deepEqual(ids("boardroom"), ["meet"]);
  assert.deepEqual(ids("conference room")[0], "meet");
  assert.ok(!ids("conference").includes("living"));
  assert.deepEqual(ids("front desk")[0], "desk");
  assert.ok(!ids("reception").includes("front"));
  assert.ok(!ids("window").includes("glass"));
  assert.deepEqual(ids("glass pane")[0], "win");
});

test("a slip in the middle of a word that is still being typed finds the place", () => {
  assert.deepEqual(top("wadr"), ["wardrobe"]);
  assert.deepEqual(top("telv"), ["tv"]);
});

test("a walking-distance function orders ties and labels unreachable places", () => {
  const walk = { sofa2: 9, sofa3: 2 };
  const rows = idx.search("sofa", { limit: 2, distanceOf: (id) => walk[id] ?? null });
  assert.deepEqual(rows.map((r) => [r.id, r.distance]), [["sofa3", 2], ["sofa2", 9]]);
  const all = idx.search("", { limit: 3, distanceOf: (id) => (id === "tv" ? 1 : id === "bed" ? 2 : null) });
  assert.deepEqual(all.map((r) => r.id), ["tv", "bed", "sofa2"]); // reachable first, then the rest by name
  assert.equal(all[2].distance, null);
});

test("highlighting marks only what was typed", () => {
  assert.equal(markMatches("Bedside table", "bed"), "[[Bed]]side table");
  assert.equal(markMatches("Wardrobe", "ward"), "[[Ward]]robe");
});

test("spoken requests, joined words and a room named in the query work", () => {
  assert.deepEqual(top("where is the wardrobe"), ["wardrobe"]);
  assert.deepEqual(top("take me to the sofa", 2).sort(), ["sofa2", "sofa3"]);
  assert.deepEqual(top("mainDoor"), ["door"]); // "main door" typed as one word
  const twins = new SearchIndex([
    { id: "desk-a", name: "Study desk", zoneName: "Room A" },
    { id: "desk-b", name: "Study desk", zoneName: "Room B" },
    { id: "door-a", name: "Room A door", zoneName: "Hall" },
    { id: "hall-door", name: "Hall door", zoneName: "Hall" },
  ]);
  const first = (q) => twins.search(q)[0].id;
  assert.equal(first("desk in room b"), "desk-b");
  assert.equal(first("room a desk"), "desk-a");
  assert.equal(first("room a door"), "door-a", "the name of a place is not read as 'a door in Room A'");
});

test("search over 500 documents stays fast", () => {
  const many = Array.from({ length: 500 }, (_, i) => ({ id: `d${i}`, name: `Shelf unit ${i}`, category: "storage" }));
  const big = new SearchIndex([...many, ...docs]);
  const t0 = performance.now();
  for (let i = 0; i < 20; i++) big.search("wardrbe");
  assert.ok((performance.now() - t0) / 20 < 15, "one query should take well under 15 ms");
});
