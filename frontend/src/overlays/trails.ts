import type { Position } from "../playback/chunks";

export interface TrailPoint {
  x: number;
  y: number;
  age: number; // seconds before the current moment
  speed?: number | null; // m/s by pitch-replay's rule, null when it cannot be measured
}

/**
 * The path a track took over the last `seconds`, as runs of measured
 * positions. A frame where the track was not measured (or not loaded) ends a
 * run: the gap stays a gap instead of being bridged by a guess.
 */
export function trailRuns(
  at: (frame: number) => Position | null,
  frame: number,
  seconds: number,
  fps: number,
  step = 2,
  speedAt?: (frame: number) => number | null,
): TrailPoint[][] {
  const runs: TrailPoint[][] = [];
  let run: TrailPoint[] = [];
  const first = Math.max(0, Math.round(frame - seconds * fps));
  for (let f = first; f <= frame; f += step) {
    const p = at(f);
    if (p && p.observed) {
      run.push({ x: p.x, y: p.y, age: (frame - f) / fps, speed: speedAt ? speedAt(f) : undefined });
    } else if (run.length) {
      if (run.length > 1) runs.push(run);
      run = [];
    }
  }
  if (run.length > 1) runs.push(run);
  return runs;
}
