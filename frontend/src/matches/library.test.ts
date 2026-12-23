import { describe, expect, it } from "vitest";
import type { MatchSummary } from "../api/types";
import {
  competitionKey,
  details,
  filterMatches,
  fold,
  formatDate,
  groupByCompetition,
  scoreLine,
} from "./library";

function match(over: Partial<MatchSummary>): MatchSummary {
  return {
    id: "m",
    title: "Home vs Away",
    competition: "Test",
    licence: "CC BY 4.0",
    attribution: "",
    source_url: null,
    provider: "sportec",
    date: null,
    matchday: null,
    score: null,
    duration_s: 5760,
    home: { name: "Home", colour: "#E63946" },
    away: { name: "Away", colour: "#2A6FDB" },
    ...over,
  };
}

const koeln = match({
  id: "dfl-1",
  title: "1. FC Köln vs FC Bayern München",
  competition: "Bundesliga 2022/23",
  date: "2023-01-24T20:30:00+01:00",
  matchday: 17,
  score: { home: 1, away: 1 },
  home: { name: "1. FC Köln", colour: "#E63946" },
  away: { name: "FC Bayern München", colour: "#2A6FDB" },
});
const earlier = match({
  id: "dfl-2",
  title: "VfL Bochum vs Bayer 04 Leverkusen",
  competition: "Bundesliga 2022/23",
  date: "2022-10-01T15:30:00+02:00",
});
const second = match({
  id: "dfl-3",
  competition: "2. Bundesliga 2022/23",
  date: "2022-11-05T13:00:00+01:00",
});
const metrica = match({
  id: "metrica-2",
  title: "Metrica sample match 2",
  competition: "Metrica Sports sample data",
  provider: "metrica",
});
const demo = match({
  id: "synthetic-demo",
  title: "Synthetic demo",
  competition: "Demo",
  provider: "synthetic",
  duration_s: 60,
});

describe("formatting", () => {
  it("reads the venue's date without converting time zones", () => {
    expect(formatDate("2023-01-24T23:30:00-05:00")).toBe("24 Jan 2023");
    expect(formatDate(null)).toBeNull();
    expect(formatDate("not a date")).toBeNull();
  });

  it("shows a score only when one was published", () => {
    expect(scoreLine(koeln)).toBe("1–1");
    expect(scoreLine(metrica)).toBeNull();
  });

  it("treats fields missing from older data like unpublished ones", () => {
    const old = match({ title: "Old format" });
    delete old.date;
    delete old.score;
    delete old.matchday;
    delete old.provider;
    // Teams are known here, so this must not claim the match is anonymised.
    expect(details(old)).toBe("No date published · 96 min");
    expect(scoreLine(old)).toBeNull();
  });

  it("is honest about what the provider did not publish", () => {
    expect(details(koeln)).toBe("Matchday 17 · 24 Jan 2023 · 96 min");
    expect(details(metrica)).toBe(
      "Anonymised: teams, date and score not published · 96 min",
    );
    // Metrica match 3 publishes a score, so do not say it is missing.
    expect(details({ ...metrica, score: { home: 0, away: 2 } })).toBe(
      "Anonymised teams, no date published · 96 min",
    );
    expect(details(demo)).toBe("Generated demo match · 1 min");
  });
});

describe("search", () => {
  const all = [koeln, earlier, second, metrica, demo];

  it("ignores accents and case", () => {
    expect(fold("Köln")).toBe("koln");
    expect(filterMatches(all, "koln").map((m) => m.id)).toEqual(["dfl-1"]);
    expect(filterMatches(all, "MÜNCHEN").map((m) => m.id)).toEqual(["dfl-1"]);
  });

  it("needs every word to match, across teams and competition", () => {
    expect(
      filterMatches(all, "bundesliga leverkusen").map((m) => m.id),
    ).toEqual(["dfl-2"]);
    expect(filterMatches(all, "   ")).toHaveLength(5);
    expect(filterMatches(all, "barcelona")).toEqual([]);
  });
});

describe("grouping", () => {
  it("reads a leading number as the division", () => {
    expect(competitionKey("2. Bundesliga 2022/23")).toEqual([
      2,
      "bundesliga 2022/23",
    ]);
    expect(competitionKey("Bundesliga 2022/23")).toEqual([
      1,
      "bundesliga 2022/23",
    ]);
  });

  it("puts dated competitions first, sample data next, the demo last", () => {
    const groups = groupByCompetition([demo, metrica, second, koeln, earlier]);
    expect(groups.map((g) => g.competition)).toEqual([
      "Bundesliga 2022/23",
      "2. Bundesliga 2022/23",
      "Metrica Sports sample data",
      "Demo",
    ]);
    expect(groups[0]?.matches.map((m) => m.id)).toEqual(["dfl-2", "dfl-1"]); // by date
  });
});
