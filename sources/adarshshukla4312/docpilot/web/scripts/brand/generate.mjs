// Generates DocPilot's brand assets from one set of geometry and palette definitions.
//
//   public/favicon.svg, public/site.webmanifest
//   public/brand/*.svg       marks, wordmarks, app icon, social card, illustration, icons, pattern
//   src/components/docpilot/brand-paths.ts    wordmark outlines used by the app
//   src/components/docpilot/brand-tokens.ts   palette and contrast figures used by the brand page
//
// Text is outlined from Inter and Geist Mono (variable fonts), so the SVGs need no installed fonts.
// Run from web/:  npm run brand
import * as fontkit from "fontkit";
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";

const WEB = path.resolve(import.meta.dirname, "../..");
const PUBLIC = path.join(WEB, "public");
const BRAND = path.join(PUBLIC, "brand");
const SRC = path.join(WEB, "src/components/docpilot");
const INTER = path.join(WEB, "node_modules/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2");
const GEIST_MONO = path.join(WEB, "node_modules/@fontsource-variable/geist-mono/files/geist-mono-latin-wght-normal.woff2");

// ---------------------------------------------------------------------------------------------
// Palette. Names describe the role each colour plays in the brand, not the colour itself.
// ---------------------------------------------------------------------------------------------
const LIGHT = {
  ink: "#15170f", // Ink: type and the mark's tile
  canvas: "#eef1ec", // Canvas: the page
  paper: "#fbfcfa", // Paper: cards and the composer
  rule: "#d5dbd1", // Rule: hairlines and filing lines
  margin: "#60645b", // Margin: secondary text
  passage: "#9fe870", // Passage: the cited line, the one accent
  passagePale: "#e7f6d7", // Pale passage: tints behind chips and icons
  passageInk: "#1f3c0e", // Passage ink: text on pale passage
};

const DARK = {
  ink: "#eceee7",
  canvas: "#0e100c",
  paper: "#161912",
  rule: "#2a2e25",
  margin: "#9aa091",
  passage: "#9fe870",
  passagePale: "#213217",
  passageInk: "#d4f7b3",
  tile: "#1d2118",
};

// ---------------------------------------------------------------------------------------------
// The mark. Drawn on a 64 unit grid: two brackets (a citation) around one highlighted line of
// filing text, with two faint filing lines above and below it.
// ---------------------------------------------------------------------------------------------
const FRAME = "M24 17H18V47H24M40 17H46V47H40";
const LINES = "M26 23H38M26 41H34";

function glyph({ frame, passage, linesOpacity = 0.35 }) {
  return [
    `<path d="${FRAME}" fill="none" stroke="${frame}" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/>`,
    `<path d="${LINES}" fill="none" stroke="${frame}" stroke-opacity="${linesOpacity}" stroke-width="2.5" stroke-linecap="round"/>`,
    `<rect x="25" y="28.5" width="14" height="7" rx="3.5" fill="${passage}"/>`,
  ].join("");
}

function markBody({ tile, frame, passage }) {
  return `<rect width="64" height="64" rx="16" fill="${tile}"/>${glyph({ frame, passage })}`;
}

// ---------------------------------------------------------------------------------------------
// Type outlines
// ---------------------------------------------------------------------------------------------
const face = (file, wght) => fontkit.openSync(file).getVariation({ wght });
const TYPE = {
  display: face(INTER, 900),
  wordBold: face(INTER, 800),
  wordLight: face(INTER, 500),
  semi: face(INTER, 600),
  medium: face(INTER, 500),
  body: face(INTER, 400),
  mono: face(GEIST_MONO, 500),
};

/**
 * Outlines `text` as SVG path data with kerning. (x, y) is the start of the baseline; y grows downwards.
 * Returns the path, the advance width and the ink bounds, all in the same coordinates.
 */
function outline(font, text, { x = 0, y = 0, size, tracking = 0 }) {
  const scale = size / font.unitsPerEm;
  const run = font.layout(text);
  let pen = 0; // advance in font units
  const parts = [];
  const bounds = { minX: Infinity, minY: Infinity, maxX: -Infinity, maxY: -Infinity };
  run.glyphs.forEach((g, i) => {
    const pos = run.positions[i];
    const gx = x + (pen + pos.xOffset) * scale;
    const gy = y - pos.yOffset * scale;
    const d = g.path.transform(scale, 0, 0, -scale, gx, gy).toSVG();
    if (d) parts.push(d);
    const b = g.bbox;
    if (b.maxX > b.minX) {
      bounds.minX = Math.min(bounds.minX, gx + b.minX * scale);
      bounds.maxX = Math.max(bounds.maxX, gx + b.maxX * scale);
      bounds.minY = Math.min(bounds.minY, gy - b.maxY * scale);
      bounds.maxY = Math.max(bounds.maxY, gy - b.minY * scale);
    }
    pen += pos.xAdvance + tracking / scale;
  });
  return { d: parts.join(" "), width: pen * scale, bounds };
}

/** The DocPilot wordmark at a given size, baseline at y = 0. */
function wordmark(size) {
  const tracking = -0.02 * size;
  const doc = outline(TYPE.wordBold, "Doc", { size, tracking });
  const pilot = outline(TYPE.wordLight, "Pilot", { x: doc.width, size, tracking });
  const bounds = {
    minX: Math.min(doc.bounds.minX, pilot.bounds.minX),
    minY: Math.min(doc.bounds.minY, pilot.bounds.minY),
    maxX: Math.max(doc.bounds.maxX, pilot.bounds.maxX),
    maxY: Math.max(doc.bounds.maxY, pilot.bounds.maxY),
  };
  return { doc: doc.d, pilot: pilot.d, bounds, width: doc.width + pilot.width };
}

function viewBoxOf(bounds, pad) {
  const x = bounds.minX - pad;
  const y = bounds.minY - pad;
  const w = bounds.maxX - bounds.minX + pad * 2;
  const h = bounds.maxY - bounds.minY + pad * 2;
  return { x, y, w, h, value: [x, y, w, h].map((n) => +n.toFixed(2)).join(" ") };
}

// ---------------------------------------------------------------------------------------------
// SVG output
// ---------------------------------------------------------------------------------------------
function svgDoc(viewBox, body, title = "DocPilot") {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${viewBox}" role="img"><title>${title}</title>${body}</svg>\n`;
}

const r2 = (n) => +n.toFixed(2);

// ---------------------------------------------------------------------------------------------
// The assets
// ---------------------------------------------------------------------------------------------
const files = {};

// Marks: a light tile for light UI, a lime tile for dark marketing, a 32 unit favicon, and the app icon.
files["brand/mark.svg"] = svgDoc("0 0 64 64", markBody({ tile: LIGHT.ink, frame: LIGHT.canvas, passage: LIGHT.passage }));
files["brand/mark-lime.svg"] = svgDoc("0 0 64 64", markBody({ tile: LIGHT.passage, frame: LIGHT.ink, passage: LIGHT.ink }));
files["favicon.svg"] = svgDoc(
  "0 0 32 32",
  [
    `<rect width="32" height="32" rx="7" fill="${LIGHT.ink}"/>`,
    `<path d="M12 8.5H9V23.5H12M20 8.5H23V23.5H20" fill="none" stroke="${LIGHT.canvas}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>`,
    `<rect x="12.5" y="14.25" width="7" height="3.5" rx="1.75" fill="${LIGHT.passage}"/>`,
  ].join(""),
);
// App icon: full bleed (the operating system applies its own corner mask), glyph centred at 8x.
files["brand/app-icon.svg"] = svgDoc(
  "0 0 512 512",
  `<rect width="512" height="512" fill="${LIGHT.ink}"/><g transform="translate(256 256) scale(8) translate(-32 -32)">${glyph({ frame: LIGHT.canvas, passage: LIGHT.passage })}</g>`,
);

// Wordmarks: ink for light backgrounds, canvas for dark ones.
const WM = wordmark(100);
const wmBox = viewBoxOf(WM.bounds, 6);
const wordmarkBody = (fill) =>
  `<g fill="${fill}"><path d="${WM.doc}"/><path d="${WM.pilot}"/></g>`;
files["brand/wordmark.svg"] = svgDoc(wmBox.value, wordmarkBody(LIGHT.ink));
files["brand/wordmark-light.svg"] = svgDoc(wmBox.value, wordmarkBody(LIGHT.canvas));

// Empty-state illustration: stacked filings, one highlighted line, and a magnifier over it.
files["brand/illustration-empty.svg"] = svgDoc(
  "0 0 280 200",
  [
    `<rect x="56" y="22" width="150" height="120" rx="16" fill="#e3e8df" transform="rotate(-7 131 82)"/>`,
    `<rect x="46" y="34" width="162" height="124" rx="16" fill="${LIGHT.paper}" stroke="${LIGHT.rule}" transform="rotate(3 127 96)"/>`,
    `<rect x="72" y="52" width="164" height="128" rx="18" fill="${LIGHT.ink}" opacity=".06"/>`,
    `<rect x="70" y="46" width="164" height="128" rx="18" fill="${LIGHT.paper}" stroke="${LIGHT.rule}"/>`,
    `<rect x="90" y="68" width="104" height="8" rx="4" fill="${LIGHT.rule}"/>`,
    `<rect x="90" y="86" width="126" height="8" rx="4" fill="${LIGHT.rule}"/>`,
    `<rect x="86" y="101" width="128" height="20" rx="10" fill="${LIGHT.passage}"/>`,
    `<rect x="94" y="109" width="86" height="4" rx="2" fill="${LIGHT.ink}" opacity=".7"/>`,
    `<circle cx="224" cy="111" r="8" fill="${LIGHT.ink}"/>`,
    `<path d="M224 107v8M222 109l2-2" fill="none" stroke="${LIGHT.paper}" stroke-linecap="round" stroke-width="2"/>`,
    `<rect x="90" y="130" width="96" height="8" rx="4" fill="${LIGHT.rule}"/>`,
    `<rect x="90" y="148" width="118" height="8" rx="4" fill="${LIGHT.rule}"/>`,
    `<circle cx="206" cy="150" r="26" fill="${LIGHT.passage}" fill-opacity=".3" stroke="${LIGHT.ink}" stroke-width="7"/>`,
    `<path d="M224 168L244 188" stroke="${LIGHT.ink}" stroke-linecap="round" stroke-width="10"/>`,
  ].join(""),
);

// Pipeline icons, drawn on a 24 unit grid in the same stroke language as the mark.
const iconSvg = (inner) =>
  `<g fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">${inner}</g>`;
files["brand/icon-search.svg"] = svgDoc("0 0 24 24", iconSvg(`<path d="M6 3.5h8.5L19 8v12.5H6z"/><circle cx="15.5" cy="15.5" r="3.5"/><path d="M18 18l2.5 2.5"/>`), "Search");
files["brand/icon-rerank.svg"] = svgDoc("0 0 24 24", iconSvg(`<path d="M4 7h10M4 12h7M4 17h4"/><path d="M18 19V5.5M15.5 8L18 5.5 20.5 8"/>`), "Re-rank");
files["brand/icon-cite.svg"] = svgDoc("0 0 24 24", iconSvg(`<path d="M8.5 4.5H5v15h3.5M15.5 4.5H19v15h-3.5"/><rect x="9.5" y="10.25" width="5" height="3.5" rx="1.75" fill="currentColor" stroke="none"/>`), "Cite");

// Ledger pattern: one filing line per 44 units.
files["brand/ledger.svg"] = svgDoc("0 0 64 44", `<path d="M0 43.5H64" stroke="${LIGHT.rule}"/>`, "Ledger rule");

// Social card, 1200 x 630.
function socialCard() {
  const W = 1200;
  const H = 630;
  const out = [`<rect width="${W}" height="${H}" fill="${LIGHT.canvas}"/>`];
  for (let y = 44; y < H; y += 44) {
    out.push(`<path d="M0 ${y + 0.5}H${W}" stroke="${LIGHT.rule}" stroke-opacity=".55"/>`);
  }
  // Mark and wordmark, optically centred on one line.
  const markSize = 96;
  const markTop = 96;
  out.push(`<g transform="translate(96 ${markTop}) scale(${markSize / 64})">${markBody({ tile: LIGHT.ink, frame: LIGHT.canvas, passage: LIGHT.passage })}</g>`);
  const wm = wordmark(58);
  const capCentre = markTop + markSize / 2;
  const cap = 0.7275 * 58;
  out.push(`<g transform="translate(${96 + markSize + 26} ${r2(capCentre + cap / 2)})" fill="${LIGHT.ink}"><path d="${wm.doc}"/><path d="${wm.pilot}"/></g>`);

  // Headline. The one highlight sits on "check.", the cited passage of the headline.
  const size = 92;
  const tracking = -0.03 * size;
  const line1 = outline(TYPE.display, "Answers you", { x: 96, y: 318, size, tracking });
  if (line1.bounds.maxX > 690) throw new Error(`social card: headline too wide (${line1.bounds.maxX})`);
  out.push(`<path d="${line1.d}" fill="${LIGHT.ink}"/>`);
  const lead = outline(TYPE.display, "can ", { x: 96, y: 410, size, tracking });
  const check = outline(TYPE.display, "check.", { x: 96 + lead.width, y: 410, size, tracking });
  out.push(`<rect x="${r2(96 + lead.width - 8)}" y="${r2(410 - 0.76 * size)}" width="${r2(check.width + 16)}" height="${r2(0.9 * size)}" rx="22" fill="${LIGHT.passage}"/>`);
  out.push(`<path d="${lead.d} ${check.d}" fill="${LIGHT.ink}"/>`);

  // Supporting line, set in two parts so neither runs into the card.
  const sub1 = outline(TYPE.medium, "Ask the SEC 10-K filings.", { x: 96, y: 486, size: 24 });
  const sub2 = outline(TYPE.medium, "Every claim links to the passage it came from.", { x: 96, y: 524, size: 24 });
  if (sub2.bounds.maxX > 680) throw new Error(`social card: supporting line too wide (${sub2.bounds.maxX})`);
  out.push(`<path d="${sub1.d} ${sub2.d}" fill="${LIGHT.margin}"/>`);

  // A real citation from the index, as a card.
  const cardX = 720;
  const cardY = 210;
  const cardW = 400;
  const cardH = 260;
  out.push(`<rect x="${cardX}" y="${cardY + 10}" width="${cardW}" height="${cardH}" rx="28" fill="${LIGHT.ink}" opacity=".06"/>`);
  out.push(`<rect x="${cardX}" y="${cardY}" width="${cardW}" height="${cardH}" rx="28" fill="${LIGHT.paper}" stroke="${LIGHT.rule}"/>`);
  const label = outline(TYPE.mono, "NVDA · FY2026 · Item 7", { x: cardX + 32, y: cardY + 46, size: 15 });
  out.push(`<path d="${label.d}" fill="${LIGHT.margin}"/>`);
  const bodySize = 19;
  const l1 = outline(TYPE.body, "Revenue for fiscal year 2026 was", { x: cardX + 32, y: cardY + 90, size: bodySize });
  const l2 = outline(TYPE.body, "$215.9 billion, up 65% from a year", { x: cardX + 32, y: cardY + 124, size: bodySize });
  const l3 = outline(TYPE.body, "ago.", { x: cardX + 32, y: cardY + 158, size: bodySize });
  const hit = outline(TYPE.body, "$215.9 billion", { x: cardX + 32, y: cardY + 124, size: bodySize });
  if (l2.width > cardW - 64) throw new Error(`social card: citation line too wide (${l2.width})`);
  out.push(`<rect x="${cardX + 26}" y="${r2(cardY + 124 - 17)}" width="${r2(hit.width + 12)}" height="24" rx="8" fill="${LIGHT.passage}"/>`);
  out.push(`<path d="${l1.d} ${l2.d} ${l3.d}" fill="${LIGHT.ink}"/>`);
  out.push(`<rect x="${cardX + 32}" y="${cardY + 190}" width="34" height="26" rx="13" fill="${LIGHT.passagePale}"/>`);
  const chip = outline(TYPE.mono, "1", { x: cardX + 45, y: cardY + 208, size: 14 });
  out.push(`<path d="${chip.d}" fill="${LIGHT.passageInk}"/>`);
  const link = outline(TYPE.medium, "View on SEC EDGAR", { x: cardX + 78, y: cardY + 208, size: 16 });
  out.push(`<path d="${link.d}" fill="${LIGHT.passageInk}"/>`);

  return svgDoc(`0 0 ${W} ${H}`, out.join(""), "DocPilot: Answers you can check.");
}
files["brand/og-image.svg"] = socialCard();

// Web app manifest, pointing at the rasterised icons.
const manifest = {
  name: "DocPilot",
  short_name: "DocPilot",
  description: "Cited answers from SEC 10-K filings.",
  start_url: "/",
  display: "standalone",
  background_color: LIGHT.canvas,
  theme_color: LIGHT.ink,
  icons: [
    { src: "/brand/icon-192.png", sizes: "192x192", type: "image/png" },
    { src: "/brand/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any maskable" },
  ],
};

// ---------------------------------------------------------------------------------------------
// Contrast and the TypeScript constants
// ---------------------------------------------------------------------------------------------
function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const lin = (v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}
function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return +((hi + 0.05) / (lo + 0.05)).toFixed(1);
}

const PAIRS = [
  { label: "Ink on canvas", fg: LIGHT.ink, bg: LIGHT.canvas },
  { label: "Ink on paper", fg: LIGHT.ink, bg: LIGHT.paper },
  { label: "Margin on canvas", fg: LIGHT.margin, bg: LIGHT.canvas },
  { label: "Margin on paper", fg: LIGHT.margin, bg: LIGHT.paper },
  { label: "Passage ink on pale passage", fg: LIGHT.passageInk, bg: LIGHT.passagePale },
  { label: "Ink on passage (send button)", fg: LIGHT.ink, bg: LIGHT.passage },
  { label: "Canvas on ink tile (mark)", fg: LIGHT.canvas, bg: LIGHT.ink },
];

const PALETTE = [
  { name: "Ink", hex: LIGHT.ink, role: "Type and the mark's tile" },
  { name: "Canvas", hex: LIGHT.canvas, role: "The page" },
  { name: "Paper", hex: LIGHT.paper, role: "Cards and the composer" },
  { name: "Rule", hex: LIGHT.rule, role: "Hairlines and filing lines" },
  { name: "Margin", hex: LIGHT.margin, role: "Secondary text" },
  { name: "Passage", hex: LIGHT.passage, role: "The cited line. The one accent" },
  { name: "Passage pale", hex: LIGHT.passagePale, role: "Tints behind chips and icons" },
  { name: "Passage ink", hex: LIGHT.passageInk, role: "Text on pale passage" },
];

const wordmarkTs = `// Generated by scripts/brand/generate.mjs. Do not edit by hand.
/** The wordmark as outlined paths, so it renders the same wherever the app runs. */
export const WORDMARK = {
  viewBox: "${wmBox.value}",
  aspect: ${r2(wmBox.w / wmBox.h)},
  doc: "${WM.doc}",
  pilot: "${WM.pilot}",
} as const;
`;

const tokensTs = `// Generated by scripts/brand/generate.mjs. Do not edit by hand.
export const PALETTE = ${JSON.stringify(PALETTE, null, 2)} as const;

export const CONTRAST = ${JSON.stringify(
  PAIRS.map((pair) => ({ label: pair.label, fg: pair.fg, bg: pair.bg, ratio: contrast(pair.fg, pair.bg) })),
  null,
  2,
)} as const;

export const DARK_PALETTE = ${JSON.stringify(DARK, null, 2)} as const;
`;

// ---------------------------------------------------------------------------------------------
// Write everything
// ---------------------------------------------------------------------------------------------
mkdirSync(BRAND, { recursive: true });
mkdirSync(SRC, { recursive: true });
for (const [name, content] of Object.entries(files)) {
  writeFileSync(path.join(PUBLIC, name), content);
}
writeFileSync(path.join(PUBLIC, "site.webmanifest"), `${JSON.stringify(manifest, null, 2)}\n`);
writeFileSync(path.join(SRC, "brand-paths.ts"), wordmarkTs);
writeFileSync(path.join(SRC, "brand-tokens.ts"), tokensTs);

console.log(`brand: wrote ${Object.keys(files).length} SVG files, manifest and 2 TypeScript modules`);
for (const pair of PAIRS) {
  console.log(`  ${contrast(pair.fg, pair.bg)}:1  ${pair.label}`);
}
