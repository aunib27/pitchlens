// Friendly names for the types generated from the backend's OpenAPI schema.
// Do not edit schema.ts by hand: run `npm run gen:api` after changing the API.
// CI fails if the committed schema and types are out of date.

import type { components } from "./schema";

type Schemas = components["schemas"];

export const FORMAT_VERSION = 1;

export type Team = Schemas["Team"];
export type Track = Schemas["Track"];
export type Role = Track["role"];
export type MatchSummary = Schemas["MatchSummary"];
export type MatchMeta = Schemas["MatchMeta"];
/** x[i][j]: track meta.tracks[j] at frame start_frame + i, metres from centre. */
export type FrameChunk = Schemas["FrameChunk"];
export type Series = Schemas["Series"];
/** One list per field, all of length n. available=false: no event data at all. */
export type MatchEvents = Schemas["MatchEvents"];
/** available=false: data built before player stats existed. */
export type MatchPlayers = Schemas["MatchPlayers"];
export type PlayerStats = Schemas["PlayerStats"];
export type TeamListing = Schemas["TeamListing"];
export type TeamAnalysis = Schemas["TeamAnalysis"];
export type TeamMatch = Schemas["TeamMatch"];
export type TeamGroup = Schemas["TeamGroup"];
export type Result = TeamMatch["result"];
