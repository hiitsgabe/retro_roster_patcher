"""Other leagues' clubs dressed on the donor's uniforms, on hand-built shapes,
archives and a hand-built disc."""

from __future__ import annotations

import io
import random

import pytest

from retro_roster_patcher.formats import iso9660, shpm
from retro_roster_patcher.formats.ea_tdb import (
    BigfEntry,
    bigf_build,
    bigf_parse,
    refpack_compress,
    refpack_decompress,
)
from retro_roster_patcher.games.mvp_psp import uniforms
from tests.fixtures import synthetic_iso as iso
from tests.fixtures import synthetic_shpm as synthetic

pytest.importorskip("PIL")

RED = (180, 30, 40, 255)
WHITE = (235, 235, 240, 255)
GREY = (150, 150, 155, 255)
GREEN = (20, 120, 60)
TIGERS = uniforms.Club(GREEN, "TIGERS")
SIZES = {"jers": (64, 64), "hat ": (64, 32), "lega": (64, 128)}


def _picture(name, fabric, art=None, seed=None):
    from PIL import Image

    picture = Image.new("RGBA", SIZES[name], fabric)
    if art is not None:
        for x in range(art[0], art[2]):
            for y in range(art[1], art[3]):
                picture.putpixel((x, y), RED)
    if seed is not None:
        noise = random.Random(seed)
        for x in range(picture.width):
            for y in range(picture.height):
                picture.putpixel((x, y), (noise.randrange(256), noise.randrange(256), 0, 255))
    return picture


def _file(pictures):
    """An SHPM file of 4-bit shapes, one a picture."""
    names = tuple(pictures)
    data = synthetic.shpm_file(*(synthetic.four_bit_shape(*SIZES[n]) for n in names), names=names)
    parsed = shpm.parse(data)
    for shape, name in zip(parsed.shapes, names, strict=True):
        shpm.encode_shape(shape, pictures[name])
    return shpm.build(parsed)


def _donor(fabric):
    return _file(
        {
            "jers": _picture("jers", fabric, art=(20, 28, 44, 34)),
            "hat ": _picture("hat ", RED[:3] + (255,), art=(44, 12, 52, 20)),
            "lega": _picture("lega", fabric, art=(30, 0, 32, 128)),
        }
    )


def _target(seed=None):
    return _file({n: _picture(n, (40, 60, 200, 255), seed=seed) for n in ("lega", "hat ", "jers")})


def _decoded(data):
    return {uniforms._key(s.name): shpm.decode_shape(s)[0] for s in shpm.parse(data).shapes}


def _pixels(picture):
    raw = picture.convert("RGBA").tobytes()
    return [tuple(raw[i : i + 4]) for i in range(0, len(raw), 4)]


def _reds(picture):
    return [p for p in _pixels(picture) if p[0] > 150 and p[1] < 80]


def test_the_club_wears_the_donor_in_its_colour_without_the_donors_wordmark():
    out = uniforms.uniform(_donor(WHITE), _target(), TIGERS, 16)
    assert [uniforms._key(s.name) for s in shpm.parse(out).shapes] == ["lega", "hat", "jers"]
    shapes = _decoded(out)
    assert not any(_reds(p) for p in shapes.values())
    stripe = shapes["lega"].getpixel((30, 60))
    assert stripe[1] > stripe[0] and stripe[1] > stripe[2]
    letters = _pixels(shapes["jers"].crop(uniforms.NICKNAME["jers"]))
    assert any(p[1] > p[0] + 40 and p[1] > p[2] for p in letters)


def test_the_donors_wordmark_is_painted_out_not_recoloured():
    from PIL import Image

    jers = _picture("jers", WHITE)
    x0, y0, x1, y1 = uniforms.ERASE["jers"][0]
    for x in range(x0 + 2, x1 - 2, 6):  # letters: bars two pixels wide
        for y in range(y0 + 3, y1 - 3):
            jers.putpixel((x, y), RED)
            jers.putpixel((x + 1, y), RED)
    picture = uniforms.dress("jers", jers, uniforms.Club(GREEN, "I"))
    # The first bar, far left of the "I" drawn in the middle, is fabric again.
    assert min(picture.getpixel((x0 + 2, (y0 + y1) // 2))[:3]) > 180
    assert isinstance(picture, Image.Image)


def test_the_folds_of_white_fabric_carry_on_under_the_painted_out_wordmark():
    jers = _picture("jers", WHITE)
    x0, y0, x1, y1 = uniforms.ERASE["jers"][0]
    for y in range(64):
        if y % 4 < 2:  # folds: a darker grey every other pair of rows
            for x in range(64):
                jers.putpixel((x, y), (150, 150, 152, 255))
    for x in range(x0 + 2, x1 - 2, 6):
        for y in range(y0 + 3, y1 - 3):
            jers.putpixel((x, y), RED)
            jers.putpixel((x + 1, y), RED)
    picture = uniforms.dress("jers", jers, uniforms.Club(GREEN, "I"))
    fold, plain = picture.getpixel((14, 28)), picture.getpixel((14, 30))
    assert fold[0] < 170 and plain[0] > 215


def test_the_cap_carries_the_clubs_initial_in_white_on_its_colour():
    shapes = _decoded(uniforms.uniform(_donor(WHITE), _target(), TIGERS, 16))
    fabric = shapes["hat"].getpixel((5, 5))
    assert fabric[1] > fabric[0] and fabric[1] > fabric[2]
    initial = _pixels(shapes["hat"].crop(uniforms.INITIAL["hat"][0]))
    assert any(min(p[:3]) > 200 for p in initial)


@pytest.mark.parametrize(
    ("name", "lines"),
    [
        ("GIANTS", ["GIANTS"]),
        ("RUBBERDUCKS", ["RUBBERDUCKS"]),
        ("MUD HENS", ["MUD HENS"]),
        ("DIABLOS ROJOS", ["DIABLOS", "ROJOS"]),
        ("SPACE COWBOYS", ["SPACE", "COWBOYS"]),
        ("SUGAR LAND SKEETERS", ["SUGAR LAND", "SKEETERS"]),
    ],
)
def test_a_long_name_of_several_words_takes_two_even_lines(name, lines):
    assert uniforms._lines(name) == lines


def test_letters_too_close_to_the_fabric_turn_black_on_light_and_white_on_dark():
    from PIL import Image

    for fabric, ink in (
        (WHITE, lambda p: max(p[:3]) < 60),
        ((20, 30, 120, 255), lambda p: min(p[:3]) > 200),
    ):
        picture = Image.new("RGBA", (64, 64), fabric)
        uniforms._lettering(picture, (8, 24, 56, 38), "H", fabric[:3])
        assert any(ink(p) for p in _pixels(picture))


def test_fewer_colours_on_request():
    shapes = _decoded(uniforms.uniform(_donor(WHITE), _target(), TIGERS, 8))
    assert all(len(p.getcolors()) <= 8 for p in shapes.values())


def test_a_font_takes_the_clubs_colour_and_keeps_its_white():
    font = synthetic.shpm_file(synthetic.four_bit_shape(), names=("zig0",))
    (palette,) = [
        b for b in shpm.parse(uniforms.font(font, GREEN)).shapes[0].blocks if b[0] == 0x3B
    ]
    entries = [bytes(palette[16 + 4 * i : 20 + 4 * i]) for i in range(3)]
    assert entries[0] == bytes([10, 20, 30, 255])  # too dark to have a colour
    assert entries[1][1] > entries[1][0]  # (200, 100, 50) was orange, now green
    assert entries[2] == bytes(4)


def _pictures(letters_by_file):
    """A `UBERBIG.BIG` whose `uniforms.big` holds 8-bit 121x128 pictures."""
    from PIL import Image

    from retro_roster_patcher.games.mvp_psp import logos

    files = []
    for name, letters in letters_by_file.items():
        shapes = [synthetic.eight_bit_shape(121, 128) for _ in letters]
        parsed = shpm.parse(synthetic.shpm_file(*shapes, names=tuple(letters)))
        for shape in parsed.shapes:
            road = name == "000.msh" and uniforms._key(shape.name).endswith("b")
            picture = Image.new("RGBA", (121, 128), GREY if road else WHITE)
            if name == "000.msh":
                for x in range(4, 80, 6):  # the donor's wordmark, bars of red
                    for y in range(52, 76):
                        picture.putpixel((x, y), RED)
                        picture.putpixel((x + 1, y), RED)
            shpm.encode_shape(shape, picture)
        files.append((name, shpm.build(parsed)))
    inner = logos.build(files)
    return bigf_build(
        [BigfEntry("awards.big", 0, 0), BigfEntry("uniforms.big", 0, 0)],
        {
            "awards.big": b"x" * 40,
            "uniforms.big": inner,
        },
    )


def test_team_select_pictures_are_the_donors_in_the_clubs_colour_in_place():
    from retro_roster_patcher.games.mvp_psp import logos

    archive = _pictures({"000.msh": ["000a", "000b"], "003.msh": ["003a", "003b", "003g"]})
    offset, data = uniforms.pictures(archive, {4: TIGERS})
    entry = next(e for e in bigf_parse(archive) if e.name == "uniforms.big")
    assert (offset, len(data)) == (entry.offset, entry.size)
    files = dict(logos.parse(data))
    drawn = [shpm.decode_shape(s)[0] for s in shpm.parse(files["003.msh"]).shapes]
    assert len(drawn) == 3 and not any(_reds(p) for p in drawn)
    assert drawn[0].getpixel((110, 10))[0] > 200 > drawn[1].getpixel((110, 10))[0]
    # The first bar of the donor's wordmark, left of the nickname, is fabric again.
    assert min(drawn[0].getpixel((4, 64))[:3]) > 120
    assert any(p[1] > p[0] + 40 for p in _pixels(drawn[0].crop(uniforms.PICTURE_NICKNAME)))
    assert (
        files["000.msh"]
        == dict(logos.parse(archive[entry.offset : entry.offset + entry.size]))["000.msh"]
    )


def test_an_archive_without_the_uniform_pictures_is_left_alone():
    archive = bigf_build([BigfEntry("awards.big", 0, 0)], {"awards.big": b"x" * 40})
    assert uniforms.pictures(archive, {4: TIGERS}) is None


MEMBERS = {
    "u000a.msh": _donor(WHITE),
    "u000b.msh": _donor(GREY),
    "u003a.msh": _target(seed=1),
    "u003b.msh": _target(seed=2),
    "u003g.msh": _target(),
    "f003a.msh": synthetic.shpm_file(synthetic.four_bit_shape(), names=("zig0",)),
    "u004a.msh": _target(seed=3),
}


def _disc(members):
    packed = {n: refpack_compress(d) for n, d in members.items()}
    archive = bigf_build([BigfEntry(n, 0, 0) for n in packed], packed)
    sectors = -(-len(archive) // iso.SECTOR_SIZE)
    data = iso.dir_record(b"MODELS.BIG", 24, len(archive), is_dir=False)
    folders = {
        20: iso.directory_extent(20, 20, [iso.dir_record(b"PSP_GAME", 21, 2048, is_dir=True)]),
        21: iso.directory_extent(21, 20, [iso.dir_record(b"USRDIR", 22, 2048, is_dir=True)]),
        22: iso.directory_extent(22, 21, [iso.dir_record(b"DATA", 23, 2048, is_dir=True)]),
        23: iso.directory_extent(23, 22, [data]),
    }
    total = 24 + sectors
    image = bytearray(iso.build_image({16: iso.pvd(total, 20, 2048), **folders}, total))
    image[24 * iso.SECTOR_SIZE : 24 * iso.SECTOR_SIZE + len(archive)] = archive
    return image


def _member(image, name):
    archive = bytes(image[24 * iso.SECTOR_SIZE :])
    entry = next(e for e in bigf_parse(archive) if e.name == name)
    return refpack_decompress(archive[entry.offset : entry.offset + entry.size])


def test_every_uniform_of_the_slot_is_dressed_in_place_road_from_road():
    image = _disc(MEMBERS)
    said = []
    writes = uniforms.edits(io.BytesIO(bytes(image)), {4: TIGERS}, said.append)
    for offset, data in writes:
        image[offset : offset + len(data)] = data
    assert iso9660.read_root(io.BytesIO(bytes(image))) is not None
    home, road = _decoded(_member(image, "u003a.msh")), _decoded(_member(image, "u003b.msh"))
    assert home["jers"].getpixel((2, 60))[0] > 200 > road["jers"].getpixel((2, 60))[0]
    assert not _reds(home["jers"]) and not _reds(road["jers"])
    font = shpm.parse(_member(image, "f003a.msh")).shapes[0].blocks[1]
    assert font[16 + 4 : 16 + 8] != bytes([200, 100, 50, 255])
    assert _member(image, "u004a.msh") == MEMBERS["u004a.msh"]
    assert said[0] == "Uniforms drawn: 1 of 1 clubs"


def test_a_uniform_that_fits_in_no_colours_is_left_alone_and_named():
    image = _disc(MEMBERS)
    said = []
    writes = uniforms.edits(io.BytesIO(bytes(image)), {4: TIGERS}, said.append)
    for offset, data in writes:
        image[offset : offset + len(data)] = data
    assert _member(image, "u003g.msh") == MEMBERS["u003g.msh"]
    assert said[1] == "Uniforms left as the slot's, not fitting: TIGERS (1 of 3)"
