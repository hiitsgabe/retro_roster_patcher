"""NHL 2005 (PS2) on the unified Patcher interface.

Every write addresses a named TDB record field, never a byte offset: a mistyped
four-character field name is silently ignored by `TDBTable.write_record` and a
wrong record index overwrites a different real player. Neither crashes.

A team slot's records are reached through a four-hop chain, and only the last
hop is a position. For a team slot `t`:

    ROST rows whose TEAM is t  ->  a list of ROST record positions
    ROST[i]["INDX"]            ->  a PLAY record's INDX value
    PLAY[...]["ID__"]          ->  a player id
    SPBT / SPAI / SGAI         ->  the record whose INDX is that player id

Classify a slot as a goalie slot by whether its player id has an SGAI entry, not
by the position in the disc's bio: the attributes need a table with a row for
him.

There is only one mirror, and it is ROST. `DB.VIV` holds `nhl2005.tdb`, the
master, and `nhlrost.tdb`, a second copy of ROST alone. Do not copy
`games/nhl07_psp`'s `_MirrorTables`: this game has no `nhlbioatt.tdb`, so bio and
attribute writes happen once each.

`analyze_rom` and `patch` deliberately do not apply the same checks; do not
harmonise them. See `analyze_rom`.

There is no compressed-image check, unlike `games/nhl07_psp`: a compressed image
handed here is a file with no PVD, which `NHL05PS2RomReader.load` answers with
False.
"""

from __future__ import annotations

import importlib.util
import os
from collections import Counter
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import asdict, dataclass, field, fields
from datetime import date
from pathlib import Path
from typing import Any

from ...core import hockey_ratings, league_slots, nhl_career
from ...core.assets import crest_png
from ...core.concurrency import parallel_map
from ...core.errors import ApiError, CapabilityError, RomError, as_rom_error
from ...core.headshots import load_headshot, measure_faces
from ...core.logo_colors import colors
from ...core.models import (
    MappedRosters,
    PartialFn,
    PatchResult,
    ProgressFn,
    RomInfo,
    RomSlot,
    SlotMapping,
    StatusFn,
)
from ...core.nhl_clubs import club_identity
from ...core.patcher import Patcher
from ...core.registry import register
from ...formats.ea_tdb import TDBFile, TDBTable, bigf_parse
from ...sports import _http
from ...sports.espn import EspnClient
from ...sports.models import League, LeagueData, Player, Team, TeamRoster
from ...sports.nhl import NhlApiClient, current_season
from ..nhl07_psp.rom_writer import iso_entry, write_in_place
from ..nhl94_snes.identity import club_code
from ..nhl94_snes.identity import logo_url as club_logo_url
from . import faces, ice, jerseys, logos, looks, portraits, saves, screens, teams, wordmarks
from .models import (
    ALL_STAR_SLOTS,
    MODERN_NHL_TO_NHL05,
    NAMED_SLOT_COUNT,
    NHL05_TEAM_NAMES,
    PATCHABLE_SLOT_COUNT,
    TDB_MASTER,
    TDB_ROSTER,
    NHL05PlayerRecord,
)
from .rom_reader import DB_VIV_PATH, ISO_SECTOR_SIZE, NHL05PS2RomReader
from .rom_writer import (
    LINE_FLAGS,
    PROGRESS_COPY_END,
    PROGRESS_RECORDS_END,
    NHL05PS2RomWriter,
)
from .stat_mapper import (
    DEFENCE_PAIRS,
    DEFENCEMEN_PER_TEAM,
    FORWARD_LINES,
    FORWARDS_PER_TEAM,
    GOALIES_PER_TEAM,
    MAX_PLAYERS,
    SOURCES,
    NHL05StatMapper,
)

#: The `MappedRosters.teams` key of today's free agents (no ROM slot is
#: negative): `map_rosters` puts them there, `patch` writes them into `FREE`.
FREE_AGENTS = -1

#: The fewest goalies and skaters `_squad_caps` leaves an All-Star side (a
#: dressed lineup) and a club (a full roster as `select_roster` builds it).
SIDE_FLOOR = {True: GOALIES_PER_TEAM, False: FORWARD_LINES * 3 + DEFENCE_PAIRS * 2}
CLUB_FLOOR = {True: GOALIES_PER_TEAM, False: FORWARDS_PER_TEAM + DEFENCEMEN_PER_TEAM}


def _db_viv_extent(reader: NHL05PS2RomReader) -> tuple[int, int]:
    """(first byte, last byte + 1) of `DB.VIV` as the ISO's directory declares it.

    (0, 0) when the archive cannot be located at all, which the callers treat
    the same way as an extent that does not fit.
    """
    db_lba, db_size, _ = reader.find_db_viv_location()
    if db_lba == 0:
        return 0, 0
    start = db_lba * ISO_SECTOR_SIZE
    return start, start + db_size


def _db_viv_extent_fits(rom_path: Path, reader: NHL05PS2RomReader) -> bool:
    """Does the whole of `DB.VIV` lie inside the file?

    The ISO 9660 directory record for `DB.VIV` declares an extent LBA and a
    length in bytes. Mode 1 sectors are 2048 bytes with no header, so the
    archive occupies

        [ lba * 2048 , lba * 2048 + size )

    and the file must be at least `lba * 2048 + size` bytes long.

    Keep this guarding both `analyze_rom` and `patch`: every layer below --
    `_extract_db_viv`, `bigf_parse`, `bigf_extract`, `refpack_decompress`,
    `TDBFile` -- accepts a truncated archive silently and `TDBFile.serialize`
    then shrinks its own output, so a short read boots to a corrupted database
    that `PatchResult` reports as a success.
    """
    start, end = _db_viv_extent(reader)
    if end == 0:
        return False
    return end <= os.path.getsize(rom_path)


def _live_records(table: TDBTable) -> range:
    """The record positions of `table` that are both live and allocated.

    `formats/ea_tdb.py` never clamps `currentRecords` to `maxRecords`, so a disc
    whose header overstates its live count raises `IndexError` from
    `read_record`. Walk every table through here; `TDBTable.find_record` and
    `find_records` iterate `num_records` unbounded and must not be used.
    """
    return range(min(table.num_records, table.capacity))


def _one_season(line: object, season: int, team: str, player: Any) -> dict[str, object]:
    """A career of the one season a provider's stat line is, for a player whose
    career was not fetched: no draft, and no season for a line without a game."""
    row = (
        nhl_career.season_line(line, season, team, (player.position or "").upper() == "G")
        if isinstance(line, Mapping)
        else None
    )
    return {"seasons": [row] if row else []}


def _hidden(rost: TDBTable) -> int:
    """The team no screen lists: the highest `TEAM` the field holds (127; the
    disc's teams run to 96)."""
    width = next((f.bit_width for f in rost.fields if f.name == "TEAM"), 7)
    return (1 << width) - 1


def _gone(rost: TDBTable) -> dict[str, object]:
    """What a ROST row leaving its team takes: the hidden team (`_hidden`),
    undressed and off every line."""
    return {"TEAM": _hidden(rost), "DRES": 0, **dict.fromkeys(LINE_FLAGS, 0)}


def _cut(
    players: list[NHL05PlayerRecord], goalies: int, skaters: int, dressed: list[bool]
) -> tuple[list[NHL05PlayerRecord], list[NHL05PlayerRecord]]:
    """`players` kept to `goalies` goalies and `skaters` skaters, and the rest,
    both in list order. The ones `dressed` marks (the lineup a game dresses)
    are kept first: the first eighteen skaters listed are fifteen forwards
    and three defencemen, not twelve and six."""
    room = {True: goalies, False: skaters}
    keep: set[int] = set()
    for player in [p for p, d in zip(players, dressed, strict=True) if d] + [
        p for p, d in zip(players, dressed, strict=True) if not d
    ]:
        if room[player.is_goalie] > 0:
            keep.add(id(player))
            room[player.is_goalie] -= 1
    return [p for p in players if id(p) in keep], [p for p in players if id(p) not in keep]


def _index_map(table: TDBTable) -> dict[int, int]:
    """`{INDX value: record position}` over one table's live records.

    Positive `INDX` only: zero is what an unused row holds, and mapping it would
    make every unused row look like the same player. `INDX` is not guaranteed
    unique, and later records win a tie.
    """
    result: dict[int, int] = {}
    for i in _live_records(table):
        value = table.read_record(i).get("INDX")
        if isinstance(value, int) and value > 0:
            result[value] = i
    return result


def _play_id_by_indx(table: TDBTable) -> dict[int, int]:
    """`{PLAY.INDX: PLAY.ID__}`, the middle hop of the record chain.

    Unlike `_index_map` this keeps `INDX` of zero: a ROST row whose `INDX` is
    zero pairs with it, and a resulting `ID__` of zero is dropped downstream by
    `_index_map`'s positive filter on SPBT. A table with no `INDX` field
    collapses to the key -1, which no ROST row can name because `INDX` is
    unsigned there.
    """
    result: dict[int, int] = {}
    for i in _live_records(table):
        record = table.read_record(i)
        key = record.get("INDX", -1)
        value = record.get("ID__", 0)
        if isinstance(key, int) and isinstance(value, int):
            result[key] = value
    return result


@dataclass(frozen=True)
class _RosterSlot:
    """One ROST row this patcher may write, and everything it points at.

    A player with an SGAI row is a goalie; at most one of `spai_index` and
    `sgai_index` is normally set.
    """

    rost_index: int
    player_id: int
    bio_index: int
    spai_index: int | None
    sgai_index: int | None


@dataclass(frozen=True)
class _MasterTables:
    """The master TDB's tables, plus the three lookups built from them once."""

    tdb: TDBFile
    rost: TDBTable
    play_id_by_indx: dict[int, int]
    spbt_by_indx: dict[int, int]
    spai_by_indx: dict[int, int]
    sgai_by_indx: dict[int, int]
    #: Bio records of the 2004 players whose rows were dropped.
    dropped: list[int] = field(default_factory=list)

    def player(self, indx: object) -> int | None:
        """The player id a ROST, FREE or MINI row's `INDX` leads to."""
        return self.play_id_by_indx.get(indx) if isinstance(indx, int) else None

    @classmethod
    def of(cls, tdb: TDBFile) -> _MasterTables:
        """Read the tables out of a master TDB, or say which are missing.

        SPBT, ROST and PLAY are the three hops of the chain and are required.
        SPAI and SGAI are not: a disc missing them can still have its bios and
        lines rewritten.
        """
        spbt = tdb.get_table("SPBT")
        rost = tdb.get_table("ROST")
        play = tdb.get_table("PLAY")
        missing = [
            name
            for name, table in (("SPBT", spbt), ("ROST", rost), ("PLAY", play))
            if table is None
        ]
        if missing or spbt is None or rost is None or play is None:
            raise RomError(
                f"{TDB_MASTER} is missing the table(s) {', '.join(missing)}; "
                f"it holds: {', '.join(sorted(tdb.tables))}"
            )
        spai = tdb.get_table("SPAI")
        sgai = tdb.get_table("SGAI")
        return cls(
            tdb=tdb,
            rost=rost,
            play_id_by_indx=_play_id_by_indx(play),
            spbt_by_indx=_index_map(spbt),
            spai_by_indx=_index_map(spai) if spai is not None else {},
            sgai_by_indx=_index_map(sgai) if sgai is not None else {},
        )


@register(
    "nhl05-ps2",
    platform="ps2",
    sport="hockey",
    requires_slot_mapping=False,
    providers=("espn", "nhl", *league_slots.PROVIDERS),
)
class NHL05PS2Patcher(Patcher):
    """Teams map to ROM slots by abbreviation, so no manual mapping step.

    The 30 clubs keep their slots, Seattle and Vegas take the East and West
    All-Star sides, and `MODERN_NHL_TO_NHL05` carries both providers' spellings
    of each.

    Providers: `espn` for the current season, `nhl` for seasons back to 1993.
    """

    #: Screen art `patch(images={name: png})` can replace; `export_images`
    #: writes the disc's current art for each. See `screens.SLOTS`.
    league_providers = league_slots.PROVIDERS
    image_slots: tuple[str, ...] = screens.IMAGE_SLOT_NAMES

    def __init__(
        self,
        cache_dir: Path | str,
        *,
        provider: str | None = None,
        on_status: StatusFn | None = None,
        on_partial: PartialFn | None = None,
        transport: _http.Transport | None = None,
    ) -> None:
        super().__init__(
            cache_dir,
            provider=provider,
            on_status=on_status,
            on_partial=on_partial,
        )
        self._transport = transport
        self.mapper = NHL05StatMapper()
        # `Any`: `get_hockey_squad` takes a team id on ESPN and an abbreviation
        # on the NHL API, and `get_hockey_team_leaders` splits the same way, so
        # no single type describes both clients.
        if self.provider == "nhl":
            self.api: Any = NhlApiClient(str(self.cache_dir), on_status, transport=transport)
        else:
            self.api = EspnClient(str(self.cache_dir), on_status, transport=transport)
        # ESPN lists no free agents, so they come from the NHL API either way.
        self.free_agents_api: Any = (
            self.api
            if self.provider == "nhl"
            else NhlApiClient(str(self.cache_dir), on_status, transport=transport)
        )

    def analyze_rom(self, rom_path: Path) -> RomInfo:
        """Inspect an ISO and list its team slots.

        `NHL05PS2RomReader.validate(deep=True)` is a heuristic -- `DB.VIV` is a
        BIGF, holds `nhl2005.tdb`, and that decompresses to magic `DB\\x00\\x08`
        -- and must keep guarding this method and NOT `patch`: `patch` reaches
        the same fact through `_parse_tdbs`, which names the archive's actual
        file list in its error, and it still reads a genuine disc whose master
        TDB is stored in a way `validate` does not anticipate.
        `_db_viv_extent_fits` is arithmetic and guards both.

        Raises:
            RomError: the file is missing or unreadable.
        """
        with as_rom_error(rom_path):
            reader = NHL05PS2RomReader(str(rom_path))
            loaded = reader.load()
            size = os.path.getsize(rom_path)
            if not loaded:
                # `analyze` probes every registered patcher against one image,
                # so a file that is simply not this game must not raise.
                return RomInfo(
                    path=str(rom_path),
                    size=size,
                    game_id=self.game_id,
                    is_valid=False,
                )

            info = reader.get_info(deep=True)
            is_valid = info.is_valid and _db_viv_extent_fits(rom_path, reader)

        return RomInfo(
            path=info.path,
            size=info.size,
            game_id=self.game_id,
            is_valid=is_valid,
            slots=[
                RomSlot(
                    index=slot.index,
                    # Read out of the disc's own STEA table.
                    current_name=slot.name,
                    display_name=(
                        NHL05_TEAM_NAMES[slot.index]
                        if 0 <= slot.index < NAMED_SLOT_COUNT
                        else f"Slot {slot.index}"
                    ),
                )
                for slot in info.team_slots
            ],
            extra={
                "db_viv_size": len(reader.get_db_viv() or b""),
                "team_slot_count": len(info.team_slots),
            },
        )

    def fetch(
        self,
        *,
        season: int,
        league_id: int | None = None,
        on_progress: ProgressFn | None = None,
    ) -> LeagueData:
        self.status("Fetching NHL teams...")
        teams = self.api.get_nhl_teams()
        if not teams:
            raise ApiError("The provider returned no NHL teams")

        # Only teams with a slot are worth fetching: the rest cost two network
        # round trips each and are then dropped by `map_rosters`.
        mapped = [t for t in teams if self.mapper.get_team_slot(t.code) is not None]
        if not mapped:
            raise ApiError("No fetched team matches an NHL 2005 PS2 ROM slot")

        rosters: list[TeamRoster] = []
        for i, team in enumerate(mapped):
            if on_progress is not None:
                on_progress(i / len(mapped), f"Fetching {team.name}...")
            careers: dict[str, Any] = {}
            if self.provider == "nhl":
                players = self.api.get_hockey_squad(team.code, season)
                leaders = self.api.get_hockey_team_leaders(team.code, season)
                careers = self.api.get_hockey_careers(p.id for p in players or [])
            else:
                # Pass `season` to both: the squad endpoint has no season in its
                # URL but does have one in its cache key, and the leaders
                # endpoint takes the season as a URL path segment.
                players = self.api.get_hockey_squad(team.id, season)
                leaders = self.api.get_hockey_team_leaders(team.id, season)
            rosters.append(
                TeamRoster(
                    team=team,
                    players=players or [],
                    # Carry leaders in `extra`, never on an instance attribute:
                    # the whole result has to round-trip through JSON.
                    extra={"leaders": leaders or {}, "careers": careers},
                )
            )

        name = "NHL"
        if self.leagues:
            self.status(f"Fetching {', '.join(n.upper() for n in self.leagues)}...")
            foreign = league_slots.fetch(
                self.leagues, season, str(self.cache_dir), self.on_status, self._transport
            )
            codes = [
                next(c for c, s in MODERN_NHL_TO_NHL05.items() if s == slot)
                for slot in range(PATCHABLE_SLOT_COUNT)
            ]
            rosters = league_slots.assign(foreign, rosters, codes, self.mapper.get_team_slot)
            name = " + ".join(league_slots.NAMES[n] for n in self.leagues)
        free_agents = self._fetch_free_agents(season)
        if on_progress is not None:
            on_progress(1.0, "Complete")
        # Every field but `season` is synthesised: this game has no league
        # endpoint. `country` and `country_code` are distinct fields -- "USA"
        # and "US" -- and `teams_count` counts the rosters actually built, the
        # slot-mapped subset of what the provider returned, not `len(teams)`.
        return LeagueData(
            league=League(
                id=0,
                name=name,
                country="USA",
                country_code="US",
                logo_url="",
                season=season,
                teams_count=len(rosters),
                extra={"free_agents": free_agents} if free_agents else {},
            ),
            teams=rosters,
        )

    def _fetch_free_agents(self, season: int) -> dict[str, Any] | None:
        """Today's NHL free agents, for `league.extra["free_agents"]`: their
        players as dicts and their season lines. None for a past season on the
        NHL API (the NHL lists today's free agents only), or when it lists none.
        ESPN serves today's squads whatever the season, so on ESPN they are
        always today's."""
        today = current_season(date.today())
        if self.provider == "nhl" and season != today:
            self.status(f"Free agents skipped: the NHL lists {today}'s, not {season}'s")
            return None
        try:
            players, lines = self.free_agents_api.get_hockey_free_agents(today)
        except Exception as e:  # noqa: BLE001 - the squads are fetched; a page we cannot read costs only these
            self.status(f"Free agents skipped: {e}")
            return None
        if not players:
            self.status("Free agents: the NHL API listed none")
            return None
        self.status(f"Free agents: {len(players)} from the NHL API")
        careers = self.free_agents_api.get_hockey_careers(p.id for p in players)
        return {"players": [asdict(p) for p in players], "stats": lines, "careers": careers}

    def suggest_squad_order(self, team_roster):
        """`select_roster`'s order with the starting six first: the first G, C,
        LW and RW and the first two D. The ROST output is the same either way,
        since lines and dressing are taken per position in list order.
        """
        leaders = team_roster.extra.get("leaders") or {}
        ordered = self.mapper.select_roster(team_roster.players, leaders, max_players=MAX_PLAYERS)
        six = [
            p
            for code, n in (("G", 1), ("C", 1), ("LW", 1), ("RW", 1), ("D", 2))
            for p in [q for q in ordered if q.position == code][:n]
        ]
        return self._append_unused(self._append_unused(six, ordered), team_roster.players)

    def map_rosters(
        self,
        data: LeagueData,
        slot_mapping: list[SlotMapping] | None = None,
        *,
        order_as_given: bool = False,
    ) -> MappedRosters:
        """Reduce league data to a list of `NHL05PlayerRecord` per matched slot.

        Sparse: a key exists only for a slot some fetched team mapped to.

        Bound slots by `PATCHABLE_SLOT_COUNT`, 32: the 30 clubs, then Seattle
        and Vegas on the East and West All-Star sides. `analyze` lists the
        clubs alone, as the slots a user would pick from.
        """
        self.check_slot_mapping(slot_mapping)
        # Every fetched player is the league each one's ratings rank against
        # (`stat_mapper.SOURCES`), those whose team has no slot among them.
        leagues = {
            key: hockey_ratings.League.from_lines(
                (
                    (player, (roster.extra.get("leaders") or {}).get(str(player.id)) or {})
                    for roster in data.teams
                    if roster.team.league == key
                    for player in roster.players
                ),
                SOURCES,
            )
            for key in {roster.team.league for roster in data.teams} | {""}
        }
        league = leagues[""]
        teams: dict[int, list[NHL05PlayerRecord]] = {}
        clubs: dict[int, Team] = {}
        for roster in data.teams:
            slot = self.mapper.get_team_slot(roster.team.slot_code or roster.team.code)
            if slot is None or not 0 <= slot < PATCHABLE_SLOT_COUNT:
                continue
            league = leagues[roster.team.league]
            if roster.team.league:
                clubs[slot] = roster.team
            leaders = roster.extra.get("leaders") or {}
            # Everyone, best first: the writer splits goalies from skaters and
            # fills each kind's rows in list order, and the players a club has
            # no row for become free agents. A cut here, before the kinds are
            # known, could keep goalies with no goalie row left and drop
            # skaters who had one. `order_as_given`: the caller's list as is.
            selected = (
                roster.players
                if order_as_given
                else self.mapper.select_roster(
                    roster.players, leaders, max_players=len(roster.players)
                )
            )
            careers = roster.extra.get("careers") or {}
            # The start year: ESPN numbers a season by the year it ends in.
            season = data.league.season - (self.provider != "nhl")
            code = roster.team.slot_code or roster.team.code
            records = [
                self.mapper.map_player(
                    player,
                    code,
                    leaders.get(str(player.id), {}),
                    league,
                    careers.get(str(player.id))
                    or _one_season(leaders.get(str(player.id)), season, roster.team.code, player),
                    season,
                )
                for player in selected
            ]

            # `MODERN_NHL_TO_NHL05` collapses 39 codes onto 32 slots --
            # `LA`/`LAK`, `NJ`/`NJD`, `SJ`/`SJS`, `TB`/`TBL`, `PHX`/`ARI`/`UTA`
            # and `ATL`/`WPG` -- so an empty alias arriving second must not wipe
            # a populated record. An empty roster colliding with nothing still
            # takes the slot; `patch` keeps it away from the writer.
            if not records and teams.get(slot):
                continue
            teams[slot] = records

        league = leagues[""]
        free = (data.league.extra or {}).get("free_agents") or {}
        if free.get("players"):
            lines = free.get("stats") or {}
            careers = free.get("careers") or {}
            known = {f.name for f in fields(Player)}
            teams[FREE_AGENTS] = [
                self.mapper.map_player(
                    Player(**{k: v for k, v in raw.items() if k in known}),
                    "",
                    lines.get(str(raw.get("id")), {}),
                    league,
                    careers.get(str(raw.get("id"))) or {"seasons": []},
                    data.league.season - (self.provider != "nhl"),
                )
                for raw in free["players"]
            ]
        return MappedRosters(game_id=self.game_id, teams=teams, clubs=clubs)

    def patch(
        self,
        *,
        rom_path: Path,
        output_path: Path,
        rosters: MappedRosters,
        on_progress: ProgressFn | None = None,
        **options: Any,
    ) -> PatchResult:
        """Copy the ISO, rewrite the roster tables inside it, write it back.

        Raises:
            RomError: the ISO is missing, unreadable, not this game by the
                arithmetic bound, missing the master TDB or its tables, or too
                small to hold the rebuilt archive.
            MappingError: `rosters` was produced by a different patcher.
        """
        rosters.require_game(self.game_id)
        pictures = self._decode_images(self._collect_images(options.get("images")))
        # Looks first, on a copy: the head shots are measured before the
        # ISO is touched, so a download that fails leaves no half-written disc.
        rosters = self._dress(rosters, bool(options.get("looks", True)))

        with as_rom_error(rom_path):
            self.status("Validating ROM...")
            source = NHL05PS2RomReader(str(rom_path))
            if not source.load():
                raise RomError(f"Not a valid NHL 2005 PS2 ISO: {rom_path}")
            # The arithmetic bound, and NOT `validate(deep=True)`: see
            # `analyze_rom`.
            if not _db_viv_extent_fits(rom_path, source):
                start, end = _db_viv_extent(source)
                raise RomError(
                    f"Not a valid NHL 2005 PS2 ISO: {rom_path}: DB.VIV is declared at bytes "
                    f"{start}-{end} and the file is {os.path.getsize(rom_path)} bytes, so the "
                    f"archive is truncated"
                )

            self.status("Copying ISO...")
            writer = NHL05PS2RomWriter(str(rom_path), str(output_path))
            writer.copy_iso(on_progress)

            self.status("Loading DB.VIV...")
            if on_progress is not None:
                on_progress(PROGRESS_COPY_END, "Loading DB.VIV...")
            if not writer.load():
                raise RomError(f"Failed to read DB.VIV back from the copy at {output_path}")

            self.status("Parsing TDB tables...")
            master_tdb, roster_tdb = self._parse_tdbs(writer)
            tables = _MasterTables.of(master_tdb)
            # The ROST mirror, held as a table because its write is the only one
            # needing a capacity check here: `TDBTable.write_record` raises
            # `IndexError` past the allocation, while `write_player_bio` and its
            # two siblings test `record_idx >= table.capacity` themselves.
            mirror_rost = roster_tdb.get_table("ROST") if roster_tdb is not None else None

            self.status("Writing rosters...")
            teams_patched, players_patched, overflow = self._write_all_teams(
                writer, rosters, tables, mirror_rost, on_progress
            )
            # The players a team had no row for first: they are this season's
            # NHL players, and some of today's free agents have played no game.
            self._write_free_agents(writer, overflow + rosters.teams.get(FREE_AGENTS, []), tables)

            if options.get("portraits", True):
                self._lend_portraits(writer, tables)

            renamed = teams.rename_tables(
                tables.tdb,
                rosters.teams,
                {slot: club_identity(club) for slot, club in rosters.clubs.items()},
            )
            for rename in renamed:
                self.status(f"Club renamed: {rename.old.full} is now {rename.new.full}")
            if options.get("jerseys", True):
                jerseys.limit(tables.tdb, [r.slot for r in renamed], rosters.clubs)

            self.status("Rebuilding DB.VIV...")
            writer.rebuild_and_write(
                self._archive_spelling(writer, master_tdb, roster_tdb)
                | self._write_careers(writer, tables),
                on_progress,
            )
            if options.get("portraits", True):
                self._write_portraits(writer, master_tdb)
            if options.get("looks", True):
                self._write_faces(writer, master_tdb)
            crests: dict[int, bytes] = {}
            if options.get("logos", True):
                crests = self._write_logos(writer, rosters)
            if renamed:
                self._write_names(writer, renamed)
            if crests and renamed:
                self._write_ice(writer, ice.logo_ids(master_tdb, [r.slot for r in renamed]), crests)
            if options.get("jerseys", True) and renamed:
                self._write_jerseys(writer, [r.slot for r in renamed], crests, rosters.clubs)
            if pictures:
                self._write_images(writer, pictures)
            self._own_save_folder(writer)

        return PatchResult(
            output_path=str(output_path),
            teams_patched=teams_patched,
            players_patched=players_patched,
        )

    def _write_careers(
        self, writer: NHL05PS2RomWriter, tables: _MasterTables
    ) -> dict[str, TDBFile]:
        """Give every written bio his own seasons in `nhlstats.tdb`, and drop
        the old player's tournaments and trophy links (`core.nhl_career`).
        Returns the TDBs changed, by member name, for the rebuild."""
        reader = writer.reader
        changed: dict[str, TDBFile] = {}
        if reader is None or not writer.careers:
            return changed
        stats, tournaments, awards = (reader.get_tdb(name) for name in nhl_career.TDBS)
        if stats is not None:
            written, left = nhl_career.rewrite(stats, writer.careers, self._listed(tables))
            changed[nhl_career.TDBS[0]] = stats
            self.status(
                f"Career statistics: {written} seasons"
                + (f"; {left} of the oldest found no room" if left else "")
            )
        nhl_career.forget(tournaments, awards, writer.careers)
        changed |= {
            name: tdb
            for name, tdb in zip(nhl_career.TDBS[1:], (tournaments, awards), strict=True)
            if tdb is not None
        }
        return changed

    def _own_save_folder(self, writer: NHL05PS2RomWriter) -> None:
        """Name the disc's memory card folder for its new roster (`saves`), so
        the game never auto-loads a roster saved with another disc over it."""
        with open(writer.output_path, "r+b") as f:
            elf = iso_entry(f, saves.ELF_PATH)
            viv = iso_entry(f, DB_VIV_PATH)
            if elf is None or viv is None:
                return
            f.seek(viv[0].extent.offset)
            db_viv = f.read(viv[0].extent.size)
            f.seek(elf[0].extent.offset)
            new = saves.own_folder(f.read(elf[0].extent.size), db_viv)
            if new is None:
                self.status("Save folder kept: SLUS_210.01 names no save folder")
                return
            f.seek(elf[0].extent.offset)
            f.write(new)
        self.status(f"Save folder: BASLUS-21001{saves.suffix(db_viv).decode()}")

    def _dress(self, rosters: MappedRosters, measure: bool) -> MappedRosters:
        """A copy of `rosters` with every player's `skin` set (`looks.dress`):
        from his head shot when `measure`, else from the no-photo pick alone,
        with no download at all."""
        urls = {
            record.player_id: record.photo_url
            for players in rosters.teams.values()
            for record in players
            if record.player_id and record.photo_url
        }
        measured = (
            measure_faces(self.cache_dir, urls, self._transport, self.status) if measure else {}
        )
        dressed = deepcopy(rosters)
        for players in dressed.teams.values():
            looks.dress(players, measured)
        return dressed

    def _write_faces(self, writer: NHL05PS2RomWriter, master_tdb: TDBFile) -> int:
        """Give each written bio, by its `ART_` (`faces.face_targets`), the
        generic face toned to its `SKIN` (`faces`): the game draws that, and
        no 2004 face stays on a new player. A bio without a face of its own
        keeps the generic one. Needs Pillow; skipped with a status line
        without it. Returns how many faces went in."""
        spbt = master_tdb.get_table("SPBT")
        if spbt is None or not writer.skins:
            return 0
        art_of = {i: spbt.read_record(i).get("ART_") for i in _live_records(spbt)}
        wanted = faces.face_targets(art_of, writer.skins)
        if not wanted:
            return 0
        if importlib.util.find_spec("PIL") is None:
            self.status("Faces skipped: Pillow is not installed")
            return 0
        with open(writer.output_path, "r+b") as f:
            found = iso_entry(f, faces.FACES_PATH)
            if found is None:
                return 0
            entry, next_lba = found
            f.seek(entry.extent.offset)
            archive = f.read(entry.extent.size)
            self.status(f"Drawing {len(wanted)} faces...")
            new_archive, drawn = faces.repack(archive, wanted)
            if drawn:
                write_in_place(f, entry, next_lba, new_archive)
        self.status(f"Faces drawn: {drawn}")
        return drawn

    def _write_portraits(self, writer: NHL05PS2RomWriter, master_tdb: TDBFile) -> int:
        """Each written player's head shot in his portrait (`portraits`), the
        silhouette without one, so no 2004 face stays on a new player. Needs
        Pillow. Returns how many portraits went in."""
        spbt = master_tdb.get_table("SPBT")
        if spbt is None or not writer.photos:
            return 0
        art_of = {i: spbt.read_record(i).get("ART_") for i in _live_records(spbt)}
        wanted = portraits.portrait_targets(art_of, writer.photos)
        if not wanted:
            return 0
        if importlib.util.find_spec("PIL") is None:
            self.status("Portraits skipped: Pillow is not installed")
            return 0
        with open(writer.output_path, "r+b") as f:
            found = iso_entry(f, portraits.PORTAPT_PATH)
            if found is None:
                return 0
            entry, next_lba = found
            f.seek(entry.extent.offset)
            archive = f.read(entry.extent.size)
            self.status(f"Drawing {len(wanted)} portraits...")
            silhouette = portraits.read(archive, portraits.SILHOUETTE_ART)
            urls = sorted({url for url in wanted.values() if url})
            heads = dict(zip(urls, parallel_map(self._headshot, urls), strict=True))
            images = {}
            for art, url in wanted.items():
                image = None
                png = heads.get(url)
                if png is not None:
                    try:
                        image = portraits.crop(png)
                    except Exception:  # noqa: BLE001 - a bad photo takes the silhouette
                        image = None
                image = image or silhouette
                if image is not None:
                    images[art] = image
            new_archive, drawn = portraits.repack(archive, images, self.status)
            if drawn:
                write_in_place(f, entry, next_lba, new_archive)
        self.status(f"Portraits drawn: {drawn}")
        return drawn

    @staticmethod
    def _lend_portraits(writer: NHL05PS2RomWriter, tables: _MasterTables) -> None:
        """Lend portraits (`_lend`) from the ones in `PORTAPT.VIV`."""
        spbt = tables.tdb.get_table("SPBT")
        if spbt is None or not writer.photos:
            return
        with open(writer.output_path, "rb") as f:
            found = iso_entry(f, portraits.PORTAPT_PATH)
            if found is None:
                return
            f.seek(found[0].extent.offset)
            names = {e.name for e in bigf_parse(f.read(found[0].extent.size))}
        NHL05PS2Patcher._lend(spbt, names, tables.dropped, writer)

    @staticmethod
    def _lend(
        spbt: TDBTable, names: set[str], dropped: list[int], writer: NHL05PS2RomWriter
    ) -> None:
        """Give each written player whose `ART_` has no portrait of his own (not
        among `names`, shared, or the silhouette) the one a dropped 2004 player
        leaves free; the dropped player takes the silhouette. The archive has no
        room for new entries, and with whole squads there are too few to go
        round, so they go by `writer.ranks`: every team's first players first,
        free agents last."""
        art_of = {i: spbt.read_record(i).get("ART_") for i in _live_records(spbt)}
        uses = Counter(art_of.values())

        def own(art: object) -> bool:
            return (
                isinstance(art, int)
                and art != portraits.SILHOUETTE_ART
                and uses[art] == 1
                and portraits.entry_name(art) in names
            )

        free = [b for b in dropped if b not in writer.photos and own(art_of.get(b))]
        for bio in sorted(writer.photos, key=lambda b: writer.ranks.get(b, 0)):
            if not free:
                break
            if not own(art_of.get(bio)):
                lender = free.pop()
                spbt.write_record(bio, {"ART_": art_of[lender]})
                spbt.write_record(lender, {"ART_": portraits.SILHOUETTE_ART})

    def export_images(self, rom_path: Path, out_dir: Path) -> list[Path]:
        """Write each slot's current art as `<out_dir>/<slot>.png`, to edit and feed back."""
        if not Path(rom_path).exists():
            raise RomError(f"ROM not found: {rom_path}")
        out = Path(out_dir)
        written = []
        with as_rom_error(rom_path), open(rom_path, "rb") as f:
            archives = screens.read_archives(f, screens.slot_archives())
            out.mkdir(parents=True, exist_ok=True)
            for slot in screens.SLOTS:
                picture = self._first_picture(archives, slot)
                if picture is None:
                    continue
                target = out / f"{slot.name}.png"
                picture.save(target)
                written.append(target)
        return written

    @staticmethod
    def _first_picture(archives: Mapping[str, bytes], slot: screens.Slot) -> Any:
        for copy in slot.copies:
            archive = archives.get(copy.archive)
            if archive is None:
                continue
            for entry in bigf_parse(archive):
                if entry.name.lower() == copy.member.lower():
                    picture = screens.read_picture(
                        archive[entry.offset : entry.offset + entry.size], copy
                    )
                    if picture is not None:
                        return picture
        return None

    @staticmethod
    def _collect_images(given: Any) -> dict[str, bytes]:
        """Screen art to write: `patch(images=...)`, slot name to PNG path or bytes."""
        images: dict[str, bytes] = {}
        for name, png in dict(given or {}).items():
            if name not in screens.SLOTS_BY_NAME:
                raise CapabilityError(
                    f"Unknown image slot {name!r}. Slots: {', '.join(screens.IMAGE_SLOT_NAMES)}"
                )
            images[name] = Path(png).read_bytes() if isinstance(png, str | Path) else bytes(png)
        return images

    def _decode_images(self, images: Mapping[str, bytes]) -> dict[str, Any]:
        """Each slot's picture, decoded; {} without Pillow (with a status line).

        Raises:
            CapabilityError: a picture Pillow cannot read, named by its slot.
        """
        if not images:
            return {}
        if importlib.util.find_spec("PIL") is None:
            self.status("Pillow is not installed; screen images skipped")
            return {}
        import io

        from PIL import Image

        pictures = {}
        for name, png in images.items():
            try:
                picture = Image.open(io.BytesIO(png))
                picture.load()
            except Exception as e:  # noqa: BLE001 - Pillow's errors share no base class
                raise CapabilityError(f"The {name!r} image is not a picture: {e}") from e
            pictures[name] = picture
        return pictures

    def _write_images(self, writer: NHL05PS2RomWriter, pictures: Mapping[str, Any]) -> None:
        """Draw each given slot into every copy of it, in place. See `screens`."""
        with open(writer.output_path, "r+b") as f:
            archives = screens.read_archives(f, screens.slot_archives(set(pictures)))
            edited, written, skipped = screens.plan_writes(archives, pictures)
            for path, data in edited.items():
                found = iso_entry(f, path)
                if found is not None:
                    f.seek(found[0].extent.offset)
                    f.write(data)
        for name, count in written.items():
            self.status(f"Screen image {name}: {count} copies")
        for name in skipped:
            self.status(f"Screen image {name} skipped: it does not fit every copy's slot")

    def _crest_urls(self, rosters: MappedRosters) -> dict[int, str]:
        """Each patched slot's crest URL. The NHL API sends none, so on it
        each club takes ESPN's crest for its code."""
        urls: dict[int, str] = {}
        for team in self.api.get_nhl_teams():
            slot = self.mapper.get_team_slot(team.code)
            url = team.logo_url
            if not url and self.provider == "nhl":
                url = club_logo_url(club_code(team.code) or team.code)
            if slot is not None and slot in rosters.teams and slot not in rosters.clubs and url:
                urls[slot] = url
        for slot, club in rosters.clubs.items():
            if club.logo_url and slot in rosters.teams:
                urls[slot] = club.logo_url
        return urls

    def _write_logos(self, writer: NHL05PS2RomWriter, rosters: MappedRosters) -> dict[int, bytes]:
        """Each patched club's current crest over its front-end logos (`logos`),
        returning the crests by slot. Nothing is fetched for a disc without
        the archive."""
        with open(writer.output_path, "r+b") as f:
            found = iso_entry(f, logos.ARCHIVE)
            if found is None:
                return {}
            entry = found[0]
            urls = self._crest_urls(rosters)
            if not urls:
                self.status("Team logos skipped: the provider has no crests")
                return {}
            pngs = parallel_map(
                lambda url: crest_png(None, None, url, self._transport), list(urls.values())
            )
            crests = {slot: png for slot, png in zip(urls, pngs, strict=True) if png is not None}
            f.seek(entry.extent.offset)
            edited, drawn = logos.edits(f.read(entry.extent.size), crests)
            f.seek(entry.extent.offset)
            f.write(edited)
        self.status(f"Team logos drawn: {len(drawn)} of {len(crests)} clubs")
        return crests

    def _write_ice(
        self, writer: NHL05PS2RomWriter, logo_ids: Mapping[int, int], crests: Mapping[int, bytes]
    ) -> None:
        """Each renamed club's crest at centre ice (`ice`), in place; Seattle's
        and Vegas' on the All-Star game's rink, ringed in blue."""
        wanted = {logo: crests[slot] for slot, logo in logo_ids.items() if slot in crests}
        ringed = {logo for slot, logo in logo_ids.items() if slot in teams.ALL_STARS}
        with open(writer.output_path, "r+b") as f:
            found = iso_entry(f, ice.ARCHIVE)
            if found is None or not wanted:
                return
            f.seek(found[0].extent.offset)
            edited, drawn = ice.redraw(f.read(found[0].extent.size), wanted, ringed)
            f.seek(found[0].extent.offset)
            f.write(edited)
        self.status(f"Centre ice redrawn: {len(drawn)} of {len(wanted)}")

    def _write_jerseys(
        self,
        writer: NHL05PS2RomWriter,
        renamed: list[int],
        crests: Mapping[int, bytes],
        clubs: Mapping[int, Team] | None = None,
    ) -> None:
        """The renamed clubs' jerseys and menu pictures (`jerseys`), in place;
        a club from another league (`clubs`) in its logo's colour, drawn on
        its slot's jerseys."""
        with open(writer.output_path, "r+b") as f:
            uniforms, pictures = iso_entry(f, jerseys.ARCHIVE), iso_entry(f, jerseys.PICTURES)
            if uniforms is None or pictures is None:
                return
            before = []
            for entry, _ in (uniforms, pictures):
                f.seek(entry.extent.offset)
                before.append(f.read(entry.extent.size))
            colours = {
                slot: _rgb(colors(crests[slot])[0]) for slot in clubs or {} if slot in crests
            }
            others = jerseys.styles(colours)
            *after, changed, drawn = jerseys.dress(before[0], before[1], renamed, crests, others)
            for (entry, _), old, new in zip((uniforms, pictures), before, after, strict=True):
                if new != old:
                    f.seek(entry.extent.offset)
                    f.write(new)
        self.status(f"Jerseys redressed: {changed}, menu pictures {drawn}")

    def _write_names(self, writer: NHL05PS2RomWriter, renamed: list[teams.Rename]) -> None:
        """The renamed clubs' names in the front end's strings and their
        wordmarks, in place (`teams`, `wordmarks`)."""
        with open(writer.output_path, "r+b") as f:
            found = iso_entry(f, teams.LOCAL_ARCHIVE)
            if found is not None:
                f.seek(found[0].extent.offset)
                edited, changed, skipped = teams.rename_strings(
                    f.read(found[0].extent.size), renamed
                )
                f.seek(found[0].extent.offset)
                f.write(edited)
                self.status(f"Club names in the front end's text: {changed} strings")
                for name in skipped:
                    self.status(f"String table {name} skipped: it no longer fits its slot")
            found = iso_entry(f, logos.ARCHIVE)
            if found is None:
                return
            f.seek(found[0].extent.offset)
            archive = f.read(found[0].extent.size)
            marks = bytearray(archive)
            atlas = wordmarks.letters(archive)
            drawn = 0
            for rename in renamed:
                member = f"T_{logos.SLOT_FILES[rename.slot]}"
                entry = next(
                    (e for e in bigf_parse(archive) if e.name.lower() == f"{member}.big".lower()),
                    None,
                )
                picture = wordmarks.render(rename.new.city, atlas)
                if entry is None or picture is None:
                    continue
                copy = screens.Copy(logos.ARCHIVE, entry.name, f"{member}.ssh")
                data = screens.fitted(
                    archive[entry.offset : entry.offset + entry.size], copy, picture
                )
                if data is not None:
                    marks[entry.offset : entry.offset + entry.size] = data.ljust(entry.size, b"\0")
                    drawn += 1
            if drawn:
                f.seek(found[0].extent.offset)
                f.write(marks)
        self.status(f"Wordmarks redrawn: {drawn} of {len(renamed)}")

    def _headshot(self, url: str) -> bytes | None:
        return load_headshot(self.cache_dir, url, self._transport)

    def _parse_tdbs(self, writer: NHL05PS2RomWriter) -> tuple[TDBFile, TDBFile | None]:
        """The master TDB and its one optional mirror.

        `nhlrost.tdb` holds a second copy of a table the master already has, so a
        disc without it is still patchable; a disc without `nhl2005.tdb` is not.
        """
        reader = writer.reader
        if reader is None:
            raise RomError("DB.VIV was never loaded")
        master_tdb = reader.get_tdb(TDB_MASTER)
        if master_tdb is None:
            viv = writer.db_viv or b""
            names = [entry.name for entry in bigf_parse(viv)] if viv else []
            raise RomError(f"DB.VIV holds no {TDB_MASTER}; its files are: {', '.join(names)}")
        return master_tdb, reader.get_tdb(TDB_ROSTER)

    @staticmethod
    def _archive_spelling(
        writer: NHL05PS2RomWriter,
        master_tdb: TDBFile,
        roster_tdb: TDBFile | None,
    ) -> dict[str, TDBFile]:
        """Map each modified TDB to the name the archive itself uses for it.

        The keys become `rebuild_and_write`'s progress messages, so a message
        about `DB.VIV` names the file as the disc spells it. The case fold is not
        load-bearing: `bigf_replace_inplace` already selects case-insensitively.
        """
        entries = bigf_parse(writer.db_viv or b"")
        names = {TDB_MASTER: TDB_MASTER, TDB_ROSTER: TDB_ROSTER}
        for entry in entries:
            for wanted in names:
                if entry.name.lower() == wanted.lower():
                    names[wanted] = entry.name

        modified = {names[TDB_MASTER]: master_tdb}
        if roster_tdb is not None:
            modified[names[TDB_ROSTER]] = roster_tdb
        return modified

    def _write_all_teams(
        self,
        writer: NHL05PS2RomWriter,
        rosters: MappedRosters,
        tables: _MasterTables,
        mirror_rost: TDBTable | None,
        on_progress: ProgressFn | None,
    ) -> tuple[int, int, list[NHL05PlayerRecord]]:
        """Write every mapped slot, returning (teams patched, players patched,
        the players a club had no row for, in slot and list order).

        Re-check the slot range here as well as in `map_rosters`: the keys come
        from a plain dict that may have crossed a JSON boundary since.

        Clubs first, by sorting: an All-Star side takes rows the clubs left. A
        side with too few is left as it was and dropped from `rosters` (`patch`'s
        own copy), so it is neither renamed nor given a crest. Every team is
        first cut to `_squad_caps`' goalies and skaters, and the players cut
        join the ones a club had no row for.
        """
        targets = sorted(
            slot
            for slot, players in rosters.teams.items()
            if 0 <= slot < PATCHABLE_SLOT_COUNT and players
        )
        teams_patched = 0
        players_patched = 0
        overflow: list[NHL05PlayerRecord] = []
        span = PROGRESS_RECORDS_END - PROGRESS_COPY_END
        clubs_cap, sides_cap = self._squad_caps(rosters, tables)
        if clubs_cap != (MAX_PLAYERS, MAX_PLAYERS):
            self.status(
                f"Every club keeps at most {clubs_cap[0]} goalies and {clubs_cap[1]} skaters, "
                "so Seattle and Vegas find roster rows"
            )
        if sides_cap != (MAX_PLAYERS, MAX_PLAYERS):
            self.status(
                f"Seattle and Vegas keep at most {sides_cap[0]} goalies and {sides_cap[1]} "
                "skaters: the roster rows the clubs leave"
            )

        for i, slot in enumerate(targets):
            team = rosters.teams[slot]
            players, cut = _cut(
                team,
                *(sides_cap if slot in ALL_STAR_SLOTS else clubs_cap),
                self.mapper.dressed(team),
            )
            if on_progress is not None:
                on_progress(
                    PROGRESS_COPY_END + (i / len(targets)) * span,
                    f"Writing {NHL05_TEAM_NAMES[slot]} ({len(players)} players)...",
                )
            if slot in ALL_STAR_SLOTS and not self._give_own_rows(
                slot, players, tables, mirror_rost
            ):
                self.status(f"{NHL05_TEAM_NAMES[slot]} left as it was: too few free roster rows")
                del rosters.teams[slot]
                continue
            written, left = self._write_team(writer, slot, players, tables, mirror_rost)
            players_patched += written
            overflow.extend(left + cut)
            # A slot that placed no player record did not get patched.
            if written > 0:
                teams_patched += 1

        return teams_patched, players_patched, overflow

    def _write_team(
        self,
        writer: NHL05PS2RomWriter,
        slot: int,
        players: list[NHL05PlayerRecord],
        tables: _MasterTables,
        mirror_rost: TDBTable | None,
    ) -> tuple[int, list[NHL05PlayerRecord]]:
        """Write one team's players into the rows the disc already has for it.

        Records are never created, only overwritten. The disc's own ROST rows
        decide how many players a team holds and which are goalies; a goalie may
        only take a row whose occupant has an SGAI record, or his save ratings
        have nowhere to go. Returns how many went in,
        `min(goalies, goalie rows) + min(skaters, skater rows)`, and the
        players left without a row, in list order.
        """
        team_rows, goalie_slots, skater_slots = self._classify_slots(slot, tables)

        pairs: list[tuple[NHL05PlayerRecord, _RosterSlot]] = []
        for pool, available in (
            ([p for p in players if p.is_goalie], goalie_slots),
            ([p for p in players if not p.is_goalie], skater_slots),
        ):
            pairs.extend(zip(pool, available, strict=False))

        # From the paired players, not `players`: line numbering and dressing
        # must not count anyone who was never written.
        written = [p for p, _ in pairs]
        placed = {id(p) for p in written}
        left = [p for p in players if id(p) not in placed]
        all_line_flags = self.mapper.generate_team_line_flags(written)
        dressed = self.mapper.dressed(written)

        used: set[int] = set()
        place = {id(p): i for i, p in enumerate(players)}
        for position, (player, roster_slot) in enumerate(pairs):
            used.add(roster_slot.rost_index)
            self._write_player(writer, player, roster_slot, tables, place[id(player)])

            line_flags = all_line_flags[position] if position < len(all_line_flags) else {}
            values = writer.roster_values(
                jersey=player.jersey_number,
                dressed=int(dressed[position]),
                line_flags=line_flags,
            )
            tables.rost.write_record(roster_slot.rost_index, values)
            self._mirror_rost(mirror_rost, roster_slot.rost_index, values)

        # Every row left over holds a player the provider no longer lists: it
        # leaves the team (`_gone`). Not deleted: a ROST with fewer rows than
        # the disc shipped leaves the roster screens blank. `team_rows` and not
        # the classified lists: a row whose chain to a bio is broken is still
        # one of this team's rows.
        tables.dropped.extend(
            s.bio_index for s in goalie_slots + skater_slots if s.rost_index not in used
        )
        gone = _gone(tables.rost)
        for rost_index in team_rows:
            if rost_index not in used:
                tables.rost.write_record(rost_index, gone)
                self._mirror_rost(mirror_rost, rost_index, gone)

        return len(pairs), left

    def _squad_caps(
        self, rosters: MappedRosters, tables: _MasterTables
    ) -> tuple[tuple[int, int], tuple[int, int]]:
        """(goalies, skaters) each club keeps, then each All-Star side.

        A side plays on hidden rows whose bio no other row shows
        (`_give_own_rows`), the rows the clubs leave, and plays exhibitions only,
        while the clubs play the season. So, each kind apart: the sides keep as
        many as those rows hold, both sides alike; only when that is not even a
        dressed lineup (`SIDE_FLOOR`) is every club cut alike, the least that
        makes room for it, never under `CLUB_FLOOR`. The rows are counted
        without writing, as `_write_team` would leave them. A side that fits no
        cut cuts no one. `MAX_PLAYERS` means uncut.
        """
        uncut = MAX_PLAYERS, MAX_PLAYERS
        sides = [s for s in ALL_STAR_SLOTS if rosters.teams.get(s)]
        if not sides:
            return uncut, uncut
        shown = self._shown(tables)

        def free(rows: list[_RosterSlot]) -> int:
            return sum(
                shown[r.player_id] == 1 and (r.sgai_index is not None or r.spai_index is not None)
                for r in rows
            )

        def count(players: list[NHL05PlayerRecord], goalie: bool) -> int:
            return sum(p.is_goalie == goalie for p in players)

        _, goalie_rows, skater_rows = self._classify_slots(_hidden(tables.rost), tables)
        hidden = {True: free(goalie_rows), False: free(skater_rows)}
        clubs = [
            (players, *self._classify_slots(slot, tables)[1:])
            for slot, players in rosters.teams.items()
            if 0 <= slot < PATCHABLE_SLOT_COUNT and slot not in ALL_STAR_SLOTS and players
        ]

        def side_cap(goalie: bool, club_cap: int) -> int:
            pool = hidden[goalie] + sum(
                free((goalie_rows if goalie else skater_rows)[min(club_cap, count(team, goalie)) :])
                for team, goalie_rows, skater_rows in clubs
            )
            return next(
                n
                for n in range(MAX_PLAYERS, -1, -1)
                if sum(min(n, count(rosters.teams[side], goalie)) for side in sides) <= pool
            )

        caps: dict[bool, tuple[int, int]] = {}
        for goalie in (True, False):
            for club in range(MAX_PLAYERS, CLUB_FLOOR[goalie] - 1, -1):
                side = side_cap(goalie, club)
                if side >= SIDE_FLOOR[goalie]:
                    caps[goalie] = club, side
                    break
            else:
                return uncut, uncut
        return (caps[True][0], caps[False][0]), (caps[True][1], caps[False][1])

    @staticmethod
    def _listed(tables: _MasterTables) -> set[int]:
        """The player ids some list shows: a ROST row of a team other than the
        hidden one, a free agent (`FREE`) or a minor-leaguer (`MINI`)."""
        rost = tables.rost
        hidden = _hidden(rost)
        rows = [rost.read_record(i) for i in _live_records(rost)]
        listed = {tables.player(r.get("INDX")) for r in rows if r.get("TEAM") != hidden}
        for name in ("FREE", "MINI"):
            table = tables.tdb.get_table(name)
            if table is not None:
                listed |= {
                    tables.player(table.read_record(i).get("INDX")) for i in _live_records(table)
                }
        return {pid for pid in listed if pid is not None}

    @staticmethod
    def _shown(tables: _MasterTables) -> Counter[int | None]:
        """How many ROST, FREE and MINI rows show each player id."""
        rost = tables.rost
        shown = Counter(tables.player(rost.read_record(i).get("INDX")) for i in _live_records(rost))
        for name in ("FREE", "MINI"):
            table = tables.tdb.get_table(name)
            if table is not None:
                shown.update(
                    tables.player(table.read_record(i).get("INDX")) for i in _live_records(table)
                )
        return shown

    @staticmethod
    def _give_own_rows(
        slot: int,
        players: list[NHL05PlayerRecord],
        tables: _MasterTables,
        mirror_rost: TDBTable | None,
    ) -> bool:
        """Move All-Star `slot` onto rows of its own, ahead of its players.

        The disc's All-Star rows point at NHL players' bios, so writing them
        would rewrite those players on their clubs. The side takes instead, in
        ROST order, a hidden row (one a club left) for each of its goalies and
        skaters, among those whose bio nothing else shows: no other row, no
        free agent (`FREE`), no minor-leaguer (`MINI`). Its own rows go hidden,
        and its captain's and alternates' letters move to the first skaters
        taken. False, with nothing changed, when too few such rows are left.
        """
        rost = tables.rost
        gone = _gone(rost)
        records = {i: rost.read_record(i) for i in _live_records(rost)}

        shown = NHL05PS2Patcher._shown(tables)
        free: dict[bool, list[int]] = {True: [], False: []}
        for i, record in records.items():
            pid = tables.player(record.get("INDX"))
            if record.get("TEAM") != gone["TEAM"] or pid is None or shown[pid] != 1:
                continue
            if pid in tables.spbt_by_indx and pid in tables.sgai_by_indx:
                free[True].append(i)
            elif pid in tables.spbt_by_indx and pid in tables.spai_by_indx:
                free[False].append(i)
        need = Counter(p.is_goalie for p in players)
        if any(len(free[goalie]) < n for goalie, n in need.items()):
            return False

        letters = sorted(
            capt
            for r in records.values()
            if r.get("TEAM") == slot and isinstance(capt := r.get("CAPT"), int) and capt
        )
        for i, record in records.items():
            if record.get("TEAM") == slot:
                rost.write_record(i, gone)
                NHL05PS2Patcher._mirror_rost(mirror_rost, i, gone)
        skaters = free[False][: need[False]]
        captains = dict(zip(skaters, letters, strict=False))
        for i in free[True][: need[True]] + skaters:
            values: dict[str, object] = {"TEAM": slot, "CAPT": captains.get(i, 0)}
            rost.write_record(i, values)
            NHL05PS2Patcher._mirror_rost(mirror_rost, i, values)
        return True

    def _write_free_agents(
        self,
        writer: NHL05PS2RomWriter,
        players: list[NHL05PlayerRecord],
        tables: _MasterTables,
    ) -> int:
        """Free Agency's list, `FREE`, shows `players` in place of the disc's
        2004 free agents.

        A FREE row leads to a bio as a ROST row does: each goalie takes the
        next row whose bio has an SGAI record, each skater the next with SPAI,
        in FREE order, and the bio keeps its own SPBT `TEAM`. The rows stay as
        they are, all 120 of them: Season mode breaks on a FREE with fewer
        (checked in PCSX2), so a row no player reaches keeps its 2004 free
        agent. A row whose bio a listed ROST row or a minor-leaguer (`MINI`)
        also shows is never written: it would put one man in two places.
        Returns how many went in.
        """
        free = tables.tdb.get_table("FREE")
        spbt = tables.tdb.get_table("SPBT")
        if free is None or spbt is None:
            return 0
        hidden = _hidden(tables.rost)
        shown = {
            tables.player(r.get("INDX"))
            for r in (tables.rost.read_record(i) for i in _live_records(tables.rost))
            if r.get("TEAM") != hidden
        }
        mini = tables.tdb.get_table("MINI")
        if mini is not None:
            shown |= {tables.player(mini.read_record(i).get("INDX")) for i in _live_records(mini)}

        rows = [free.read_record(i) for i in _live_records(free)]
        slots: dict[bool, list[tuple[int, _RosterSlot]]] = {True: [], False: []}
        for i, row in enumerate(rows):
            pid = tables.player(row.get("INDX"))
            if pid is None or pid in shown:
                continue
            bio = tables.spbt_by_indx.get(pid)
            if bio is None:
                continue
            # `rost_index` holds the FREE row here; `_write_player` never reads it.
            slot = _RosterSlot(
                i, pid, bio, tables.spai_by_indx.get(pid), tables.sgai_by_indx.get(pid)
            )
            if slot.spai_index is None and slot.sgai_index is None:
                continue
            slots[slot.sgai_index is not None].append((i, slot))

        written: set[int] = set()
        place = {id(p): MAX_PLAYERS + i for i, p in enumerate(players)}
        for goalie, available in slots.items():
            pool = [p for p in players if p.is_goalie == goalie]
            for player, (i, slot) in zip(pool, available, strict=False):
                team = spbt.read_record(slot.bio_index).get("TEAM")
                if isinstance(team, int):
                    player.team_index = team
                self._write_player(writer, player, slot, tables, place[id(player)])
                written.add(i)
        no_place = len(players) - len(written)
        self.status(
            f"Free agents: {len(written)} of today's players; "
            f"{len(rows) - len(written)} left from the 2004 disc"
            + (f"; {no_place} found no place" if no_place else "")
        )
        return len(written)

    @staticmethod
    def _mirror_rost(mirror_rost: TDBTable | None, index: int, values: dict[str, object]) -> None:
        """Mirror one ROST write into `nhlrost.tdb`, if there is room for it."""
        if mirror_rost is not None and index < mirror_rost.capacity:
            mirror_rost.write_record(index, values)

    @staticmethod
    def _classify_slots(
        slot: int, tables: _MasterTables
    ) -> tuple[list[int], list[_RosterSlot], list[_RosterSlot]]:
        """This team's ROST rows: all of them, then the goalie and skater rows.

        A row reaches a classified list only if its `INDX` names a PLAY record
        and that record's `ID__` names an SPBT record. A row that fails either is
        still in the first list, because it still has to be undressed.

        Do not swap in `TDBTable.find_records`: it iterates `num_records`
        unbounded by `capacity`. See `_live_records`.
        """
        team_rows: list[int] = []
        goalie_slots: list[_RosterSlot] = []
        skater_slots: list[_RosterSlot] = []

        for rost_index in _live_records(tables.rost):
            record = tables.rost.read_record(rost_index)
            if record.get("TEAM") != slot:
                continue
            team_rows.append(rost_index)

            rost_indx = record.get("INDX")
            if not isinstance(rost_indx, int):
                continue
            player_id = tables.play_id_by_indx.get(rost_indx)
            if player_id is None:
                continue
            bio_index = tables.spbt_by_indx.get(player_id)
            if bio_index is None:
                continue

            roster_slot = _RosterSlot(
                rost_index=rost_index,
                player_id=player_id,
                bio_index=bio_index,
                spai_index=tables.spai_by_indx.get(player_id),
                sgai_index=tables.sgai_by_indx.get(player_id),
            )
            if roster_slot.sgai_index is not None:
                goalie_slots.append(roster_slot)
            elif roster_slot.spai_index is not None:
                # A row with no ratings row of its own would keep the disc
                # player's, so it takes no one and is undressed with the rest.
                skater_slots.append(roster_slot)

        return team_rows, goalie_slots, skater_slots

    @staticmethod
    def _write_player(
        writer: NHL05PS2RomWriter,
        player: NHL05PlayerRecord,
        roster_slot: _RosterSlot,
        tables: _MasterTables,
        rank: int = 0,
    ) -> None:
        """Write one player's bio and attributes into the master TDB.

        Once each, not twice: this game's `DB.VIV` has no `nhlbioatt.tdb`, so
        SPBT, SPAI and SGAI exist only in the master.

        No capacity check here: `write_player_bio`, `write_skater_attrs` and
        `write_goalie_attrs` each test the index against the table's capacity and
        return without writing.
        """
        writer.write_player_bio(tables.tdb, roster_slot.bio_index, player)
        writer.photos[roster_slot.bio_index] = player.photo_url
        writer.careers[roster_slot.player_id] = (player.is_goalie, player.seasons)
        writer.ranks[roster_slot.bio_index] = rank
        if player.skin >= 0:
            writer.skins[roster_slot.bio_index] = player.skin

        if player.is_goalie and player.goalie_attrs is not None:
            if roster_slot.sgai_index is not None:
                writer.write_goalie_attrs(tables.tdb, roster_slot.sgai_index, player.goalie_attrs)
        elif player.skater_attrs is not None:
            if roster_slot.spai_index is not None:
                writer.write_skater_attrs(tables.tdb, roster_slot.spai_index, player.skater_attrs)


def _rgb(value: str) -> tuple[int, int, int]:
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)
