import type { Position } from "../playback/chunks";

/** pitch-replay's speed window (smoothed_speed) and limits. */
export const SPEED_WINDOW_S = 0.6;
export const MAX_SPEED_MPS = 12;
export const SPRINT_MPS = 7; // pitch-replay's SPRINT_THRESHOLD_MPS

/**
 * Speed at a frame as pitch-replay's smoothed_speed computes it: displacement
 * across a centred 0.6 s window, only if every frame in the window was
 * measured (and usable), and never above 12 m/s (a tracking jump, not a run).
 */
export function centredSpeed(
  at: (frame: number) => Position | null,
  usable: (frame: number) => boolean,
  frame: number,
  fps: number,
): number | null {
  const k = Math.max(1, Math.round((SPEED_WINDOW_S * fps) / 2));
  for (let f = frame - k; f <= frame + k; f++) {
    if (!at(f)?.observed || !usable(f)) return null;
  }
  const a = at(frame - k) as Position;
  const b = at(frame + k) as Position;
  const speed = (Math.hypot(b.x - a.x, b.y - a.y) * fps) / (2 * k);
  return speed <= MAX_SPEED_MPS ? speed : null;
}
