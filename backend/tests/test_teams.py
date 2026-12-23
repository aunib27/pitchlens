import json

from fastapi.testclient import TestClient

from pitchlens.config import Settings
from pitchlens.data import teams
from pitchlens.main import create_app


def meta(match_id, home="Home FC", away="Away SC", score=(1, 0), provider="sportec"):
    return {
        "id": match_id,
        "provider": provider,
        "fps": 25.0,
        "date": "2022-08-26",
        "score": {"home": score[0], "away": score[1]},
        "home": {"name": home, "colour": "#E63946"},
        "away": {"name": away, "colour": "#2D6FDD"},
    }


def series(owners, width):
    empty = [None] * len(owners)
    out = {"step_frames": 5, "frames": list(range(0, 5 * len(owners), 5)), "possession": owners}
    for side in ("home", "away"):
        out[f"{side}_width"] = width
        out[f"{side}_length"] = empty
        out[f"{side}_line"] = empty
    return out


EVENTS = {
    "available": True,
    "type": ["pass", "pass", "shot", "shot", "pass"],
    "team": ["home", "home", "home", "away", "away"],
    "result": ["complete", "incomplete", "goal", "own_goal", None],
    "frame": [1, 2, 10, 20, 21],
}


def test_slug_drops_accents_and_punctuation():
    assert teams.slug("Fortuna Düsseldorf") == "fortuna-dusseldorf"
    assert teams.slug("F.C. Hansa Rostock") == "f-c-hansa-rostock"


def test_teams_need_enough_matches_and_real_names():
    metas = [meta(f"m{i}", away=f"Other {i}") for i in range(3)]
    anonymised = [meta(f"a{i}", home="Team A", provider="metrica") for i in range(3)]
    assert list(teams.find_teams(metas + anonymised)) == ["home-fc"]
    assert teams.find_teams(metas[:2]) == {}


def test_own_goal_counts_for_the_other_side():
    assert teams.goal_frames(EVENTS) == [(10, "home"), (20, "home")]
    assert teams.level_samples([0, 5, 10, 15], [(10, "home")]) == [True, True, False, False]


def test_match_numbers():
    owners = ["home", "away", None, "home", "home"]
    row = teams.match_numbers(
        meta("m1", score=(2, 0)),
        "home",
        series(owners, [40.0, 30.0, 99.0, 50.0, None]),
        EVENTS,
        {"available": False},
    )
    assert row["possession"] == 0.75
    assert row["possession_level"] == 0.5  # the two samples before the goal at frame 10
    assert (row["width_with_ball"], row["width_without_ball"]) == (45.0, 30.0)
    assert (row["passes"], row["passes_completed"], row["shots"]) == (2, 1, 1)
    assert row["distance_km"] is None and row["length_with_ball"] is None
    assert row["result"] == "win" and row["possession_published"] is None


def test_no_event_data_is_unknown_not_zero():
    row = teams.match_numbers(
        meta("m1"), "home", series(["home"], [1.0]), {"available": False}, {"available": False}
    )
    assert row["shots"] is None and row["passes"] is None and row["possession_level"] is None


def test_group_is_unknown_if_any_match_is():
    base = dict.fromkeys(teams.AVERAGED, 1.0) | {"passes": 10, "passes_completed": 5}
    a = base | {"possession_level": 0.6, "level_minutes": 30.0}
    b = base | {"possession_level": 0.3, "level_minutes": 60.0, "shots": None}
    group = teams.group_numbers([a, b])
    assert group["shots"] is None and group["sprints"] == 1.0
    assert group["pass_completion"] == 0.5
    assert group["possession_level"] == 0.4


def test_published_possession_adds_up():
    for match_id, shares in teams.published_possession().items():
        assert abs(shares["home"] + shares["away"] - 100) < 0.5, match_id


def test_api(tmp_path):
    for i in range(3):
        folder = tmp_path / f"m{i}"
        folder.mkdir()
        full = meta(f"m{i}", away=f"Other {i}") | {"format_version": 1}
        (folder / "meta.json").write_text(json.dumps(full))
        data = series(["home", "away"], [40.0, 30.0]) | {"format_version": 1}
        (folder / "series.json").write_text(json.dumps(data))
    client = TestClient(create_app(Settings(data_dir=tmp_path, cors_origins=[])))
    assert client.get("/api/teams").json() == [
        {"id": "home-fc", "name": "Home FC", "colour": "#E63946", "matches": 3}
    ]
    body = client.get("/api/teams/home-fc").json()
    assert [m["result"] for m in body["matches"]] == ["win"] * 3
    assert list(body["groups"]) == ["win"] and body["groups"]["win"]["shots"] is None
    assert client.get("/api/teams/nope").status_code == 404
