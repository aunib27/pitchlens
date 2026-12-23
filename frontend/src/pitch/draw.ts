import type { PitchGeometry } from "./geometry";
import { toPx } from "./geometry";

const GRASS = "#183D35";
const STRIPE = "#1C443B";
const LINE = "rgba(162, 191, 178, 0.85)";

/** Pitch markings. Drawn once into an off-screen canvas, then copied each frame. */
export function drawPitch(
  ctx: CanvasRenderingContext2D,
  g: PitchGeometry,
  length: number,
  width: number,
): void {
  const L = length / 2;
  const W = width / 2;
  ctx.save();
  ctx.translate(g.cx, g.cy);
  ctx.scale(g.scale, g.scale);

  ctx.fillStyle = GRASS;
  ctx.fillRect(-L, -W, length, width);
  ctx.fillStyle = STRIPE;
  for (let i = 0; i < 10; i += 2)
    ctx.fillRect(-L + (i * length) / 10, -W, length / 10, width);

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
}

export function drawMarkers(
  ctx: CanvasRenderingContext2D,
  g: PitchGeometry,
  markers: Marker[],
) {
  const r = Math.max(4, g.scale * 0.85);
  // Players first, ball last so it is never hidden under a player.
  const order = [...markers].sort(
    (a, b) => Number(a.kind === "ball") - Number(b.kind === "ball"),
  );
  for (const m of order) {
    const [px, py] = toPx(g, m.x, m.y);
    const radius = m.kind === "ball" ? r * 0.55 : r;
    ctx.beginPath();
    ctx.arc(px, py, radius, 0, Math.PI * 2);
    if (m.observed) {
      ctx.fillStyle = m.colour;
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = m.owner ? "#FFFFFF" : "rgba(0,0,0,0.55)";
      ctx.stroke();
    } else {
      // Not measured in this frame: a hollow, faded ring, never a solid dot.
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = withAlpha(m.colour, 0.45);
      ctx.stroke();
    }
    if (m.label && m.observed && m.kind === "player") {
      ctx.fillStyle = "#E9F0F2";
      ctx.font = `${Math.max(10, r * 1.1)}px system-ui, sans-serif`;
      ctx.fillText(m.label, px + radius + 3, py + 4);
    }
  }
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

function line(
  ctx: CanvasRenderingContext2D,
  x1: number,
  y1: number,
  x2: number,
  y2: number,
) {
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.stroke();
}

function circle(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  r: number,
) {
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
