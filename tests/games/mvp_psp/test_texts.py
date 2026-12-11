"""Other leagues' clubs named in the game's own text, on hand-built string
lists laid out as the retail disc's three LOC files are."""

from __future__ import annotations

import io

from retro_roster_patcher.formats import ea_loc
from retro_roster_patcher.formats.ea_tdb import BigfEntry, bigf_build, bigf_parse
from retro_roster_patcher.games.mvp_psp import texts
from tests.fixtures import synthetic_iso as iso
from tests.formats.test_ea_loc import _loc

#: The 2005 clubs as `IGENG.LOC` and `feeng.loc` list them, by division.
DIVISIONS = [
    "BAL", "BOS", "NYY", "TB", "TOR", "CWS", "CLE", "DET", "KC", "MIN", "ANA", "OAK", "SEA",
    "TEX", "ATL", "FLA", "NYM", "PHI", "CHC", "CIN", "HOU", "MIL", "PIT", "STL", "ARI", "COL",
    "LA", "SD", "SF",
]  # fmt: skip
CITIES = {"BOS": "Boston", "SF": "San Francisco"}
DENA = texts.Name("DNA", "BayStars", "Yokohama BayStars")
GIANTS = texts.Name("YOM", "Giants", "Tokyo Giants")
LIONS = texts.Name("SEI", "Lions", "Saitama Lions")


def _in_game():
    nicknames = [texts.NICKNAMES[c] for c in DIVISIONS]
    full = [f"{CITIES.get(c, 'City')} {texts.NICKNAMES[c]}" for c in DIVISIONS]
    return (
        ["Accept", "Red Sox", "SF"]  # a minor league club and a stat, not the clubs'
        + nicknames
        + ["AL All-Stars", "NL All-Stars"]
        + full
        + ["vs RHP", "%"]
        + DIVISIONS
        + ["AL", "NL", "Nationals", "Washington Nationals", "WAS", "Hal"]
    )


def test_a_slot_gets_its_clubs_abbreviation_nickname_and_full_name_and_nothing_else():
    strings = _in_game()
    changes = texts.renamed(strings, {"BOS": DENA, "SF": GIANTS})
    new = [changes.get(i, s) for i, s in enumerate(strings)]
    assert new[:3] == ["Accept", "Red Sox", "SF"]
    assert [s for s in new if s in ("DNA", "BayStars", "Yokohama BayStars")] == [
        "BayStars",
        "Yokohama BayStars",
        "DNA",
    ]
    assert new.count("YOM") == 1 and new.count("Tokyo Giants") == 1
    assert "BOS" not in new and "Boston Red Sox" not in new
    assert len(changes) == 6


def test_washington_is_named_where_it_stands_apart():
    strings = _in_game()
    changes = texts.renamed(strings, {"WAS": LIONS})
    assert sorted(changes.values()) == ["Lions", "SEI", "Saitama Lions"]
    assert strings[max(changes) + 1] == "Hal"


def test_the_menus_list_by_abbreviation_alphabetically_montreal_for_washington():
    strings = ["Boston Red Sox", "Total"] + sorted([*DIVISIONS, "MON"]) + ["Total Distance"]
    changes = texts.renamed(strings, {"WAS": LIONS, "BOS": DENA})
    assert {strings[i]: v for i, v in changes.items()} == {"MON": "SEI", "BOS": "DNA"}


def test_a_list_without_the_clubs_changes_nothing():
    assert texts.renamed(["Accept", "BOS", "Red Sox", "SF"], {"BOS": DENA}) == {}


def _disc(files):
    """A disc with `DATA/IGENG.LOC` and `DATA/STARTUP.BIG` (one LOC member)."""
    records, sectors, at = [], {}, 30
    for name, data in files.items():
        records.append(iso.dir_record(name.encode(), at, len(data), is_dir=False))
        sectors[at] = data
        at += -(-len(data) // iso.SECTOR_SIZE)
    folders = {
        20: iso.directory_extent(20, 20, [iso.dir_record(b"PSP_GAME", 21, 2048, is_dir=True)]),
        21: iso.directory_extent(21, 20, [iso.dir_record(b"USRDIR", 22, 2048, is_dir=True)]),
        22: iso.directory_extent(22, 21, [iso.dir_record(b"DATA", 23, 2048, is_dir=True)]),
        23: iso.directory_extent(23, 22, records),
    }
    image = bytearray(iso.build_image({16: iso.pvd(at, 20, 2048), **folders}, at))
    for lba, data in sectors.items():
        image[lba * iso.SECTOR_SIZE : lba * iso.SECTOR_SIZE + len(data)] = data
    starts = {name: lba * iso.SECTOR_SIZE for name, lba in zip(files, sectors, strict=True)}
    return image, starts


def _apply(image, writes):
    for offset, data in writes:
        image[offset : offset + len(data)] = data


def test_the_in_game_file_and_the_menus_member_are_rewritten_in_place():
    in_game = _loc(_in_game() + ["Accept"] * 20)
    menus = _loc(["Total"] + sorted([*DIVISIONS, "MON"]) + ["Total"] * 10)
    member_name = "locale\\english.loc"
    startup = bigf_build([BigfEntry(member_name, 0, 0)], {member_name: menus})
    image, starts = _disc({"IGENG.LOC": in_game, "STARTUP.BIG": startup})
    said = []
    _apply(image, texts.edits(io.BytesIO(bytes(image)), {"BOS": DENA}, said.append))
    start = starts["IGENG.LOC"]
    assert ea_loc.strings(bytes(image[start : start + len(in_game)])).count("DNA") == 1
    archive = bytes(image[starts["STARTUP.BIG"] :][: len(startup)])
    entry = next(iter(bigf_parse(archive)))
    member = archive[entry.offset : entry.offset + entry.size]
    assert "DNA" in ea_loc.strings(member) and "BOS" not in ea_loc.strings(member)
    assert said == []


def test_names_that_do_not_fit_are_reported_and_the_file_left_alone():
    in_game = _loc(_in_game())
    image, _ = _disc({"IGENG.LOC": in_game})
    long = texts.Name("DNA", "BayStars" * 20, "Yokohama BayStars" * 20)
    said = []
    writes = texts.edits(io.BytesIO(bytes(image)), {"BOS": long}, said.append)
    assert writes == []
    assert said == ["Club names do not fit IGENG.LOC: the slots' MLB names stay there"]
