import { type MouseEvent, useEffect, useState } from "react";
import { api } from "../api/client";
import type { Result, TeamAnalysis, TeamGroup } from "../api/types";
import { barWidth, count, format, headline, METRICS, type Metric, record, RESULTS } from "../teams/analysis";

type Unit = Metric["unit"];
type Row = [label: string, key: keyof TeamGroup, unit: Unit];

const BALL: Row[] = [
  ["Possession (our estimate)", "possession", "%"],
  ["Possession (published)", "possession_published", "%"],
  ["Possession while the score was level", "possession_level", "%"],
  ["Passes completed", "pass_completion", "%"],
  ["Shots", "shots", ""],
  ["Team distance", "distance_km", "km"],
  ["Sprints", "sprints", ""],
];
const SHAPE: Row[] = [
  ["Width, with the ball", "width_with_ball", "m"],
  ["Width, without it", "width_without_ball", "m"],
  ["Length, with the ball", "length_with_ball", "m"],
  ["Length, without it", "length_without_ball", "m"],
  ["Defensive line from own goal, with the ball", "line_with_ball", "m"],
  ["Defensive line from own goal, without it", "line_without_ball", "m"],
];

function Compare({ team, rows, title }: { team: TeamAnalysis; rows: Row[]; title: string }) {
  const results = RESULTS.filter((r) => team.groups[r]);
  return (
    <section className="block">
      <h2>{title}</h2>
      <div className="scroll-x">
        <table className="compare">
          <thead>
            <tr>
              <th scope="col">Average per match</th>
              {results.map((r) => (
                <th scope="col" key={r}>
                  {count(team.groups[r]!.matches, r)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([label, key, unit]) => (
              <tr key={key}>
                <th scope="row">{label}</th>
                {results.map((r) => (
                  <td key={r}>{format(team.groups[r]![key], unit)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function TeamPage({ id, onOpenMatch }: { id: string; onOpenMatch: (match: string) => void }) {
  const [team, setTeam] = useState<TeamAnalysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [metric, setMetric] = useState<Metric>(METRICS[0]);

  useEffect(() => {
    setTeam(null);
    setError(null);
    api
      .team(id)
      .then(setTeam)
      .catch((e: Error) => setError(e.message));
  }, [id]);

  if (error) return <p className="error">Could not load this team: {error}</p>;
  if (!team) return <p className="hint">Loading team…</p>;

  const found = headline(team);
  const home = team.matches.every((m) => m.venue === "home");
  const colour: Record<Result, string> = { win: team.colour, draw: "#8fa0ad", loss: "#2b4256" };
  const open = (match: string) => (e: MouseEvent) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    onOpenMatch(match);
  };

  return (
    <div className="team-page">
      <header>
        <h1>
          <i style={{ background: team.colour }} aria-hidden="true" />
          {team.name}
          {home ? " at home" : ""}, 2022/23
        </h1>
        <p className="lead">{record(team)}</p>
      </header>

      {found && (
        <section className="block finding">
          <h2>{found.title}</h2>
          {found.lines.map((line) => (
            <p key={line}>{line}</p>
          ))}
        </section>
      )}

      <Compare team={team} rows={BALL} title="Results compared" />
      <Compare team={team} rows={SHAPE} title="Shape, with and without the ball" />

      <section className="block">
        <h2>Match by match</h2>
        <div className="metric-choice" role="group" aria-label="Choose a measure">
          {METRICS.map((m) => (
            <button
              key={m.id}
              className={m.id === metric.id ? "chip on" : "chip"}
              aria-pressed={m.id === metric.id}
              onClick={() => setMetric(m)}
            >
              {m.label}
            </button>
          ))}
        </div>
        <ul className="bars">
          {team.matches.map((m) => (
            <li key={m.match_id}>
              <a href={`?match=${encodeURIComponent(m.match_id)}`} onClick={open(m.match_id)}>
                {m.goals_for}–{m.goals_against} {m.opponent}
              </a>
              <span className="bar">
                <span style={{ width: `${barWidth(m, metric, team.matches) * 100}%`, background: colour[m.result] }} />
              </span>
              <span className="bar-value">
                <strong>{format(m[metric.id], metric.unit)}</strong>
                {metric.id === "possession" && m.possession_published !== null && (
                  <small>published {format(m.possession_published, "%")}</small>
                )}
              </span>
              <span className="visually-hidden">{m.result}</span>
            </li>
          ))}
        </ul>
        <p className="bar-key">
          {RESULTS.filter((r) => team.groups[r]).map((r) => (
            <span key={r}>
              <i style={{ background: colour[r] }} aria-hidden="true" />
              {r}
            </span>
          ))}
          <span>Bars start at zero. Pick a match to replay it.</span>
        </p>
      </section>

      <p className="hint">
        Our possession is estimated from who is on the ball, and was up to 7 points from the published figure in a
        single match. Published possession: ESPN match pages. Shape excludes the goalkeeper. Distances run about 2–3%
        above official figures. Tracking data: DFL / Sportec Solutions via IDSSE, CC BY 4.0.
      </p>
    </div>
  );
}
