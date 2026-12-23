import { useMemo } from "react";
import type { MatchMeta, Series } from "../api/types";
import { type Metric, type Phase, phaseAt, phaseMedians, type Side, type TeamFrame } from "../overlays/team";

const METRICS: { key: Metric; label: string; unit: string; digits: number }[] = [
  { key: "width", label: "Width", unit: "m", digits: 0 },
  { key: "length", label: "Length", unit: "m", digits: 0 },
  { key: "area", label: "Area", unit: "m²", digits: 0 },
  { key: "line", label: "Line height", unit: "m", digits: 0 },
];

const PHASE_LABEL: Record<Phase, string> = { in: "with the ball", out: "without the ball" };

function now(team: TeamFrame, metric: Metric): number | null {
  if (metric === "line") return team.line?.height ?? null;
  return team.shape ? team.shape[metric] : null;
}

function fmt(v: number | null, digits: number, unit: string): string {
  if (v == null) return "–";
  return `${v.toLocaleString("en", { maximumFractionDigits: digits })} ${unit}`;
}

/**
 * The shape drawn on the pitch, in numbers, next to the team's own match
 * medians with and without the ball: a width means little without knowing
 * whether the team is attacking or defending.
 */
export function ShapeReadout({
  meta,
  series,
  teams,
  owner,
}: {
  meta: MatchMeta;
  series: Series | null;
  teams: Record<Side, TeamFrame | null>;
  owner: Side | null;
}) {
  const medians = useMemo(
    () => (series ? { home: phaseMedians(series, "home"), away: phaseMedians(series, "away") } : null),
    [series],
  );
  return (
    <section className="shape-readout" aria-label="Team shape">
      {(["home", "away"] as const).map((side) => {
        const team = teams[side];
        const info = side === "home" ? meta.home : meta.away;
        const phase = phaseAt(owner, side);
        return (
          <div className="shape-team" key={side}>
            <div className="shape-head">
              <span className="dot" style={{ background: info.colour }} />
              <strong>{info.name}</strong>
              <span className="phase">{phase ? PHASE_LABEL[phase] : "ball not held"}</span>
              {team && (
                <span className={team.measured < team.present ? "measured partial" : "measured"}>
                  {team.measured}/{team.present} measured
                  {!team.keeperExcluded && team.shape && " · no keeper in his box: all counted"}
                </span>
              )}
            </div>
            {!team ? (
              <p className="shape-none">Not measured here (pitch-replay marks this moment as unusable).</p>
            ) : !team.shape ? (
              <p className="shape-none">Fewer than 4 players measured: no shape.</p>
            ) : (
              <dl className="shape-metrics">
                {METRICS.map(({ key, label, unit, digits }) => {
                  const m = medians?.[side];
                  return (
                    <div key={key}>
                      <dt>{label}</dt>
                      <dd>
                        <span className="now">{fmt(now(team, key), digits, unit)}</span>
                        {m && (
                          <span className="context">
                            <span className={phase === "in" ? "current" : undefined}>
                              {fmt(m.in[key], digits, unit)} with ball
                            </span>
                            <span className={phase === "out" ? "current" : undefined}>
                              {fmt(m.out[key], digits, unit)} without
                            </span>
                          </span>
                        )}
                      </dd>
                    </div>
                  );
                })}
              </dl>
            )}
          </div>
        );
      })}
      <p className="shape-note">
        Grey: this team&apos;s match medians with and without the ball. As pitch-replay measures it: measured players
        only, the goalkeeper left out when the direction of play is known. Line height: the deepest outfield player, in
        metres from his own goal line. Dashed outline: some players were not measured in this frame.
      </p>
    </section>
  );
}
