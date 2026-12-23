import { describe, expect, it } from "vitest";
import type { MatchEvents } from "../api/types";
import {
  footballMinute,
  jumpSeconds,
  moments,
  scoreAfter,
  whoOf,
} from "./moments";

// Two halves at 25 fps: the second starts at clip frame 75 000 (50 min).
const meta = {
  fps: 25,
  periods: [
    {
      id: 1,
      start_frame: 0,
      end_frame: 75_000,
      home_attacks: "right" as const,
      direction_source: "provider" as const,
    },
    {
      id: 2,
      start_frame: 75_000,
      end_frame: 150_000,
      home_attacks: "left" as const,
      direction_source: "provider" as const,
    },
  ],
  tracks: [
    { id: 0, role: "ball" as const },
    { id: 9, role: "home" as const, name: null, jersey: 9 },
    { id: 12, role: "away" as const, name: "Jamal Musiala", jersey: 42 },
  ],
};

function events(
  rows: [
    number,
    string,
    string | null,
    "home" | "away" | null,
    number | null,
    string | null,
  ][],
): MatchEvents {
  return {
    format_version: 1,
    available: true,
    source: "test",
    n: rows.length,
    frame: rows.map((r) => r[0]),
    period: rows.map((r) => (r[0] < 75_000 ? 1 : 2)),
    type: rows.map((r) => r[1]),
    result: rows.map((r) => r[2]),
    team: rows.map((r) => r[3]),
    track_id: rows.map((r) => r[4]),
    player: rows.map((r) => r[5]),
    x: rows.map(() => 40),
    y: rows.map(() => 0),
    end_x: rows.map(() => null),
    end_y: rows.map(() => null),
  };
}

describe("footballMinute", () => {
  it("counts from 1' and continues at 46' in the second half", () => {
    expect(footballMinute(0, meta)).toBe("1'");
    expect(footballMinute(25 * 60 * 12 + 10, meta)).toBe("13'");
    expect(footballMinute(75_000, meta)).toBe("46'");
  });
  it("shows stoppage time as 45+n and 90+n", () => {
    expect(footballMinute(25 * 60 * 46 + 1, meta)).toBe("45+2'");
    expect(footballMinute(75_000 + 25 * 60 * 47, meta)).toBe("90+3'");
  });
  it("is empty outside every period", () => {
    expect(footballMinute(200_000, meta)).toBe("");
  });
});

describe("moments", () => {
  const ev = events([
    [80_000, "shot", "goal", "away", 12, "Jamal Musiala"],
    [1_000, "shot", "saved", "home", 9, null],
    [2_000, "pass", "complete", "home", 9, null],
    [3_000, "card", "yellow", "away", null, null],
    [4_000, "card", null, "away", null, null],
    [76_000, "shot", "own_goal", "home", 9, null],
  ]);
  const list = moments(ev, meta);

  it("keeps shots, goals and cards in time order, and drops passes and unknown cards", () => {
    expect(list.map((m) => m.kind)).toEqual([
      "shot",
      "yellow",
      "own_goal",
      "goal",
    ]);
  });
  it("names a player, else gives the shirt number, else nothing", () => {
    expect(whoOf(ev, 0, meta)).toBe("Jamal Musiala");
    expect(whoOf(ev, 1, meta)).toBe("#9");
    expect(whoOf(ev, 3, meta)).toBeNull();
  });
  it("counts an own goal for the other side", () => {
    const scores = scoreAfter(list);
    expect([...scores.values()]).toEqual([
      [0, 1],
      [0, 2],
    ]);
  });
  it("jumps 5 s early, but never back into the previous half", () => {
    expect(jumpSeconds({ frame: 80_000 }, meta)).toBe((80_000 - 125) / 25);
    expect(jumpSeconds({ frame: 75_050 }, meta)).toBe(3000);
    expect(jumpSeconds({ frame: 10 }, meta)).toBe(0);
  });
});
