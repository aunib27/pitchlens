import type { MatchMeta, Series } from "../api/types";
import { defensiveLine, hull, keeperExcluded, type Line, type Point, type Shape, shape, type Sign } from "./shape";

export type Side = "home" | "away";

export interface TeamFrame {
  side: Side;
  present: number; // players on the pitch: measured now, or measured moments ago
  measured: number; // of them, measured in this frame (not carried forward)
  /** How the keeper was found: the provider's line-up, or pitch-replay's position rule. */
  keeperRule: "lineup" | "position";
  keeperExcluded: boolean;
  shape: Shape | null;
  hull: Point[];
  line: Line | null;
  /** pitch-replay's own result (position rule), when the line-up rule was used. */
  byPosition: { shape: Shape | null; line: Line | null } | null;
  /** Measured players of the team, keeper included: for the offside line. */
  all: Point[];
  /** Measured outfield players under the rule used: for the three lines. */
  outfield: Point[];
}

/** One player in one frame, as the viewer has it. */
export interface Placed {
  side: Side;
  x: number;
  y: number;
  observed: boolean;
  /** Not measured now but measured moments ago: a dropout, not a player who has left. */
  recent?: boolean;
  /** From the line-up: true / false, or null/undefined when the provider lists no positions. */
  keeper?: boolean | null;
}

/** An unmeasured player counts as on the pitch if measured this recently. */
export const RECENT_S = 2;

/** Direction a side attacks in the period containing this frame. */
export function signAt(meta: Pick<MatchMeta, "periods">, frame: number, side: Side): Sign {
  const period = meta.periods.find((p) => frame >= p.start_frame && frame < p.end_frame);
  if (!period?.home_attacks) return null;
  const home = period.home_attacks === "right" ? 1 : -1;
  return side === "home" ? home : home === 1 ? -1 : 1;
}

/**
 * The shape of one team in one frame: measured positions only, nothing in a
 * frame pitch-replay marks as not usable. The keeper is the one the provider's
 * line-up names, wherever he stands; with no line-up positions, pitch-replay's
 * rule (the deepest player, inside his box, 3 m behind the next) decides.
 */
export function teamFrame(
  players: Placed[],
  side: Side,
  sign: Sign,
  pitch: { length: number; width: number },
  usable: boolean,
): TeamFrame | null {
  if (!usable) return null;
  const team = players.filter((p) => p.side === side);
  const measured: Point[] = team.filter((p) => p.observed).map((p) => [p.x, p.y]);
  // pitch-replay carries a player's last position forever, so a substitute
  // who left in the 60th minute is still "there", unmeasured. Only a recent
  // dropout counts as a player missing from the shape.
  const present = team.filter((p) => p.observed || p.recent).length;
  const points = keeperExcluded(measured, sign, pitch);
  const lineup = team.some((p) => p.keeper === true || p.keeper === false);
  if (!lineup) {
    return {
      side,
      present,
      measured: measured.length,
      keeperRule: "position",
      keeperExcluded: points.length < measured.length,
      shape: shape(points),
      hull: points.length >= 4 ? hull(points) : [],
      line: defensiveLine(points, sign, pitch),
      byPosition: null,
      all: measured,
      outfield: points,
    };
  }
  const outfield: Point[] = team.filter((p) => p.observed && p.keeper !== true).map((p) => [p.x, p.y]);
  return {
    side,
    present,
    measured: measured.length,
    keeperRule: "lineup",
    keeperExcluded: outfield.length < measured.length,
    shape: shape(outfield),
    hull: outfield.length >= 4 ? hull(outfield) : [],
    line: defensiveLine(outfield, sign, pitch),
    byPosition: { shape: shape(points), line: defensiveLine(points, sign, pitch) },
    all: measured,
    outfield,
  };
}

// ------------------------------------------------------------ match context

export type Phase = "in" | "out";
export type Metric = "width" | "length" | "area" | "line";
export type PhaseMedians = Record<Phase, Record<Metric, number | null>>;

function median(values: number[]): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = sorted.length >> 1;
  return sorted.length % 2 ? (sorted[mid] as number) : ((sorted[mid - 1] as number) + (sorted[mid] as number)) / 2;
}

/**
 * The team's own match medians, split by whether it had the ball (pitch-
 * replay's possession: the nearest player within 2.5 m of the ball). Samples
 * where nobody had the ball count for neither phase.
 */
export function phaseMedians(series: Series, side: Side): PhaseMedians {
  const other: Side = side === "home" ? "away" : "home";
  const out = {} as PhaseMedians;
  for (const phase of ["in", "out"] as const) {
    const owner = phase === "in" ? side : other;
    out[phase] = {} as Record<Metric, number | null>;
    for (const metric of ["width", "length", "area", "line"] as const) {
      const values = series[`${side}_${metric}`];
      const picked: number[] = [];
      series.possession.forEach((who, i) => {
        const v = values[i];
        if (who === owner && v != null) picked.push(v);
      });
      out[phase][metric] = median(picked);
    }
  }
  return out;
}

/** Which phase a side is in at a frame, from the frame's ball owner; null if nobody has the ball. */
export function phaseAt(ownerSide: Side | null, side: Side): Phase | null {
  if (ownerSide === null) return null;
  return ownerSide === side ? "in" : "out";
}
