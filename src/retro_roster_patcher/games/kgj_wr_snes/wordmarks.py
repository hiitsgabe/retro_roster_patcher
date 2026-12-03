"""City over nickname on the VS screen: one sprite object per club.

The cartridge keeps a table of 34 long pointers at `TABLE_AT`, one record
per slot (city in 8x8 parts over the nickname in 16x16 ones), and 29
wordmark palettes at `PALETTES_AT` the game hands out by code. The redraw
writes every palette the same, white at index 15, and renders both lines in
Pillow's default face so any palette the game picks reads the same.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from ...formats import snes
from . import sprites
from .logos import FREE_PLAN, _long
from .models import WRTeamRecord

if TYPE_CHECKING:
    from PIL import Image

TABLE_AT = 0x47E51
TEAMS = 34
PALETTES_AT = 0x2520C
PALETTES = 29
WHITE = 0x7FFF
#: Transparent, a ramp up to white: the text uses the last entry.
PALETTE = (0,) + tuple(0x0421 * k for k in range(1, 15)) + (WHITE,)
CITY_HEIGHT = 8
NICKNAME_HEIGHT = 16

__all__ = ["render", "render_wordmark", "write_wordmarks", "palette", "record_at"]


def record_at(rom: bytes | bytearray, team: int) -> int:
    return _long(rom, TABLE_AT + team * 3)


def palette(rom: bytes | bytearray, k: int) -> list[int]:
    at = PALETTES_AT + k * 32
    return [rom[at + 2 * i] | rom[at + 2 * i + 1] << 8 for i in range(16)]


def _line(text: str, height: int, width: int) -> Image.Image:
    """`text` in white on a transparent strip `width` x `height`, shrunk to fit."""
    from PIL import Image, ImageDraw, ImageFont

    scale = 4
    face = ImageFont.load_default(size=height * scale)
    left, top, right, bottom = face.getbbox(text)
    big = Image.new("L", (max(1, int(right - left)), max(1, int(bottom - top))))
    ImageDraw.Draw(big).text((-left, -top), text, fill=255, font=face)
    box = big.getbbox() or (0, 0, 1, 1)
    big = big.crop(box)
    fit = min(width / big.width, height / big.height)
    mask = big.resize(
        (max(1, round(big.width * fit)), max(1, round(big.height * fit))),
        Image.Resampling.LANCZOS,
    ).point(lambda v: 255 if v >= 96 else 0)
    out = Image.new("RGBA", (width, height))
    white = Image.new("RGBA", mask.size, (255, 255, 255, 255))
    out.paste(white, ((width - mask.width) // 2, (height - mask.height) // 2), mask)
    return out


def render(city: str, nickname: str) -> Image.Image:
    """The city over the nickname, white on transparent, on the wordmark canvas."""
    from PIL import Image

    width, _ = sprites.WORDMARK.canvas
    out = Image.new("RGBA", sprites.WORDMARK.canvas)
    out.alpha_composite(_line(city.upper(), CITY_HEIGHT, width), (0, 0))
    out.alpha_composite(_line(nickname.upper(), NICKNAME_HEIGHT, width), (0, CITY_HEIGHT))
    return out


def render_wordmark(rom: bytes | bytearray, team: int) -> Image.Image:
    """`team`'s wordmark as the VS screen draws it, in palette 0."""
    return sprites.render(sprites.parse(rom, record_at(rom, team)), palette(rom, 0))


def _indexed(picture: Image.Image) -> Image.Image:
    from PIL import Image

    alpha = picture.getchannel("A").tobytes()
    return Image.frombytes("P", picture.size, bytes(15 if a >= 128 else 0 for a in alpha))


def _origin(rom: bytes | bytearray, team: int) -> tuple[int, int]:
    left, top, right, bottom = sprites.parse(rom, record_at(rom, team)).box()
    width, height = sprites.WORDMARK.canvas
    x = max(0, min(255 - width, (left + right) // 2 - width // 2))
    y = max(0, min(255 - height, (top + bottom) // 2 - height // 2))
    return (x, y)


def write_wordmarks(rom: bytearray, teams: Mapping[int, WRTeamRecord]) -> int:
    """Each mapped slot's city and nickname drawn into the second 4 MiB and
    its table entry pointed there; every wordmark palette set to `PALETTE`.
    Returns the file offset after the last record."""
    free = snes.exhirom_free(len(rom))
    if not free:
        raise ValueError("write_wordmarks needs an 8 MiB ExHiROM image")
    ranges = iter(r for r in free if r[1] > FREE_PLAN["wordmarks"])
    start, end = next(ranges)
    at = max(start, FREE_PLAN["wordmarks"])
    for team in sorted(teams):
        club = teams[team]
        if team >= TEAMS or not club.nickname:
            continue
        picture = render(club.city or "", club.nickname)
        record = sprites.build(_indexed(picture), _origin(rom, team), sprites.WORDMARK)
        if at + len(record) > end:
            start, end = next(ranges)
            at = start
        rom[at : at + len(record)] = record
        rom[TABLE_AT + team * 3 : TABLE_AT + team * 3 + 3] = at.to_bytes(3, "little")
        at += len(record)
    words = b"".join(w.to_bytes(2, "little") for w in PALETTE)
    for k in range(PALETTES):
        rom[PALETTES_AT + k * 32 : PALETTES_AT + k * 32 + 32] = words
    return at
