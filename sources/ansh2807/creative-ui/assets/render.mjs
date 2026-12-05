import { chromium } from "playwright";
import { pathToFileURL } from "node:url";
const SITE = process.env.CU_SITE || "http://localhost:4620";
import { resolve } from "node:path";

const b = await chromium.launch();

// banner, light + dark, at 2x for retina READMEs
for (const theme of ["light", "dark"]) {
  const ctx = await b.newContext({ viewport: { width: 1280, height: 420 }, deviceScaleFactor: 2 });
  const p = await ctx.newPage();
  await p.goto(pathToFileURL(resolve("assets/banner.html")).href);
  if (theme === "dark") await p.evaluate(() => document.documentElement.setAttribute("data-theme", "dark"));
  await p.evaluate(() => document.fonts.ready);
  await p.waitForTimeout(250);
  await p.screenshot({ path: `assets/banner-${theme}.png` });
  await ctx.close();
  console.log(`  banner-${theme}.png`);
}

// product shots — from the landing page the skill built for itself
const ctx = await b.newContext({ viewport: { width: 1440, height: 860 }, deviceScaleFactor: 1.5 });
const p = await ctx.newPage();
await p.goto(SITE, { waitUntil: "load" });
await p.waitForTimeout(6000);   // let the shader settle and the scramble resolve
await p.screenshot({ path: "assets/preview-hero.png" });
console.log("  preview-hero.png");

// offsets found fresh each time via getElementById — the page has grown a
// lot across this session and a hardcoded y value goes stale fast
const offsets = await p.evaluate(() => Object.fromEntries(
  ["wall", "compare", "caps"].map(id => {
    const el = document.getElementById(id);
    return [id, el ? Math.round(el.getBoundingClientRect().top + window.scrollY) : 0];
  })
));

for (const [name, y, wait] of [
  ["preview-wall",    offsets.wall + 150,    2800],
  ["preview-compare", offsets.compare + 130, 1600],
  ["preview-caps",    offsets.caps + 130,    1400],
]) {
  await p.evaluate(v => window.scrollTo(0, v), y);
  await p.waitForTimeout(wait);
  await p.screenshot({ path: `assets/${name}.png` });
  console.log(`  ${name}.png`);
}

// mobile, to show it is designed rather than squeezed
const m = await b.newContext({ viewport: { width: 390, height: 780 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
const mp = await m.newPage();
await mp.goto(SITE, { waitUntil: "load" });
await mp.waitForTimeout(7000);
await mp.screenshot({ path: "assets/preview-mobile.png" });
console.log("  preview-mobile.png");

await b.close();
