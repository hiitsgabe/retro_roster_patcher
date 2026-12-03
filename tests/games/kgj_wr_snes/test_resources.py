"""`resources`: Rare's nibble streams and the asset directory at the head of the cartridge."""

import hashlib
import os
from pathlib import Path

import pytest

from retro_roster_patcher.formats import snes
from retro_roster_patcher.games.kgj_wr_snes import resources
from tests.fixtures import synthetic_wr_rom as fixture


def _stream(nibbles, cd=0xAA, ce=0xBB, d1=0xCC, d2=0xDD, cf=b"\x11\x22", words=()):
    words = list(words) + [b"\0\0"] * (16 - len(words))
    header = bytes((0x00, cd, ce, d1, d2)) + cf + b"".join(words)
    assert len(header) == 0x27
    nibbles = list(nibbles) + [0, 0]
    if len(nibbles) % 2:
        nibbles.append(0)
    data = bytes((nibbles[i] << 4) | nibbles[i + 1] for i in range(0, len(nibbles), 2))
    return header + data


def _bytes(*values):
    out = []
    for v in values:
        out += [v >> 4, v & 0xF]
    return out


def test_decode_a_literal_run_ends_at_the_empty_run():
    stream = _stream([0, 4, *_bytes(0x41, 0x42, 0x43, 0x44)])
    assert resources.decode(stream, 0) == b"ABCD"


def test_decode_single_and_double_literals_across_nibble_boundaries():
    stream = _stream([1, *_bytes(0x41), 2, *_bytes(0x42, 0x43), 3, 1, *_bytes(0x5A)])
    assert resources.decode(stream, 0) == b"ABC" + b"Z" * 4


def test_decode_the_header_constants():
    stream = _stream([4, 0, 5, 1, 6, 7, 8, 0xF, 2], cf=b"\x11\x22", words=[b"ab", b"cd", b"ef"])
    assert resources.decode(stream, 0) == b"\xaa" * 3 + b"\xbb" * 4 + b"\x11\x22\xcc\xdd" + b"ef"


def test_decode_a_back_reference():
    stream = _stream([2, *_bytes(0x41, 0x42), 9, 0, 9, 0, 9, 0, 0xD, 0xE])
    assert resources.decode(stream, 0) == b"ABABABAB" + b"B" + b"BB"


def test_decode_the_three_distance_forms():
    nibbles = [3, 0xF, *_bytes(0x51)] * 20  # 360 bytes of Q
    nibbles += [0, 3, *_bytes(0x41, 0x42, 0x43)]  # ABC at 360
    nibbles += [0xA, 0, *_bytes(0x00)]  # copy 3 from 3 back: ABC
    nibbles += [0xB, 0, 0, 0, 0]  # copy 3 from 0x103 back
    nibbles += [0xC, 1, 0, 0, 0, 6]  # copy 4 from 6 back
    out = resources.decode(_stream(nibbles), 0)
    assert out[:360] == b"Q" * 360
    assert out[360:366] == b"ABCABC"
    assert out[366:369] == out[366 - 0x103 : 369 - 0x103]
    assert out[369:373] == out[363:367]


def test_entries_reads_the_directory_and_store_raw_points_into_the_second_chunk():
    rom = fixture.build(grown=True)
    entries = resources.entries(rom)
    assert len(entries) == resources.DIRECTORY_COUNT
    raw, packed = entries[0], entries[1]
    assert (raw.kind, raw.dest, raw.size) == (0, 0x1000, 64)
    assert resources.data(rom, raw) == fixture.RAW_ASSET
    assert packed.kind == 1 and resources.data(rom, packed) == fixture.PACKED_ASSET
    at = snes.exhirom_free(len(rom))[0][0]
    nxt = resources.store_raw(rom, packed, b"NEW ASSET", at)
    assert nxt == at + 9
    again = resources.entries(rom)[1]
    assert (again.kind, again.dest, again.size, again.at) == (0, packed.dest, 9, at)
    assert resources.data(rom, again) == b"NEW ASSET"
    assert rom[at : at + 9] == b"NEW ASSET"


def test_store_raw_refuses_an_offset_outside_the_free_space():
    rom = fixture.build(grown=True)
    with pytest.raises(ValueError):
        resources.store_raw(rom, resources.entries(rom)[1], b"x", 0x200000)
    with pytest.raises(ValueError):
        resources.store_raw(rom, resources.entries(rom)[1], b"x", 0x408000)


def test_known_checks_the_loader_and_the_directory():
    rom = fixture.build()
    assert resources.known(rom)
    rom[resources.LOADER_AT] ^= 0xFF
    assert not resources.known(rom)


def test_retail_assets_decode_to_what_the_vs_screen_shows():
    if not os.environ.get("RETRO_ROSTER_TEST_ROMS"):
        pytest.skip("set RETRO_ROSTER_TEST_ROMS to the directory holding the Winning Run dump")
    rom = (
        Path(os.environ["RETRO_ROSTER_TEST_ROMS"]) / "Ken Griffey Jr.'s Winning Run (USA).sfc"
    ).read_bytes()
    assert resources.known(rom)
    entries = resources.entries(rom)
    assert len(entries) == 118 and sum(e.kind for e in entries) == 65
    tiles = resources.data(rom, entries[59])
    assert len(tiles) == 11584
    assert hashlib.sha1(tiles).hexdigest() == resources.VS_TILES_SHA1
