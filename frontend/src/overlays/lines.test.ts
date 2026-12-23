import { describe, expect, it } from "vitest";
import fixture from "./shape-fixture.json";
import { offsideLine, threeLines } from "./lines";
import type { Point } from "./shape";
import { centredSpeed, MAX_SPEED_MPS } from "./speed";
import { type Placed, teamFrame } from "./team";

const pitch = { length: 105, width: 68 };

describe("offsideLine", () => {
  // Defending the left goal (attacking right, sign +1): depth = x.
  const keeper: Point = [-50, 0];
  const back: Point[] = [
    [-30, -20],
    [-31, -5],
    [-29, 6],
    [-32, 22],
  ];

  it("is level with the second-last player, the keeper counting as one", () => {
    const line = offsideLine([keeper, ...back], true, [0, 0], 1, pitch);
    expect(line).toEqual({ x: -32, height: 20.5, by: "player" });
  });

  it("follows the ball when it is nearer the goal than the second-last player", () => {
    expect(offsideLine([keeper, ...back], true, [-40, 3], 1, pitch)?.by).toBe("ball");
    expect(offsideLine([keeper, ...back], true, [-40, 3], 1, pitch)?.x).toBe(-40);
  });

  it("stops at halfway: nobody is offside in his own half", () => {
    const high: Point[] = [
      [-10, 0],
      [5, 0],
      [6, 10],
      [8, -10],
    ];
    expect(offsideLine(high, true, null, 1, pitch)).toEqual({ x: 0, height: 52.5, by: "halfway" });
  });

  it("works the other way round when the team defends the right goal", () => {
    const mirrored = [keeper, ...back].map(([x, y]) => [-x, y] as Point);
    expect(offsideLine(mirrored, true, null, -1, pitch)).toEqual({ x: 32, height: 20.5, by: "player" });
  });

  it("is not drawn when a player is missing or the direction is unknown", () => {
    expect(offsideLine([keeper, ...back], false, null, 1, pitch)).toBeNull();
    expect(offsideLine([keeper, ...back], true, null, null, pitch)).toBeNull();
  });
});

describe("threeLines", () => {
  const row = (x: number, n: number): Point[] => Array.from({ length: n }, (_, i) => [x + (i % 2), -20 + 10 * i]);

  it("finds a 4-4-2 shape and the gaps between the lines", () => {
    const t = threeLines([...row(-30, 4), ...row(-15, 4), ...row(0, 2)], 1);
    expect(t?.sizes).toEqual([4, 4, 2]);
    expect(t?.gaps[0]).toBeCloseTo(15, 5);
    expect(t?.gaps[1]).toBeCloseTo(15, 5);
  });

  it("orders lines from the team's own goal, whichever way it attacks", () => {
    const left = [...row(30, 4), ...row(15, 3), ...row(0, 3)];
    expect(threeLines(left, -1)?.sizes).toEqual([4, 3, 3]);
  });

  it("draws nothing for a team spread evenly, or with too few players", () => {
    const even: Point[] = Array.from({ length: 10 }, (_, i) => [-40 + 4 * i, 0]);
    expect(threeLines(even, 1)).toBeNull();
    expect(threeLines(row(-30, 4).concat(row(-10, 3)), 1)).toBeNull();
  });
});

describe("goalkeeper from the line-up", () => {
  const p = (x: number, y: number, keeper: boolean | null): Placed => ({ side: "away", x, y, observed: true, keeper });
  const outfield = Array.from({ length: 10 }, (_, i) => p(-10 + 3 * i, -20 + 4 * i, false));

  it("leaves the listed keeper out even far from his box, unlike pitch-replay's rule", () => {
    // Keeper rushing out to 25 m: pitch-replay's rule counts him as an outfield player.
    const t = teamFrame([p(-27.5, 0, true), ...outfield], "away", 1, pitch, true);
    expect([t?.keeperRule, t?.keeperExcluded, t?.shape?.n]).toEqual(["lineup", true, 10]);
    expect(t?.byPosition?.shape?.n).toBe(11);
    expect(t?.all.length).toBe(11);
  });

  it("falls back to pitch-replay's rule when the line-up lists no positions", () => {
    const t = teamFrame([p(-50, 0, null), ...outfield.map((o) => ({ ...o, keeper: null }))], "away", 1, pitch, true);
    expect([t?.keeperRule, t?.keeperExcluded, t?.byPosition]).toEqual(["position", true, null]);
  });
});

describe("speed matches pitch-replay's smoothed_speed", () => {
  for (const track of fixture.speed) {
    it(`track ${track.track_id}`, () => {
      const at = (f: number) => {
        const x = track.x[f];
        const y = track.y[f];
        return x == null || y == null ? null : { x, y, observed: track.observed[f] === true };
      };
      track.speed.forEach((expected, f) => {
        const ours = centredSpeed(at, () => true, f, fixture.fps);
        if (expected === null) expect(ours).toBeNull();
        else expect(ours).toBeCloseTo(expected, 9);
      });
    });
  }

  it("treats a jump faster than 12 m/s as a tracking error, not a run", () => {
    const at = (f: number) => ({ x: f * 1.0, y: 0, observed: true }); // 25 m/s
    expect(centredSpeed(at, () => true, 20, 25)).toBeNull();
    expect(MAX_SPEED_MPS).toBe(12);
  });
});
