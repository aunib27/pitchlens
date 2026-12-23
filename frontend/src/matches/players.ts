import type { MatchMeta, PlayerStats } from "../api/types";

/** Name, else shirt number, else the track id. */
export function playerName(meta: Pick<MatchMeta, "tracks">, trackId: number): string {
  const track = meta.tracks.find((t) => t.id === trackId);
  if (track?.name) return track.name;
  if (track?.jersey != null) return `#${track.jersey}`;
  return `track ${trackId}`;
}

/** Share of a player's time on the pitch that his distance covers (0-1). */
export function distanceCoverage(p: Pick<PlayerStats, "distance_measured_s" | "on_s">): number {
  return p.on_s > 0 ? Math.min(1, p.distance_measured_s / p.on_s) : 0;
}

/** Distance per 90 minutes on the pitch, from the measured part only. */
export function per90(p: Pick<PlayerStats, "distance_m" | "distance_measured_s">): number | null {
  return p.distance_measured_s >= 600 ? (p.distance_m / p.distance_measured_s) * 90 * 60 : null;
}

export type SortKey = "distance" | "top" | "sprints" | "minutes";

export function sortPlayers(players: PlayerStats[], key: SortKey): PlayerStats[] {
  const value = (p: PlayerStats) =>
    key === "distance"
      ? p.distance_m
      : key === "top"
        ? (p.top_speed_mps ?? -1)
        : key === "sprints"
          ? p.sprints
          : p.on_s;
  return [...players].sort((a, b) => value(b) - value(a) || a.track_id - b.track_id);
}

/** Heat cell values scaled to 0-1 by the busiest cell; a player with no measured frames gets zeros. */
export function heatShares(heat: number[][]): number[][] {
  let max = 0;
  for (const row of heat) for (const v of row) max = Math.max(max, v);
  return heat.map((row) => row.map((v) => (max ? v / max : 0)));
}
