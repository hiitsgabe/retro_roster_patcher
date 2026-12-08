"""`KGJWRPatcher`: registration, analyze, fetch, map and roster patching on the fixture."""

import json
import subprocess
import sys
import textwrap

import pytest

from retro_roster_patcher.core.errors import RomError
from retro_roster_patcher.core.registry import get_patcher
from retro_roster_patcher.games.kgj_wr_snes.patcher import KGJWRPatcher
from retro_roster_patcher.games.kgj_wr_snes.rom_reader import WRRomReader
from retro_roster_patcher.sports.models import Player, Team
from retro_roster_patcher.sports.serde import league_data_to_dict
from tests.fixtures import synthetic_kgj_rom as kgj1_fixture
from tests.fixtures import synthetic_wr_rom as fixture

try:
    import PIL  # noqa: F401

    _NO_PIL = False
except ImportError:
    _NO_PIL = True
needs_pil = pytest.mark.skipif(_NO_PIL, reason="needs the images extra")

SEA, HOU, MIL, TB, ARI = 16, 21, 6, 30, 31
POSITIONS = ("C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "DH")


class FakeApi:
    def __init__(self, teams, batters=15, pitchers=10):
        self._teams = teams
        self._batters, self._pitchers = batters, pitchers
        self.splits_calls = []

    def get_mlb_teams(self):
        return list(self._teams)

    def get_baseball_squad(self, team_id, season=None):
        batters = [
            Player(
                id=team_id * 100 + i,
                name=f"Bat{i:02d} T{team_id}",
                position=POSITIONS[i % 9],
                bats="L",
            )
            for i in range(self._batters)
        ]
        pitchers = [
            Player(
                id=team_id * 100 + 50 + i,
                name=f"Arm{i:02d} T{team_id}",
                position="SP" if i < 5 else "RP",
            )
            for i in range(self._pitchers)
        ]
        return batters + pitchers

    def get_baseball_athlete_stats(self, athlete_id, season):
        if athlete_id % 100 >= 50:
            return {
                "pitching": {"GP": 30, "IP": 100.0, "K": 90, "BB": 30, "ERA": 3.5, "W": 8, "L": 6}
            }
        return {
            "batting": {
                "GP": 140,
                "PA": 500,
                "AB": 450,
                "H": 120,
                "HR": 20,
                "AVG": 0.267,
                "SLG": 0.450,
                "GS": 100,
            },
            "fielding": {"DWAR": 0.5, "FIP": 1000.0},
        }

    def get_baseball_splits(self, athlete_id, season):
        self.splits_calls.append(athlete_id)
        return {
            "vs. Left": {"AB": 100.0, "H": 30.0, "AVG": 0.300},
            "vs. Right": {"AB": 350.0, "H": 90.0},
        }

    def get_baseball_lineup(self, team_id, season):
        return []


def _teams():
    return [
        Team(id=1, name="Seattle Mariners", code="SEA", short_name="Mariners", color="0c2c56"),
        Team(id=2, name="Houston Astros", code="HOU", short_name="Astros"),
        Team(id=3, name="Milwaukee Brewers", code="MIL", short_name="Brewers"),
        Team(id=4, name="Tampa Bay Rays", code="TB", short_name="Rays"),
        Team(id=5, name="Arizona Diamondbacks", code="AZ", short_name="Diamondbacks"),
        Team(id=6, name="Not A Team", code="ZZZ"),
    ]


@pytest.fixture
def patcher(tmp_path):
    p = KGJWRPatcher(cache_dir=tmp_path / "cache")
    p.api = FakeApi(_teams())
    return p


@pytest.fixture
def rom(tmp_path):
    path = tmp_path / "wr.sfc"
    path.write_bytes(fixture.build())
    return path


def _names(path, slot):
    r = WRRomReader(str(path))
    assert r.load() and r.validate()
    return [r.read_batter(slot, s).name for s in range(15)], [
        r.read_pitcher(slot, s).name for s in range(10)
    ]


def test_registered_with_the_first_games_capabilities():
    cls = get_patcher("kgj-wr-snes")
    assert cls is KGJWRPatcher
    assert (cls.platform, cls.sport) == ("snes", "baseball")
    assert cls.providers == ("espn", "aaa", "aa", "a+", "a", "lmb", "npb")
    assert cls.league_providers == cls.providers[1:]
    assert cls.requires_slot_mapping is False and cls.supports_looks is True


def test_importing_the_package_root_is_what_registers_the_game():
    script = textwrap.dedent(
        """
        import retro_roster_patcher as rrp
        print(",".join(sorted(info.game_id for info in rrp.list_patchers())))
        """
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )
    assert "kgj-wr-snes" in result.stdout.strip().split(",")


def test_analyze_lists_thirty_slots_with_tampa_bay_and_arizona(patcher, rom):
    info = patcher.analyze_rom(rom)
    assert info.is_valid and info.game_id == "kgj-wr-snes"
    assert [s.index for s in info.slots] == [*range(28), 30, 31]
    assert info.slots[16].display_name == "Mariners"
    assert info.slots[16].current_name == "First player: T16B00"
    assert info.slots[28].display_name == "Devil Rays"
    assert info.extra == {"has_header": False, "grown": False}


def test_analyze_declines_another_game(patcher, tmp_path):
    path = kgj1_fixture.write_kgj_rom(tmp_path / "kgj.sfc")
    assert patcher.analyze_rom(path).is_valid is False
    with pytest.raises(RomError):
        patcher.analyze_rom(tmp_path / "missing.sfc")


def test_fetch_keeps_only_mapped_clubs_and_asks_splits_for_batters(patcher):
    data = patcher.fetch(season=2026)
    assert [r.team.code for r in data.teams] == ["SEA", "HOU", "MIL", "TB", "AZ"]
    sea = data.teams[0]
    assert set(sea.extra) >= {"stats", "fielding", "splits", "lineup", "lineup_size"}
    assert sea.extra["lineup_size"] == 9
    assert data.teams[1].extra["lineup_size"] == 9  # Houston sits in an AL slot, as in 1996
    assert data.teams[2].extra["lineup_size"] == 8
    assert sea.extra["splits"]["100"]["vsL.H"] == 30.0
    assert all(pid % 100 < 50 for pid in patcher.api.splits_calls)


def test_map_rosters_follows_the_cartridges_slots(patcher):
    mapped = patcher.map_rosters(patcher.fetch(season=2026))
    assert set(mapped.teams) == {SEA, HOU, MIL, TB, ARI}
    sea = mapped.teams[SEA]
    assert (sea.name, sea.city, sea.nickname, sea.code, sea.team_id) == (
        "Mariners",
        "SEATTLE",
        "MARINERS",
        "SEA",
        1,
    )
    assert sea.colors == ((0x0C, 0x2C, 0x56),)
    assert len(sea.batters) == 15 and len(sea.pitchers) == 10
    assert sorted(b.position for b in sea.batters[:9]) == sorted(POSITIONS)
    mil = mapped.teams[MIL]
    assert sorted(b.position for b in mil.batters[:8]) == sorted(p for p in POSITIONS if p != "DH")
    assert "DH" not in {b.position for b in mil.batters[:8]}
    assert [p.reliever for p in sea.pitchers] == [False] * 5 + [True] * 5


def test_patch_writes_the_mapped_clubs_and_leaves_the_rest(patcher, rom, tmp_path):
    out = tmp_path / "out.sfc"
    result = patcher.patch(
        rom_path=rom,
        output_path=out,
        rosters=patcher.map_rosters(patcher.fetch(season=2026)),
        looks=False,
    )
    assert (result.teams_patched, result.players_patched) == (7, 175)
    assert _names(out, 29)[0][0].startswith("BAT")
    batters, pitchers = _names(out, SEA)
    assert batters[0] == "BAT00 T1" and pitchers[9] == "ARM09 T1"
    assert _names(out, 0)[0][0] == "T00B00"
    assert _names(out, ARI)[0][0] == "BAT00 T5"


def test_patch_writes_a_full_team_from_a_short_squad(patcher, rom, tmp_path):
    patcher.api = FakeApi(_teams()[:1], batters=9, pitchers=6)
    out = tmp_path / "out.sfc"
    patcher.patch(
        rom_path=rom,
        output_path=out,
        rosters=patcher.map_rosters(patcher.fetch(season=2026)),
        looks=False,
    )
    batters, pitchers = _names(out, SEA)
    assert not any(n.startswith("T16") for n in batters + pitchers)
    assert len(set(batters[:9])) == 9


def test_patch_refuses_a_rom_of_another_game(patcher, tmp_path):
    path = kgj1_fixture.write_kgj_rom(tmp_path / "kgj.sfc")
    with pytest.raises(RomError):
        patcher.patch(
            rom_path=path,
            output_path=tmp_path / "o.sfc",
            rosters=patcher.map_rosters(patcher.fetch(season=2026)),
        )


def test_cli_patch_runs_end_to_end(patcher, rom, tmp_path):
    from retro_roster_patcher.cli.__main__ import main

    rosters = tmp_path / "rosters.json"
    rosters.write_text(
        json.dumps(league_data_to_dict(patcher.fetch(season=2026))), encoding="utf-8"
    )
    out = tmp_path / "out.sfc"
    args = ["--rom", str(rom), "--out", str(out), "--rosters", str(rosters)]
    code = main(["--json", "patch", "--game", "kgj-wr-snes", *args, "--cache-dir", str(tmp_path)])
    assert code == 0
    assert _names(out, SEA)[0][0] == "BAT00 T1"


@needs_pil
def test_patch_draws_logos_from_assets_into_a_grown_image(patcher, rom, tmp_path):
    from PIL import Image

    from retro_roster_patcher.games.kgj_wr_snes import logos

    assets = tmp_path / "assets" / "logos"
    assets.mkdir(parents=True)
    Image.new("RGBA", (64, 64), (200, 30, 30, 255)).save(assets / "1.png")
    patcher.assets_dir = tmp_path / "assets"
    out = tmp_path / "out.sfc"
    patcher.patch(
        rom_path=rom,
        output_path=out,
        rosters=patcher.map_rosters(patcher.fetch(season=2026)),
        looks=False,
    )
    data = out.read_bytes()
    assert len(data) == fixture.ROM_SIZE * 2
    assert logos.record_at(data, SEA, 0) >= 0x400000
    assert logos.render_logo(data, SEA, 0).getpixel((24, 24))[:3] == pytest.approx(
        (200, 30, 30), abs=12
    )
    assert logos.record_at(data, 0, 0) >= 0x400000


@needs_pil
def test_patch_without_logos_keeps_the_cartridges_coins_but_draws_the_wordmarks(
    patcher, rom, tmp_path
):
    from retro_roster_patcher.games.kgj_wr_snes import logos, wordmarks

    out = tmp_path / "out.sfc"
    patcher.patch(
        rom_path=rom,
        output_path=out,
        rosters=patcher.map_rosters(patcher.fetch(season=2026)),
        looks=False,
        logos=False,
    )
    data = out.read_bytes()
    assert len(data) == fixture.ROM_SIZE * 2
    assert (
        logos.record_at(data, SEA, 0)
        == fixture.LOGO_RECORDS_AT + SEA * 8 * fixture.LOGO_RECORD_ROOM
    )
    assert wordmarks.record_at(data, SEA) >= 0x400000
    assert wordmarks.record_at(data, 0) == fixture.WORDMARK_RECORDS_AT


@needs_pil
def test_patch_draws_the_title_picture_and_exports_it(patcher, rom, tmp_path):
    from PIL import Image

    from retro_roster_patcher.games.kgj_wr_snes import screens

    picture = tmp_path / "title.png"
    Image.new("RGB", (256, 224), (200, 30, 30)).save(picture)
    out = tmp_path / "out.sfc"
    patcher.patch(
        rom_path=rom,
        output_path=out,
        rosters=patcher.map_rosters(patcher.fetch(season=2026)),
        looks=False,
        logos=False,
        images={"title": picture},
    )
    data = out.read_bytes()
    assert screens.render(data, screens.SLOTS[0]).getpixel((40, 40)) == pytest.approx(
        (200, 30, 30), abs=8
    )
    assert patcher.image_slots == ("title",)
    exported = patcher.export_images(out, tmp_path / "shots")
    assert [p.name for p in exported] == ["title.png"]


def test_patch_without_pillow_still_writes_the_rosters(patcher, rom, tmp_path, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "PIL", None)
    notes = []
    patcher.on_status = notes.append
    out = tmp_path / "out.sfc"
    result = patcher.patch(
        rom_path=rom,
        output_path=out,
        rosters=patcher.map_rosters(patcher.fetch(season=2026)),
        looks=False,
        logos=False,
    )
    assert result.players_patched == 175
    assert any("wordmarks skipped" in n for n in notes)


class FakeLeague(FakeApi):
    def __init__(self, clubs):
        super().__init__([])
        self._clubs = clubs
        self.squad_calls = []

    def teams(self, season):
        return list(self._clubs)

    def get_baseball_squad(self, team_id, season=None):
        self.squad_calls.append(team_id)
        return super().get_baseball_squad(team_id, season)


def _npb(n):
    return [
        Team(
            id=900 + k,
            name=f"Club {k:02d}",
            code=f"C{k:02d}",
            city=f"City {k}",
            nickname=f"Nick {k}",
            league="npb",
            logo_url=f"https://logo/{k}.gif",
        )
        for k in range(n)
    ]


def _league_patcher(tmp_path, clubs, provider="npb"):
    p = KGJWRPatcher(cache_dir=tmp_path / "cache", provider=provider)
    p.api = FakeApi(_teams())
    p.league_api = {provider: FakeLeague(clubs)}
    return p


def test_league_clubs_take_free_slots_but_never_the_all_stars(tmp_path):
    p = _league_patcher(tmp_path, _npb(30))
    data = p.fetch(season=2026)
    slots = {p.mapper.get_team_slot(r.team.slot_code) for r in data.teams}
    assert len(data.teams) == 30 and 28 not in slots and 29 not in slots
    assert all(r.team.league == "npb" for r in data.teams)


def test_a_league_club_plays_under_its_own_name(tmp_path):
    p = _league_patcher(tmp_path, _npb(1))
    data = p.fetch(season=2026)
    club = next(r for r in data.teams if r.team.league)
    slot = p.mapper.get_team_slot(club.team.slot_code)
    record = p.map_rosters(data).teams[slot]
    assert (record.city, record.nickname, record.code) == ("CITY 0", "NICK 0", "C00")
    assert record.logo_url == "https://logo/0.gif"
    assert 900 in p.league_api["npb"].squad_calls


def test_a_parent_slot_is_kept_for_the_minors(tmp_path):
    tacoma = Team(
        id=529,
        name="Tacoma Rainiers",
        code="TAC",
        city="Tacoma",
        nickname="Rainiers",
        league="aaa",
        slot_code="SEA",
    )
    p = _league_patcher(tmp_path, [tacoma], "aaa")
    data = p.fetch(season=2026)
    sea = p.mapper.get_team_slot("SEA")
    assert [r.team.name for r in data.teams if p.mapper.get_team_slot(r.team.slot_code) == sea] == [
        "Tacoma Rainiers"
    ]


def test_a_foreign_club_left_without_a_logo_is_named(tmp_path):
    said = []
    p = _league_patcher(tmp_path, _npb(1))
    p.on_status = said.append
    data = p.fetch(season=2026)
    rosters = p.map_rosters(data)
    p._note_bare_logos(rosters, set())
    assert any("NICK 0" in line for line in said)
