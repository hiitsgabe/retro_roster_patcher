"""`WRRomWriter` round trips through `WRRomReader` on the synthetic cartridge."""

import dataclasses

import pytest

from retro_roster_patcher.games.kgj_wr_snes.models import (
    WRBatter,
    WRBatterRatings,
    WRPitcher,
    WRPitcherRatings,
    WRTeamRecord,
)
from retro_roster_patcher.games.kgj_wr_snes.rom_reader import WRRomReader
from retro_roster_patcher.games.kgj_wr_snes.rom_writer import WRRomWriter, encode_name
from tests.fixtures import synthetic_wr_rom as fixture

JUDGE = WRBatter(
    name="AARON JUDGE", position="RF", bats="R", games=150, at_bats=550, runs=120,
    hits=170, doubles=30, triples=1, home_runs=50, rbi=120, walks=100, steals=10,
    avg=309, slg=650, ratings=WRBatterRatings(12, 13, 15, 6, 9, 10), look=0x12,
)  # fmt: skip
SKUBAL = WRPitcher(
    name="TARIK SKUBAL", throws="L", wins=18, losses=4, saves=0, games=31, innings=192,
    hits=140, runs=50, walks=35, strikeouts=228, era=226, br9=820, so9=1069, special=6,
    ratings=WRPitcherRatings(14, 13, 15, 9, 8, 11), look=0x20,
)  # fmt: skip


def _writer(tmp_path, **kwargs):
    src = tmp_path / "in.sfc"
    src.write_bytes(fixture.build(**{k: v for k, v in kwargs.items() if k != "looks"}))
    w = WRRomWriter(str(src), str(tmp_path / "out.sfc"), looks=kwargs.get("looks", True))
    assert w.load()
    return w


def _read_back(w):
    w.update_checksum()
    assert w.finalize()
    r = WRRomReader(w.output_path)
    assert r.load() and r.validate()
    return r


def test_write_batter_round_trips_through_the_reader(tmp_path):
    w = _writer(tmp_path)
    w.write_batter(26, 0, JUDGE)
    back = _read_back(w).read_batter(26, 0)
    assert dataclasses.replace(back, player_id=0, photo_url="") == JUDGE


def test_a_left_handed_batter_round_trips_and_packs_the_hand_above_the_position(tmp_path):
    w = _writer(tmp_path)
    lefty = dataclasses.replace(JUDGE, name="JOSH NAYLOR", bats="L", position="1B")
    switch = dataclasses.replace(JUDGE, name="CAL RALEIGH", bats="S", position="C")
    w.write_batter(16, 4, lefty)
    w.write_batter(16, 2, switch)
    r = _read_back(w)
    assert (r.read_batter(16, 4).bats, r.read_batter(16, 4).position) == ("L", "1B")
    assert (r.read_batter(16, 2).bats, r.read_batter(16, 2).position) == ("S", "C")
    assert r.data[r.batter_offset(16, 4) + 15] == 0x42
    assert r.data[r.batter_offset(16, 2) + 15] == 0x85


def test_write_pitcher_sets_the_reliever_bit_from_the_slot(tmp_path):
    w = _writer(tmp_path)
    w.write_pitcher(25, 7, SKUBAL)
    w.write_pitcher(25, 2, SKUBAL)
    r = _read_back(w)
    closer, starter = r.read_pitcher(25, 7), r.read_pitcher(25, 2)
    assert closer.reliever and not starter.reliever
    assert dataclasses.replace(closer, reliever=False) == SKUBAL
    assert starter == SKUBAL


def test_write_team_skips_none_and_counts_records(tmp_path):
    w = _writer(tmp_path)
    team = WRTeamRecord(16, "Mariners", [JUDGE] + [None] * 14, [None] * 9 + [SKUBAL])
    assert w.write_team(16, team) == 2
    r = _read_back(w)
    assert r.read_batter(16, 1).name == "T16B01"
    assert r.read_pitcher(16, 9).name == "TARIK SKUBAL"


def test_looks_false_keeps_the_slots_look_byte(tmp_path):
    w = _writer(tmp_path, looks=False)
    w.write_batter(3, 4, JUDGE)
    w.write_pitcher(3, 4, SKUBAL)
    r = _read_back(w)
    assert r.read_batter(3, 4).look == fixture.LOOKS[7]
    assert r.read_pitcher(3, 4).look == fixture.LOOKS[7]
    assert r.data[r.batter_offset(3, 4) + 31] == fixture.LOOKS[7]
    assert r.data[r.pitcher_offset(3, 4) + 32] == fixture.LOOKS[7]


def test_values_are_clamped_to_their_fields(tmp_path):
    w = _writer(tmp_path)
    w.write_batter(0, 0, dataclasses.replace(JUDGE, home_runs=300, at_bats=70000))
    back = _read_back(w).read_batter(0, 0)
    assert (back.home_runs, back.at_bats) == (255, 65535)


def test_encode_name_rejects_fifteen_characters():
    with pytest.raises(ValueError):
        encode_name("ABCDEFGHIJKLMNO")
    assert encode_name("O'RILEY") == b"O'RILEY" + bytes(8)
    assert encode_name("jose ramirez") == b"JOSE RAMIREZ" + bytes(3)


@pytest.mark.parametrize("grown", [False, True])
def test_update_checksum_balances_every_header(tmp_path, grown):
    w = _writer(tmp_path, grown=grown, headered=True)
    w.write_batter(0, 0, JUDGE)
    w.update_checksum()
    body = w.data[512:]
    for h in (0xFFC0, 0x40FFC0) if grown else (0xFFC0,):
        complement = int.from_bytes(body[h + 0x1C : h + 0x1E], "little")
        checksum = int.from_bytes(body[h + 0x1E : h + 0x20], "little")
        assert complement ^ checksum == 0xFFFF
        assert checksum == sum(body) & 0xFFFF
