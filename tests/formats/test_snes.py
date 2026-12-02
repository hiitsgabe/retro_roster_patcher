"""`formats.snes`: growing a LoROM image and its header checksum."""

import random

import pytest

from retro_roster_patcher.core.errors import RomError
from retro_roster_patcher.formats import snes


def _rom(size: int) -> bytearray:
    rom = bytearray(range(256)) * (size // 256)
    rom[snes.SIZE_BYTE] = 0x0A
    return rom


@pytest.mark.parametrize(("size", "byte"), [(0x200000, 0x0B), (0x400000, 0x0C)])
def test_growing_pads_with_ff_and_sets_the_size_byte(size, byte):
    rom = _rom(0x100000)
    snes.grow(rom, size)
    assert len(rom) == size
    assert rom[snes.SIZE_BYTE] == byte
    assert set(rom[0x100000:]) == {0xFF}


def test_growing_to_the_size_it_has_changes_nothing():
    rom = _rom(0x200000)
    before = bytes(rom)
    snes.grow(rom, 0x200000)
    assert rom == before


@pytest.mark.parametrize("size", [0x80000, 0x300000, 0x800000])
def test_a_size_a_lorom_cannot_be_grown_to_is_refused(size):
    with pytest.raises(RomError):
        snes.grow(_rom(0x100000), size)


def test_the_checksum_and_its_complement_cover_the_whole_image():
    rom = snes.fix_checksum(_rom(0x100000))
    checksum = int.from_bytes(rom[snes.CHECKSUM + 2 : snes.CHECKSUM + 4], "little")
    complement = int.from_bytes(rom[snes.CHECKSUM : snes.CHECKSUM + 2], "little")
    assert checksum ^ complement == 0xFFFF
    assert sum(rom) & 0xFFFF == checksum


def test_grow_exhirom_appends_a_copy_and_marks_both_headers():
    rom = bytearray(random.Random(1).randbytes(0x400000))
    rom[0xFFD5], rom[0xFFD7] = 0x31, 0x0C
    grown = bytearray(rom)
    snes.grow_exhirom(grown)
    assert len(grown) == 0x800000
    assert grown[0x400000:0x40FFD5] == rom[:0xFFD5]
    assert grown[0xFFD5] == grown[0x40FFD5] == snes.EXHIROM_MAP == 0x35
    assert grown[0xFFD7] == grown[0x40FFD7] == 0x0D
    snes.grow_exhirom(grown)
    assert len(grown) == 0x800000


def test_grow_exhirom_refuses_other_sizes():
    with pytest.raises(RomError):
        snes.grow_exhirom(bytearray(0x200000))


def test_exhirom_free_is_the_lower_half_of_each_second_chunk_bank():
    free = snes.exhirom_free(0x800000)
    assert free[0] == (0x400000, 0x408000)
    assert free[-1] == (0x7D0000, 0x7D8000)
    assert len(free) == 0x3E
    assert snes.exhirom_free(0x400000) == []


def test_fix_checksum_with_two_headers_balances_both():
    rom = bytearray(0x800000)
    out = snes.fix_checksum(rom, headers=(snes.HIROM_HEADER, snes.EXHIROM_HEADER))
    assert (snes.HIROM_HEADER, snes.EXHIROM_HEADER) == (0xFFC0, 0x40FFC0)
    for h in (0xFFC0, 0x40FFC0):
        complement = int.from_bytes(out[h + 0x1C : h + 0x1E], "little")
        checksum = int.from_bytes(out[h + 0x1E : h + 0x20], "little")
        assert complement ^ checksum == 0xFFFF
        assert checksum == sum(out) & 0xFFFF
