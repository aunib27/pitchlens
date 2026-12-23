# pitchlens

Football match analytics in the browser: replay open tracking data, measure
it, and (soon) ask it questions.

**Live demo:** https://pitchlens-black.vercel.app
(the free backend sleeps when idle, so the first load can take up to a minute)

![Viewer replaying Metrica sample match 1](docs/images/viewer.png)

**Status:** 10 full matches (7 Bundesliga / 2. Bundesliga, 3 Metrica) with a
match library, playback, a possession timeline, and match events: goals,
shots and cards on the timeline, a list of moments to jump to, and each shot
drawn where it was struck; overlays for player trails and team shape, with
each team's numbers set against its own match medians with and without the
ball. A home page explains what is here, and the match page keeps the pitch and
timeline beside four tabs (moments, players, team shape, layers), with a `?`
button for the keys. A team page compares Fortuna Düsseldorf's wins and losses
across five home matches. See the [roadmap](#roadmap).

## Run it locally

You need [uv](https://docs.astral.sh/uv/) and Node.js 20+.

```sh
# 1. Backend
cd backend
uv venv --python 3.12
uv pip install -e ".[dev]"
uv run --no-sync pitchlens-preprocess synthetic --data-dir ../data
uv run --no-sync pitchlens-preprocess metrica --match-id 1 --data-dir ../data   # whole match, ~4 min
PITCHLENS_DATA_DIR=../data uv run --no-sync uvicorn pitchlens.main:app --reload

# 2. Frontend, in a second terminal
cd frontend
npm install
npm run dev          # open http://localhost:5173
```

On Windows PowerShell, set the variable first:
`$env:PITCHLENS_DATA_DIR="../data"`, then run the `uvicorn` command.

API documentation is generated at http://localhost:8000/docs.

## How it works

```
open data ──▶ pitch-replay Clip ──▶ preprocess (once) ──▶ data/<match>/
                                                             meta.json
                                                             series.json
                                                             chunks/*.json.gz
browser ◀── 10 s chunks, prefetched ◀── FastAPI (reads files only)
```

- **Compute once, serve many times.** Preprocessing writes everything the API
  needs; requests only read files, so a small server is enough.
- **Chunked streaming.** A 90-minute match is about 3 million position rows.
  The browser fetches 10-second chunks and prefetches the next one.
- **Honest data.** Positions that were not measured in a frame are sent with
  `observed = 0`, drawn as hollow rings, and never interpolated. Unknown values
  are `null`, never `0`.
- **Measured on a full match.** Metrica match 1 is 145,006 frames (96:40) in
  581 chunks, 17 MB on disk, about 26 KB per chunk over the wire. In Chrome it
  shows the first frame in about 1 s, plays at 60 fps, and stays near 33 MB
  of memory after repeated seeking, because old chunks are released.
- **Halves are handled separately.** Teams change ends at half time, so one
  attacking direction cannot describe a whole match. `data/sources.py` reads
  each half's boundaries and direction from the provider's metadata, checks
  them against where the players actually stand, and marks the direction
  unknown if the two disagree. On Metrica match 1 this takes defensive-line
  coverage from 0% to 87-96% of each half.
- **No dead air.** DFL's timeline keeps the ~15-minute half-time interval,
  when no players are on the pitch. The halves are joined, and the data
  check fails any match with more than 2 minutes without a measured player.
- **Match details only as published.** Teams, kickoff date, matchday and
  final score come from the provider's metadata. Metrica's sample data is
  anonymised, so the library says so instead of showing anything made up.
- **Events on the replay's own timeline, checked.** Event data (passes,
  shots, cards) comes from separate files, partly tagged by hand. Every event
  is put into the clip's frame, coordinates and player ids, and the data check
  fails a match if events and tracking disagree:

  | Check | Why | Result |
  | --- | --- | --- |
  | Median distance from a pass or shot to its player's tracked position ≤ 5 m | Catches a time, coordinate or player mix-up | Metrica 0.0–0.3 m, DFL 2.5–3.6 m |
  | Goals counted from events = published score | Catches missing or misplaced events | Equal in all 8 matches with a published score |
  | ≤ 2 % of events outside every half | Catches a timeline mismatch | At most 1 of ~1,500 per match |

  What the checks found on the way: DFL's event coordinates start at a corner
  while its tracking starts at the centre spot (events would have been drawn
  ~63 m off); Metrica's CSV event files count y from the other touchline than
  its tracking; DFL labels some events with the wrong half (a first-half pass
  timed at −3,505 s into the second half), so an event is moved to the half
  its own clock time falls in (13–41 per DFL match), and the count is
  reported; a half-time substitution, timed in the break, goes to the start
  of the second half.
- **Team shape drawn by the same rules that measure it.** The viewer draws each
  team's shape and defensive line in the browser, from the streamed positions,
  with a TypeScript port of pitch-replay's rules (measured players only,
  goalkeeper left out when the direction is known, line from the deepest
  outfield player). `backend/tests/test_shape_fixture.py` writes pitch-replay's
  own results for 39 cases to a fixture that the frontend tests must match, and
  fails when the fixture is stale. Over the whole of Köln vs Bayern (58,388
  team frames), width, length and line height equal the backend's series
  exactly; area differs by at most 0.005 m², from positions served to 2
  decimals.
- **Numbers with context.** A width means little on its own: a team in
  possession spreads out and one without the ball closes up. The readout sets
  each number against the team's own match medians with and without the ball,
  and says how many players were measured (a player missing for a moment, not a
  substitute who left an hour ago).
- **Beyond pitch-replay, where the data allows it.**
  - *Goalkeeper from the line-up.* pitch-replay finds the keeper by position
    (the deepest player, in his own box), so a keeper who comes out is counted
    as an outfield player and stretches the team's shape. DFL and Metrica
    match 3 name their keepers; the viewer leaves the named keeper out wherever
    he stands, and shows pitch-replay's result next to it when they differ. A
    data check confirms each named keeper is his team's deepest player in most
    frames, which catches a line-up matched to the wrong players.
  - *Offside line.* The defending team's second-last player (keeper included)
    or the ball, never past halfway, and only when every player of that team is
    measured. A position on the pitch, not an offside decision.
  - *Three lines.* Outfield players split at the two widest gaps in their
    depth, with the gaps between the lines; drawn only when those gaps are
    clear, never a guessed formation.
  - *Speed on trails.* Sprints (≥ 7 m/s) highlighted, speed computed exactly as
    pitch-replay's `smoothed_speed` (centred 0.6 s window, every sample
    measured, nothing above 12 m/s), checked against it in the fixture. Click
    a player to follow him: a 10-second trail and his speed now.
  - *Passes.* Arrows from the event data, green completed, red not.
- **Player numbers checked against the official ones.** Click a player for his
  card: minutes, distance, top speed, sprints, shots, passes and a heatmap
  (turned so his team always attacks right). Distance, speed and sprints use
  pitch-replay's definitions, and the data check compares the distances with
  the official figures (`backend/validation/official_distances.toml`, from
  Sportschau / DFL):

  | Match | Outfield players | pitchlens vs official |
  | --- | --- | --- |
  | Köln vs Bayern | 25 | median +2.0 % (+1.5 to +2.8 %) |
  | Bochum vs Leverkusen | 21 | median +2.4 % (+1.9 to +3.3 %) |

  The bias is the same everywhere: pitch-replay adds up every 1/25 s step,
  and tracking jitter adds a little (most for goalkeepers, +5 to +8 %, who
  move least). Smoothing the positions narrows it, but choosing a smoothing
  to match one match would be fitting to the answer, so the card states the
  difference instead (nothing was tuned to these figures). Top speed is different: in the 2. Bundesliga data,
  tracking jumps reach pitch-replay's 12 m/s cap (a goalkeeper "at 11.97 m/s").
  The card's top speed must be held for a second, which no jump is; Metrica
  match 1's fastest player drops from 11.8 to 9.0 m/s, while the clean
  Bundesliga data barely moves (Diaby 9.7 to 9.5 m/s). pitch-replay's peak is
  shown beside it.
- **Smooth on any screen.** The browser interpolates between 25 fps samples,
  so playback is smooth on 60 Hz and 120 Hz displays.

### API

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/api/health` | Status and format version |
| GET | `/api/matches` | Available matches |
| GET | `/api/matches/{id}` | Teams, tracks, fps, chunk layout |
| GET | `/api/matches/{id}/frames?chunk=N` | One 10-second chunk, columnar |
| GET | `/api/matches/{id}/series` | Possession and team shape at 5 Hz |
| GET | `/api/matches/{id}/players` | Per-player minutes, distance, speeds, sprints, heatmap, shots and passes |
| GET | `/api/matches/{id}/events?type=shot&type=card` | Events in clip frames and metres, columnar; `available: false` when a match has no event data |

## One team over five matches

Fortuna Düsseldorf is the only team with several matches in the open data. They
had more of the ball in the two they lost than in the three they won: 61% to
49% by our estimate, 65% to 48% by ESPN's published figures. It was still 61% to
52% while the score was level, so chasing the game does not explain all of it.
Five matches cannot show a cause.

Shape is split by who has the ball, because averaging the two mostly repeats the
possession figure. Our possession was 3 to 7 points from the published number in
each match, so single-match values are rough.

## Tests

```sh
cd backend  && uv run --no-sync pytest      # checks chunks frame by frame against pitch-replay
cd frontend && npm test                     # clock, chunk cache, interpolation, geometry
```

CI runs lint, type checks, tests and a Docker build on every push.

### Changing the API

The frontend's TypeScript types are generated from the backend's OpenAPI
schema, so the two cannot drift apart. After changing a model in
`backend/src/pitchlens/schemas/`:

```sh
cd backend  && uv run --no-sync pitchlens-openapi ../frontend/openapi.json
cd frontend && npm run gen:api
```

CI fails if either generated file is out of date.

## Roadmap

| Phase | What | Status |
| --- | --- | --- |
| 0 | Foundation: repo, CI, preprocessing, minimal viewer | Done |
| 1 | Match Viewer: library, shareable links, deployed, match events and moments | Done |
| 1 | Overlays (trails, team shape, space control), player cards and heatmaps | Next |
| 2 | Analytics: physical stats, physics-based pitch control, event detection | Planned |
| 3 | Ask the Match: natural-language questions via LLM tool calling | Planned |

## Data

Every match the site serves is listed in [`backend/catalog.toml`](backend/catalog.toml),
with its provider, licence and attribution. The attribution is shown under the
viewer for every match.

| Provider | Matches | Licence |
| --- | --- | --- |
| [Metrica Sports sample data](https://github.com/metrica-sports/sample-data) | 3 | Acknowledge the source |
| DFL / Sportec Solutions, [IDSSE dataset](https://doi.org/10.1038/s41597-025-04505-y) (Bundesliga 2022/23) | 7 | CC BY 4.0 |

```sh
cd backend
uv run --no-sync pitchlens-preprocess catalog --data-dir ../data            # every match
uv run --no-sync pitchlens-preprocess catalog --only dfl-j03wmx --data-dir ../data
uv run --no-sync python -m pitchlens.data.check ../data/dfl-j03wmx          # sanity checks
```

### Data pipeline

Preprocessing a full match takes about 3 minutes and up to ~3 GB of memory,
so it does not happen during deploys. The *Data* workflow does it on
GitHub's runners and publishes the result to this repository's
[`data` release](https://github.com/aunib27/pitchlens/releases/tag/data):

```
catalog.toml ──▶ plan: which matches changed? (key = catalog entry + data code + uv.lock)
             ──▶ build: one parallel job per changed match → data check → .tar.gz
             ──▶ publish: archives, then manifest.json (with SHA-256 per archive)
             ──▶ Render deploy hook
Render build ──▶ downloads manifest + archives, verifies SHA-256, unpacks
```

- Unchanged matches are not rebuilt.
- A failed build publishes nothing, and a failed download fails the Render
  build, so the site always serves the last complete, verified data.
- `pitchlens-data plan | pack | manifest | fetch` are the steps; see
  `backend/src/pitchlens/data/publish.py`.

**Adding a match:** add a `[[match]]` block to the catalog. The *Data check*
workflow imports two minutes of every match on GitHub's runners (on pull
requests that touch the data code, and every Monday) and checks that the
players are on the pitch, the attacking direction is known and the credits
are present.


No tracking data is stored in this repository. The preprocessing script
downloads it: [Metrica Sports sample data](https://github.com/metrica-sports/sample-data)
and [SkillCorner open data](https://github.com/SkillCorner/opendata), each
under its own terms. The synthetic demo needs no download.

Known issue: SkillCorner now stores its tracking files with Git LFS, and the
download URL used by kloppy 3.19 returns the LFS pointer instead of the data,
so SkillCorner imports currently fail (in pitch-replay too).

## Credits

Built on [pitch-replay](https://github.com/Sujar-Henry/pitch-replay) by
Sujar Henry (MIT): its tracking format, importers and baseline statistics.
See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## License

MIT
