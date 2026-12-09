"""Other leagues' clubs laid over a hockey game's slots."""

import pytest

from retro_roster_patcher.core import league_slots
from retro_roster_patcher.core.errors import CapabilityError
from retro_roster_patcher.sports.hockeytech import HockeyTechClient
from retro_roster_patcher.sports.liiga import LiigaClient
from retro_roster_patcher.sports.models import Team, TeamRoster
from retro_roster_patcher.sports.shl import ShlClient

SLOTS = ["ANA", "BOS", "BUF", "CGY", "TOR", "VAN"]
ALIASES = {"LA": "LAK"}


def slot_of(code):
    code = ALIASES.get(code, code)
    return SLOTS.index(code) if code in SLOTS else None


def nhl():
    return [TeamRoster(team=Team(id=i, name=f"NHL {c}", code=c)) for i, c in enumerate(SLOTS)]


def foreign(league, names, parents=()):
    parents = dict(parents)
    return [
        TeamRoster(
            team=Team(
                id=100 + i, name=n, code=n[:3].upper(), league=league, slot_code=parents.get(n, "")
            )
        )
        for i, n in enumerate(names)
    ]


def by_slot(rosters):
    return {r.team.slot_code: (r.team.league, r.team.name) for r in rosters}


def test_ahl_takes_its_parents_slot():
    ahl = foreign("ahl", ["Marlies", "Abbotsford"], {"Marlies": "TOR", "Abbotsford": "VAN"})
    out = by_slot(league_slots.assign(ahl, nhl(), SLOTS, slot_of))
    assert out["TOR"] == ("ahl", "Marlies") and out["VAN"] == ("ahl", "Abbotsford")
    assert out["ANA"] == ("", "NHL ANA")
    assert len(out) == len(SLOTS)


def test_liiga_fills_slots_in_order_and_the_nhl_keeps_the_rest():
    out = by_slot(league_slots.assign(foreign("liiga", ["TPS", "Ilves"]), nhl(), SLOTS, slot_of))
    assert out["ANA"] == ("liiga", "Ilves") and out["BOS"] == ("liiga", "TPS")
    assert [out[c][0] for c in SLOTS[2:]] == ["", "", "", ""]


def test_two_leagues_combine_in_the_order_given():
    rosters = foreign("liiga", ["TPS", "Ilves"]) + foreign("shl", ["Brynäs"])
    out = by_slot(league_slots.assign(rosters, nhl(), SLOTS, slot_of))
    assert [out[c][1] for c in SLOTS[:3]] == ["Ilves", "TPS", "Brynäs"]


def test_too_many_clubs_names_the_ones_left_out():
    rosters = foreign("liiga", [f"Club {k}" for k in range(8)])
    with pytest.raises(CapabilityError, match=r"Club 6.*Club 7.*Name fewer leagues\.$"):
        league_slots.assign(rosters, nhl(), SLOTS, slot_of)


def test_a_foreign_code_equal_to_an_nhl_code_stays_foreign():
    clash = [TeamRoster(team=Team(id=9, name="Toronto Foreign", code="TOR", league="liiga"))]
    out = league_slots.assign(clash, nhl(), SLOTS, slot_of)
    assert by_slot(out)["ANA"] == ("liiga", "Toronto Foreign")
    assert by_slot(out)["TOR"] == ("", "NHL TOR")


def test_an_nhl_alias_finds_its_slot_and_gets_the_canonical_code():
    out = league_slots.assign(
        [],
        [TeamRoster(team=Team(id=1, name="Kings", code="LA"))],
        ["LAK"],
        lambda c: 0 if ALIASES.get(c, c) == "LAK" else None,
    )
    assert out[0].team.slot_code == "LAK" and out[0].team.code == "LA"


def test_the_client_for_each_league(tmp_path):
    assert isinstance(league_slots.client("ahl", str(tmp_path)), HockeyTechClient)
    assert isinstance(league_slots.client("liiga", str(tmp_path)), LiigaClient)
    assert isinstance(league_slots.client("shl", str(tmp_path)), ShlClient)
    with pytest.raises(ValueError):
        league_slots.client("khl", str(tmp_path))


def test_baseball_league_names():
    assert league_slots.BASEBALL == ("aaa", "aa", "a+", "a", "lmb", "npb")
    assert all(name in league_slots.NAMES for name in league_slots.BASEBALL)


def test_the_client_for_each_statsapi_league(tmp_path):
    from retro_roster_patcher.sports.statsapi import StatsApiClient

    for name in ("aaa", "aa", "a+", "a", "lmb"):
        assert isinstance(league_slots.baseball_client(name, str(tmp_path)), StatsApiClient)


def test_the_npb_client(tmp_path):
    from retro_roster_patcher.sports.npb import NpbClient

    assert isinstance(league_slots.baseball_client("npb", str(tmp_path)), NpbClient)
    with pytest.raises(ValueError):
        league_slots.baseball_client("kbo", str(tmp_path))


def test_a_slot_without_a_code_is_never_given():
    codes = ["ANA", "", "BUF"]
    out = league_slots.assign(foreign("liiga", ["Ilves", "Tappara"]), [], codes, slot_of)
    assert sorted(r.team.slot_code for r in out) == ["ANA", "BUF"]


class _League:
    def __init__(self, league, names):
        self.clubs = [
            Team(id=200 + i, name=n, code=n[:3].upper(), league=league) for i, n in enumerate(names)
        ]

    def teams(self, season):
        return self.clubs

    def get_baseball_squad(self, team_id, season):
        return [object()]


def test_baseball_leagues_that_overflow_leave_the_last_named_clubs_out():
    said = []
    clients = {"npb": _League("npb", ["Seibu", "Chunichi"]), "lmb": _League("lmb", list("WVUTSR"))}
    mlb = [r.team for r in nhl()]
    teams = league_slots.baseball_clubs(
        ["npb", "lmb"], clients, mlb, 2026, SLOTS, slot_of, said.append
    )
    assert [(t.league, t.name) for t in teams] == [
        ("npb", "Chunichi"),
        ("npb", "Seibu"),
        ("lmb", "R"),
        ("lmb", "S"),
        ("lmb", "T"),
        ("lmb", "U"),
    ]
    assert said == ["2 clubs do not fit the game's 6 slots and are left out: V, W"]
