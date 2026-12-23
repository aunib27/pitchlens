import { type MouseEvent, useMemo, useState } from "react";
import type { MatchSummary, TeamListing } from "../api/types";
import { details, filterMatches, groupByCompetition, scoreLine } from "../matches/library";

export function MatchLibrary({
  matches,
  featured,
  team,
  onOpen,
  onOpenTeam,
}: {
  matches: MatchSummary[];
  featured: MatchSummary | null;
  team: TeamListing | null;
  onOpen: (id: string) => void;
  onOpenTeam: (id: string) => void;
}) {
  const [query, setQuery] = useState("");
  const groups = useMemo(() => groupByCompetition(filterMatches(matches, query)), [matches, query]);

  // Plain clicks stay in the app; ctrl/cmd-click still opens a new tab.
  const open = (id: string) => (e: MouseEvent) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    onOpen(id);
  };

  return (
    <section className="library">
      <div className="hero">
        <h1>Replay real matches and see how teams moved</h1>
        <p className="lead">
          {matches.length} matches of open tracking data: where every player was, many times a second.
        </p>
        {featured && (
          <a className="primary" href={`?match=${encodeURIComponent(featured.id)}`} onClick={open(featured.id)}>
            Watch {featured.title}
          </a>
        )}
        {team && (
          <a
            className="secondary"
            href={`?team=${encodeURIComponent(team.id)}`}
            onClick={(e) => {
              if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
              e.preventDefault();
              onOpenTeam(team.id);
            }}
          >
            See {team.matches} matches of one team
          </a>
        )}
      </div>
      <div className="features">
        <div>
          <h2>Watch</h2>
          <p>Replay a match and jump to goals, shots and cards.</p>
        </div>
        <div>
          <h2>Understand</h2>
          <p>Team shape, offside line, three lines and speed trails on the pitch.</p>
        </div>
        <div>
          <h2>Compare</h2>
          <p>Every player’s running and heatmap, and one team’s wins against its losses.</p>
        </div>
      </div>
      <div className="library-top">
        <h2>Matches</h2>
        <input
          type="search"
          className="search"
          placeholder="Search teams or competitions"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          aria-label="Search matches"
        />
      </div>
      {groups.length === 0 && <p className="hint">No match fits “{query}”.</p>}
      {groups.map((group) => (
        <div key={group.competition} className="group">
          <h2>{group.competition}</h2>
          <ul className="cards">
            {group.matches.map((m) => (
              <li key={m.id}>
                <a className="card" href={`?match=${encodeURIComponent(m.id)}`} onClick={open(m.id)}>
                  <MatchLine match={m} />
                  <span className="card-details">{details(m)}</span>
                </a>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

/** "1. FC Köln  1–1  FC Bayern München", or the title when teams are anonymised. */
export function MatchLine({ match }: { match: MatchSummary }) {
  const score = scoreLine(match);
  if (!score) return <span className="match-line">{match.title}</span>;
  return (
    <span className="match-line">
      <span className="team">
        <i style={{ background: match.home.colour }} aria-hidden="true" />
        {match.home.name}
      </span>
      <strong className="score">{score}</strong>
      <span className="team">
        {match.away.name}
        <i style={{ background: match.away.colour }} aria-hidden="true" />
      </span>
    </span>
  );
}
