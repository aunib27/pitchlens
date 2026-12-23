# pitchlens

Football match analytics in the browser: replay real matches from open tracking
data, see how the teams moved, and compare players and results.

**Live demo:** https://pitchlens-black.vercel.app
(the free backend sleeps when idle, so the first load can take up to a minute)

![A moment from Köln vs Bayern with player trails and team shape](docs/images/match.png)

## What you can do

- **Replay 10 full matches** (7 Bundesliga and 2. Bundesliga, 3 anonymised
  Metrica samples), and jump to goals, shots and cards.
- **See the team behaviour** on the pitch: trails with sprints and passes, team
  shape and defensive line, three lines and the offside line.
- **Look at any player:** minutes, distance, top speed, sprints, shots, passes
  and a heatmap.
- **Compare one team over five matches:** Fortuna Düsseldorf's wins against its
  losses.

| Home | Player card |
| --- | --- |
| ![Home page with the match library](docs/images/home.png) | ![Player card with numbers and heatmap](docs/images/player.png) |

## One team over five matches

![Fortuna Düsseldorf's wins compared with its losses](docs/images/team.png)

Fortuna had more of the ball in the two matches they lost than in the three they
won: 61% to 49% by our estimate, 65% to 48% by ESPN's published figures. It was
still 61% to 52% while the score was level, so chasing the game does not explain
all of it. Five matches cannot show a cause.

Shape is split by who has the ball, because averaging the two mostly repeats the
possession figure.

## Checked, not just drawn

- **Events against tracking:** a pass or shot must be a median of at most 5 m
  from its player's tracked position, and goals counted from events must equal
  the published score.
- **Distance against official figures:** outfield players come out a median of
  2.0 to 2.4% high on the two matches checked, and the player card says so.
  Nothing was tuned to those figures.
- **Possession against published figures:** our estimate was 3 to 7 points off
  in each of the five Fortuna matches, and the team page shows both.
- **Browser against backend:** the shape drawn in the browser is tested against
  pitch-replay's own results.
- **Unknown is never zero.** Positions that were not measured are drawn as
  hollow rings and are not interpolated.

## How it works

```
open data ──▶ preprocess once (GitHub Actions) ──▶ GitHub Release, checksummed
browser (React, Canvas; Vercel) ◀── 10 s chunks ◀── FastAPI (Render, reads files only)
```

Python 3.12, FastAPI and Pydantic on the backend; React and TypeScript on the
frontend, with API types generated from the backend's schema. CI runs lint, type
checks, tests and a Docker build.

More in the [technical notes](docs/DETAILS.md).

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

## Not built

Ideas that could come next: space control, a model of pitch control, and asking
questions about a match in plain language.

## Data and credits

| Provider | Matches | Licence |
| --- | --- | --- |
| [Metrica Sports sample data](https://github.com/metrica-sports/sample-data) | 3 | Acknowledge the source |
| DFL / Sportec Solutions, [IDSSE dataset](https://doi.org/10.1038/s41597-025-04505-y) (Bundesliga 2022/23) | 7 | CC BY 4.0 |

The screenshots show the DFL / Sportec Solutions data. No tracking data is stored
in this repository.

Built on [pitch-replay](https://github.com/Sujar-Henry/pitch-replay) by Sujar
Henry (MIT): its tracking format, importers and baseline statistics. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Developed with Claude as a
coding assistant.

## License

MIT
