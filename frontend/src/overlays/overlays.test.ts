import { describe, expect, it } from "vitest";
import type { Series } from "../api/types";
import { readOverlays, withOverlays } from "./state";
import { type Placed, phaseAt, phaseMedians, signAt, teamFrame } from "./team";
import { trailRuns } from "./trails";

const pitch = { length: 105, width: 68 };
const periods = [
  { id: 1, start_frame: 0, end_frame: 100, home_attacks: "right" as const, direction_source: "provider" as const },
  { id: 2, start_frame: 100, end_frame: 200, home_attacks: "left" as const, direction_source: "provider" as const },
  { id: 3, start_frame: 200, end_frame: 300, home_attacks: null, direction_source: null },
];

describe("signAt", () => {
  it("follows each half's direction, for both sides", () => {
    expect([signAt({ periods }, 10, "home"), signAt({ periods }, 10, "away")]).toEqual([1, -1]);
    expect([signAt({ periods }, 150, "home"), signAt({ periods }, 150, "away")]).toEqual([-1, 1]);
    expect(signAt({ periods }, 250, "home")).toBeNull();
    expect(signAt({ periods }, 999, "home")).toBeNull();
  });
});

describe("teamFrame", () => {
  const home = (x: number, y: number, observed = true): Placed => ({ side: "home", x, y, observed });
  const outfield = Array.from({ length: 10 }, (_, i) => home(-30 + 3 * i, -20 + 4 * i));

  it("drops the keeper, measures the rest and finds the line", () => {
    const t = teamFrame(
      [home(-50, 0), ...outfield, { side: "away", x: 0, y: 0, observed: true }],
      "home",
      1,
      pitch,
      true,
    );
    expect(t).not.toBeNull();
    expect(t?.keeperExcluded).toBe(true);
    expect([t?.present, t?.measured, t?.shape?.n]).toEqual([11, 11, 10]);
    expect(t?.line?.height).toBeCloseTo(22.5, 4);
  });

  it("counts a recent dropout as missing from the shape, but not a player who has left", () => {
    const dropout: Placed = { ...home(0, 30, false), recent: true };
    const substituted = home(10, 34, false); // last seen long ago: carried, not on the pitch
    const t = teamFrame([home(-50, 0), ...outfield.slice(0, 9), dropout, substituted], "home", 1, pitch, true);
    expect([t?.present, t?.measured, t?.shape?.n]).toEqual([11, 10, 9]);
  });

  it("draws nothing in a frame pitch-replay marks as not usable", () => {
    expect(teamFrame([home(-50, 0), ...outfield], "home", 1, pitch, false)).toBeNull();
  });
});

describe("phase context", () => {
  const series = {
    possession: ["home", "home", "away", null, "away"],
    home_width: [50, 54, 40, 99, 42],
    home_length: [30, 30, 30, 30, 30],
    home_area: [1, 2, 3, 4, 5],
    home_line: [30, null, 20, 99, 22],
  } as unknown as Series;

  it("splits a side's medians by who had the ball, ignoring samples nobody owned", () => {
    const m = phaseMedians(series, "home");
    expect(m.in.width).toBe(52);
    expect(m.out.width).toBe(41);
    expect(m.in.line).toBe(30); // the null sample is skipped, not counted as 0
    expect(m.out.line).toBe(21);
  });

  it("knows the phase only when someone has the ball", () => {
    expect([phaseAt("home", "home"), phaseAt("home", "away"), phaseAt(null, "home")]).toEqual(["in", "out", null]);
  });
});

describe("trailRuns", () => {
  const track = (f: number) => (f >= 0 && f <= 100 ? { x: f, y: 0, observed: f < 40 || f > 60 } : null);

  it("breaks the trail where the track was not measured, never bridging the gap", () => {
    const runs = trailRuns(track, 100, 4, 25, 2); // frames 0..100
    expect(runs.length).toBe(2);
    expect(runs[0]?.at(-1)?.x).toBe(38);
    expect(runs[1]?.[0]?.x).toBe(62);
    expect(runs[1]?.at(-1)?.age).toBe(0);
  });

  it("starts at frame 0 and stays short near the start", () => {
    const runs = trailRuns(track, 10, 4, 25, 2);
    expect(runs[0]?.[0]?.x).toBe(0);
  });
});

describe("overlay state in the URL", () => {
  it("reads known overlays and ignores the rest", () => {
    expect([...readOverlays("?match=x&overlays=shape,nope,trails")].sort()).toEqual(["shape", "trails"]);
    expect(readOverlays("?match=x").size).toBe(0);
  });

  it("writes them in a fixed order and keeps the match", () => {
    const url = withOverlays("https://a.b/?match=dfl-j03wmx", new Set(["shape", "trails"]));
    expect(new URL(url).searchParams.get("overlays")).toBe("trails,shape");
    expect([...readOverlays("?overlays=lines")]).toEqual(["lines"]);
    expect(new URL(url).searchParams.get("match")).toBe("dfl-j03wmx");
    expect(new URL(withOverlays(url, new Set())).searchParams.has("overlays")).toBe(false);
  });
});
