// Mirrors backend/src/pitchlens/schemas. Phase 1 replaces this file with
// types generated from the OpenAPI schema, so the two can never drift.

export const FORMAT_VERSION = 1;

export interface Team {
  name: string;
  colour: string;
}

export type Role = "home" | "away" | "referee" | "ball" | "unknown";

export interface Track {
  id: number;
  role: Role;
}

export interface MatchSummary {
  id: string;
  title: string;
  duration_s: number;
  home: Team;
  away: Team;
}

export interface MatchMeta extends MatchSummary {
  format_version: number;
  source: string;
  fps: number;
  n_frames: number;
  pitch: { length: number; width: number };
  home_attacks: "left" | "right" | null;
  tracks: Track[];
  chunk_frames: number;
  n_chunks: number;
}

/** x[i][j]: track meta.tracks[j] at frame start_frame + i, metres from centre. */
export interface FrameChunk {
  format_version: number;
  start_frame: number;
  n_frames: number;
  x: (number | null)[][];
  y: (number | null)[][];
  observed: (0 | 1)[][];
  usable: (0 | 1)[];
  owner: (number | null)[];
}

export interface Series {
  format_version: number;
  step_frames: number;
  frames: number[];
  possession: ("home" | "away" | null)[];
}
