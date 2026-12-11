"""The clubs' names in the game's own text, three LOC string files
(`formats.ea_loc`): `DATA/IGENG.LOC` (a game's: the scoreboard's
abbreviations), `APT/MAINFEAPT.BIG`'s `feeng.loc` (the menus') and
`STARTUP.BIG`'s `locale\\english.loc`.

`IGENG.LOC` and `feeng.loc` list the 29 clubs of 2005 by nickname, then (past
the two All-Star teams) by full name, and by abbreviation, each in the order of
their divisions, with Washington apart (nickname, full name, abbreviation);
`english.loc` lists them by abbreviation, alphabetically, Montreal for
Washington. A slot another league's club takes gets the club's names in all of
them; a file whose new names do not fit keeps the old.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import BinaryIO

from ...formats import ea_loc, iso9660
from ...formats.ea_tdb import EaTdbError, bigf_parse

#: The 2005 nickname of each slot, by its abbreviation.
NICKNAMES: Mapping[str, str] = {
    "BAL": "Orioles",
    "BOS": "Red Sox",
    "NYY": "Yankees",
    "TB": "Devil Rays",
    "TOR": "Blue Jays",
    "CWS": "White Sox",
    "CLE": "Indians",
    "DET": "Tigers",
    "KC": "Royals",
    "MIN": "Twins",
    "ANA": "Angels",
    "OAK": "Athletics",
    "SEA": "Mariners",
    "TEX": "Rangers",
    "ATL": "Braves",
    "FLA": "Marlins",
    "NYM": "Mets",
    "PHI": "Phillies",
    "CHC": "Cubs",
    "CIN": "Reds",
    "HOU": "Astros",
    "MIL": "Brewers",
    "PIT": "Pirates",
    "STL": "Cardinals",
    "ARI": "Diamondbacks",
    "COL": "Rockies",
    "LA": "Dodgers",
    "SD": "Padres",
    "SF": "Giants",
    "WAS": "Nationals",
}
#: (folder and file on the disc, member of a BIGF archive or None)
FILES: tuple[tuple[tuple[str, ...], str | None], ...] = (
    (("PSP_GAME", "USRDIR", "DATA", "IGENG.LOC"), None),
    (("PSP_GAME", "USRDIR", "DATA", "STARTUP.BIG"), "locale\\english.loc"),
    (("PSP_GAME", "USRDIR", "DATA", "APT", "MAINFEAPT.BIG"), "feeng.loc"),
)
#: The fewest clubs a run of names has to be the clubs' list.
LISTED = 29


@dataclass(frozen=True)
class Name:
    abbreviation: str
    nickname: str
    full: str


def _runs(strings: Sequence[str], names: set[str]) -> list[tuple[int, int]]:
    """(start, length) of every run of `LISTED` or more strings from `names`."""
    out, i = [], 0
    while i < len(strings):
        j = i
        while j < len(strings) and strings[j] in names:
            j += 1
        if j - i >= LISTED:
            out.append((i, j - i))
        i = max(j, i + 1)
    return out


def renamed(strings: Sequence[str], names: Mapping[str, Name]) -> dict[int, str]:
    """The strings of one file to change, by index, for `{slot abbreviation:
    the club's names}`."""
    out: dict[int, str] = {}
    for start, length in _runs(strings, set(NICKNAMES) | {"MON"}):
        for i in range(start, start + length):
            code = "WAS" if strings[i] == "MON" else strings[i]
            if code in names:
                out[i] = names[code].abbreviation
    for start, length in _runs(strings, set(NICKNAMES.values())):
        for i in range(start, start + length):
            code = next((c for c, n in NICKNAMES.items() if n == strings[i]), "")
            if code not in names:
                continue
            out[i] = names[code].nickname
            full = i + length + 2
            if full < len(strings) and strings[full].endswith(NICKNAMES[code]):
                out[full] = names[code].full
    if "WAS" in names:
        for i in range(2, len(strings)):
            if strings[i - 2 : i + 1] == ["Nationals", "Washington Nationals", "WAS"]:
                name = names["WAS"]
                out |= {i - 2: name.nickname, i - 1: name.full, i: name.abbreviation}
    return out


def _file(f: BinaryIO, path: tuple[str, ...]) -> tuple[int, bytes] | None:
    root = iso9660.read_root(f)
    folder = iso9660.walk(f, root, path[:-1]) if root else None
    entry = iso9660.find_entry(f, folder, path[-1]) if folder else None
    if entry is None:
        return None
    offset = entry.extent.lba * iso9660.SECTOR_SIZE
    f.seek(offset)
    return offset, f.read(entry.extent.size)


def edits(
    f: BinaryIO, names: Mapping[str, Name], status: Callable[[str], None]
) -> list[tuple[int, bytes]]:
    """(disc offset, bytes) writes naming each `{slot abbreviation: club}` in
    the game's text."""
    out: list[tuple[int, bytes]] = []
    if not names:
        return out
    for path, member in FILES:
        found = _file(f, path)
        if found is None:
            continue
        offset, data = found
        if member is not None:
            try:
                entry = next((e for e in bigf_parse(data) if e.name == member), None)
            except EaTdbError:
                continue
            if entry is None:
                continue
            offset, data = offset + entry.offset, data[entry.offset : entry.offset + entry.size]
        try:
            new = ea_loc.replace(data, renamed(ea_loc.strings(data), names))
        except ea_loc.LocError:
            continue
        if new is None:
            status(f"Club names do not fit {member or path[-1]}: the slots' MLB names stay there")
        elif new != data:
            out.append((offset, new))
    return out
