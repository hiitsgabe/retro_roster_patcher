"""`wordmarks`: city over nickname on the VS screen, as the cartridge's sprite objects."""

import pytest

from retro_roster_patcher.games.kgj_wr_snes import wordmarks
from retro_roster_patcher.games.kgj_wr_snes.models import WRTeamRecord
from tests.fixtures import synthetic_wr_rom as fixture

pytest.importorskip("PIL")


def _team(slot, city, nickname):
    return WRTeamRecord(slot, nickname, [], [], city=city, nickname=nickname)


def test_render_fits_the_longest_names_in_white():
    image = wordmarks.render("SACRAMENTO", "ATHLETICS")
    assert image.size == wordmarks.sprites.WORDMARK.canvas
    box = image.getbbox()
    assert box is not None and box[2] - box[0] > 60
    data = image.tobytes()
    colours = {data[i : i + 3] for i in range(0, len(data), 4) if data[i + 3]}
    assert colours == {b"\xff\xff\xff"}


def test_write_wordmarks_draws_each_club_and_whitens_every_palette():
    rom = fixture.build(grown=True)
    wordmarks.write_wordmarks(rom, {16: _team(16, "Seattle", "Mariners")})
    assert wordmarks.record_at(rom, 16) >= 0x400000
    assert (
        wordmarks.record_at(rom, 7)
        == fixture.WORDMARK_RECORDS_AT + 7 * fixture.WORDMARK_RECORD_ROOM
    )
    image = wordmarks.render_wordmark(rom, 16)
    assert image.getbbox() is not None
    assert len({tuple(wordmarks.palette(rom, k)) for k in range(29)}) == 1
    assert wordmarks.palette(rom, 0)[15] == 0x7FFF


def test_write_wordmarks_twice_is_identical():
    rom = fixture.build(grown=True)
    teams = {16: _team(16, "Seattle", "Mariners"), 21: _team(21, "Houston", "Astros")}
    wordmarks.write_wordmarks(rom, teams)
    again = bytearray(rom)
    wordmarks.write_wordmarks(again, teams)
    assert again == rom


def test_write_wordmarks_needs_a_grown_image():
    with pytest.raises(ValueError):
        wordmarks.write_wordmarks(fixture.build(), {16: _team(16, "Seattle", "Mariners")})
