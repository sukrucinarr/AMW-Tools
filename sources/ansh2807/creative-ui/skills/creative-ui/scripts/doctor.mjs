#!/usr/bin/env node
/**
 * doctor.mjs — static scan for the failure modes that make motion-led pages
 * janky, broken, or inaccessible. No dependencies, no browser.
 *
 *   node scripts/doctor.mjs ./path/to/project [--json]
 *
 * Exits 1 if any error-level finding is present.
 */

import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, extname, sep } from "node:path";

const args = process.argv.slice(2);
const asJson = args.includes("--json");
const root = args.find((a) => !a.startsWith("--")) ?? ".";

const SKIP_DIRS = new Set([
  "node_modules", ".git", ".next", "dist", "build", "out", "coverage",
  ".turbo", ".vercel", ".cache", "vendor", "shots",
]);
const EXTS = new Set([".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".html", ".htm", ".vue", ".svelte", ".astro", ".css", ".scss"]);

function walk(dir, acc = []) {
  let entries;
  try { entries = readdirSync(dir); } catch { return acc; }
  for (const name of entries) {
    if (SKIP_DIRS.has(name)) continue;
    const full = join(dir, name);
    let st;
    try { st = statSync(full); } catch { continue; }
    if (st.isDirectory()) walk(full, acc);
    else if (EXTS.has(extname(name)) && st.size < 1_500_000) acc.push(full);
  }
  return acc;
}

const files = walk(root);
if (!files.length) {
  console.error(`No source files found under ${root}`);
  process.exit(1);
}

const docs = files.map((f) => {
  let text = "";
  try { text = readFileSync(f, "utf8"); } catch {}
  return { file: f, rel: relative(root, f) || f, text, lines: text.split(/\r?\n/) };
});
const corpus = docs.map((d) => d.text).join("\n");
const isMinified = (d) => /\.min\.(js|css)$/.test(d.rel) || d.rel.includes(`${sep}dist${sep}`);
const src = docs.filter((d) => !isMinified(d));

const findings = [];
const add = (level, rule, message, doc, lineNo, fix) =>
  findings.push({ level, rule, message, file: doc?.rel ?? "-", line: lineNo ?? null, fix });

/** find the first line index (1-based) matching a regex, or null */
function lineOf(doc, re) {
  for (let i = 0; i < doc.lines.length; i++) if (re.test(doc.lines[i])) return i + 1;
  return null;
}
const has = (re) => re.test(corpus);

/* ------------------------------------------------------------------ *
 * 1. Plugins used but never registered
 * ------------------------------------------------------------------ */
const PLUGINS = ["ScrollTrigger", "SplitText", "Flip", "Observer", "ScrollSmoother",
  "DrawSVGPlugin", "MorphSVGPlugin", "MotionPathPlugin", "InertiaPlugin", "CustomEase", "Draggable"];
const registered = new Set();
for (const m of corpus.matchAll(/registerPlugin\s*\(([^)]*)\)/g)) {
  m[1].split(",").forEach((p) => registered.add(p.trim()));
}
for (const p of PLUGINS) {
  const used = new RegExp(`\\b${p}\\b`).test(corpus);
  if (used && !registered.has(p)) {
    const doc = src.find((d) => new RegExp(`\\b${p}\\b`).test(d.text));
    add("error", "plugin-not-registered",
      `${p} is used but never passed to gsap.registerPlugin(). The tween will run and silently ignore it.`,
      doc, doc && lineOf(doc, new RegExp(`\\b${p}\\b`)),
      `gsap.registerPlugin(${p});`);
  }
}

/* ------------------------------------------------------------------ *
 * 2. Smooth scroll wiring
 * ------------------------------------------------------------------ */
const usesLenis = has(/new\s+Lenis\s*\(|<ReactLenis|from ["']lenis/);
const usesLoco = has(/new\s+LocomotiveScroll|locomotive-scroll|data-scroll-container/);
const usesSmoother = has(/ScrollSmoother\.create/);
const usesST = has(/\bScrollTrigger\b/);

if (usesLenis && usesLoco)
  add("error", "double-smooth-scroll",
    "Both Lenis and Locomotive Scroll are present. Two owners of scrollTop produce judder that reads as a performance bug.",
    src.find((d) => /Lenis/.test(d.text)), null, "Keep one. Locomotive v5 already wraps Lenis.");

if (usesLenis && usesSmoother)
  add("error", "double-smooth-scroll",
    "Both Lenis and ScrollSmoother are present. Pick one smooth-scroll owner.",
    src.find((d) => /ScrollSmoother/.test(d.text)), null, "Remove one.");

if (usesLenis) {
  const rafWired = has(/lenis\.raf\s*\(|autoRaf|<ReactLenis/);
  if (!rafWired) {
    const doc = src.find((d) => /new\s+Lenis/.test(d.text));
    add("error", "lenis-no-raf",
      "Lenis is instantiated but never driven — no lenis.raf() call and no ReactLenis wrapper. Scrolling will do nothing.",
      doc, doc && lineOf(doc, /new\s+Lenis/),
      "gsap.ticker.add((t) => lenis.raf(t * 1000)); gsap.ticker.lagSmoothing(0);");
  }
  if (usesST) {
    const synced = has(/lenis\.on\(\s*["']scroll["']\s*,\s*ScrollTrigger\.update/);
    if (!synced) {
      const doc = src.find((d) => /new\s+Lenis|ReactLenis/.test(d.text));
      add("error", "lenis-st-unsynced",
        "Lenis and ScrollTrigger are both present but not sharing a clock. Every scrubbed animation will be one frame behind.",
        doc, doc && lineOf(doc, /new\s+Lenis|ReactLenis/),
        'lenis.on("scroll", ScrollTrigger.update);');
    }
  }
}

if (usesLoco && usesST && !has(/scrollerProxy/) && has(/data-scroll-container/))
  add("error", "loco-v4-no-proxy",
    "Locomotive v4 (data-scroll-container) with ScrollTrigger but no ScrollTrigger.scrollerProxy(). Triggers will listen to window, not the container.",
    src.find((d) => /data-scroll-container/.test(d.text)), null,
    "Add scrollerProxy() and pass `scroller:` to every trigger.");

/* ------------------------------------------------------------------ *
 * 3. Layout-thrashing properties in scroll-linked tweens
 * ------------------------------------------------------------------ */
const LAYOUT_PROPS = /\b(width|height|top|left|right|bottom|margin(?:Top|Left|Right|Bottom)?|padding(?:Top|Left|Right|Bottom)?|fontSize|borderWidth|boxShadow)\s*:/;
for (const d of src) {
  for (const m of d.text.matchAll(/gsap\.(?:to|from|fromTo)\s*\([\s\S]{0,600}?\)/g)) {
    const block = m[0];
    if (!/scrollTrigger|scrub/.test(block)) continue;
    const bad = block.match(LAYOUT_PROPS);
    if (bad) {
      const upto = d.text.slice(0, m.index).split(/\r?\n/).length;
      add("error", "layout-prop-in-scroll-tween",
        `Scroll-linked tween animates "${bad[1]}", which forces layout on every frame.`,
        d, upto, "Use transform (scale/translate) or clip-path instead.");
    }
  }
}

/* ------------------------------------------------------------------ *
 * 4. Eased scrub
 * ------------------------------------------------------------------ */
for (const d of src) {
  for (const m of d.text.matchAll(/gsap\.(?:to|from|fromTo)\s*\([\s\S]{0,600}?\)/g)) {
    const block = m[0];
    if (!/scrub\s*:/.test(block)) continue;
    const ease = block.match(/ease\s*:\s*["']([^"']+)["']/);
    if (ease && ease[1] !== "none") {
      const upto = d.text.slice(0, m.index).split(/\r?\n/).length;
      add("warn", "eased-scrub",
        `Scrubbed tween uses ease "${ease[1]}". Easing fights the user's hand and makes the scrub feel rubbery.`,
        d, upto, 'ease: "none"');
    }
  }
}

/* ------------------------------------------------------------------ *
 * 5. Reduced motion
 * ------------------------------------------------------------------ */
if (!has(/prefers-reduced-motion/))
  add("error", "no-reduced-motion",
    "Nothing in the project references prefers-reduced-motion. Motion must be a branch, not a default.",
    null, null,
    'CSS: @media (prefers-reduced-motion: reduce){...}  JS: matchMedia("(prefers-reduced-motion: reduce)").matches');
else if ((usesLenis || usesSmoother) && !/reduce[\s\S]{0,400}(Lenis|smooth)/i.test(corpus) && !/(Lenis|smooth)[\s\S]{0,400}reduce/i.test(corpus))
  add("warn", "smooth-scroll-under-reduced-motion",
    "Smooth scroll appears to initialise regardless of prefers-reduced-motion. It is the single most reported offender for vestibular users.",
    null, null, "Do not instantiate the smooth-scroll instance when the query matches.");

/* ------------------------------------------------------------------ *
 * 6. Refresh after height changes
 * ------------------------------------------------------------------ */
if (usesST && !has(/ScrollTrigger\.refresh\s*\(/))
  add("warn", "no-scrolltrigger-refresh",
    "No ScrollTrigger.refresh() anywhere. Images and webfonts change document height after measurement, leaving every trigger off by that amount.",
    null, null,
    'window.addEventListener("load", () => ScrollTrigger.refresh()); document.fonts.ready.then(() => ScrollTrigger.refresh());');

if (usesST && !has(/fonts\.ready/) && has(/SplitText/))
  add("warn", "split-before-fonts",
    "SplitText is used without waiting for document.fonts.ready. Splitting before the webfont loads produces wrong line breaks.",
    null, null, "await document.fonts.ready before splitting.");

/* ------------------------------------------------------------------ *
 * 7. Cleanup
 * ------------------------------------------------------------------ */
const isReact = has(/from ["']react["']|useEffect\s*\(/);
if (isReact && usesST && !has(/useGSAP|gsap\.context|ScrollTrigger\.getAll\(\)|\.revert\(\)|\.kill\(\)/))
  add("error", "no-cleanup",
    "React project creates ScrollTriggers with no useGSAP, gsap.context, or kill/revert. Triggers accumulate on every re-render and navigation.",
    null, null, 'import { useGSAP } from "@gsap/react";');

if (usesLenis && isReact && !has(/lenis\.destroy|<ReactLenis/))
  add("warn", "lenis-no-destroy",
    "Lenis instance is never destroyed in a React app.", null, null, "lenis.destroy() in the effect cleanup.");

/* ------------------------------------------------------------------ *
 * 8. Three.js
 * ------------------------------------------------------------------ */
const usesThree = has(/from ["']three["']|new\s+THREE\./);
if (usesThree) {
  if (has(/setPixelRatio\s*\(/) && !has(/setPixelRatio\s*\(\s*Math\.min/))
    add("error", "unclamped-dpr",
      "renderer.setPixelRatio() without a clamp. A 3x phone renders 9x the pixels and the scene drops to single-digit fps.",
      src.find((d) => /setPixelRatio/.test(d.text)), null,
      "renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));");
  if (!has(/setPixelRatio/) && !has(/@react-three\/fiber/))
    add("warn", "no-dpr-set", "No setPixelRatio call found; the renderer defaults to 1 and will look soft on retina.", null, null,
      "renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));");
  if (!has(/@react-three\/fiber/) && !has(/\.dispose\s*\(/))
    add("error", "no-three-dispose",
      "Three.js scene with no dispose() calls. WebGL contexts and GPU memory are not garbage collected.",
      null, null, "Traverse the scene disposing geometries, materials and textures; then renderer.dispose().");
  const hasDelta = has(/getDelta|useFrame/) || has(/performance\.now\(\)/);
  if (!hasDelta && has(/requestAnimationFrame/))
    add("warn", "no-delta-time",
      "Render loop appears not to use delta time. The scene will run at double speed on a 120Hz display.",
      null, null, "const dt = clock.getDelta();");
}

/* ------------------------------------------------------------------ *
 * 9. Layout stability + markers
 * ------------------------------------------------------------------ */
let imgsMissingDims = 0;
for (const d of src) {
  if (![".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte", ".astro"].includes(extname(d.rel))) continue;
  for (const m of d.text.matchAll(/<img\b[^>]*>/g)) {
    const tag = m[0];
    if (/\bsrc=/.test(tag) && !/\b(width|height)=/.test(tag) && !/aspect-ratio/.test(tag)) imgsMissingDims++;
  }
}
if (imgsMissingDims)
  add("warn", "img-no-dimensions",
    `${imgsMissingDims} <img> without width/height. Each one is a layout shift on load and a mis-measured ScrollTrigger.`,
    null, null, 'Add width/height attributes or aspect-ratio in CSS.');

for (const d of src) {
  const ln = lineOf(d, /markers\s*:\s*true/);
  if (ln) add("warn", "markers-left-on", "ScrollTrigger markers: true left in the source.", d, ln, "Remove before shipping.");
}

for (const d of src) {
  const ln = lineOf(d, /\b100vh\b/);
  if (ln && !/100dvh|100svh/.test(d.text))
    add("warn", "100vh-on-mobile", "100vh without a dvh/svh companion. Mobile address bars make 100vh taller than the visible area.", d, ln, "Use 100svh or 100dvh.");
}

if (has(/will-change/) && !has(/will-change\s*:\s*auto|willChange\s*=\s*["']auto/))
  add("warn", "will-change-never-cleared",
    "will-change is set but never reset to auto. Left on many elements it costs more memory than it saves.",
    null, null, "Clear it after the animation completes.");

/* ------------------------------------------------------------------ *
 * report
 * ------------------------------------------------------------------ */
const order = { error: 0, warn: 1, info: 2 };
findings.sort((a, b) => order[a.level] - order[b.level]);
const errors = findings.filter((f) => f.level === "error").length;
const warns = findings.filter((f) => f.level === "warn").length;

if (asJson) {
  console.log(JSON.stringify({ root, scanned: files.length, errors, warns, findings }, null, 2));
} else {
  const C = { error: "\x1b[31m", warn: "\x1b[33m", info: "\x1b[36m", dim: "\x1b[2m", off: "\x1b[0m", b: "\x1b[1m" };
  console.log(`\n${C.b}creative-ui doctor${C.off} ${C.dim}— ${files.length} files scanned in ${root}${C.off}\n`);
  if (!findings.length) console.log("  No findings. Motion wiring looks sound.\n");
  for (const f of findings) {
    const where = f.line ? `${f.file}:${f.line}` : f.file;
    console.log(`  ${C[f.level]}${f.level.toUpperCase().padEnd(5)}${C.off} ${C.b}${f.rule}${C.off}  ${C.dim}${where}${C.off}`);
    console.log(`        ${f.message}`);
    if (f.fix) console.log(`        ${C.dim}fix: ${f.fix}${C.off}`);
    console.log("");
  }
  console.log(`  ${errors} error(s), ${warns} warning(s)\n`);
}

process.exit(errors > 0 ? 1 : 0);
