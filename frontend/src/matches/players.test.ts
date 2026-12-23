import { describe, expect, it } from "vitest";
import type { PlayerStats } from "../api/types";
import { distanceCoverage, heatShares, per90, playerName, sortPlayers } from "./players";

const stats = (over: Partial<PlayerStats>): PlayerStats => ({
  track_id: 1,
  side: "home",
  on_s: 5400,
  measured_s: 5400,
  distance_m: 10_000,
  distance_measured_s: 5400,
  top_speed_mps: 8,
  peak_speed_mps: 8.2,
  sprints: 10,
  heatmap: [[0]],
  shots: 0,
  goals: 0,
  passes: 0,
  passes_complete: 0,
  ...over,
});

describe("player numbers", () => {
  it("names a player, else gives his number, else his track", () => {
    const meta = {
      tracks: [
        { id: 1, role: "home" as const, name: "J. Musiala", jersey: 42 },
        { id: 2, role: "home" as const, jersey: 9 },
      ],
    };
    expect([playerName(meta, 1), playerName(meta, 2), playerName(meta, 3)]).toEqual(["J. Musiala", "#9", "track 3"]);
  });

  it("says how much of his time the distance covers", () => {
    expect(distanceCoverage(stats({ distance_measured_s: 4320 }))).toBeCloseTo(0.8);
    expect(distanceCoverage(stats({ on_s: 0 }))).toBe(0);
  });

  it("gives distance per 90 from the measured part, and nothing for a few minutes", () => {
    expect(per90(stats({ distance_m: 5000, distance_measured_s: 2700 }))).toBeCloseTo(10_000);
    expect(per90(stats({ distance_m: 900, distance_measured_s: 300 }))).toBeNull();
  });

  it("sorts by the chosen column, unknown top speeds last", () => {
    const list = [
      stats({ track_id: 1, top_speed_mps: null }),
      stats({ track_id: 2, top_speed_mps: 9.1 }),
      stats({ track_id: 3, top_speed_mps: 7 }),
    ];
    expect(sortPlayers(list, "top").map((p) => p.track_id)).toEqual([2, 3, 1]);
  });

  it("scales heat by the busiest cell, and leaves an empty map empty", () => {
    expect(
      heatShares([
        [0, 5],
        [10, 0],
      ]),
    ).toEqual([
      [0, 0.5],
      [1, 0],
    ]);
    expect(heatShares([[0, 0]])).toEqual([[0, 0]]);
  });
});
