import { useCallback, useEffect, useState } from "react";
import { api } from "./api/client";
import type { MatchMeta, MatchSummary } from "./api/types";
import { MatchLibrary, MatchLine } from "./components/MatchLibrary";
import { Viewer } from "./components/Viewer";
import { details } from "./matches/library";

/** The page is chosen by the URL: ?match=<id> is the viewer, no match is the library. */
function matchFromUrl(): string | null {
  return new URLSearchParams(window.location.search).get("match");
}

export function App() {
  const [matches, setMatches] = useState<MatchSummary[] | null>(null);
  const [selected, setSelected] = useState<string | null>(matchFromUrl);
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
  useEffect(() => {
    document.title = summary ? `${summary.title} · pitchlens` : "pitchlens";
  }, [summary]);

  return (
    <main>
      <header>
        <a
          className="brand"
          href="?"
          onClick={(e) => {
            e.preventDefault();
            navigate(null);
          }}
        >
          pitchlens
        </a>
      </header>

      {error && <p className="error">Could not reach the API: {error}</p>}
      {!error && matches === null && (
        <p className="hint">Loading matches… the free server can take up to a minute to wake up.</p>
      )}

      {matches && !selected && <MatchLibrary matches={matches} onOpen={navigate} />}

      {matches && selected && !summary && (
        <p className="hint">
          No match called “{selected}”.{" "}
          <a href="?" onClick={(e) => (e.preventDefault(), navigate(null))}>
            See all matches
          </a>
        </p>
      )}

      {summary && (
        <>
          <div className="match-header">
            <a
              className="back"
              href="?"
              onClick={(e) => {
                e.preventDefault();
                navigate(null);
              }}
            >
              ← All matches
            </a>
            <div>
              <h1>
                <MatchLine match={summary} />
              </h1>
              <p className="match-meta">
                {summary.competition} · {details(summary)}
              </p>
            </div>
          </div>
          {meta && meta.id === summary.id ? (
            <Viewer key={meta.id} meta={meta} />
          ) : (
            <p className="hint">Loading match…</p>
          )}
        </>
      )}
    </main>
  );
}
