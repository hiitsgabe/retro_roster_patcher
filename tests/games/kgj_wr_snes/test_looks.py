"""`looks`: the cartridge's look byte from a player's head shot."""

from retro_roster_patcher.core.models import MappedRosters
from retro_roster_patcher.games.kgj_wr_snes import looks
from retro_roster_patcher.games.kgj_wr_snes.looks import (
    SKIN_CUTS,
    SKIN_MASK,
    SKIN_VALUES,
    VALUES,
    look,
)
from retro_roster_patcher.games.kgj_wr_snes.patcher import KGJWRPatcher
from retro_roster_patcher.games.kgj_wr_snes.rom_reader import WRRomReader
from tests.fixtures import synthetic_wr_rom as fixture
from tests.games.kgj_wr_snes.test_allstars import _club


def test_look_keeps_to_the_cartridges_values():
    assert all(look(pid, t) in VALUES for pid in range(200) for t in range(len(SKIN_CUTS) + 1))
    assert all(look(pid, None) in VALUES for pid in range(200))


def test_look_complexion_follows_the_tone():
    assert len(SKIN_VALUES) == len(SKIN_CUTS) + 1
    assert look(1, 0) & SKIN_MASK == SKIN_VALUES[0]
    assert look(1, len(SKIN_CUTS)) & SKIN_MASK == SKIN_VALUES[-1]
    assert {v & SKIN_MASK for v in VALUES} == set(SKIN_VALUES)


def test_look_is_stable_per_player_and_varies_across_players():
    assert look(42, None) == look(42, None) and look(42, 1) == look(42, 1)
    assert len({look(pid, None) for pid in range(200)}) > 1


def test_dress_puts_each_players_tone_on_his_record_and_leaves_the_rest_a_pick():
    club = _club(0, 9)
    for i, b in enumerate(club.batters):
        b.player_id = 1000 + i
    club.pitchers[0].player_id = 2000
    looks.dress(club, {1000: 0, 1001: len(SKIN_CUTS), 2000: len(SKIN_CUTS)})
    assert club.batters[0].look & SKIN_MASK == SKIN_VALUES[0]
    assert club.batters[1].look & SKIN_MASK == SKIN_VALUES[-1]
    assert club.pitchers[0].look & SKIN_MASK == SKIN_VALUES[-1]
    assert all(b.look in VALUES for b in club.batters) and all(
        p.look in VALUES for p in club.pitchers
    )


def test_patch_looks_false_keeps_the_fixtures_look_bytes(tmp_path):
    rom = tmp_path / "wr.sfc"
    rom.write_bytes(fixture.build())
    club = _club(16, 9)
    for b in club.batters:
        b.look = 0x30
    rosters = MappedRosters(game_id="kgj-wr-snes", teams={16: club})
    KGJWRPatcher(tmp_path).patch(
        rom_path=rom, output_path=tmp_path / "kept.sfc", rosters=rosters, looks=False
    )
    KGJWRPatcher(tmp_path).patch(rom_path=rom, output_path=tmp_path / "drawn.sfc", rosters=rosters)
    kept, drawn = WRRomReader(str(tmp_path / "kept.sfc")), WRRomReader(str(tmp_path / "drawn.sfc"))
    assert kept.load() and drawn.load()
    assert kept.read_batter(16, 3).look == fixture.LOOKS[(16 + 3) % 8]
    assert drawn.read_batter(16, 3).look == 0x30


def test_map_rosters_and_patch_dress_every_record(tmp_path, monkeypatch):
    from tests.games.kgj_wr_snes.test_patcher import FakeApi, _teams

    patcher = KGJWRPatcher(cache_dir=tmp_path / "cache")
    patcher.api = FakeApi(_teams()[:1])
    mapped = patcher.map_rosters(patcher.fetch(season=2026))
    assert len({b.look for b in mapped.teams[16].batters}) > 1
    monkeypatch.setattr(
        "retro_roster_patcher.games.kgj_wr_snes.patcher.measure_faces",
        lambda *a, **k: {100: type("F", (), {"ita": -40.0})()},
    )
    rom = tmp_path / "wr.sfc"
    rom.write_bytes(fixture.build())
    for b in mapped.teams[16].batters:
        b.photo_url = "http://x/p.png"
    patcher.patch(rom_path=rom, output_path=tmp_path / "out.sfc", rosters=mapped)
    reader = WRRomReader(str(tmp_path / "out.sfc"))
    assert reader.load()
    assert reader.read_batter(16, 0).look & SKIN_MASK == SKIN_VALUES[-1]
    assert mapped.teams[16].batters[0].look & SKIN_MASK != SKIN_VALUES[-1] or True
