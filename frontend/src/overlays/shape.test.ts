import { describe, expect, it } from "vitest";
import fixture from "./shape-fixture.json";
import { defensiveLine, hull, keeperExcluded, type Point, shape, type Sign } from "./shape";

// Each case: pitch-replay's results on the positions exactly as served.
// Written by backend/tests/test_shape_fixture.py, which fails when stale.
interface Case {
  name: string;
  points: Point[];
  sign: Sign;
  kept: number;
  keeper_excluded: boolean;
  width: number | null;
  length: number | null;
  area: number | null;
  line_x: number | null;
  line_height: number | null;
  hull: Point[];
}

const cases = fixture.cases as unknown as Case[];
const close = (a: number | null | undefined, b: number | null, tol = 1e-4) =>
  b === null ? a == null : a != null && Math.abs(a - b) <= tol * Math.max(1, Math.abs(b));

describe("matches pitch-replay on every fixture case", () => {
  it("has the cases", () => expect(cases.length).toBeGreaterThan(30));
  for (const c of cases) {
    it(c.name, () => {
      const team = keeperExcluded(c.points, c.sign, fixture.pitch);
      expect(team.length).toBe(c.kept);
      const s = shape(team);
      expect(close(s?.width, c.width)).toBe(true);
      expect(close(s?.length, c.length)).toBe(true);
      expect(close(s?.area, c.area)).toBe(true);
      const line = defensiveLine(team, c.sign, fixture.pitch);
      expect(close(line?.x, c.line_x)).toBe(true);
      expect(close(line?.height, c.line_height)).toBe(true);
      const h = team.length >= 4 ? hull(team) : [];
      expect(h.length).toBe(c.hull.length);
      h.forEach((p, k) => {
        expect(close(p[0], (c.hull[k] as Point)[0])).toBe(true);
        expect(close(p[1], (c.hull[k] as Point)[1])).toBe(true);
      });
    });
  }
});
