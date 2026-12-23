import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import type { MatchEvents, MatchMeta, Series } from "../api/types";
import { MOMENT_TYPES, type Moment, moments } from "../matches/moments";
import { ChunkCache, interpolate } from "../playback/chunks";
import { PlaybackClock } from "../playback/clock";
import { drawDefensiveLine, drawHull, drawMarkers, drawPitch, drawShot, drawTrail, type Marker } from "../pitch/draw";
import { type Overlay, readOverlays, withOverlays } from "../overlays/state";
import { type Placed, RECENT_S, type Side, type TeamFrame, signAt, teamFrame } from "../overlays/team";
import { trailRuns } from "../overlays/trails";
import { ShapeReadout } from "./ShapeReadout";
import { fitPitch } from "../pitch/geometry";
import { MomentList, MomentMarkers } from "./Moments";
import { PossessionStrip } from "./PossessionStrip";

const BALL = "#F4D03F";
const REFEREE = "#2B2B2B";
// A shot's spot and path stay on the pitch this long after it was struck.
const SHOT_SHOWN_S = 3;
const TRAIL_S = 4;
const BALL_TRAIL_S = 2;

interface UiState {
  seconds: number;
  paused: boolean;
  speed: number;
  buffering: boolean;
  teams: Record<Side, TeamFrame | null>;
  owner: Side | null; // side of the player on the ball now, if any
}

export function Viewer({ meta }: { meta: MatchMeta }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const clock = useMemo(() => new PlaybackClock(meta.n_frames, meta.fps), [meta]);
  const cache = useMemo(() => new ChunkCache(meta, (c) => api.chunk(meta.id, c)), [meta]);
  const [ui, setUi] = useState<UiState>({
    seconds: 0,
    paused: true,
    speed: 1,
    buffering: true,
    teams: { home: null, away: null },
    owner: null,
  });
  const [overlays, setOverlays] = useState<Set<Overlay>>(() => readOverlays(window.location.search));
  const overlaysRef = useRef(overlays);
  overlaysRef.current = overlays;
  const toggle = (o: Overlay) =>
    setOverlays((current) => {
      const next = new Set(current);
      if (next.has(o)) next.delete(o);
      else next.add(o);
      // Kept in the address, so a shared link opens with the same overlays.
      window.history.replaceState(window.history.state, "", withOverlays(window.location.href, next));
      return next;
    });
  const [series, setSeries] = useState<Series | null>(null);
  const [labels, setLabels] = useState(false);
  const labelsRef = useRef(labels);
  labelsRef.current = labels;
  const [events, setEvents] = useState<MatchEvents | null>(null);
  const list = useMemo(() => (events ? moments(events, meta) : []), [events, meta]);
  const shotsRef = useRef<Moment[]>([]);
  shotsRef.current = list.filter((m) => m.x != null && (m.kind === "shot" || m.kind === "goal"));

  useEffect(() => {
    api
      .series(meta.id)
      .then(setSeries)
      .catch(() => setSeries(null));
  }, [meta.id]);

  useEffect(() => {
    setEvents(null);
    api
      .events(meta.id, MOMENT_TYPES)
      .then(setEvents)
      .catch(() => setEvents(null));
  }, [meta.id]);

  // The render loop: advance the clock, make sure chunks are loading, draw.
  useEffect(() => {
    const canvas = canvasRef.current;
    const wrap = wrapRef.current;
    if (!canvas || !wrap) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let pitchLayer: HTMLCanvasElement | null = null;
    let geometry = fitPitch(1, 1, meta.pitch.length, meta.pitch.width);

    const resize = () => {
      const dpr = window.devicePixelRatio || 1;
      const { width, height } = wrap.getBoundingClientRect();
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      geometry = fitPitch(canvas.width, canvas.height, meta.pitch.length, meta.pitch.width, 24 * dpr);
      pitchLayer = document.createElement("canvas");
      pitchLayer.width = canvas.width;
      pitchLayer.height = canvas.height;
      const pctx = pitchLayer.getContext("2d");
      if (pctx) drawPitch(pctx, geometry, meta.pitch.length, meta.pitch.width);
    };
    const observer = new ResizeObserver(resize);
    observer.observe(wrap);
    resize();

    const colourOf = (role: string) =>
      role === "home" ? meta.home.colour : role === "away" ? meta.away.colour : role === "ball" ? BALL : REFEREE;

    let last = performance.now();
    let lastUi = 0;
    let latestTeams: Record<Side, TeamFrame | null> = { home: null, away: null };
    let latestOwner: Side | null = null;
    let raf = 0;
    const loop = (now: number) => {
      const dt = Math.min(0.25, (now - last) / 1000);
      last = now;
      const frame = clock.frame;
      cache.ensure(frame);
      const ready = cache.has(frame);
      if (ready) clock.tick(dt); // hold the clock while a chunk is still loading

      ctx.clearRect(0, 0, canvas.width, canvas.height);
      if (pitchLayer) ctx.drawImage(pitchLayer, 0, 0);
      if (ready) {
        const f = clock.frame;
        const t = clock.position - f;
        const owner = cache.owner(f);
        const on = overlaysRef.current;
        if (on.has("trails")) {
          meta.tracks.forEach((track, j) => {
            if (track.role === "referee" || track.role === "unknown") return;
            const ball = track.role === "ball";
            const runs = trailRuns((fr) => cache.at(fr, j), f, ball ? BALL_TRAIL_S : TRAIL_S, meta.fps);
            drawTrail(ctx, geometry, runs, colourOf(track.role), ball ? BALL_TRAIL_S : TRAIL_S, ball ? 2 : 2.5);
          });
        }
        // Shape on whole frames, exactly as pitch-replay measures it.
        const placed: Placed[] = [];
        meta.tracks.forEach((track, j) => {
          if (track.role !== "home" && track.role !== "away") return;
          const p = cache.at(f, j);
          if (!p) return;
          let recent = false;
          if (!p.observed) {
            // Measured in the last RECENT_S? Then this is a dropout, not a player who left.
            for (let back = 5; back <= RECENT_S * meta.fps && !recent; back += 5) {
              recent = cache.at(f - back, j)?.observed === true;
            }
          }
          placed.push({ side: track.role, ...p, recent });
        });
        const usable = cache.usable(f);
        const teams = {
          home: teamFrame(placed, "home", signAt(meta, f, "home"), meta.pitch, usable),
          away: teamFrame(placed, "away", signAt(meta, f, "away"), meta.pitch, usable),
        };
        latestTeams = teams;
        const ownerTrack = owner == null ? undefined : meta.tracks.find((tr) => tr.id === owner);
        latestOwner = ownerTrack?.role === "home" || ownerTrack?.role === "away" ? ownerTrack.role : null;
        if (on.has("shape")) {
          for (const side of ["home", "away"] as const) {
            const team = teams[side];
            if (!team) continue;
            const colour = side === "home" ? meta.home.colour : meta.away.colour;
            drawHull(ctx, geometry, team.hull, colour, team.measured < team.present);
            if (team.line) {
              const label = `line ${team.line.height.toFixed(0)} m`;
              drawDefensiveLine(ctx, geometry, team.line.x, meta.pitch.width, colour, label, side === "away");
            }
          }
        }
        const markers: Marker[] = [];
        meta.tracks.forEach((track, j) => {
          const p = interpolate(cache.at(f, j), cache.at(Math.min(f + 1, clock.lastFrame), j), t);
          if (!p) return;
          markers.push({
            ...p,
            colour: colourOf(track.role),
            kind: track.role === "ball" ? "ball" : track.role === "referee" ? "referee" : "player",
            // Shirt number where published, else the track id.
            label: labelsRef.current ? String(track.jersey ?? track.id) : undefined,
            owner: owner === track.id,
          });
        });
        for (const shot of shotsRef.current) {
          const since = (f - shot.frame) / meta.fps;
          if (since < 0 || since > SHOT_SHOWN_S || shot.x == null || shot.y == null) continue;
          const colour = shot.team === "away" ? meta.away.colour : meta.home.colour;
          drawShot(ctx, geometry, {
            x: shot.x,
            y: shot.y,
            endX: shot.endX,
            endY: shot.endY,
            colour,
            fade: 1 - since / SHOT_SHOWN_S,
          });
        }
        drawMarkers(ctx, geometry, markers);
      }

      if (now - lastUi > 100) {
        lastUi = now;
        setUi({
          seconds: clock.seconds,
          paused: clock.paused,
          speed: clock.speed,
          buffering: !ready,
          teams: latestTeams,
          owner: latestOwner,
        });
      }
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => {
      cancelAnimationFrame(raf);
      observer.disconnect();
    };
  }, [meta, clock, cache]);

  // Keyboard shortcuts, matching pitch-replay's window where they overlap.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement && e.target.type !== "range") return;
      if (e.code === "Space") clock.togglePause();
      else if (e.key === "ArrowLeft") clock.seekBy(-5);
      else if (e.key === "ArrowRight") clock.seekBy(5);
      else if (e.key === "ArrowUp") clock.faster();
      else if (e.key === "ArrowDown") clock.slower();
      else if (e.key.toLowerCase() === "l") setLabels((v) => !v);
      else if (e.key.toLowerCase() === "t") toggle("trails");
      else if (e.key.toLowerCase() === "s") toggle("shape");
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [clock]);

  const duration = meta.duration_s;
  return (
    <div className="viewer">
      <div className="pitch-wrap" ref={wrapRef}>
        <canvas ref={canvasRef} className="pitch" aria-label="Match replay" />
        {ui.buffering && <div className="buffering">Loading…</div>}
      </div>
      <div className="controls">
        <button onClick={() => clock.togglePause()} aria-label={ui.paused ? "Play" : "Pause"}>
          {ui.paused ? "▶" : "❚❚"}
        </button>
        <button onClick={() => clock.slower()} aria-label="Slower">
          −
        </button>
        <span className="speed">{ui.speed}×</span>
        <button onClick={() => clock.faster()} aria-label="Faster">
          +
        </button>
        <span className="time">
          {formatTime(ui.seconds)} / {formatTime(duration)}
        </span>
        <div className="toggles">
          {(["trails", "shape"] as const).map((o) => (
            <button
              key={o}
              className={overlays.has(o) ? "chip on" : "chip"}
              aria-pressed={overlays.has(o)}
              onClick={() => toggle(o)}
              title={o === "trails" ? "Trails (T)" : "Team shape and defensive line (S)"}
            >
              {o === "trails" ? "Trails" : "Shape"}
            </button>
          ))}
          <label className="toggle">
            <input type="checkbox" checked={labels} onChange={(e) => setLabels(e.target.checked)} /> Numbers
          </label>
        </div>
      </div>
      <input
        className="scrubber"
        type="range"
        min={0}
        max={duration}
        step={0.04}
        value={ui.seconds}
        onChange={(e) => clock.seekTo(Number(e.target.value))}
        aria-label="Timeline"
      />
      {overlays.has("shape") && <ShapeReadout meta={meta} series={series} teams={ui.teams} owner={ui.owner} />}
      <MomentMarkers list={list} meta={meta} onJump={(s) => clock.seekTo(s)} />
      {series && <PossessionStrip series={series} meta={meta} onSeek={(s) => clock.seekTo(s)} />}
      <Credits meta={meta} />
      <p className="hint">
        Space play/pause · ← → seek 5 s · ↑ ↓ speed · T trails · S shape · L shirt numbers · hollow ring = not measured
        · dashed line = a shot as tagged
      </p>
      {events && <MomentList list={list} meta={meta} available={events.available} onJump={(s) => clock.seekTo(s)} />}
    </div>
  );
}

/** Data credit for the match. CC BY data must be credited wherever it is shown. */
export function Credits({ meta }: { meta: Pick<MatchMeta, "attribution" | "licence" | "source_url"> }) {
  if (!meta.attribution) return null;
  return (
    <p className="credits">
      {meta.attribution} · {meta.licence}
      {meta.source_url && (
        <>
          {" · "}
          <a href={meta.source_url} target="_blank" rel="noreferrer">
            source
          </a>
        </>
      )}
    </p>
  );
}

export function formatTime(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}
