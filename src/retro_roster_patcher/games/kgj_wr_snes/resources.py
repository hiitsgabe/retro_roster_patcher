"""Rare's asset directory and stream format, and how to point an entry at raw
data in an ExHiROM image.

The first 0x3B0 bytes of the cartridge are 118 entries of 8 bytes:
`kind, address (3, long), destination (2, a VRAM word address), size (2)`.
The loader (`LOADER_AT`, $82:DA16) DMAs a kind-0 entry's `size` bytes straight
from `address`; a kind-1 entry is first decoded ($82:DE35) into WRAM $7E:2500
and the decoded length becomes the DMA size. So an entry can be replaced by
raw data anywhere the A-bus reaches, banks $40-$7D included: `store_raw`.

A stream is a 0x27-byte header (a flag byte, two run bytes `cd` `ce`, two
constant bytes `d1` `d2`, a constant word `cf`, sixteen dictionary words) and
then a stream of 4-bit commands, each followed by its arguments, packed high
nibble first; a byte argument is two nibbles wherever it falls:

    0 n     n literal bytes; n = 0 ends the stream
    1       one literal byte            2       two literal bytes
    3 n     the next byte n+3 times     4 n     `cd` n+3 times
    5 n     `ce` n+3 times              6       the word `cf`
    7       `d1`                        8       `d2`
    9 n     the two bytes n+2 back      A n b   n+3 bytes from n+3+b back
    B n ddd n+3 bytes from ddd+0x103 back (12 bits)
    C n dddd n+3 bytes from dddd back (16 bits, high nibble first)
    D       the last byte again         E       the last two bytes again
    F n     dictionary word n

Banks $40-$7D are not addressed by the cartridge's own code: the 4 MiB holds
no `LDA #$4x / PHA / PLB` and no `PEA / PLB` into them, and every long operand
with such a bank sits in data.
"""

from __future__ import annotations

from dataclasses import dataclass

from ...formats import snes

DIRECTORY_AT = 0
DIRECTORY_COUNT = 118
ENTRY_LENGTH = 8
LOADER_AT = 0x2DA16
#: `REP #$30 / ASL / ASL / ASL / TAX / LDA $C00000,X / AND #$00FF / BEQ raw`.
LOADER_SIGNATURE = bytes.fromhex("c2300a0a0aaabf0000c029ff00f028")
HEADER_LENGTH = 0x27
#: The VS screen's tile asset (entry 59) decoded, 11 584 bytes.
VS_TILES_SHA1 = "aa7fa6a0e225eda3e1404727c62a4982af8f0e93"


@dataclass(frozen=True)
class Entry:
    index: int
    kind: int
    address: int
    dest: int
    size: int

    @property
    def at(self) -> int | None:
        """The file offset the long address names, None for an unmapped bank."""
        return file_offset(self.address)


def file_offset(address: int) -> int | None:
    bank, offset = address >> 16, address & 0xFFFF
    if 0xC0 <= bank <= 0xFF:
        return ((bank - 0xC0) << 16) | offset
    if 0x40 <= bank <= 0x7D:
        return 0x400000 + (((bank - 0x40) << 16) | offset)
    if 0x80 <= bank <= 0xBF and offset >= 0x8000:
        return ((bank - 0x80) << 16) | offset
    return None


def long_address(at: int) -> int:
    if at < 0x400000:
        return 0xC00000 + at
    return 0x400000 + (at - 0x400000)


def entries(rom: bytes | bytearray) -> list[Entry]:
    out = []
    for index in range(DIRECTORY_COUNT):
        e = rom[DIRECTORY_AT + index * ENTRY_LENGTH : DIRECTORY_AT + (index + 1) * ENTRY_LENGTH]
        out.append(
            Entry(
                index,
                e[0],
                int.from_bytes(e[1:4], "little"),
                int.from_bytes(e[4:6], "little"),
                int.from_bytes(e[6:8], "little"),
            )
        )
    return out


def known(rom: bytes | bytearray) -> bool:
    """The loader and the directory are the retail cartridge's."""
    if bytes(rom[LOADER_AT : LOADER_AT + len(LOADER_SIGNATURE)]) != LOADER_SIGNATURE:
        return False
    return all(e.kind in (0, 1) for e in entries(rom))


def decode(data: bytes | bytearray, at: int) -> bytes:
    """One stream at `at`, decoded."""
    cd, ce, d1, d2 = data[at + 1], data[at + 2], data[at + 3], data[at + 4]
    cf = bytes(data[at + 5 : at + 7])
    words = [bytes(data[at + 7 + 2 * i : at + 9 + 2 * i]) for i in range(16)]
    pos = at + HEADER_LENGTH
    pending: list[int] = []

    def nibble() -> int:
        nonlocal pos
        if not pending:
            pending.extend((data[pos] >> 4, data[pos] & 0xF))
            pos += 1
        return pending.pop(0)

    def byte() -> int:
        return (nibble() << 4) | nibble()

    out = bytearray()

    def back(count: int, distance: int) -> None:
        for _ in range(count):
            out.append(out[-distance])

    while True:
        cmd = nibble()
        if cmd == 0:
            n = nibble()
            if n == 0:
                return bytes(out)
            out += bytes(byte() for _ in range(n))
        elif cmd == 1:
            out.append(byte())
        elif cmd == 2:
            out += bytes((byte(), byte()))
        elif cmd == 3:
            n = nibble() + 3
            out += bytes([byte()]) * n
        elif cmd == 4:
            out += bytes([cd]) * (nibble() + 3)
        elif cmd == 5:
            out += bytes([ce]) * (nibble() + 3)
        elif cmd == 6:
            out += cf
        elif cmd == 7:
            out.append(d1)
        elif cmd == 8:
            out.append(d2)
        elif cmd == 9:
            back(2, nibble() + 2)
        elif cmd == 0xA:
            count = nibble() + 3
            back(count, count + byte())
        elif cmd == 0xB:
            count = nibble() + 3
            back(count, ((nibble() << 8) | (nibble() << 4) | nibble()) + 0x103)
        elif cmd == 0xC:
            count = nibble() + 3
            back(count, (nibble() << 12) | (nibble() << 8) | (nibble() << 4) | nibble())
        elif cmd == 0xD:
            out.append(out[-1])
        elif cmd == 0xE:
            out += bytes((out[-2], out[-1]))
        else:
            out += words[nibble()]


def data(rom: bytes | bytearray, entry: Entry) -> bytes:
    """What the loader puts in VRAM for `entry`: its bytes, decoded if packed."""
    at = entry.at
    if at is None:
        raise ValueError(f"Entry {entry.index} points at bank {entry.address >> 16:#x}")
    return decode(rom, at) if entry.kind else bytes(rom[at : at + entry.size])


def store_raw(rom: bytearray, entry: Entry, payload: bytes, at: int) -> int:
    """Write `payload` at file offset `at` (inside `snes.exhirom_free`) and point
    `entry` at it as a raw asset; returns the offset after it."""
    end = at + len(payload)
    free = any(start <= at and end <= stop for start, stop in snes.exhirom_free(len(rom)))
    # A block over 32 KiB spans a whole bank of the second chunk: its upper
    # half mirrors into $00-$3F:8000+, which this game never reads.
    whole_bank = (
        len(payload) > 0x8000
        and len(rom) == 0x800000
        and 0x400000 <= at
        and end <= len(rom)
        and at >> 16 == (end - 1) >> 16
    )
    if not (free or whole_bank):
        raise ValueError(f"{at:#x}..{end:#x} is not inside the image's free space")
    if len(payload) > 0xFFFF:
        raise ValueError(f"Entry {entry.index}: {len(payload)} bytes is more than one DMA moves")
    rom[at:end] = payload
    base = DIRECTORY_AT + entry.index * ENTRY_LENGTH
    rom[base] = 0
    rom[base + 1 : base + 4] = long_address(at).to_bytes(3, "little")
    rom[base + 6 : base + 8] = len(payload).to_bytes(2, "little")
    return end
