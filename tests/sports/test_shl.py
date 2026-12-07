"""The SHL client against recorded 2026-27 responses (stats trimmed to Brynäs)."""

import zlib

import pytest

from retro_roster_patcher.core.errors import ApiError, CapabilityError
from retro_roster_patcher.sports.models import Player, Team
from retro_roster_patcher.sports.shl import CLUBS, ShlClient

BRYNAS = Team(id=zlib.crc32(b"1ab8-1ab8bfj7N"), name="Brynäs IF", code="BIF", league="shl")


def _client(tmp_path, transport):
    return ShlClient(str(tmp_path), transport=transport)


def test_teams_carry_code_city_rink_and_a_png_logo(tmp_path, routed):
    teams = {t.code: t for t in _client(tmp_path, routed).teams(2026)}
    assert len(teams) == 14
    assert set(teams) == set(CLUBS)
    assert teams["BIF"] == Team(
        id=zlib.crc32(b"1ab8-1ab8bfj7N"),
        name="Brynäs IF",
        short_name="Brynäs",
        code="BIF",
        logo_url=CLUBS["BIF"][2],
        league="shl",
        city="Gävle",
        nickname="Brynäs",
        arena="Monitor ERP Arena",
    )
    assert all(t.logo_url.endswith(".png") for t in teams.values())


def test_squad_takes_positions_and_hands_from_the_stats(tmp_path, routed):
    players = {p.name: p for p in _client(tmp_path, routed).squad(BRYNAS, 2026)}
    chrona = players["Magnus Chrona"]
    assert chrona == Player(
        id=zlib.crc32(b"m18qccm2iz"),
        name="Magnus Chrona",
        first_name="Magnus",
        last_name="Chrona",
        nationality="SE",
        position="G",
        number=30,
        photo_url=chrona.photo_url,
        birth_date="2000-08-28",
        weight=pytest.approx(216.1, abs=0.1),
        height=pytest.approx(78.0, abs=0.1),
    )
    assert chrona.photo_url.startswith("https://s8y-cdn-sp-photos.imgix.net/")
    assert players["Axel Rindell"].position == "D"
    assert players["Kieffer Bellows"].handedness == "L"
    forwards = [p for p in players.values() if p.position in ("C", "LW", "RW")]
    assert len([p for p in forwards if p.position == "C"]) == round(len(forwards) / 3)


def test_leaders_use_the_nhl_clients_keys(tmp_path, routed):
    lines = _client(tmp_path, routed).leaders(BRYNAS, 2026)
    assert lines[str(zlib.crc32(b"rd3vuvj8bf"))] == {
        "GP": 22,
        "G": 12,
        "A": 6,
        "PTS": 18,
        "+/-": 5,
        "PIM": 10,
        "S": 82,
        "TOI": 1210,
    }
    assert lines[str(zlib.crc32(b"m18qccm2iz"))] == {
        "GP": 13,
        "W": 5,
        "L": 6,
        "GAA": 2.38,
        "SV%": pytest.approx(0.895),
        "SO": 0,
        "SV": 213,
        "GA": 25,
    }


def test_another_season_is_refused(tmp_path, routed):
    with pytest.raises(CapabilityError, match="current season"):
        _client(tmp_path, routed).teams(2024)


def test_missing_keys_raise_api_error_naming_the_url(tmp_path):
    def empty(url, headers, timeout):
        return b"{}"

    with pytest.raises(ApiError, match="shl.se"):
        _client(tmp_path, empty).teams(2026)
