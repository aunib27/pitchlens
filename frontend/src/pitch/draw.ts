import type { PitchGeometry } from "./geometry";
import { toPx } from "./geometry";

const GRASS = "#E4EFE8";
const STRIPE = "#DCE9E1";
const LINE = "#7E9C8D";
// Ink for marks that must stand out on the light grass.
const INK = "#14202A";

/** Pitch markings. Drawn once into an off-screen canvas, then copied each frame. */
export function drawPitch(ctx: CanvasRenderingContext2D, g: PitchGeometry, length: number, width: number): void {
  const L = length / 2;
  const W = width / 2;
  ctx.save();
  ctx.translate(g.cx, g.cy);
  ctx.scale(g.scale, g.scale);

  ctx.fillStyle = GRASS;
  ctx.fillRect(-L, -W, length, width);
  ctx.fillStyle = STRIPE;
  for (let i = 0; i < 10; i += 2) ctx.fillRect(-L + (i * length) / 10, -W, length / 10, width);

  ctx.strokeStyle = LINE;
  ctx.lineWidth = Math.max(0.12, 1.2 / g.scale);
  ctx.strokeRect(-L, -W, length, width);
  line(ctx, 0, -W, 0, W);
  circle(ctx, 0, 0, 9.15);
  dot(ctx, 0, 0, 0.3);

  for (const side of [-1, 1]) {
    // Penalty area 16.5 x 40.32, goal area 5.5 x 18.32, spot at 11 m.
    ctx.strokeRect(side < 0 ? -L : L - 16.5, -20.16, 16.5, 40.32);
    ctx.strokeRect(side < 0 ? -L : L - 5.5, -9.16, 5.5, 18.32);
    dot(ctx, side * (L - 11), 0, 0.3);
    ctx.beginPath();
    // Penalty arc: the part of the 9.15 m circle outside the box.
    const a = Math.acos(5.5 / 9.15);
    if (side < 0) ctx.arc(-L + 11, 0, 9.15, -a, a);
    else ctx.arc(L - 11, 0, 9.15, Math.PI - a, Math.PI + a);
    ctx.stroke();
    ctx.strokeRect(side < 0 ? -L - 2 : L, -3.66, 2, 7.32); // goal
  }
  ctx.restore();
}

export interface Marker {
  x: number;
  y: number;
  observed: boolean;
  colour: string;
  kind: "player" | "ball" | "referee";
  label?: string;
  owner?: boolean;
  dim?: boolean; // another player is in focus
}

export function drawMarkers(ctx: CanvasRenderingContext2D, g: PitchGeometry, markers: Marker[]) {
  const r = Math.max(4, g.scale * 0.85);
  // Players first, ball last so it is never hidden under a player.
  const order = [...markers].sort((a, b) => Number(a.kind === "ball") - Number(b.kind === "ball"));
  for (const m of order) {
    const [px, py] = toPx(g, m.x, m.y);
    const radius = m.kind === "ball" ? r * 0.55 : r;
    ctx.globalAlpha = m.dim ? 0.3 : 1;
    ctx.beginPath();
    ctx.arc(px, py, radius, 0, Math.PI * 2);
    if (m.observed) {
      ctx.fillStyle = m.colour;
      ctx.fill();
      ctx.lineWidth = m.owner ? 3 : 1.5;
      ctx.strokeStyle = m.owner ? INK : "rgba(0,0,0,0.35)";
      ctx.stroke();
    } else {
      // Not measured in this frame: a hollow, faded ring, never a solid dot.
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = withAlpha(m.colour, 0.45);
      ctx.stroke();
    }
    if (m.label && m.observed && m.kind === "player") {
      ctx.fillStyle = INK;
      ctx.font = `${Math.max(10, r * 1.1)}px system-ui, sans-serif`;
      ctx.fillText(m.label, px + radius + 3, py + 4);
    }
  }
  ctx.globalAlpha = 1;
}

/** Sprinting pieces of a trail (at or above pitch-replay's 7 m/s), drawn over it. */
export function drawSprints(
  ctx: CanvasRenderingContext2D,
  g: PitchGeometry,
  runs: { x: number; y: number; age: number; speed?: number | null }[][],
  threshold: number,
  seconds: number,
  widthPx: number,
) {
  const path = new Path2D();
  let any = false;
  for (const run of runs) {
    for (let k = 1; k < run.length; k++) {
      const a = run[k - 1] as { x: number; y: number; speed?: number | null };
      const b = run[k] as { x: number; y: number; age: number; speed?: number | null };
      if ((a.speed ?? 0) < threshold || (b.speed ?? 0) < threshold || b.age > seconds) continue;
      const [ax, ay] = toPx(g, a.x, a.y);
      const [bx, by] = toPx(g, b.x, b.y);
      path.moveTo(ax, ay);
      path.lineTo(bx, by);
      any = true;
    }
  }
  if (!any) return;
  ctx.save();
  ctx.lineWidth = widthPx;
  ctx.lineCap = "round";
  ctx.strokeStyle = "rgba(20, 32, 42, 0.85)";
  ctx.stroke(path);
  ctx.restore();
}

/** A pass as tagged: an arrow from where it was played to where it was received or ended. */
export function drawPass(
  ctx: CanvasRenderingContext2D,
  g: PitchGeometry,
  pass: { x: number; y: number; endX: number; endY: number; complete: boolean; fade: number },
) {
  const [ax, ay] = toPx(g, pass.x, pass.y);
  const [bx, by] = toPx(g, pass.endX, pass.endY);
  const colour = pass.complete ? "#0F7A55" : "#B3261E";
  const alpha = Math.max(0, Math.min(1, pass.fade));
  const angle = Math.atan2(by - ay, bx - ax);
  const head = 8;
  ctx.save();
  ctx.strokeStyle = withAlpha(colour, alpha);
  ctx.fillStyle = withAlpha(colour, alpha);
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(ax, ay);
  ctx.lineTo(bx, by);
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(bx, by);
  ctx.lineTo(bx - head * Math.cos(angle - 0.45), by - head * Math.sin(angle - 0.45));
  ctx.lineTo(bx - head * Math.cos(angle + 0.45), by - head * Math.sin(angle + 0.45));
  ctx.closePath();
  ctx.fill();
  ctx.restore();
}

/** One team's three lines: each line joins its players across the pitch. */
export function drawTeamLines(
  ctx: CanvasRenderingContext2D,
  g: PitchGeometry,
  lines: [number, number][][],
  colour: string,
) {
  ctx.save();
  ctx.strokeStyle = withAlpha(colour, 0.8);
  ctx.lineWidth = 1.5;
  ctx.setLineDash([2, 4]);
  for (const line of lines) {
    if (line.length < 2) continue;
    const sorted = [...line].sort((a, b) => a[1] - b[1]);
    ctx.beginPath();
    sorted.forEach(([x, y], k) => {
      const [px, py] = toPx(g, x, y);
      if (k === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    });
    ctx.stroke();
  }
  ctx.restore();
}

/** The offside line: solid, in the defending team's colour, across the pitch. */
export function drawOffsideLine(
  ctx: CanvasRenderingContext2D,
  g: PitchGeometry,
  x: number,
  pitchWidth: number,
  colour: string,
  label: string,
) {
  const [px, top] = toPx(g, x, -pitchWidth / 2);
  const [, bottom] = toPx(g, x, pitchWidth / 2);
  ctx.save();
  ctx.lineWidth = 2;
  ctx.strokeStyle = "rgba(20, 32, 42, 0.85)";
  ctx.beginPath();
  ctx.moveTo(px, top);
  ctx.lineTo(px, bottom);
  ctx.stroke();
  ctx.lineWidth = 1;
  ctx.strokeStyle = withAlpha(colour, 1);
  ctx.beginPath();
  ctx.moveTo(px, top);
  ctx.lineTo(px, bottom);
  ctx.stroke();
  ctx.font = `${Math.max(11, g.scale * 1.1)}px system-ui, sans-serif`;
  ctx.fillStyle = INK;
  ctx.fillText(label, px + 4, top + 14);
  ctx.restore();
}

/** Where a shot was struck and where it went, as tagged in the event data:
 * a ring at the spot and a dashed line to the end point when there is one. */
export function drawShot(
  ctx: CanvasRenderingContext2D,
  g: PitchGeometry,
  shot: {
    x: number;
    y: number;
    endX: number | null;
    endY: number | null;
    colour: string;
    fade: number;
  },
) {
  const [px, py] = toPx(g, shot.x, shot.y);
  const alpha = Math.max(0, Math.min(1, shot.fade));
  ctx.save();
  ctx.strokeStyle = withAlpha(shot.colour, alpha);
  ctx.lineWidth = 2;
  if (shot.endX != null && shot.endY != null) {
    const [ex, ey] = toPx(g, shot.endX, shot.endY);
    ctx.setLineDash([6, 5]);
    ctx.beginPath();
    ctx.moveTo(px, py);
    ctx.lineTo(ex, ey);
    ctx.stroke();
    ctx.setLineDash([]);
  }
  ctx.beginPath();
  ctx.arc(px, py, Math.max(7, g.scale * 1.6), 0, Math.PI * 2);
  ctx.stroke();
  ctx.restore();
}

/** A team's shape: its convex hull, faintly filled. Dashed when some of the
 * team's players were not measured in this frame, so the outline leaves them out. */
export function drawHull(
  ctx: CanvasRenderingContext2D,
  g: PitchGeometry,
  hull: [number, number][],
  colour: string,
  partial: boolean,
) {
  if (hull.length < 3) return;
  ctx.save();
  ctx.beginPath();
  hull.forEach(([x, y], k) => {
    const [px, py] = toPx(g, x, y);
    if (k === 0) ctx.moveTo(px, py);
    else ctx.lineTo(px, py);
  });
  ctx.closePath();
  ctx.fillStyle = withAlpha(colour, 0.12);
  ctx.fill();
  ctx.setLineDash(partial ? [5, 4] : []);
  ctx.lineWidth = 1.5;
  ctx.strokeStyle = withAlpha(colour, 0.75);
  ctx.stroke();
  ctx.restore();
}

/** The defensive line: across the pitch where the deepest outfield player stands. */
export function drawDefensiveLine(
  ctx: CanvasRenderingContext2D,
  g: PitchGeometry,
  x: number,
  pitchWidth: number,
  colour: string,
  label: string,
  labelBelow: boolean,
) {
  const [px, top] = toPx(g, x, -pitchWidth / 2);
  const [, bottom] = toPx(g, x, pitchWidth / 2);
  ctx.save();
  ctx.setLineDash([8, 6]);
  ctx.lineWidth = 1.5;
  ctx.strokeStyle = withAlpha(colour, 0.9);
  ctx.beginPath();
  ctx.moveTo(px, top);
  ctx.lineTo(px, bottom);
  ctx.stroke();
  ctx.setLineDash([]);
  ctx.font = `${Math.max(11, g.scale * 1.1)}px system-ui, sans-serif`;
  ctx.fillStyle = withAlpha(colour, 1);
  const width = ctx.measureText(label).width;
  ctx.fillText(label, px - width / 2, labelBelow ? bottom + 14 : top - 6);
  ctx.restore();
}

/** Where tracks were in the last seconds: fading with age, broken where not
 * measured. Pieces are grouped into a few fade levels, one stroke each. */
export function drawTrail(
  ctx: CanvasRenderingContext2D,
  g: PitchGeometry,
  runs: { x: number; y: number; age: number }[][],
  colour: string,
  seconds: number,
  widthPx: number,
) {
  const LEVELS = 8;
  const paths = Array.from({ length: LEVELS }, () => new Path2D());
  const used = new Array<boolean>(LEVELS).fill(false);
  for (const run of runs) {
    for (let k = 1; k < run.length; k++) {
      const a = run[k - 1] as { x: number; y: number; age: number };
      const b = run[k] as { x: number; y: number; age: number };
      const level = Math.min(LEVELS - 1, Math.floor((b.age / seconds) * LEVELS));
      const path = paths[level] as Path2D;
      const [ax, ay] = toPx(g, a.x, a.y);
      const [bx, by] = toPx(g, b.x, b.y);
      path.moveTo(ax, ay);
      path.lineTo(bx, by);
      used[level] = true;
    }
  }
  ctx.save();
  ctx.lineWidth = widthPx;
  ctx.lineCap = "round";
  paths.forEach((path, level) => {
    if (!used[level]) return;
    ctx.strokeStyle = withAlpha(colour, 0.65 * (1 - (level + 0.5) / LEVELS));
    ctx.stroke(path);
  });
  ctx.restore();
}

function line(ctx: CanvasRenderingContext2D, x1: number, y1: number, x2: number, y2: number) {
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.stroke();
}

function circle(ctx: CanvasRenderingContext2D, x: number, y: number, r: number) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.stroke();
}

function dot(ctx: CanvasRenderingContext2D, x: number, y: number, r: number) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fillStyle = LINE;
  ctx.fill();
}

function withAlpha(hex: string, alpha: number): string {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}
