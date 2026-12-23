import { useState } from "react";
import type { MatchMeta } from "../api/types";
import {
  KIND_LABEL,
  LEAD_IN_S,
  jumpSeconds,
  type Moment,
  type MomentKind,
  scoreAfter,
} from "../matches/moments";

const CARD_COLOUR: Partial<Record<MomentKind, string>> = {
  yellow: "#F4D03F",
  second_yellow: "#F39C12",
  red: "#E74C3C",
};

function isGoal(m: Moment) {
  return m.kind === "goal" || m.kind === "own_goal";
}

/** Markers above the possession strip: goals tall, shots short, cards as cards. */
export function MomentMarkers({
  list,
  meta,
  onJump,
}: {
  list: Moment[];
  meta: MatchMeta;
  onJump: (seconds: number) => void;
}) {
  if (list.length === 0) return null;
  const n = meta.n_frames || 1;
  return (
    <div
      className="moment-markers"
      aria-label="Goals, shots and cards on the timeline"
    >
      {list
        .filter((m) => m.kind !== "substitution")
        .map((m) => {
          const colour =
            CARD_COLOUR[m.kind] ??
            (m.team === "home"
              ? meta.home.colour
              : m.team === "away"
                ? meta.away.colour
                : "#9AA9AE");
          const label = `${m.minute} ${KIND_LABEL[m.kind]}${m.who ? `, ${m.who}` : ""}`;
          return (
            <button
              key={m.index}
              className={`marker marker-${isGoal(m) ? "goal" : m.kind === "shot" ? "shot" : "card"}`}
              style={{ left: `${(m.frame / n) * 100}%`, background: colour }}
              title={label}
              aria-label={label}
              onClick={() => onJump(jumpSeconds(m, meta))}
            />
          );
        })}
    </div>
  );
}

type Filter = "goals" | "shots" | "cards";

/** The match as a list of moments; click one to watch it from just before. */
export function MomentList({
  list,
  meta,
  available,
  onJump,
}: {
  list: Moment[];
  meta: MatchMeta;
  available: boolean;
  onJump: (seconds: number) => void;
}) {
  const [filter, setFilter] = useState<Filter>("goals");
  if (!available) {
    return (
      <p className="moments-empty">
        No event data for this match: goals and shots cannot be listed.
      </p>
    );
  }
  const scores = scoreAfter(list);
  const shown = list.filter((m) =>
    filter === "goals"
      ? isGoal(m)
      : filter === "shots"
        ? m.kind === "shot" || isGoal(m)
        : CARD_COLOUR[m.kind],
  );
  const team = (side: Moment["team"]) =>
    side === "home" ? meta.home : side === "away" ? meta.away : null;
  return (
    <section className="moments" aria-label="Moments">
      <div className="moments-head">
        <h2>Moments</h2>
        <div className="chips" role="group" aria-label="Show">
          {(["goals", "shots", "cards"] as const).map((f) => (
            <button
              key={f}
              className={f === filter ? "chip on" : "chip"}
              aria-pressed={f === filter}
              onClick={() => setFilter(f)}
            >
              {f}
            </button>
          ))}
        </div>
      </div>
      {shown.length === 0 ? (
        <p className="moments-empty">None in this match.</p>
      ) : (
        <ol className="moment-list">
          {shown.map((m) => {
            const side = team(m.team);
            const score = scores.get(m.index);
            return (
              <li key={m.index}>
                <button onClick={() => onJump(jumpSeconds(m, meta))}>
                  <span className="minute">{m.minute}</span>
                  <span
                    className="dot"
                    style={{
                      background:
                        CARD_COLOUR[m.kind] ?? side?.colour ?? "#9AA9AE",
                    }}
                  />
                  <span className="what">
                    {KIND_LABEL[m.kind]}
                    {m.who && <span className="who"> · {m.who}</span>}
                    {side && <span className="side"> ({side.name})</span>}
                  </span>
                  {score && (
                    <span className="running">
                      {score[0]}–{score[1]}
                    </span>
                  )}
                </button>
              </li>
            );
          })}
        </ol>
      )}
      <p className="moments-note">
        Events are tagged by hand from video; a jump starts {LEAD_IN_S} s before
        the moment.
      </p>
    </section>
  );
}
