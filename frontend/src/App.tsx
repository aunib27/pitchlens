import { useCallback, useEffect, useState } from "react";
import { api } from "./api/client";
import type { MatchMeta, MatchSummary } from "./api/types";
import { MatchLibrary, MatchLine } from "./components/MatchLibrary";
import { Viewer } from "./components/Viewer";
import { details, featuredMatch } from "./matches/library";

/** The page is chosen by the URL: ?match=<id> is the viewer, no match is the library. */
function matchFromUrl(): string | null {
  return new URLSearchParams(window.location.search).get("match");
}

export function App() {
  const [matches, setMatches] = useState<MatchSummary[] | null>(null);
  const [selected, setSelected] = useState<string | null>(matchFromUrl);
  const [lastOpened, setLastOpened] = useState<string | null>(matchFromUrl);
  const [meta, setMeta] = useState<MatchMeta | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .matches()
      .then(setMatches)
      .catch((e: Error) => setError(e.message));
    // Browser back and forward buttons move between library and viewer.
    const onPop = () => setSelected(matchFromUrl());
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

  const navigate = useCallback((id: string | null) => {
    const url = new URL(window.location.href);
    if (id) url.searchParams.set("match", id);
    else url.searchParams.delete("match");
    window.history.pushState(null, "", url);
    setSelected(id);
    window.scrollTo(0, 0);
  }, []);

  const summary = matches?.find((m) => m.id === selected) ?? null;
  const featured = matches ? featuredMatch(matches) : null;
  const replay = matches?.find((m) => m.id === lastOpened) ?? featured;
  useEffect(() => {
    document.title = summary ? `${summary.title} · pitchlens` : "pitchlens";
  }, [summary]);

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
        {link(null, "All matches", !selected)}
        {replay && link(replay.id, "Match replay", !!selected)}
      </nav>

      <main>
        {error && <p className="error">Could not reach the API: {error}</p>}
        {!error && matches === null && (
          <p className="hint">Loading matches… the free server can take up to a minute to wake up.</p>
        )}

        {matches && !selected && <MatchLibrary matches={matches} featured={featured} onOpen={navigate} />}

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
