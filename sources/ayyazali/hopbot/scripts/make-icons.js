// Draws HopBot's tray icons: black template PNGs for the macOS menu bar (macOS
// tints them for light and dark menu bars) and amber ones for the Windows taskbar.
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';

function chunk(type, data) {
  const length = Buffer.alloc(4);
  length.writeUInt32BE(data.length);
  const body = Buffer.concat([Buffer.from(type, 'ascii'), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(zlib.crc32(body) >>> 0);
  return Buffer.concat([length, body, crc]);
}

function encodePng(width, height, rgba) {
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0);
  header.writeUInt32BE(height, 4);
  header[8] = 8; // bit depth
  header[9] = 6; // RGBA
  const rows = [];
  for (let y = 0; y < height; y++) {
    rows.push(Buffer.from([0]), rgba.subarray(y * width * 4, (y + 1) * width * 4));
  }
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', header),
    chunk('IDAT', zlib.deflateSync(Buffer.concat(rows))),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}

// Hopper, HopBot's mark, on a 100-unit grid (docs/brand/hopper-glyph.svg): a
// round head and two ears drawn as thick strokes, the right one flopping over.
const HEAD = { left: 12, top: 36, right: 88, bottom: 96, radius: 30 };
const EAR_RADIUS = 9.5;
const EYES = [{ cx: 40, cy: 66 }, { cx: 60, cy: 66 }];
const EYE = { rx: 5.5, ry: 6.5 };

/** The ears as line segments: the left one straight, the right one bending along a curve. */
const EARS = (() => {
  const segments = [[[36, 50], [31, 12]], [[63, 50], [65, 24]]];
  const point = (t) => [(1 - t) ** 2 * 65 + 2 * (1 - t) * t * 66 + t * t * 79, (1 - t) ** 2 * 24 + 2 * (1 - t) * t * 12 + t * t * 11];
  for (let i = 0; i < 8; i++) segments.push([point(i / 8), point((i + 1) / 8)]);
  return segments;
})();

function distanceToSegment(px, py, [ax, ay], [bx, by]) {
  const dx = bx - ax;
  const dy = by - ay;
  const t = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)));
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

function inHead(u, v) {
  const { left, top, right, bottom, radius } = HEAD;
  const x = Math.max(left + radius - u, 0, u - (right - radius));
  const y = Math.max(top + radius - v, 0, v - (bottom - radius));
  return x * x + y * y <= radius * radius;
}

const inMark = (u, v) => inHead(u, v) || EARS.some(([a, b]) => distanceToSegment(u, v, a, b) <= EAR_RADIUS);
const inEye = (u, v) => EYES.some(({ cx, cy }) => ((u - cx) / EYE.rx) ** 2 + ((v - cy) / EYE.ry) ** 2 <= 1);

/**
 * `colors.body` and `colors.eye` are [r, g, b] or null (transparent). The mark
 * fills the square, anti-aliased with 4×4 samples per pixel.
 */
function drawIcon(size, colors) {
  const rgba = Buffer.alloc(size * size * 4);
  const samples = 4;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const sum = [0, 0, 0, 0];
      for (let sy = 0; sy < samples; sy++) {
        for (let sx = 0; sx < samples; sx++) {
          const u = ((x + (sx + 0.5) / samples) / size) * 100;
          const v = ((y + (sy + 0.5) / samples) / size) * 100;
          if (!inMark(u, v)) continue;
          const color = inEye(u, v) ? colors.eye : colors.body;
          if (!color) continue;
          sum[0] += color[0];
          sum[1] += color[1];
          sum[2] += color[2];
          sum[3] += 1;
        }
      }
      const at = (y * size + x) * 4;
      if (sum[3]) for (let c = 0; c < 3; c++) rgba[at + c] = Math.round(sum[c] / sum[3]);
      rgba[at + 3] = Math.round((sum[3] / (samples * samples)) * 255);
    }
  }
  return encodePng(size, size, rgba);
}

const TEMPLATE = { body: [0, 0, 0], eye: null }; // macOS tints it for light and dark menu bars
const COLOR = { body: [217, 139, 34], eye: [255, 255, 255] }; // Windows taskbar: a deeper amber, visible on light and dark

export function writeTrayIcons(dir) {
  fs.mkdirSync(dir, { recursive: true });
  const files = [
    ['trayTemplate.png', 18, TEMPLATE],
    ['trayTemplate@2x.png', 36, TEMPLATE],
    ['tray.png', 16, COLOR],
    ['tray@2x.png', 32, COLOR],
  ];
  for (const [name, size, colors] of files) fs.writeFileSync(path.join(dir, name), drawIcon(size, colors));
}
