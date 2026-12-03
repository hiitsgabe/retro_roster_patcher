"""Rare's sprite objects: the records the logos and wordmarks are drawn from.

A record is an 8-byte header, one (x, y) byte pair per part, then 4bpp tiles:

    big, small, big*2, extra, 4*big+small, row1, 0x10, row2

`big` parts are 16x16 sprites, `small` and `extra` parts 8x8 ones; the pairs
follow in that order and are offsets from the object's position. OBJ tile
numbers are assigned by the game as it builds the OAM: big part i takes tiles
s, s+1, s+16, s+17 with s = 2i (skipping to the next row pair when a row of
sixteen fills), small part j takes 2*big + j, extra part e takes 4*big+small+e.
The tiles come in two shapes: with byte 6 = 0x10 the game DMAs `row1` tiles to
the object's first tile row and `row2` tiles to the row below it (byte 3 and 4
are 0); with byte 6 = 0 it DMAs byte 5 tiles in one block, so the block is the
OBJ tile rows laid end to end. Records written here use the second shape with
the SEATTLE / MARINERS wordmark's exact part counts (6 big, 4 small, 8 extra),
the shape the game is known to draw.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..iss_snes.screens import tile_bytes, tile_indices, to_rgb

if TYPE_CHECKING:
    from PIL import Image

HEADER = 8
ROW = 16
TILE = 32
#: The part counts every record written here has, and the tiles they take.
BIG, SMALL, EXTRA = 6, 4, 8
TILES = 4 * BIG + SMALL + EXTRA


@dataclass(frozen=True)
class Layout:
    """Where the fixed parts sit on a canvas: the big ones first, then the
    small and extra ones, as (x, y) of each part's top-left."""

    canvas: tuple[int, int]
    parts: tuple[tuple[int, int], ...]


#: A coin: three 16x16 columns over two rows, then two rows of six 8x8 tiles.
COIN = Layout(
    (48, 48),
    tuple((i % 3 * 16, i // 3 * 16) for i in range(BIG))
    + tuple((j * 8, 32) for j in range(6))
    + tuple((j * 8, 40) for j in range(6)),
)
#: A wordmark: a row of six 16x16 parts under a row of twelve 8x8 ones.
WORDMARK = Layout(
    (96, 24), tuple((i * 16, 8) for i in range(BIG)) + tuple((j * 8, 0) for j in range(12))
)


@dataclass(frozen=True)
class Part:
    x: int
    y: int
    big: bool
    tile: int


@dataclass
class Record:
    parts: list[Part]
    tiles: dict[int, bytes]

    def box(self) -> tuple[int, int, int, int]:
        """(left, top, right, bottom) of the parts, in the object's own pixels."""
        right = max(p.x + (16 if p.big else 8) for p in self.parts)
        bottom = max(p.y + (16 if p.big else 8) for p in self.parts)
        return (min(p.x for p in self.parts), min(p.y for p in self.parts), right, bottom)


def _numbering(big: int, small: int, extra: int) -> list[int]:
    tiles = []
    s = 0
    for _ in range(big):
        tiles.append(s)
        s += 2
        if s % ROW == 0:
            s += ROW
    tiles += [2 * big + j for j in range(small)]
    tiles += [4 * big + small + e for e in range(extra)]
    return tiles


def parse(rom: bytes | bytearray, at: int) -> Record:
    big, small, _, extra, _, row1, stride, row2 = rom[at : at + HEADER]
    big &= 0x7F
    count = big + small + extra
    parts = []
    numbers = _numbering(big, small, extra)
    for i in range(count):
        x, y = rom[at + HEADER + 2 * i : at + HEADER + 2 * i + 2]
        parts.append(Part(x, y, i < big, numbers[i]))
    data = at + HEADER + 2 * count
    tiles = {}
    if stride:
        for n in range(row1):
            tiles[n] = bytes(rom[data + n * TILE : data + n * TILE + TILE])
        for n in range(row2):
            start = data + (row1 + n) * TILE
            tiles[ROW + n] = bytes(rom[start : start + TILE])
    else:
        for n in range(row1):
            tiles[n] = bytes(rom[data + n * TILE : data + n * TILE + TILE])
    return Record(parts, tiles)


def render(record: Record, palette: list[int]) -> Image.Image:
    """The record over its parts' box, transparent where no part paints."""
    from PIL import Image

    left, top, right, bottom = record.box()

    image = Image.new("RGBA", (right - left, bottom - top))
    blank = bytes(TILE)
    for part in record.parts:
        cells = [(0, 0, 0), (8, 0, 1), (0, 8, ROW), (8, 8, ROW + 1)] if part.big else [(0, 0, 0)]
        for dx, dy, offset in cells:
            indices = tile_indices(record.tiles.get(part.tile + offset, blank))
            for n, value in enumerate(indices):
                if value:
                    x = part.x - left + dx + n % 8
                    y = part.y - top + dy + n // 8
                    image.putpixel((x, y), (*to_rgb(palette[value]), 255))
    return image


def build(indices: Image.Image, origin: tuple[int, int], layout: Layout = COIN) -> bytes:
    """The record of a "P"-mode image of colour indices (0 transparent) the
    size of `layout`'s canvas, its top-left at `origin` in the object's pixels."""
    assert indices.size == layout.canvas
    ox, oy = origin
    parts = [(ox + x, oy + y) for x, y in layout.parts]
    header = bytes((BIG, SMALL, 2 * BIG, EXTRA, 4 * BIG + SMALL, TILES, 0, 0))
    tiles = [bytes(TILE)] * TILES
    numbers = _numbering(BIG, SMALL, EXTRA)
    pixels = bytes(indices.tobytes())

    def tile(x: int, y: int) -> bytes:
        return tile_bytes(
            bytes(pixels[(y + r) * layout.canvas[0] + x + c] for r in range(8) for c in range(8))
        )

    for i, (px, py) in enumerate(parts):
        x, y = px - ox, py - oy
        if i < BIG:
            for dx, dy, offset in ((0, 0, 0), (8, 0, 1), (0, 8, ROW), (8, 8, ROW + 1)):
                tiles[numbers[i] + offset] = tile(x + dx, y + dy)
        else:
            tiles[numbers[i]] = tile(x, y)
    pairs = b"".join(bytes((x & 0xFF, y & 0xFF)) for x, y in parts)
    return header + pairs + b"".join(tiles)
