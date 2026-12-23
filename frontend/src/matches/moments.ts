import type { MatchEvents, MatchMeta } from "../api/types";

/** Event types the timeline and the moments list show. */
export const MOMENT_TYPES = ["shot", "card", "substitution"] as const;
/** Start a jump this long before the moment, so the build-up is visible. */
export const LEAD_IN_S = 5;

export type MomentKind =
  | "goal"
  | "own_goal"
  | "shot"
  | "yellow"
  | "second_yellow"
  | "red"
  | "substitution";

export interface Moment {
  index: number; // into the events columns
  frame: number;
  period: number;
  kind: MomentKind;
  team: "home" | "away" | null;
  minute: string; // as a football clock reads: 12', 45+2'
  who: string | null; // player name, else shirt number; null when unknown
  x: number | null;
  y: number | null;
  endX: number | null;
  endY: number | null;
}

// Minutes before each period starts, and each period's regular length.
const PERIOD_CLOCK: Record<number, [number, number]> = {
  1: [0, 45],
  2: [45, 45],
  3: [90, 15],
  4: [105, 15],
};

/** The minute a football clock shows at a clip frame: 1' is the first minute. */
export function footballMinute(
  frame: number,
  meta: Pick<MatchMeta, "periods" | "fps">,
): string {
  const period = meta.periods.find(
    (p) => frame >= p.start_frame && frame < p.end_frame,
  );
  if (!period) return "";
  const elapsed = (frame - period.start_frame) / meta.fps / 60;
  const clock = PERIOD_CLOCK[period.id];
  if (!clock) return `${Math.floor(elapsed) + 1}'`; // a shoot-out or unknown period
  const [before, length] = clock;
  const minute = Math.floor(elapsed) + 1;
  return minute > length
    ? `${before + length}+${minute - length}'`
    : `${before + minute}'`;
}

function kindOf(type: string, result: string | null): MomentKind | null {
  if (type === "shot")
    return result === "goal"
      ? "goal"
      : result === "own_goal"
        ? "own_goal"
        : "shot";
  if (type === "card") {
    if (result === "yellow" || result === "second_yellow" || result === "red")
      return result;
    return null; // a card of unknown colour: nothing honest to draw
  }
  if (type === "substitution") return "substitution";
  return null;
}

/** Player name, else shirt number, from the event or the tracks; else null. */
export function whoOf(
  events: MatchEvents,
  i: number,
  meta: Pick<MatchMeta, "tracks">,
): string | null {
  const name = events.player[i];
  if (name) return name;
  const id = events.track_id[i];
  const track = id == null ? undefined : meta.tracks.find((t) => t.id === id);
  if (track?.name) return track.name;
  if (track?.jersey != null) return `#${track.jersey}`;
  return null;
}

export function moments(
  events: MatchEvents,
  meta: Pick<MatchMeta, "periods" | "fps" | "tracks">,
): Moment[] {
  const out: Moment[] = [];
  for (let i = 0; i < events.n; i++) {
    const frame = events.frame[i];
    const type = events.type[i];
    if (frame === undefined || type === undefined) continue;
    const kind = kindOf(type, events.result[i] ?? null);
    if (!kind) continue;
    out.push({
      index: i,
      frame,
      period: events.period[i] ?? 0,
      kind,
      team: events.team[i] ?? null,
      minute: footballMinute(frame, meta),
      who: whoOf(events, i, meta),
      x: events.x[i] ?? null,
      y: events.y[i] ?? null,
      endX: events.end_x[i] ?? null,
      endY: events.end_y[i] ?? null,
    });
  }
  return out.sort((a, b) => a.frame - b.frame);
}

/** Where a jump to this moment starts: a few seconds earlier, but never in the previous period. */
export function jumpSeconds(
  m: Pick<Moment, "frame">,
  meta: Pick<MatchMeta, "periods" | "fps">,
): number {
  const period = meta.periods.find(
    (p) => m.frame >= p.start_frame && m.frame < p.end_frame,
  );
  const floor = period ? period.start_frame : 0;
  return Math.max(floor, m.frame - LEAD_IN_S * meta.fps) / meta.fps;
}

export const KIND_LABEL: Record<MomentKind, string> = {
  goal: "Goal",
  own_goal: "Own goal",
  shot: "Shot",
  yellow: "Yellow card",
  second_yellow: "Second yellow",
  red: "Red card",
  substitution: "Substitution",
};

/** Running score after each goal, as the events tell it. */
export function scoreAfter(list: Moment[]): Map<number, [number, number]> {
  let home = 0;
  let away = 0;
  const out = new Map<number, [number, number]>();
  for (const m of list) {
    if (m.kind !== "goal" && m.kind !== "own_goal") continue;
    const scorer =
      m.kind === "goal"
        ? m.team
        : m.team === "home"
          ? "away"
          : m.team === "away"
            ? "home"
            : null;
    if (scorer === "home") home++;
    else if (scorer === "away") away++;
    else continue;
    out.set(m.index, [home, away]);
  }
  return out;
}
