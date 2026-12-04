"""`screens`: the title picture as an `--image` slot."""

import pytest

from retro_roster_patcher.core.errors import CapabilityError
from retro_roster_patcher.games.kgj_wr_snes import screens
from tests.fixtures import synthetic_wr_rom as fixture

PIL = pytest.importorskip("PIL")
from PIL import Image  # noqa: E402


def _picture():
    image = Image.new("RGB", (256, 224), (200, 30, 30))
    image.paste((20, 40, 200), (0, 112, 256, 224))
    return image


def test_export_writes_the_title_at_screen_size(tmp_path):
    rom_path = tmp_path / "wr.sfc"
    rom_path.write_bytes(fixture.build())
    paths = screens.export(rom_path, tmp_path / "out")
    assert [p.name for p in paths] == ["title.png"]
    assert Image.open(paths[0]).size == (256, 224)


def test_render_reads_the_cartridges_tiles_through_the_map():
    image = screens.render(fixture.build(), screens.SLOTS[0])
    assert image.size == (256, 224)
    assert image.getpixel((0, 0)) != image.getpixel((128, 112))


def test_draw_round_trips_a_two_colour_picture():
    rom = fixture.build(grown=True)
    notes = screens.write(rom, {"title": _picture()})
    assert notes
    back = screens.render(rom, screens.SLOTS[0])
    assert back.getpixel((40, 40)) == pytest.approx((200, 30, 30), abs=8)
    assert back.getpixel((200, 200)) == pytest.approx((20, 40, 200), abs=8)


def test_write_twice_is_identical():
    rom = fixture.build(grown=True)
    screens.write(rom, {"title": _picture()})
    again = bytearray(rom)
    screens.write(again, {"title": _picture()})
    assert again == rom


def test_write_needs_a_grown_image_and_known_slots():
    with pytest.raises(ValueError):
        screens.write(fixture.build(), {"title": _picture()})
    with pytest.raises(CapabilityError):
        screens.load_images({"boot": b""}, lambda _: None)
