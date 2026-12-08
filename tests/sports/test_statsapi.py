"""The StatsAPI client against recorded 2026 responses (Toledo trimmed to six men)."""

import pytest

from retro_roster_patcher.core.errors import ApiError
from retro_roster_patcher.sports.statsapi import StatsApiClient

SEASON = 2026


def _client(tmp_path, transport, league="aaa", on_status=None):
    return StatsApiClient(league, str(tmp_path), on_status, transport=transport)


def _squad(tmp_path, routed):
    client = _client(tmp_path, routed)
    return client, {p.id: p for p in client.get_baseball_squad(512, SEASON)}


def test_aaa_teams_take_their_parents_espn_code(tmp_path, routed):
    teams = {t.name: t for t in _client(tmp_path, routed).teams(SEASON)}
    assert len(teams) == 30
    toledo = teams["Toledo Mud Hens"]
    assert (toledo.code, toledo.city, toledo.nickname, toledo.league) == (
        "TOL",
        "Toledo",
        "Mud Hens",
        "aaa",
    )
    assert toledo.slot_code == "DET"
    assert toledo.logo_url == "https://midfield.mlbstatic.com/v1/team/512/spots/256"
    assert teams["Reno Aces"].slot_code == "ARI"
    assert teams["Charlotte Knights"].slot_code == "CHW"


def test_lmb_keeps_only_the_mexican_league(tmp_path, routed):
    teams = _client(tmp_path, routed, "lmb").teams(SEASON)
    assert len(teams) == 20
    assert "Pericos de Puebla" in {t.name for t in teams}
    assert all(t.slot_code == "" and t.league == "lmb" for t in teams)


def test_squad_is_the_full_season_roster_with_hands_and_photo(tmp_path, routed):
    _, players = _squad(tmp_path, routed)
    assert len(players) == 6
    jung = players[690291]
    assert (jung.name, jung.position, jung.bats, jung.handedness) == ("Jace Jung", "3B", "L", "R")
    assert jung.height == 71 and jung.number is not None
    assert jung.photo_url.endswith("/people/690291/headshot/milb/current")
    assert players[605218].position == "SP"  # 11 starts in 20 games
    assert players[692414].position == "RP"


def test_athlete_stats_use_espn_keys(tmp_path, routed):
    client, _ = _squad(tmp_path, routed)
    batting = client.get_baseball_athlete_stats(690291, SEASON)["batting"]
    assert batting["AVG"] == pytest.approx(0.227) and batting["HR"] == 22 and batting["RBI"] == 86
    assert batting["homeRuns"] == 22 and batting["GP"] == 133
    fielding = client.get_baseball_athlete_stats(690291, SEASON)["fielding"]
    assert fielding["putouts"] == 355 + 45 + 37 + 0
    pitching = client.get_baseball_athlete_stats(605218, SEASON)["pitching"]
    assert {"W", "L", "ERA", "SV", "IP", "K", "GS"} <= set(pitching)
    assert pitching["GS"] == 11 and pitching["GP"] == 20


def test_innings_count_outs_in_thirds():
    from retro_roster_patcher.sports.statsapi import innings

    assert innings("57.2") == pytest.approx(57 + 2 / 3)
    assert innings("110.0") == 110


def test_splits_use_espns_labels(tmp_path, routed):
    client, _ = _squad(tmp_path, routed)
    splits = client.get_baseball_splits(690291, SEASON)
    assert splits["vs. Left"]["AVG"] == pytest.approx(0.240) and splits["vs. Left"]["AB"] == 125
    assert splits["vs. Right"]["HR"] == 16
    assert splits["As 1B"] == {"AB": 55}
    assert "vs. Left" in client.get_baseball_splits(692414, SEASON)


def test_a_traded_player_keeps_only_this_clubs_line(tmp_path, routed):
    client, _ = _squad(tmp_path, routed)
    stat_calls = [url for url in routed.calls if "/stats?" in url]
    assert stat_calls and all("&teamId=512&" in url for url in stat_calls)


def test_team_leaders_are_flat_season_lines(tmp_path, routed):
    leaders = _client(tmp_path, routed).get_baseball_team_leaders(512, SEASON)
    assert leaders["690291"]["HR"] == 22 and leaders["690291"]["vsL.AB"] == 125
    assert leaders["690291"]["fielding.putouts"] == 437 and leaders["690291"]["pos.1B"] == 55
    assert "ERA" in leaders["605218"]


def test_lineup_is_left_to_the_patcher(tmp_path, routed):
    assert _client(tmp_path, routed).get_baseball_lineup(512, SEASON) == []


def test_a_season_without_games_gives_no_clubs_and_says_so(tmp_path):
    said = []

    def transport(url, headers, timeout):
        return b'{"teams": []}'

    assert _client(tmp_path, transport, "lmb", said.append).teams(2027) == []
    assert any("no clubs" in line for line in said)


def test_missing_keys_raise_api_error_naming_the_url(tmp_path):
    def transport(url, headers, timeout):
        return b"{}"

    with pytest.raises(ApiError, match="statsapi.mlb.com"):
        _client(tmp_path, transport).teams(SEASON)


def test_unknown_league_raises_value_error(tmp_path):
    with pytest.raises(ValueError):
        StatsApiClient("kbo", str(tmp_path))


def test_every_call_threads_the_transport(tmp_path, monkeypatch):
    from retro_roster_patcher.sports import _http

    def forbidden(url, headers, timeout):
        raise AssertionError(f"default transport used for {url}")

    monkeypatch.setattr(_http, "default_transport", forbidden)
    urls = []

    def stub(url, headers, timeout):
        urls.append(url)
        return b'{"teams": [], "roster": [], "stats": []}'

    client = _client(tmp_path, stub)
    client.teams(SEASON)
    client.get_baseball_squad(512, SEASON)
    assert urls[0].endswith("teams?sportId=11&season=2026") and len(urls) == 8


def test_a_player_on_two_clubs_reads_each_clubs_own_line(tmp_path):
    import json

    def body(url):
        team = 1 if "teamId=1&" in url or "/teams/1/" in url else 2
        if "/roster" in url:
            return {
                "roster": [
                    {"person": {"id": 7, "fullName": "Seven"}, "position": {"abbreviation": "SS"}}
                ]
            }
        if "group=fielding" in url:
            stat = {"gamesPlayed": 5 * team, "putOuts": 10 * team}
            pos = {"abbreviation": "SS" if team == 1 else "2B"}
            return {"stats": [{"splits": [{"player": {"id": 7}, "stat": stat, "position": pos}]}]}
        if "stats=season&group=hitting" in url:
            return {"stats": [{"splits": [{"player": {"id": 7}, "stat": {"homeRuns": team}}]}]}
        return {"stats": [{"splits": []}]}

    def transport(url, headers, timeout):
        return json.dumps(body(url)).encode()

    client = _client(tmp_path, transport)
    client.get_baseball_squad(1, SEASON)
    client.get_baseball_squad(2, SEASON)
    client.get_baseball_squad(1, SEASON)
    line = client.get_baseball_athlete_stats(7, SEASON)
    assert line["batting"]["HR"] == 1 and line["fielding"]["putouts"] == 10
    assert "As 2B" not in client.get_baseball_splits(7, SEASON)
    client.get_baseball_squad(2, SEASON)
    assert client.get_baseball_athlete_stats(7, SEASON)["fielding"]["putouts"] == 20
