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
LOGO_TEAMS_AT = 0x7C0
LOGO_BLOCKS_AT = 0xCE7F1
LOGO_RECORDS_AT = 0x90000
LOGO_RECORD_ROOM = 0x100
LOGO_PALETTES_AT = 0x18B0
LOGO_PALETTE_COUNT = 8
LOGO_FRAMES = 8
LOGO_TEAMS = 30
WORDMARK_TABLE_AT = 0x47E51
WORDMARK_RECORDS_AT = 0xA0000
WORDMARK_RECORD_ROOM = 0x100
WORDMARK_PALETTES_AT = 0x2520C
WORDMARK_PALETTE_COUNT = 29
TITLE_TILES_ENTRY = 115
TITLE_TILES_AT = 0x300000
TITLE_TILES = 869
TITLE_PALETTE_ENTRY = 217
TITLE_PALETTE_AT = 0x56A5
PALETTE_LIST_AT = 0xECC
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


def logo_colour(team: int) -> int:
    """The palette index a synthetic logo is painted in: 8 to 14 by team."""
    return 8 + team % 7


def logo_palette(k: int) -> bytes:
    """Palette `k`: seven greys, then seven colours spread over the hue circle."""
    words = [0, 0x0421, 0x0C63, 0x18C6, 0x294A, 0x4631, 0x6318, 0x7FFF]
    words += [0x001F, 0x03E0, 0x7C00, 0x03FF, 0x7C1F, 0x7FE0, 0x4210, 0x7BDE][:8]
    return b"".join(w.to_bytes(2, "little") for w in words)


def logo_record(team: int, frame: int) -> bytes:
    """A two-row sprite object: one 16x16 part in colour `logo_colour(team)`,
    one 8x8 part below it in colour 1, narrower on the edge-on frame."""
    colour = logo_colour(team)
    big = 0 if frame == 4 else 1
    header = bytes((big, 1, big * 2, 0, 0, big * 2 + 1, 0x10, big * 2))
    parts = (b"\x70\x60" if big else b"") + b"\x74\x70"
    solid = bytes((0xFF if colour & 1 else 0, 0xFF if colour & 2 else 0)) * 8
    solid += bytes((0xFF if colour & 4 else 0, 0xFF if colour & 8 else 0)) * 8
    grey = (b"\xff\x00" * 8) + (b"\x00\x00" * 8)
    return header + parts + solid * (big * 2) + grey + solid * (big * 2)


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
    rom[TITLE_TILES_ENTRY * 8 : TITLE_TILES_ENTRY * 8 + 8] = _entry(
        0, TITLE_TILES_AT, 0x200, TITLE_TILES * 64
    )
    for n in range(TITLE_TILES):
        rom[TITLE_TILES_AT + n * 64 : TITLE_TILES_AT + n * 64 + 16] = bytes((n & 0xFF,)) * 16
    at = PALETTE_LIST_AT + TITLE_PALETTE_ENTRY * 6
    rom[at : at + 6] = (0xC00000 + TITLE_PALETTE_AT).to_bytes(3, "little") + b"\x00\x02\x00"
    rom[TITLE_PALETTE_AT : TITLE_PALETTE_AT + 512] = b"".join(
        (i * 0x0421 & 0x7FFF).to_bytes(2, "little") for i in range(256)
    )
    rom[RAW_ASSET_AT : RAW_ASSET_AT + len(RAW_ASSET)] = RAW_ASSET
    stream = _stream(PACKED_ASSET)
    rom[PACKED_ASSET_AT : PACKED_ASSET_AT + len(stream)] = stream
    rom[LOADER_AT : LOADER_AT + len(LOADER_SIGNATURE)] = LOADER_SIGNATURE
    for team in range(LOGO_TEAMS):
        block = LOGO_BLOCKS_AT + team * LOGO_FRAMES * 3
        rom[LOGO_TEAMS_AT + team * 4 : LOGO_TEAMS_AT + team * 4 + 4] = (0xC00000 + block).to_bytes(
            3, "little"
        ) + b"\0"
        for frame in range(LOGO_FRAMES):
            at = LOGO_RECORDS_AT + (team * LOGO_FRAMES + frame) * LOGO_RECORD_ROOM
            rom[block + frame * 3 : block + frame * 3 + 3] = (0xC00000 + at).to_bytes(3, "little")
            record = logo_record(team, frame)
            rom[at : at + len(record)] = record
    for k in range(LOGO_PALETTE_COUNT):
        rom[LOGO_PALETTES_AT + k * 32 : LOGO_PALETTES_AT + k * 32 + 32] = logo_palette(k)
    for team in range(TEAM_COUNT):
        at = WORDMARK_RECORDS_AT + team * WORDMARK_RECORD_ROOM
        rom[WORDMARK_TABLE_AT + team * 3 : WORDMARK_TABLE_AT + team * 3 + 3] = (
            0xC00000 + at
        ).to_bytes(3, "little")
        record = logo_record(team, 0)
        rom[at : at + len(record)] = record
    for k in range(WORDMARK_PALETTE_COUNT):
        at = WORDMARK_PALETTES_AT + k * 32
        rom[at : at + 32] = logo_palette(k)
    assert len(rom) == ROM_SIZE
    if grown:
        rom += bytes(rom)
        for header in (0xFFC0, 0x40FFC0):
            rom[header + 0x15] = EXHIROM_MAP
            rom[header + 0x17] = 0x0D
    if headered:
        rom = bytearray(SMC_HEADER_SIZE) + rom
    return rom
