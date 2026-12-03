"""Fabricate a structurally valid Ken Griffey Jr.'s Winning Run (SNES) image.

Nothing here comes from the real cartridge. The layout is retranscribed from
the design note rather than imported from `games.kgj_wr_snes.models`, so a
moved table or a shifted field in the package breaks a test.

Every record encodes its own (team, slot) in several fields, so a writer that
ignores the team, fills a roster backwards or swaps the batter and pitcher
tables cannot satisfy an equality. The filler is an LCG, not zero, because the
header checksum sums every byte.
"""

from __future__ import annotations

ROM_SIZE = 0x400000
SMC_HEADER_SIZE = 512
TEAM_COUNT = 34
BATTERS_PER_TEAM = 15
PITCHERS_PER_TEAM = 10
BATTER_LENGTH = 36
PITCHER_LENGTH = 41
BATTERS_AT = 0x40000
PITCHERS_AT = 0x447B8
ABBREVIATIONS_AT = 0x340CE
NICKNAMES_AT = (0x34683, 0x347DC, 0x348F8)
NICKNAME_WIDTH = 9
HEADER_AT = 0xFFC0
TITLE = b"WINNING RUN BASEBALL "
HIROM_MAP = 0x31
EXHIROM_MAP = 0x35

#: One of each for a team's nine starters, in slot order. Codes are the low
#: nibble of a batter's first byte after the name.
POSITIONS = ("C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "DH")
POSITION_CODES = {"1B": 2, "2B": 3, "3B": 4, "C": 5, "SS": 6, "CF": 7, "LF": 8, "RF": 9, "DH": 0}
BATS = ("R", "L", "S")
BATS_CODES = {"R": 0x00, "L": 0x40, "S": 0x80}
#: The eight look-byte values the retail cartridge uses.
LOOKS = (0x00, 0x02, 0x10, 0x12, 0x14, 0x20, 0x22, 0x30)

#: The asset directory at the head of the image: 118 entries of `kind,
#: address(3), dest(2), size(2)`. Entry 0 is a raw asset, entry 1 a packed one
#: (a stream of one literal run), the rest unused. The loader's first bytes
#: sit at LOADER_AT so `resources.known` accepts the image.
DIRECTORY_COUNT = 118
RAW_ASSET_AT = 0x30000
PACKED_ASSET_AT = 0x30100
RAW_ASSET = bytes(range(64))
PACKED_ASSET = b"PACKED TILES"
LOADER_AT = 0x2DA16
LOADER_SIGNATURE = bytes.fromhex("c2300a0a0aaabf0000c029ff00f028")


def _entry(kind: int, at: int, dest: int, size: int) -> bytes:
    return (
        bytes([kind])
        + (0xC00000 + at).to_bytes(3, "little")
        + dest.to_bytes(2, "little")
        + size.to_bytes(2, "little")
    )


def _stream(payload: bytes) -> bytes:
    header = bytes(0x27)
    body = b""
    for i in range(0, len(payload), 15):
        chunk = payload[i : i + 15]
        body += bytes([len(chunk)]) + chunk
    return header + body + b"\0"


def batter_name(team: int, slot: int) -> str:
    return f"T{team:02d}B{slot:02d}"


def pitcher_name(team: int, slot: int) -> str:
    return f"T{team:02d}P{slot:02d}"


def batter_position(team: int, slot: int) -> str:
    return POSITIONS[slot % 9]


def batter_bats(team: int, slot: int) -> str:
    return BATS[(team + slot) % 3]


def pitcher_throws(team: int, slot: int) -> str:
    return "L" if (team + slot) % 3 == 1 else "R"


def batter_ratings(team: int, slot: int) -> tuple[int, ...]:
    return tuple((team + slot * k) % 16 for k in range(1, 7))


def pitcher_ratings(team: int, slot: int) -> tuple[int, ...]:
    return tuple((team * k + slot) % 16 for k in range(1, 7))


def _nibbles(values: tuple[int, ...]) -> bytes:
    return bytes((values[i] << 4) | values[i + 1] for i in range(0, 6, 2))


def build_batter(team: int, slot: int) -> bytes:
    r = bytearray(BATTER_LENGTH)
    r[:15] = batter_name(team, slot).encode().ljust(15, b"\0")
    r[15] = POSITION_CODES[batter_position(team, slot)] | BATS_CODES[batter_bats(team, slot)]
    r[16] = 50 + slot
    r[17:19] = (100 + team).to_bytes(2, "little")
    r[19] = team
    r[20:22] = slot.to_bytes(2, "little")
    r[22] = slot
    r[23] = team % 4
    r[24] = slot
    r[25] = team
    r[26] = slot
    r[27] = team % 20
    r[28:31] = _nibbles(batter_ratings(team, slot))
    r[31] = LOOKS[(team + slot) % 8]
    r[32:34] = (200 + team * 2 + slot).to_bytes(2, "little")
    r[34:36] = (300 + team + slot * 2).to_bytes(2, "little")
    return bytes(r)


def build_pitcher(team: int, slot: int) -> bytes:
    r = bytearray(PITCHER_LENGTH)
    r[:15] = pitcher_name(team, slot).encode().ljust(15, b"\0")
    r[15] = slot | (0xC0 if pitcher_throws(team, slot) == "L" else 0)
    r[16] = (team % 16) | (0x80 if slot >= 5 else 0)
    r[17] = slot if slot >= 5 else 0
    r[18] = 30 + slot
    r[19:21] = (100 + team).to_bytes(2, "little")
    r[21:23] = (90 + slot).to_bytes(2, "little")
    r[23:25] = (40 + team).to_bytes(2, "little")
    r[25:27] = (30 + slot).to_bytes(2, "little")
    r[27:29] = (10 * team + slot).to_bytes(2, "little")
    r[29:32] = _nibbles(pitcher_ratings(team, slot))
    r[32] = LOOKS[(team + slot) % 8]
    r[33:41] = bytes((6, slot, 3, team % 100, 10, slot, 7, 0))
    return bytes(r)


def abbreviation(team: int) -> str:
    return f"A{team:02d}"[:3]


def nickname(team: int) -> str:
    return f"N{team:02d}"


def _filler(size: int) -> bytearray:
    out = bytearray(size)
    x = 0x2545F491
    for i in range(size):
        x = (x * 1103515245 + 12345) & 0xFFFFFFFF
        out[i] = (x >> 16) & 0xFF
    return out


def build(headered: bool = False, grown: bool = False) -> bytearray:
    rom = _filler(ROM_SIZE)
    for team in range(TEAM_COUNT):
        for slot in range(BATTERS_PER_TEAM):
            at = BATTERS_AT + (team * BATTERS_PER_TEAM + slot) * BATTER_LENGTH
            rom[at : at + BATTER_LENGTH] = build_batter(team, slot)
        for slot in range(PITCHERS_PER_TEAM):
            at = PITCHERS_AT + (team * PITCHERS_PER_TEAM + slot) * PITCHER_LENGTH
            rom[at : at + PITCHER_LENGTH] = build_pitcher(team, slot)
        at = ABBREVIATIONS_AT + team * 4
        rom[at : at + 4] = abbreviation(team).encode().ljust(4, b"\0")
    padded, packed, right = NICKNAMES_AT
    at = packed
    for team in range(TEAM_COUNT):
        name = nickname(team).encode()
        rom[padded + team * 10 : padded + team * 10 + 10] = name.ljust(NICKNAME_WIDTH) + b"\0"
        rom[right + team * 10 : right + team * 10 + 10] = name.rjust(NICKNAME_WIDTH) + b"\0"
        rom[at : at + len(name) + 1] = name + b"\0"
        at += len(name) + 1
    header = TITLE + bytes((HIROM_MAP, 0x02, 0x0C, 0x03, 0x01, 0x33, 0x00)) + b"\xff\xff\x00\x00"
    rom[HEADER_AT : HEADER_AT + 32] = header
    directory = _entry(0, RAW_ASSET_AT, 0x1000, len(RAW_ASSET)) + _entry(
        1, PACKED_ASSET_AT, 0x2000, 0
    )
    directory += _entry(0, RAW_ASSET_AT, 0, 0) * (DIRECTORY_COUNT - 2)
    rom[: len(directory)] = directory
    rom[RAW_ASSET_AT : RAW_ASSET_AT + len(RAW_ASSET)] = RAW_ASSET
    stream = _stream(PACKED_ASSET)
    rom[PACKED_ASSET_AT : PACKED_ASSET_AT + len(stream)] = stream
    rom[LOADER_AT : LOADER_AT + len(LOADER_SIGNATURE)] = LOADER_SIGNATURE
    assert len(rom) == ROM_SIZE
    if grown:
        rom += bytes(rom)
        for header in (0xFFC0, 0x40FFC0):
            rom[header + 0x15] = EXHIROM_MAP
            rom[header + 0x17] = 0x0D
    if headered:
        rom = bytearray(SMC_HEADER_SIZE) + rom
    return rom
