"""NHL 94 (Sega Genesis) on the unified Patcher interface."""

from __future__ import annotations

import importlib.util
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from ...core import league_slots
from ...core.assets import crest_png
from ...core.concurrency import parallel_map
from ...core.errors import ApiError, MappingError, RomError, as_rom_error
from ...core.fixes import set_fix
from ...core.headshots import MEASURE_CHUNK, load_headshot, portrait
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
from ...core.patcher import Patcher
from ...core.registry import register
from ...sports import _http
from ...sports.espn import EspnClient
from ...sports.models import League, LeagueData, Player, TeamRoster
from ...sports.nhl import NhlApiClient
from ..nhl94_snes.identity import logo_url
from . import identity, portraits, screens
from .models import NHL94_GEN_TEAM_ORDER, TEAM_COUNT, NHL94GenPlayerRecord, NHL94GenRoster
from .rom_reader import NHL94GenesisRomReader
from .rom_writer import FIXES, GROWN_SIZE, NHL94GenesisRomWriter
from .stat_mapper import LeagueStats, NHL94GenStatMapper

# Two goalies, four forward lines plus two spares, seven defencemen. A selection
# cap, not a capacity: the writer spends `2 + len(name) + 8` bytes per player
# inside the existing record chain, so a 452-byte region fits roughly 19 of the
# 14-character names `map_player` produces. The overflow is dropped silently.
MAX_PLAYERS_PER_SLOT = 23

# A list given in order is refused below this. With no goalie the line table
# puts a skater in goal; with one, the goalie byte the writer keeps from the
# slot is unverified.
MIN_GOALIES = 2


def _starting_six_first(ordered: list[Player]) -> list[Player]:
    """`ordered` (G, F, D blocks) with the six who start in front: G1, the first
    trio in its C, LW, RW slots, D1 and D2, then G2, the other forwards and the
    other defencemen. Each block keeps its order, so `map_rosters` with
    `order_as_given=True` writes the same ROM from either list.
    """
    goalies = [p for p in ordered if p.position == "G"]
    forwards = [p for p in ordered if p.position not in ("G", "D")]
    defence = [p for p in ordered if p.position == "D"]
    return goalies[:1] + forwards[:3] + defence[:2] + goalies[1:] + forwards[3:] + defence[2:]


@register(
    "nhl94-genesis",
    platform="genesis",
    sport="hockey",
    requires_slot_mapping=False,
    providers=("espn", "nhl", *league_slots.PROVIDERS),
)
class NHL94GenesisPatcher(Patcher):
    """Teams map to ROM slots by three-letter code, so no manual mapping step.

    Only the `nhl` provider honours `fetch`'s `season`; ESPN's roster endpoint
    serves the current squad and nothing else.
    """

    #: Screen art `patch(images={name: png})` can replace; `export_images`
    #: writes the cartridge's current art for each. See `screens.SLOTS`.
    league_providers = league_slots.PROVIDERS
    image_slots: tuple[str, ...] = screens.IMAGE_SLOT_NAMES
    fixes: tuple[str, ...] = tuple(FIXES)
    #: `patch` draws each written player's card (Game Setup, Matchups, Player
    #: Cards) from his head shot unless `looks=False` (then the game's drawing
    #: for his role and hand, with no download). See `portraits`.
    supports_looks: bool = True
    #: `patch` lays the cartridge out as 32 clubs and gives each written one its
    #: name, colours, banners and, unless `logos=False`, its logo and center
    #: ice. See `identity`.
    supports_logos: bool = True

    def __init__(
        self,
        cache_dir: Path | str,
        *,
        provider: str | None = None,
        on_status: StatusFn | None = None,
        on_partial: PartialFn | None = None,
        transport: _http.Transport | None = None,
        assets_dir: Path | str | None = None,
    ) -> None:
        super().__init__(
            cache_dir,
            provider=provider,
            on_status=on_status,
            on_partial=on_partial,
        )
        self.mapper = NHL94GenStatMapper()
        self._transport = transport
        # User-supplied, read-only: `logos/<team_id>.png` drawn instead of the
        # provider's logo.
        self.assets_dir = Path(assets_dir) if assets_dir is not None else None
        # `Any`: the two clients take different arguments for squad and leaders, so
        # no single type describes both.
        if self.provider == "nhl":
            self.api: Any = NhlApiClient(str(self.cache_dir), on_status, transport=transport)
        else:
            self.api = EspnClient(str(self.cache_dir), on_status, transport=transport)

    # -- analyze ------------------------------------------------------------

    def analyze_rom(self, rom_path: Path) -> RomInfo:
        reader = NHL94GenesisRomReader(str(rom_path))
        if not reader.load():
            raise RomError(f"Cannot read ROM: {rom_path}")
        size = len(reader.data or b"")
        try:
            info = reader.get_info()
        except IndexError:
            # `validate` bounds-checks pointer 0 only, so any of the other 25 landing
            # near the end of the file reaches here. Not this game, so report it.
            return RomInfo(
                path=str(rom_path),
                size=size,
                game_id=self.game_id,
                is_valid=False,
            )
        return RomInfo(
            path=info.path,
            size=info.size,
            game_id=self.game_id,
            is_valid=info.is_valid,
            slots=[
                RomSlot(
                    index=slot.index,
                    current_name=slot.current_name,
                    display_name=slot.display_name,
                )
                for slot in info.team_slots
            ],
        )

    # -- fetch --------------------------------------------------------------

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

        # Expansion teams have no 1994 slot; fetching them costs a round trip for
        # a roster `map_rosters` discards.
        mapped = [t for t in teams if self.mapper.get_team_slot(t.code) is not None]
        if not mapped:
            raise ApiError("No fetched team matches an NHL94 Genesis ROM slot")

        rosters: list[TeamRoster] = []
        for i, team in enumerate(mapped):
            if on_progress is not None:
                on_progress(i / len(mapped), f"Fetching {team.name}...")
            if self.provider == "nhl":
                players = self.api.get_hockey_squad(team.code, season)
                leaders = self.api.get_hockey_team_leaders(team.code, season)
            else:
                # ESPN's roster endpoint ignores the season, but it is still passed:
                # it is the cache key there, and a path segment for the leaders.
                players = self.api.get_hockey_squad(team.id, season)
                leaders = self.api.get_hockey_team_leaders(team.id, season)
            rosters.append(
                TeamRoster(
                    team=team,
                    players=players or [],
                    extra={"leaders": leaders or {}},
                )
            )

        name = "NHL"
        if self.leagues:
            self.status(f"Fetching {', '.join(n.upper() for n in self.leagues)}...")
            foreign = league_slots.fetch(
                self.leagues, season, str(self.cache_dir), self.on_status, self._transport
            )
            codes = [identity.SLOT_CODES[slot] for slot in range(identity.CLUB_SLOTS)]
            rosters = league_slots.assign(foreign, rosters, codes, self.mapper.get_team_slot)
            name = " + ".join(league_slots.NAMES[n] for n in self.leagues)
        if on_progress is not None:
            on_progress(1.0, "Complete")
        # No league endpoint for this game, so every field but `season` is synthesised.
        return LeagueData(
            league=League(
                id=0,
                name=name,
                country="USA",
                country_code="US",
                logo_url="",
                season=season,
                teams_count=len(rosters),
            ),
            teams=rosters,
        )

    # -- map ----------------------------------------------------------------

    def suggest_squad_order(self, team_roster):
        leaders = team_roster.extra.get("leaders") or {}
        ordered = self.mapper.select_roster(
            team_roster.players, leaders, max_players=MAX_PLAYERS_PER_SLOT
        )
        return self._append_unused(_starting_six_first(ordered), team_roster.players)

    def map_rosters(
        self,
        data: LeagueData,
        slot_mapping: list[SlotMapping] | None = None,
        *,
        order_as_given: bool = False,
    ) -> MappedRosters:
        self.check_slot_mapping(slot_mapping)
        # Every fetched player is the league each one's ratings rank against
        # (`stat_mapper`), those whose team has no slot among them.
        leagues = {
            key: LeagueStats.from_lines(
                (player, (roster.extra.get("leaders") or {}).get(str(player.id)) or {})
                for roster in data.teams
                if roster.team.league == key
                for player in roster.players
            )
            for key in {roster.team.league for roster in data.teams}
        }
        teams: dict[int, list[NHL94GenPlayerRecord]] = {}
        for roster in data.teams:
            slot = self.mapper.get_team_slot(roster.team.slot_code or roster.team.code)
            league = leagues[roster.team.league]
            if slot is None or not 0 <= slot < TEAM_COUNT:
                continue
            leaders = roster.extra.get("leaders") or {}
            if order_as_given:
                # The header and line table assume contiguous G, F, D blocks;
                # the caller's order decides who comes first inside each. Nothing
                # is topped up after the defencemen, where the header would count
                # a leftover forward or goalie in the wrong block.
                selected = self._given_blocks(
                    roster.players,
                    [
                        (lambda p: p.position == "G", 2),
                        (lambda p: p.position not in ("G", "D"), 14),
                        (lambda p: p.position == "D", 7),
                    ],
                )
                goalies = sum(1 for p in selected if p.position == "G")
                if selected and goalies < MIN_GOALIES:
                    raise MappingError(
                        f"{roster.team.name}: {goalies} goalie(s) in the list; "
                        f"NHL 94 needs {MIN_GOALIES}"
                    )
            else:
                selected = self.mapper.select_roster(
                    roster.players, leaders, max_players=MAX_PLAYERS_PER_SLOT
                )
            records = [
                self.mapper.map_player(
                    player, roster.team.code, leaders.get(str(player.id), {}), league
                )
                for player in selected
            ]
            # `MODERN_NHL_TO_NHL94_GEN` maps 30 codes onto 26 slots — LAK/LA, NJD/NJ,
            # SJS/SJ and TBL/TB alias — so an empty roster arriving second must not
            # wipe the populated one that already took the slot.
            if not records and teams.get(slot):
                continue
            teams[slot] = NHL94GenRoster(records, team=roster.team)
        return MappedRosters(game_id=self.game_id, teams=teams)

    # -- patch --------------------------------------------------------------

    def export_images(self, rom_path: Path, out_dir: Path) -> list[Path]:
        """Write each slot's current art as `<out_dir>/<slot>.png`, to edit and feed back."""
        if not Path(rom_path).exists():
            raise RomError(f"ROM not found: {rom_path}")
        with as_rom_error(rom_path):
            return screens.export(Path(rom_path).read_bytes(), Path(out_dir))

    def _write_identity(
        self,
        writer: NHL94GenesisRomWriter,
        rosters: MappedRosters,
        targets: Sequence[int],
        *,
        logos: bool,
    ) -> None:
        """Each target slot's club as the game shows it (`identity`); a slot whose
        roster names no club `identity` knows keeps what it has."""
        data = writer.data
        if data is None or not identity.expanded(data):
            return
        teams = {}
        clubs = {
            slot: club
            for slot in targets
            if (club := getattr(rosters.teams[slot], "team", None)) is not None
        }
        # Another league's club takes its colours from its logo, so its logo is
        # read even when none is drawn.
        foreign = sorted(slot for slot, club in clubs.items() if club.league)
        pictures = dict(
            zip(
                foreign,
                parallel_map(
                    lambda slot: crest_png(
                        self.assets_dir, clubs[slot].id, clubs[slot].logo_url, self._transport
                    ),
                    foreign,
                ),
                strict=True,
            )
        )
        for slot, club in clubs.items():
            team = identity.of_team(club, pictures.get(slot))
            if team is not None:
                teams[slot] = team
        if not teams:
            return
        if logos and importlib.util.find_spec("PIL") is None:
            self.status("Pillow is not installed; team logos skipped")
        elif logos:
            self.status("Loading team logos...")
            slots = sorted(slot for slot in teams if slot not in pictures)
            pngs = parallel_map(
                lambda slot: crest_png(
                    self.assets_dir,
                    rosters.teams[slot].team.id,
                    rosters.teams[slot].team.logo_url or logo_url(teams[slot].code),
                    self._transport,
                ),
                slots,
            )
            for slot, png in [*zip(slots, pngs, strict=True), *pictures.items()]:
                teams[slot] = replace(teams[slot], logo=png)
        identity.write(data, teams, self.status)
        self.status(f"Team identity written: {len(teams)}")

    def _draw_cards(
        self,
        writer: NHL94GenesisRomWriter,
        drawn: Mapping[int, Sequence[NHL94GenPlayerRecord]],
        *,
        looks: bool,
    ) -> None:
        """Each written player's card (`portraits`): a photo from his head
        shot, else the game's drawing for his role and hand; `looks=False`
        gives every one the drawing, with no download. Left alone, with a
        status line, on an image whose card table is not the cartridge's."""
        data = writer.data
        if data is None or not drawn:
            return
        if len(data) > GROWN_SIZE or not portraits.table_ok(data):
            self.status("Player cards kept: not the retail cartridge's layout")
            return
        teams = {
            slot: [(p.is_goalie, p.handedness, p.photo_url if looks else "") for p in players]
            for slot, players in drawn.items()
        }
        load = None
        if any(url for players in teams.values() for *_, url in players):
            if importlib.util.find_spec("PIL") is None:
                self.status("Player cards: Pillow is not installed; the game's drawings instead")
            else:
                load = self._load_portraits
        lines = {}
        for slot in teams:
            at = (writer.reader.get_team_section_offsets(slot) or {}).get("lines")
            lines[slot] = bytes(data[at : at + 8]) if at is not None else b""
        photos, drawings = portraits.write(data, teams, lines, load)
        self.status(f"Player cards: {photos} photos, {drawings} drawings")

    def _load_portraits(self, urls: list[str]) -> list[Any]:
        """Each head shot as a 48x48 portrait, None where it cannot be had; a
        status line per chunk, for the app's stall watchdog."""
        self.status("Loading head shots...")
        out: list[Any] = []
        for at in range(0, len(urls), MEASURE_CHUNK):
            out += parallel_map(self._portrait, urls[at : at + MEASURE_CHUNK])
            self.status(f"Head shots {min(at + MEASURE_CHUNK, len(urls))}/{len(urls)}...")
        return out

    def _portrait(self, url: str) -> Any:
        png = load_headshot(self.cache_dir, url, self._transport)
        if not png:
            return None
        try:
            return portrait(png, portraits.SIDE)
        except Exception:  # noqa: BLE001 - Pillow's errors (a decompression bomb among them) share no base
            return None

    def patch(
        self,
        *,
        rom_path: Path,
        output_path: Path,
        rosters: MappedRosters,
        on_progress: ProgressFn | None = None,
        **options: Any,
    ) -> PatchResult:
        rosters.require_game(self.game_id)
        # Before the ROM is touched: an unknown slot or an unreadable picture
        # never leaves a half-written output behind.
        pictures = screens.load_images(options.get("images"), self.status)
        self.status("Validating ROM...")
        reader = NHL94GenesisRomReader(str(rom_path))
        if not reader.load() or not reader.validate():
            raise RomError(f"Not a valid NHL94 Genesis ROM: {rom_path}")

        self.status("Initializing ROM writer...")
        writer = NHL94GenesisRomWriter(str(rom_path), str(output_path))
        if not writer.load():
            raise RomError(f"Failed to load ROM for writing: {rom_path}")

        # Without this the game refuses to boot an edited cartridge.
        writer.disable_checksum()
        if not writer.expand():
            self.status("Kept the cartridge's 26 clubs: its layout is not the retail one")

        # An empty list would make `write_team_roster` zero-fill the region it was
        # going to patch. The range is re-checked because the reader guards only
        # `team_index >= team_count()`: a negative key reads the four bytes before the
        # pointer table and writes wherever that word happens to point.
        count = writer.reader.team_count()
        targets = [slot for slot in rosters.filled_slots() if 0 <= slot < count]

        teams_patched = 0
        players_patched = 0
        drawn: dict[int, list[NHL94GenPlayerRecord]] = {}
        for i, slot in enumerate(targets):
            if on_progress is not None:
                on_progress(i / len(targets), f"Writing {NHL94_GEN_TEAM_ORDER[slot]}...")
            players: list[NHL94GenPlayerRecord] = rosters.teams[slot]
            try:
                written = writer.write_team_roster(slot, players)
                if written <= 0:
                    # -1 is an error, 0 a region too small for one record. Either way
                    # nothing reached the image, so skip the header too — its lines
                    # table would index players that do not exist.
                    continue
                writer.write_team_header(slot, players, actual_count=written)
            except IndexError as exc:
                # A record chain running past the end of the image. Abort rather than
                # skip: the partial write is already in the writer's buffer.
                raise RomError(
                    f"Corrupt team block at slot {slot} in {rom_path}: "
                    f"the roster region runs past the end of the image"
                ) from exc
            teams_patched += 1
            players_patched += written
            drawn[slot] = players[:written]

        self._write_identity(writer, rosters, targets, logos=bool(options.get("logos", True)))
        self._draw_cards(writer, drawn, looks=bool(options.get("looks", True)))

        # nhl94.com's fixes, each off (the cartridge's code) unless asked for.
        for name in FIXES:
            fix = bool(options.get(name, False))
            if writer.data is not None and not set_fix(writer.data, FIXES, name, fix) and fix:
                self.status(f"{name} skipped: the code there is not the cartridge's")

        if pictures and writer.data is not None:
            self.status("Drawing screen art...")
            screens.draw(writer.data, pictures, self.status)

        self.status("Saving patched ROM...")
        if on_progress is not None:
            on_progress(1.0, "Saving patched ROM...")
        writer.update_header_checksum()
        if not writer.finalize():
            raise RomError(f"Failed to write patched ROM to {output_path}")

        return PatchResult(
            output_path=str(output_path),
            teams_patched=teams_patched,
            players_patched=players_patched,
        )
