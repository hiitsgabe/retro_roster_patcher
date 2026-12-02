"""`WRRomReader` against the synthetic cartridge and, when present, the retail dump."""

import dataclasses
import os
from pathlib import Path

import pytest

from retro_roster_patcher.games.kgj_wr_snes.rom_reader import WRRomReader
from tests.fixtures import synthetic_wr_rom as fixture


def _reader(path):
    reader = WRRomReader(str(path))
    assert reader.load()
    return reader


@pytest.mark.parametrize("headered", [False, True])
def test_validate_accepts_the_cartridge_with_or_without_a_copier_header(tmp_path, headered):
    path = tmp_path / "wr.sfc"
    path.write_bytes(fixture.build(headered=headered))
    reader = _reader(path)
    assert reader.validate()
    info = reader.get_info()
    assert info.is_valid and info.has_header is headered and not info.grown


def test_validate_accepts_a_grown_image_and_refuses_other_sizes(tmp_path):
    grown = tmp_path / "g.sfc"
    grown.write_bytes(fixture.build(grown=True))
    g = _reader(grown)
    assert g.validate() and g.get_info().grown
    other = tmp_path / "o.sfc"
    other.write_bytes(fixture.build()[:0x200000])
    assert not _reader(other).validate()


def test_validate_refuses_another_title(tmp_path):
    rom = fixture.build()
    rom[0xFFC0 : 0xFFC0 + 20] = b"KEN GRIFFEY JR BASEBA"[:20]
    path = tmp_path / "x.sfc"
    path.write_bytes(rom)
    reader = _reader(path)
    assert not reader.validate()
    assert not reader.get_info().is_valid


def test_read_batter_and_pitcher_decode_the_fixture(tmp_path):
    path = tmp_path / "wr.smc"
    path.write_bytes(fixture.build(headered=True))
    r = _reader(path)
    assert r.validate()
    b = r.read_batter(16, 3)
    assert (b.name, b.at_bats, b.hits) == ("T16B03", 116, 3)
    p = r.read_pitcher(27, 9)
    assert (p.name, p.strikeouts, p.reliever) == ("T27P09", 279, True)
    assert not r.read_pitcher(27, 4).reliever
    assert r.batter_offset(0, 0) == 512 + 0x40000
    assert r.pitcher_offset(0, 0) == 512 + 0x447B8
    assert r.get_info().first_players[:2] == ["T00B00", "T01B00"]


def test_retail_griffey_is_a_seattle_batter():
    if not os.environ.get("RETRO_ROSTER_TEST_ROMS"):
        pytest.skip("set RETRO_ROSTER_TEST_ROMS to the directory holding the Winning Run dump")
    rom = Path(os.environ["RETRO_ROSTER_TEST_ROMS"]) / "Ken Griffey Jr.'s Winning Run (USA).sfc"
    r = _reader(rom)
    assert r.validate()
    seattle = [r.read_batter(16, s) for s in range(15)]
    griffey = next(b for b in seattle if b.name == "KEN GRIFFEY JR")
    assert (griffey.avg, griffey.slg, griffey.bats, griffey.position) == (321, 617, "L", "CF")
    assert griffey.ratings.hit_l == 15
    assert sorted(b.position for b in seattle[:9]) == sorted(fixture.POSITIONS)
    ace = r.read_pitcher(16, 0)
    assert ace.name == "BOLT LIGHTNING"
    assert ace.throws == "L" and not ace.reliever
    assert (ace.wins, ace.losses, ace.era) == (9, 11, 295)
    assert (ace.br9, ace.so9, ace.special) == (1063, 1067, 6)


def test_retail_griffey_ratings_match_the_card():
    if not os.environ.get("RETRO_ROSTER_TEST_ROMS"):
        pytest.skip("set RETRO_ROSTER_TEST_ROMS to the directory holding the Winning Run dump")
    rom = Path(os.environ["RETRO_ROSTER_TEST_ROMS"]) / "Ken Griffey Jr.'s Winning Run (USA).sfc"
    r = _reader(rom)
    seattle = [r.read_batter(16, s) for s in range(15)]
    griffey = next(b for b in seattle if b.name == "KEN GRIFFEY JR")
    assert dataclasses.astuple(griffey.ratings) == (15, 15, 15, 12, 14, 14)
    ace = r.read_pitcher(16, 0)
    assert dataclasses.astuple(ace.ratings) == (15, 12, 15, 0, 6, 7)
