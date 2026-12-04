"""Each club's logo: the eight sprite objects of its spinning coin.

The cartridge keeps, per slot, a table entry at `TEAMS_AT` (a long pointer
to a block of eight long pointers) and eight `sprites` records: the logo seen
head on, turning away over three frames, edge on, and turning back over
three. The VS pick cube, the VS screen and team select all spin through them.
They are drawn with one of seven fixed 16-colour palettes (`PALETTES_AT`)
the game assigns by code, so the redraw gives all seven the same colours in
8-15, from one quantisation of every picture given; colours 1-7 stay the
cartridge's greys, which the cube's icons share. The eighth palette of the
set (0x1990, a yellow ramp) is the menus' text and stays. Slots 30 and 31
are the expansion clubs a code on the VS screen switches to.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import TYPE_CHECKING

from ...formats import snes
from ..iss_snes.screens import to_bgr555, to_rgb
from . import sprites

if TYPE_CHECKING:
    from PIL import Image

TEAMS_AT = 0x7C0
TEAMS = 32
FRAMES = 8
PALETTES_AT = 0x18B0
PALETTES = 7
#: The width of each frame as a share of the head-on one; the edge-on frame
#: is a bar `EDGE` pixels wide.
SQUEEZE = tuple(abs(math.cos(k * math.pi / 8)) for k in range(FRAMES))
EDGE = 4
#: Where each kind of art starts in the second 4 MiB; a re-patch lands on the
#: same bytes.
FREE_PLAN = {"logos": 0x400000, "wordmarks": 0x4C0000, "screens": 0x500000}
#: The grey the edge-on frame's bar is drawn in (palette colour 2).
EDGE_COLOUR = 2

__all__ = ["render_logo", "palette", "write_logos", "to_rgb"]


def _long(rom: bytes | bytearray, at: int) -> int:
    """File offset of the long pointer at `at`: bank $C0+ is the first 4 MiB,
    $40-$7D the second."""
    address = rom[at] | rom[at + 1] << 8 | rom[at + 2] << 16
    return address - 0xC00000 if address >= 0xC00000 else address


def block(rom: bytes | bytearray, team: int) -> int:
    """File offset of `team`'s block of eight frame pointers."""
    return _long(rom, TEAMS_AT + team * 4)


def record_at(rom: bytes | bytearray, team: int, frame: int) -> int:
    return _long(rom, block(rom, team) + frame * 3)


def palette(rom: bytes | bytearray, k: int) -> list[int]:
    """Logo palette `k` (0-7), 16 BGR555 words."""
    at = PALETTES_AT + k * 32
    return [rom[at + 2 * i] | rom[at + 2 * i + 1] << 8 for i in range(16)]


def render_logo(rom: bytes | bytearray, team: int, frame: int = 0) -> Image.Image:
    """Frame `frame` of `team`'s coin in palette 0, transparent around it."""
    return sprites.render(sprites.parse(rom, record_at(rom, team, frame)), palette(rom, 0))


def _fit(picture: Image.Image) -> Image.Image:
    """`picture` cropped to its opaque pixels and fitted, centred, on the canvas."""
    from PIL import Image

    source = picture.convert("RGBA")
    box = source.getchannel("A").getbbox()
    if box is not None:
        source = source.crop(box)
    width, height = sprites.COIN.canvas
    scale = min((width - 2) / max(source.width, 1), (height - 2) / max(source.height, 1))
    inner = source.resize(
        (max(1, round(source.width * scale)), max(1, round(source.height * scale))),
        Image.Resampling.LANCZOS,
    )

    out = Image.new("RGBA", sprites.COIN.canvas)
    out.alpha_composite(inner, ((width - inner.width) // 2, (height - inner.height) // 2))
    return out


def _shared_palette(pictures: list[Image.Image], greys: list[int]) -> list[int]:
    """`greys` (palette 0's colours 0-7), then eight colours over every
    picture's opaque pixels."""
    from PIL import Image

    pixels = []
    for picture in pictures:
        data = picture.tobytes()
        pixels += [data[i : i + 3] for i in range(0, len(data), 4) if data[i + 3] >= 128]
    if not pixels:
        return list(greys) + [greys[-1]] * 8

    strip = Image.frombytes("RGB", (len(pixels), 1), b"".join(pixels))
    quantised = strip.quantize(8, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    flat = (quantised.getpalette() or [])[: 3 * 8]
    colours = sorted({to_bgr555(tuple(flat[i : i + 3])) for i in range(0, len(flat), 3)})
    colours += [colours[-1]] * (8 - len(colours))
    return list(greys) + colours


def _indexed(picture: Image.Image, words: list[int]) -> Image.Image:
    """`picture` in the 15 drawable colours of `words`, index 0 where clear."""
    from PIL import Image

    lookup = Image.new("P", (1, 1))
    flat = [c for word in words[1:] for c in to_rgb(word)]
    lookup.putpalette(flat + flat[:3] * (256 - 15))
    quantised = picture.convert("RGB").quantize(palette=lookup, dither=Image.Dither.NONE)
    alpha = picture.getchannel("A").tobytes()
    values = quantised.tobytes()

    return Image.frombytes(
        "P",
        picture.size,
        bytes(v + 1 if a >= 128 else 0 for v, a in zip(values, alpha, strict=True)),
    )


def _frames(picture: Image.Image, edge: tuple[int, int, int]) -> list[Image.Image]:
    """The eight coin frames of a fitted picture: squeezed sideways, edge on
    in the middle."""
    from PIL import Image

    width, height = picture.size
    frames = []
    for k, squeeze in enumerate(SQUEEZE):
        frame = Image.new("RGBA", picture.size)
        if k == FRAMES // 2:
            box = picture.getchannel("A").getbbox() or (0, 0, width, height)
            bar = Image.new("RGBA", (EDGE, box[3] - box[1]), (*edge, 255))
            frame.alpha_composite(bar, ((width - EDGE) // 2, box[1]))
        else:
            inner = picture.resize((max(1, round(width * squeeze)), height), Image.Resampling.BOX)
            frame.alpha_composite(inner, ((width - inner.width) // 2, 0))
        frames.append(frame)
    return frames


def _origin(rom: bytes | bytearray, team: int, frame: int) -> tuple[int, int]:
    """The canvas' top-left so it is centred where the cartridge's frame was."""
    left, top, right, bottom = sprites.parse(rom, record_at(rom, team, frame)).box()
    x = max(0, min(255 - sprites.COIN.canvas[0], (left + right) // 2 - sprites.COIN.canvas[0] // 2))
    y = max(0, min(255 - sprites.COIN.canvas[1], (top + bottom) // 2 - sprites.COIN.canvas[1] // 2))
    return (x, y)


def write_logos(rom: bytearray, pictures: Mapping[int, Image.Image]) -> int:
    """Every slot's eight frames redrawn into the second 4 MiB and its block
    pointed there: from its picture, or from its cartridge art in the new
    colours. Returns the file offset after the last record."""
    free = snes.exhirom_free(len(rom))
    if not free:
        raise ValueError("write_logos needs an 8 MiB ExHiROM image")
    fitted = {team: _fit(picture) for team, picture in pictures.items() if team < TEAMS}
    words = _shared_palette(list(fitted.values()), palette(rom, 0)[:8])
    edge = to_rgb(words[EDGE_COLOUR])
    frames = {}
    for team in range(TEAMS):
        if team in fitted:
            frames[team] = _frames(fitted[team], edge)
        else:
            frames[team] = [_centred(render_logo(rom, team, k)) for k in range(FRAMES)]
    ranges = iter(r for r in free if r[1] > FREE_PLAN["logos"])
    start, end = next(ranges)
    at = max(start, FREE_PLAN["logos"])
    for team in range(TEAMS):
        origins = [_origin(rom, team, k) for k in range(FRAMES)]
        for k in range(FRAMES):
            record = sprites.build(_indexed(frames[team][k], words), origins[k])
            if at + len(record) > end:
                start, end = next(ranges)
                at = start
            rom[at : at + len(record)] = record
            pointer = 0x400000 + (at - 0x400000)
            where = block(rom, team) + k * 3
            rom[where : where + 3] = pointer.to_bytes(3, "little")
            at += len(record)
    for k in range(PALETTES):
        where = PALETTES_AT + k * 32 + 16
        rom[where : where + 16] = b"".join(w.to_bytes(2, "little") for w in words[8:])
    return at


def _centred(image: Image.Image) -> Image.Image:
    from PIL import Image

    out = Image.new("RGBA", sprites.COIN.canvas)
    out.alpha_composite(
        image,
        ((sprites.COIN.canvas[0] - image.width) // 2, (sprites.COIN.canvas[1] - image.height) // 2),
    )
    return out
