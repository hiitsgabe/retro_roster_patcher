"""Screen art: the title picture (Griffey over the stadium) as an `--image` slot.

The title is a Mode 3 BG1 picture: 869 8bpp tiles (directory entry 115,
tiles 16-884, packed), a 256-colour palette (palette list entry 217, 512 raw
bytes at `TITLE_PALETTE_AT`) and a 32x28 map the game decodes with its map
codec (not Rare's asset one). The map is fixed, so this module carries it
(`assets/title_map.bin`, read off the cartridge's VRAM): a picture is cut
into the tile each map cell names, the 27 cells that share a tile with
another show that tile's picture, and the one flipped cell is pre-flipped.
PUSH START and the credits are sprites over the picture and stay.

`write` stores the tiles raw in the second 4 MiB (FREE_PLAN["screens"]) and
repoints entry 115; the palette is written in place. The Rareware boot screen
is not a slot: its tiles reach VRAM through a loader this module has not
traced.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ...core.assets import package_bytes
from ...core.errors import RomError
from ...formats import snes
from ..iss_snes import screens as iss
from . import resources
from .logos import FREE_PLAN
from .rom_reader import header_size

if TYPE_CHECKING:
    from PIL import Image


@dataclass(frozen=True)
class Slot:
    name: str
    size: tuple[int, int]
    description: str
    tiles_entry: int
    first_tile: int
    palette_at: int
    #: Where the game draws over the picture, for templates: nothing, the
    #: sprites over the title are not cells of it.
    guides: tuple[iss.Guide, ...] = ()


TITLE_PALETTE_AT = 0x56A5
SLOTS: tuple[Slot, ...] = (
    Slot(
        "title", (256, 224), "The title picture: Ken Griffey Jr. over the stadium.", 115, 16, 0x56A5
    ),
)
IMAGE_SLOT_NAMES: tuple[str, ...] = tuple(slot.name for slot in SLOTS)
SLOTS_BY_NAME: Mapping[str, Slot] = {slot.name: slot for slot in SLOTS}
MAP_COLUMNS, MAP_ROWS = 32, 28
TILE8 = 64


def _map() -> list[int]:
    data = package_bytes("retro_roster_patcher.games.kgj_wr_snes.assets", "title_map.bin")
    return [data[i] | data[i + 1] << 8 for i in range(0, len(data), 2)]


def _tile8_indices(data: bytes) -> bytes:
    out = bytearray(TILE8)
    for y in range(8):
        planes = [data[16 * pair + 2 * y + half] for pair in range(4) for half in range(2)]
        for x in range(8):
            bit = 7 - x
            out[y * 8 + x] = sum(((p >> bit) & 1) << n for n, p in enumerate(planes))
    return bytes(out)


def _tile8_bytes(indices: bytes) -> bytes:
    out = bytearray(TILE8)
    for y in range(8):
        for plane in range(8):
            byte = 0
            for x in range(8):
                byte |= ((indices[y * 8 + x] >> plane) & 1) << (7 - x)
            out[16 * (plane >> 1) + 2 * y + (plane & 1)] = byte
    return bytes(out)


def _palette(rom: bytes | bytearray, slot: Slot) -> list[int]:
    at = slot.palette_at
    return [rom[at + 2 * i] | rom[at + 2 * i + 1] << 8 for i in range(256)]


def render(rom: bytes | bytearray, slot: Slot) -> Image.Image:
    """The slot's picture as the game draws it."""
    from PIL import Image

    entry = resources.entries(rom)[slot.tiles_entry]
    tiles = resources.data(rom, entry)
    palette = _palette(rom, slot)
    image = Image.new("RGB", slot.size)
    for cell, word in enumerate(_map()):
        n = (word & 0x3FF) - slot.first_tile
        indices = _tile8_indices(tiles[n * TILE8 : n * TILE8 + TILE8].ljust(TILE8, b"\0"))
        if word & 0x4000:
            indices = iss._hflip(indices)
        x0, y0 = (cell % MAP_COLUMNS) * 8, (cell // MAP_COLUMNS) * 8
        for k, value in enumerate(indices):
            image.putpixel((x0 + k % 8, y0 + k // 8), iss.to_rgb(palette[value]))
    return image


def _encode(picture: Image.Image, slot: Slot) -> tuple[bytes, list[int]]:
    """The slot's tile block and palette for `picture`: 255 colours after
    the cartridge's colour 0, each map cell's tile cut from the picture."""
    from PIL import Image

    fitted = iss.fit(picture, slot.size).convert("RGB")
    quantised = fitted.quantize(255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    flat = ((quantised.getpalette() or []) + [0] * 765)[:765]
    colours = [iss.to_bgr555(tuple(flat[3 * i : 3 * i + 3])) for i in range(255)]
    pixels = quantised.tobytes()
    count = max(word & 0x3FF for word in _map()) - slot.first_tile + 1
    tiles = [bytes(TILE8)] * count
    seen = set()
    for cell, word in enumerate(_map()):
        n = (word & 0x3FF) - slot.first_tile
        if n in seen:
            continue
        seen.add(n)
        x0, y0 = (cell % MAP_COLUMNS) * 8, (cell // MAP_COLUMNS) * 8
        indices = bytes(
            pixels[(y0 + r) * slot.size[0] + x0 + c] + 1 for r in range(8) for c in range(8)
        )
        if word & 0x4000:
            indices = iss._hflip(indices)
        tiles[n] = _tile8_bytes(indices)
    return b"".join(tiles), colours


def write(rom: bytearray, pictures: Mapping[str, Image.Image]) -> list[str]:
    """Each slot's picture into the second 4 MiB and its palette in place;
    `rom` must be the 8 MiB image. Returns status notes."""
    free = snes.exhirom_free(len(rom))
    if not free:
        raise ValueError("screens.write needs an 8 MiB ExHiROM image")
    notes = []
    at = FREE_PLAN["screens"]
    for name, picture in pictures.items():
        slot = SLOTS_BY_NAME[name]
        block, colours = _encode(picture, slot)
        entry = resources.entries(rom)[slot.tiles_entry]
        at = resources.store_raw(rom, entry, block, at)
        palette = _palette(rom, slot)[:1] + colours
        rom[slot.palette_at : slot.palette_at + 512] = b"".join(
            w.to_bytes(2, "little") for w in palette
        )
        notes.append(f"Drew the {slot.name} picture")
    return notes


def draw(data: bytearray, pictures: Mapping[str, Image.Image]) -> list[str]:
    """`write` on a ROM image that may carry a copier header."""
    if not pictures:
        return []
    start = header_size(len(data))
    body = bytearray(data[start:])
    notes = write(body, pictures)
    data[start:] = body
    return notes


def load_images(given: Any, status: Callable[[str], None]) -> dict[str, Any]:
    return iss.load_images(given, status, IMAGE_SLOT_NAMES)


def export(rom_path: Path, out_dir: Path) -> list[Path]:
    """Each slot's current picture as `<out_dir>/<slot>.png`."""
    data = Path(rom_path).read_bytes()
    rom = data[header_size(len(data)) :]
    if not resources.known(rom):
        raise RomError(f"Not a Ken Griffey Jr.'s Winning Run ROM: {rom_path}")
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for slot in SLOTS:
        path = out_dir / f"{slot.name}.png"
        render(rom, slot).save(path)
        paths.append(path)
    return paths
