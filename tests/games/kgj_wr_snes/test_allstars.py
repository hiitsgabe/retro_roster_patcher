"""`allstars.build`: each league's best patched players."""

import dataclasses

from retro_roster_patcher.core.models import MappedRosters
from retro_roster_patcher.games.kgj_wr_snes import allstars
from retro_roster_patcher.games.kgj_wr_snes.models import (
    AL_ALL_STARS,
    NL_ALL_STARS,
    WRBatter,
    WRBatterRatings,
    WRPitcher,
    WRPitcherRatings,
    WRTeamRecord,
)
from retro_roster_patcher.games.kgj_wr_snes.patcher import KGJWRPatcher
from retro_roster_patcher.games.kgj_wr_snes.rom_reader import WRRomReader
from tests.fixtures import synthetic_wr_rom as fixture

POSITIONS = ("C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "DH")


def _batter(name, position, level):
    return WRBatter(
        name=name, position=position, bats="R", games=1, at_bats=1, runs=0, hits=0, doubles=0,
        triples=0, home_runs=0, rbi=0, walks=0, steals=0, avg=250, slg=350,
        ratings=WRBatterRatings(level, level, level, level, level, level),
    )  # fmt: skip


def _pitcher(name, era, level, reliever):
    return WRPitcher(
        name=name, throws="R", wins=0, losses=0, saves=0, games=30, innings=100, hits=0, runs=0,
        walks=0, strikeouts=0, era=era, br9=1000, so9=800, special=4,
        ratings=WRPitcherRatings(level, level, level, 0, level, level), reliever=reliever,
    )  # fmt: skip


def _club(slot, level):
    """A club whose every batter and pitcher sits at `level`; names carry the slot."""
    batters = [_batter(f"S{slot}B{i}", POSITIONS[i % 9], level) for i in range(15)]
    pitchers = [_pitcher(f"S{slot}P{i}", 500 - level * 10 - i, level, i >= 5) for i in range(10)]
    return WRTeamRecord(index=slot, name=f"Club {slot}", batters=batters, pitchers=pitchers)


def test_build_takes_the_best_at_each_position_from_each_league():
    teams = {0: _club(0, 12), 1: _club(1, 6), 16: _club(16, 9), 30: _club(30, 14)}
    nl, al = allstars.build(teams)
    assert nl is not None and al is not None
    assert (nl.name, al.name, nl.index, al.index) == (
        "NL All-Stars",
        "AL All-Stars",
        NL_ALL_STARS,
        AL_ALL_STARS,
    )
    assert len(nl.batters) == 15 and len(nl.pitchers) == 10
    assert sorted(b.position for b in nl.batters[:9]) == sorted(POSITIONS)
    assert all(b.name.startswith("S0") for b in nl.batters[:9])
    assert all(b.name.startswith("S30") for b in al.batters[:9])
    assert all(not b.name.startswith("S16") and not b.name.startswith("S30") for b in nl.batters)
    assert [p.reliever for p in nl.pitchers] == [False] * 5 + [True] * 5
    assert nl.pitchers[0].era <= nl.pitchers[4].era
    assert all(p.name.startswith("S0") for p in nl.pitchers)


def test_build_with_one_league_mapped_returns_none_for_the_other():
    nl, al = allstars.build({16: _club(16, 9), 17: _club(17, 8)})
    assert nl is None and al is not None
    assert allstars.build({}) == (None, None)


def test_a_short_league_repeats_nobody_and_leaves_the_rest_empty():
    club = _club(0, 9)
    club.batters = club.batters[:5]
    club.pitchers = club.pitchers[:3]
    nl, _ = allstars.build({0: club})
    assert nl is not None
    assert sorted(b.name for b in nl.batters if b) == [f"S0B{i}" for i in range(5)]
    assert sum(b is None for b in nl.batters) == 10
    assert sum(p is None for p in nl.pitchers) == 7


def test_patch_writes_the_all_star_slots(tmp_path):
    rom = tmp_path / "wr.sfc"
    rom.write_bytes(fixture.build())
    out = tmp_path / "out.sfc"
    teams = {0: _club(0, 12), 16: _club(16, 9)}
    KGJWRPatcher(tmp_path).patch(
        rom_path=rom,
        output_path=out,
        rosters=MappedRosters(game_id="kgj-wr-snes", teams=teams),
        looks=False,
    )
    r = WRRomReader(str(out))
    assert r.load() and r.validate()
    assert r.read_batter(NL_ALL_STARS, 0).name.startswith("S0B")
    assert r.read_batter(AL_ALL_STARS, 0).name.startswith("S16B")
    assert r.read_pitcher(AL_ALL_STARS, 9).name.startswith("S16P")


def test_the_all_stars_are_copies_not_the_clubs_records():
    club = _club(0, 12)
    nl, _ = allstars.build({0: club})
    assert nl is not None
    nl.batters[0] = dataclasses.replace(nl.batters[0], name="CHANGED")
    assert club.batters[0].name != "CHANGED"


def test_a_pitcher_without_innings_does_not_take_the_rotation_on_a_blank_era():
    club = _club(0, 9)
    club.pitchers[0] = dataclasses.replace(club.pitchers[0], name="CUP OF COFFEE", era=0, innings=2)
    nl, _ = allstars.build({0: club})
    assert nl is not None
    assert [p.name for p in nl.pitchers[:5] if p] == [f"S0P{i}" for i in (4, 3, 2, 1)] + [
        "CUP OF COFFEE"
    ]
