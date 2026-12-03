"""`identity`: today's nicknames and abbreviations in the cartridge's string lists."""

import pytest

from retro_roster_patcher.core.models import MappedRosters
from retro_roster_patcher.games.kgj_wr_snes import identity
from retro_roster_patcher.games.kgj_wr_snes.models import WRTeamRecord
from retro_roster_patcher.games.kgj_wr_snes.patcher import KGJWRPatcher
from tests.fixtures import synthetic_wr_rom as fixture


def _team(slot, nickname, code):
    return WRTeamRecord(slot, nickname, [], [], nickname=nickname.upper(), code=code)


def test_write_names_puts_todays_nicknames_and_codes_in_every_list():
    rom = fixture.build()
    identity.write_names(rom, {16: _team(16, "Mariners", "SEA"), 21: _team(21, "Astros", "HOU")})
    names = identity.read_names(rom)
    assert names[21] == (("ASTROS   ", "ASTROS", "   ASTROS"), "HOU")
    assert names[16] == (("MARINERS ", "MARINERS", " MARINERS"), "SEA")
    assert names[0] == (("N00      ", "N00", "      N00"), "A00")
    assert len(names) == 34


def test_write_names_packs_the_second_list_and_pads_short_codes():
    rom = fixture.build()
    identity.write_names(rom, {18: _team(18, "White Sox", "CWS"), 2: _team(2, "Padres", "SD")})
    names = identity.read_names(rom)
    assert names[18][0] == ("WHITE SOX", "WHITESOX", "WHITE SOX")
    assert names[2][1] == "SD "


def test_write_names_fits_long_nicknames_to_each_lists_width():
    rom = fixture.build()
    identity.write_names(
        rom, {31: _team(31, "Diamondbacks", "ARI"), 19: _team(19, "Guardians", "CLE")}
    )
    names = identity.read_names(rom)
    assert names[31][0][:2] == ("DIAMONDBACKS", "DIAMONDBACKS")
    assert names[19][0] == ("GUARDIANS", "GUARDIANS", "GUARDIANS")
    long = {s: _team(s, "Thunderbirdsarego", f"T{s:02d}") for s in range(28)}
    identity.write_names(rom, long)
    assert identity.read_names(rom)[27][0][0] == "THUNDERBI"
    assert identity.read_names(rom)[33][0][0] == "N33      "


def test_write_names_keeps_every_list_inside_its_region():
    rom = fixture.build()
    before = bytes(rom)
    identity.write_names(rom, {s: _team(s, "Diamondbacks", "ARI") for s in range(32)})
    end = identity.REGIONS[-1][1]
    assert rom[end : end + 8] == before[end : end + 8]
    names = identity.read_names(rom)
    assert names[31][0][1].startswith("DIAMOND") and names[33][0][1] == "N33"
    assert all(n[0][2] == "DIAMONDBA" for n in names[:30])


def test_write_divisions_reports_that_the_cartridge_keeps_its_grouping():
    assert identity.DIVISION_TABLE_AT is None
    assert identity.write_divisions(fixture.build(), {21: "HOU"}) is False


def test_patch_draws_the_names_with_a_copier_header(tmp_path):
    rom = tmp_path / "wr.smc"
    rom.write_bytes(fixture.build(headered=True))
    out = tmp_path / "out.smc"
    team = _team(16, "Mariners", "SEA")
    team.batters, team.pitchers = [None] * 15, [None] * 10
    KGJWRPatcher(tmp_path).patch(
        rom_path=rom,
        output_path=out,
        rosters=MappedRosters(game_id="kgj-wr-snes", teams={16: team}),
    )
    names = identity.read_names(bytearray(out.read_bytes()[512:]))
    assert names[16] == (("MARINERS ", "MARINERS", " MARINERS"), "SEA")


def test_the_right_aligned_list_starts_where_the_cartridge_reads_it():
    import os
    from pathlib import Path

    if not os.environ.get("RETRO_ROSTER_TEST_ROMS"):
        pytest.skip("set RETRO_ROSTER_TEST_ROMS to the directory holding the Winning Run dump")
    rom = Path(os.environ["RETRO_ROSTER_TEST_ROMS"]) / "Ken Griffey Jr.'s Winning Run (USA).sfc"
    if not rom.is_file():
        pytest.skip("no Winning Run dump")
    data = rom.read_bytes()
    assert identity._entries(data, identity.REGIONS[2][0], 2) == [b"  ROCKIES", b"  DODGERS"]
    assert identity.REGIONS[2][0] == fixture.NICKNAMES_AT[2]
