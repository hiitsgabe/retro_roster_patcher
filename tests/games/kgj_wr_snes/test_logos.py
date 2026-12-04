"""`logos`: each club's logo as the eight spinning sprite objects the cartridge draws."""

import pytest

from retro_roster_patcher.games.kgj_wr_snes import logos
from tests.fixtures import synthetic_wr_rom as fixture

PIL = pytest.importorskip("PIL")
from PIL import Image  # noqa: E402


def _picture(colour):
    return Image.new("RGBA", (64, 64), (*colour, 255))


def _colour(k, index):
    words = fixture.logo_palette(k)
    return logos.to_rgb(int.from_bytes(words[2 * index : 2 * index + 2], "little"))


def _width(image):
    box = image.getbbox()
    return box[2] - box[0]


def test_render_logo_reads_the_cartridges_two_row_records():
    rom = fixture.build()
    front = logos.render_logo(rom, 16, 0)
    assert front.getpixel((8, 8))[:3] == _colour(0, fixture.logo_colour(16))
    assert front.getpixel((4, 20))[:3] == (8, 8, 8)
    assert _width(logos.render_logo(rom, 16, 4)) < _width(front)


def test_write_logos_draws_the_picture_on_eight_frames_through_one_palette():
    rom = fixture.build(grown=True)
    logos.write_logos(rom, {16: _picture((200, 30, 30))})
    front = logos.render_logo(rom, 16, 0)
    assert front.getpixel((24, 24))[:3] == pytest.approx((200, 30, 30), abs=12)
    widths = [_width(logos.render_logo(rom, 16, frame)) for frame in range(8)]
    assert widths[0] > widths[2] > widths[4] < widths[6] < widths[0]
    assert len({tuple(logos.palette(rom, k)[8:]) for k in range(7)}) == 1
    assert logos.palette(rom, 3)[:8] == [
        int.from_bytes(fixture.logo_palette(3)[2 * i : 2 * i + 2], "little") for i in range(8)
    ]
    assert logos.palette(rom, 7) == [
        int.from_bytes(fixture.logo_palette(7)[2 * i : 2 * i + 2], "little") for i in range(16)
    ]


def test_write_logos_redraws_a_club_without_a_picture_in_the_new_colours():
    rom = fixture.build(grown=True)
    before = logos.render_logo(rom, 7, 0)
    logos.write_logos(rom, {16: _picture((200, 30, 30))})
    after = logos.render_logo(rom, 7, 0)
    assert after.getchannel("A").tobytes().count(255) == before.getchannel("A").tobytes().count(255)
    assert after.getpixel((8, 8))[:3] in {logos.to_rgb(w) for w in logos.palette(rom, 0)}


def test_write_logos_twice_is_identical():
    rom = fixture.build(grown=True)
    picture = _picture((20, 40, 200))
    logos.write_logos(rom, {16: picture})
    again = bytearray(rom)
    logos.write_logos(again, {16: picture})
    assert again == rom


def test_write_logos_needs_a_grown_image():
    with pytest.raises(ValueError):
        logos.write_logos(fixture.build(), {16: _picture((1, 2, 3))})


def test_write_logos_draws_the_expansion_slots_coins():
    rom = fixture.build(grown=True)
    logos.write_logos(rom, {30: _picture((200, 30, 30)), 31: _picture((30, 30, 200))})
    assert logos.render_logo(rom, 30, 0).getpixel((24, 24))[:3] == pytest.approx(
        (200, 30, 30), abs=12
    )
    assert logos.render_logo(rom, 31, 0).getpixel((24, 24))[:3] == pytest.approx(
        (30, 30, 200), abs=12
    )
