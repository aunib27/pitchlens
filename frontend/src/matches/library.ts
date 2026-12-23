import type { MatchSummary } from "../api/types";

export interface Group {
  competition: string;
  matches: MatchSummary[];
}

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

/**
 * "24 Jan 2023" from an ISO kickoff time. The date part is read as published
 * (the venue's local date), not converted to the viewer's time zone, so a
 * late kickoff never shows as the next day.
 */
export function formatDate(iso: string | null | undefined): string | null {
  const m = iso?.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!m) return null;
  const month = MONTHS[Number(m[2]) - 1];
  return month ? `${Number(m[3])} ${month} ${m[1]}` : null;
}

export function formatMinutes(seconds: number): string {
  return `${Math.round(seconds / 60)} min`;
}

/** Score line, or null when the provider did not publish one. */
export function scoreLine(match: Pick<MatchSummary, "score">): string | null {
  return match.score ? `${match.score.home}–${match.score.away}` : null;
}

/** Second line of a match card: what is known, and honesty about what is not. */
export function details(match: MatchSummary): string {
  const parts: string[] = [];
  if (match.matchday != null) parts.push(`Matchday ${match.matchday}`);
  const date = formatDate(match.date);
  if (date) parts.push(date);
  if (parts.length === 0) {
    parts.push(
      match.provider === "synthetic"
        ? "Generated demo match"
        : match.provider === "metrica"
          ? match.score
            ? "Anonymised teams, no date published"
            : "Anonymised: teams, date and score not published"
          : "No date published",
    );
  }
  parts.push(formatMinutes(match.duration_s));
  return parts.join(" · ");
}

/** Lower case, accents removed: "Köln" matches "koln". */
export function fold(text: string): string {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
}

export function filterMatches(
  matches: MatchSummary[],
  query: string,
): MatchSummary[] {
  const words = fold(query).split(/\s+/).filter(Boolean);
  if (words.length === 0) return matches;
  return matches.filter((m) => {
    const haystack = fold(
      [m.title, m.home.name, m.away.name, m.competition].join(" "),
    );
    return words.every((w) => haystack.includes(w));
  });
}

/** "2. Bundesliga 2022/23" -> [2, "bundesliga 2022/23"]: a leading "N." is a division. */
export function competitionKey(name: string): [number, string] {
  const m = name.match(/^(\d+)\.\s*(.*)$/);
  return m ? [Number(m[1]), fold(m[2] ?? "")] : [1, fold(name)];
}

/**
 * Competitions with dated matches first (top division first, then by name),
 * then undated sample data, then the demo. Inside a group: by date, then title.
 */
export function groupByCompetition(matches: MatchSummary[]): Group[] {
  const groups = new Map<string, MatchSummary[]>();
  for (const m of matches)
    groups.set(m.competition, [...(groups.get(m.competition) ?? []), m]);
  const rank = (list: MatchSummary[]) =>
    list.every((m) => m.provider === "synthetic")
      ? 2
      : list.some((m) => m.date)
        ? 0
        : 1;
  return [...groups.entries()]
    .map(([competition, list]) => ({
      competition,
      matches: [...list].sort(
        (a, b) =>
          (a.date ?? "\uffff").localeCompare(b.date ?? "\uffff") ||
          a.title.localeCompare(b.title),
      ),
    }))
    .sort((a, b) => {
      const [tierA, nameA] = competitionKey(a.competition);
      const [tierB, nameB] = competitionKey(b.competition);
      return (
        rank(a.matches) - rank(b.matches) ||
        nameA.localeCompare(nameB) ||
        tierA - tierB
      );
    });
}

/** The match the home page offers first: a top-division match with a score, else the first listed. */
export function featuredMatch(matches: MatchSummary[]): MatchSummary | null {
  const groups = groupByCompetition(matches);
  return groups.flatMap((g) => g.matches).find((m) => m.score && m.date) ?? groups[0]?.matches[0] ?? null;
}
