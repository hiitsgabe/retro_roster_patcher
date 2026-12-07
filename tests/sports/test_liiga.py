"""The Liiga client against recorded 2026-27 responses (trimmed to Tappara and Jokerit)."""

import pytest

from retro_roster_patcher.core.errors import ApiError
from retro_roster_patcher.sports.liiga import LiigaClient
from retro_roster_patcher.sports.models import Player, Team

TAPPARA = Team(id=362185137, name="Tappara", code="TAP", league="liiga")


def _client(tmp_path, transport):
    return LiigaClient(str(tmp_path), transport=transport)


def test_teams_come_from_the_games_with_logo_city_and_rink(tmp_path, routed):
    teams = {t.name: t for t in _client(tmp_path, routed).teams(2026)}
    assert len(teams) == 17
    assert teams["Tappara"] == Team(
        id=362185137,
        name="Tappara",
        short_name="Tappara",
        code="TAP",
        logo_url=teams["Tappara"].logo_url,
        league="liiga",
        city="Tampere",
        nickname="Tappara",
        arena="Tampereen Kansi Areena",
    )
    assert teams["Tappara"].logo_url.startswith("https://cdn.builder.io/")
    assert teams["Jokerit"].code == "JOK" and teams["Jokerit"].city == "Helsinki"


def test_season_2026_asks_for_2027(tmp_path, routed):
    _client(tmp_path, routed).teams(2026)
    assert any(url.endswith("games?tournament=runkosarja&season=2027") for url in routed.calls)
    assert all("/2027/2027/" in url for url in routed.calls if "/stats/" in url)


def test_squad_parses_a_goalie_and_leaves_out_the_removed(tmp_path, routed):
    players = {p.id: p for p in _client(tmp_path, routed).squad(TAPPARA, 2026)}
    assert players[22558763] == Player(
        id=22558763,
        name="Juha Metsola",
        first_name="Juha",
        last_name="Metsola",
        nationality="FIN",
        position="G",
        number=77,
        photo_url="https://liiga-backend-prod.s3.eu-north-1.amazonaws.com/2027/362185137%3Atappara/22558763.png",
        birth_date="1989-02-24",
        birth_city="Tampere",
        weight=pytest.approx(160.9, abs=0.1),
        handedness="L",
        height=pytest.approx(69.7, abs=0.1),
    )
    assert 25655472 not in players


def test_forwards_split_into_centres_by_faceoffs_and_wings_by_hand(tmp_path, routed):
    players = _client(tmp_path, routed).squad(TAPPARA, 2026)
    forwards = [p for p in players if p.position in ("C", "LW", "RW")]
    centres = [p for p in forwards if p.position == "C"]
    assert 40382966 in {p.id for p in centres}  # Suvanto, 19 faceoffs a game
    assert len(centres) == round(len(forwards) / 3)
    assert all(
        p.position == ("LW" if p.handedness == "L" else "RW") for p in forwards if p not in centres
    )


def test_leaders_use_the_nhl_clients_keys(tmp_path, routed):
    lines = _client(tmp_path, routed).leaders(TAPPARA, 2026)
    assert lines["31574013"] == {
        "GP": 27,
        "G": 6,
        "A": 13,
        "PTS": 19,
        "+/-": 6,
        "PIM": 16,
        "S": 90,
        "TOI": pytest.approx(1084.04, abs=0.01),
    }
    assert lines["22558763"] == {
        "GP": 23,
        "W": 3,
        "L": 5,
        "GAA": pytest.approx(2.4736, abs=1e-4),
        "SV%": pytest.approx(0.8884),
        "SO": 1,
        "SV": 215,
        "GA": 27,
    }


def test_missing_keys_raise_api_error_naming_the_url(tmp_path):
    def empty(url, headers, timeout):
        return b"{}"

    with pytest.raises(ApiError, match="liiga.fi"):
        _client(tmp_path, empty).teams(2026)


def test_codes_are_ascii_and_none_reads_as_a_rude_word():
    from retro_roster_patcher.sports.liiga import ascii_code

    assert ascii_code("ÄSS") == "ASA"
    assert ascii_code("KÄR") == "KAR"
    assert ascii_code("TAP") == "TAP"
