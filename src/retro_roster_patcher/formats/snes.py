"""SNES cartridge images: growing one (LoROM padding or HiROM to ExHiROM) and
fixing its header checksum.

Shared by the SNES games that write past the cartridge's own data (screen art,
team logos, relocated tables). Every function takes the image without a copier
header; the caller strips and restores one.
"""

from __future__ import annotations

from ..core.errors import RomError

#: The LoROM header's ROM size byte (2^n KiB) and checksum complement/checksum.
SIZE_BYTE = 0x7FD7
CHECKSUM = 0x7FDC
#: Header offsets of a HiROM image and of the second header an ExHiROM
#: image carries, and the map byte that marks one.
HIROM_HEADER = 0xFFC0
EXHIROM_HEADER = 0x40FFC0
EXHIROM_MAP = 0x35
_MAP_BYTE = 0x15
_SIZE_BYTE = 0x17
_CHECKSUM = 0x1C


def grow(rom: bytearray, size: int) -> None:
    """Pad `rom` with 0xFF to `size` bytes (a power of two, at most 4 MiB, the
    most a LoROM maps) and set the header's size byte. A ROM already that
    size is left alone, so every writer can call it."""
    if len(rom) == size:
        return
    if size & (size - 1) or not len(rom) < size <= 0x400000:
        raise RomError(f"Cannot grow a {len(rom)}-byte LoROM to {size} bytes")
    rom += b"\xff" * (size - len(rom))
    rom[SIZE_BYTE] = (size >> 10).bit_length() - 1


def grow_exhirom(rom: bytearray) -> None:
    """Double a 4 MiB HiROM image into an 8 MiB ExHiROM one: the copy goes
    after the original, and both headers get the ExHiROM map and size bytes.
    An image already 8 MiB is left alone."""
    if len(rom) == 0x800000:
        return
    if len(rom) != 0x400000:
        raise RomError(f"Cannot grow a {len(rom)}-byte image to ExHiROM; it must be 4 MiB")
    rom += bytes(rom)
    for header in (HIROM_HEADER, EXHIROM_HEADER):
        rom[header + _MAP_BYTE] = EXHIROM_MAP
        rom[header + _SIZE_BYTE] = 0x0D


def exhirom_free(rom_size: int) -> list[tuple[int, int]]:
    """The file ranges an ExHiROM image grown by `grow_exhirom` never maps
    to the original game: the lower half of each bank in the second 4 MiB
    (banks $40-$7D read them at $0000-$7FFF). Empty unless `rom_size` is 8 MiB."""
    if rom_size != 0x800000:
        return []
    return [(0x400000 + k * 0x10000, 0x400000 + k * 0x10000 + 0x8000) for k in range(0x3E)]


def fix_checksum(rom: bytes | bytearray, headers: tuple[int, ...] = (0x7FC0,)) -> bytearray:
    """`rom` with each header's checksum and complement rewritten for the whole
    image (a power-of-two size, so no mirroring is needed). The pair always
    sums to 0x1FE, so one pass balances every header."""
    out = bytearray(rom)
    for header in headers:
        out[header + _CHECKSUM : header + _CHECKSUM + 4] = b"\xff\xff\x00\x00"
    total = sum(out) & 0xFFFF
    for header in headers:
        out[header + _CHECKSUM : header + _CHECKSUM + 4] = bytes(
            (~total & 0xFF, (~total >> 8) & 0xFF, total & 0xFF, total >> 8)
        )
    return out
