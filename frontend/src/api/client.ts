import { FORMAT_VERSION, type FrameChunk, type MatchMeta, type MatchSummary, type Series } from "./types";

// Empty in development (Vite proxies /api); set VITE_API_URL in production.
const BASE = import.meta.env.VITE_API_URL ?? "";

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`${BASE}${path}`);
  if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
  const data = (await response.json()) as T & { format_version?: number };
  if ("format_version" in data && data.format_version !== FORMAT_VERSION) {
    throw new Error(`${path}: unsupported format_version ${data.format_version}`);
  }
  return data;
}

export const api = {
  matches: () => getJson<MatchSummary[]>("/api/matches"),
  match: (id: string) => getJson<MatchMeta>(`/api/matches/${encodeURIComponent(id)}`),
  series: (id: string) => getJson<Series>(`/api/matches/${encodeURIComponent(id)}/series`),
  chunk: (id: string, chunk: number) =>
    getJson<FrameChunk>(`/api/matches/${encodeURIComponent(id)}/frames?chunk=${chunk}`),
};
