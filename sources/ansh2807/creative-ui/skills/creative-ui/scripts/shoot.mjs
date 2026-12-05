#!/usr/bin/env node
/**
 * shoot.mjs — drive a real scroll through a page and capture what happens.
 *
 *   node scripts/shoot.mjs http://localhost:3000 --shots 8 --out ./shots
 *   node scripts/shoot.mjs http://localhost:3000 --width 390 --shots 6
 *   node scripts/shoot.mjs http://localhost:3000 --reduced
 *
 * Writes <out>/NN.png plus <out>/report.json (console messages, failed
 * requests, per-frame scroll position, and a repeated-frame heuristic).
 *
 * One-time setup:  npx playwright install chromium
 */

import { mkdirSync, writeFileSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { createHash } from "node:crypto";

const argv = process.argv.slice(2);
const flag = (name, fallback) => {
  const i = argv.indexOf(`--${name}`);
  return i === -1 ? fallback : argv[i + 1];
};
const bool = (name) => argv.includes(`--${name}`);

const url = argv.find((a) => !a.startsWith("--") && /^https?:\/\//.test(a));
if (!url) {
  console.error("usage: node scripts/shoot.mjs <url> [--shots 8] [--out ./shots] [--width 1440] [--height 900] [--reduced] [--settle 450]");
  process.exit(1);
}

const shots = Number(flag("shots", 8));
const out = flag("out", "./shots");
const width = Number(flag("width", 1440));
const height = Number(flag("height", 900));
const settle = Number(flag("settle", 450));
const reduced = bool("reduced");

let chromium;
try {
  ({ chromium } = await import("playwright"));
} catch {
  try {
    ({ chromium } = await import("playwright-core"));
  } catch {
    console.error(
      "Playwright is not installed.\n\n" +
      "  npm i -D playwright && npx playwright install chromium\n"
    );
    process.exit(1);
  }
}

mkdirSync(out, { recursive: true });

const browser = await chromium.launch();
const context = await browser.newContext({
  viewport: { width, height },
  deviceScaleFactor: 1,
  reducedMotion: reduced ? "reduce" : "no-preference",
  isMobile: width < 768,
  hasTouch: width < 768,
});
const page = await context.newPage();

const consoleMessages = [];
const failedRequests = [];
page.on("console", (m) => {
  if (["error", "warning"].includes(m.type()))
    consoleMessages.push({ type: m.type(), text: m.text().slice(0, 400) });
});
page.on("pageerror", (e) => consoleMessages.push({ type: "pageerror", text: String(e).slice(0, 400) }));
page.on("requestfailed", (r) =>
  failedRequests.push({ url: r.url().slice(0, 200), reason: r.failure()?.errorText }));
page.on("response", (r) => {
  if (r.status() >= 400) failedRequests.push({ url: r.url().slice(0, 200), status: r.status() });
});

const started = Date.now();
await page.goto(url, { waitUntil: "load", timeout: 45_000 });
const loadMs = Date.now() - started;

try { await page.waitForLoadState("networkidle", { timeout: 8000 }); } catch {}
await page.waitForTimeout(600);

const docHeight = await page.evaluate(
  () => document.documentElement.scrollHeight - window.innerHeight
);

const frames = [];
const hashes = new Map();

for (let i = 0; i < shots; i++) {
  const target = shots === 1 ? 0 : Math.round((docHeight * i) / (shots - 1));

  await page.evaluate((y) => window.scrollTo({ top: y, behavior: "auto" }), target);
  // smooth-scroll libraries interpolate toward the target — give them time to land
  await page.waitForTimeout(settle);
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));

  const name = `${String(i).padStart(2, "0")}.png`;
  const file = join(out, name);
  await page.screenshot({ path: file });

  const actual = await page.evaluate(() => Math.round(window.scrollY));
  const hash = createHash("md5").update(readFileSync(file)).digest("hex").slice(0, 12);
  const dup = hashes.get(hash);
  hashes.set(hash, name);

  frames.push({
    frame: name,
    requestedScroll: target,
    actualScroll: actual,
    progress: docHeight ? +(actual / docHeight).toFixed(3) : 0,
    identicalTo: dup ?? null,
  });
  process.stdout.write(`  ${name}  y=${actual}${dup ? `  (identical to ${dup})` : ""}\n`);
}

// a page that never reaches the bottom usually means a pin measured wrong
const reachedBottom = frames[frames.length - 1].actualScroll >= docHeight - 8;
const repeats = frames.filter((f) => f.identicalTo).length;

const report = {
  url, width, height, shots, reducedMotion: reduced,
  loadMs, documentScrollHeight: docHeight, reachedBottom,
  identicalFrames: repeats,
  frames,
  consoleErrors: consoleMessages.filter((m) => m.type !== "warning"),
  consoleWarnings: consoleMessages.filter((m) => m.type === "warning"),
  failedRequests,
};
writeFileSync(join(out, "report.json"), JSON.stringify(report, null, 2));

await browser.close();

console.log(`\n  load: ${loadMs}ms   scrollable: ${docHeight}px   reached bottom: ${reachedBottom}`);
if (repeats) console.log(`  ${repeats} identical frame(s) — dead scroll, or a section whose device does nothing`);
if (report.consoleErrors.length) {
  console.log(`\n  ${report.consoleErrors.length} console error(s):`);
  report.consoleErrors.slice(0, 8).forEach((m) => console.log(`    ${m.type}: ${m.text}`));
}
if (failedRequests.length) {
  console.log(`\n  ${failedRequests.length} failed request(s):`);
  failedRequests.slice(0, 8).forEach((r) => console.log(`    ${r.status ?? r.reason}  ${r.url}`));
}
console.log(`\n  written to ${out}/  (report.json)\n`);

const clean = !report.consoleErrors.length && failedRequests.length === 0;
process.exit(clean ? 0 : 1);
