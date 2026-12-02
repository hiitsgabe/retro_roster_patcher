"""`WRStatMapper`: names, season lines, league-ranked ratings and defaults."""

import dataclasses

import pytest

from retro_roster_patcher.games.kgj_wr_snes.stat_mapper import (
    BATTER_DEFAULTS,
    PITCHER_DEFAULTS,
    RETAIL_BATTER,
    RETAIL_GLOVE,
    RETAIL_PITCHER,
    SPECIAL_VALUES,
    WRStatMapper,
    fold_name,
)
from retro_roster_patcher.sports.models import Player

JUDGE_LINE = {
    "GP": 150, "AB": 550, "R": 120, "H": 170, "2B": 30, "3B": 1, "HR": 50, "RBI": 120,
    "BB": 100, "SB": 10, "AVG": 0.309, "SLG": 0.650, "PA": 660,
}  # fmt: skip
JUDGE_SPLITS = {
    "vsL.AVG": 0.350,
    "vsL.H": 50,
    "vsL.AB": 143,
    "vsR.AVG": 0.295,
    "vsR.H": 120,
    "vsR.AB": 407,
}
WEAK_LINE = {**JUDGE_LINE, "H": 110, "HR": 5, "SLG": 0.300, "AVG": 0.200, "SB": 0}
CLOSER_LINE = {
    "GP": 60,
    "IP": 60.1,
    "H": 40,
    "ER": 15,
    "R": 17,
    "BB": 20,
    "K": 80,
    "ERA": 2.25,
    "W": 4,
    "L": 2,
    "SV": 35,
}
WILD_LINE = {
    "GP": 30,
    "GS": 30,
    "IP": 150.0,
    "H": 170,
    "ER": 100,
    "BB": 100,
    "K": 80,
    "ERA": 6.0,
    "W": 4,
    "L": 15,
}


def _player(pid, name, position, bats="R", throws="R"):
    return Player(id=pid, name=name, position=position, bats=bats, handedness=throws)


def test_fold_name_keeps_full_names_under_fifteen_and_shortens_the_rest():
    assert fold_name("Ken Griffey Jr.") == "KEN GRIFFEY JR"
    assert fold_name("José Ramírez") == "JOSE RAMIREZ"
    assert fold_name("Giancarlo Stanton") == "G STANTON"
    assert fold_name("Vladimir Guerrero Jr.") == "V GUERRERO JR"
    assert fold_name("Ryan O'Hearn") == "RYAN O'HEARN"
    assert fold_name("X Yastrzemskiyastrzemski") == "X YASTRZEMSKIY"
    assert len(fold_name("Simeon Woods Richardson")) <= 14
    assert fold_name("") == "A PLAYER"


def test_retail_spreads_cover_the_cartridges_clubs():
    assert all(sum(c) == 420 for c in RETAIL_BATTER.values())
    assert sum(RETAIL_PITCHER["stamina_sp"]) == sum(RETAIL_PITCHER["stamina_rp"]) == 140
    assert all(sum(RETAIL_PITCHER[g]) == 280 for g in ("control", "velocity"))
    assert sum(sum(c) for c in RETAIL_GLOVE["arm"].values()) == 420
    assert set(RETAIL_GLOVE["arm"]) == set(RETAIL_GLOVE["fielding"]) == set(BATTER_DEFAULTS)


def test_map_batter_writes_the_season_line_and_ranks_against_the_league():
    judge = _player(1, "Aaron Judge", "RF")
    scrub = _player(2, "A Scrub", "RF", bats="L")
    m = WRStatMapper()
    league = m.league([(judge, JUDGE_LINE, {}, JUDGE_SPLITS), (scrub, WEAK_LINE, {}, {})])
    b = m.map_batter(judge, JUDGE_LINE, {}, JUDGE_SPLITS, league)
    assert (b.name, b.position, b.bats, b.avg, b.slg) == ("AARON JUDGE", "RF", "R", 309, 650)
    assert (b.games, b.at_bats, b.runs, b.hits, b.doubles, b.triples) == (150, 550, 120, 170, 30, 1)
    assert (b.home_runs, b.rbi, b.walks, b.steals, b.player_id) == (50, 120, 100, 10, 1)
    s = m.map_batter(scrub, WEAK_LINE, {}, {}, league)
    assert b.ratings.power > s.ratings.power
    assert b.ratings.hit_l > s.ratings.hit_l and b.ratings.hit_r > s.ratings.hit_r
    assert b.ratings.speed > s.ratings.speed
    assert 0 <= b.ratings.power <= 15 and s.bats == "L"


def test_map_batter_ranks_the_glove_within_the_position_on_its_own_spread():
    gold = _player(1, "Gold Glove", "SS")
    iron = _player(2, "Iron Glove", "SS")
    m = WRStatMapper()
    lines = [
        (gold, JUDGE_LINE, {"DWAR": 2.5, "FIP": 1300.0}, {}),
        (iron, JUDGE_LINE, {"DWAR": -1.5, "FIP": 1300.0}, {}),
    ]
    league = m.league(lines)
    g = m.map_batter(gold, JUDGE_LINE, {"DWAR": 2.5, "FIP": 1300.0}, {}, league)
    i = m.map_batter(iron, JUDGE_LINE, {"DWAR": -1.5, "FIP": 1300.0}, {}, league)
    assert g.ratings.fielding > i.ratings.fielding and g.ratings.arm > i.ratings.arm


def test_map_batter_without_a_line_writes_the_position_defaults():
    p = _player(3, "No Line", "C")
    b = WRStatMapper().map_batter(p, {}, {}, {}, None)
    assert b.ratings == BATTER_DEFAULTS["C"] and b.ratings is not BATTER_DEFAULTS["C"]
    assert (b.avg, b.slg, b.at_bats, b.hits, b.games) == (250, 350, 0, 0, 0)


def test_a_small_sample_keeps_the_position_defaults_but_the_line():
    p = _player(3, "Hot Start", "1B")
    hot = {"PA": 12, "AB": 10, "H": 6, "AVG": 0.600, "SLG": 1.200, "SB": 3, "HR": 2}
    b = WRStatMapper().map_batter(p, hot, {}, {}, None)
    assert b.ratings == BATTER_DEFAULTS["1B"]
    assert (b.avg, b.hits, b.home_runs) == (600, 6, 2)


def test_generic_and_pitcher_positions_fall_back_to_a_card_position():
    m = WRStatMapper()
    assert m.map_batter(_player(1, "A", "OF"), {}, {}, {}, None).position == "CF"
    assert m.map_batter(_player(2, "B", "IF"), {}, {}, {}, None).position == "2B"
    assert m.map_batter(_player(3, "C", "SP"), {}, {}, {}, None).position == "DH"
    assert m.map_batter(_player(4, "D", "C", bats="B"), {}, {}, {}, None).bats == "S"


def test_map_pitcher_marks_relievers_and_writes_the_card_figures():
    p = _player(4, "Closer Guy", "RP", throws="L")
    r = WRStatMapper().map_pitcher(p, CLOSER_LINE, is_starter=False, league=None)
    assert (r.name, r.throws, r.wins, r.losses, r.saves, r.reliever) == (
        "CLOSER GUY",
        "L",
        4,
        2,
        35,
        True,
    )
    assert (r.era, r.innings, r.games, r.hits, r.runs, r.walks, r.strikeouts) == (
        225,
        60,
        60,
        40,
        15,
        20,
        80,
    )
    assert (r.br9, r.so9) == (895, 1193)
    assert r.special in SPECIAL_VALUES
    assert (r.ratings.fielding, r.ratings.throw) == (
        PITCHER_DEFAULTS["RP"].fielding,
        PITCHER_DEFAULTS["RP"].throw,
    )
    assert r.ratings.spare == 0


def test_map_pitcher_ranks_control_velocity_and_stamina_against_the_league():
    ace = _player(5, "Ace", "SP")
    wild = _player(6, "Wild", "SP")
    ace_line = {
        "GP": 30,
        "GS": 30,
        "IP": 210.0,
        "H": 150,
        "ER": 45,
        "BB": 30,
        "K": 280,
        "ERA": 1.9,
        "W": 18,
        "L": 5,
    }
    m = WRStatMapper()
    league = m.league([(ace, ace_line, {}, {}), (wild, WILD_LINE, {}, {})])
    a = m.map_pitcher(ace, ace_line, True, league)
    w = m.map_pitcher(wild, WILD_LINE, True, league)
    assert a.ratings.control > w.ratings.control
    assert a.ratings.velocity > w.ratings.velocity
    assert a.ratings.stamina > w.ratings.stamina
    assert not a.reliever


def test_too_few_innings_keep_the_pitching_defaults_and_a_missing_line_its_figures():
    p = _player(7, "Cup Of Coffee", "RP")
    r = WRStatMapper().map_pitcher(p, {"IP": 3.0, "K": 9, "BB": 0, "GP": 3}, False, None)
    assert dataclasses.replace(r.ratings, spare=0) == PITCHER_DEFAULTS["RP"]
    empty = WRStatMapper().map_pitcher(p, {}, True, None)
    assert (empty.era, empty.br9, empty.so9, empty.innings, empty.wins) == (400, 1200, 700, 0, 0)
    assert empty.ratings == PITCHER_DEFAULTS["SP"] and empty.ratings is not PITCHER_DEFAULTS["SP"]


def test_get_team_slot_follows_the_cartridges_order():
    m = WRStatMapper()
    assert (m.get_team_slot("COL"), m.get_team_slot("hou"), m.get_team_slot("TB")) == (0, 21, 30)
    assert m.get_team_slot("XYZ") is None


@pytest.mark.parametrize(
    "name", ["Ken Griffey Jr.", "Giancarlo Stanton", "Simeon Woods Richardson"]
)
def test_every_folded_name_fits_the_record(name):
    assert len(fold_name(name).encode()) <= 14
