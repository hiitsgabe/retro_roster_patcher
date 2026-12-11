"""Uniforms: what the players wear, in `DATA/MODELS.BIG`.

The archive (BIGF) holds per team art id and uniform letter (`a` home, `b`
road, then alternates and throwbacks) `u{art - 1:03d}{letter}.msh`, the
clothes: 25 4-bit SHPM shapes with the same names and sizes in every uniform
(`jers` the shirt's front, `merf` the jacket's, `hat `, `hlm1` and `hhlm` the
cap and helmets, `llod` all of it from afar), and `f{art - 1:03d}{letter}.msh`,
the font its names and numbers are drawn in. Team select shows each uniform's
picture (121x128, 8-bit), the shape `{art - 1:03d}{letter}` of the file
`{art - 1:03d}.msh` in `FRONTEND/UBERBIG.BIG`'s `uniforms.big` (a `C0 FB`
archive, `logos`).

A club from another league wears the Angels' uniforms (one colour and white)
in its colour: the road one for `b`, the home one for every other letter its
slot has, with the Angels' wordmark and halo painted out, its nickname across
the chest and its initial on the cap and helmets, and its slot's font in its
colour, and its pictures are the Angels' the same way. Each file is written
where the old one sits, in fewer colours when it does not fit; one that fits in
none is left alone.
"""

from __future__ import annotations

import colorsys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, BinaryIO

from ...formats import iso9660, shpm
from ...formats.ea_tdb import EaTdbError, bigf_parse, refpack_compress, refpack_decompress
from ..nhl05_ps2.jerseys import erase, recolour
from . import logos

if TYPE_CHECKING:
    from PIL import Image

PATH = ("PSP_GAME", "USRDIR", "DATA", "MODELS.BIG")
PICTURES = ("PSP_GAME", "USRDIR", "DATA", "FRONTEND", "UBERBIG.BIG")
MEMBER = "uniforms.big"
#: The Angels' art id, and their red's hue (0-1) and mean lightness (`V`).
DONOR = 1
DONOR_HUE, DONOR_LIGHTNESS = 0.0, 120
Box = tuple[int, int, int, int]
#: The donor's art painted out, by shape: the wordmark (and the small one
#: from afar) and the halo on the cap and helmets.
ERASE: Mapping[str, tuple[Box, ...]] = {
    "jers": ((8, 23, 57, 40),),
    "merf": ((14, 18, 54, 29),),
    "llod": ((4, 11, 29, 19), (54, 6, 63, 14)),
    "hat": ((41, 10, 56, 24),),
    "hlm1": ((11, 5, 21, 15),),
    "hhlm": ((12, 7, 24, 28), (42, 35, 52, 40), (41, 44, 53, 56)),
}
NICKNAME: Mapping[str, Box] = {
    "jers": (8, 24, 56, 38),
    "merf": (14, 18, 54, 29),
    "llod": (4, 12, 29, 18),
}
INITIAL: Mapping[str, tuple[Box, ...]] = {
    "hat": ((42, 10, 55, 23),),
    "hlm1": ((12, 5, 20, 14),),
    "hhlm": ((13, 10, 23, 25), (42, 44, 52, 55)),
}
#: The wordmark on the donor's team-select pictures, and where the nickname goes.
PICTURE_ERASE: tuple[Box, ...] = ((0, 48, 86, 80),)
PICTURE_NICKNAME: Box = (2, 52, 84, 78)
REACH = 3
COLOUR_STEPS = (16, 12, 8)
#: Letters are in the club's colour when it is this far (RGB distance) from
#: the fabric, else white on dark fabric and black on light.
CONTRAST = 100
#: Fabric this little saturated (0-255) is white or grey, and the donor's art
#: on it is whatever has a colour.
GREY = 51
#: A nickname longer than this, of several words, takes two lines.
ONE_LINE = 9


@dataclass(frozen=True)
class Club:
    colour: tuple[int, int, int]
    nickname: str


def _key(name: bytes) -> str:
    return name.decode("ascii", "replace").strip(" \0")


def _luma(colour: tuple[int, int, int]) -> float:
    r, g, b = colour
    return 0.299 * r + 0.587 * g + 0.114 * b


def _distance(a: tuple[int, ...], b: tuple[int, ...]) -> float:
    return float(sum((x - y) ** 2 for x, y in zip(a, b, strict=False)) ** 0.5)


def _lines(text: str) -> list[str]:
    """One line, or two for a long name of several words, split where they
    come out most even."""
    words = text.split()
    if len(text) <= ONE_LINE or len(words) < 2:
        return [text]
    cut = min(
        range(1, len(words)),
        key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))),
    )
    return [" ".join(words[:cut]), " ".join(words[cut:])]


def _dark(colour: tuple[int, int, int]) -> tuple[int, int, int]:
    r, g, b = colour
    return r * 2 // 5, g * 2 // 5, b * 2 // 5


def _lettering(picture: Image.Image, box: Box, text: str, colour: tuple[int, int, int]) -> None:
    """`text` across `box`, shrunk to fit and outlined, in `colour` where it
    stands out from the fabric."""
    from PIL import Image, ImageDraw, ImageFont, ImageStat

    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    median = ImageStat.Stat(picture.crop(box).convert("RGB")).median
    fabric = (int(median[0]), int(median[1]), int(median[2]))
    fill = colour
    if _distance(colour, fabric) < CONTRAST:
        fill = (255, 255, 255) if _luma(fabric) < 128 else (0, 0, 0)
    scale = 8
    face = ImageFont.load_default(size=h * scale)
    rendered = []
    for line in _lines(text):
        left, top, right, bottom = face.getbbox(line, stroke_width=scale)
        one = Image.new("RGBA", (int(right - left), int(bottom - top)), (0, 0, 0, 0))
        ImageDraw.Draw(one).text(
            (-left, -top),
            line,
            font=face,
            fill=fill + (255,),
            stroke_width=scale,
            stroke_fill=_dark(colour) + (255,),
        )
        rendered.append(one.crop(one.getbbox() or (0, 0, 1, 1)))
    gap = 2 * scale
    big = Image.new(
        "RGBA",
        (
            max(r.width for r in rendered),
            sum(r.height for r in rendered) + gap * (len(rendered) - 1),
        ),
        (0, 0, 0, 0),
    )
    at = 0
    for one in rendered:
        big.alpha_composite(one, ((big.width - one.width) // 2, at))
        at += one.height + gap
    fit = min(w / big.width, h / big.height)
    art = big.resize(
        (max(1, round(big.width * fit)), max(1, round(big.height * fit))), Image.Resampling.LANCZOS
    )
    art.putalpha(art.getchannel("A").point(lambda a: 255 if a >= 112 else 0))
    picture.alpha_composite(art, (x0 + (w - art.width) // 2, y0 + (h - art.height) // 2))


def _inpaint(picture: Image.Image, box: Box, reach: int) -> Image.Image:
    """`picture` with whatever has a colour in `box` (art on white or grey
    fabric) filled from the fabric around it, so its folds carry on."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

    rgba = picture.convert("RGBA")
    region = Image.new("L", rgba.size, 0)
    ImageDraw.Draw(region).rectangle((box[0], box[1], box[2] - 1, box[3] - 1), fill=255)
    saturation = rgba.convert("RGB").convert("HSV").getchannel("S")
    art = ImageChops.multiply(saturation.point(lambda v: 255 if v > GREY else 0), region)
    art = art.filter(ImageFilter.MaxFilter(3))
    plain = ImageChops.subtract(region, art)
    median = ImageStat.Stat(rgba.convert("RGB"), plain).median
    source = rgba.copy()
    source.putalpha(ImageChops.invert(art))
    fill = source.convert("RGBa").filter(ImageFilter.GaussianBlur(reach)).convert("RGBA")
    fill.putalpha(fill.getchannel("A").point(lambda a: min(255, a * 8)))
    out = Image.new("RGBA", rgba.size, (int(median[0]), int(median[1]), int(median[2]), 255))
    out.alpha_composite(fill)
    rgba.paste(out, (0, 0), art)
    return rgba


def _erased(picture: Image.Image, boxes: tuple[Box, ...], reach: int) -> Image.Image:
    """`picture` with the donor's art in `boxes` painted out: on white or grey
    fabric what has a colour, on coloured fabric what stands out from it."""
    from PIL import ImageStat

    for a, b, c, d in boxes:
        hsv = picture.crop((a, b, c, d)).convert("RGB").convert("HSV")
        if ImageStat.Stat(hsv.getchannel("S")).median[0] <= GREY:
            picture = _inpaint(picture, (a, b, c, d), reach)
        else:
            picture = erase(picture, (((a, b), (c, b), (c, d), (a, d)),), reach)
    return picture


def dress(name: str, picture: Image.Image, club: Club) -> Image.Image:
    """One of the donor's shapes, `name`, as the club wears it."""
    picture = _erased(picture, ERASE.get(name, ()), REACH)
    picture = recolour(picture, DONOR_HUE, club.colour, DONOR_LIGHTNESS)
    if name in NICKNAME:
        _lettering(picture, NICKNAME[name], club.nickname, club.colour)
    for box in INITIAL.get(name, ()):
        _lettering(picture, box, club.nickname[:1], club.colour)
    return picture


def picture(donor: Image.Image, club: Club) -> Image.Image:
    """One of the donor's team-select pictures as the club's."""
    out = recolour(
        _erased(donor, PICTURE_ERASE, 2 * REACH), DONOR_HUE, club.colour, DONOR_LIGHTNESS
    )
    _lettering(out, PICTURE_NICKNAME, club.nickname, club.colour)
    return out


def pictures(archive: bytes, clubs: Mapping[int, Club]) -> tuple[int, bytes] | None:
    """(offset, bytes) of `archive`'s (`UBERBIG.BIG`) `uniforms.big` with each
    club's pictures drawn, the same length; None when it is not there."""
    try:
        entry = next((e for e in bigf_parse(archive) if e.name == MEMBER), None)
    except EaTdbError:
        return None
    if entry is None:
        return None
    files = logos.parse(archive[entry.offset : entry.offset + entry.size])
    by_name = dict(files)
    if f"{DONOR - 1:03d}.msh" not in by_name:
        return None
    donor = {
        _key(s.name)[-1:]: shpm.decode_shape(s)[0]
        for s in shpm.parse(by_name[f"{DONOR - 1:03d}.msh"]).shapes
    }
    drawn = {}
    for art, club in clubs.items():
        name = f"{art - 1:03d}.msh"
        if name not in by_name:
            continue
        parsed = shpm.parse(by_name[name])
        for shape in parsed.shapes:
            source = donor.get("b" if _key(shape.name)[-1:] == "b" else "a")
            if source is None:
                continue
            new = picture(source, club)
            size = shpm.decode_shape(shape)[0].size
            shpm.encode_shape(shape, new if new.size == size else new.resize(size))
        drawn[name] = shpm.build(parsed)
    rebuilt = logos.build([(n, drawn.get(n, d)) for n, d in files])
    if len(rebuilt) > entry.size:
        return None
    return entry.offset, rebuilt.ljust(entry.size, b"\0")


def uniform(donor: bytes, target: bytes, club: Club, colours: int) -> bytes:
    """`target` (an SHPM uniform) with each shape the donor's of its name, as
    the club wears it, in at most `colours` colours."""
    from PIL import Image

    drawn = {_key(s.name): s for s in shpm.parse(donor).shapes}
    out = shpm.parse(target)
    for shape in out.shapes:
        source = drawn[_key(shape.name)]
        picture = dress(_key(shape.name), shpm.decode_shape(source)[0], club)
        picture = picture.quantize(colours, method=Image.Quantize.FASTOCTREE).convert("RGBA")
        shape.blocks = [bytearray(b) for b in source.blocks]
        shpm.encode_shape(shape, picture)
    return shpm.build(out)


def _tint(entry: bytes, colour: tuple[int, int, int]) -> bytes:
    """A palette entry in `colour` when it has a colour of its own, keeping its
    lightness against the colour's; white, grey and black stay."""
    r, g, b, a = entry
    _, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    if s < 0.25 or v < 0.12:
        return entry
    shift = round((v * 255 - DONOR_LIGHTNESS) * 0.6)
    return bytes(min(255, max(0, c + shift)) for c in colour) + bytes([a])


def font(target: bytes, colour: tuple[int, int, int]) -> bytes:
    """`target` (an SHPM font) with every palette in `colour`."""
    out = shpm.parse(target)
    for shape in out.shapes:
        for block in shape.blocks[1:]:
            if block[0] == shpm.PAL32:
                for at in range(16, len(block) - 3, 4):
                    block[at : at + 4] = _tint(bytes(block[at : at + 4]), colour)
    return shpm.build(out)


def _archive(f: BinaryIO, path: tuple[str, ...]) -> tuple[int, bytes] | None:
    root = iso9660.read_root(f)
    folder = iso9660.walk(f, root, path[:-1]) if root else None
    entry = iso9660.find_entry(f, folder, path[-1]) if folder else None
    if entry is None:
        return None
    offset = entry.extent.lba * iso9660.SECTOR_SIZE
    f.seek(offset)
    return offset, f.read(entry.extent.size)


def edits(
    f: BinaryIO, clubs: Mapping[int, Club], status: Callable[[str], None]
) -> list[tuple[int, bytes]]:
    """(disc offset, bytes) writes dressing each `{team_artid: club}`: its
    uniforms and their team-select pictures."""
    if not clubs:
        return []
    out = _models(f, clubs, status)
    found = _archive(f, PICTURES)
    drawn = pictures(found[1], clubs) if found else None
    if found and drawn:
        out.append((found[0] + drawn[0], drawn[1]))
    return out


def _models(
    f: BinaryIO, clubs: Mapping[int, Club], status: Callable[[str], None]
) -> list[tuple[int, bytes]]:
    found = _archive(f, PATH)
    if found is None:
        return []
    offset, archive = found
    try:
        entries = {e.name: e for e in bigf_parse(archive)}
    except EaTdbError:
        return []

    def read(name: str) -> bytes:
        entry = entries[name]
        return refpack_decompress(archive[entry.offset : entry.offset + entry.size])

    out: list[tuple[int, bytes]] = []
    dressed, skipped = 0, []
    for art, club in clubs.items():
        letters = sorted(n[4] for n in entries if n.startswith(f"u{art - 1:03d}") and len(n) == 9)
        if not letters:
            continue
        packed: dict[tuple[str, int, tuple[bytes, ...]], bytes] = {}
        missed = 0
        for letter in letters:
            name, look = f"u{art - 1:03d}{letter}.msh", "b" if letter == "b" else "a"
            room, target = entries[name].size, read(name)
            order = tuple(s.name for s in shpm.parse(target).shapes)
            new = None
            for colours in COLOUR_STEPS:
                key = (look, colours, order)
                if key not in packed:
                    data = uniform(read(f"u{DONOR - 1:03d}{look}.msh"), target, club, colours)
                    packed[key] = refpack_compress(data, room=room)
                if len(packed[key]) <= room:
                    new = packed[key]
                    break
            if new is None:
                missed += 1
                continue
            out.append((offset + entries[name].offset, new.ljust(room, b"\0")))
            letters_font = f"f{art - 1:03d}{letter}.msh"
            if letters_font in entries:
                tinted = refpack_compress(font(read(letters_font), club.colour), tight=True)
                if len(tinted) <= entries[letters_font].size:
                    out.append(
                        (
                            offset + entries[letters_font].offset,
                            tinted.ljust(entries[letters_font].size, b"\0"),
                        )
                    )
        dressed += missed < len(letters)
        if missed:
            skipped.append(f"{club.nickname} ({missed} of {len(letters)})")
    status(f"Uniforms drawn: {dressed} of {len(clubs)} clubs")
    if skipped:
        status(f"Uniforms left as the slot's, not fitting: {', '.join(skipped)}")
    return out
