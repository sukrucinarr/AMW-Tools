// Screenshot geometry: pure functions, no Electron imports.

export const MAX_EDGE = 1280;

/** Size of a screenshot for a display of the given point size. Pure, for tests. */
export function screenshotSize(pointWidth, pointHeight, maxEdge = MAX_EDGE) {
  const scale = Math.min(1, maxEdge / Math.max(pointWidth, pointHeight));
  return { width: Math.round(pointWidth * scale), height: Math.round(pointHeight * scale) };
}

/** Maps a screenshot-pixel coordinate to a global display point. Pure, for tests. */
export function toDisplayPoint([x, y], shot) {
  return [
    shot.originX + (x * shot.pointWidth) / shot.width,
    shot.originY + (y * shot.pointHeight) / shot.height,
  ];
}
