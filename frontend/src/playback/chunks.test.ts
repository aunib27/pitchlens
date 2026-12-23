import { describe, expect, it } from "vitest";
import type { FrameChunk, MatchMeta } from "../api/types";
import { periodMarks, possessionRuns } from "../components/PossessionStrip";
import { ChunkCache, interpolate } from "./chunks";
import { fitPitch, toPx } from "../pitch/geometry";

const meta = { chunk_frames: 2, n_chunks: 2 } as MatchMeta;
const chunk = (start: number): FrameChunk => ({
  format_version: 1,
  start_frame: start,
  n_frames: 2,
  x: [[start + 0], [start + 1]],
  y: [[0], [null]],
  observed: [[1], [0]],
  usable: [1, 1],
  owner: [7, null],
});

describe("ChunkCache", () => {
  it("loads the current and next chunk and reads positions", async () => {
    const requested: number[] = [];
    const cache = new ChunkCache(meta, async (c) => {
      requested.push(c);
      return chunk(c * 2);
    });
    cache.ensure(0);
    await new Promise((r) => setTimeout(r, 0));
    expect(requested).toEqual([0, 1]);
    expect(cache.at(0, 0)).toEqual({ x: 0, y: 0, observed: true });
    expect(cache.at(1, 0)).toBeNull(); // y is null: no position at all
    expect(cache.owner(0)).toBe(7);
    expect(cache.owner(1)).toBeNull();
  });
});

describe("interpolate", () => {
  const a = { x: 0, y: 0, observed: true };
  const b = { x: 10, y: 4, observed: true };
  it("blends two measured samples", () => {
    expect(interpolate(a, b, 0.5)).toEqual({ x: 5, y: 2, observed: true });
  });
  it("never blends a carried position", () => {
    expect(interpolate(a, { ...b, observed: false }, 0.5)).toEqual(a);
    const carried = { ...a, observed: false };
    expect(interpolate(carried, b, 0.5)).toEqual(carried);
  });
});

describe("geometry", () => {
  it("fits the pitch inside the canvas and puts the centre spot in the middle", () => {
    const g = fitPitch(1050 + 48, 680 + 48, 105, 68);
    expect(g.scale).toBeCloseTo(10);
    expect(toPx(g, 0, 0)).toEqual([549, 364]);
    expect(toPx(g, 52.5, 34)).toEqual([549 + 525, 364 + 340]);
  });
});

describe("possessionRuns", () => {
  it("merges consecutive equal owners", () => {
    expect(possessionRuns(["home", "home", null, "away"])).toEqual([
      { role: "home", start: 0, end: 2 },
      { role: null, start: 2, end: 3 },
      { role: "away", start: 3, end: 4 },
    ]);
  });
});

describe("periodMarks", () => {
  it("marks the start of every period after the first", () => {
    const periods = [
      { id: 1, start_frame: 0, end_frame: 71268, home_attacks: "right" as const, direction_source: "provider" as const },
      { id: 2, start_frame: 71268, end_frame: 145006, home_attacks: "left" as const, direction_source: "provider" as const },
    ];
    expect(periodMarks({ periods }, 5)).toEqual([71268 / 5]);
    expect(periodMarks({ periods: periods.slice(0, 1) }, 5)).toEqual([]);
  });
});
