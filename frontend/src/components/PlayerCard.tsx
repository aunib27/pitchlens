import { useEffect, useRef } from "react";
import type { MatchMeta, PlayerStats } from "../api/types";
import { distanceCoverage, heatShares, per90, playerName } from "../matches/players";
import { drawPitch } from "../pitch/draw";
import { fitPitch } from "../pitch/geometry";

/** Cells below this share of the busiest cell are left blank. */
const MIN_HEAT = 0.03;

/** A peak this much above the speed held for a second is not a run. */
const JUMP_MPS = 1.5;

const fmt = (v: number, digits = 1) =>
  v.toLocaleString("en", { minimumFractionDigits: digits, maximumFractionDigits: digits });

/** Where the player was, with his team attacking to the right. */
export function Heatmap({ meta, stats, colour }: { meta: MatchMeta; stats: PlayerStats; colour: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const dpr = window.devicePixelRatio || 1;
    const { width, height } = canvas.getBoundingClientRect();
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    const g = fitPitch(canvas.width, canvas.height, meta.pitch.length, meta.pitch.width, 6 * dpr);
    drawPitch(ctx, g, meta.pitch.length, meta.pitch.width);
    const shares = heatShares(stats.heatmap);
    const rows = shares.length;
    const cols = shares[0]?.length ?? 0;
    const cw = (meta.pitch.length / cols) * g.scale;
    const ch = (meta.pitch.width / rows) * g.scale;
    const x0 = g.cx - (meta.pitch.length / 2) * g.scale;
    const y0 = g.cy - (meta.pitch.width / 2) * g.scale;
    const n = parseInt(colour.slice(1), 16);
    const rgb = `${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}`;
    shares.forEach((row, r) =>
      row.forEach((v, c) => {
        if (v < MIN_HEAT) return; // a few stray frames say nothing about where he played
        ctx.fillStyle = `rgba(${rgb}, ${0.15 + 0.75 * Math.sqrt(v)})`;
        ctx.fillRect(x0 + c * cw, y0 + r * ch, cw + 0.5, ch + 0.5);
      }),
    );
  }, [meta, stats, colour]);
  return (
    <figure className="heatmap">
      <canvas ref={ref} aria-label="Where he was, his team attacking to the right" />
      <figcaption>Where he was · attacking →</figcaption>
    </figure>
  );
}

/** One player's match, opened by clicking him: the numbers and how much of each was measured. */
export function PlayerCard({
  meta,
  id,
  stats,
  available,
  speed,
  onClear,
}: {
  meta: MatchMeta;
  id: number;
  stats: PlayerStats | undefined;
  available: boolean;
  speed: number | null;
  onClear: () => void;
}) {
  const track = meta.tracks.find((t) => t.id === id);
  if (!track) return null;
  const team = track.role === "home" ? meta.home : track.role === "away" ? meta.away : null;
  const colour = team?.colour ?? "#9AA9AE";
  const coverage = stats ? distanceCoverage(stats) : 0;
  const p90 = stats ? per90(stats) : null;
  return (
    <section className="player-card" aria-label="Player">
      <header>
        <span className="dot" style={{ background: colour }} />
        <strong>{playerName(meta, id)}</strong>
        {track.jersey != null && track.name && <span className="muted">#{track.jersey}</span>}
        {team && <span className="muted">{team.name}</span>}
        {track.goalkeeper && <span className="badge">goalkeeper</span>}
        <span className="speed-now">now {speed == null ? "–" : `${fmt(speed)} m/s`}</span>
        <button onClick={onClear} aria-label="Close player card">
          ×
        </button>
      </header>
      {!available ? (
        <p className="muted">Player numbers are not built for this match yet.</p>
      ) : !stats ? (
        <p className="muted">This player was never measured.</p>
      ) : (
        <div className="player-body">
          <dl className="player-stats">
            <div>
              <dt>On the pitch</dt>
              <dd>
                {fmt(stats.on_s / 60, 0)} min
                <span className="muted">
                  {" "}
                  · {Math.round((stats.measured_s / Math.max(1, stats.on_s)) * 100)}% measured
                </span>
              </dd>
            </div>
            <div>
              <dt>Distance</dt>
              <dd>
                {fmt(stats.distance_m / 1000, 2)} km
                {p90 != null && <span className="muted"> · {fmt(p90 / 1000, 1)} km per 90</span>}
                {meta.provider === "sportec" && (
                  <span className="muted"> · about 2–3% above the official figure (checked on 2 matches)</span>
                )}
                {coverage < 0.98 && (
                  <span className="warn">
                    {" "}
                    · counts {Math.round(coverage * 100)}% of his time: the real total is higher
                  </span>
                )}
              </dd>
            </div>
            <div>
              <dt>Top speed</dt>
              <dd>
                {stats.top_speed_mps == null ? (
                  "–"
                ) : (
                  <>
                    {fmt(stats.top_speed_mps)} m/s{" "}
                    <span className="muted">({fmt(stats.top_speed_mps * 3.6, 0)} km/h, held for 1 s)</span>
                  </>
                )}
                {stats.peak_speed_mps != null &&
                  (stats.top_speed_mps == null || stats.peak_speed_mps - stats.top_speed_mps >= JUMP_MPS ? (
                    <span className="warn">
                      {" "}
                      · pitch-replay&apos;s peak {fmt(stats.peak_speed_mps)} m/s: a moment that fast is likely a
                      tracking jump
                    </span>
                  ) : (
                    <span className="muted"> · peak {fmt(stats.peak_speed_mps)} m/s</span>
                  ))}
              </dd>
            </div>
            <div>
              <dt>Sprints</dt>
              <dd>
                {stats.sprints} <span className="muted">(≥ 7 m/s for ≥ 1 s)</span>
              </dd>
            </div>
            <div>
              <dt>Shots</dt>
              <dd>
                {stats.shots == null
                  ? "no event data"
                  : `${stats.shots}${stats.goals ? ` · ${stats.goals} goal${stats.goals > 1 ? "s" : ""}` : ""}`}
              </dd>
            </div>
            <div>
              <dt>Passes</dt>
              <dd>
                {stats.passes == null
                  ? "no event data"
                  : stats.passes_complete == null
                    ? `${stats.passes} (outcome not recorded)`
                    : `${stats.passes_complete} of ${stats.passes} completed`}
              </dd>
            </div>
          </dl>
          <Heatmap meta={meta} stats={stats} colour={colour} />
        </div>
      )}
      <p className="muted small">
        pitch-replay&apos;s definitions: distance from steps between two measured frames; speed over a 0.6 s window;
        sprints at 7 m/s or more for at least a second. Top speed must be held for a second, so a tracking jump cannot
        set it. Passes and shots from the event data.
      </p>
    </section>
  );
}
