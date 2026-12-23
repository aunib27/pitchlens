// Football lines that go beyond pitch-replay: the offside line and the three
// lines of a team (defence, midfield, attack) with the gaps between them.
import type { Pitch, Point, Sign } from "./shape";

export interface OffsideLine {
  x: number;
  height: number; // metres from the defending team's own goal line
  by: "player" | "ball" | "halfway";
}

/**
 * Where attackers would be offside: level with the defending team's
 * second-last player (the keeper counts), or the ball if it is nearer the
 * goal, and never in the attackers' own half. A position on the pitch, not an
 * offside decision: that needs the moment of the pass and body parts.
 *
 * Only when every player of the team on the pitch is measured: with one
 * missing, the "second-last" could be the wrong player.
 */
export function offsideLine(
  defenders: Point[],
  allMeasured: boolean,
  ball: Point | null,
  sign: Sign,
  pitch: Pitch,
): OffsideLine | null {
  if (sign === null || !allMeasured || defenders.length < 2) return null;
  const depths = defenders.map((p) => sign * p[0]).sort((a, b) => a - b);
  let depth = depths[1] as number;
  let by: OffsideLine["by"] = "player";
  if (ball && sign * ball[0] < depth) {
    depth = sign * ball[0];
    by = "ball";
  }
  if (depth > 0) {
    depth = 0; // no offside in your own half: the line stops at halfway
    by = "halfway";
  }
  return { x: sign * depth, height: depth + pitch.length / 2, by };
}

export interface TeamLines {
  lines: [Point[], Point[], Point[]]; // defence, midfield, attack
  sizes: [number, number, number];
  gaps: [number, number]; // metres between the lines' mean depths: defence–midfield, midfield–attack
}

/** Fewest outfield players to talk about three lines at all. */
export const MIN_FOR_LINES = 8;
/** The two gaps that split the lines must be at least this wide (metres)... */
export const MIN_SPLIT_M = 4;
/** ...and this many times wider than any gap inside a line. */
export const SPLIT_RATIO = 1.5;

/**
 * A team's outfield players in three lines, split at the two widest gaps in
 * their depth (distance from their own goal). Only when the lines are clear:
 * a team spread evenly has no three lines, and none is drawn.
 */
export function threeLines(outfield: Point[], sign: Sign): TeamLines | null {
  if (sign === null || outfield.length < MIN_FOR_LINES) return null;
  const sorted = [...outfield].sort((a, b) => sign * a[0] - sign * b[0]);
  const depth = sorted.map((p) => sign * p[0]);
  const gaps = depth.slice(1).map((d, k) => d - (depth[k] as number));
  const order = gaps.map((_, k) => k).sort((a, b) => (gaps[b] as number) - (gaps[a] as number));
  const [g1, g2] = [order[0] as number, order[1] as number].sort((a, b) => a - b) as [number, number];
  const split = Math.min(gaps[g1] as number, gaps[g2] as number);
  const inside = gaps.filter((_, k) => k !== g1 && k !== g2);
  const widestInside = inside.length ? Math.max(...inside) : 0;
  if (split < MIN_SPLIT_M || split < SPLIT_RATIO * widestInside) return null;
  const lines: [Point[], Point[], Point[]] = [
    sorted.slice(0, g1 + 1),
    sorted.slice(g1 + 1, g2 + 1),
    sorted.slice(g2 + 1),
  ];
  const mean = (line: Point[]) => line.reduce((s, p) => s + sign * p[0], 0) / line.length;
  return {
    lines,
    sizes: [lines[0].length, lines[1].length, lines[2].length],
    gaps: [mean(lines[1]) - mean(lines[0]), mean(lines[2]) - mean(lines[1])],
  };
}
