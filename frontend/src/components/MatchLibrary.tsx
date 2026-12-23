import { useMemo, useState } from "react";
import type { MatchSummary } from "../api/types";
import { details, filterMatches, groupByCompetition, scoreLine } from "../matches/library";

export function MatchLibrary({
  matches,
  onOpen,
}: {
  matches: MatchSummary[];
  onOpen: (id: string) => void;
}) {
  const [query, setQuery] = useState("");
  const groups = useMemo(() => groupByCompetition(filterMatches(matches, query)), [matches, query]);

  return (
    <section className="library">
      <div className="library-top">
        <p className="lead">
          {matches.length} matches of open tracking data. Pick one to replay it.
        </p>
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
                <a
                  className="card"
                  href={`?match=${encodeURIComponent(m.id)}`}
                  onClick={(e) => {
                    // Plain clicks stay in the app; ctrl/cmd-click still opens a new tab.
                    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
                    e.preventDefault();
                    onOpen(m.id);
                  }}
                >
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
