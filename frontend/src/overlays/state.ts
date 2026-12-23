export const OVERLAYS = ["trails", "shape", "lines"] as const;
export type Overlay = (typeof OVERLAYS)[number];

/** Overlays named in ?overlays=trails,shape,lines; unknown names are ignored. */
export function readOverlays(search: string): Set<Overlay> {
  const raw = new URLSearchParams(search).get("overlays") ?? "";
  const known = new Set<string>(OVERLAYS);
  return new Set(raw.split(",").filter((name): name is Overlay => known.has(name)));
}

/** The same URL with the overlays parameter set (in a fixed order) or removed. */
export function withOverlays(href: string, overlays: Set<Overlay>): string {
  const url = new URL(href);
  const names = OVERLAYS.filter((o) => overlays.has(o));
  if (names.length) url.searchParams.set("overlays", names.join(","));
  else url.searchParams.delete("overlays");
  return url.toString();
}
