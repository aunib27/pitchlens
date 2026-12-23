import { useState } from "react";
import type { MatchMeta, PlayerStats } from "../api/types";
import { distanceCoverage, playerName, type SortKey, sortPlayers } from "../matches/players";

const COLUMNS: { key: SortKey; label: string }[] = [
  { key: "minutes", label: "Min" },
  { key: "distance", label: "Km" },
  { key: "top", label: "Top m/s" },
  { key: "sprints", label: "Sprints" },
];

/** Every player of the match; sort by a column, click a row to follow him. */
export function PlayersTable({
  meta,
  players,
  focus,
  onFocus,
}: {
  meta: MatchMeta;
  players: PlayerStats[];
  focus: number | null;
  onFocus: (id: number) => void;
}) {
  const [sort, setSort] = useState<SortKey>("distance");
  if (players.length === 0) return null;
  const team = (side: string) => (side === "home" ? meta.home : meta.away);
  return (
    <section className="players" aria-label="Players">
      <h2>Players</h2>
      <table>
        <thead>
          <tr>
            <th>Player</th>
            {COLUMNS.map((c) => (
              <th key={c.key} aria-sort={sort === c.key ? "descending" : undefined}>
                <button className={sort === c.key ? "on" : undefined} onClick={() => setSort(c.key)}>
                  {c.label}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sortPlayers(players, sort).map((p) => {
            const coverage = distanceCoverage(p);
            return (
              <tr
                key={p.track_id}
                className={p.track_id === focus ? "on" : undefined}
                onClick={() => onFocus(p.track_id)}
              >
                <td>
                  <span className="dot" style={{ background: team(p.side).colour }} />
                  {playerName(meta, p.track_id)}
                </td>
                <td>{Math.round(p.on_s / 60)}</td>
                <td title={coverage < 0.98 ? `counts ${Math.round(coverage * 100)}% of his time` : undefined}>
                  {(p.distance_m / 1000).toFixed(2)}
                  {coverage < 0.98 && <span className="warn">*</span>}
                </td>
                <td>{p.top_speed_mps == null ? "–" : p.top_speed_mps.toFixed(1)}</td>
                <td>{p.sprints}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="muted small">
        * measured for part of his time only: the real distance is higher. Click a player to follow him.
      </p>
    </section>
  );
}
