"""A club's two colours read off its logo."""

import io

import pytest

from retro_roster_patcher.core.logo_colors import colors


def _png(fill, size=(40, 40), rects=()):
    from PIL import Image

    image = Image.new("RGBA", size, fill)
    for box, colour in rects:
        image.paste(colour, box)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _close(hex_value, rgb, tolerance=24):
    got = tuple(int(hex_value[i : i + 2], 16) for i in (0, 2, 4))
    return all(abs(a - b) <= tolerance for a, b in zip(got, rgb, strict=True))


def test_no_picture_gives_the_fallback():
    assert colors(None) == ("808080", "FFFFFF")
    assert colors(None, ("C60000", "000000")) == ("C60000", "000000")


def test_garbage_gives_the_fallback():
    assert colors(b"not a picture") == ("808080", "FFFFFF")


def test_the_two_main_colours_most_common_first():
    pytest.importorskip("PIL")
    png = _png((200, 30, 30, 255), rects=[((0, 0, 40, 12), (30, 30, 200, 255))])
    main, other = colors(png)
    assert _close(main, (200, 30, 30)) and _close(other, (30, 30, 200))


def test_transparency_is_not_a_colour():
    pytest.importorskip("PIL")
    png = _png(
        (0, 0, 0, 0),
        rects=[((10, 10, 30, 30), (0, 120, 60, 255)), ((10, 10, 30, 14), (250, 250, 250, 255))],
    )
    main, other = colors(png)
    assert _close(main, (0, 120, 60)) and _close(other, (250, 250, 250))


def test_a_colour_leads_white_even_when_white_covers_more():
    pytest.importorskip("PIL")
    png = _png((255, 255, 255, 255), rects=[((0, 0, 40, 10), (0, 40, 140, 255))])
    main, other = colors(png)
    assert _close(main, (0, 40, 140)) and _close(other, (255, 255, 255))


def test_black_and_white_only_logo_gives_those_two():
    pytest.importorskip("PIL")
    png = _png((0, 0, 0, 255), rects=[((0, 0, 40, 15), (255, 255, 255, 255))])
    assert {colors(png)[0][:2], colors(png)[1][:2]} == {"00", "FF"}


def test_one_colour_logo_pairs_it_with_white():
    pytest.importorskip("PIL")
    main, other = colors(_png((200, 30, 30, 255)))
    assert _close(main, (200, 30, 30)) and other == "FFFFFF"
