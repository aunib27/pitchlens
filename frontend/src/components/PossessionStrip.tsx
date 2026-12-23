import type { MatchMeta, Series } from "../api/types";

export interface Run {
  role: "home" | "away" | null;
  start: number; // index into series.frames
  end: number; // exclusive
}

/** Strip positions (in series samples) where a new period begins: half time. */
export function periodMarks(meta: Pick<MatchMeta, "periods">, stepFrames: number): number[] {
  return meta.periods.filter((p) => p.start_frame > 0).map((p) => p.start_frame / stepFrames);
}

/** Merge consecutive samples with the same owner into runs, for few SVG rects. */
export function possessionRuns(possession: Series["possession"]): Run[] {
  const runs: Run[] = [];
  possession.forEach((role, i) => {
    const lastRun = runs[runs.length - 1];
    if (lastRun && lastRun.role === role) lastRun.end = i + 1;
    else runs.push({ role, start: i, end: i + 1 });
  });
  return runs;
}

export function PossessionStrip({
  series,
  meta,
  onSeek,
}: {
  series: Series;
  meta: MatchMeta;
  onSeek: (seconds: number) => void;
}) {
  const n = series.possession.length;
  if (n === 0) return null;
  const runs = possessionRuns(series.possession);
  return (
    <svg
      className="possession"
      viewBox={`0 0 ${n} 1`}
      preserveAspectRatio="none"
      role="img"
      aria-label="Possession over time; click to seek"
      onClick={(e) => {
        const box = e.currentTarget.getBoundingClientRect();
        onSeek(((e.clientX - box.left) / box.width) * meta.duration_s);
      }}
    >
      {runs
        .filter((r) => r.role !== null)
        .map((r) => (
          <rect
            key={r.start}
            x={r.start}
            y={0}
            width={r.end - r.start}
            height={1}
            fill={r.role === "home" ? meta.home.colour : meta.away.colour}
          />
        ))}
      {periodMarks(meta, series.step_frames).map((x) => (
        <line
          key={x}
          x1={x}
          x2={x}
          y1={0}
          y2={1}
          stroke="#E9F0F2"
          strokeWidth={2}
          vectorEffect="non-scaling-stroke"
        >
          <title>Half time</title>
        </line>
      ))}
    </svg>
  );
}
