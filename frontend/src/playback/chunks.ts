import type { FrameChunk, MatchMeta } from "../api/types";

export interface Position {
  x: number;
  y: number;
  observed: boolean;
}

type Loader = (chunk: number) => Promise<FrameChunk>;

/** Fetches 10-second chunks on demand and keeps a small window of them. */
export class ChunkCache {
  private loaded = new Map<number, FrameChunk>();
  private pending = new Map<number, Promise<void>>();

  constructor(
    private readonly meta: MatchMeta,
    private readonly load: Loader,
    private readonly keep = 6,
  ) {}

  chunkOf(frame: number): number {
    return Math.floor(frame / this.meta.chunk_frames);
  }

  /** Request the chunk for this frame and the next one, so playback never waits. */
  ensure(frame: number): void {
    const current = this.chunkOf(frame);
    for (const c of [current, current + 1]) {
      if (c < this.meta.n_chunks && !this.loaded.has(c) && !this.pending.has(c)) {
        const request = this.load(c)
          .then((data) => {
            this.loaded.set(c, data);
            this.evict(current);
          })
          .finally(() => this.pending.delete(c));
        this.pending.set(c, request);
      }
    }
  }

  has(frame: number): boolean {
    return this.loaded.has(this.chunkOf(frame));
  }

  /** Position of track column j at an integer frame, or null if not loaded / absent. */
  at(frame: number, j: number): Position | null {
    const chunk = this.loaded.get(this.chunkOf(frame));
    if (!chunk) return null;
    const i = frame - chunk.start_frame;
    const x = chunk.x[i]?.[j];
    const y = chunk.y[i]?.[j];
    if (x == null || y == null) return null;
    return { x, y, observed: chunk.observed[i]?.[j] === 1 };
  }

  /** pitch-replay's usable flag: false inside a segment marked not usable. */
  usable(frame: number): boolean {
    const chunk = this.loaded.get(this.chunkOf(frame));
    return chunk ? chunk.usable[frame - chunk.start_frame] === 1 : false;
  }

  owner(frame: number): number | null {
    const chunk = this.loaded.get(this.chunkOf(frame));
    return chunk ? (chunk.owner[frame - chunk.start_frame] ?? null) : null;
  }

  private evict(current: number): void {
    for (const c of this.loaded.keys()) {
      if (Math.abs(c - current) > this.keep) this.loaded.delete(c);
    }
  }
}

/**
 * Position at a fractional frame. Interpolates only between two measured
 * samples; a carried (unobserved) position is never blended as if measured.
 */
export function interpolate(a: Position | null, b: Position | null, t: number): Position | null {
  if (!a) return null;
  if (!b || !a.observed || !b.observed) return a;
  return { x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t, observed: true };
}
