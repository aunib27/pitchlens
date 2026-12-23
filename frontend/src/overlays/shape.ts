// Team shape, defensive line and the goalkeeper rule: a port of pitch-replay's
// stats (_keeper_excluded, _hull, _shape, _line). shape.test.ts checks it case
// by case against pitch-replay's own results (shape-fixture.json, written by
// backend/tests/test_shape_fixture.py), so what the viewer draws and the series
// numbers the backend computes follow one definition.

export type Point = [number, number];

export interface Pitch {
  length: number;
  width: number;
}

/** +1: the team attacks towards +x. null: direction unknown. */
export type Sign = 1 | -1 | null;

/**
 * Drop the goalkeeper: the deepest player, if inside his own penalty area
 * (16.5 m deep, 40.32 m wide) and at least 3 m behind the next player.
 * With the direction unknown nobody can be called the keeper, so nobody is dropped.
 */
export function keeperExcluded(points: Point[], sign: Sign, pitch: Pitch): Point[] {
  if (sign === null || points.length < 2) return points;
  const depth = points.map((p) => sign * f32(p[0]));
  const order = depth.map((_, i) => i).sort((a, b) => (depth[a] as number) - (depth[b] as number));
  const i = order[0] as number;
  const j = order[1] as number;
  const di = depth[i] as number;
  const keeper =
    di + pitch.length / 2 >= 0 &&
    di + pitch.length / 2 <= 16.5 &&
    Math.abs(f32((points[i] as Point)[1])) <= 20.16 &&
    (depth[j] as number) - di >= 3;
  return keeper ? points.filter((_, k) => k !== i) : points;
}

/** Convex hull (Andrew's monotone chain), counter-clockwise; empty below 3 distinct points. */
export function hull(points: Point[]): Point[] {
  const seen = new Set<string>();
  const unique: Point[] = [];
  for (const [x, y] of points) {
    const p: Point = [f32(x), f32(y)];
    const key = `${p[0]},${p[1]}`;
    if (!seen.has(key)) {
      seen.add(key);
      unique.push(p);
    }
  }
  unique.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  if (unique.length < 3) return [];
  const half = (sequence: Point[]) => {
    const result: Point[] = [];
    for (const p of sequence) {
      while (result.length >= 2) {
        const a = result[result.length - 2] as Point;
        const b = result[result.length - 1] as Point;
        if ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) > 0) break;
        result.pop();
      }
      result.push(p);
    }
    return result;
  };
  return [...half(unique).slice(0, -1), ...half([...unique].reverse()).slice(0, -1)];
}

export interface Shape {
  n: number;
  width: number; // across the pitch (y), metres
  length: number; // along the pitch (x), metres
  area: number; // of the convex hull, m²
}

/** Width, length and area of a team: needs at least 4 players. */
export function shape(points: Point[]): Shape | null {
  if (points.length < 4) return null;
  const xs = points.map((p) => f32(p[0]));
  const ys = points.map((p) => f32(p[1]));
  const h = hull(points);
  let twice = 0;
  for (let k = 0; k < h.length; k++) {
    const a = h[k] as Point;
    const b = h[(k + 1) % h.length] as Point;
    twice += a[0] * b[1] - a[1] * b[0];
  }
  return {
    n: points.length,
    width: Math.max(...ys) - Math.min(...ys),
    length: Math.max(...xs) - Math.min(...xs),
    area: h.length >= 3 ? Math.abs(twice) / 2 : 0,
  };
}

export interface Line {
  x: number; // where the deepest outfield player stands
  height: number; // metres from the team's own goal line
}

/**
 * The defensive line: the deepest of the (keeper-excluded) players. Not shown
 * when the direction is unknown, with fewer than 4 players, or when the 5 m
 * behind it are off the pitch. (pitch-replay also requires those 5 m to be in
 * the camera's view; tracking data always sees the whole pitch.)
 */
export function defensiveLine(points: Point[], sign: Sign, pitch: Pitch): Line | null {
  if (sign === null || points.length < 4) return null;
  let deepest = points[0] as Point;
  for (const p of points) if (sign * f32(p[0]) < sign * f32(deepest[0])) deepest = p;
  const x = f32(deepest[0]);
  const behind = x - sign * 5;
  if (Math.abs(behind) > pitch.length / 2 + 1e-6) return null;
  return { x, height: sign * x + pitch.length / 2 };
}

/** pitch-replay keeps positions as float32; round the same way so results agree exactly. */
const F32 = new Float32Array(1);
function f32(v: number): number {
  F32[0] = v;
  return F32[0] as number;
}
