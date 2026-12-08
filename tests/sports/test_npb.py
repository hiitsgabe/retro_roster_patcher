"""The NPB client against the Giants' recorded 2026 pages (and 2025's batting page)."""

import pytest

from retro_roster_patcher.core.errors import ApiError
from retro_roster_patcher.sports.npb import CLUBS, NpbClient

SEASON = 2026


def _client(tmp_path, transport, on_status=None):
    return NpbClient(str(tmp_path), on_status, transport=transport)


def _giants(tmp_path, transport):
    client = _client(tmp_path, transport)
    team = next(t for t in client.teams(SEASON) if t.code == "YOM")
    return client, team, {p.name: p for p in client.get_baseball_squad(team.id, SEASON)}


def test_twelve_clubs_with_codes_and_logos(tmp_path, routed):
    teams = _client(tmp_path, routed).teams(SEASON)
    assert len(teams) == 12 and len(CLUBS) == 12
    giants = next(t for t in teams if t.code == "YOM")
    assert (giants.name, giants.city, giants.nickname, giants.league) == (
        "Yomiuri Giants",
        "Yomiuri",
        "Giants",
        "npb",
    )
    assert giants.logo_url == "https://p.npb.jp/img/common/logo/2026/logo_g_l.gif"
    assert len({t.id for t in teams}) == 12 and routed.calls == []


def test_squad_reads_the_years_stat_pages(tmp_path, routed):
    _, _, players = _giants(tmp_path, routed)
    dalbec = players["Bobby Dalbec"]
    assert dalbec.id == 63565152 and dalbec.number == 29
    assert (dalbec.first_name, dalbec.last_name) == ("Bobby", "Dalbec")
    assert (dalbec.handedness, dalbec.bats) == ("R", "R")
    assert dalbec.height == pytest.approx(191 / 2.54, abs=0.1)
    assert dalbec.weight == pytest.approx(102 * 2.20462, abs=0.1)
    assert dalbec.birth_date == "1995-06-29"
    assert dalbec.photo_url == "https://p.npb.jp/players_photo/2026/180/g/029_63565152.jpg"
    assert players["Yuta Izuguchi"].bats == "L"
    assert all(url.endswith(("idb1_g.html", "idp1_g.html", "rst_g.html")) for url in routed.calls)


def test_pitcher_roles_from_innings_a_game(tmp_path, routed):
    _, _, players = _giants(tmp_path, routed)
    assert players["Haruto Inoue"].position == "SP"  # 147 innings in 23 games
    assert players["Hiromasa Funabasama"].position == "RP"  # 35.1 in 50


def test_fielders_get_a_position_of_their_group(tmp_path, routed):
    _, _, players = _giants(tmp_path, routed)
    fielders = [p for p in players.values() if p.position not in ("SP", "RP")]
    assert {p.position for p in fielders} <= {"C", "1B", "2B", "3B", "SS", "LF", "CF", "RF"}
    assert players["Bobby Dalbec"].position in ("1B", "2B", "3B", "SS")


def test_athlete_stats_use_espn_keys(tmp_path, routed):
    client, _, players = _giants(tmp_path, routed)
    batting = client.get_baseball_athlete_stats(players["Bobby Dalbec"].id, SEASON)["batting"]
    assert batting["GP"] == 135 and batting["PA"] == 543 and batting["AB"] == 492
    assert batting["HR"] == 25 and batting["AVG"] == pytest.approx(0.252)
    assert batting["SO"] == batting["strikeouts"]
    pitching = client.get_baseball_athlete_stats(players["Haruto Inoue"].id, SEASON)["pitching"]
    assert pitching["IP"] == 147 and pitching["GP"] == 23 and pitching["W"] == 10
    assert {"ERA", "K", "BB", "SV", "L", "TBF"} <= set(pitching)


def test_splits_share_out_the_season_line(tmp_path, routed):
    client, _, players = _giants(tmp_path, routed)
    splits = client.get_baseball_splits(players["Bobby Dalbec"].id, SEASON)
    left, right = splits["vs. Left"], splits["vs. Right"]
    assert left["AB"] == round(492 * 0.28) and left["AB"] + right["AB"] == 492
    assert left["HR"] + right["HR"] == 25
    assert left["AVG"] == right["AVG"] == pytest.approx(0.252)


def test_team_leaders_are_flat_season_lines(tmp_path, routed):
    client, team, players = _giants(tmp_path, routed)
    leaders = client.get_baseball_team_leaders(team.id, SEASON)
    assert leaders[str(players["Bobby Dalbec"].id)]["HR"] == 25
    assert client.get_baseball_lineup(team.id, SEASON) == []


def test_the_2025_page_layout_parses_too():
    from retro_roster_patcher.sports.npb import stat_rows
    from tests.sports.conftest import FIXTURES

    rows = stat_rows((FIXTURES / "npb_batting_g_2025.html").read_text())
    okamoto = rows["Okamoto, Kazuma"]
    assert okamoto["G"] == 69 and okamoto["HR"] == 15 and okamoto["AVG"] == pytest.approx(0.327)


def test_a_season_with_no_pages_gives_empty_squads_and_says_so(tmp_path):
    said = []

    def transport(url, headers, timeout):
        raise ApiError(f"HTTP 404 Not Found from {url}: ...")

    client = _client(tmp_path, transport, said.append)
    team = client.teams(2027)[0]
    assert client.get_baseball_squad(team.id, 2027) == []
    assert any("no games" in line for line in said)


def test_a_changed_page_raises_api_error_naming_the_url(tmp_path):
    def transport(url, headers, timeout):
        return b"<html><body>moved</body></html>"

    client = _client(tmp_path, transport)
    with pytest.raises(ApiError, match="npb.jp"):
        client.get_baseball_squad(client.teams(SEASON)[0].id, SEASON)


def test_a_player_on_two_clubs_reads_each_clubs_own_line(tmp_path, monkeypatch):
    import retro_roster_patcher.sports.npb as npb

    def rows(page):
        if "idb1_" not in page:
            return {}
        return {"Doe, John": {"G": 10.0, "PA": 40.0, "HR": 1.0 if "idb1_g" in page else 2.0}}

    monkeypatch.setattr(npb, "stat_rows", rows)
    client = _client(tmp_path, lambda url, headers, timeout: url.encode())
    giants, tigers = (t for t in client.teams(SEASON) if t.code in ("YOM", "HAN"))
    (doe,) = client.get_baseball_squad(giants.id, SEASON)
    client.get_baseball_squad(tigers.id, SEASON)
    client.get_baseball_squad(giants.id, SEASON)
    assert client.get_baseball_athlete_stats(doe.id, SEASON)["batting"]["HR"] == 1
    client.get_baseball_squad(tigers.id, SEASON)
    assert client.get_baseball_athlete_stats(doe.id, SEASON)["batting"]["HR"] == 2
