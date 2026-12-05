// Screen capture for the computer-use tools and for attaching screenshots to a
// message. Captures the main display at full resolution, then downscales so the
// long edge is at most MAX_EDGE pixels (the API rejects oversized images and does
// not downscale for you). The scale is kept so Claude's coordinates, which are in
// screenshot pixels, can be mapped back to display points.
import { execFile } from 'node:child_process';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { promisify } from 'node:util';
import { desktopCapturer, nativeImage, screen } from 'electron';
import { MAX_EDGE, screenshotSize } from '../core/geometry.js';

const run = promisify(execFile);

async function captureFullResolution() {
  if (process.platform !== 'darwin') return captureWithElectron();
  const file = path.join(os.tmpdir(), `hopbot-shot-${process.pid}-${Date.now()}.png`);
  try {
    // -x: no sound, -m: main display only (the cursor is left out by default)
    await run('/usr/sbin/screencapture', ['-x', '-m', '-t', 'png', file]);
    const image = nativeImage.createFromPath(file);
    if (image.isEmpty()) throw new Error('screen capture failed; grant Screen Recording permission to HopBot');
    return image;
  } finally {
    fs.rm(file, { force: true }).catch(() => {});
  }
}

/** Windows: the primary display through Electron's screen capture, at full resolution. */
async function captureWithElectron() {
  const display = screen.getPrimaryDisplay();
  const thumbnailSize = { width: Math.round(display.size.width * display.scaleFactor), height: Math.round(display.size.height * display.scaleFactor) };
  const sources = await desktopCapturer.getSources({ types: ['screen'], thumbnailSize });
  const source = sources.find((s) => s.display_id === String(display.id)) ?? sources[0];
  if (!source || source.thumbnail.isEmpty()) throw new Error('screen capture failed');
  return source.thumbnail;
}

/**
 * Captures the main display. Returns the downscaled PNG plus the geometry needed
 * to map coordinates and to crop zooms from the full-resolution image.
 */
export async function captureScreen() {
  const display = screen.getPrimaryDisplay();
  const { width: pointWidth, height: pointHeight } = display.size;
  const full = await captureFullResolution();
  const { width, height } = screenshotSize(pointWidth, pointHeight);
  const scaled = full.resize({ width, height, quality: 'good' });
  return {
    png: scaled.toPNG(),
    shot: {
      width,
      height,
      pointWidth,
      pointHeight,
      originX: display.bounds.x,
      originY: display.bounds.y,
      full,
    },
  };
}

/** Crops [x0, y0, x1, y1] (screenshot pixels) from the full-resolution capture. */
export function zoomRegion(shot, region) {
  if (!Array.isArray(region) || region.length !== 4) throw new Error('region must be [x0, y0, x1, y1]');
  const [x0, y0, x1, y1] = region.map(Number);
  if (!(x1 > x0 && y1 > y0)) throw new Error('region must have x1 > x0 and y1 > y0');
  const fullSize = shot.full.getSize();
  const fx = fullSize.width / shot.width;
  const fy = fullSize.height / shot.height;
  const rect = {
    x: Math.max(0, Math.round(x0 * fx)),
    y: Math.max(0, Math.round(y0 * fy)),
    width: Math.round((x1 - x0) * fx),
    height: Math.round((y1 - y0) * fy),
  };
  rect.width = Math.min(rect.width, fullSize.width - rect.x);
  rect.height = Math.min(rect.height, fullSize.height - rect.y);
  let image = shot.full.crop(rect);
  const longEdge = Math.max(rect.width, rect.height);
  if (longEdge > MAX_EDGE) {
    const s = MAX_EDGE / longEdge;
    image = image.resize({ width: Math.round(rect.width * s), height: Math.round(rect.height * s), quality: 'good' });
  }
  return image.toPNG();
}
