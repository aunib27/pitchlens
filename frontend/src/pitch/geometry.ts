// Metres (origin at the centre spot, +y towards the bottom) to canvas pixels.

export interface PitchGeometry {
  scale: number; // pixels per metre
  cx: number;
  cy: number;
}

export function fitPitch(
  widthPx: number,
  heightPx: number,
  pitchLength: number,
  pitchWidth: number,
  marginPx = 24,
): PitchGeometry {
  const scale = Math.max(
    0,
    Math.min((widthPx - 2 * marginPx) / pitchLength, (heightPx - 2 * marginPx) / pitchWidth),
  );
  return { scale, cx: widthPx / 2, cy: heightPx / 2 };
}

export function toPx(g: PitchGeometry, x: number, y: number): [number, number] {
  return [g.cx + x * g.scale, g.cy + y * g.scale];
}
