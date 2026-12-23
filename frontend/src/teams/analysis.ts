import type { TeamAnalysis, TeamGroup, TeamMatch } from "../api/types";

const WORDS = { win: ["win", "wins"], draw: ["draw", "draws"], loss: ["loss", "losses"] } as const;
export const RESULTS = ["win", "draw", "loss"] as const;

export function count(n: number, result: keyof typeof WORDS): string {
  return `${n} ${WORDS[result][n === 1 ? 0 : 1]}`;
}

/** "Five matches · 3 wins, 2 losses · goals 9–4" */
export function record(team: TeamAnalysis): string {
  const results = RESULTS.filter((r) => team.groups[r]).map((r) => count(team.groups[r]!.matches, r));
  const sum = (key: "goals_for" | "goals_against") => team.matches.reduce((a, m) => a + m[key], 0);
  return `${team.matches.length} matches · ${results.join(", ")} · goals ${sum("goals_for")}–${sum("goals_against")}`;
}

export function format(value: number | null | undefined, unit: "%" | "m" | "km" | ""): string {
  if (value === null || value === undefined) return "–";
  if (unit === "%") return `${Math.round(value * 100)}%`;
  if (unit === "") return Number.isInteger(value) ? String(value) : value.toFixed(1);
  return `${value.toFixed(1)} ${unit}`;
}

/**
 * The page's one finding: possession in losses against wins. Null when there is
 * nothing to compare, or the two are within three points (inside our error).
 */
export function headline(team: TeamAnalysis): { title: string; lines: string[] } | null {
  const { win, loss } = team.groups;
  if (!win || !loss || win.possession === null || loss.possession === null) return null;
  const gap = loss.possession - win.possession;
  if (Math.abs(gap) < 0.03) return null;
  const short = team.name.split(" ")[0];
  const pair = (key: keyof TeamGroup) =>
    `${format(loss[key], "%")} in the ${count(loss.matches, "loss")} and ${format(win[key], "%")} in the ${count(win.matches, "win")}`;

  const lines = [`Our estimate: ${pair("possession")}.`];
  if (win.possession_published !== null && loss.possession_published !== null) {
    lines.push(`Published figures: ${pair("possession_published")}.`);
  }
  if (win.possession_level !== null && loss.possession_level !== null) {
    const level = loss.possession_level - win.possession_level;
    const stays = Math.abs(level) >= 0.03 && Math.sign(level) === Math.sign(gap);
    lines.push(
      (stays
        ? "Chasing the game does not explain all of it: while the score was level it was "
        : "It may come from the score: while the score was level it was ") + `${pair("possession_level")}.`,
    );
  }
  lines.push(`${team.matches.length} matches are too few to say this causes anything.`);
  const more = gap > 0 ? "more" : "less";
  return { title: `${short} had ${more} of the ball in the matches they lost`, lines };
}

export const METRICS = [
  { id: "possession", label: "Possession", unit: "%" },
  { id: "shots", label: "Shots", unit: "" },
  { id: "distance_km", label: "Distance", unit: "km" },
  { id: "width_with_ball", label: "Width with ball", unit: "m" },
  { id: "line_without_ball", label: "Line without ball", unit: "m" },
] as const;

export type Metric = (typeof METRICS)[number];

/** Bars start at zero; possession is out of 100 %, the rest out of the largest match. */
export function barWidth(match: TeamMatch, metric: Metric, matches: TeamMatch[]): number {
  const value = match[metric.id];
  if (value === null) return 0;
  const max = metric.id === "possession" ? 1 : Math.max(...matches.map((m) => m[metric.id] ?? 0));
  return max ? value / max : 0;
}
