import { useCallback, useEffect, useState } from "react";
import { api } from "./api/client";
import type { MatchMeta, MatchSummary, TeamListing } from "./api/types";
import { MatchLibrary, MatchLine } from "./components/MatchLibrary";
import { TeamPage } from "./components/TeamPage";
import { Viewer } from "./components/Viewer";
import { details, featuredMatch } from "./matches/library";

/** The page is chosen by the URL: ?match=<id> the viewer, ?team=<id> a team, neither the library. */
type Page = { match: string | null; team: string | null };

function pageFromUrl(): Page {
  const params = new URLSearchParams(window.location.search);
  const match = params.get("match");
  return { match, team: match ? null : params.get("team") };
}

export function App() {
  const [matches, setMatches] = useState<MatchSummary[] | null>(null);
  const [page, setPage] = useState<Page>(pageFromUrl);
  const { match: selected, team } = page;
  const [lastOpened, setLastOpened] = useState<string | null>(selected);
  const [teams, setTeams] = useState<TeamListing[]>([]);
  const [meta, setMeta] = useState<MatchMeta | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .matches()
      .then(setMatches)
      .catch((e: Error) => setError(e.message));
    // Without teams the site still works; the link to them is just not shown.
    api
      .teams()
      .then(setTeams)
      .catch(() => setTeams([]));
    // Browser back and forward buttons move between the pages.
    const onPop = () => setPage(pageFromUrl());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  useEffect(() => {
    setMeta(null);
    if (!selected) return;
    setLastOpened(selected);
    api
      .match(selected)
      .then(setMeta)
      .catch(() => setMeta(null));
  }, [selected]);

  const go = useCallback((next: Page) => {
    const url = new URL(window.location.href);
    for (const key of ["match", "team"] as const) {
      const value = next[key];
      if (value) url.searchParams.set(key, value);
      else url.searchParams.delete(key);
    }
    window.history.pushState(null, "", url);
    setPage(next);
    window.scrollTo(0, 0);
  }, []);
  const navigate = useCallback((id: string | null) => go({ match: id, team: null }), [go]);
  const openTeam = useCallback((id: string) => go({ match: null, team: id }), [go]);

  const summary = matches?.find((m) => m.id === selected) ?? null;
  const featured = matches ? featuredMatch(matches) : null;
  const replay = matches?.find((m) => m.id === lastOpened) ?? featured;
  const featuredTeam = teams[0] ?? null;
  const teamName = teams.find((t) => t.id === team)?.name;
  useEffect(() => {
    const name = summary?.title ?? teamName;
    document.title = name ? `${name} · pitchlens` : "pitchlens";
  }, [summary, teamName]);

  const link = (id: string | null, label: string, current: boolean) => (
    <a
      href={id ? `?match=${encodeURIComponent(id)}` : "?"}
      className={current ? "nav-link on" : "nav-link"}
      aria-current={current ? "page" : undefined}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
        e.preventDefault();
        navigate(id);
      }}
    >
      {label}
    </a>
  );

  return (
    <div className="shell">
      <nav className="sidebar" aria-label="Main">
        <span className="brand">pitchlens</span>
        {link(null, "All matches", !selected && !team)}
        {replay && link(replay.id, "Match replay", !!selected)}
        {featuredTeam && (
          <a
            href={`?team=${encodeURIComponent(featuredTeam.id)}`}
            className={team ? "nav-link on" : "nav-link"}
            aria-current={team ? "page" : undefined}
            onClick={(e) => {
              if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
              e.preventDefault();
              openTeam(featuredTeam.id);
            }}
          >
            {featuredTeam.name.split(" ")[0]} analysis
          </a>
        )}
      </nav>

      <main>
        {error && <p className="error">Could not reach the API: {error}</p>}
        {!error && matches === null && (
          <p className="hint">Loading matches… the free server can take up to a minute to wake up.</p>
        )}

        {matches && !selected && !team && (
          <MatchLibrary
            matches={matches}
            featured={featured}
            team={featuredTeam}
            onOpen={navigate}
            onOpenTeam={openTeam}
          />
        )}

        {team && <TeamPage id={team} onOpenMatch={navigate} />}

        {matches && selected && !summary && (
          <p className="hint">
            No match called “{selected}”. {link(null, "See all matches", false)}
          </p>
        )}

        {summary && (
          <>
            <header className="match-header">
              <h1>
                <MatchLine match={summary} />
              </h1>
              <p className="match-meta">
                {summary.competition} · {details(summary)}
              </p>
            </header>
            {meta && meta.id === summary.id ? (
              <Viewer key={meta.id} meta={meta} />
            ) : (
              <p className="hint">Loading match…</p>
            )}
          </>
        )}
      </main>
    </div>
  );
}
