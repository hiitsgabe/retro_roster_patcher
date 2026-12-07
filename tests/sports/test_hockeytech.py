"""The HockeyTech client (AHL, OHL, WHL, QMJHL, ECHL) against recorded AHL responses."""

import pytest

from retro_roster_patcher.core.errors import ApiError
from retro_roster_patcher.sports.hockeytech import AHL_PARENTS, HockeyTechClient
from retro_roster_patcher.sports.models import Player, Team

ABBOTSFORD = Team(id=440, name="Abbotsford Canucks")


def _client(tmp_path, transport):
    return HockeyTechClient("ahl", str(tmp_path), transport=transport)


def test_teams_parse_codes_names_logos_and_parents(tmp_path, routed):
    teams = _client(tmp_path, routed).teams(2026)
    assert len(teams) == 32
    assert teams[0] == Team(
        id=440,
        name="Abbotsford Canucks",
        short_name="Canucks",
        code="ABB",
        logo_url="https://assets.leaguestat.com/ahl/logos/440.png",
        league="ahl",
        slot_code="VAN",
        city="Abbotsford",
        nickname="Canucks",
    )
    assert all(t.slot_code for t in teams)


def test_every_parent_is_a_different_nhl_club():
    assert len(AHL_PARENTS) == 32
    assert len(set(AHL_PARENTS.values())) == 32


def test_squad_parses_positions_numbers_birth_hand_photo(tmp_path, routed):
    players = {p.id: p for p in _client(tmp_path, routed).squad(ABBOTSFORD, 2026)}
    assert players[10146] == Player(
        id=10146,
        name="Joe Arntsen",
        first_name="Joe",
        last_name="Arntsen",
        position="D",
        number=3,
        photo_url="https://assets.leaguestat.com/ahl/240x240/10146.jpg",
        birth_date="2003-05-22",
        weight=210.0,
        handedness="L",
        height=75.0,
    )
    assert players[9983].position == "G" and players[9983].number == 60
    assert all(p.name for p in players.values())


def test_leaders_use_the_nhl_clients_keys(tmp_path, routed):
    lines = _client(tmp_path, routed).leaders(ABBOTSFORD, 2026)
    assert lines["7669"] == {"GP": 24, "G": 5, "A": 12, "PTS": 17, "+/-": 0, "PIM": 4, "S": 65}
    assert lines["9983"] == {
        "GP": 16,
        "W": 8,
        "L": 4,
        "GAA": 2.6,
        "SV%": 0.901,
        "SO": 0,
        "SV": 381,
        "GA": 42,
    }


def test_stats_for_a_player_not_on_the_roster_are_kept_by_id(tmp_path, routed):
    client = _client(tmp_path, routed)
    roster = {str(p.id) for p in client.squad(ABBOTSFORD, 2026)}
    lines = client.leaders(ABBOTSFORD, 2026)
    assert set(lines) - roster


def test_a_second_call_reads_the_cache(tmp_path, routed):
    client = _client(tmp_path, routed)
    client.teams(2026)
    before = len(routed.calls)
    client.teams(2026)
    assert len(routed.calls) == before


def test_a_season_the_league_has_not_got_raises(tmp_path, routed):
    with pytest.raises(ApiError, match="1990-91"):
        _client(tmp_path, routed).teams(1990)


def test_unknown_league_raises_value_error(tmp_path):
    with pytest.raises(ValueError):
        HockeyTechClient("nhl", str(tmp_path))


def test_missing_keys_raise_api_error_naming_the_url(tmp_path):
    def empty(url, headers, timeout):
        return b"{}"

    with pytest.raises(ApiError, match="lscluster.hockeytech.com"):
        _client(tmp_path, empty).teams(2026)


def test_forwards_filed_as_f_are_split_so_a_third_play_centre(tmp_path, routed):
    import json

    def all_f(url, headers, timeout):
        body = routed(url, headers, timeout)
        if "view=roster" not in url:
            return body
        data = json.loads(body)
        for row in data["SiteKit"]["Roster"]:
            if isinstance(row, dict) and row.get("position") in ("C", "LW", "RW"):
                row["position"] = "F"
        return json.dumps(data).encode()

    players = _client(tmp_path, all_f).squad(ABBOTSFORD, 2026)
    forwards = [p for p in players if p.position not in ("D", "G")]
    assert {p.position for p in forwards} <= {"C", "LW", "RW"}
    assert len([p for p in forwards if p.position == "C"]) == round(len(forwards) / 3)
    assert all(
        p.position == {"L": "LW", "R": "RW"}[p.handedness] for p in forwards if p.position != "C"
    )


@pytest.mark.parametrize("name", ["2026 - 27 Regular Season", "2026-27 | Regular Season"])
def test_a_season_named_with_spaces_or_a_bar_is_found(tmp_path, name):
    import json

    def seasons(url, headers, timeout):
        rows = [{"season_id": "7", "season_name": "2026-27 Playoffs"}]
        rows.append({"season_id": "9", "season_name": name})
        return json.dumps({"SiteKit": {"Seasons": rows}}).encode()

    assert HockeyTechClient("whl", str(tmp_path), transport=seasons).season_id(2026) == "9"
