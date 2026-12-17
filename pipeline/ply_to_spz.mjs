// Converts a cleaned .ply to the compact .spz format with Spark's own encoder (runs in a headless browser).
// Usage: node pipeline/ply_to_spz.mjs viewer/assets/scene.ply viewer/assets/scene.spz
// Needs Playwright with a browser:  npm i playwright && npx playwright install chromium
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";

function loadPlaywright() {
  for (const base of ["package.json", "video/package.json"]) {
    try { return createRequire(path.resolve(base))("playwright"); } catch { /* try next */ }
  }
  throw new Error("playwright not found: run  npm i playwright  first");
}
const { chromium } = loadPlaywright();
const [src, dst] = process.argv.slice(2);
const root = path.resolve("viewer");

const SOURCE = "/__source.ply";     // the input may live anywhere on disk, so it has its own address
const PAGE = '<html><head><script type="importmap">{"imports":{"three":"/vendor/three.module.js","three/addons/postprocessing/Pass.js":"/vendor/Pass.js"}}</script></head><body>spz</body></html>';
const server = http.createServer((req, res) => {
  const url = decodeURIComponent(req.url.split("?")[0]);
  const f = url === SOURCE ? path.resolve(src) : path.join(root, url);
  if (url === "/" || !fs.existsSync(f)) { res.writeHead(url === "/" ? 200 : 404, { "Content-Type": "text/html" }); res.end(PAGE); return; }
  const type = f.endsWith(".js") ? "text/javascript" : "application/octet-stream";
  res.writeHead(200, { "Content-Type": type });
  fs.createReadStream(f).pipe(res);
}).listen(0);
const origin = `http://localhost:${server.address().port}/`;

const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  await page.goto(origin);
  const inputBytes = fs.statSync(src).size;
  const b64 = await page.evaluate(async ({ plyUrl }) => {
    const { transcodeSpz } = await import("/vendor/spark.module.js");
    const response = await fetch(plyUrl);
    if (!response.ok) throw new Error(`could not read the input (${response.status})`);
    const buf = new Uint8Array(await response.arrayBuffer());
    const out = await transcodeSpz({ inputs: [{ fileBytes: buf, pathOrUrl: "source.ply" }], maxSh: 0 });
    const u8 = out.fileBytes;
    let s = "";
    const CH = 0x8000;
    for (let i = 0; i < u8.length; i += CH) s += String.fromCharCode.apply(null, u8.subarray(i, i + CH));
    return btoa(s);
  }, { plyUrl: SOURCE });
  fs.writeFileSync(dst, Buffer.from(b64, "base64"));
  console.log(`${src} ${(inputBytes / 1e6).toFixed(1)} MB -> ${dst} ${(fs.statSync(dst).size / 1e6).toFixed(1)} MB`);
} finally {
  await browser.close();
  server.close();
}
