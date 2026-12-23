import { describe, expect, it } from "vitest";
import type { TeamAnalysis, TeamGroup, TeamMatch } from "../api/types";
import { barWidth, format, headline, METRICS, record } from "./analysis";

const group = (over: Partial<TeamGroup>) =>
  ({
    matches: 2,
    possession: null,
    possession_published: null,
    possession_level: null,
    ...over,
  }) as TeamGroup;

const team = (win: Partial<TeamGroup>, loss: Partial<TeamGroup>) =>
  ({
    name: "Fortuna Düsseldorf",
    matches: [
      { goals_for: 4, goals_against: 0 },
      { goals_for: 0, goals_against: 1 },
    ],
    groups: { win: group({ matches: 1, ...win }), loss: group({ matches: 1, ...loss }) },
  }) as unknown as TeamAnalysis;

describe("record", () => {
  it("counts results and goals", () => {
    expect(record(team({}, {}))).toBe("2 matches · 1 win, 1 loss · goals 4–1");
  });
});

describe("headline", () => {
  it("says more of the ball in losses, and whether it holds at a level score", () => {
    const found = headline(
      team({ possession: 0.49, possession_level: 0.52 }, { possession: 0.61, possession_level: 0.61 }),
    )!;
    expect(found.title).toBe("Fortuna had more of the ball in the matches they lost");
    expect(found.lines[0]).toBe("Our estimate: 61% in the 1 loss and 49% in the 1 win.");
    expect(found.lines[1]).toMatch(/^Chasing the game does not explain all of it/);
  });

  it("blames the score when the gap closes at level", () => {
    const found = headline(
      team({ possession: 0.45, possession_level: 0.5 }, { possession: 0.6, possession_level: 0.5 }),
    )!;
    expect(found.lines[1]).toMatch(/^It may come from the score/);
  });

  it("claims nothing for a gap inside our error, or without both results", () => {
    expect(headline(team({ possession: 0.5 }, { possession: 0.52 }))).toBeNull();
    expect(headline(team({ possession: null }, { possession: 0.6 }))).toBeNull();
  });
});

describe("format and bars", () => {
  it("shows unknown as a dash, never zero", () => {
    expect(format(null, "%")).toBe("–");
    expect(format(0.612, "%")).toBe("61%");
    expect(format(13, "")).toBe("13");
    expect(format(116.25, "km")).toBe("116.3 km");
  });

  it("scales from zero", () => {
    const matches = [{ shots: 10 }, { shots: 20 }, { shots: null }] as TeamMatch[];
    expect(matches.map((m) => barWidth(m, METRICS[1], matches))).toEqual([0.5, 1, 0]);
  });
});
