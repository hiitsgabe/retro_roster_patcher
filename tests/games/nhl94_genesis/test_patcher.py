"""The NHL94 Genesis patcher against the unified interface.

The reader, writer and stat mapper below it are a faithful port of an untested
upstream and raise `IndexError` on a broken image; this layer exists to absorb
that and answer `RomError` or `RomInfo(is_valid=False)`.

Every read-back of a patched ROM goes through a *fresh* reader on the output
path. `NHL94GenesisRomWriter.__init__` builds its own reader over the *input*
file, so `writer.reader.data` is the pre-write image for the writer's whole
lifetime and asserting against it would assert nothing.
"""

import collections
import json
import struct
import subprocess
import sys
import textwrap

import pytest

from retro_roster_patcher.core.errors import ApiError, CapabilityError, MappingError, RomError
from retro_roster_patcher.core.models import MappedRosters, SlotMapping
from retro_roster_patcher.games.nhl94_genesis.models import (
    MODERN_NHL_TO_NHL94_GEN,
    TEAM_COUNT,
    NHL94GenPlayerRecord,
)
from retro_roster_patcher.games.nhl94_genesis.patcher import (
    MAX_PLAYERS_PER_SLOT,
    NHL94GenesisPatcher,
)
from retro_roster_patcher.games.nhl94_genesis.rom_reader import NHL94GenesisRomReader
from retro_roster_patcher.games.nhl94_genesis.rom_writer import NHL94GenesisRomWriter
from retro_roster_patcher.sports.espn import EspnClient
from retro_roster_patcher.sports.models import League, LeagueData, Player, Team, TeamRoster
from retro_roster_patcher.sports.nhl import NhlApiClient
from tests.fixtures import synthetic_rom

# BOS and CHI are the two slots the fixture API covers, from
# `MODERN_NHL_TO_NHL94_GEN`. NHL94_GEN_TEAM_ORDER names them Boston and Chicago.
BOS_SLOT = 1
CHI_SLOT = 4
# San Jose, one of the four slots two codes reach — "SJS" and the ESPN "SJ".
SJS_SLOT = 19


class FakeApi:
    """Stands in for EspnClient / NhlApiClient.

    Records what it was asked for, because the ESPN and NHL branches of `fetch`
    key on different things — team id versus three-letter code — and only one of
    them forwards the season.
    """

    def __init__(self, teams, squad_size=15, leaders=None):
        self._teams = teams
        self._squad_size = squad_size
        self._leaders = {"0": {"goals": 40}} if leaders is None else leaders
        self.squad_calls = []
        self.leader_calls = []

    def get_nhl_teams(self):
        return list(self._teams)

    def get_hockey_squad(self, team_ref, season=None):
        self.squad_calls.append((team_ref, season))
        return [
            Player(id=i, name=f"P{i}", position="C", number=i + 1) for i in range(self._squad_size)
        ]

    def get_hockey_team_leaders(self, team_ref, season=None):
        self.leader_calls.append((team_ref, season))
        return dict(self._leaders)


def _espn_teams_body():
    """One NHL team in ESPN's envelope, mapped to a real NHL94 ROM slot."""
    return json.dumps(
        {
            "sports": [
                {
                    "leagues": [
                        {
                            "teams": [
                                {
                                    "team": {
                                        "id": 1,
                                        "displayName": "Toronto Maple Leafs",
                                        "abbreviation": "TOR",
                                    }
                                }
                            ]
                        }
                    ]
                }
            ]
        }
    ).encode()


def _espn_roster(*names):
    """An NHL roster body in ESPN's position-grouped envelope."""
    return json.dumps(
        {
            "athletes": [
                {
                    "items": [
                        {
                            "id": 300 + i,
                            "displayName": name,
                            "position": {"abbreviation": "C"},
                            "jersey": str(i + 1),
                        }
                        for i, name in enumerate(names)
                    ]
                }
            ]
        }
    ).encode()


def _teams():
    return [
        Team(id=1, name="Boston Bruins", code="BOS"),
        Team(id=2, name="Chicago Blackhawks", code="CHI"),
        Team(id=3, name="Not A Real Team", code="ZZZ"),
    ]


@pytest.fixture
def patcher(tmp_path):
    """A patcher wired to a fake API covering two real NHL94 slots."""
    p = NHL94GenesisPatcher(cache_dir=tmp_path / "cache")
    p.api = FakeApi(_teams())
    return p


def _league_data(players, code="BOS", season=2025):
    """One team's worth of `LeagueData`, bypassing `fetch` and its fake API."""
    return LeagueData(
        league=League(id=0, name="NHL", country="US", season=season),
        teams=[
            TeamRoster(
                team=Team(id=1, name="Boston Bruins", code=code),
                players=players,
                extra={"leaders": {}},
            )
        ],
    )


def _alias_league_data(*entries):
    """`LeagueData` with one `TeamRoster` per `(team code, squad size)`, in order.

    The order is the only thing that decides which roster lands in the shared
    slot on an alias collision.
    """
    return LeagueData(
        league=League(id=0, name="NHL", country="USA", country_code="US", season=2025),
        teams=[
            TeamRoster(
                team=Team(id=i + 1, name=code, code=code),
                players=[
                    Player(id=i * 100 + n, name=f"{code}{n}", position="C", number=n + 1)
                    for n in range(size)
                ],
                extra={"leaders": {}},
            )
            for i, (code, size) in enumerate(entries)
        ],
    )


def _read_back(path, slot):
    reader = NHL94GenesisRomReader(str(path))
    assert reader.load() is True
    return reader.read_team_roster(slot)


def test_the_patcher_is_registered_with_its_capabilities():
    from retro_roster_patcher import get_patcher

    cls = get_patcher("nhl94-genesis")
    assert cls is NHL94GenesisPatcher
    assert cls.platform == "genesis"
    assert cls.sport == "hockey"
    assert cls.requires_slot_mapping is False
    assert cls.providers == ("espn", "nhl", "ahl", "ohl", "whl", "qmjhl", "echl", "liiga", "shl")
    assert cls.league_providers == cls.providers[2:]


def test_importing_the_package_root_is_what_registers_the_game(tmp_path):
    # Registration is a side-effect import at the bottom of the package __init__,
    # and a global one: in this process the game module is long since imported, so
    # a same-process version of this test passes with the import deleted. Hence the
    # subprocess, which imports the root and nothing else. It asserts on
    # `get_patcher`, the behaviour, rather than on the `_nhl94_genesis` alias.
    source = textwrap.dedent(
        """
        import retro_roster_patcher

        cls = retro_roster_patcher.get_patcher("nhl94-genesis")
        print(cls.__module__ + ":" + cls.__name__)
        """
    )
    proc = subprocess.run(
        [sys.executable, "-c", source],
        # `-c` puts the child's cwd on its `sys.path`, so an inherited cwd that
        # happens to hold a `retro_roster_patcher/` directory would shadow the
        # installed package. `tmp_path` holds nothing.
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == (
        "retro_roster_patcher.games.nhl94_genesis.patcher:NHL94GenesisPatcher"
    )


def test_an_unknown_provider_is_rejected(tmp_path):
    with pytest.raises(CapabilityError, match="espn"):
        NHL94GenesisPatcher(cache_dir=tmp_path, provider="statsapi")


def test_the_default_provider_is_espn_and_nhl_can_be_chosen(tmp_path):
    assert NHL94GenesisPatcher(cache_dir=tmp_path / "a").provider == "espn"
    assert NHL94GenesisPatcher(cache_dir=tmp_path / "b", provider="nhl").provider == "nhl"


def test_each_provider_builds_its_own_client(tmp_path):
    # Every other test in this file swaps `patcher.api` for a fake, so without this
    # one the branch that chooses between the two real clients is never executed and
    # inverting it changes nothing. These are live clients built with
    # `transport=None`; the autouse guard in `tests/conftest.py` makes the
    # fall-through to the real transport raise `TransportLeak`.
    espn = NHL94GenesisPatcher(cache_dir=tmp_path / "a")
    nhl = NHL94GenesisPatcher(cache_dir=tmp_path / "b", provider="nhl")
    assert type(espn.api) is EspnClient
    assert type(nhl.api) is NhlApiClient


@pytest.mark.parametrize("provider", ["espn", "nhl"])
def test_the_client_is_given_the_cache_directory_and_the_transport(tmp_path, provider):
    # Both branches, because they construct different classes: a transport that
    # reaches only one of them leaves the other free to open a real socket.
    def transport(url, headers, timeout):
        raise AssertionError("no test may reach the network")

    seen = []
    p = NHL94GenesisPatcher(
        cache_dir=tmp_path / provider,
        provider=provider,
        on_status=seen.append,
        transport=transport,
    )
    assert p.api.cache_dir == str(tmp_path / provider)
    assert p.api._transport is transport
    assert p.api.on_status == seen.append


def test_two_seasons_through_one_cache_directory_do_not_share_a_squad(tmp_path):
    """The defect this file's `FakeApi` cannot see, driven through a real client.

    Two `fetch` calls with two different seasons against one real `EspnClient` and
    one cache directory, which is what a user gets: `default_cache_dir` is a single
    fixed path for every run of every verb. Before the season reached
    `get_hockey_squad`'s key, the second call made no roster request and replayed
    the first season's squad. The two rosters here are deliberately different
    squads for the same team.
    """
    bodies = {2024: _espn_roster("Mats Sundin"), 2026: _espn_roster("Auston Matthews")}
    requested = []

    def transport_for(season):
        def transport(url, headers, timeout):
            requested.append(url)
            if url.endswith("/nhl/teams"):
                return _espn_teams_body()
            if "/roster" in url:
                return bodies[season]
            # The leaders endpoint. Empty, so nothing is cached under its key and
            # the request count below counts rosters and team lists only.
            return b"{}"

        return transport

    cache = tmp_path / "shared-cache"
    first = NHL94GenesisPatcher(cache_dir=cache, transport=transport_for(2024)).fetch(season=2024)
    rosters_after_first = [url for url in requested if "/roster" in url]
    second = NHL94GenesisPatcher(cache_dir=cache, transport=transport_for(2026)).fetch(season=2026)

    assert [p.name for p in first.teams[0].players] == ["Mats Sundin"]
    assert [p.name for p in second.teams[0].players] == ["Auston Matthews"]
    # One roster request per team per season, and the second season paid for its
    # own. A collapsed key leaves this at 1.
    assert len(rosters_after_first) == 1
    assert len([url for url in requested if "/roster" in url]) == 2
    # And the team list, whose key carries no season, was served from the cache
    # both times — the fix is the squad key, not "cache less".
    assert len([url for url in requested if url.endswith("/nhl/teams")]) == 1


def test_the_cache_directory_exists_once_the_patcher_is_constructed(tmp_path):
    # Constructing a patcher has to be enough to make the cache usable. Both clients
    # do the mkdir in their own constructors, so the patcher itself no longer does.
    cache = tmp_path / "nested" / "cache"
    NHL94GenesisPatcher(cache_dir=cache)
    assert cache.is_dir() is True


def test_analyze_reports_twenty_six_slots(tmp_path, patcher):
    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")
    info = patcher.analyze_rom(rom)

    assert info.game_id == "nhl94-genesis"
    assert info.is_valid is True
    assert info.size == synthetic_rom.ROM_SIZE
    # `path` crosses the NDJSON boundary verbatim and the two branches of
    # `analyze_rom` source it differently — the reader's own `rom_path` here,
    # `str(rom_path)` on the IndexError branch below.
    assert info.path == str(rom)
    assert len(info.slots) == 26
    assert info.slots[BOS_SLOT].current_name == "Boston"


def test_analyze_reports_the_rom_name_and_the_canonical_name_separately(tmp_path, patcher):
    # The fixture writes "St Louis" into slot 20's strings section against the
    # "St. Louis" in NHL94_GEN_TEAM_ORDER, so a translation that filled both
    # RomSlot fields from one source cannot pass this.
    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")
    slot = patcher.analyze_rom(rom).slots[20]
    assert (slot.index, slot.current_name, slot.display_name) == (20, "St Louis", "St. Louis")


def test_every_slot_gets_its_own_display_name(tmp_path, patcher):
    # `display_name` has to stay distinct across one ROM's slots: it is the field a
    # slot-picking UI lists. This game reads NHL94_GEN_TEAM_ORDER, whose 26 entries
    # are 26 distinct strings.
    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")

    slots = patcher.analyze_rom(rom).slots

    assert len(slots) == 26
    assert len({slot.display_name for slot in slots}) == 26


def test_analyzing_a_missing_file_raises_rom_error(tmp_path, patcher):
    with pytest.raises(RomError):
        patcher.analyze_rom(tmp_path / "nope.bin")


def test_a_readable_file_that_is_not_nhl94_is_reported_not_raised(tmp_path, patcher):
    # `retro-roster analyze` probes every registered patcher against one ROM, so
    # "not my game" has to be a return value and not a raise.
    other = tmp_path / "other.bin"
    other.write_bytes(b"\x00" * 1024)
    info = patcher.analyze_rom(other)
    assert (info.is_valid, info.size, info.slots) == (False, 1024, [])


def test_a_pointer_that_only_get_info_dereferences_does_not_escape_as_index_error(
    tmp_path, patcher
):
    # DEFECT (pinned in test_rom_reader.py): `validate` bounds-checks pointer 0
    # only, while `get_info` dereferences all 26 through `_read_team_city`. A
    # pointer inside the file but in its last five bytes validates and then overruns
    # the `_read_u16_be(team_base + 4)` that finds the strings section. The reader
    # stays a faithful port, so this layer catches the IndexError.
    rom = synthetic_rom.build_nhl94_genesis_rom()
    struct.pack_into(">I", rom, synthetic_rom.POINTER_TABLE_OFFSET + 4, 0x0FFFFF)
    path = tmp_path / "late_pointer.bin"
    path.write_bytes(bytes(rom))

    reader = NHL94GenesisRomReader(str(path))
    assert reader.load() is True
    assert reader.validate() is True
    with pytest.raises(IndexError):
        reader.get_info()

    info = patcher.analyze_rom(path)
    assert (info.is_valid, info.size, info.slots) == (False, synthetic_rom.ROM_SIZE, [])
    assert info.game_id == "nhl94-genesis"
    assert info.path == str(path)


def test_fetch_returns_league_data_for_the_teams_that_have_slots(patcher):
    data = patcher.fetch(season=2025)

    assert type(data) is LeagueData
    # The whole `League`, not just name and season: every field but `season` is
    # synthesised here — this game has no league endpoint to read them from — and
    # `League` defaults all five, so an omitted field is a quiet "" or 0.
    assert data.league == League(
        id=0,
        name="NHL",
        country="USA",
        country_code="US",
        logo_url="",
        season=2025,
        teams_count=2,
    )
    assert [tr.team.code for tr in data.teams] == ["BOS", "CHI"]


def test_fetch_counts_only_the_teams_that_have_a_rom_slot_in_the_league_header(tmp_path):
    # Six provider teams, four of which map to a ROM slot.
    p = NHL94GenesisPatcher(cache_dir=tmp_path / "cache")
    p.api = FakeApi(
        [
            Team(id=1, name="Boston Bruins", code="BOS"),
            Team(id=2, name="Arizona Coyotes", code="ARI"),
            Team(id=3, name="Chicago Blackhawks", code="CHI"),
            Team(id=4, name="Detroit Red Wings", code="DET"),
            Team(id=5, name="Atlanta Thrashers", code="ATL"),
            Team(id=6, name="Toronto Maple Leafs", code="TOR"),
        ]
    )
    data = p.fetch(season=2025)

    assert len(data.teams) == 4
    assert data.league.teams_count == 4
    assert data.league.country == "USA"
    assert data.league.country_code == "US"


def test_fetch_carries_leader_stats_in_extra(patcher):
    data = patcher.fetch(season=2025)
    assert data.teams[0].extra["leaders"] == {"0": {"goals": 40}}


def test_fetch_reports_progress(patcher):
    seen = []
    patcher.fetch(season=2025, on_progress=lambda pct, msg: seen.append((pct, msg)))
    assert seen == [
        (0.0, "Fetching Boston Bruins..."),
        (0.5, "Fetching Chicago Blackhawks..."),
        (1.0, "Complete"),
    ]


def test_fetch_forwards_status_messages(tmp_path):
    seen = []
    p = NHL94GenesisPatcher(cache_dir=tmp_path / "cache", on_status=seen.append)
    p.api = FakeApi(_teams())
    p.fetch(season=2025)
    assert seen == ["Fetching NHL teams..."]


def test_the_espn_provider_is_asked_by_team_id_and_told_the_season(patcher):
    """Both ESPN calls take the season, for two different reasons.

    The roster endpoint has no season and serves the current squad, so the season
    reaches only `get_hockey_squad`'s cache key. The leaders endpoint puts the
    season in the URL path and `get_hockey_team_leaders` defaults it to a
    hard-coded year, so omitting it asks ESPN for a different year's stats.

    Team id and not code: the sibling test below pins the code branch.
    """
    patcher.fetch(season=2025)
    assert patcher.api.squad_calls == [(1, 2025), (2, 2025)]
    assert patcher.api.leader_calls == [(1, 2025), (2, 2025)]


def test_the_nhl_provider_is_asked_by_team_code_and_season(tmp_path):
    p = NHL94GenesisPatcher(cache_dir=tmp_path / "cache", provider="nhl")
    p.api = FakeApi(_teams())
    p.fetch(season=1994)
    assert p.api.squad_calls == [("BOS", 1994), ("CHI", 1994)]
    assert p.api.leader_calls == [("BOS", 1994), ("CHI", 1994)]


def test_fetch_needs_no_credential(patcher):
    assert [tr.team.code for tr in patcher.fetch(season=2025).teams] == ["BOS", "CHI"]


def test_fetch_with_no_teams_raises_api_error(tmp_path):
    p = NHL94GenesisPatcher(cache_dir=tmp_path / "cache")
    p.api = FakeApi([])
    with pytest.raises(ApiError, match="no NHL teams"):
        p.fetch(season=2025)


def test_fetch_with_no_team_matching_a_slot_raises_api_error(tmp_path):
    # Distinct from the empty-list case: the provider answered, but the 1994 ROM
    # has no room for any of what it returned.
    p = NHL94GenesisPatcher(cache_dir=tmp_path / "cache")
    p.api = FakeApi([Team(id=9, name="Arizona Coyotes", code="ARI")])
    with pytest.raises(ApiError, match="ROM slot"):
        p.fetch(season=2025)


def test_map_rosters_keys_by_rom_slot_index(patcher):
    mapped = patcher.map_rosters(patcher.fetch(season=2025))

    assert mapped.game_id == "nhl94-genesis"
    assert mapped.filled_slots() == [BOS_SLOT, CHI_SLOT]
    assert sorted(mapped.teams) == [BOS_SLOT, CHI_SLOT]
    assert [len(mapped.teams[slot]) for slot in (BOS_SLOT, CHI_SLOT)] == [15, 15]


def test_map_rosters_produces_the_writer_s_record_type(patcher):
    records = patcher.map_rosters(patcher.fetch(season=2025)).teams[BOS_SLOT]
    first = records[0]
    assert type(first) is NHL94GenPlayerRecord
    assert (first.name, first.position, first.jersey_number, first.is_goalie) == (
        "P0",
        "C",
        1,
        False,
    )


def test_map_rosters_selects_at_most_the_declared_cap(patcher):
    patcher.api = FakeApi(_teams(), squad_size=40)
    mapped = patcher.map_rosters(patcher.fetch(season=2025))
    assert MAX_PLAYERS_PER_SLOT == 23
    assert [len(mapped.teams[slot]) for slot in (BOS_SLOT, CHI_SLOT)] == [23, 23]


def test_map_rosters_drops_a_team_with_no_rom_slot(patcher):
    # `fetch` already filters these out, so the guard in `map_rosters` is only
    # reachable through the split-process path: fetch to JSON, map from JSON.
    mapped = patcher.map_rosters(_league_data([Player(id=1, name="X", position="C")], code="ARI"))
    assert mapped.teams == {}


def test_exactly_four_rom_slots_are_reachable_by_two_team_codes():
    # Pinned as a set so a fifth alias added to the table has to come past this test
    # rather than silently widening the blast radius of the guard below.
    duplicated = collections.Counter(MODERN_NHL_TO_NHL94_GEN.values())
    assert {slot: n for slot, n in duplicated.items() if n > 1} == {10: 2, 12: 2, 19: 2, 21: 2}
    assert len(MODERN_NHL_TO_NHL94_GEN) == 36
    assert len(set(MODERN_NHL_TO_NHL94_GEN.values())) == TEAM_COUNT


def test_the_slot_a_pair_of_alias_codes_share_keeps_the_non_empty_squad(patcher):
    # "SJS" and the ESPN spelling "SJ" both map to slot 19, so both can sit in one
    # `LeagueData`. Assigning `teams[slot]` unconditionally made the result depend on
    # which spelling came last: an empty alias wiped the populated one, `filled_slots()`
    # dropped the slot, and `patch` left San Jose's roster, count byte, goalie byte
    # and 64-byte line table untouched while still returning success.
    forwards = patcher.map_rosters(_alias_league_data(("SJS", 5), ("SJ", 0)))
    assert len(forwards.teams[SJS_SLOT]) == 5
    backwards = patcher.map_rosters(_alias_league_data(("SJ", 0), ("SJS", 5)))
    assert len(backwards.teams[SJS_SLOT]) == 5


def test_two_populated_alias_rosters_are_still_last_wins(patcher):
    # The guard is only about empties, so it must not turn an ordinary overwrite into
    # a first-wins rule. Three and five, so neither count is the other and neither is
    # the 23-player cap.
    mapped = patcher.map_rosters(_alias_league_data(("SJS", 5), ("SJ", 3)))
    assert len(mapped.teams[SJS_SLOT]) == 3


def test_an_empty_roster_still_claims_a_slot_no_other_code_filled(patcher):
    # An empty squad that collides with nothing keeps its key, so the serialised
    # `MappedRosters` still shows which ROM slots a provider team matched.
    # `filled_slots()` is what keeps it away from the writer.
    mapped = patcher.map_rosters(_alias_league_data(("SJS", 0), ("BOS", 4)))
    assert sorted(mapped.teams) == [BOS_SLOT, SJS_SLOT]
    assert mapped.teams[SJS_SLOT] == []
    assert mapped.filled_slots() == [BOS_SLOT]


def test_map_rosters_survives_a_team_roster_with_no_leaders_key(patcher):
    # `fetch` always writes `extra={"leaders": ...}`, but `map_rosters` is a public
    # entry point and a hand-built or trimmed `LeagueData` arrives with `extra={}`.
    # Without the `or {}` on the lookup the next line raises AttributeError on None.
    data = LeagueData(
        league=League(id=0, name="NHL", country="US", season=2025),
        teams=[
            TeamRoster(
                team=Team(id=1, name="Boston Bruins", code="BOS"),
                players=[Player(id=i, name=f"P{i}", position="C", number=i + 1) for i in range(3)],
                extra={},
            )
        ],
    )

    records = patcher.map_rosters(data).teams[BOS_SLOT]

    assert [r.name for r in records] == ["P0", "P1", "P2"]


def test_the_leader_stats_order_the_roster_and_shape_the_attributes(patcher):
    # Three separate paths for the same dict: `select_roster` sorts on PTS,
    # `map_player` scales the attributes from the per-player entry, and the entry is
    # looked up by the player's own id.
    players = [Player(id=i, name=f"C{i}", position="C", number=i + 1) for i in range(4)]
    leaders = {
        "0": {"G": 5, "A": 5, "PTS": 10},
        "1": {"G": 40, "A": 50, "PTS": 90},
        "2": {"G": 20, "A": 30, "PTS": 50},
    }
    data = _league_data(players)
    data.teams[0].extra["leaders"] = leaders

    records = patcher.map_rosters(data).teams[BOS_SLOT]

    # Descending points; the player with no entry at all sorts last.
    assert [r.name for r in records] == ["C1", "C2", "C0", "C3"]
    # Stick handling ranks goals among the three lines (shares 5/6, 1/2, 1/6 of
    # the cartridge's forwards' spread); the player without one keeps the
    # position's 3.
    assert [r.attributes.stick_handling for r in records] == [4, 3, 2, 3]


def test_map_rosters_refuses_a_slot_the_rom_does_not_have(patcher, monkeypatch):
    # `MODERN_NHL_TO_NHL94_GEN` only holds 0-31 today, so the range guard is
    # unreachable through the real table, but `MappedRosters` is a public type and
    # `patch` is the only other thing between an out-of-range key and the writer's
    # missing lower bound. 32 is one past the last real slot, and the only value that
    # tells `< TEAM_COUNT` apart from `<= TEAM_COUNT`.
    for slot in (99, 32, -1):
        monkeypatch.setattr(patcher.mapper, "get_team_slot", lambda code, s=slot: s)
        assert patcher.map_rosters(_league_data([Player(id=1, name="X", position="C")])).teams == {}


def test_map_rosters_rejects_a_slot_mapping(patcher):
    data = patcher.fetch(season=2025)
    with pytest.raises(CapabilityError, match="does not use slot mappings"):
        patcher.map_rosters(data, slot_mapping=[SlotMapping(slot_index=0, team_id=1)])


def test_an_unrecognised_position_is_carried_through_and_counted_as_a_forward(tmp_path, patcher):
    # DEFECT (stat_mapper): `select_roster` sorts into C/LW/RW/D/G and lets anything
    # else fall through to `leftover`, where it is appended after the goalies rather
    # than in a line. `write_team_header` then derives forward_count as "everything
    # that is not a goalie or a D", so an unexpected abbreviation silently becomes a
    # forward and shifts the lines table. Reported, not fixed: the mapper is a
    # faithful port.
    players = [Player(id=i, name=f"W{i}", position="W", number=i + 1) for i in range(6)]
    mapped = patcher.map_rosters(_league_data(players))
    assert [r.position for r in mapped.teams[BOS_SLOT]] == ["W"] * 6
    assert [r.is_goalie for r in mapped.teams[BOS_SLOT]] == [False] * 6

    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")
    out = tmp_path / "out.bin"
    patcher.patch(rom_path=rom, output_path=out, rosters=mapped)

    # Count byte at ratings+3: high nibble forwards, low nibble defence.
    count_off = synthetic_rom.team_base(BOS_SLOT) + synthetic_rom.SEC_RATINGS + 3
    assert out.read_bytes()[count_off] == 0x60


def test_patch_writes_a_rom_that_still_validates(tmp_path, patcher):
    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")
    out = tmp_path / "out.bin"
    mapped = patcher.map_rosters(patcher.fetch(season=2025))

    result = patcher.patch(rom_path=rom, output_path=out, rosters=mapped)

    assert result.output_path == str(out)
    assert result.teams_patched == 2
    assert result.players_patched == 30
    assert patcher.analyze_rom(out).is_valid is True


def test_patch_writes_the_mapped_names_into_the_right_slots(tmp_path, patcher):
    # Read back rather than trusted: `teams_patched` and `players_patched` are
    # counters the patcher computes itself, and a writer that wrote every team into
    # slot 0 would report the same numbers.
    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")
    out = tmp_path / "out.bin"
    mapped = patcher.map_rosters(patcher.fetch(season=2025))
    patcher.patch(rom_path=rom, output_path=out, rosters=mapped)

    expected = [f"P{i}" for i in range(15)]
    assert _read_back(out, BOS_SLOT)[0] == expected
    assert _read_back(out, CHI_SLOT)[0] == expected
    # An untouched slot still holds the fixture's own self-identifying names.
    assert _read_back(out, 0)[0][:2] == ["T00_PL00", "T00_PL01"]


def test_patch_disables_the_checksum_routine_and_rewrites_the_header(tmp_path, patcher):
    # An edited cartridge that skips neither step boots to a checksum failure on
    # real hardware.
    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")
    out = tmp_path / "out.bin"
    mapped = patcher.map_rosters(patcher.fetch(season=2025))
    patcher.patch(rom_path=rom, output_path=out, rosters=mapped)

    data = out.read_bytes()
    assert data[0x0FFACA:0x0FFACC] == b"\x4e\x75"
    expected = 0
    for i in range(0x200, len(data), 2):
        expected = (expected + ((data[i] << 8) | data[i + 1])) & 0xFFFF
    assert data[0x18E:0x190] == struct.pack(">H", expected)


def test_patch_reports_progress_and_ends_at_one(tmp_path, patcher):
    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")
    mapped = patcher.map_rosters(patcher.fetch(season=2025))
    seen = []

    patcher.patch(
        rom_path=rom,
        output_path=tmp_path / "out.bin",
        rosters=mapped,
        on_progress=lambda pct, msg: seen.append((pct, msg)),
    )

    # One event per slot that actually receives players, named for the ROM's own
    # team order rather than the provider's, plus the terminal event.
    assert seen == [
        (0.0, "Writing Boston..."),
        (0.5, "Writing Chicago..."),
        (1.0, "Saving patched ROM..."),
    ]


def test_patching_with_another_games_rosters_is_refused_before_the_rom_is_opened(tmp_path, patcher):
    # A `game_id` mismatch has to be refused: `filled_slots()` calls any truthy value
    # a filled slot, so WE2002's rosters reached `write_team_roster` and failed there
    # with `AttributeError` or `TypeError`, both outside `RetroRosterError`.
    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")
    out = tmp_path / "out.bin"
    foreign = MappedRosters(game_id="we2002", teams={0: "not a list of records"})

    with pytest.raises(MappingError, match="we2002"):
        patcher.patch(rom_path=rom, output_path=out, rosters=foreign)

    assert out.exists() is False


def test_two_slots_holding_empty_rosters_count_as_no_teams_patched(tmp_path, patcher):
    # This game writes nothing per slot but the player records, so a slot with none
    # is untouched and must not be counted — `filled_slots()` drops it before the
    # loop sees it. WE2002 answers `(2, 0)` for the same shape, because its writer
    # also lays down the name, kit colours and flag.
    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")
    out = tmp_path / "out.bin"
    empty = MappedRosters(game_id="nhl94-genesis", teams={BOS_SLOT: [], CHI_SLOT: []})

    result = patcher.patch(rom_path=rom, output_path=out, rosters=empty)

    assert (result.teams_patched, result.players_patched) == (0, 0)
    assert _read_back(out, BOS_SLOT)[0][:2] == ["T01_PL00", "T01_PL01"]


def test_patching_with_nothing_mapped_still_writes_an_output(tmp_path, patcher):
    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")
    out = tmp_path / "out.bin"
    mapped = patcher.map_rosters(_league_data([], code="ARI"))
    seen = []

    result = patcher.patch(
        rom_path=rom, output_path=out, rosters=mapped, on_progress=lambda p, m: seen.append(p)
    )

    assert (result.teams_patched, result.players_patched) == (0, 0)
    assert seen == [1.0]
    assert out.read_bytes()[0x0FFACA:0x0FFACC] == b"\x4e\x75"


def test_patch_forwards_status_messages(tmp_path):
    # Asserted as a whole sequence rather than by membership: a patch that emitted
    # these in the wrong order, or announced the save before writing a byte,
    # satisfies any `in` check.
    seen = []
    p = NHL94GenesisPatcher(cache_dir=tmp_path / "cache", on_status=seen.append)
    p.api = FakeApi(_teams())
    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")
    mapped = p.map_rosters(p.fetch(season=2025))
    seen.clear()  # drops fetch's own message, which its test already pins

    p.patch(rom_path=rom, output_path=tmp_path / "out.bin", rosters=mapped)

    # The fixture has neither the cartridge's team run nor its card table, so
    # both are left alone and said so.
    assert seen == [
        "Validating ROM...",
        "Initializing ROM writer...",
        "Kept the cartridge's 26 clubs: its layout is not the retail one",
        "Player cards kept: not the retail cartridge's layout",
        "Saving patched ROM...",
    ]


def test_a_slot_mapped_to_an_empty_squad_leaves_its_region_untouched(tmp_path, patcher):
    # `map_rosters` really does build `{slot: []}` for a team whose provider squad
    # came back empty, and the truthiness filter in `patch` is the only thing between
    # that list and `write_team_roster`, which zero-fills the whole region it was
    # going to patch — 452 bytes of Boston's roster erased under a success result.
    mapped = patcher.map_rosters(_league_data([]))
    assert mapped.teams == {BOS_SLOT: []}

    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")
    out = tmp_path / "out.bin"
    result = patcher.patch(rom_path=rom, output_path=out, rosters=mapped)

    assert (result.teams_patched, result.players_patched) == (0, 0)
    # 25 records of 18 bytes plus the two-byte sentinel. Compared against the source
    # rather than against zeros, and the read-back anchors it: the region is full of
    # the fixture's own self-identifying records.
    start = synthetic_rom.team_base(BOS_SLOT) + synthetic_rom.SEC_PLAYERS
    region = 452
    assert out.read_bytes()[start : start + region] == rom.read_bytes()[start : start + region]
    assert _read_back(out, BOS_SLOT)[0][:2] == ["T01_PL00", "T01_PL01"]


def test_an_output_path_that_cannot_be_written_becomes_a_rom_error(tmp_path, patcher):
    # `finalize` is the only disk write in the module and reports failure by
    # returning False. Reachable with no monkeypatching: a directory already sitting
    # at the output path makes `open(..., "wb")` raise inside it.
    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")
    out = tmp_path / "out.bin"
    out.mkdir()
    mapped = patcher.map_rosters(patcher.fetch(season=2025))

    with pytest.raises(RomError, match="Failed to write patched ROM"):
        patcher.patch(rom_path=rom, output_path=out, rosters=mapped)


def test_patching_an_invalid_rom_raises_rom_error(tmp_path, patcher):
    bad = tmp_path / "bad.bin"
    bad.write_bytes(b"\x00" * 1024)
    mapped = patcher.map_rosters(patcher.fetch(season=2025))

    with pytest.raises(RomError):
        patcher.patch(rom_path=bad, output_path=tmp_path / "out.bin", rosters=mapped)


def test_patching_a_missing_rom_raises_rom_error(tmp_path, patcher):
    mapped = patcher.map_rosters(patcher.fetch(season=2025))
    with pytest.raises(RomError, match="Not a valid"):
        patcher.patch(
            rom_path=tmp_path / "nope.bin", output_path=tmp_path / "out.bin", rosters=mapped
        )


def test_a_roster_region_running_past_the_end_of_the_image_becomes_a_rom_error(tmp_path, patcher):
    # DEFECT (pinned in test_rom_writer.py): `write_team_roster` documents a -1 error
    # return and instead raises IndexError when the region the reader measured
    # overshoots the file. `validate` checks the size and pointer 0 and nothing else.
    #
    # Translate and abort, do not skip the slot and carry on: the partial write is
    # already in the writer's buffer, so continuing would `finalize` a damaged image
    # and return a PatchResult claiming success.
    rom = synthetic_rom.build_nhl94_genesis_rom()
    start = synthetic_rom.team_base(BOS_SLOT) + synthetic_rom.SEC_PLAYERS
    record = synthetic_rom.player_record(BOS_SLOT, 0)
    repeats = (len(rom) - start) // len(record) + 1
    rom[start:] = (record * repeats)[: len(rom) - start]
    path = tmp_path / "unterminated.bin"
    path.write_bytes(bytes(rom))
    out = tmp_path / "out.bin"

    reader = NHL94GenesisRomReader(str(path))
    assert reader.load() is True
    assert reader.validate() is True

    mapped = patcher.map_rosters(patcher.fetch(season=2025))
    with pytest.raises(RomError, match="Corrupt team block at slot 1"):
        patcher.patch(rom_path=path, output_path=out, rosters=mapped)
    assert out.exists() is False


def test_an_out_of_range_slot_key_is_ignored_rather_than_written(tmp_path, patcher):
    # DEFECT (pinned in test_rom_writer.py): the writer's only bounds check is
    # `team_index >= TEAM_COUNT`, so a negative index is not rejected. It is not a
    # wrap either: `_read_team_pointer(-1)` computes `0x030E - 4` and reads the four
    # bytes *preceding* the pointer table, then treats that word as a team pointer.
    # `MappedRosters.teams` is a plain dict that may have been rebuilt from JSON, so
    # `patch` filters the keys through `0 <= slot < TEAM_COUNT`.
    #
    # The landing site is baited first: on the plain fixture slot -1 resolves to a
    # region at offset 0 that is already zero. Here word 0 points the region at
    # offset 8, and the two bytes there say 2 — a sentinel a stray write would zero.
    rom = synthetic_rom.build_nhl94_genesis_rom()
    rom[0:2] = b"\x00\x08"
    rom[8:10] = b"\x00\x02"
    path = tmp_path / "baited.bin"
    path.write_bytes(bytes(rom))
    out = tmp_path / "out.bin"

    # TEAM_COUNT itself is in the list because it is the only key that tells
    # `< TEAM_COUNT` apart from `<= TEAM_COUNT`. The progress sequence is what
    # catches it: the writer would refuse slot 26 with its documented -1, but
    # `NHL94_GEN_TEAM_ORDER[26]` raises IndexError one line earlier, outside the try.
    mapped = patcher.map_rosters(patcher.fetch(season=2025))
    mapped.teams[-1] = mapped.teams[BOS_SLOT]
    mapped.teams[TEAM_COUNT] = mapped.teams[BOS_SLOT]
    mapped.teams[99] = mapped.teams[BOS_SLOT]
    seen = []

    result = patcher.patch(
        rom_path=path,
        output_path=out,
        rosters=mapped,
        on_progress=lambda pct, msg: seen.append((pct, msg)),
    )

    assert (result.teams_patched, result.players_patched) == (2, 30)
    assert seen == [
        (0.0, "Writing Boston..."),
        (0.5, "Writing Chicago..."),
        (1.0, "Saving patched ROM..."),
    ]
    assert out.read_bytes()[0:10] == b"\x00\x08\x00\x00\x00\x00\x00\x00\x00\x02"
    assert _read_back(out, BOS_SLOT)[0] == [f"P{i}" for i in range(15)]


def test_a_slot_whose_region_is_too_small_for_one_record_is_not_counted(
    tmp_path, patcher, monkeypatch
):
    # `write_team_roster` returns 0, not -1, when the region it found has no room for
    # a single record. Nothing reached the image, so the slot must not appear in
    # `teams_patched` and `write_team_header` must not be called for it — a lines
    # table built over players that were never written would index whatever the
    # region holds now.
    #
    # Spied on rather than read back, because no such byte exists: without `patch`'s
    # `continue`, `write_team_header` returns False before touching `self.data` and
    # the output is identical either way.
    header_calls = []
    unspied = NHL94GenesisRomWriter.write_team_header

    def spy(self, team_index, players, actual_count=-1):
        header_calls.append(team_index)
        return unspied(self, team_index, players, actual_count=actual_count)

    monkeypatch.setattr(NHL94GenesisRomWriter, "write_team_header", spy)

    rom = synthetic_rom.build_nhl94_genesis_rom()
    base = synthetic_rom.team_base(CHI_SLOT)
    # Point Chicago's player records at unused, already-zero space inside its own
    # 4 KB block: the reader reads a 0x0000 length there, calls it the sentinel,
    # and reports a two-byte region.
    struct.pack_into(">H", rom, base, 0x0400)
    path = tmp_path / "tiny_region.bin"
    path.write_bytes(bytes(rom))
    out = tmp_path / "out.bin"

    mapped = patcher.map_rosters(patcher.fetch(season=2025))
    result = patcher.patch(rom_path=path, output_path=out, rosters=mapped)

    assert (result.teams_patched, result.players_patched) == (1, 15)
    assert header_calls == [BOS_SLOT]
    assert _read_back(out, BOS_SLOT)[0] == [f"P{i}" for i in range(15)]


def test_a_slot_the_writer_reports_an_error_for_is_not_counted(tmp_path, patcher):
    # The other half of the same guard: a zero-length region makes
    # `write_team_roster` take its documented `-1` return. Counting it would add
    # a team to `teams_patched` and *subtract* one from `players_patched`.
    rom = synthetic_rom.build_nhl94_genesis_rom()
    # Chicago's block moves to the last two bytes of the image with its player
    # records one byte further on, which is the only way to make the reader's
    # scan terminate before its first step and report a size of zero.
    base = len(rom) - 2
    struct.pack_into(">I", rom, synthetic_rom.POINTER_TABLE_OFFSET + CHI_SLOT * 4, base)
    struct.pack_into(">H", rom, base, 1)
    path = tmp_path / "zero_region.bin"
    path.write_bytes(bytes(rom))
    out = tmp_path / "out.bin"

    reader = NHL94GenesisRomReader(str(path))
    assert reader.load() is True
    assert reader.get_team_player_region(CHI_SLOT) == (len(rom) - 1, 0)

    mapped = patcher.map_rosters(patcher.fetch(season=2025))
    result = patcher.patch(rom_path=path, output_path=out, rosters=mapped)

    assert (result.teams_patched, result.players_patched) == (1, 15)
    assert _read_back(out, BOS_SLOT)[0] == [f"P{i}" for i in range(15)]


def test_a_realistic_roster_overruns_the_rom_and_is_truncated(tmp_path, patcher):
    # MAX_PLAYERS_PER_SLOT is a selection cap, not a capacity. The fixture's
    # player region is 452 bytes and a record costs 2 + len(name) + 8, so 23
    # players fit only at an average name length of nine. `map_player` keeps 14
    # characters of "First Last", which fits 19 — and the writer drops the rest
    # in silence, defence first, because the ROM order is goalies, forwards,
    # defence.
    positions = ["G"] * 2 + ["C"] * 5 + ["LW"] * 5 + ["RW"] * 4 + ["D"] * 7
    players = [
        Player(id=i, name=f"{pos}{i:02d} Longsurname", position=pos, number=i + 1)
        for i, pos in enumerate(positions)
    ]
    assert len(players) == MAX_PLAYERS_PER_SLOT

    mapped = patcher.map_rosters(_league_data(players))
    records = mapped.teams[BOS_SLOT]
    assert len(records) == 23
    assert [len(r.name) for r in records] == [14] * 23

    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")
    out = tmp_path / "out.bin"
    result = patcher.patch(rom_path=rom, output_path=out, rosters=mapped)

    assert (result.teams_patched, result.players_patched) == (1, 19)
    names = _read_back(out, BOS_SLOT)[0]
    # Two goalies, fourteen forwards in line order, and three of the seven
    # defencemen. The nineteenth name is cut to eight characters to leave room
    # for its stat bytes and the sentinel.
    assert names == [
        "G00 Longsurnam",
        "G01 Longsurnam",
        "C02 Longsurnam",
        "LW07 Longsurna",
        "RW12 Longsurna",
        "C03 Longsurnam",
        "LW08 Longsurna",
        "RW13 Longsurna",
        "C04 Longsurnam",
        "LW09 Longsurna",
        "RW14 Longsurna",
        "C05 Longsurnam",
        "LW10 Longsurna",
        "RW15 Longsurna",
        "C06 Longsurnam",
        "LW11 Longsurna",
        "D16 Longsurnam",
        "D17 Longsurnam",
        "D18 Long",
    ]
    # The header is told the truncated count, not the requested one, so the
    # lines table cannot index a player the writer never wrote.
    count_off = synthetic_rom.team_base(BOS_SLOT) + synthetic_rom.SEC_RATINGS + 3
    assert out.read_bytes()[count_off] == 0xE3


def test_short_names_reach_the_full_cap(tmp_path, patcher):
    # The other end of the same trade: eight-character names cost 18 bytes each,
    # so all 23 fit with the sentinel and 36 bytes to spare.
    positions = ["G"] * 2 + ["C"] * 5 + ["LW"] * 5 + ["RW"] * 4 + ["D"] * 7
    players = [
        Player(id=i, name=f"{pos}{i:02d}Name"[:8].ljust(8, "x"), position=pos, number=i + 1)
        for i, pos in enumerate(positions)
    ]
    mapped = patcher.map_rosters(_league_data(players))

    rom = synthetic_rom.write_nhl94_genesis_rom(tmp_path / "nhl94.bin")
    out = tmp_path / "out.bin"
    result = patcher.patch(rom_path=rom, output_path=out, rosters=mapped)

    assert (result.teams_patched, result.players_patched) == (1, 23)
    assert [len(n) for n in _read_back(out, BOS_SLOT)[0]] == [8] * 23


def _ranked_squad():
    """Two goalies, eighteen forwards and nine defencemen, named by id."""
    positions = ["G"] * 2 + ["C", "LW", "RW"] * 6 + ["D"] * 9
    return [
        Player(id=n, name=f"P{n:02d}", position=pos, number=n + 1)
        for n, pos in enumerate(positions)
    ]


def _ranked_league(players):
    """One BOS roster whose leaders rank every player by id, highest first."""
    data = _league_data(players)
    data.teams[0].extra["leaders"] = {str(p.id): {"PTS": p.id, "SV%": p.id} for p in players}
    return data


def _named_league(goalies, forwards, defence):
    """One BOS roster listed and ranked best first, each player named by position
    and rank: G1, G2, C1, LW1, RW1, C2, ..., D1, D2, ..."""
    positions = ["G"] * goalies + (["C", "LW", "RW"] * 6)[:forwards] + ["D"] * defence
    players = [
        Player(id=n, name=f"{pos}{positions[: n + 1].count(pos)}", position=pos, number=n + 1)
        for n, pos in enumerate(positions)
    ]
    data = _league_data(players)
    data.teams[0].extra["leaders"] = {
        str(p.id): {"PTS": 99 - p.id, "SV%": 99 - p.id} for p in players
    }
    return data


def test_order_as_given_keeps_the_blocks_and_the_callers_order_inside_them(patcher):
    squad = _ranked_squad()
    given = squad[::2] + squad[1::2]

    mapped = patcher.map_rosters(_ranked_league(given), order_as_given=True)

    goalies = [p for p in given if p.position == "G"][:2]
    forwards = [p for p in given if p.position not in ("G", "D")][:14]
    defence = [p for p in given if p.position == "D"][:7]
    assert [r.name for r in mapped.teams[BOS_SLOT]] == [
        p.name for p in goalies + forwards + defence
    ]


def test_order_as_given_tops_up_nothing_after_the_defencemen(patcher):
    """A third goalie used to fill the 21st slot, after the D block.

    The writer counts goalies off the records, so it put the forwards at 3 when
    they start at 2.
    """
    mapped = patcher.map_rosters(_named_league(3, 12, 6), order_as_given=True)
    names = [r.name for r in mapped.teams[BOS_SLOT]]
    assert len(names) == 20
    assert names[:3] == ["G1", "G2", "C1"]
    assert names[-1] == "D6"


def test_order_as_given_refuses_a_list_with_one_goalie(patcher):
    with pytest.raises(MappingError, match="goalie"):
        patcher.map_rosters(_named_league(1, 14, 7), order_as_given=True)


def test_order_as_given_still_skips_an_empty_roster(patcher):
    mapped = patcher.map_rosters(_league_data([]), order_as_given=True)
    assert mapped.teams[BOS_SLOT] == []


def test_without_order_as_given_the_input_order_is_ignored(patcher):
    squad = _ranked_squad()
    forward = patcher.map_rosters(_ranked_league(squad)).teams[BOS_SLOT]
    backward = patcher.map_rosters(_ranked_league(squad[::-1])).teams[BOS_SLOT]
    assert [r.name for r in forward] == [r.name for r in backward]


def test_the_suggested_order_puts_the_starting_six_first(patcher):
    roster = _named_league(3, 16, 9).teams[0]
    order = [p.name for p in patcher.suggest_squad_order(roster)]
    # G1, the first trio in its C, LW, RW slots and the first pair, then G2.
    assert order[:7] == ["G1", "C1", "LW1", "RW1", "D1", "D2", "G2"]
    assert sorted(order) == sorted(p.name for p in roster.players)


def test_the_suggested_order_maps_to_the_ranked_selection(patcher):
    # Moving the six to the front changes no block's order, so the ROM is the one
    # the ranked selection writes.
    data = _named_league(3, 16, 9)
    ranked = patcher.map_rosters(data).teams[BOS_SLOT]
    data.teams[0].players = patcher.suggest_squad_order(data.teams[0])
    given = patcher.map_rosters(data, order_as_given=True).teams[BOS_SLOT]
    assert [r.name for r in given] == [r.name for r in ranked]


def _liiga_roster(name="Tappara", slot_code="", points=(20, 10)):
    team = Team(
        id=900,
        name=name,
        code=name[:3].upper(),
        league="liiga",
        slot_code=slot_code,
        city="Tampere",
        nickname=name,
    )
    players = [
        Player(id=9000 + k, name=f"L{k}", position="C", number=k + 1) for k in range(len(points))
    ]
    leaders = {
        str(9000 + k): {"GP": 20, "G": p // 2, "A": p - p // 2, "PTS": p}
        for k, p in enumerate(points)
    }
    return TeamRoster(team=team, players=players, extra={"leaders": leaders})


def test_fetch_with_a_league_lays_its_clubs_over_the_first_free_slots(tmp_path, monkeypatch):
    from retro_roster_patcher.core import league_slots

    monkeypatch.setattr(league_slots, "fetch", lambda names, season, *a, **k: [_liiga_roster()])
    p = NHL94GenesisPatcher(cache_dir=tmp_path / "cache", provider="liiga")
    p.api = FakeApi(_teams())
    data = p.fetch(season=2026)
    by_slot = {r.team.slot_code: r.team for r in data.teams}
    assert by_slot["ANA"].name == "Tappara"
    assert by_slot["BOS"].name == "Boston Bruins" and by_slot["CHI"].league == ""
    assert data.league.name == "Liiga"


def test_a_foreign_club_maps_to_the_slot_it_took(patcher):
    data = LeagueData(
        league=League(id=0, name="Liiga", season=2026), teams=[_liiga_roster(slot_code="BOS")]
    )
    mapped = patcher.map_rosters(data)
    slot = patcher.mapper.get_team_slot("BOS")
    assert mapped.teams[slot].team.name == "Tappara"


def test_each_league_ranks_against_itself(patcher):
    nhl = _league_data(
        [Player(id=k, name=f"N{k}", position="C", number=k + 1) for k in range(2)], code="CHI"
    )
    nhl.teams[0].extra["leaders"] = {
        "0": {"GP": 20, "G": 30, "A": 30, "PTS": 60},
        "1": {"GP": 20, "G": 15, "A": 15, "PTS": 30},
    }
    nhl.teams.append(_liiga_roster(slot_code="BOS"))
    mapped = patcher.map_rosters(nhl)
    best_nhl = mapped.teams[patcher.mapper.get_team_slot("CHI")][0]
    best_liiga = mapped.teams[patcher.mapper.get_team_slot("BOS")][0]
    assert best_liiga.attributes == best_nhl.attributes


def test_a_foreign_club_is_written_as_itself_even_without_logos(patcher):
    import types

    from retro_roster_patcher.games.nhl94_genesis import identity
    from retro_roster_patcher.games.nhl94_genesis.models import NHL94GenRoster
    from tests.games.nhl94_genesis.test_identity import _strings

    cartridge = synthetic_rom.build_nhl94_genesis_cartridge()
    identity.expand(cartridge)
    team = _liiga_roster(slot_code="SEA").team
    rosters = MappedRosters(game_id="nhl94-genesis", teams={29: NHL94GenRoster([], team=team)})
    patcher._write_identity(types.SimpleNamespace(data=cartridge), rosters, [29], logos=False)
    assert _strings(cartridge, 29)[:3] == ["Tappara", "TAP", "Tappara"]
