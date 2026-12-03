"""Today's club names in the cartridge's string lists.

The ROM keeps three NUL-terminated nickname lists the game walks by counting
terminators (no pointer table): one padded to nine columns for the team-select
grid, one packed without spaces (WHITESOX), one right-aligned to nine, plus a
table of 4-byte abbreviations the scoreboard prints. Each list lives in its own
region (`REGIONS`); a longer set of names is cut to fit, so what follows a list
is never overwritten.

The team-select grid's WEST/CENTRAL/EAST columns are the slot order itself, not
a table (none holds the 4-5-5 grouping, in ROM or in the boot-time WRAM copy),
so a club keeps the division of the slot it took: `write_divisions` is False.
"""

from __future__ import annotations

from collections.abc import Mapping

from .models import ABBREVIATIONS_AT, TEAM_COUNT, WRTeamRecord
from .rom_reader import header_size

#: (start, end) of each nickname list in the headerless image: padded, packed,
#: right-aligned (the game reads it from 0x348F6, LDA $C348F6,X). The third
#: holds thirty entries and three empty ones before the month names; a full set
#: of nine-wide names takes one of the empties.
REGIONS = ((0x34683, 0x347DC), (0x347DC, 0x348F6), (0x348F6, 0x34A25))
ENTRIES = (TEAM_COUNT, TEAM_COUNT, 30)
WIDTH = 9
#: The longest entry the cartridge itself keeps in a list (DIAMONDBACKS).
LONGEST = 12
DIVISION_TABLE_AT: int | None = None


def _entries(rom: bytes | bytearray, start: int, count: int) -> list[bytes]:
    out = []
    at = start
    for _ in range(count):
        end = rom.index(b"\0", at)
        out.append(bytes(rom[at:end]))
        at = end + 1
    return out


def _styled(nickname: str, slot: int, which: int) -> bytes:
    text = nickname.upper().encode("ascii", "replace")
    if which == 1:
        return text.replace(b" ", b"")[:LONGEST] if slot < 28 else text[:LONGEST]
    if slot >= 30:
        return text[:LONGEST]
    return text[:WIDTH].rjust(WIDTH) if which == 2 else text[:WIDTH].ljust(WIDTH)


def _fit(entries: list[bytes], room: int) -> list[bytes]:
    entries = list(entries)
    while sum(len(e) + 1 for e in entries) > room:
        longest = max(range(len(entries)), key=lambda i: len(entries[i]))
        entries[longest] = entries[longest][:-1]
    return entries


def write_names(rom: bytearray, teams: Mapping[int, WRTeamRecord]) -> None:
    """Each mapped slot's nickname into the three lists and its code into the
    abbreviation table; unmapped slots keep the cartridge's strings."""
    for which, ((start, end), count) in enumerate(zip(REGIONS, ENTRIES, strict=True)):
        entries = _entries(rom, start, count)
        for slot, team in teams.items():
            if slot < count and team.nickname:
                entries[slot] = _styled(team.nickname, slot, which)
        blob = b"\0".join(_fit(entries, end - start)) + b"\0"
        rom[start:end] = blob.ljust(end - start, b"\0")
    for slot, team in teams.items():
        if slot < TEAM_COUNT and team.code:
            code = team.code.upper().encode("ascii", "replace")[:3].ljust(3)
            rom[ABBREVIATIONS_AT + slot * 4 : ABBREVIATIONS_AT + slot * 4 + 4] = code + b"\0"


def read_names(rom: bytes | bytearray) -> list[tuple[tuple[str, ...], str]]:
    """Per slot: its entry in each list (the third list's slots past 29 read
    as "") and its abbreviation."""
    lists = [
        _entries(rom, start, count) for (start, _), count in zip(REGIONS, ENTRIES, strict=True)
    ]
    out = []
    for slot in range(TEAM_COUNT):
        names = tuple(
            (entries[slot] if slot < len(entries) else b"").decode("ascii", "replace")
            for entries in lists
        )
        code = bytes(rom[ABBREVIATIONS_AT + slot * 4 : ABBREVIATIONS_AT + slot * 4 + 3])
        out.append((names, code.decode("ascii", "replace")))
    return out


def write_divisions(rom: bytearray, codes: Mapping[int, str]) -> bool:
    """False: the grouping is the slot layout, there is no table to rewrite."""
    return False


def draw(data: bytearray, teams: Mapping[int, WRTeamRecord]) -> list[str]:
    """Names and codes into `data` (a copier header allowed); status notes."""
    start = header_size(len(data))
    body = bytearray(data[start:])
    write_names(body, teams)
    data[start:] = body
    return [f"Named {len([t for t in teams.values() if t.nickname])} clubs"]
