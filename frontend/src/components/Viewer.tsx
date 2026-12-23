import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import type { MatchEvents, MatchMeta, MatchPlayers, Series } from "../api/types";
import { MOMENT_TYPES, type Moment, moments } from "../matches/moments";
import { ChunkCache, interpolate } from "../playback/chunks";
import { PlaybackClock } from "../playback/clock";
import {
  drawDefensiveLine,
  drawHull,
  drawMarkers,
  drawOffsideLine,
  drawPass,
  drawPitch,
  drawShot,
  drawSprints,
  drawTeamLines,
  drawTrail,
  type Marker,
} from "../pitch/draw";
import { fitPitch, toPx } from "../pitch/geometry";
import { type OffsideLine, offsideLine, type TeamLines, threeLines } from "../overlays/lines";
import { centredSpeed, SPRINT_MPS } from "../overlays/speed";
import { type Overlay, readOverlays, withOverlays } from "../overlays/state";
import { type Placed, RECENT_S, type Side, type TeamFrame, signAt, teamFrame } from "../overlays/team";
import { trailRuns } from "../overlays/trails";
import { PlayerCard } from "./PlayerCard";
import { PlayersTable } from "./PlayersTable";
import { ShapeReadout } from "./ShapeReadout";
import { MomentList, MomentMarkers } from "./Moments";
import { PossessionStrip } from "./PossessionStrip";

const BALL = "#F4D03F";
const REFEREE = "#2B2B2B";
// A shot's spot and path stay on the pitch this long after it was struck.
const SHOT_SHOWN_S = 3;
const TRAIL_S = 4;
const BALL_TRAIL_S = 2;
const FOCUS_TRAIL_S = 10; // one player followed: a longer trail
const PASS_SHOWN_S = 3;

interface UiState {
  seconds: number;
  paused: boolean;
  speed: number;
  buffering: boolean;
  teams: Record<Side, TeamFrame | null>;
  owner: Side | null; // side of the player on the ball now, if any
  lines: Record<Side, { lines: TeamLines | null; offside: OffsideLine | null }>;
  focusSpeed: number | null;
}

const NO_LINES = { home: { lines: null, offside: null }, away: { lines: null, offside: null } };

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
    lines: NO_LINES,
    focusSpeed: null,
  });
  const [focus, setFocus] = useState<number | null>(null); // track id followed, if any
  const focusRef = useRef(focus);
  focusRef.current = focus;
  const hitsRef = useRef<{ id: number; px: number; py: number; r: number }[]>([]);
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
  const [tab, setTab] = useState<Tab>("moments");
  const [help, setHelp] = useState(false);
  // Following a player, from the pitch or the table, shows his card.
  useEffect(() => {
    if (focus !== null) setTab("players");
  }, [focus]);
  const labelsRef = useRef(labels);
  labelsRef.current = labels;
  const [events, setEvents] = useState<MatchEvents | null>(null);
  const [players, setPlayers] = useState<MatchPlayers | null>(null);
  const list = useMemo(() => (events ? moments(events, meta) : []), [events, meta]);
  const shotsRef = useRef<Moment[]>([]);
  shotsRef.current = list.filter((m) => m.x != null && (m.kind === "shot" || m.kind === "goal"));
  // Passes with a tagged end point, by frame: drawn as arrows with the trails.
  const passes = useMemo(() => {
    if (!events) return [];
    const out: { frame: number; x: number; y: number; endX: number; endY: number; complete: boolean }[] = [];
    for (let i = 0; i < events.n; i++) {
      const [x, y, endX, endY, frame] = [events.x[i], events.y[i], events.end_x[i], events.end_y[i], events.frame[i]];
      if (events.type[i] !== "pass" || x == null || y == null || endX == null || endY == null || frame == null)
        continue;
      out.push({ frame, x, y, endX, endY, complete: events.result[i] === "complete" });
    }
    return out.sort((a, b) => a.frame - b.frame);
  }, [events]);
  const passesRef = useRef(passes);
  passesRef.current = passes;

  useEffect(() => {
    api
      .series(meta.id)
      .then(setSeries)
      .catch(() => setSeries(null));
  }, [meta.id]);

  useEffect(() => {
    setPlayers(null);
    api
      .players(meta.id)
      .then(setPlayers)
      .catch(() => setPlayers(null));
  }, [meta.id]);

  useEffect(() => {
    setEvents(null);
    api
      .events(meta.id, [...MOMENT_TYPES, "pass"])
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
    let latestLines: UiState["lines"] = NO_LINES;
    let latestFocusSpeed: number | null = null;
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
        const followed = focusRef.current;
        if (on.has("trails")) {
          meta.tracks.forEach((track, j) => {
            if (track.role === "referee" || track.role === "unknown") return;
            const ball = track.role === "ball";
            if (followed !== null && !ball && track.id !== followed) return; // only the followed player
            const seconds = ball ? BALL_TRAIL_S : track.id === followed ? FOCUS_TRAIL_S : TRAIL_S;
            const at = (fr: number) => cache.at(fr, j);
            const speedAt = ball ? undefined : (fr: number) => centredSpeed(at, (q) => cache.usable(q), fr, meta.fps);
            const runs = trailRuns(at, f, seconds, meta.fps, 2, speedAt);
            drawTrail(ctx, geometry, runs, colourOf(track.role), seconds, ball ? 2 : 2.5);
            if (!ball) drawSprints(ctx, geometry, runs, SPRINT_MPS, seconds, 3.5);
          });
          for (const pass of passesRef.current) {
            const since = (f - pass.frame) / meta.fps;
            if (since < 0 || since > PASS_SHOWN_S) continue;
            drawPass(ctx, geometry, { ...pass, fade: 1 - since / PASS_SHOWN_S });
          }
        }
        // Shape on whole frames, exactly as pitch-replay measures it.
        const placed: Placed[] = [];
        meta.tracks.forEach((track, j) => {
          if (track.role !== "home" && track.role !== "away") return;
          const p = cache.at(f, j);
          if (!p) return;
          const keeper = track.goalkeeper;
          let recent = false;
          if (!p.observed) {
            // Measured in the last RECENT_S? Then this is a dropout, not a player who left.
            for (let back = 5; back <= RECENT_S * meta.fps && !recent; back += 5) {
              recent = cache.at(f - back, j)?.observed === true;
            }
          }
          placed.push({ side: track.role, ...p, recent, keeper });
        });
        const usable = cache.usable(f);
        const teams = {
          home: teamFrame(placed, "home", signAt(meta, f, "home"), meta.pitch, usable),
          away: teamFrame(placed, "away", signAt(meta, f, "away"), meta.pitch, usable),
        };
        latestTeams = teams;
        const ownerTrack = owner == null ? undefined : meta.tracks.find((tr) => tr.id === owner);
        latestOwner = ownerTrack?.role === "home" || ownerTrack?.role === "away" ? ownerTrack.role : null;
        const ballColumn = meta.tracks.findIndex((tr) => tr.role === "ball");
        const ballNow = ballColumn >= 0 ? cache.at(f, ballColumn) : null;
        const ballPoint: [number, number] | null = ballNow?.observed ? [ballNow.x, ballNow.y] : null;
        const lineInfo = { home: { ...NO_LINES.home }, away: { ...NO_LINES.away } } as UiState["lines"];
        for (const side of ["home", "away"] as const) {
          const team = teams[side];
          if (!team) continue;
          const sign = signAt(meta, f, side);
          lineInfo[side] = {
            lines: threeLines(team.outfield, sign),
            offside: offsideLine(team.all, team.measured === team.present, ballPoint, sign, meta.pitch),
          };
        }
        latestLines = lineInfo;
        if (on.has("lines")) {
          for (const side of ["home", "away"] as const) {
            const colour = side === "home" ? meta.home.colour : meta.away.colour;
            const found = lineInfo[side].lines;
            if (found) drawTeamLines(ctx, geometry, found.lines, colour);
            // The offside line of the team without the ball: the one attackers play against.
            const off = lineInfo[side].offside;
            if (off && latestOwner !== null && latestOwner !== side) {
              drawOffsideLine(
                ctx,
                geometry,
                off.x,
                meta.pitch.width,
                colour,
                `offside line ${off.height.toFixed(0)} m`,
              );
            }
          }
        }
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
        const hits: { id: number; px: number; py: number; r: number }[] = [];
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
            dim: followed !== null && track.role !== "ball" && track.id !== followed,
          });
          if (track.role === "home" || track.role === "away") {
            const [px, py] = toPx(geometry, p.x, p.y);
            hits.push({ id: track.id, px, py, r: Math.max(10, geometry.scale * 1.6) });
          }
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
        hitsRef.current = hits;
        if (followed !== null) {
          const j = meta.tracks.findIndex((tr) => tr.id === followed);
          latestFocusSpeed =
            j >= 0
              ? centredSpeed(
                  (fr) => cache.at(fr, j),
                  (q) => cache.usable(q),
                  f,
                  meta.fps,
                )
              : null;
        }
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
          lines: latestLines,
          focusSpeed: latestFocusSpeed,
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
      else if (e.key.toLowerCase() === "o") toggle("lines");
      else if (e.key === "?") setHelp((v) => !v);
      else if (e.key === "Escape") {
        setFocus(null);
        setHelp(false);
      } else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [clock]);

  const duration = meta.duration_s;
  return (
    <div className="viewer">
      <section className="stage" aria-label="Replay">
        <div className="pitch-wrap" ref={wrapRef}>
          <canvas
            ref={canvasRef}
            className="pitch"
            aria-label="Match replay; click a player to follow him"
            onClick={(e) => {
              // Canvas pixels are device pixels: scale the click the same way.
              const box = e.currentTarget.getBoundingClientRect();
              const dpr = e.currentTarget.width / box.width;
              const cx = (e.clientX - box.left) * dpr;
              const cy = (e.clientY - box.top) * dpr;
              let best: { id: number; d: number } | null = null;
              for (const h of hitsRef.current) {
                const d = Math.hypot(h.px - cx, h.py - cy);
                if (d <= h.r * dpr && (!best || d < best.d)) best = { id: h.id, d };
              }
              const picked = best?.id ?? null;
              setFocus((current) => (picked !== null && picked !== current ? picked : null));
            }}
          />
          {ui.buffering && <div className="buffering">Loading…</div>}
        </div>
        <div className="controls">
          <button className="play" onClick={() => clock.togglePause()} aria-label={ui.paused ? "Play" : "Pause"}>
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
          <button className="help-button" aria-expanded={help} aria-label="Help" onClick={() => setHelp((v) => !v)}>
            ?
          </button>
        </div>
        {help && <Help />}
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
        <MomentMarkers list={list} meta={meta} onJump={(s) => clock.seekTo(s)} />
        {series && <PossessionStrip series={series} meta={meta} onSeek={(s) => clock.seekTo(s)} />}
        <p className="legend">
          {list.length > 0 && "Marks: tall = goal, short = shot, card colour = card. "}
          {series && "Colour strip: which team had the ball."}
        </p>
        <Credits meta={meta} />
      </section>

      <aside className="panel">
        <div className="tabs" role="group" aria-label="Match panels">
          {TABS.map((t) => (
            <button
              key={t.id}
              className={tab === t.id ? "on" : undefined}
              aria-pressed={tab === t.id}
              onClick={() => setTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </div>
        <div className="panel-body">
          {tab === "moments" &&
            (events ? (
              <MomentList list={list} meta={meta} available={events.available} onJump={(s) => clock.seekTo(s)} />
            ) : (
              <p className="hint">No moments loaded for this match.</p>
            ))}
          {tab === "players" && (
            <>
              {focus !== null ? (
                <PlayerCard
                  meta={meta}
                  id={focus}
                  stats={players?.players.find((p) => p.track_id === focus)}
                  available={players?.available ?? false}
                  speed={ui.focusSpeed}
                  onClear={() => setFocus(null)}
                />
              ) : (
                <p className="hint">Click a player on the pitch or in the table to see his match.</p>
              )}
              {players?.available ? (
                <PlayersTable meta={meta} players={players.players} focus={focus} onFocus={setFocus} />
              ) : (
                <p className="hint">Player numbers are not available for this match.</p>
              )}
            </>
          )}
          {tab === "shape" && (
            <ShapeReadout
              meta={meta}
              series={series}
              teams={ui.teams}
              owner={ui.owner}
              lines={ui.lines}
              show={{ shape: true, lines: true }}
            />
          )}
          {tab === "layers" && (
            <div className="layers">
              <p className="hint">What to draw on the pitch.</p>
              {(["trails", "shape", "lines"] as const).map((o) => (
                <label key={o}>
                  <input type="checkbox" checked={overlays.has(o)} onChange={() => toggle(o)} />
                  <span>
                    {OVERLAY_LABEL[o]} <kbd>{OVERLAY_KEY[o]}</kbd>
                    <small>{OVERLAY_TITLE[o]}</small>
                  </span>
                </label>
              ))}
              <label>
                <input type="checkbox" checked={labels} onChange={(e) => setLabels(e.target.checked)} />
                <span>
                  Shirt numbers <kbd>L</kbd>
                  <small>Who is who (track number where the shirt is not published)</small>
                </span>
              </label>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}

type Tab = "moments" | "players" | "shape" | "layers";

const TABS: { id: Tab; label: string }[] = [
  { id: "moments", label: "Moments" },
  { id: "players", label: "Players" },
  { id: "shape", label: "Shape" },
  { id: "layers", label: "Layers" },
];

/** Keys and marks, opened with the ? button. */
function Help() {
  return (
    <dl className="help">
      <dt>Keys</dt>
      <dd>Space play or pause · ← → 5 seconds back or on · ↑ ↓ speed · Esc stop following · ? this help</dd>
      <dt>Players</dt>
      <dd>Click a player to follow him. A hollow ring means he was not measured in that frame.</dd>
      <dt>Trails</dt>
      <dd>A dark stretch is a sprint (7 m/s or more). Arrows are passes: green completed, red not.</dd>
      <dt>Shots</dt>
      <dd>A dashed line shows a shot as tagged.</dd>
    </dl>
  );
}

const OVERLAY_LABEL: Record<Overlay, string> = { trails: "Trails", shape: "Shape", lines: "Lines" };
const OVERLAY_KEY: Record<Overlay, string> = { trails: "T", shape: "S", lines: "O" };
const OVERLAY_TITLE: Record<Overlay, string> = {
  trails: "Where players just ran, with sprints and passes",
  shape: "The area each team covers and its defensive line",
  lines: "Each team's three lines and the offside line",
};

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
