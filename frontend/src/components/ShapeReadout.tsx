import { useMemo } from "react";
import type { MatchMeta, Series } from "../api/types";
import type { OffsideLine, TeamLines } from "../overlays/lines";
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
  lines,
  show,
}: {
  meta: MatchMeta;
  series: Series | null;
  teams: Record<Side, TeamFrame | null>;
  owner: Side | null;
  lines: Record<Side, { lines: TeamLines | null; offside: OffsideLine | null }>;
  show: { shape: boolean; lines: boolean };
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
                  {team.keeperRule === "lineup"
                    ? team.keeperExcluded
                      ? " · keeper from the line-up"
                      : " · keeper not measured"
                    : !team.keeperExcluded && team.shape && " · no keeper in his box: all counted"}
                </span>
              )}
            </div>
            {show.lines && team && <LinesRow found={lines[side]} />}
            {!show.shape ? null : !team ? (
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
                <ByPosition team={team} />
              </dl>
            )}
          </div>
        );
      })}
      {show.lines && (
        <p className="shape-note">
          Lines: outfield players split at the two widest gaps in their depth, shown only when those gaps are clear;
          gaps are between the lines&apos; average depths. Offside line: the defending team&apos;s second-last player
          (keeper included) or the ball, never past halfway, drawn for the team without the ball. A position on the
          pitch, not an offside decision, and only when every player of that team is measured.
        </p>
      )}
      <p className="shape-note">
        Grey: this team&apos;s match medians with and without the ball. Measured players only. The goalkeeper is the one
        the line-up names (DFL, Metrica match 3); without line-up positions, pitch-replay&apos;s rule finds him (the
        deepest player, in his box, 3 m behind the next). Line height: the deepest outfield player, in metres from his
        own goal line. Dashed outline: some players were not measured in this frame.
      </p>
    </section>
  );
}

/** Where pitch-replay's position rule for the keeper gives a different shape. */
function ByPosition({ team }: { team: TeamFrame }) {
  const other = team.byPosition;
  if (!other || !team.shape) return null;
  const width = other.shape?.width ?? null;
  const length = other.shape?.length ?? null;
  const line = other.line?.height ?? null;
  const same = width === team.shape.width && length === team.shape.length && line === (team.line?.height ?? null);
  if (same) return null;
  const f = (v: number | null) => (v == null ? "–" : `${v.toFixed(0)} m`);
  return (
    <div className="by-position">
      <dt>pitch-replay</dt>
      <dd>
        keeper by position (counted as outfield here): width {f(width)} · length {f(length)} · line {f(line)}
      </dd>
    </div>
  );
}

function LinesRow({ found }: { found: { lines: TeamLines | null; offside: OffsideLine | null } }) {
  const { lines, offside } = found;
  return (
    <dl className="shape-metrics lines-row">
      <div>
        <dt>Lines now</dt>
        <dd>
          {lines ? (
            <>
              <span className="now">{lines.sizes.join(" · ")}</span>
              <span className="context">
                gaps {lines.gaps[0].toFixed(0)} m and {lines.gaps[1].toFixed(0)} m
              </span>
            </>
          ) : (
            <span className="context">no three clear lines</span>
          )}
        </dd>
      </div>
      <div>
        <dt>Offside line</dt>
        <dd>
          {offside ? (
            <>
              <span className="now">{offside.height.toFixed(0)} m</span>
              <span className="context">
                {offside.by === "ball" ? "at the ball" : offside.by === "halfway" ? "at halfway" : "second-last player"}
              </span>
            </>
          ) : (
            <span className="context">not all players measured</span>
          )}
        </dd>
      </div>
    </dl>
  );
}
