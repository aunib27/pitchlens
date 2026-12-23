import { useEffect, useState } from "react";
import { api } from "./api/client";
import type { MatchMeta, MatchSummary } from "./api/types";
import { Viewer } from "./components/Viewer";

export function App() {
  const [matches, setMatches] = useState<MatchSummary[]>([]);
  const [selected, setSelected] = useState<string | null>(
    () => new URLSearchParams(window.location.search).get("match"),
  );
  const [meta, setMeta] = useState<MatchMeta | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .matches()
      .then((list) => {
        setMatches(list);
        setSelected((current) => current ?? list[0]?.id ?? null);
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  useEffect(() => {
    if (!selected) return;
    setMeta(null);
    api.match(selected).then(setMeta).catch((e: Error) => setError(e.message));
    const url = new URL(window.location.href);
    url.searchParams.set("match", selected);
    window.history.replaceState(null, "", url);
  }, [selected]);

  return (
    <main>
      <header>
        <h1>pitchlens</h1>
        <select value={selected ?? ""} onChange={(e) => setSelected(e.target.value)} aria-label="Match">
          {matches.map((m) => (
            <option key={m.id} value={m.id}>
              {m.title}
            </option>
          ))}
        </select>
        {meta && (
          <span className="teams">
            <i style={{ background: meta.home.colour }} /> {meta.home.name}
            <i style={{ background: meta.away.colour }} /> {meta.away.name}
          </span>
        )}
      </header>
      {error && <p className="error">Could not reach the API: {error}</p>}
      {!error && matches.length === 0 && <p className="hint">No matches yet. Run the preprocessing script first.</p>}
      {meta && <Viewer key={meta.id} meta={meta} />}
    </main>
  );
}
